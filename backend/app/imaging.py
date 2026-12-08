"""Import d'images et pseudonymisation.

Toute image importée est convertie en PNG 8 bits ne contenant que les pixels :
aucune métadonnée (DICOM ou EXIF) n'est conservée dans le fichier transmis au
service d'inférence. Les métadonnées utiles et non nominatives sont extraites à part.
"""
import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .config import settings

DICOM_MAGIC = b"DICM"
MAX_DIM = 4096


@dataclass
class ImageImportee:
    png: bytes
    largeur: int
    hauteur: int
    format: str
    appareil: str | None = None
    incidence: str | None = None
    dicom_uid: str | None = None


def _to_uint8(arr: np.ndarray) -> np.ndarray:
    arr = arr.astype(np.float32)
    lo, hi = np.percentile(arr, [0.5, 99.5])
    if hi <= lo:
        hi = lo + 1
    arr = np.clip((arr - lo) / (hi - lo), 0, 1)
    return (arr * 255).astype(np.uint8)


def _is_dicom(data: bytes, filename: str) -> bool:
    return filename.lower().endswith(".dcm") or (len(data) > 132 and data[128:132] == DICOM_MAGIC)


def lire_image(data: bytes, filename: str) -> ImageImportee:
    if _is_dicom(data, filename):
        import pydicom
        from pydicom.pixels import apply_voi_lut

        ds = pydicom.dcmread(io.BytesIO(data), force=True)
        arr = ds.pixel_array
        if arr.ndim == 3:  # multi-frames : première image
            arr = arr[0]
        try:
            arr = apply_voi_lut(arr, ds)
        except Exception:
            pass
        img8 = _to_uint8(arr)
        if str(getattr(ds, "PhotometricInterpretation", "")).upper() == "MONOCHROME1":
            img8 = 255 - img8
        img = Image.fromarray(img8, mode="L")
        appareil = " ".join(
            str(x) for x in (getattr(ds, "Manufacturer", ""), getattr(ds, "ManufacturerModelName", "")) if x
        ).strip() or None
        incidence = str(getattr(ds, "ViewPosition", "") or "").upper() or None
        uid = str(getattr(ds, "StudyInstanceUID", "") or "") or None
        fmt = "dicom"
    else:
        try:
            img = Image.open(io.BytesIO(data))
            format_source = img.format  # exif_transpose renvoie une copie sans format
            img = ImageOps.exif_transpose(img)
        except Exception as exc:
            raise ValueError("Fichier image illisible (formats acceptés : DICOM, PNG, JPEG)") from exc
        if format_source not in ("PNG", "JPEG", "MPO"):
            raise ValueError("Format non accepté (DICOM, PNG ou JPEG uniquement)")
        fmt = format_source.lower()
        if img.mode in ("I;16", "I", "F"):
            img = Image.fromarray(_to_uint8(np.asarray(img)), mode="L")
        else:
            img = img.convert("L")
        appareil = incidence = uid = None

    if max(img.size) > MAX_DIM:
        img.thumbnail((MAX_DIM, MAX_DIM), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)  # PNG neuf : aucune métadonnée copiée
    return ImageImportee(
        png=buf.getvalue(),
        largeur=img.width,
        hauteur=img.height,
        format=fmt,
        appareil=appareil,
        incidence=incidence if incidence in ("PA", "AP") else None,
        dicom_uid=uid,
    )


def chemin_examen(numero: str) -> Path:
    p = settings.storage_dir / "examens" / numero
    p.mkdir(parents=True, exist_ok=True)
    return p


def abs_path(rel: str) -> Path:
    path = (settings.storage_dir / rel).resolve()
    if settings.storage_dir.resolve() not in path.parents:
        raise ValueError("Chemin hors du stockage")
    return path


def rel_path(path: Path) -> str:
    return path.resolve().relative_to(settings.storage_dir.resolve()).as_posix()
