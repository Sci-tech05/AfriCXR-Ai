"""P10 Statistiques, vérification de rapport, état du service IA, P13 Recherche, WebSocket."""
import csv
import hashlib
import io
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, median

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..db import get_db
from ..models import CLASSES, Annotation, Etablissement, Examen, Patient, Rapport, Utilisateur
from ..realtime import hub
from ..security import decode_token, get_current_user, require_roles
from ..worker import file_analyses

router = APIRouter(tags=["divers"])


# ---- État du service IA -----------------------------------------------------------

@router.get("/api/ia/etat")
async def etat_ia(user: Utilisateur = Depends(get_current_user)):
    try:
        async with httpx.AsyncClient(timeout=3) as c:
            r = await c.get(f"{settings.inference_url}/health")
            info = r.json()
        etat = "occupe" if file_analyses.taille > 0 else "disponible"
    except Exception:
        info, etat = {}, "hors_service"
    return {"etat": etat, "file": file_analyses.taille, "modele_installe": bool(info.get("modele_installe")), "service": info}


# ---- P10 Statistiques -------------------------------------------------------------

def _utc(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


@router.get("/api/statistiques")
def statistiques(
    jours: int = 30,
    appareil: str | None = None,
    professionnel: int | None = None,
    format: str = "json",
    user: Utilisateur = Depends(require_roles("medecin", "radiologue", "admin", "referent_ia")),
    db: Session = Depends(get_db),
):
    debut = datetime.now(timezone.utc) - timedelta(days=jours)
    exams = db.scalars(select(Examen).join(Patient).where(Patient.etablissement_id == user.etablissement_id)).all()
    exams = [e for e in exams if _utc(e.cree_le) >= debut and e.statut != "annule"]
    if appareil:
        exams = [e for e in exams if e.appareil == appareil]
    if professionnel:
        exams = [e for e in exams if e.validations and e.validations[-1].valideur_id == professionnel]

    par_jour = Counter(_utc(e.cree_le).astimezone().date().isoformat() for e in exams)
    volumes = [{"jour": (datetime.now().date() - timedelta(days=i)).isoformat(),
                "n": par_jour.get((datetime.now().date() - timedelta(days=i)).isoformat(), 0)} for i in range(jours - 1, -1, -1)]

    delais_analyse = [(_utc(e.analyse_le) - _utc(e.cree_le)).total_seconds() for e in exams if e.analyse_le]
    delais_validation = [(_utc(e.valide_le) - _utc(e.cree_le)).total_seconds() / 60 for e in exams if e.valide_le]

    priorites = Counter(e.priorite or "en_attente" for e in exams)
    qc_par_appareil: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for e in exams:
        if e.controles:
            k = e.appareil or "Non renseigné"
            qc_par_appareil[k][1] += 1
            if e.controles[0].verdict == "insuffisante":
                qc_par_appareil[k][0] += 1
    analyses = [e.analyses[-1] for e in exams if e.analyses]
    abst = sum(a.abstention for a in analyses)
    decisions = Counter(e.validations[-1].decision for e in exams if e.validations)
    tb_orientees = sum(
        1 for e in exams if e.validations and e.analyses and "tuberculose" in e.analyses[-1].au_dessus
        and e.validations[-1].decision in ("valide", "modifie")
        and ("tuberculose" in (e.validations[-1].corrections or {}).get("classes", ["tuberculose"]))
    )

    # Distribution des scores par semaine (signal de dérive).
    derive: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for a in analyses:
        if a.abstention:
            continue
        sem = _utc(a.cree_le).astimezone().strftime("%G-S%V")
        for r in a.resultats.get("resultats", []):
            derive[sem][r["classe"]].append(r["score"])
    derive_out = [{"semaine": s, **{c: round(median(v), 3) for c, v in d.items()}, "n": len(next(iter(d.values()), []))}
                  for s, d in sorted(derive.items())]

    out = {
        "periode_jours": jours,
        "total": len(exams),
        "volumes": volumes,
        "delais": {
            "analyse_s_moyen": round(mean(delais_analyse), 1) if delais_analyse else None,
            "validation_min_median": round(median(delais_validation), 1) if delais_validation else None,
        },
        "priorites": dict(priorites),
        "qualite_par_appareil": [{"appareil": k, "refus": v[0], "total": v[1], "taux": round(v[0] / v[1], 3) if v[1] else 0}
                                 for k, v in sorted(qc_par_appareil.items())],
        "taux_abstention": round(abst / len(analyses), 3) if analyses else None,
        "concordance": dict(decisions),
        "tb_orientees": tb_orientees,
        "derive": derive_out,
        "appareils": sorted({e.appareil for e in exams if e.appareil}),
    }
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["indicateur", "valeur"])
        w.writerow(["examens", out["total"]])
        for k, v in out["priorites"].items():
            w.writerow([f"priorite_{k}", v])
        for k, v in out["concordance"].items():
            w.writerow([f"decision_{k}", v])
        w.writerow(["taux_abstention", out["taux_abstention"]])
        w.writerow(["tb_orientees_test", out["tb_orientees"]])
        for q in out["qualite_par_appareil"]:
            w.writerow([f"refus_qualite_{q['appareil']}", q["taux"]])
        for v in volumes:
            w.writerow([f"volume_{v['jour']}", v["n"]])
        audit.log(db, "export_statistiques", user=user)
        return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=statistiques_anonymisees.csv"})
    return out


