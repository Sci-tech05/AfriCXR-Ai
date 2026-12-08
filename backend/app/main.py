"""API métier AfriCXR-AI — seule porte d'entrée du site (spécifications §3)."""
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import BASE_DIR, settings
from .db import Base, engine
from .realtime import hub
from .routers import admin, assistant, auth, divers, examens, patients
from .worker import file_analyses

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    hub.loop = asyncio.get_running_loop()
    await file_analyses.start()
    yield
    await file_analyses.stop()


app = FastAPI(
    title="AfriCXR-AI — API métier",
    description="Outil d'aide à la décision — ne constitue pas un dispositif de diagnostic autonome.",
    version="0.1.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for r in (auth.router, patients.router, examens.router, admin.router, assistant.router, divers.router):
    app.include_router(r)


@app.get("/api/sante")
def sante():
    return {"ok": True}


# En production, l'API sert aussi l'interface compilée (frontend/dist).
DIST = BASE_DIR / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{chemin:path}", include_in_schema=False)
    def spa(chemin: str):
        f = DIST / chemin
        if chemin and f.is_file() and Path(DIST) in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
