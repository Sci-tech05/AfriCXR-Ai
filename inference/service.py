"""Service d'inférence AfriCXR-AI (conteneur séparé, spécifications §7).

Reçoit uniquement des images pseudonymisées (PNG, pixels seuls), le numéro d'examen et
les seuils locaux actifs. Renvoie le résultat structuré du contrat §7.3 et dépose les
cartes d'attention dans le stockage local partagé.

Rien n'est simulé :
- le contrôle qualité est calculé sur l'image (exposition, contraste, résolution,
  cadrage, symétrie) ;
- la classification vient du modèle ONNX installé (AFRICXR_MODEL_ONNX) ;
- l'incertitude est mesurée par augmentation au test (TTA) ;
- les cartes d'attention et les zones sont calculées par OCCLUSION : on masque l'image
  par morceaux et on mesure la baisse du score produite par le modèle lui-même.
Sans modèle installé, le service renvoie le contrôle qualité seul et « modele: null » :
l'examen part en lecture humaine, sans aucun score.
"""
import asyncio
import hashlib
import io
import json
import os
import time
from pathlib import Path

import numpy as np
from fastapi import FastAPI, File, Form, UploadFile
from PIL import Image

STORAGE = Path(os.environ.get("AFRICXR_STORAGE_DIR", Path(__file__).resolve().parents[1] / "data" / "stockage"))
CLASSES = ["tuberculose", "pneumonie", "opacite_pulmonaire", "epanchement_pleural", "pneumothorax", "cardiomegalie"]
MODELE_QC = "controle-qualite-image 1.0 (mesures sur l'image)"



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
        un léger zoom central et deux légers décalages. Pas de miroir : l'anatomie
        thoracique est asymétrique (cœur à gauche), un modèle fiable peut y réagir.
        Un modèle stable donne des scores proches sur ces quatre vues.
        """
        base = img.resize(self.taille, Image.BILINEAR)
        w, h = img.size
        m = int(min(w, h) * 0.04)
        vues = [
            base,
            img.crop((m, m, w - m, h - m)).resize(self.taille, Image.BILINEAR),
            img.crop((0, 0, w - m, h - m)).resize(self.taille, Image.BILINEAR),
            img.crop((m, m, w, h)).resize(self.taille, Image.BILINEAR),
        ]
        p = np.stack([self._probas(np.asarray(v, dtype=np.float32) / 255.0) for v in vues])
        moyenne = p.mean(axis=0)
        incertitude = float(np.clip((p.max(axis=0) - p.min(axis=0)).max() * 1.5, 0, 0.95))
        return {c: float(moyenne[i]) for i, c in enumerate(CLASSES)}, incertitude

    def occlusion(self, img: Image.Image, grille: int) -> tuple[np.ndarray, np.ndarray]:
        """Sensibilité à l'occlusion : baisse du score de chaque classe quand on masque
        un carré de l'image. Renvoie (cartes [classes, n, n], probas de référence).

        Carré de côté taille/grille, déplacé par demi-pas : n = 2 * grille - 1 positions
        par axe. Le carré est rempli avec la valeur moyenne de normalisation (entrée 0).
        """
        a = np.asarray(img.resize(self.taille, Image.BILINEAR), dtype=np.float32) / 255.0
        ref = self._probas(a)
        W, H = self.taille
        cw, ch = W // grille, H // grille
        n = 2 * grille - 1
        cartes = np.zeros((len(CLASSES), n, n), np.float32)
        for i in range(n):
            for j in range(n):
                y0, x0 = i * ch // 2, j * cw // 2
                b = a.copy()
                b[y0:y0 + ch, x0:x0 + cw] = self.moyenne
                cartes[:, i, j] = np.maximum(0.0, ref - self._probas(b))
        return cartes, ref


MODELE_REEL: ModeleOnnx | None = None
MODELE: dict | None = None
if os.environ.get("AFRICXR_MODEL_ONNX"):
    _chemin = Path(os.environ["AFRICXR_MODEL_ONNX"])
    MODELE_REEL = ModeleOnnx(str(_chemin))
    MODELE = {
        "nom": os.environ.get("AFRICXR_MODEL_NOM", _chemin.stem),
        "version": os.environ.get("AFRICXR_MODEL_VERSION", "non renseignée"),
        "empreinte": hashlib.sha256(_chemin.read_bytes()).hexdigest()[:16],
    }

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


# ---- 2 à 6. Classification, incertitude, localisation, explication ---------------

GRILLE = int(os.environ.get("AFRICXR_OCCLUSION_GRILLE", 8))
# En dessous de cette baisse de score maximale, la carte n'est pas significative.
BAISSE_MIN = 0.02


def _jet(v: np.ndarray) -> np.ndarray:
    """Palette « jet » simplifiée -> RGB uint8."""
    r = np.clip(1.5 - np.abs(4 * v - 3), 0, 1)
    g = np.clip(1.5 - np.abs(4 * v - 2), 0, 1)
    b = np.clip(1.5 - np.abs(4 * v - 1), 0, 1)
    return (np.stack([r, g, b], -1) * 255).astype(np.uint8)


def _plus_grande_region(masque: np.ndarray) -> list[tuple[int, int]]:
    """Plus grande composante connexe (4-voisinage) d'un petit masque booléen."""
    vus = np.zeros_like(masque, bool)
    meilleure: list[tuple[int, int]] = []
    for i0, j0 in zip(*np.nonzero(masque)):
        if vus[i0, j0]:
            continue
        pile, region = [(i0, j0)], []
        vus[i0, j0] = True
        while pile:
            i, j = pile.pop()
            region.append((i, j))
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                a, b = i + di, j + dj
                if 0 <= a < masque.shape[0] and 0 <= b < masque.shape[1] and masque[a, b] and not vus[a, b]:
                    vus[a, b] = True
                    pile.append((a, b))
        if len(region) > len(meilleure):
            meilleure = region
    return meilleure


