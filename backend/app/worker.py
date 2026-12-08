"""File de tâches d'analyse.

En développement, une file asyncio en mémoire ; les examens « Reçu » ou « En cours
d'analyse » sont remis en file au redémarrage (reprise après coupure, §11).
Sur le serveur Edge, on peut la remplacer par Redis + arq sans changer l'API.
"""
import asyncio
import json
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from . import audit
from .config import settings
from .db import SessionLocal
from .imaging import abs_path
from .models import Analyse, ControleQualite, Examen
from .realtime import hub
from .triage import SEUIL_INCERTITUDE, evaluer, niveau_confiance, seuils_actifs

log = logging.getLogger("africxr.worker")


class AnalyseQueue:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[tuple[int, bool]] = asyncio.Queue()
        self.en_cours: int | None = None
        self._task: asyncio.Task | None = None

    @property
    def taille(self) -> int:
        return self.queue.qsize() + (1 if self.en_cours else 0)

    async def start(self) -> None:
        db = SessionLocal()
        try:
            pending = db.scalars(
                select(Examen.id).where(Examen.statut.in_(("recu", "en_analyse")), Examen.analyse_demandee.is_(True))
            ).all()
        finally:
            db.close()
        for exam_id in pending:
            self.queue.put_nowait((exam_id, False))
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    def soumettre(self, exam_id: int, forcer: bool = False) -> None:
        self.queue.put_nowait((exam_id, forcer))
        hub.publish({"type": "file", "taille": self.taille})

    async def _run(self) -> None:
        async with httpx.AsyncClient(base_url=settings.inference_url, timeout=120) as client:
            while True:
                exam_id, forcer = await self.queue.get()
                self.en_cours = exam_id
                try:
                    await self._traiter(client, exam_id, forcer)
                except Exception:
                    log.exception("Échec de l'analyse de l'examen %s", exam_id)
                    await asyncio.to_thread(self._marquer_echec, exam_id)
                finally:
                    self.en_cours = None
                    self.queue.task_done()
                    hub.publish({"type": "file", "taille": self.taille})

    async def _traiter(self, client: httpx.AsyncClient, exam_id: int, forcer: bool) -> None:
        info = await asyncio.to_thread(self._demarrer, exam_id)
        if info is None:
            return
        numero, image_rel, secondaire, seuils = info
        png = abs_path(image_rel).read_bytes()
        # Seuls le numéro d'examen et les pixels pseudonymisés sont envoyés.
        r = await client.post(
            "/infer",
            files={"image": ("image.png", png, "image/png")},
            data={"examen_id": numero, "forcer": str(forcer).lower(), "image_secondaire": str(secondaire).lower(),
                  "seuils": json.dumps(seuils)},
        )
        r.raise_for_status()
        await asyncio.to_thread(self._enregistrer, exam_id, r.json(), forcer)

    def _demarrer(self, exam_id: int):
        db = SessionLocal()
        try:
            ex = db.get(Examen, exam_id)
            if ex is None or ex.statut == "annule" or not ex.image_path:
                return None
            ex.statut = "en_analyse"
            db.commit()
            hub.publish({"type": "examen", "id": ex.id, "statut": ex.statut})
            seuils = {c: v["valeur"] for c, v in seuils_actifs(db).items()}
            return ex.numero, ex.image_path, ex.image_secondaire, seuils
        finally:
            db.close()

    def _marquer_echec(self, exam_id: int) -> None:
        db = SessionLocal()
        try:
            ex = db.get(Examen, exam_id)
            if ex and ex.statut == "en_analyse":
                ex.statut = "recu"
                db.commit()
            audit.log(db, "analyse_echec", objet=f"examen:{exam_id}", technique=True)
        finally:
            db.close()

    def _enregistrer(self, exam_id: int, out: dict, forcer: bool) -> None:
        db = SessionLocal()
        try:
            ex = db.get(Examen, exam_id)
            if ex is None:
                return
            q = out["qualite"]
            db.add(
                ControleQualite(
                    examen_id=ex.id,
                    verdict=q["verdict"],
                    score=q["score"],
                    defauts=q.get("defauts", []),
                    modele=out.get("modele_qualite", "africxr-qc"),
                    force=forcer,
                    motif_force=ex.motif_force if forcer else None,
                )
            )
            ex.analyse_le = datetime.now(timezone.utc)

            if q["verdict"] == "insuffisante" and not forcer:
                ex.statut = "qualite_insuffisante"
                ex.priorite = "qualite_insuffisante"
                db.commit()
                audit.log(db, "controle_qualite_refus", objet=f"examen:{ex.numero}", technique=True,
                          details={"score": q["score"]})
                hub.publish({"type": "examen", "id": ex.id, "statut": ex.statut, "priorite": ex.priorite})
                return

            if out.get("modele") is None:
                # Aucun modèle IA installé : contrôle qualité seul, lecture humaine sans score.
                ex.statut = "a_valider"
                ex.priorite = None
                db.commit()
                audit.log(db, "analyse_sans_modele", objet=f"examen:{ex.numero}", technique=True,
                          details={"qualite": q["verdict"]})
                hub.publish({"type": "examen", "id": ex.id, "numero": ex.numero, "statut": ex.statut,
                             "message": "Aucun modèle IA installé — lecture humaine"})
                return

            seuils = seuils_actifs(db)
            abstention = bool(out.get("abstention")) or (out.get("incertitude") or 0) > SEUIL_INCERTITUDE
            au_dessus = (
                []
                if abstention
                else [r["classe"] for r in out["resultats"] if r["score"] >= seuils.get(r["classe"], {"valeur": 0.5})["valeur"]]
            )
            decision = evaluer("acceptable", abstention, set(au_dessus))
            analyse = Analyse(
                examen_id=ex.id,
                modele_nom=out["modele"]["nom"],
                modele_version=out["modele"]["version"],
                resultats=out,
                incertitude=out.get("incertitude"),
                abstention=abstention,
                seuils={r["classe"]: seuils.get(r["classe"]) for r in out["resultats"]},
                au_dessus=au_dessus,
                priorite=decision.priorite,
                regle=decision.regle,
                message=decision.message,
                confiance=niveau_confiance(out.get("incertitude")),
                duree_ms=out.get("duree_inference_ms"),
                forcee=forcer,
            )
            db.add(analyse)
            ex.priorite = decision.priorite
            ex.statut = "non_concluant" if abstention else "a_valider"
            db.commit()
            audit.log(db, "analyse", objet=f"examen:{ex.numero}", technique=True,
                      details={"modele": f"{analyse.modele_nom} {analyse.modele_version}",
                               "priorite": decision.priorite, "regle": decision.regle, "forcee": forcer})
            hub.publish({
                "type": "examen", "id": ex.id, "numero": ex.numero, "statut": ex.statut,
                "priorite": ex.priorite, "message": decision.message,
            })
        finally:
            db.close()


file_analyses = AnalyseQueue()
