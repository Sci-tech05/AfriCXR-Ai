"""Authentification, sessions, contrôle d'accès par rôle et chiffrement des identités."""
import json
from datetime import datetime, timedelta, timezone

import bcrypt
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import Utilisateur

ALGO = "HS256"
_fernet = Fernet(settings.identity_key.encode())
_bearer = HTTPBearer(auto_error=False)


# ---- Mots de passe ---------------------------------------------------------------

def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def password_is_strong(pw: str) -> bool:
    return (
        len(pw) >= 10
        and any(c.isdigit() for c in pw)
        and any(c.isalpha() for c in pw)
        and any(c.isupper() for c in pw)
    )


# ---- Identités chiffrées ----------------------------------------------------------

def encrypt_identity(data: dict) -> str:
    return _fernet.encrypt(json.dumps(data, ensure_ascii=False).encode()).decode()


def decrypt_identity(token: str) -> dict:
    return json.loads(_fernet.decrypt(token.encode()).decode())


# ---- Jetons de session ----------------------------------------------------------

def create_token(user: Utilisateur, kind: str = "session", minutes: int | None = None) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes or settings.session_minutes)
    return jwt.encode({"sub": str(user.id), "kind": kind, "exp": exp}, settings.secret_key, algorithm=ALGO)


def decode_token(token: str, kind: str = "session") -> int:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGO])
    except JWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expirée ou invalide") from exc
    if payload.get("kind") != kind:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton invalide")
    return int(payload["sub"])


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Utilisateur:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentification requise")
    user = db.get(Utilisateur, decode_token(creds.credentials))
    if user is None or not user.actif:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Compte inactif")
    return user


def require_roles(*roles: str):
    allowed = set(roles)

    def dep(user: Utilisateur = Depends(get_current_user)) -> Utilisateur:
        if not allowed.intersection(user.roles):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Action non autorisée pour votre rôle")
        return user

    return dep


def has_role(user: Utilisateur, *roles: str) -> bool:
    return bool(set(roles).intersection(user.roles))


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None
