"""Configuration de l'API métier AfriCXR-AI.

Toutes les valeurs se surchargent par variables d'environnement préfixées AFRICXR_
(ex. AFRICXR_DATABASE_URL=postgresql+psycopg://...).
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AFRICXR_", env_file=".env", extra="ignore")

    # Base de données : SQLite en développement, PostgreSQL sur le serveur Edge.
    database_url: str = f"sqlite:///{(BASE_DIR / 'data' / 'africxr.db').as_posix()}"

    # Stockage local (images pseudonymisées, cartes d'attention, rapports).
    storage_dir: Path = BASE_DIR / "data" / "stockage"

    # Service d'inférence séparé.
    inference_url: str = "http://127.0.0.1:8001"

    # Sécurité.
    secret_key: str = "dev-secret-a-changer-en-production-0123456789abcdef"
    # Clé Fernet (base64 32 octets) pour chiffrer les identités patients.
    identity_key: str = "Zm9yLWRldi1vbmx5LWNoYW5nZS1tZS0zMmJ5dGVzISE="
    session_minutes: int = 15
    max_login_failures: int = 5
    lockout_minutes: int = 15
    max_upload_mb: int = 50

    # Lien de vérification imprimé dans le QR code (réseau du centre).
    public_base_url: str = "http://localhost:5173"

    # Assistant : URL Ollama locale optionnelle (ex. http://127.0.0.1:11434) et modèle.
    ollama_url: str | None = None
    ollama_model: str = "mistral"

    # Assistant : API Claude (Anthropic). Prioritaire sur Ollama quand la clé est définie.
    # Seules des données non identifiantes sont envoyées (voir routers/assistant.py).
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: str = "medium"  # low | medium | high | xhigh | max

    # Clé publique Ed25519 (hex) de KcoMat pour vérifier les paquets de modèles.
    model_signing_public_key: str | None = None

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]


settings = Settings()

# Hors développement (SQLite), refuser de démarrer avec les clés par défaut.
if not settings.database_url.startswith("sqlite") and (
    settings.secret_key == Settings.model_fields["secret_key"].default
    or settings.identity_key == Settings.model_fields["identity_key"].default
):
    raise RuntimeError(
        "AFRICXR_SECRET_KEY et AFRICXR_IDENTITY_KEY doivent être définies en production (voir .env.example)."
    )
settings.storage_dir.mkdir(parents=True, exist_ok=True)
(BASE_DIR / "data").mkdir(parents=True, exist_ok=True)
