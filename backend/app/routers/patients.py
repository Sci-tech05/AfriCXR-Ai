"""P03 Patients et P04 Dossier patient."""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit
from ..db import get_db
from ..models import JournalAudit, Patient, Utilisateur
from ..security import client_ip, decrypt_identity, encrypt_identity, require_roles
from ..serial import examen_resume, patient_dict

router = APIRouter(prefix="/api/patients", tags=["patients"])
CLINIQUE = ("medecin", "radiologue", "personnel")


def nouveau_pseudonyme(db: Session) -> str:
    while True:
        p = f"PAT-{secrets.token_hex(3).upper()}"
        if not db.scalar(select(Patient.id).where(Patient.pseudonyme == p)):
            return p


class PatientIn(BaseModel):
    nom: str = Field(min_length=1, max_length=120)
    prenom: str = Field(default="", max_length=120)
    numero_dossier: str = Field(default="", max_length=60)
    sexe: str = Field(pattern="^[FM]$")
    date_naissance: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    antecedents: dict = Field(default_factory=dict)


def creer_patient(db: Session, body: PatientIn, user: Utilisateur) -> Patient:
    p = Patient(
        etablissement_id=user.etablissement_id,
        pseudonyme=nouveau_pseudonyme(db),
        identite_chiffree=encrypt_identity(
            {"nom": body.nom.strip(), "prenom": body.prenom.strip(), "numero_dossier": body.numero_dossier.strip()}
        ),
        sexe=body.sexe,
        date_naissance=body.date_naissance,
        antecedents={k: v for k, v in body.antecedents.items() if k in ("tb", "vih", "contact_tb", "autres")},
    )
    db.add(p)
    db.flush()
    audit.log(db, "patient_cree", user=user, objet=f"patient:{p.pseudonyme}", commit=False)
    return p


@router.get("")
def rechercher(q: str = "", user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    """Recherche par nom, n° de dossier ou pseudonyme.

    Les identités étant chiffrées, la recherche nominative déchiffre en mémoire
    (volume d'un centre de santé) ; rien n'est stocké en clair.
    """
    from ..models import Examen

    derniers = dict(
        db.execute(select(Examen.patient_id, func.max(Examen.date)).group_by(Examen.patient_id)).all()
    )
    patients = db.scalars(select(Patient).where(Patient.etablissement_id == user.etablissement_id)).all()
    terme = q.strip().lower()
    out = []
    for p in patients:
        if terme:
            ident = decrypt_identity(p.identite_chiffree)
            hay = " ".join([p.pseudonyme, ident.get("nom", ""), ident.get("prenom", ""), ident.get("numero_dossier", "")]).lower()
            if terme not in hay:
                continue
        out.append(patient_dict(p, user, derniers.get(p.id)))
    out.sort(key=lambda d: (d["dernier_examen"] is None, -(d["dernier_examen"].timestamp() if d["dernier_examen"] else 0)))
    return out[:200]


@router.post("")
def creer(body: PatientIn, user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    p = creer_patient(db, body, user)
    db.commit()
    return patient_dict(p, user)


@router.get("/{patient_id}")
def dossier(patient_id: int, request: Request, user: Utilisateur = Depends(require_roles(*CLINIQUE)), db: Session = Depends(get_db)):
    p = db.get(Patient, patient_id)
    if p is None or p.etablissement_id != user.etablissement_id:
        raise HTTPException(404, "Patient introuvable")
    audit.log(db, "consultation_dossier", user=user, objet=f"patient:{p.pseudonyme}", adresse=client_ip(request))

    # Chronologie horodatée : examens, analyses, validations, rapports, téléchargements.
    evenements = []
    numeros = {}
    for ex in p.examens:
        numeros[f"examen:{ex.numero}"] = ex
        evenements.append({"date": ex.cree_le, "type": "examen", "texte": f"Examen {ex.numero} créé ({ex.source})", "examen_id": ex.id})
        for a in ex.analyses:
            evenements.append({"date": a.cree_le, "type": "analyse", "texte": f"Analyse IA {a.modele_nom} v{a.modele_version} — {a.message}", "examen_id": ex.id})
        for v in ex.validations:
            libelle = {"valide": "Validé", "modifie": "Modifié", "rejete": "Rejeté"}[v.decision]
            evenements.append({"date": v.cree_le, "type": "validation", "texte": f"{libelle} par {v.valideur.nom} (version {v.version})", "examen_id": ex.id})
        for r in ex.rapports:
            evenements.append({"date": r.cree_le, "type": "rapport", "texte": f"Rapport v{r.version} généré ({'remplacé' if r.statut == 'remplace' else 'final'})", "examen_id": ex.id})
        if ex.statut == "annule":
            evenements.append({"date": ex.cree_le, "type": "annulation", "texte": f"Examen {ex.numero} annulé : {ex.motif_annulation}", "examen_id": ex.id})
    if numeros:
        dl = db.scalars(
            select(JournalAudit).where(
                JournalAudit.objet.in_(list(numeros.keys())),
                JournalAudit.action.in_(("rapport_telecharge", "rapport_imprime")),
            )
        ).all()
        for j in dl:
            ex = numeros[j.objet]
            evenements.append({"date": j.date, "type": "telechargement", "texte": f"Rapport {ex.numero} {'imprimé' if j.action == 'rapport_imprime' else 'téléchargé'} par {j.utilisateur_nom}", "examen_id": ex.id})
    evenements.sort(key=lambda e: e["date"], reverse=True)
    return {
        "patient": patient_dict(p, user),
        "examens": [examen_resume(ex, user) | {"a_image": bool(ex.image_path)} for ex in p.examens],
        "chronologie": evenements,
    }