def analyser(img: Image.Image, numero: str, qc: dict, secondaire: bool, seuils: dict[str, float]) -> dict:
    assert MODELE_REEL is not None
    scores, incertitude = MODELE_REEL.predire(img)
    if qc["verdict"] == "limite":
        incertitude += 0.05
    if secondaire:
        incertitude += 0.05
    incertitude = round(min(incertitude, 0.95), 2)
    resultats = [{"classe": c, "score": round(scores[c], 2)} for c in CLASSES]
    abstention = incertitude > 0.30
    if abstention:
        return {"resultats": resultats, "incertitude": incertitude, "abstention": True,
                "localisations": [], "explications": {}}

    # Explications : classes au-dessus du seuil local, sinon les 2 plus probables.
    au_dessus = [r["classe"] for r in resultats if r["score"] >= seuils.get(r["classe"], 0.5)]
    cibles = au_dessus or [r["classe"] for r in sorted(resultats, key=lambda r: -r["score"])[:2]]
    cartes, _ = MODELE_REEL.occlusion(img, GRILLE)
    w, h = img.size
    n = cartes.shape[1]
    ow = 384
    oh = max(1, int(ow * h / w))
    dossier = STORAGE / "cartes" / numero
    dossier.mkdir(parents=True, exist_ok=True)
    explications, localisations = {}, []
    for classe in cibles:
        k = CLASSES.index(classe)
        carte = cartes[k]
        if carte.max() < BAISSE_MIN:
            continue  # le modèle ne dépend d'aucune région précise : pas de carte
        norm = carte / carte.max()
        grande = np.asarray(Image.fromarray((norm * 255).astype(np.uint8)).resize((ow, oh), Image.BILINEAR),
                            dtype=np.float32) / 255.0
        rgba = np.zeros((oh, ow, 4), np.uint8)
        rgba[..., :3] = _jet(grande)
        rgba[..., 3] = (np.clip(grande, 0, 1) ** 1.2 * 200).astype(np.uint8)
        chemin = dossier / f"{classe}_occlusion.png"
        Image.fromarray(rgba, mode="RGBA").save(chemin)
        explications[classe] = f"cartes/{numero}/{chemin.name}"
        if classe in au_dessus:
            region = _plus_grande_region(norm >= 0.5)
            if region:
                ii = [p[0] for p in region]
                jj = [p[1] for p in region]
                # Chaque case de la grille couvre un carré de côté 2/(n+1) de l'image.
                pas_x, pas_y = w / (n + 1), h / (n + 1)
                boite = [int(min(jj) * pas_x), int(min(ii) * pas_y),
                         int(min(w, (max(jj) + 2) * pas_x)), int(min(h, (max(ii) + 2) * pas_y))]
                # « confiance » = score du modèle pour la classe (pas de détecteur dédié).
                localisations.append({"classe": classe, "boite": boite, "confiance": round(scores[classe], 2),
                                      "methode": "occlusion"})
    return {"resultats": resultats, "incertitude": incertitude, "abstention": False,
            "localisations": localisations, "explications": explications}


@app.get("/health")
def health():
    n = _stats["analyses"]
    return {
        "ok": True,
        "modele_installe": MODELE is not None,
        "mode": "modèle ONNX" if MODELE else "aucun modèle installé : contrôle qualité seul",
        "peripherique": MODELE_REEL.peripherique if MODELE_REEL else None,
        "modeles": [MODELE_QC] + ([f"{MODELE['nom']} {MODELE['version']}"] if MODELE else []),
        "analyses": n,
        "temps_moyen_ms": round(_stats["duree_totale_ms"] / n) if n else None,
    }


@app.post("/infer")
async def infer(
    image: UploadFile = File(...),
    examen_id: str = Form(...),
    forcer: bool = Form(False),
    image_secondaire: bool = Form(False),
    seuils: str = Form("{}"),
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
    if MODELE is None or (qc["verdict"] == "insuffisante" and not forcer):
        base["duree_inference_ms"] = int((time.perf_counter() - t0) * 1000)
        return base

    out = await asyncio.to_thread(analyser, img, examen_id, qc, image_secondaire, json.loads(seuils or "{}"))
    duree = int((time.perf_counter() - t0) * 1000)
    _stats["analyses"] += 1
    _stats["duree_totale_ms"] += duree
    base.update(out)
    base["duree_inference_ms"] = duree
    return base
