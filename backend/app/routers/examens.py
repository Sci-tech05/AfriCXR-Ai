"""P02 File de travail, P05 Nouvel examen, P06 Contrôle qualité, P07 Poste de lecture, P09 Rapport."""
import csv
import io
import json
import uuid
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, reports
from ..config import settings
from ..db import get_db
from ..imaging import abs_path, chemin_examen, lire_image, rel_path
from ..models import CLASSES, Examen, LectureAveugle, Patient, Utilisateur, Validation
from ..realtime import hub
from ..security import client_ip, get_current_user, has_role, require_roles
from ..serial import examen_detail, examen_resume
from ..triage import PRIORITE_ORDRE
from ..worker import file_analyses
from .patients import PatientIn, creer_patient

router = APIRouter(prefix="/api", tags=["examens"])
CLINIQUE = ("medecin", "radiologue", "personnel")
VALIDEURS = ("medecin", "radiologue")


def _examen(db: Session, exam_id: int, user: Utilisateur) -> Examen:
    ex = db.get(Examen, exam_id)
    if ex is None or ex.patient.etablissement_id != user.etablissement_id:
        raise HTTPException(404, "Examen introuvable")
    return ex


def _masque_aveugle(db: Session, ex: Examen, user: Utilisateur) -> tuple[bool, dict | None]:
    """Mode lecture en aveugle : l'IA reste masquée jusqu'à la première impression du radiologue."""
    lecture = db.scalars(
        select(LectureAveugle).where(LectureAveugle.examen_id == ex.id, LectureAveugle.utilisateur_id == user.id)
    ).first()
    perso = {"impression": lecture.impression, "classes": lecture.classes, "cree_le": lecture.cree_le} if lecture else None
    actif = (
        has_role(user, "radiologue")
        and (user.preferences or {}).get("lecture_aveugle", False)
        and ex.statut in ("a_valider", "non_concluant")
        and lecture is None
    )
    return actif, perso


# ---- P02 File de travail ----------------------------------------------------------

@router.get("/file-de-travail")
def file_de_travail(
    statut: str | None = None,
    priorite: str | None = None,
    jour: date | None = None,
    assigne: int | None = None,
    mes_examens: bool = False,
    q: str = "",
    tous_jours: bool = False,
    user: Utilisateur = Depends(require_roles(*CLINIQUE, "admin")),
    db: Session = Depends(get_db),
):
    stmt = select(Examen).join(Patient).where(Patient.etablissement_id == user.etablissement_id)
    if not tous_jours:
        j = jour or datetime.now().date()
        debut = datetime.combine(j, time.min).astimezone(timezone.utc)
        fin = datetime.combine(j, time.max).astimezone(timezone.utc)
        # Les examens non traités des jours précédents restent dans la file.
        ouverts = ("recu", "en_analyse", "a_valider", "non_concluant", "qualite_insuffisante")
        stmt = stmt.where(((Examen.cree_le >= debut) & (Examen.cree_le <= fin)) | Examen.statut.in_(ouverts)) if jour is None else stmt.where((Examen.cree_le >= debut) & (Examen.cree_le <= fin))
    if statut:
        stmt = stmt.where(Examen.statut.in_(statut.split(",")))
    if priorite:
        stmt = stmt.where(Examen.priorite.in_(priorite.split(",")))
    if assigne:
        stmt = stmt.where(Examen.assigne_id == assigne)
    if mes_examens:
        stmt = stmt.where(Examen.assigne_id == user.id)
    if q.strip():
        t = f"%{q.strip().upper()}%"
        stmt = stmt.where((Examen.numero.ilike(t)) | (Patient.pseudonyme.ilike(t)))
    exams = db.scalars(stmt).all()
    # Tri : Urgent, Prioritaire, (Non concluant, Qualité insuffisante), Standard, puis heure d'arrivée.
    exams.sort(key=lambda e: (e.statut in ("valide", "modifie", "rejete", "annule"), PRIORITE_ORDRE.get(e.priorite, 5), e.cree_le))
    items = [examen_resume(e, user) for e in exams]

    aujourd_hui = datetime.combine(datetime.now().date(), time.min).astimezone(timezone.utc)
    tous = db.scalars(select(Examen).join(Patient).where(Patient.etablissement_id == user.etablissement_id)).all()
    ouverts = [e for e in tous if e.statut in ("a_valider", "non_concluant", "qualite_insuffisante", "recu", "en_analyse")]
    compteurs = {
        "a_valider": sum(e.statut == "a_valider" for e in tous),
        "urgents": sum(e.priorite == "urgent" for e in ouverts),
        "prioritaires": sum(e.priorite == "prioritaire" for e in ouverts),
        "qualite_insuffisante": sum(e.statut == "qualite_insuffisante" for e in tous),
        "non_concluants": sum(e.statut == "non_concluant" for e in tous),
        "valides_jour": sum(
            e.statut in ("valide", "modifie", "rejete") and e.valide_le is not None
            and (e.valide_le if e.valide_le.tzinfo else e.valide_le.replace(tzinfo=timezone.utc)) >= aujourd_hui
            for e in tous
        ),
    }
    return {"examens": items, "compteurs": compteurs, "file_ia": file_analyses.taille}


