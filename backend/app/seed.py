"""Données de démonstration : établissement, comptes de test, seuils, modèles, examens.

Usage : python -m app.seed  (depuis le dossier backend). Ne pas exécuter en production.

Comptes de test (mot de passe commun : Africxr2026!) :
  medecin@demo.bj, radiologue@demo.bj, personnel@demo.bj, admin@demo.bj,
  referent@demo.bj, chercheur@demo.bj
"""
import io
import random
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import Image, ImageFilter
from sqlalchemy import select

from .config import settings
from .db import Base, SessionLocal, engine
from .imaging import chemin_examen, rel_path
from .models import Etablissement, Examen, ModeleIA, Seuil, Utilisateur
from .routers.patients import PatientIn, creer_patient
from .security import hash_password
from .triage import CODES_CLASSES

MDP_TEST = "Africxr2026!"


def radio_synthetique(seed: int, exposition: float = 1.0, taille: int = 1024) -> bytes:
    """Image thoracique synthétique (formes simples) pour la démonstration uniquement."""
    rng = np.random.default_rng(seed)
    h = w = taille
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.full((h, w), 70, np.float32)
    # Thorax
    thorax = ((x - w / 2) / (w * 0.42)) ** 2 + ((y - h * 0.55) / (h * 0.5)) ** 2 < 1
    img[thorax] = 175
    # Poumons (zones sombres)
    for cx in (0.32, 0.68):
        poumon = ((x - w * cx) / (w * 0.15)) ** 2 + ((y - h * 0.5) / (h * 0.3)) ** 2 < 1
        img[poumon] = 60 + rng.normal(0, 4)
    # Cœur
    coeur = ((x - w * 0.55) / (w * 0.13)) ** 2 + ((y - h * 0.66) / (h * 0.12)) ** 2 < 1
    img[coeur] = 185
    # Côtes
    for i in range(9):
        yy = h * (0.26 + i * 0.065)
        cote = np.abs(y - yy - 0.08 * h * np.sin((x / w) * np.pi)) < h * 0.008
        img[cote & thorax] += 35
    # Rachis
    img[(np.abs(x - w / 2) < w * 0.03) & thorax] = 200
    # Opacité éventuelle
    if seed % 3 == 0:
        cx, cy = w * 0.62, h * 0.33
        op = np.exp(-(((x - cx) / (w * 0.05)) ** 2 + ((y - cy) / (h * 0.05)) ** 2))
        img += op * 60
    img += rng.normal(0, 6, img.shape)
    img = np.clip(img * exposition, 0, 255).astype(np.uint8)
    pil = Image.fromarray(img, mode="L").filter(ImageFilter.GaussianBlur(2.2))
    b = io.BytesIO()
    pil.save(b, format="PNG")
    return b.getvalue()


def main() -> None:
    Base.metadata.create_all(engine)
    db = SessionLocal()
    if db.scalar(select(Etablissement.id)):
        print("Base déjà initialisée.")
        return
    etab = Etablissement(
        nom="Centre de santé de démonstration — Lokossa",
        adresse="Lokossa, Mono, Bénin",
        agrement="DEMO-0001",
        entete_rapport="Service de radiologie",
        pied_rapport="AfriCXR-AI — outil d'aide à la décision · données de démonstration",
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
                     justification="Seuil initial de démonstration (à calibrer sur données locales)", statut="actif",
                     auteur_id=users["admin"].id, validateur_id=users["radiologue"].id, activateur_id=users["admin"].id,
                     active_le=now))

    for nom, version, tache, statut, metr in [
        ("africxr-qc", "1.0.0", "qualite", "actif", {"exactitude": 0.94}),
        ("africxr-seg", "1.0.0", "segmentation", "actif", {"dice": 0.95}),
        ("africxr-cls", "1.2.0", "classification", "actif", {"sensibilite_tb": 0.90, "specificite_tb": 0.71, "auroc_tb": 0.91, "ece": 0.04}),
        ("africxr-cls", "1.3.0-rc1", "classification", "observation", {"sensibilite_tb": 0.91, "specificite_tb": 0.74, "auroc_tb": 0.92, "ece": 0.03}),
    ]:
        db.add(ModeleIA(nom=nom, version=version, tache=tache, statut=statut, metriques=metr,
                        signature="demo-signature", active_le=now if statut == "actif" else None,
                        accord_admin_id=users["admin"].id if statut == "actif" else None,
                        carte={"usage_prevu": "Radiographie thoracique de face, adulte",
                               "jeux_donnees": ["Démonstration — à remplacer par la carte officielle"],
                               "limites": ["Non validé chez l'enfant", "Scores simulés en démonstration"]}))

    patients = [
        PatientIn(nom="ADJOVI", prenom="Rosine", numero_dossier="LOK-2026-0412", sexe="F", date_naissance="1992-03-14",
                  antecedents={"tb": False, "vih": "negatif"}),
        PatientIn(nom="KPOSSOU", prenom="Marcel", numero_dossier="LOK-2026-0413", sexe="M", date_naissance="1968-11-02",
                  antecedents={"tb": True, "vih": "inconnu"}),
        PatientIn(nom="HOUNSA", prenom="Esther", numero_dossier="LOK-2026-0414", sexe="F", date_naissance="1985-07-21",
                  antecedents={"vih": "positif"}),
        PatientIn(nom="DOSSA", prenom="Firmin", numero_dossier="LOK-2026-0415", sexe="M", date_naissance="1955-01-30"),
        PatientIn(nom="AKPLOGAN", prenom="Brice", numero_dossier="LOK-2026-0416", sexe="M", date_naissance="1999-09-09"),
        PatientIn(nom="ZINSOU", prenom="Clarisse", numero_dossier="LOK-2026-0417", sexe="F", date_naissance="1977-05-05"),
    ]
    random.seed(7)
    contexte_types = [
        {"motif": "Toux persistante", "toux_2_semaines": True, "fievre": True, "perte_poids": True, "sueurs": True},
        {"motif": "Contrôle", "antecedent_tb": True},
        {"motif": "Dépistage VIH+", "vih": "positif", "toux_2_semaines": True},
        {"motif": "Dyspnée aiguë"},
        {"motif": "Bilan pré-embauche"},
        {"motif": "Fièvre et toux", "fievre": True},
    ]
    for i, pin in enumerate(patients):
        p = creer_patient(db, pin, users["personnel"])
        exposition = 0.2 if i == 4 else 1.0  # un examen sous-exposé pour le contrôle qualité
        ex = Examen(numero=f"TMP-{i}", patient_id=p.id, appareil=random.choice(["Siemens Ysio", "Fujifilm FDR Go"]),
                    incidence="PA", source="manuel", contexte=contexte_types[i], consentement=True,
                    consentement_recherche=i % 2 == 0, statut="recu", cree_par_id=users["personnel"].id,
                    cree_le=now - timedelta(minutes=95 - i * 14), date=now - timedelta(minutes=95 - i * 14),
                    largeur=1024, hauteur=1024)
        db.add(ex)
        db.flush()
        ex.numero = f"EX-{now.year}-{ex.id:06d}"
        dossier = chemin_examen(ex.numero)
        (dossier / "image.png").write_bytes(radio_synthetique(1000 + i * 37, exposition))
        ex.image_path = rel_path(dossier / "image.png")
    db.commit()
    print(f"Base initialisée ({settings.database_url}). Comptes de test : mot de passe {MDP_TEST}")
    for ident, *_ in comptes:
        print("  -", ident)
    print("Les examens de démonstration seront analysés au démarrage de l'API (service d'inférence requis).")


if __name__ == "__main__":
    main()