# ---- Vérification d'un rapport (QR code) ------------------------------------------

@router.get("/api/verifier/{code}")
def verifier(code: str, db: Session = Depends(get_db)):
    """Accessible sans session, sur le réseau du centre : aucune donnée nominative."""
    r = db.scalars(select(Rapport).where(Rapport.code == code)).first()
    if r is None:
        return {"trouve": False}
    ex = db.get(Examen, r.examen_id)
    etab = db.get(Etablissement, ex.patient.etablissement_id)
    v = next((x for x in ex.validations if x.id == r.validation_id), None)
    return {
        "trouve": True, "examen": ex.numero, "version": r.version, "statut": r.statut, "etablissement": etab.nom,
        "pseudonyme": ex.patient.pseudonyme, "date": r.cree_le, "valideur": v.valideur.nom if v else None,
        "empreinte_contenu": r.empreinte_contenu, "empreinte_fichier": r.empreinte_fichier,
    }


@router.post("/api/verifier/{code}")
async def verifier_fichier(code: str, fichier: UploadFile = File(...), db: Session = Depends(get_db)):
    r = db.scalars(select(Rapport).where(Rapport.code == code)).first()
    if r is None:
        raise HTTPException(404, "Code inconnu")
    h = hashlib.sha256(await fichier.read()).hexdigest()
    conforme = h == r.empreinte_fichier
    audit.log(db, "verification_rapport", objet=f"rapport:{code}", details={"conforme": conforme})
    return {"conforme": conforme, "empreinte_calculee": h, "statut": r.statut}


# ---- P13 Annotation et données de recherche ---------------------------------------

@router.get("/api/recherche/file")
def file_recherche(user: Utilisateur = Depends(require_roles("chercheur", "referent_ia")), db: Session = Depends(get_db)):
    etab = db.get(Etablissement, user.etablissement_id)
    if not etab.recherche_active:
        return {"active": False, "examens": []}
    exams = db.scalars(select(Examen).where(Examen.consentement_recherche.is_(True), Examen.statut.in_(("valide", "modifie", "rejete")))).all()
    annot = Counter(a.examen_id for a in db.scalars(select(Annotation)).all())
    return {"active": True, "avis": etab.avis_ethique_ref,
            "examens": [{"id": e.id, "pseudo_image": f"IMG-{hashlib.sha256(e.numero.encode()).hexdigest()[:8].upper()}",
                         "annotations": annot.get(e.id, 0)} for e in exams]}


class AnnotationIn(BaseModel):
    etiquettes: list[str] = Field(default_factory=list)
    zones: list[dict] = Field(default_factory=list)
    qualite: str | None = None
    commentaire: str = ""


@router.post("/api/recherche/{exam_id}/annotations")
def annoter(exam_id: int, body: AnnotationIn, user: Utilisateur = Depends(require_roles("chercheur")), db: Session = Depends(get_db)):
    etab = db.get(Etablissement, user.etablissement_id)
    ex = db.get(Examen, exam_id)
    if not etab.recherche_active or ex is None or not ex.consentement_recherche:
        raise HTTPException(403, "Image non éligible ou module recherche désactivé")
    db.add(Annotation(examen_id=ex.id, annotateur_id=user.id, etiquettes=[e for e in body.etiquettes if e in CLASSES],
                      zones=body.zones[:30], qualite=body.qualite, commentaire=body.commentaire))
    db.commit()
    audit.log(db, "annotation", user=user, technique=True, details={"image": exam_id})
    return {"ok": True}


# ---- WebSocket -------------------------------------------------------------------

@router.websocket("/ws/notifications")
async def ws_notifications(ws: WebSocket, jeton: str = ""):
    try:
        decode_token(jeton)
    except Exception:
        await ws.close(code=4401)
        return
    await hub.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(ws)
