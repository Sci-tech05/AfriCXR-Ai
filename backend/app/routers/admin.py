"""P11 Administration, P12 Modèles IA, P14 Journal d'audit."""
import csv
import hashlib
import io
import json
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..db import get_db
from ..imaging import abs_path, rel_path
from ..models import CLASSES, ROLES, Etablissement, JournalAudit, ModeleIA, Seuil, Utilisateur
from ..security import client_ip, get_current_user, has_role, hash_password, password_is_strong, require_roles
from ..serial import user_complet
from ..triage import CODES_CLASSES

router = APIRouter(prefix="/api/admin", tags=["admin"])


# ---- Utilisateurs -----------------------------------------------------------------

class UtilisateurIn(BaseModel):
    identifiant: str = Field(min_length=3, max_length=120)
    nom: str = Field(min_length=2, max_length=120)
    fonction: str = ""
    roles: list[str]
    mot_de_passe: str


class UtilisateurMaj(BaseModel):
    nom: str | None = None
    fonction: str | None = None
    roles: list[str] | None = None
    actif: bool | None = None


@router.get("/utilisateurs")
def utilisateurs(user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Utilisateur).where(Utilisateur.etablissement_id == user.etablissement_id).order_by(Utilisateur.nom)).all()
    return [user_complet(u) for u in rows]


@router.get("/valideurs")
def valideurs(user: Utilisateur = Depends(get_current_user), db: Session = Depends(get_db)):
    """Liste courte des professionnels (filtres de la file, assignation)."""
    rows = db.scalars(select(Utilisateur).where(Utilisateur.etablissement_id == user.etablissement_id, Utilisateur.actif.is_(True))).all()
    return [{"id": u.id, "nom": u.nom, "roles": u.roles} for u in rows if set(u.roles) & {"medecin", "radiologue", "personnel"}]


