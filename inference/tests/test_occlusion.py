"""Vérifie la carte d'occlusion et la zone sur un modèle de test.

Le modèle de test donne un score de tuberculose proportionnel à la luminosité d'une
région précise : l'occlusion doit retrouver cette région, et rien ailleurs.
"""
import numpy as np
from PIL import Image

import service


class ModeleTest(service.ModeleOnnx):
    def __init__(self):  # pas de fichier ONNX : seules les méthodes de calcul sont testées
        self.taille = (224, 224)
        self.moyenne, self.ecart, self.canaux, self.peripherique = 0.0, 1.0, 1, "cpu"

    def _probas(self, a):
        tache = a[40:80, 140:180].mean()  # haut de l'image, côté droit
        p = np.full(len(service.CLASSES), 0.05)
        p[0] = min(0.99, 0.1 + tache)
        return p


def _image():
    a = np.full((512, 512), 60, np.uint8)
    a[70:206, 300:430] = 230  # tache un peu plus grande que la région [40:80, 140:180] (en 224 px), comme une vraie lésion
    return Image.fromarray(a, "L")


def test_occlusion_localise_la_region(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "MODELE_REEL", ModeleTest())
    monkeypatch.setattr(service, "STORAGE", tmp_path)
    qc = {"verdict": "acceptable"}
    out = service.analyser(_image(), "EX-TEST", qc, False, {"tuberculose": 0.5})
    assert not out["abstention"] and out["incertitude"] <= 0.30
    assert out["resultats"][0]["score"] > 0.5
    (zone,) = out["localisations"]
    x0, y0, x1, y1 = zone["boite"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    assert 300 < cx < 430 and 70 < cy < 200, zone["boite"]
    assert (tmp_path / "cartes" / "EX-TEST" / "tuberculose_occlusion.png").exists()


def test_sans_modele_aucun_score(monkeypatch):
    from fastapi.testclient import TestClient
    import io

    monkeypatch.setattr(service, "MODELE", None)
    b = io.BytesIO()
    _image().save(b, "PNG")
    r = TestClient(service.app).post("/infer", files={"image": ("i.png", b.getvalue(), "image/png")},
                                     data={"examen_id": "EX-1"})
    d = r.json()
    assert d["modele"] is None and d["resultats"] == [] and d["localisations"] == [] and d["explications"] == {}
    assert d["qualite"]["verdict"] in ("acceptable", "limite", "insuffisante")
