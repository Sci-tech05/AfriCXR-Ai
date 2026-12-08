"""Service d'inférence AfriCXR-AI (conteneur séparé, spécifications §7).

Reçoit uniquement des images pseudonymisées (PNG, pixels seuls) et un numéro d'examen.
Renvoie le résultat structuré du contrat §7.3 et dépose les cartes d'attention dans
le stockage local partagé.

ÉTAT ACTUEL — DÉVELOPPEMENT :
- le contrôle qualité est réel (mesures d'exposition, de contraste, de résolution,
  de cadrage et de symétrie calculées sur l'image) ;
- la classification, la localisation, les cartes d'attention et l'incertitude sont
  SIMULÉES de façon déterministe à partir de l'image. Elles respectent exactement le
  contrat de sortie, pour que les vrais modèles (PyTorch / MONAI) se branchent dans
  `Pipeline` sans changer le site.
"""
import hashlib
import io
import os
import time
from pathlib import Path

import numpy as np
from fastapi import FastAPI, File, Form, UploadFile
from PIL import Image

STORAGE = Path(os.environ.get("AFRICXR_STORAGE_DIR", Path(__file__).resolve().parents[1] / "data" / "stockage"))
CLASSES = ["tuberculose", "pneumonie", "opacite_pulmonaire", "epanchement_pleural", "pneumothorax", "cardiomegalie"]
MODELE = {"nom": "africxr-cls", "version": "1.2.0"}
MODELE_QC = "africxr-qc 1.0.0"



# ---- Modèle réel optionnel (ONNX) ---------------------------------------------------
# AFRICXR_MODEL_ONNX=/chemin/modele.onnx active la vraie classification.
# Contrat attendu du modèle : entrée float32 [1, C, H, W] (C = 1 ou 3), image
# normalisée dans [0, 1] puis (x - moyenne) / écart-type ; sortie [1, 6] de logits
# multi-label dans l'ordre de CLASSES. Variables : AFRICXR_MODEL_MOYENNE,
# AFRICXR_MODEL_ECART (défauts ImageNet 0.485 / 0.229), AFRICXR_MODEL_VERSION.
class ModeleOnnx:
    def __init__(self, chemin: str):
        import onnxruntime as ort  # dépendance optionnelle

        self.session = ort.InferenceSession(chemin, providers=ort.get_available_providers())
        entree = self.session.get_inputs()[0]
        self.nom_entree = entree.name
        _, c, h, w = entree.shape
        self.canaux = c if isinstance(c, int) else 3
        self.taille = (w if isinstance(w, int) else 224, h if isinstance(h, int) else 224)
        self.moyenne = float(os.environ.get("AFRICXR_MODEL_MOYENNE", 0.485))
        self.ecart = float(os.environ.get("AFRICXR_MODEL_ECART", 0.229))
        self.peripherique = "gpu" if "CUDAExecutionProvider" in self.session.get_providers() else "cpu"

    def _probas(self, a: np.ndarray) -> np.ndarray:
        x = ((a - self.moyenne) / self.ecart)[None, None].astype(np.float32)
        x = np.repeat(x, self.canaux, axis=1)
        logits = np.asarray(self.session.run(None, {self.nom_entree: x})[0]).reshape(-1)[: len(CLASSES)]
        return 1.0 / (1.0 + np.exp(-logits))

    def predire(self, img: Image.Image) -> tuple[dict[str, float], float]:
        """Scores par classe et incertitude par augmentation au test (TTA).

        L'incertitude est l'écart maximal entre les prédictions sur l'image d'origine,
        son miroir et deux légers recadrages : un modèle stable donne des scores proches.
        """
        base = img.resize(self.taille, Image.BILINEAR)
        w, h = img.size
        m = int(min(w, h) * 0.04)
        vues = [
            base,
            base.transpose(Image.FLIP_LEFT_RIGHT),
            img.crop((m, m, w - m, h - m)).resize(self.taille, Image.BILINEAR),
            img.crop((0, 0, w - m, h - m)).resize(self.taille, Image.BILINEAR),
        ]
        p = np.stack([self._probas(np.asarray(v, dtype=np.float32) / 255.0) for v in vues])
        moyenne = p.mean(axis=0)
        incertitude = float(np.clip((p.max(axis=0) - p.min(axis=0)).max() * 1.5, 0, 0.95))
        return {c: float(moyenne[i]) for i, c in enumerate(CLASSES)}, incertitude


