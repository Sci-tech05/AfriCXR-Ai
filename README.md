# AfriCXR-AI — Plateforme clinique

Aide à la lecture des radiographies thoraciques pour les centres de santé.
**Outil d'aide à la décision : le résultat de l'IA n'est jamais un diagnostic.** Tout examen est validé par un professionnel habilité avant qu'un rapport soit produit.

Référence fonctionnelle : `AfriCXR-AI_Specifications_Fonctionnelles_Plateforme_v1.0.pdf`.

> **Aucun résultat n'est simulé.** Tant qu'aucun modèle n'est installé, la plateforme fait le contrôle qualité des images et organise la lecture humaine, sans aucun score. Les scores, zones et cartes d'attention n'apparaissent qu'avec un vrai modèle (voir « Brancher le vrai modèle »).

## Architecture

| Composant | Technologie | Rôle |
|---|---|---|
| `frontend/` | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query | Interface en français (P01–P16) |
| `backend/` | FastAPI, SQLAlchemy 2, PostgreSQL (SQLite en dev) | API métier, droits, triage, rapports PDF, audit |
| `inference/` | FastAPI, NumPy, Pillow | Contrôle qualité, analyse IA, cartes d'attention |
| Orthanc (optionnel) | PACS | Reçoit les rapports validés (PDF encapsulé DICOM) |

Points clés :
- **Triage** (§10) : `backend/app/triage.py`. Ordre : qualité insuffisante, abstention (incertitude > 0,30), pneumothorax → urgent, TB → prioritaire, autres anomalies → prioritaire, sinon « Standard » (jamais « normal »).
- **Sécurité** (§12) : JWT de session de 15 min avec renouvellement, verrouillage après 5 échecs, double authentification TOTP, identités patients chiffrées (Fernet), journal d'audit en ajout seul.
- **Rapports** (§9) : PDF versionnés ; un QR code et l'empreinte SHA-256 permettent de vérifier le document sur `/verifier/<code>`.
- **Seuils locaux** : proposés, puis validés par un médecin référent (une autre personne), puis activés par l'administrateur. Chaque analyse garde la version du seuil utilisée.
- **Assistant** : propulsé par Claude (API Anthropic) dès que `AFRICXR_ANTHROPIC_API_KEY` est définie (`.env` pour Docker, `backend/.env` en développement). Il répond en langage naturel, garde le fil de la conversation, explique les résultats de l'examen ouvert, rédige des brouillons de conclusion et cite les extraits de la base documentaire qu'il a utilisés. Il refuse de poser un diagnostic ou de prescrire pour un patient et répond « je ne sais pas » quand la documentation ne couvre pas la question. Seules des données non identifiantes quittent le serveur : scores, seuils, qualité, signes cliniques cochés et extraits documentaires (jamais le nom, le pseudonyme, le numéro d'examen ni le texte libre). Sans clé : Ollama local si configuré, sinon un moteur à règles qui cite les extraits.
- **Temps réel** : notifications par WebSocket.

## Lancer en développement (Windows)

Prérequis : Python 3.12+ et Node 22+.

```powershell
python -m venv .venv
.venv\Scripts\pip install -r backend\requirements.txt -r inference\requirements.txt pytest
npm --prefix frontend install

# 1. Service d'inférence (port 8001)
cd inference; ..\.venv\Scripts\python -m uvicorn service:app --port 8001

# 2. API (port 8000) — dans un autre terminal ; le jeu de démonstration n'est créé que si la base est vide
cd backend; ..\.venv\Scripts\python -m app.seed; ..\.venv\Scripts\python -m uvicorn app.main:app --port 8000 --reload

# 3. Interface (port 5173) — dans un autre terminal
npm --prefix frontend run dev
```

Ouvrir http://localhost:5173. Le seed crée l'établissement, les comptes de test et les seuils initiaux, sans aucun patient ni examen. Pour repartir de zéro, supprimer le dossier `data/` et relancer le seed.

Tests : `cd backend; ..\.venv\Scripts\python -m pytest`

## Brancher le vrai modèle

Le service d'inférence charge un modèle **ONNX** si `AFRICXR_MODEL_ONNX` est définie (dans Docker : déposer le fichier dans `modeles/` et décommenter les lignes dans `docker-compose.yml`).

- Entrée : `float32 [1, C, H, W]` (C = 1 ou 3), pixels dans [0, 1] puis normalisés `(x - AFRICXR_MODEL_MOYENNE) / AFRICXR_MODEL_ECART` (défauts 0,485 / 0,229).
- Sortie : `[1, 6]` logits multi-label dans l'ordre : tuberculose, pneumonie, opacité pulmonaire, épanchement pleural, pneumothorax, cardiomégalie.
- Incertitude : écart entre les prédictions sur 4 vues (original, léger zoom, 2 légers décalages). Au-delà de 0,30, l'IA s'abstient.
- Cartes d'attention et zones : calculées par **occlusion** avec le modèle lui-même (on masque l'image par carrés et on mesure la baisse du score). Grille réglable par `AFRICXR_OCCLUSION_GRILLE` (défaut 8, soit 225 passages du modèle). Une zone n'est tracée que pour une classe au-dessus du seuil local.
- **Sans modèle installé**, rien n'est inventé : le contrôle qualité est fait, puis l'examen part en lecture humaine, sans score ni carte. `/health` indique `modele_installe`.

Export depuis PyTorch : `torch.onnx.export(modele, torch.randn(1, 3, 224, 224), "africxr-cls.onnx", input_names=["image"], output_names=["logits"])`.

## Comptes de démonstration

Mot de passe commun : `Africxr2026!` (à changer en dehors de la démonstration).

| Identifiant | Rôle |
|---|---|
| medecin@demo.bj | Médecin |
| radiologue@demo.bj | Radiologue (peut forcer une analyse) |
| personnel@demo.bj | Personnel soignant (pas de validation) |
| admin@demo.bj | Administrateur (pas d'accès aux identités) |
| referent@demo.bj | Référent IA (modèles, vue technique) |
| chercheur@demo.bj | Chercheur (données anonymisées) |

## Déployer sur un serveur Edge (Docker)

```bash
cp .env.example .env      # remplacer TOUS les secrets
docker compose up -d --build
```

L'interface et l'API sont servies sur le port 8000. L'API refuse de démarrer sur PostgreSQL tant que les clés par défaut sont en place.
**Sauvegarder `AFRICXR_IDENTITY_KEY`** : sans elle, les identités patients ne peuvent plus être lues.
