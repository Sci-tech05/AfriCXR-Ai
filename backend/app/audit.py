from typing import Any

from sqlalchemy.orm import Session

from .models import JournalAudit, Utilisateur


def log(
    db: Session,
    action: str,
    user: Utilisateur | None = None,
    objet: str | None = None,
    details: dict[str, Any] | None = None,
    adresse: str | None = None,
    technique: bool = False,
    commit: bool = True,
) -> None:
    """Ajoute un événement au journal d'audit (ajout seul)."""
    db.add(
        JournalAudit(
            utilisateur_id=user.id if user else None,
            utilisateur_nom=user.nom if user else None,
            action=action,
            objet=objet,
            details=details or {},
            adresse=adresse,
            technique=technique,
        )
    )
    if commit:
        db.commit()