MODELE_REEL: ModeleOnnx | None = None
if os.environ.get("AFRICXR_MODEL_ONNX"):
    MODELE_REEL = ModeleOnnx(os.environ["AFRICXR_MODEL_ONNX"])
    MODELE["version"] = os.environ.get("AFRICXR_MODEL_VERSION", MODELE["version"])

app = FastAPI(title="AfriCXR-AI — service d'inférence", version="0.1.0")
_stats = {"analyses": 0, "duree_totale_ms": 0}


# ---- 1. Contrôle qualité -----------------------------------------------------------

DEFAUTS = {
    "sous_exposition": ("Sous-exposition", "Augmenter les constantes (kV/mAs) et refaire le cliché."),
    "surexposition": ("Surexposition", "Diminuer les constantes (kV/mAs) et refaire le cliché."),
    "contraste": ("Contraste insuffisant", "Vérifier les constantes et le traitement de l'image ; refaire le cliché."),
    "resolution": ("Résolution trop faible", "Importer l'image originale (DICOM) plutôt qu'une copie réduite."),
    "cadrage": ("Poumons coupés ou mauvais cadrage", "Centrer le thorax et inclure les apex et les culs-de-sac costo-diaphragmatiques."),
    "rotation": ("Rotation du patient", "Repositionner le patient de face, épaules symétriques, bras écartés."),
    "inspiration": ("Inspiration insuffisante", "Refaire en inspiration profonde bloquée, bras écartés."),
    "artefacts": ("Artefacts", "Retirer les objets métalliques et vêtements ; nettoyer le détecteur."),
    "incidence": ("Mauvaise incidence", "Réaliser une incidence de face (PA de préférence)."),
}


