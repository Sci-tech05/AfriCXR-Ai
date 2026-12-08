"""Moteur de décision et triage (spécifications §10).

Règles explicites et paramétrables, appliquées dans l'ordre après chaque analyse.
Le libellé « Standard » ne signifie jamais « normal ».
"""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CLASSES, Seuil

# Seuil d'incertitude au-delà duquel l'IA s'abstient.
SEUIL_INCERTITUDE = 0.30

# Ordre de tri de la file de travail.
PRIORITE_ORDRE = {
    "urgent": 0,
    "prioritaire": 1,
    "non_concluant": 2,
    "qualite_insuffisante": 3,
    "standard": 4,
    None: 5,
}

LIBELLES_CLASSES = {
    "tuberculose": "Tuberculose",
    "pneumonie": "Pneumonie",
    "opacite_pulmonaire": "Opacité pulmonaire",
    "epanchement_pleural": "Épanchement pleural",
    "pneumothorax": "Pneumothorax",
    "cardiomegalie": "Cardiomégalie",
}


CODES_CLASSES = {
    "tuberculose": "TB",
    "pneumonie": "PNM",
    "opacite_pulmonaire": "OPA",
    "epanchement_pleural": "EPL",
    "pneumothorax": "PTX",
    "cardiomegalie": "CMG",
}


@dataclass
class Decision:
    priorite: str
    regle: int
    message: str


def evaluer(qualite: str, abstention: bool, au_dessus: set[str]) -> Decision:
    if qualite == "insuffisante":
        return Decision("qualite_insuffisante", 1, "Nouvelle acquisition recommandée")
    if abstention:
        return Decision("non_concluant", 2, "Analyse non concluante — lecture humaine requise")
    if "pneumothorax" in au_dessus:
        return Decision("urgent", 3, "Suspicion de pneumothorax — lecture immédiate")
    if "tuberculose" in au_dessus:
        return Decision("prioritaire", 4, "Suspicion de TB — orienter vers un test de confirmation")
    if au_dessus & {"pneumonie", "epanchement_pleural"}:
        return Decision("prioritaire", 5, "Anomalie suspectée — lecture à prioriser")
    if au_dessus:
        # Autres classes (opacité, cardiomégalie) : signalées, lecture à prioriser.
        return Decision("prioritaire", 5, "Anomalie suspectée — lecture à prioriser")
    return Decision("standard", 6, "Pas d'anomalie suspectée par l'IA — validation requise")


def seuils_actifs(db: Session) -> dict[str, dict]:
    rows = db.scalars(select(Seuil).where(Seuil.statut == "actif")).all()
    out = {r.classe: {"valeur": r.valeur, "version": r.version} for r in rows}
    for c in CLASSES:
        out.setdefault(c, {"valeur": 0.5, "version": "defaut"})
    return out


def niveau_confiance(incertitude: float | None) -> str | None:
    if incertitude is None:
        return None
    if incertitude < 0.12:
        return "elevee"
    if incertitude < 0.22:
        return "moderee"
    return "faible"
