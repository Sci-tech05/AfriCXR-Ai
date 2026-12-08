"""Modèle de données (spécifications §15)."""
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, event
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---- Énumérations (chaînes stockées) -------------------------------------------------

ROLES = ("medecin", "radiologue", "personnel", "admin", "referent_ia", "chercheur")
CLINICAL_ROLES = {"medecin", "radiologue", "personnel"}
VALIDATOR_ROLES = {"medecin", "radiologue"}

STATUTS = (
    "recu",
    "qualite_insuffisante",
    "en_analyse",
    "non_concluant",
    "a_valider",
    "valide",
    "modifie",
    "rejete",
    "annule",
)

CLASSES = (
    "tuberculose",
    "pneumonie",
    "opacite_pulmonaire",
    "epanchement_pleural",
    "pneumothorax",
    "cardiomegalie",
)


class Etablissement(Base):
    __tablename__ = "etablissement"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(200))
    adresse: Mapped[str] = mapped_column(String(300), default="")
    agrement: Mapped[str] = mapped_column(String(100), default="")
    entete_rapport: Mapped[str] = mapped_column(Text, default="")
    pied_rapport: Mapped[str] = mapped_column(Text, default="")
    logo_path: Mapped[str | None] = mapped_column(String(300))
    parametres: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    recherche_active: Mapped[bool] = mapped_column(Boolean, default=False)
    avis_ethique_ref: Mapped[str | None] = mapped_column(String(200))


class Utilisateur(Base):
    __tablename__ = "utilisateur"
    id: Mapped[int] = mapped_column(primary_key=True)
    etablissement_id: Mapped[int] = mapped_column(ForeignKey("etablissement.id"))
    identifiant: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    nom: Mapped[str] = mapped_column(String(120))
    fonction: Mapped[str] = mapped_column(String(120), default="")
    roles: Mapped[list[str]] = mapped_column(JSON, default=list)
    password_hash: Mapped[str] = mapped_column(String(200))
    totp_secret: Mapped[str | None] = mapped_column(String(64))
    totp_actif: Mapped[bool] = mapped_column(Boolean, default=False)
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    echecs_connexion: Mapped[int] = mapped_column(Integer, default=0)
    verrouille_jusqua: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signature: Mapped[str] = mapped_column(String(200), default="")
    preferences: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    doit_changer_mdp: Mapped[bool] = mapped_column(Boolean, default=False)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Patient(Base):
    __tablename__ = "patient"
    id: Mapped[int] = mapped_column(primary_key=True)
    etablissement_id: Mapped[int] = mapped_column(ForeignKey("etablissement.id"))
    pseudonyme: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    # Identité (nom, prénom, n° de dossier) chiffrée — jamais transmise au service d'IA.
    identite_chiffree: Mapped[str] = mapped_column(Text)
    sexe: Mapped[str] = mapped_column(String(1))  # F / M
    date_naissance: Mapped[str | None] = mapped_column(String(10))  # AAAA-MM-JJ
    antecedents: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    examens: Mapped[list["Examen"]] = relationship(back_populates="patient", order_by="Examen.date.desc()")