@router.get("/file-de-travail/export.csv")
def export_file(user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    data = file_de_travail(None, None, None, None, False, "", False, user, db)["examens"]
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["numero", "pseudonyme", "sexe", "age", "heure", "statut", "priorite", "score_tb", "score_pneumonie", "attente_min", "assigne"])
    for e in data:
        w.writerow([
            e["numero"], e["patient"]["pseudonyme"], e["patient"]["sexe"], e["patient"]["age"],
            e["cree_le"].astimezone().strftime("%H:%M"), e["statut"], e["priorite"] or "",
            e["scores"].get("tuberculose", ""), e["scores"].get("pneumonie", ""), e["attente_min"],
            e["assigne"]["nom"] if e["assigne"] else "",
        ])
    audit.log(db, "export_file_de_travail", user=user)
    return Response(
        "﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=file_de_travail_{date.today().isoformat()}.csv"},
    )


# ---- P05 Nouvel examen / import ---------------------------------------------------

@router.post("/examens")
async def creer_examen(
    request: Request,
    image: UploadFile = File(...),
    patient_id: int | None = Form(None),
    nouveau_patient: str | None = Form(None),  # JSON PatientIn
    contexte: str = Form("{}"),
    incidence: str = Form("PA"),
    position: str = Form("debout"),
    appareil: str = Form(""),
    source: str = Form("manuel"),
    consentement: bool = Form(False),
    consentement_recherche: bool = Form(False),
    lancer_analyse: bool = Form(True),
    user: Utilisateur = Depends(require_roles(*CLINIQUE)),
    db: Session = Depends(get_db),
):
    if not consentement:
        raise HTTPException(400, "Le consentement du patient doit être recueilli selon le cadre du centre.")
    data = await image.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Fichier trop volumineux (maximum {settings.max_upload_mb} Mo)")
    try:
        img = lire_image(data, image.filename or "")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, "Impossible de lire l'image (DICOM compressé non pris en charge ?)") from exc

    if patient_id:
        patient = db.get(Patient, patient_id)
        if patient is None or patient.etablissement_id != user.etablissement_id:
            raise HTTPException(404, "Patient introuvable")
    elif nouveau_patient:
        patient = creer_patient(db, PatientIn.model_validate_json(nouveau_patient), user)
    else:
        raise HTTPException(400, "Choisir ou créer un patient")

    try:
        ctx = json.loads(contexte)
    except json.JSONDecodeError:
        ctx = {}
    cles = {"motif", "toux_2_semaines", "fievre", "perte_poids", "sueurs", "vih", "antecedent_tb", "contact_tb", "autre"}
    ctx = {k: v for k, v in ctx.items() if k in cles}

    ex = Examen(
        numero=f"TMP-{uuid.uuid4().hex[:12]}",
        patient_id=patient.id,
        dicom_uid=img.dicom_uid,
        appareil=appareil or img.appareil or "",
        incidence=img.incidence or (incidence if incidence in ("PA", "AP") else "PA"),
        position=position if position in ("debout", "couche") else "debout",
        source=source if source in ("manuel", "orthanc", "photo") else "manuel",
        image_secondaire=source == "photo",
        contexte=ctx,
        consentement=consentement,
        consentement_recherche=consentement_recherche,
        statut="recu",
        cree_par_id=user.id,
        analyse_demandee=lancer_analyse,
        largeur=img.largeur,
        hauteur=img.hauteur,
    )
    db.add(ex)
    db.flush()
    ex.numero = f"EX-{datetime.now().year}-{ex.id:06d}"
    dossier = chemin_examen(ex.numero)
    (dossier / "image.png").write_bytes(img.png)
    ex.image_path = rel_path(dossier / "image.png")
    if img.format == "dicom":
        # L'original DICOM est conservé dans le stockage local (chiffré au niveau disque) ;
        # il n'est jamais transmis au service d'inférence.
        (dossier / "original.dcm").write_bytes(data)
        ex.original_path = rel_path(dossier / "original.dcm")
    db.commit()
    audit.log(db, "examen_cree", user=user, objet=f"examen:{ex.numero}", adresse=client_ip(request),
              details={"source": ex.source, "format": img.format, "analyse": lancer_analyse})
    if lancer_analyse:
        file_analyses.soumettre(ex.id)
    hub.publish({"type": "examen", "id": ex.id, "numero": ex.numero, "statut": ex.statut})
    return {"id": ex.id, "numero": ex.numero}


