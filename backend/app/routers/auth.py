"""P01 Connexion et P16 Mon profil."""
from datetime import datetime, timedelta, timezone

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..db import get_db
from ..models import Etablissement, JournalAudit, Utilisateur
from ..security import (
    client_ip,
    create_token,
    decode_token,
    get_current_user,
    hash_password,
    password_is_strong,
    verify_password,
)
from ..serial import user_complet

router = APIRouter(prefix="/api/auth", tags=["auth"])


class ConnexionIn(BaseModel):
    identifiant: str
    mot_de_passe: str


class TotpIn(BaseModel):
    jeton: str
    code: str


def _session(user: Utilisateur, db: Session) -> dict:
    etab = db.get(Etablissement, user.etablissement_id)
    return {
        "jeton": create_token(user),
        "expire_minutes": settings.session_minutes,
        "utilisateur": user_complet(user),
        "etablissement": {"id": etab.id, "nom": etab.nom} if etab else None,
    }


@router.get("/etablissement")
def etablissement_public(db: Session = Depends(get_db)):
    """Nom de l'établissement affiché sur la page de connexion (sans authentification)."""
    etab = db.scalars(select(Etablissement)).first()
    return {"nom": etab.nom if etab else "AfriCXR-AI", "a_logo": bool(etab and etab.logo_path)}


@router.post("/connexion")
def connexion(body: ConnexionIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    user = db.scalars(select(Utilisateur).where(Utilisateur.identifiant == body.identifiant.strip().lower())).first()
    now = datetime.now(timezone.utc)
    if user is None:
        audit.log(db, "connexion_echec", objet=f"identifiant:{body.identifiant[:60]}", adresse=ip)
        raise HTTPException(401, "Identifiant ou mot de passe incorrect")
    if user.verrouille_jusqua and user.verrouille_jusqua.replace(tzinfo=timezone.utc) > now:
        audit.log(db, "connexion_refus_verrou", user=user, adresse=ip)
        raise HTTPException(423, "Compte temporairement verrouillé après plusieurs échecs. Réessayez plus tard ou contactez l'administrateur.")
    if not user.actif:
        raise HTTPException(403, "Compte désactivé")
    if not verify_password(body.mot_de_passe, user.password_hash):
        user.echecs_connexion += 1
        if user.echecs_connexion >= settings.max_login_failures:
            user.verrouille_jusqua = now + timedelta(minutes=settings.lockout_minutes)
            user.echecs_connexion = 0
        db.commit()
        audit.log(db, "connexion_echec", user=user, adresse=ip)
        raise HTTPException(401, "Identifiant ou mot de passe incorrect")
    user.echecs_connexion = 0
    user.verrouille_jusqua = None
    db.commit()
    if user.totp_actif:
        return {"second_facteur": True, "jeton_temporaire": create_token(user, kind="totp", minutes=5)}
    audit.log(db, "connexion", user=user, adresse=ip)
    return _session(user, db)


@router.post("/totp")
def totp(body: TotpIn, request: Request, db: Session = Depends(get_db)):
    user = db.get(Utilisateur, decode_token(body.jeton, kind="totp"))
    if not user or not user.totp_secret or not pyotp.TOTP(user.totp_secret).verify(body.code, valid_window=1):
        raise HTTPException(401, "Code de vérification incorrect")
    audit.log(db, "connexion", user=user, adresse=client_ip(request), details={"second_facteur": True})
    return _session(user, db)


@router.post("/renouveler")
def renouveler(user: Utilisateur = Depends(get_current_user)):
    """Prolonge la session tant que l'utilisateur est actif (expiration après inactivité)."""
    return {"jeton": create_token(user), "expire_minutes": settings.session_minutes}


@router.post("/deconnexion")
def deconnexion(request: Request, user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    audit.log(db, "deconnexion", user=user, adresse=client_ip(request))
    return {"ok": True}


@router.get("/moi")
def moi(user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    return _session(user, db) | {"jeton": None}


# ---- P16 Mon profil --------------------------------------------------------------

class ProfilIn(BaseModel):
    signature: str | None = None
    preferences: dict | None = None


@router.patch("/profil")
def maj_profil(body: ProfilIn, user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.signature is not None:
        user.signature = body.signature[:200]
    if body.preferences is not None:
        prefs = dict(user.preferences or {})
        for k in ("lecture_aveugle", "langue"):
            if k in body.preferences:
                prefs[k] = body.preferences[k]
        user.preferences = prefs
    db.commit()
    audit.log(db, "profil_modifie", user=user)
    return user_complet(user)


class MdpIn(BaseModel):
    actuel: str
    nouveau: str


@router.post("/mot-de-passe")
def changer_mdp(body: MdpIn, user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.actuel, user.password_hash):
        raise HTTPException(400, "Mot de passe actuel incorrect")
    if not password_is_strong(body.nouveau):
        raise HTTPException(400, "Mot de passe trop faible : 10 caractères minimum, avec majuscule, lettre et chiffre.")
    user.password_hash = hash_password(body.nouveau)
    user.doit_changer_mdp = False
    db.commit()
    audit.log(db, "mot_de_passe_change", user=user)
    return {"ok": True}


@router.post("/totp/preparer")
def totp_preparer(user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    secret = pyotp.random_base32()
    user.totp_secret = secret
    user.totp_actif = False
    db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.identifiant, issuer_name="AfriCXR-AI")
    return {"secret": secret, "uri": uri}


class CodeIn(BaseModel):
    code: str


@router.post("/totp/activer")
def totp_activer(body: CodeIn, user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.totp_secret or not pyotp.TOTP(user.totp_secret).verify(body.code, valid_window=1):
        raise HTTPException(400, "Code incorrect")
    user.totp_actif = True
    db.commit()
    audit.log(db, "second_facteur_active", user=user)
    return {"ok": True}


@router.post("/totp/desactiver")
def totp_desactiver(user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    user.totp_actif = False
    user.totp_secret = None
    db.commit()
    audit.log(db, "second_facteur_desactive", user=user)
    return {"ok": True}


@router.get("/historique-connexions")
def historique(user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(JournalAudit)
        .where(JournalAudit.utilisateur_id == user.id, JournalAudit.action.in_(("connexion", "connexion_echec", "deconnexion")))
        .order_by(JournalAudit.id.desc())
        .limit(30)
    ).all()
    return [{"date": r.date, "action": r.action, "adresse": r.adresse} for r in rows]