class Examen(Base):
    __tablename__ = "examen"
    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patient.id"), index=True)
    dicom_uid: Mapped[str | None] = mapped_column(String(128))
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    appareil: Mapped[str] = mapped_column(String(120), default="")
    incidence: Mapped[str] = mapped_column(String(10), default="PA")  # PA / AP
    position: Mapped[str] = mapped_column(String(10), default="debout")
    source: Mapped[str] = mapped_column(String(20), default="manuel")  # manuel / orthanc / photo
    image_secondaire: Mapped[bool] = mapped_column(Boolean, default=False)
    contexte: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    consentement: Mapped[bool] = mapped_column(Boolean, default=False)
    consentement_recherche: Mapped[bool] = mapped_column(Boolean, default=False)
    statut: Mapped[str] = mapped_column(String(30), default="recu", index=True)
    priorite: Mapped[str | None] = mapped_column(String(30), index=True)
    assigne_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id"))
    cree_par_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id"))
    image_path: Mapped[str | None] = mapped_column(String(300))
    original_path: Mapped[str | None] = mapped_column(String(300))
    largeur: Mapped[int | None] = mapped_column(Integer)
    hauteur: Mapped[int | None] = mapped_column(Integer)
    motif_annulation: Mapped[str | None] = mapped_column(Text)
    analyse_demandee: Mapped[bool] = mapped_column(Boolean, default=True)
    analyse_forcee: Mapped[bool] = mapped_column(Boolean, default=False)
    motif_force: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    analyse_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valide_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    patient: Mapped[Patient] = relationship(back_populates="examens")
    assigne: Mapped[Utilisateur | None] = relationship(foreign_keys=[assigne_id])
    controles: Mapped[list["ControleQualite"]] = relationship(order_by="ControleQualite.id")
    analyses: Mapped[list["Analyse"]] = relationship(order_by="Analyse.id")
    validations: Mapped[list["Validation"]] = relationship(order_by="Validation.id")
    rapports: Mapped[list["Rapport"]] = relationship(order_by="Rapport.version")