@router.post("/examens/{exam_id}/image")
async def nouvelle_image(
    exam_id: int,
    image: UploadFile = File(...),
    user: Utilisateur = Depends(require_roles(*CLINIQUE)),
    db: Session = Depends(get_db),
):
    """Nouvelle acquisition pour le même examen (après refus du contrôle qualité)."""
    ex = _examen(db, exam_id, user)
    if ex.statut not in ("qualite_insuffisante", "recu", "non_concluant"):
        raise HTTPException(409, "Une nouvelle image ne peut être importée qu'avant validation.")
    data = await image.read()
    try:
        img = lire_image(data, image.filename or "")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    dossier = chemin_examen(ex.numero)
    n = len(list(dossier.glob("image*.png")))
    path = dossier / f"image_{n + 1}.png"
    path.write_bytes(img.png)
    ex.image_path = rel_path(path)
    ex.largeur, ex.hauteur = img.largeur, img.hauteur
    ex.statut = "recu"
    ex.priorite = None
    ex.analyse_demandee = True
    ex.analyse_forcee = False
    db.commit()
    audit.log(db, "nouvelle_acquisition", user=user, objet=f"examen:{ex.numero}")
    file_analyses.soumettre(ex.id)
    return {"ok": True}


class ForcerIn(BaseModel):
    motif: str = Field(min_length=5, max_length=500)


