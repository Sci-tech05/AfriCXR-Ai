# Contexte de construction : racine du dépôt (docker compose s'en charge).
FROM node:22-alpine AS interface
WORKDIR /srv/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=interface /srv/frontend/dist /srv/frontend/dist
RUN useradd --system --uid 1000 africxr && mkdir -p /srv/data/stockage && chown -R africxr /srv/data
USER africxr
EXPOSE 8000
# Le jeu de démonstration n'est créé que si la base est vide.
CMD ["sh", "-c", "python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