class ControleQualite(Base):
    __tablename__ = "controle_qualite"
    id: Mapped[int] = mapped_column(primary_key=True)
    examen_id: Mapped[int] = mapped_column(ForeignKey("examen.id"), index=True)
    verdict: Mapped[str] = mapped_column(String(20))  # acceptable / limite / insuffisante
    score: Mapped[float] = mapped_column(Float)
    defauts: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    modele: Mapped[str] = mapped_column(String(60), default="")
    force: Mapped[bool] = mapped_column(Boolean, default=False)
    motif_force: Mapped[str | None] = mapped_column(Text)
    force_par_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id"))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Analyse(Base):
    __tablename__ = "analyse"
    id: Mapped[int] = mapped_column(primary_key=True)
    examen_id: Mapped[int] = mapped_column(ForeignKey("examen.id"), index=True)
    modele_nom: Mapped[str] = mapped_column(String(60))
    modele_version: Mapped[str] = mapped_column(String(30))
    resultats: Mapped[dict[str, Any]] = mapped_column(JSON)  # sortie brute du contrat §7.3
    incertitude: Mapped[float | None] = mapped_column(Float)
    abstention: Mapped[bool] = mapped_column(Boolean, default=False)
    seuils: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # {classe: {valeur, version}}
    au_dessus: Mapped[list[str]] = mapped_column(JSON, default=list)
    priorite: Mapped[str] = mapped_column(String(30))
    regle: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(String(200))
    confiance: Mapped[str | None] = mapped_column(String(20))
    duree_ms: Mapped[int | None] = mapped_column(Integer)
    forcee: Mapped[bool] = mapped_column(Boolean, default=False)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Validation(Base):
    __tablename__ = "validation"
    id: Mapped[int] = mapped_column(primary_key=True)
    examen_id: Mapped[int] = mapped_column(ForeignKey("examen.id"), index=True)
    analyse_id: Mapped[int | None] = mapped_column(ForeignKey("analyse.id"))
    decision: Mapped[str] = mapped_column(String(20))  # valide / modifie / rejete
    corrections: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    conclusion: Mapped[str] = mapped_column(Text, default="")
    conduite: Mapped[str] = mapped_column(Text, default="")
    motif_rejet: Mapped[str | None] = mapped_column(Text)
    valideur_id: Mapped[int] = mapped_column(ForeignKey("utilisateur.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    lecture_aveugle: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    valideur: Mapped[Utilisateur] = relationship()


class LectureAveugle(Base):
    """Première impression du radiologue saisie avant d'afficher l'IA."""
    __tablename__ = "lecture_aveugle"
    id: Mapped[int] = mapped_column(primary_key=True)
    examen_id: Mapped[int] = mapped_column(ForeignKey("examen.id"), index=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateur.id"))
    impression: Mapped[str] = mapped_column(Text)
    classes: Mapped[list[str]] = mapped_column(JSON, default=list)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Rapport(Base):
    __tablename__ = "rapport"
    id: Mapped[int] = mapped_column(primary_key=True)
    examen_id: Mapped[int] = mapped_column(ForeignKey("examen.id"), index=True)
    validation_id: Mapped[int] = mapped_column(ForeignKey("validation.id"))
    version: Mapped[int] = mapped_column(Integer)
    fichier: Mapped[str] = mapped_column(String(300))
    empreinte_contenu: Mapped[str] = mapped_column(String(64))
    empreinte_fichier: Mapped[str] = mapped_column(String(64))
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    statut: Mapped[str] = mapped_column(String(20), default="final")  # final / remplace
    envoye_orthanc: Mapped[bool] = mapped_column(Boolean, default=False)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Seuil(Base):
    __tablename__ = "seuil"
    id: Mapped[int] = mapped_column(primary_key=True)
    classe: Mapped[str] = mapped_column(String(40), index=True)
    valeur: Mapped[float] = mapped_column(Float)
    version: Mapped[str] = mapped_column(String(20))
    objectif: Mapped[str] = mapped_column(String(30), default="triage")  # depistage_actif / triage
    sensibilite_cible: Mapped[float | None] = mapped_column(Float)
    specificite_cible: Mapped[float | None] = mapped_column(Float)
    justification: Mapped[str] = mapped_column(Text, default="")
    statut: Mapped[str] = mapped_column(String(20), default="propose")  # propose / valide_medical / actif / archive
    auteur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id"))
    validateur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id"))
    activateur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id"))
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    active_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archive_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModeleIA(Base):
    __tablename__ = "modele_ia"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(60))
    version: Mapped[str] = mapped_column(String(30))
    tache: Mapped[str] = mapped_column(String(40))  # qualite / segmentation / classification ...
    carte: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    metriques: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    signature: Mapped[str] = mapped_column(String(200), default="")
    statut: Mapped[str] = mapped_column(String(20), default="observation")  # actif / observation / archive
    accord_admin_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id"))
    installe_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    active_le: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EchangeAssistant(Base):
    __tablename__ = "echange_assistant"
    id: Mapped[int] = mapped_column(primary_key=True)
    utilisateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateur.id"), index=True)
    examen_id: Mapped[int | None] = mapped_column(ForeignKey("examen.id"))
    question: Mapped[str] = mapped_column(Text)
    reponse: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    brouillon: Mapped[str | None] = mapped_column(Text)
    signale: Mapped[bool] = mapped_column(Boolean, default=False)
    motif_signalement: Mapped[str | None] = mapped_column(Text)
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Annotation(Base):
    __tablename__ = "annotation"
    id: Mapped[int] = mapped_column(primary_key=True)
    examen_id: Mapped[int] = mapped_column(ForeignKey("examen.id"), index=True)
    annotateur_id: Mapped[int] = mapped_column(ForeignKey("utilisateur.id"))
    etiquettes: Mapped[list[str]] = mapped_column(JSON, default=list)
    zones: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    qualite: Mapped[str | None] = mapped_column(String(20))
    commentaire: Mapped[str] = mapped_column(Text, default="")
    cree_le: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class JournalAudit(Base):
    __tablename__ = "journal_audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    utilisateur_id: Mapped[int | None] = mapped_column(ForeignKey("utilisateur.id"))
    utilisateur_nom: Mapped[str | None] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60), index=True)
    objet: Mapped[str | None] = mapped_column(String(120))
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    technique: Mapped[bool] = mapped_column(Boolean, default=False)
    adresse: Mapped[str | None] = mapped_column(String(60))


# Journal d'audit en ajout seul : toute modification ou suppression est refusée.
@event.listens_for(JournalAudit, "before_update")
@event.listens_for(JournalAudit, "before_delete")
def _audit_append_only(*_):
    raise PermissionError("Le journal d'audit est en ajout seul.")