@router.post("/examens/{exam_id}/analyser")
def analyser(exam_id: int, body: ForcerIn | None = None, user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    """Relancer l'analyse, ou la forcer (radiologue, avec motif) malgré une qualité insuffisante."""
    ex = _examen(db, exam_id, user)
    if ex.statut in ("valide", "modifie", "rejete", "annule", "en_analyse"):
        raise HTTPException(409, "Analyse impossible dans l'état actuel de l'examen")
    forcer = ex.statut == "qualite_insuffisante"
    if forcer:
        if not has_role(user, "radiologue"):
            raise HTTPException(403, "Seul un radiologue peut forcer l'analyse d'une image refusée")
        if body is None:
            raise HTTPException(400, "Motif obligatoire pour forcer l'analyse")
        ex.analyse_forcee = True
        ex.motif_force = body.motif
    ex.analyse_demandee = True
    ex.statut = "recu"
    db.commit()
    audit.log(db, "analyse_forcee" if forcer else "analyse_relancee", user=user, objet=f"examen:{ex.numero}",
              details={"motif": body.motif} if forcer and body else {})
    file_analyses.soumettre(ex.id, forcer=forcer)
    return {"ok": True}


@router.post("/examens/{exam_id}/poursuivre")
def poursuivre(exam_id: int, user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    """Poursuivre malgré un verdict « Limite » (l'analyse a déjà été produite) : simple trace."""
    ex = _examen(db, exam_id, user)
    audit.log(db, "qualite_limite_acceptee", user=user, objet=f"examen:{ex.numero}")
    return {"ok": True}


# ---- P07 Poste de lecture ---------------------------------------------------------

@router.get("/examens/{exam_id}")
def detail(exam_id: int, request: Request, user: Utilisateur = Depends(require_roles(*CLINIQUE, "referent_ia")), db: Session = Depends(get_db)):
    ex = _examen(db, exam_id, user)
    masque, perso = _masque_aveugle(db, ex, user)
    audit.log(db, "consultation_examen", user=user, objet=f"examen:{ex.numero}", adresse=client_ip(request))
    return examen_detail(ex, user, masque, perso)


@router.get("/examens/{exam_id}/image")
def image(exam_id: int, user: Utilisateur = Depends(require_roles(*CLINIQUE, "referent_ia", "chercheur")), db: Session = Depends(get_db)):
    ex = _examen(db, exam_id, user)
    if not ex.image_path:
        raise HTTPException(404, "Pas d'image")
    return FileResponse(abs_path(ex.image_path), media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.get("/analyses/{analyse_id}/carte/{classe}")
def carte(analyse_id: int, classe: str, user: Utilisateur = Depends(require_roles(*CLINIQUE, "referent_ia")), db: Session = Depends(get_db)):
    from ..models import Analyse

    a = db.get(Analyse, analyse_id)
    if a is None:
        raise HTTPException(404, "Analyse introuvable")
    ex = _examen(db, a.examen_id, user)
    masque, _ = _masque_aveugle(db, ex, user)
    if masque:
        raise HTTPException(403, "Lecture en aveugle : saisissez d'abord votre impression")
    rel = (a.resultats.get("explications") or {}).get(classe)
    if not rel:
        raise HTTPException(404, "Pas de carte d'attention pour cette classe")
    return FileResponse(abs_path(rel), media_type="image/png")


class AssignIn(BaseModel):
    utilisateur_id: int | None = None


@router.post("/examens/{exam_id}/assigner")
def assigner(exam_id: int, body: AssignIn, user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    ex = _examen(db, exam_id, user)
    cible = body.utilisateur_id or user.id
    ex.assigne_id = cible
    db.commit()
    audit.log(db, "examen_assigne", user=user, objet=f"examen:{ex.numero}", details={"assigne": cible})
    hub.publish({"type": "examen", "id": ex.id, "statut": ex.statut})
    return {"ok": True}


class AnnulerIn(BaseModel):
    motif: str = Field(min_length=5, max_length=500)


@router.post("/examens/{exam_id}/annuler")
def annuler(exam_id: int, body: AnnulerIn, user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    ex = _examen(db, exam_id, user)
    if ex.statut in ("valide", "modifie", "rejete"):
        # Aucune suppression d'examen validé ; l'annulation reste possible, motivée et tracée.
        if not has_role(user, *VALIDEURS):
            raise HTTPException(403, "Seul un médecin ou radiologue peut annuler un examen validé")
    ex.statut = "annule"
    ex.motif_annulation = body.motif
    db.commit()
    audit.log(db, "examen_annule", user=user, objet=f"examen:{ex.numero}", details={"motif": body.motif})
    hub.publish({"type": "examen", "id": ex.id, "statut": ex.statut})
    return {"ok": True}


class LectureAveugleIn(BaseModel):
    impression: str = Field(min_length=3, max_length=2000)
    classes: list[str] = Field(default_factory=list)


@router.post("/examens/{exam_id}/lecture-aveugle")
def lecture_aveugle(exam_id: int, body: LectureAveugleIn, user: Utilisateur = Depends(require_roles("radiologue")), db: Session = Depends(get_db)):
    ex = _examen(db, exam_id, user)
    db.add(LectureAveugle(examen_id=ex.id, utilisateur_id=user.id, impression=body.impression,
                          classes=[c for c in body.classes if c in CLASSES]))
    db.commit()
    audit.log(db, "lecture_aveugle_saisie", user=user, objet=f"examen:{ex.numero}")
    return {"ok": True}


class ValidationIn(BaseModel):
    decision: str = Field(pattern="^(confirmer|modifier|rejeter)$")
    conclusion: str = Field(min_length=3, max_length=4000)
    conduite: str = Field(default="", max_length=1000)
    motif_rejet: str | None = Field(default=None, max_length=1000)
    classes: list[str] | None = None
    priorite: str | None = None
    zones: list[dict] | None = None


@router.post("/examens/{exam_id}/validation")
def valider(exam_id: int, body: ValidationIn, request: Request, user: Utilisateur = Depends(require_roles(*VALIDEURS)), db: Session = Depends(get_db)):
    ex = _examen(db, exam_id, user)
    if ex.statut in ("en_analyse", "annule"):
        raise HTTPException(409, "Examen non validable dans son état actuel")
    if ex.statut == "recu" and ex.analyse_demandee:
        raise HTTPException(409, "Analyse en attente : patientez ou lisez sans IA")
    masque, perso = _masque_aveugle(db, ex, user)
    if masque:
        raise HTTPException(409, "Lecture en aveugle : saisissez d'abord votre première impression")
    analyse = ex.analyses[-1] if ex.analyses else None
    if body.decision == "confirmer" and (analyse is None or analyse.abstention):
        raise HTTPException(400, "Aucune analyse IA exploitable à confirmer : modifiez (lecture humaine) ou rejetez")
    if body.decision == "rejeter" and not (body.motif_rejet and body.motif_rejet.strip()):
        raise HTTPException(400, "Motif obligatoire pour rejeter l'analyse")

    corrections = {}
    if body.decision == "modifier":
        corrections = {
            "classes": [c for c in (body.classes or []) if c in CLASSES],
            "priorite": body.priorite if body.priorite in ("urgent", "prioritaire", "standard") else None,
            "zones": (body.zones or [])[:20],
            "classes_ia": analyse.au_dessus if analyse else [],
        }
    version = len(ex.validations) + 1
    v = Validation(
        examen_id=ex.id,
        analyse_id=analyse.id if analyse else None,
        decision={"confirmer": "valide", "modifier": "modifie", "rejeter": "rejete"}[body.decision],
        corrections=corrections,
        conclusion=body.conclusion.strip(),
        conduite=body.conduite.strip(),
        motif_rejet=body.motif_rejet if body.decision == "rejeter" else None,
        valideur_id=user.id,
        version=version,
        lecture_aveugle=perso and {k: (v if k != "cree_le" else str(v)) for k, v in perso.items()},
    )
    db.add(v)
    ex.statut = v.decision
    ex.valide_le = datetime.now(timezone.utc)
    if corrections.get("priorite"):
        ex.priorite = corrections["priorite"]
    db.flush()
    db.refresh(ex)
    rapport = reports.generer(db, ex, v)
    db.commit()
    audit.log(db, "validation", user=user, objet=f"examen:{ex.numero}", adresse=client_ip(request),
              details={"decision": v.decision, "version": version, "rapport": rapport.version})
    hub.publish({"type": "examen", "id": ex.id, "statut": ex.statut, "priorite": ex.priorite})
    return {"ok": True, "rapport_version": rapport.version}


# ---- P09 Rapport ------------------------------------------------------------------

@router.get("/examens/{exam_id}/rapport.pdf")
def rapport_pdf(
    exam_id: int,
    request: Request,
    version: int | None = Query(None),
    impression: bool = False,
    user: Utilisateur = Depends(require_roles(*CLINIQUE)),
    db: Session = Depends(get_db),
):
    ex = _examen(db, exam_id, user)
    if not ex.rapports:
        raise HTTPException(409, "Aucun rapport final : l'analyse doit d'abord être validée par un médecin ou un radiologue.")
    r = next((x for x in ex.rapports if x.version == version), None) if version else ex.rapports[-1]
    if r is None:
        raise HTTPException(404, "Version introuvable")
    audit.log(db, "rapport_imprime" if impression else "rapport_telecharge", user=user, objet=f"examen:{ex.numero}",
              adresse=client_ip(request), details={"version": r.version})
    nom = f"AfriCXR_{ex.numero}_v{r.version}.pdf"
    return FileResponse(abs_path(r.fichier), media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{nom}"'})


@router.post("/examens/{exam_id}/rapport/orthanc")
def envoyer_orthanc(exam_id: int, user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    ex = _examen(db, exam_id, user)
    if not ex.rapports:
        raise HTTPException(409, "Aucun rapport final")
    r = ex.rapports[-1]
    ok = reports.exporter_orthanc(ex, abs_path(r.fichier).read_bytes(), r.version)
    r.envoye_orthanc = r.envoye_orthanc or ok
    db.commit()
    audit.log(db, "rapport_envoye_orthanc", user=user, objet=f"examen:{ex.numero}", details={"succes": ok})
    if not ok:
        raise HTTPException(503, "Orthanc indisponible ou non configuré (AFRICXR_ORTHANC_URL)")
    return {"ok": True}