def controle_qualite(img: Image.Image, secondaire: bool) -> dict:
    w, h = img.size
    small = img.copy()
    small.thumbnail((512, 512))
    a = np.asarray(small, dtype=np.float32)
    m, s = float(a.mean()), float(a.std())
    sombre, clair = float((a < 12).mean()), float((a > 245).mean())
    gauche, droite = a[:, : a.shape[1] // 2].mean(), a[:, a.shape[1] // 2 :].mean()
    asym = abs(float(gauche - droite))
    ratio = w / h

    graves, legers = [], []
    strict = 1.25 if secondaire else 1.0  # contrôle renforcé pour les photos de film

    if min(w, h) < 256:
        graves.append("resolution")
    elif min(w, h) < 512 * strict:
        legers.append("resolution")
    if m < 38 * strict or sombre > 0.45:
        graves.append("sous_exposition")
    elif m < 60 * strict:
        legers.append("sous_exposition")
    if m > 215 / strict or clair > 0.35:
        graves.append("surexposition")
    elif m > 190 / strict or clair > 0.2:
        legers.append("surexposition")
    if s < 18:
        graves.append("contraste")
    elif s < 28 * strict:
        legers.append("contraste")
    if ratio > 1.7 or ratio < 0.55:
        graves.append("cadrage")
    elif ratio > 1.4 or ratio < 0.7:
        legers.append("cadrage")
    if asym > 28:
        legers.append("rotation")

    score = 1.0 - 0.35 * len(graves) - 0.12 * len(legers)
    score = float(np.clip(score - (0.05 if secondaire else 0), 0.02, 0.99))
    verdict = "insuffisante" if graves else ("limite" if legers else "acceptable")
    defauts = [
        {"code": c, "libelle": DEFAUTS[c][0], "conseil": DEFAUTS[c][1], "gravite": "grave" if c in graves else "leger"}
        for c in graves + legers
    ]
    return {"verdict": verdict, "score": round(score, 2), "defauts": defauts,
            "mesures": {"moyenne": round(m, 1), "ecart_type": round(s, 1), "asymetrie": round(asym, 1), "largeur": w, "hauteur": h}}


# ---- 2 à 6. Pipeline (simulé en développement) -------------------------------------

def _jet(v: np.ndarray) -> np.ndarray:
    """Palette « jet » simplifiée -> RGB uint8."""
    r = np.clip(1.5 - np.abs(4 * v - 3), 0, 1)
    g = np.clip(1.5 - np.abs(4 * v - 2), 0, 1)
    b = np.clip(1.5 - np.abs(4 * v - 1), 0, 1)
    return (np.stack([r, g, b], -1) * 255).astype(np.uint8)


ZONES = {
    # (cx, cy, demi-largeur, demi-hauteur) en fraction de l'image ; gauche de l'image = côté droit du patient.
    "tuberculose": [(0.33, 0.30, 0.09, 0.09), (0.67, 0.30, 0.09, 0.09)],
    "pneumonie": [(0.32, 0.58, 0.10, 0.10), (0.68, 0.58, 0.10, 0.10)],
    "opacite_pulmonaire": [(0.34, 0.48, 0.09, 0.11), (0.66, 0.48, 0.09, 0.11)],
    "epanchement_pleural": [(0.27, 0.74, 0.10, 0.07), (0.73, 0.74, 0.10, 0.07)],
    "pneumothorax": [(0.22, 0.30, 0.07, 0.14), (0.78, 0.30, 0.07, 0.14)],
    "cardiomegalie": [(0.55, 0.64, 0.16, 0.12)],
}

SCENARIOS = {
    0: {},  # aucune anomalie marquée
    1: {"tuberculose": (0.72, 0.92), "opacite_pulmonaire": (0.30, 0.55)},
    2: {"pneumonie": (0.62, 0.85), "epanchement_pleural": (0.52, 0.70), "opacite_pulmonaire": (0.45, 0.70)},
    3: {"pneumothorax": (0.55, 0.80)},
    4: "abstention",
    5: {"cardiomegalie": (0.62, 0.82)},
    6: {"tuberculose": (0.55, 0.75)},
}


class Pipeline:
    """Point de branchement des vrais modèles. Chaque méthode a la signature attendue."""

    def __init__(self, image: Image.Image, numero: str, qc: dict, secondaire: bool):
        self.image = image
        self.numero = numero
        self.qc = qc
        self.secondaire = secondaire
        digest = hashlib.sha256(np.asarray(image.resize((64, 64))).tobytes()).digest()
        self.rng = np.random.default_rng(int.from_bytes(digest[:8], "big"))
        self.scenario = SCENARIOS[int.from_bytes(digest[8:10], "big") % len(SCENARIOS)]

    def classifier(self) -> tuple[list[dict], float]:
        if MODELE_REEL is not None:
            scores, incertitude = MODELE_REEL.predire(self.image)
            if self.qc["verdict"] == "limite":
                incertitude += 0.05
            if self.secondaire:
                incertitude += 0.05
            return [{"classe": c, "score": round(scores[c], 2)} for c in CLASSES], round(min(incertitude, 0.95), 2)
        rng = self.rng
        scores = {c: float(rng.uniform(0.02, 0.22)) for c in CLASSES}
        incertitude = float(rng.uniform(0.04, 0.14))
        if self.scenario == "abstention":
            incertitude = float(rng.uniform(0.33, 0.48))
            scores = {c: float(rng.uniform(0.25, 0.55)) for c in CLASSES}
        else:
            for c, (lo, hi) in self.scenario.items():
                scores[c] = float(rng.uniform(lo, hi))
        if self.qc["verdict"] == "limite":
            incertitude += 0.08
        if self.qc["verdict"] == "insuffisante":
            incertitude += 0.2
        if self.secondaire:
            incertitude += 0.06
        return [{"classe": c, "score": round(scores[c], 2)} for c in CLASSES], round(min(incertitude, 0.95), 2)

    def localiser(self, resultats: list[dict]) -> list[dict]:
        w, h = self.image.size
        out = []
        for r in resultats:
            if r["score"] < 0.45:
                continue
            zones = ZONES[r["classe"]]
            cx, cy, dx, dy = zones[int(self.rng.integers(0, len(zones)))]
            cx += float(self.rng.uniform(-0.03, 0.03))
            cy += float(self.rng.uniform(-0.03, 0.03))
            boite = [int((cx - dx) * w), int((cy - dy) * h), int((cx + dx) * w), int((cy + dy) * h)]
            out.append({"classe": r["classe"], "boite": boite, "confiance": round(min(0.95, r["score"] - float(self.rng.uniform(0.02, 0.1))), 2)})
        return out

    def expliquer(self, resultats: list[dict], localisations: list[dict]) -> dict[str, str]:
        """Cartes d'attention (Grad-CAM simulée) pour les classes les plus probables."""
        w, h = self.image.size
        ow = 384
        oh = max(1, int(ow * h / w))
        y, x = np.mgrid[0:oh, 0:ow].astype(np.float32)
        dossier = STORAGE / "cartes" / self.numero
        dossier.mkdir(parents=True, exist_ok=True)
        cibles = sorted(resultats, key=lambda r: -r["score"])[:3]
        out = {}
        for r in cibles:
            boites = [l["boite"] for l in localisations if l["classe"] == r["classe"]]
            if not boites:
                cx, cy, dx, dy = ZONES[r["classe"]][0]
                boites = [[(cx - dx) * w, (cy - dy) * h, (cx + dx) * w, (cy + dy) * h]]
            carte = np.zeros((oh, ow), np.float32)
            for b in boites:
                bx, by = (b[0] + b[2]) / 2 / w * ow, (b[1] + b[3]) / 2 / h * oh
                sx, sy = max(4, (b[2] - b[0]) / w * ow / 1.6), max(4, (b[3] - b[1]) / h * oh / 1.6)
                carte += np.exp(-(((x - bx) / sx) ** 2 + ((y - by) / sy) ** 2))
            # Bruit d'attention diffuse dans les champs pulmonaires.
            for cx in (0.33, 0.67):
                carte += 0.18 * np.exp(-(((x / ow - cx) / 0.12) ** 2 + ((y / oh - 0.5) / 0.25) ** 2))
            carte = carte / carte.max() * min(1.0, 0.35 + r["score"])
            rgba = np.zeros((oh, ow, 4), np.uint8)
            rgba[..., :3] = _jet(carte)
            rgba[..., 3] = (np.clip(carte, 0, 1) ** 1.2 * 200).astype(np.uint8)
            chemin = dossier / f"{r['classe']}_gradcam.png"
            Image.fromarray(rgba, mode="RGBA").save(chemin)
            out[r["classe"]] = f"cartes/{self.numero}/{chemin.name}"
        return out


@app.get("/health")
def health():
    n = _stats["analyses"]
    return {
        "ok": True,
        "mode": "modèle ONNX (localisation et cartes simulées)" if MODELE_REEL else "developpement (scores simulés)",
        "peripherique": MODELE_REEL.peripherique if MODELE_REEL else "cpu",
        "modeles": [MODELE_QC, f"{MODELE['nom']} {MODELE['version']}"],
        "analyses": n,
        "temps_moyen_ms": round(_stats["duree_totale_ms"] / n) if n else None,
    }


@app.post("/infer")
async def infer(
    image: UploadFile = File(...),
    examen_id: str = Form(...),
    forcer: bool = Form(False),
    image_secondaire: bool = Form(False),
):
    t0 = time.perf_counter()
    img = Image.open(io.BytesIO(await image.read())).convert("L")
    qc = controle_qualite(img, image_secondaire)
    base = {
        "examen_id": examen_id,
        "modele": MODELE,
        "modele_qualite": MODELE_QC,
        "qualite": {"verdict": qc["verdict"], "score": qc["score"], "defauts": qc["defauts"]},
        "abstention": False,
        "incertitude": None,
        "resultats": [],
        "localisations": [],
        "explications": {},
    }
    if qc["verdict"] == "insuffisante" and not forcer:
        base["duree_inference_ms"] = int((time.perf_counter() - t0) * 1000)
        return base

    p = Pipeline(img, examen_id, qc, image_secondaire)
    resultats, incertitude = p.classifier()
    abstention = incertitude > 0.30
    localisations = [] if abstention else p.localiser(resultats)
    explications = p.expliquer(resultats, localisations)
    duree = int((time.perf_counter() - t0) * 1000)
    _stats["analyses"] += 1
    _stats["duree_totale_ms"] += duree
    base.update({"abstention": abstention, "incertitude": incertitude, "resultats": resultats,
                 "localisations": localisations, "explications": explications, "duree_inference_ms": duree})
    return base