@router.post("/utilisateurs")
def creer_utilisateur(body: UtilisateurIn, user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    roles = [r for r in body.roles if r in ROLES]
    if not roles:
        raise HTTPException(400, "Au moins un rôle valide est requis")
    if not password_is_strong(body.mot_de_passe):
        raise HTTPException(400, "Mot de passe trop faible : 10 caractères minimum, avec majuscule, lettre et chiffre.")
    ident = body.identifiant.strip().lower()
    if db.scalar(select(Utilisateur.id).where(Utilisateur.identifiant == ident)):
        raise HTTPException(409, "Identifiant déjà utilisé")
    u = Utilisateur(etablissement_id=user.etablissement_id, identifiant=ident, nom=body.nom, fonction=body.fonction,
                    roles=roles, password_hash=hash_password(body.mot_de_passe), doit_changer_mdp=True)
    db.add(u)
    db.commit()
    audit.log(db, "utilisateur_cree", user=user, objet=f"utilisateur:{u.identifiant}", details={"roles": roles})
    return user_complet(u)


@router.patch("/utilisateurs/{uid}")
def maj_utilisateur(uid: int, body: UtilisateurMaj, user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    u = db.get(Utilisateur, uid)
    if u is None or u.etablissement_id != user.etablissement_id:
        raise HTTPException(404, "Utilisateur introuvable")
    changes = body.model_dump(exclude_none=True)
    if "roles" in changes:
        changes["roles"] = [r for r in changes["roles"] if r in ROLES]
        if u.id == user.id and "admin" not in changes["roles"]:
            raise HTTPException(400, "Vous ne pouvez pas retirer votre propre rôle administrateur")
    if changes.get("actif") is False and u.id == user.id:
        raise HTTPException(400, "Vous ne pouvez pas désactiver votre propre compte")
    for k, v in changes.items():
        setattr(u, k, v)
    db.commit()
    audit.log(db, "utilisateur_modifie", user=user, objet=f"utilisateur:{u.identifiant}", details=changes)
    return user_complet(u)


@router.post("/utilisateurs/{uid}/reinitialiser")
def reinitialiser(uid: int, user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """Réinitialisation par l'administrateur (le centre peut être hors ligne)."""
    u = db.get(Utilisateur, uid)
    if u is None or u.etablissement_id != user.etablissement_id:
        raise HTTPException(404, "Utilisateur introuvable")
    temp = "Tmp-" + secrets.token_urlsafe(8) + "9"
    u.password_hash = hash_password(temp)
    u.doit_changer_mdp = True
    u.echecs_connexion = 0
    u.verrouille_jusqua = None
    db.commit()
    audit.log(db, "mot_de_passe_reinitialise", user=user, objet=f"utilisateur:{u.identifiant}")
    return {"mot_de_passe_temporaire": temp}


# ---- Établissement & paramètres ---------------------------------------------------

class EtabIn(BaseModel):
    nom: str | None = None
    adresse: str | None = None
    agrement: str | None = None
    entete_rapport: str | None = None
    pied_rapport: str | None = None
    parametres: dict | None = None


def etab_dict(e: Etablissement) -> dict:
    return {
        "id": e.id, "nom": e.nom, "adresse": e.adresse, "agrement": e.agrement,
        "entete_rapport": e.entete_rapport, "pied_rapport": e.pied_rapport,
        "a_logo": bool(e.logo_path), "parametres": e.parametres or {},
        "recherche_active": e.recherche_active, "avis_ethique_ref": e.avis_ethique_ref,
        "session_minutes": settings.session_minutes, "max_upload_mb": settings.max_upload_mb,
    }


@router.get("/etablissement")
def get_etab(user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    return etab_dict(db.get(Etablissement, user.etablissement_id))


@router.patch("/etablissement")
def maj_etab(body: EtabIn, user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    e = db.get(Etablissement, user.etablissement_id)
    changes = body.model_dump(exclude_none=True)
    params = changes.pop("parametres", None)
    for k, v in changes.items():
        setattr(e, k, v)
    if params is not None:
        merged = dict(e.parametres or {})
        merged.update({k: v for k, v in params.items() if k in ("conservation_annees", "sauvegarde_planification", "sauvegarde_dernier_test")})
        e.parametres = merged
    db.commit()
    audit.log(db, "etablissement_modifie", user=user, details=list(changes) + (["parametres"] if params else []))
    return etab_dict(e)


@router.post("/etablissement/logo")
async def logo(fichier: UploadFile = File(...), user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    from PIL import Image

    data = await fichier.read()
    try:
        img = Image.open(io.BytesIO(data)).convert("RGBA")
    except Exception as exc:
        raise HTTPException(400, "Image de logo illisible") from exc
    img.thumbnail((400, 400))
    path = settings.storage_dir / "etablissement" / "logo.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, format="PNG")
    e = db.get(Etablissement, user.etablissement_id)
    e.logo_path = rel_path(path)
    db.commit()
    audit.log(db, "logo_modifie", user=user)
    return {"ok": True}


@router.get("/etablissement/logo", include_in_schema=False)
def get_logo(db: Session = Depends(get_db)):
    e = db.scalars(select(Etablissement)).first()
    if not e or not e.logo_path:
        raise HTTPException(404)
    return FileResponse(abs_path(e.logo_path), media_type="image/png")


class RechercheIn(BaseModel):
    active: bool
    avis_ethique_ref: str | None = None


@router.post("/recherche")
def activer_recherche(body: RechercheIn, user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    e = db.get(Etablissement, user.etablissement_id)
    if body.active and not (body.avis_ethique_ref and body.avis_ethique_ref.strip()):
        raise HTTPException(400, "La référence de l'avis du comité d'éthique est obligatoire")
    e.recherche_active = body.active
    e.avis_ethique_ref = body.avis_ethique_ref if body.active else e.avis_ethique_ref
    db.commit()
    audit.log(db, "module_recherche", user=user, details={"active": body.active, "avis": body.avis_ethique_ref})
    return etab_dict(e)


@router.post("/sauvegardes/lancer")
def sauvegarde(user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """Sauvegarde locale de la base (SQLite) et liste des fichiers ; en production, script Edge dédié."""
    import shutil

    dest = settings.storage_dir.parent / "sauvegardes" / datetime.now().strftime("%Y%m%d-%H%M%S")
    dest.mkdir(parents=True, exist_ok=True)
    if settings.database_url.startswith("sqlite:///"):
        src = settings.database_url.removeprefix("sqlite:///")
        import sqlite3

        with sqlite3.connect(src) as s, sqlite3.connect(dest / "africxr.db") as d:
            s.backup(d)
    shutil.make_archive(str(dest / "stockage"), "zip", settings.storage_dir)
    e = db.get(Etablissement, user.etablissement_id)
    e.parametres = {**(e.parametres or {}), "derniere_sauvegarde": datetime.now(timezone.utc).isoformat()}
    db.commit()
    audit.log(db, "sauvegarde", user=user, details={"dossier": dest.name})
    return {"ok": True, "dossier": str(dest)}


# ---- Seuils locaux (double signature) ---------------------------------------------

class SeuilIn(BaseModel):
    classe: str
    valeur: float = Field(ge=0.01, le=0.99)
    objectif: str = Field(pattern="^(depistage_actif|triage)$")
    sensibilite_cible: float | None = Field(default=None, ge=0, le=1)
    specificite_cible: float | None = Field(default=None, ge=0, le=1)
    justification: str = Field(min_length=5)


def seuil_dict(s: Seuil, noms: dict[int, str]) -> dict:
    return {
        "id": s.id, "classe": s.classe, "valeur": s.valeur, "version": s.version, "objectif": s.objectif,
        "sensibilite_cible": s.sensibilite_cible, "specificite_cible": s.specificite_cible,
        "justification": s.justification, "statut": s.statut,
        "auteur": noms.get(s.auteur_id), "validateur": noms.get(s.validateur_id), "activateur": noms.get(s.activateur_id),
        "cree_le": s.cree_le, "active_le": s.active_le, "archive_le": s.archive_le,
    }


def _noms(db: Session) -> dict[int, str]:
    return dict(db.execute(select(Utilisateur.id, Utilisateur.nom)).all())


@router.get("/seuils")
def seuils(user: Utilisateur = Depends(require_roles("admin", "radiologue", "medecin", "referent_ia")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Seuil).order_by(Seuil.classe, Seuil.id.desc())).all()
    noms = _noms(db)
    return {"classes": list(CLASSES), "seuils": [seuil_dict(s, noms) for s in rows]}


@router.get("/seuils/courbe/{classe}")
def courbe(classe: str, user: Utilisateur = Depends(require_roles("admin", "medecin", "radiologue", "referent_ia")), db: Session = Depends(get_db)):
    """Sensibilité / spécificité selon le seuil, à partir des lectures validées du centre.

    Vérité de référence = décision du professionnel (classes retenues). Indicatif : la
    calibration officielle repose sur le protocole de validation locale (Blueprint §14).
    """
    from ..models import Analyse, Examen, Validation

    pts = []
    rows = db.execute(
        select(Analyse, Validation).join(Examen, Examen.id == Analyse.examen_id)
        .join(Validation, Validation.analyse_id == Analyse.id)
        .where(Analyse.abstention.is_(False))
    ).all()
    for a, v in rows:
        score = next((r["score"] for r in a.resultats.get("resultats", []) if r["classe"] == classe), None)
        if score is None:
            continue
        if v.decision == "valide":
            verite = classe in a.au_dessus
        elif v.decision == "modifie":
            verite = classe in (v.corrections or {}).get("classes", [])
        else:
            continue
        pts.append((score, verite))
    courbe = []
    pos = sum(1 for _, t in pts if t)
    neg = len(pts) - pos
    for i in range(5, 96, 5):
        s = i / 100
        tp = sum(1 for sc, t in pts if t and sc >= s)
        tn = sum(1 for sc, t in pts if not t and sc < s)
        courbe.append({"seuil": s, "sensibilite": tp / pos if pos else None, "specificite": tn / neg if neg else None})
    return {"n": len(pts), "positifs": pos, "negatifs": neg, "courbe": courbe}


@router.post("/seuils")
def proposer_seuil(body: SeuilIn, user: Utilisateur = Depends(require_roles("admin", "radiologue", "referent_ia")), db: Session = Depends(get_db)):
    if body.classe not in CLASSES:
        raise HTTPException(400, "Classe inconnue")
    count = len(db.scalars(select(Seuil.id).where(Seuil.classe == body.classe)).all())
    s = Seuil(classe=body.classe, valeur=round(body.valeur, 3), version=f"{CODES_CLASSES[body.classe]}-v{count + 1}",
              objectif=body.objectif, sensibilite_cible=body.sensibilite_cible, specificite_cible=body.specificite_cible,
              justification=body.justification, statut="propose", auteur_id=user.id)
    db.add(s)
    db.commit()
    audit.log(db, "seuil_propose", user=user, objet=f"seuil:{s.version}", details={"classe": s.classe, "valeur": s.valeur})
    return seuil_dict(s, _noms(db))


@router.post("/seuils/{sid}/valider-medical")
def valider_seuil(sid: int, user: Utilisateur = Depends(require_roles("medecin", "radiologue")), db: Session = Depends(get_db)):
    """Première signature : validation médicale, par un autre professionnel que l'auteur."""
    s = db.get(Seuil, sid)
    if s is None or s.statut != "propose":
        raise HTTPException(409, "Seuil non validable")
    if s.auteur_id == user.id:
        raise HTTPException(409, "La validation médicale doit être faite par une autre personne que l'auteur")
    s.statut = "valide_medical"
    s.validateur_id = user.id
    db.commit()
    audit.log(db, "seuil_valide_medical", user=user, objet=f"seuil:{s.version}")
    return seuil_dict(s, _noms(db))


@router.post("/seuils/{sid}/activer")
def activer_seuil(sid: int, user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """Seconde signature : activation par l'administrateur, après validation médicale."""
    s = db.get(Seuil, sid)
    if s is None or s.statut != "valide_medical":
        raise HTTPException(409, "Le seuil doit d'abord être validé par un médecin référent")
    now = datetime.now(timezone.utc)
    for old in db.scalars(select(Seuil).where(Seuil.classe == s.classe, Seuil.statut == "actif")).all():
        old.statut = "archive"
        old.archive_le = now
    s.statut = "actif"
    s.activateur_id = user.id
    s.active_le = now
    db.commit()
    audit.log(db, "seuil_active", user=user, objet=f"seuil:{s.version}", details={"classe": s.classe, "valeur": s.valeur})
    return seuil_dict(s, _noms(db))


@router.post("/seuils/{classe}/revenir")
def revenir_seuil(classe: str, user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """Revenir au seuil précédent (le dernier seuil archivé de la classe)."""
    actif = db.scalars(select(Seuil).where(Seuil.classe == classe, Seuil.statut == "actif")).first()
    prec = db.scalars(select(Seuil).where(Seuil.classe == classe, Seuil.statut == "archive", Seuil.active_le.is_not(None))
                      .order_by(Seuil.archive_le.desc())).first()
    if not actif or not prec:
        raise HTTPException(409, "Aucun seuil précédent")
    now = datetime.now(timezone.utc)
    actif.statut, actif.archive_le = "archive", now
    prec.statut, prec.active_le, prec.activateur_id = "actif", now, user.id
    db.commit()
    audit.log(db, "seuil_retour_arriere", user=user, objet=f"seuil:{prec.version}", details={"classe": classe})
    return {"ok": True}


# ---- P12 Modèles IA ---------------------------------------------------------------

def modele_dict(m: ModeleIA) -> dict:
    return {"id": m.id, "nom": m.nom, "version": m.version, "tache": m.tache, "carte": m.carte, "metriques": m.metriques,
            "statut": m.statut, "signature_ok": bool(m.signature), "installe_le": m.installe_le, "active_le": m.active_le,
            "accord_admin": m.accord_admin_id is not None}


@router.get("/modeles")
def modeles(user: Utilisateur = Depends(require_roles("referent_ia", "admin")), db: Session = Depends(get_db)):
    return [modele_dict(m) for m in db.scalars(select(ModeleIA).order_by(ModeleIA.tache, ModeleIA.id.desc())).all()]


@router.post("/modeles/installer")
async def installer(paquet: UploadFile = File(...), user: Utilisateur = Depends(require_roles("referent_ia")), db: Session = Depends(get_db)):
    """Installe un paquet de modèle signé (JSON : manifeste + signature Ed25519 de KcoMat).

    Un paquet non signé, ou dont la signature ne correspond pas à la clé publique
    configurée, est refusé.
    """
    raw = await paquet.read()
    try:
        pkg = json.loads(raw)
        manifeste, signature = pkg["manifeste"], pkg["signature"]
    except (ValueError, KeyError) as exc:
        raise HTTPException(400, "Paquet invalide : manifeste et signature attendus") from exc
    if not settings.model_signing_public_key:
        audit.log(db, "modele_refuse", user=user, details={"raison": "cle_publique_absente"})
        raise HTTPException(400, "Clé publique KcoMat non configurée : installation refusée")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(settings.model_signing_public_key)).verify(
            bytes.fromhex(signature), json.dumps(manifeste, sort_keys=True).encode())
    except (InvalidSignature, ValueError):
        audit.log(db, "modele_refuse", user=user, details={"raison": "signature_invalide", "nom": manifeste.get("nom")})
        raise HTTPException(400, "Signature invalide : paquet refusé")
    m = ModeleIA(nom=manifeste["nom"], version=manifeste["version"], tache=manifeste.get("tache", "classification"),
                 carte=manifeste.get("carte", {}), metriques=manifeste.get("metriques", {}),
                 signature=hashlib.sha256(bytes.fromhex(signature)).hexdigest(), statut="observation")
    db.add(m)
    db.commit()
    audit.log(db, "modele_installe", user=user, objet=f"modele:{m.nom}:{m.version}")
    return modele_dict(m)


@router.post("/modeles/{mid}/accord")
def accord(mid: int, user: Utilisateur = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    m = db.get(ModeleIA, mid)
    if m is None:
        raise HTTPException(404)
    m.accord_admin_id = user.id
    db.commit()
    audit.log(db, "modele_accord_admin", user=user, objet=f"modele:{m.nom}:{m.version}")
    return modele_dict(m)


class StatutIn(BaseModel):
    statut: str = Field(pattern="^(actif|observation|archive)$")


@router.post("/modeles/{mid}/statut")
def statut_modele(mid: int, body: StatutIn, user: Utilisateur = Depends(require_roles("referent_ia")), db: Session = Depends(get_db)):
    m = db.get(ModeleIA, mid)
    if m is None:
        raise HTTPException(404)
    if body.statut == "actif":
        if m.accord_admin_id is None:
            raise HTTPException(409, "Accord de l'administrateur requis avant activation")
        for o in db.scalars(select(ModeleIA).where(ModeleIA.tache == m.tache, ModeleIA.statut == "actif")).all():
            o.statut = "archive"
        m.active_le = datetime.now(timezone.utc)
    m.statut = body.statut
    if body.statut != "actif":
        m.accord_admin_id = None if body.statut == "archive" else m.accord_admin_id
    db.commit()
    audit.log(db, "modele_statut", user=user, objet=f"modele:{m.nom}:{m.version}", details={"statut": body.statut})
    return modele_dict(m)


@router.post("/modeles/{tache}/revenir")
def revenir_modele(tache: str, user: Utilisateur = Depends(require_roles("referent_ia")), db: Session = Depends(get_db)):
    actif = db.scalars(select(ModeleIA).where(ModeleIA.tache == tache, ModeleIA.statut == "actif")).first()
    prec = db.scalars(select(ModeleIA).where(ModeleIA.tache == tache, ModeleIA.statut == "archive", ModeleIA.active_le.is_not(None))
                      .order_by(ModeleIA.active_le.desc())).first()
    if not actif or not prec:
        raise HTTPException(409, "Aucune version précédente")
    actif.statut = "archive"
    prec.statut = "actif"
    prec.active_le = datetime.now(timezone.utc)
    db.commit()
    audit.log(db, "modele_retour_arriere", user=user, objet=f"modele:{prec.nom}:{prec.version}")
    return {"ok": True}


# ---- P14 Journal d'audit ----------------------------------------------------------

@router.get("/audit")
def journal(
    action: str | None = None,
    utilisateur: str | None = None,
    objet: str | None = None,
    du: str | None = None,
    au: str | None = None,
    limite: int = 300,
    format: str = "json",
    request: Request = None,
    user: Utilisateur = Depends(require_roles("admin", "referent_ia")),
    db: Session = Depends(get_db),
):
    stmt = select(JournalAudit).order_by(JournalAudit.id.desc())
    technique_seul = not has_role(user, "admin")
    if technique_seul:
        stmt = stmt.where(JournalAudit.technique.is_(True))
    if action:
        stmt = stmt.where(JournalAudit.action == action)
    if utilisateur:
        stmt = stmt.where(JournalAudit.utilisateur_nom.ilike(f"%{utilisateur}%"))
    if objet:
        stmt = stmt.where(JournalAudit.objet.ilike(f"%{objet}%"))
    if du:
        stmt = stmt.where(JournalAudit.date >= datetime.fromisoformat(du).astimezone(timezone.utc))
    if au:
        stmt = stmt.where(JournalAudit.date <= datetime.fromisoformat(au + "T23:59:59").astimezone(timezone.utc))
    rows = db.scalars(stmt.limit(min(limite, 5000))).all()
    data = [{"id": r.id, "date": r.date, "utilisateur": None if technique_seul else r.utilisateur_nom, "action": r.action,
             "objet": r.objet, "details": r.details, "adresse": None if technique_seul else r.adresse, "technique": r.technique}
            for r in rows]
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["date", "utilisateur", "action", "objet", "details", "adresse"])
        for d in data:
            w.writerow([d["date"].isoformat(), d["utilisateur"] or "", d["action"], d["objet"] or "",
                        json.dumps(d["details"], ensure_ascii=False), d["adresse"] or ""])
        audit.log(db, "export_audit", user=user, adresse=client_ip(request))
        return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=journal_audit.csv"})
    actions = sorted({a for (a,) in db.execute(select(JournalAudit.action).distinct()).all()})
    return {"evenements": data, "actions": actions}
