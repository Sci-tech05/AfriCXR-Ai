"""Initialisation : établissement, comptes de test et seuils initiaux.

Aucun patient, aucune image et aucun modèle IA ne sont créés : les examens sont
importés par les utilisateurs et les modèles installés par le référent IA (paquet signé).
Usage : python -m app.seed  (depuis le dossier backend). Changer les mots de passe en production.

Comptes de test (mot de passe commun : Africxr2026!) :
  medecin@demo.bj, radiologue@demo.bj, personnel@demo.bj, admin@demo.bj,
  referent@demo.bj, chercheur@demo.bj
"""
import re
from datetime import datetime, timezone

from sqlalchemy import select

from .config import settings
from .db import Base, SessionLocal, engine
from .models import Etablissement, Seuil, Utilisateur
from .security import hash_password
from .triage import CODES_CLASSES

MDP_TEST = "Africxr2026!"


def main() -> None:
    Base.metadata.create_all(engine)
    db = SessionLocal()
    if db.scalar(select(Etablissement.id)):
        print("Base déjà initialisée.")
        return
    etab = Etablissement(
        nom="Établissement à configurer",
        adresse="",
        agrement="",
        entete_rapport="Service de radiologie",
        pied_rapport="AfriCXR-AI — outil d'aide à la décision",
        parametres={"conservation_annees": 10, "sauvegarde_planification": "quotidienne 22:00"},
    )
    db.add(etab)
    db.flush()
    comptes = [
        ("medecin@demo.bj", "Dr Aïcha Dossou", "Médecin généraliste", ["medecin"]),
        ("radiologue@demo.bj", "Dr Koffi Agbo", "Radiologue", ["radiologue"]),
        ("personnel@demo.bj", "Mariam Hounkpè", "Manipulatrice radio", ["personnel"]),
        ("admin@demo.bj", "Jean Ahouandjinou", "Administrateur du centre", ["admin"]),
        ("referent@demo.bj", "Équipe KcoMat", "Référent IA", ["referent_ia"]),
        ("chercheur@demo.bj", "Dr Sènami Tossou", "Annotatrice", ["chercheur"]),
    ]
    users = {}
    for ident, nom, fonction, roles in comptes:
        u = Utilisateur(etablissement_id=etab.id, identifiant=ident, nom=nom, fonction=fonction, roles=roles,
                        password_hash=hash_password(MDP_TEST), signature=nom if set(roles) & {"medecin", "radiologue"} else "")
        db.add(u)
        users[roles[0]] = u
    db.flush()

    now = datetime.now(timezone.utc)
    defauts = {"tuberculose": 0.62, "pneumonie": 0.55, "opacite_pulmonaire": 0.60, "epanchement_pleural": 0.50,
               "pneumothorax": 0.40, "cardiomegalie": 0.60}
    for classe, v in defauts.items():
        db.add(Seuil(classe=classe, valeur=v, version=f"{CODES_CLASSES[classe]}-v1", objectif="triage",
                     justification="Seuil initial par défaut, à calibrer sur les données locales", statut="actif",
                     auteur_id=users["admin"].id, validateur_id=users["radiologue"].id, activateur_id=users["admin"].id,
                     active_le=now))

    db.commit()
    base = re.sub(r":[^:@/]+@", ":***@", settings.database_url)  # jamais de mot de passe dans les journaux
    print(f"Base initialisée ({base}). Comptes de test : mot de passe {MDP_TEST}")
    for ident, *_ in comptes:
        print("  -", ident)


if __name__ == "__main__":
    main()
