"""Génération des rapports PDF (spécifications §9).

Le rapport porte l'empreinte SHA-256 de son contenu (données canoniques) et un QR code
qui ouvre /verifier/:code. L'empreinte du fichier PDF lui-même est conservée en base
pour détecter toute modification du document hors du système.
"""
import hashlib
import io
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import Session

from .config import settings
from .imaging import abs_path, chemin_examen, rel_path
from .models import Etablissement, Examen, Rapport, Utilisateur, Validation
from .security import decrypt_identity
from .serial import age
from .triage import LIBELLES_CLASSES

NAVY = colors.HexColor("#172338")
GRAPHITE = colors.HexColor("#3b4656")
ACCENT = colors.HexColor("#c2410c")
LIGHT = colors.HexColor("#eef1f5")
RULE = colors.HexColor("#cfd6df")

MENTION_LEGALE = (
    "Ce document est issu d'un outil d'aide à la décision. Le résultat de l'IA ne constitue pas un "
    "diagnostic ; la conclusion engage le professionnel signataire. Toute suspicion de tuberculose doit "
    "être confirmée par un test biologique."
)
DECISIONS = {"valide": "Analyse confirmée", "modifie": "Analyse modifiée", "rejete": "Analyse IA rejetée"}
PRIORITES = {
    "urgent": "Urgent",
    "prioritaire": "Prioritaire",
    "standard": "Standard",
    "non_concluant": "Non concluant",
    "qualite_insuffisante": "Qualité insuffisante",
}


def _register_fonts() -> tuple[str, str]:
    candidates = [
        ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for reg, bold in candidates:
        if Path(reg).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("Body", reg))
            pdfmetrics.registerFont(TTFont("Body-Bold", bold))
            return "Body", "Body-Bold"
    return "Helvetica", "Helvetica-Bold"


FONT, FONT_B = _register_fonts()


def _styles():
    base = ParagraphStyle("base", fontName=FONT, fontSize=9, leading=12, textColor=GRAPHITE, alignment=TA_LEFT)
    return {
        "base": base,
        "small": ParagraphStyle("small", parent=base, fontSize=7.5, leading=9.5),
        "h1": ParagraphStyle("h1", parent=base, fontName=FONT_B, fontSize=14, leading=17, textColor=NAVY),
        "h2": ParagraphStyle("h2", parent=base, fontName=FONT_B, fontSize=10, leading=13, textColor=NAVY, spaceBefore=6, spaceAfter=3),
        "bold": ParagraphStyle("bold", parent=base, fontName=FONT_B),
        "legal": ParagraphStyle("legal", parent=base, fontSize=8, leading=10.5, textColor=NAVY),
    }


def _esc(s: str | None) -> str:
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


def _fmt_dt(d: datetime | None) -> str:
    if not d:
        return "—"
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone().strftime("%d/%m/%Y %H:%M")


def _num(x: float | None) -> str:
    return "—" if x is None else f"{x:.2f}".replace(".", ",")


def _vignettes(ex: Examen, classe: str | None, boites: list[dict]) -> tuple[bytes | None, bytes | None]:
    if not ex.image_path:
        return None, None
    base = Image.open(abs_path(ex.image_path)).convert("RGB")
    w, h = base.size
    radio = base.copy()
    radio.thumbnail((700, 700))
    b1 = io.BytesIO()
    radio.save(b1, format="JPEG", quality=82)

    carte_bytes = None
    analyse = ex.analyses[-1] if ex.analyses else None
    expl = (analyse.resultats or {}).get("explications", {}) if analyse else {}
    if classe and classe in expl:
        try:
            heat = Image.open(abs_path(expl[classe])).convert("RGBA").resize((w, h))
            over = base.convert("RGBA")
            over.alpha_composite(heat)
            draw = ImageDraw.Draw(over)
            for b in boites:
                x1, y1, x2, y2 = b["boite"]
                draw.rectangle([x1, y1, x2, y2], outline=(194, 65, 12, 255), width=max(3, w // 300))
            over = over.convert("RGB")
            over.thumbnail((700, 700))
            b2 = io.BytesIO()
            over.save(b2, format="JPEG", quality=82)
            carte_bytes = b2.getvalue()
        except (FileNotFoundError, ValueError):
            carte_bytes = None
    return b1.getvalue(), carte_bytes


def _qr(url: str) -> bytes:
    img = qrcode.make(url, box_size=6, border=1)
    b = io.BytesIO()
    img.save(b, format="PNG")
    return b.getvalue()


def donnees_rapport(ex: Examen, v: Validation, etab: Etablissement, version: int) -> dict:
    """Données canoniques du rapport : leur empreinte SHA-256 est imprimée sur le document."""
    ident = decrypt_identity(ex.patient.identite_chiffree)
    analyse = ex.analyses[-1] if ex.analyses else None
    qc = ex.controles[-1] if ex.controles else None
    return {
        "etablissement": etab.nom,
        "examen": ex.numero,
        "version": version,
        "patient": {
            "pseudonyme": ex.patient.pseudonyme,
            "nom": f"{ident.get('nom', '')} {ident.get('prenom', '')}".strip(),
            "numero_dossier": ident.get("numero_dossier", ""),
            "sexe": ex.patient.sexe,
            "age": age(ex.patient.date_naissance),
        },
        "date_examen": ex.date.isoformat(),
        "appareil": ex.appareil,
        "incidence": ex.incidence,
        "qualite": {"verdict": qc.verdict, "score": qc.score, "force": qc.force, "motif": qc.motif_force} if qc else None,
        "analyse": None
        if analyse is None
        else {
            "id": analyse.id,
            "modele": f"{analyse.modele_nom} {analyse.modele_version}",
            "abstention": analyse.abstention,
            "incertitude": analyse.incertitude,
            "confiance": analyse.confiance,
            "scores": {r["classe"]: r["score"] for r in analyse.resultats.get("resultats", [])},
            "seuils": analyse.seuils,
            "au_dessus": analyse.au_dessus,
            "priorite": analyse.priorite,
            "message": analyse.message,
        },
        "lecture": {
            "decision": v.decision,
            "corrections": v.corrections,
            "conclusion": v.conclusion,
            "conduite": v.conduite,
            "motif_rejet": v.motif_rejet,
            "valideur": v.valideur.nom,
            "fonction": v.valideur.fonction,
            "signature": v.valideur.signature,
            "date": v.cree_le.isoformat(),
        },
    }


def _pdf(data: dict, ex: Examen, etab: Etablissement, empreinte: str, code: str) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
        title=f"AfriCXR {data['examen']} v{data['version']}", author="AfriCXR-AI",
    )
    els = []
    page_w = A4[0] - 32 * mm

    # En-tête établissement
    head_left = [Paragraph(_esc(etab.nom), st["h2"])]
    if etab.adresse:
        head_left.append(Paragraph(_esc(etab.adresse), st["small"]))
    if etab.agrement:
        head_left.append(Paragraph(f"Agrément : {_esc(etab.agrement)}", st["small"]))
    if etab.entete_rapport:
        head_left.append(Paragraph(_esc(etab.entete_rapport), st["small"]))
    logo = None
    if etab.logo_path:
        try:
            logo = RLImage(str(abs_path(etab.logo_path)), width=22 * mm, height=22 * mm, kind="proportional")
        except Exception:
            logo = None
    head = Table([[logo or "", head_left, Paragraph(f"<b>{_esc(data['examen'])}</b><br/>Version {data['version']}", st["base"])]],
                 colWidths=[26 * mm, page_w - 70 * mm, 44 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (2, 0), (2, 0), "RIGHT")]))
    els += [head, Spacer(1, 4 * mm)]
    els.append(Paragraph("Compte rendu d'aide à la lecture — radiographie thoracique", st["h1"]))
    els.append(Spacer(1, 2 * mm))

    # Patient et examen
    p = data["patient"]
    sexe = {"F": "Féminin", "M": "Masculin"}.get(p["sexe"], p["sexe"])
    rows = [
        ["Patient", f"{p['nom']}  ({p['pseudonyme']})", "N° d'examen", data["examen"]],
        ["Sexe / âge", f"{sexe} / {p['age'] if p['age'] is not None else '—'} ans", "Date et heure", _fmt_dt(ex.date)],
        ["N° de dossier", p["numero_dossier"] or "—", "Appareil / incidence", f"{data['appareil'] or '—'} / {data['incidence']}"],
    ]
    t = Table([[Paragraph(_esc(str(c)), st["bold" if i % 2 == 0 else "base"]) for i, c in enumerate(r)] for r in rows],
              colWidths=[28 * mm, page_w / 2 - 28 * mm, 34 * mm, page_w / 2 - 34 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("BOX", (0, 0), (-1, -1), 0.5, RULE),
                           ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    els += [t]

    # Qualité
    els.append(Paragraph("Qualité de l'image", st["h2"]))
    q = data["qualite"]
    if q:
        txt = f"Contrôle qualité : <b>{_esc(q['verdict'])}</b> (score {_num(q['score'])})."
        if q["force"]:
            txt += f" <font color='#c2410c'><b>Avertissement : analyse forcée malgré une qualité insuffisante</b></font> — motif : {_esc(q['motif'])}."
        els.append(Paragraph(txt, st["base"]))
    else:
        els.append(Paragraph("Aucun contrôle qualité enregistré (lecture humaine seule).", st["base"]))

    # Images
    a = data["analyse"]
    classe_principale = None
    if a and not a["abstention"] and a["scores"]:
        cands = a["au_dessus"] or [max(a["scores"], key=a["scores"].get)]
        classe_principale = max(cands, key=lambda c: a["scores"].get(c, 0))
    boites = []
    if ex.analyses:
        boites = [b for b in ex.analyses[-1].resultats.get("localisations", []) if b["classe"] == classe_principale]
    radio, carte = _vignettes(ex, classe_principale, boites)
    if radio:
        cells = [RLImage(io.BytesIO(radio), width=50 * mm, height=50 * mm, kind="proportional")]
        caps = [Paragraph("Radiographie", st["small"])]
        if carte:
            cells.append(RLImage(io.BytesIO(carte), width=50 * mm, height=50 * mm, kind="proportional"))
            caps.append(Paragraph(f"Carte d'attention — {LIBELLES_CLASSES.get(classe_principale, classe_principale)}", st["small"]))
        it = Table([cells, caps], colWidths=[56 * mm] * len(cells))
        it.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER")]))
        els += [Spacer(1, 2 * mm), it]

    # Analyse IA
    els.append(Paragraph("Analyse IA (aide à la décision — scores de suspicion)", st["h2"]))
    if a is None:
        els.append(Paragraph("Aucune analyse IA (lecture humaine seule).", st["base"]))
    elif a["abstention"]:
        els.append(Paragraph(
            f"<b>Analyse non concluante — lecture humaine requise.</b> Incertitude {_num(a['incertitude'])}. "
            "Aucun score n'est mis en avant.", st["base"]))
    else:
        rows = [["Classe", "Score", "Seuil local", "Version du seuil", "Au-dessus du seuil"]]
        for c, s in a["scores"].items():
            seuil = (a["seuils"] or {}).get(c) or {}
            rows.append([LIBELLES_CLASSES.get(c, c), _num(s), _num(seuil.get("valeur")), seuil.get("version", "—"),
                         "Oui" if c in a["au_dessus"] else "Non"])
        tt = Table(rows, colWidths=[52 * mm, 22 * mm, 26 * mm, 34 * mm, page_w - 134 * mm])
        style = [
            ("FONTNAME", (0, 0), (-1, -1), FONT), ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("FONTNAME", (0, 0), (-1, 0), FONT_B), ("BACKGROUND", (0, 0), (-1, 0), NAVY),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("TEXTCOLOR", (0, 1), (-1, -1), GRAPHITE),
            ("ALIGN", (1, 0), (3, -1), "RIGHT"), ("GRID", (0, 0), (-1, -1), 0.4, RULE),
        ]
        for i, c in enumerate(a["scores"], start=1):
            if c in a["au_dessus"]:
                style += [("TEXTCOLOR", (0, i), (-1, i), ACCENT), ("FONTNAME", (0, i), (-1, i), FONT_B)]
        tt.setStyle(TableStyle(style))
        els.append(tt)
        conf = {"elevee": "élevée", "moderee": "modérée", "faible": "faible"}.get(a["confiance"] or "", "—")
        els.append(Spacer(1, 1.5 * mm))
        els.append(Paragraph(
            f"Niveau de confiance : <b>{conf}</b> · Priorité : <b>{PRIORITES.get(a['priorite'], a['priorite'])}</b> — {_esc(a['message'])}",
            st["base"]))

    # Lecture du professionnel
    lec = data["lecture"]
    bloc = [Paragraph("Lecture du professionnel", st["h2"]),
            Paragraph(f"Décision : <b>{DECISIONS[lec['decision']] if a else 'Lecture humaine (sans analyse IA)'}</b>", st["base"])]
    corr = lec["corrections"] or {}
    if lec["decision"] == "modifie" and corr:
        retenues = ", ".join(LIBELLES_CLASSES.get(c, c) for c in corr.get("classes", [])) or "aucune anomalie retenue"
        bloc.append(Paragraph(f"Anomalies retenues par le professionnel : {_esc(retenues)}", st["base"]))
        if corr.get("priorite"):
            bloc.append(Paragraph(f"Priorité ajustée : {PRIORITES.get(corr['priorite'], corr['priorite'])}", st["base"]))
        if corr.get("zones"):
            bloc.append(Paragraph(f"Zones annotées par le professionnel : {len(corr['zones'])}", st["base"]))
    if lec["decision"] == "rejete" and lec["motif_rejet"]:
        bloc.append(Paragraph(f"Motif du rejet de l'analyse IA : {_esc(lec['motif_rejet'])}", st["base"]))
    bloc.append(Paragraph(f"<b>Conclusion :</b> {_esc(lec['conclusion'])}", st["base"]))
    if lec["conduite"]:
        bloc.append(Paragraph(f"<b>Conduite à tenir :</b> {_esc(lec['conduite'])}", st["base"]))
    els.append(KeepTogether(bloc))

    # Signature + traçabilité + QR
    url = f"{settings.public_base_url.rstrip('/')}/verifier/{code}"
    sig = [
        Paragraph("Validé par", st["h2"]),
        Paragraph(f"<b>{_esc(lec['valideur'])}</b> — {_esc(lec['fonction'])}", st["base"]),
        Paragraph(f"Signature : {_esc(lec['signature']) or '—'}", st["base"]),
        Paragraph(f"Date de validation : {_fmt_dt(datetime.fromisoformat(lec['date']))}", st["base"]),
        Spacer(1, 2 * mm),
        Paragraph("Traçabilité", st["h2"]),
        Paragraph(
            f"Modèle : {_esc(a['modele']) if a else '—'} · Analyse n° {a['id'] if a else '—'}<br/>"
            f"Seuils : {_esc(', '.join(sorted({(s or {}).get('version', '—') for s in (a['seuils'] or {}).values()})) if a else '—')}<br/>"
            f"Empreinte SHA-256 du contenu :<br/><font size='6.5'>{empreinte}</font><br/>"
            f"Code de vérification : <b>{code}</b>",
            st["small"]),
    ]
    qr = RLImage(io.BytesIO(_qr(url)), width=30 * mm, height=30 * mm)
    footer = Table([[sig, [qr, Paragraph("Vérifier ce document<br/>(réseau du centre)", st["small"])]]],
                   colWidths=[page_w - 40 * mm, 40 * mm])
    footer.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "CENTER"),
                                ("LINEABOVE", (0, 0), (-1, 0), 0.6, RULE)]))
    els += [Spacer(1, 3 * mm), KeepTogether([footer])]

    legal = Table([[Paragraph(MENTION_LEGALE, st["legal"])]], colWidths=[page_w])
    legal.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("LINEBEFORE", (0, 0), (0, -1), 2.5, ACCENT),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    els += [Spacer(1, 3 * mm), legal]

    def _page(canvas, d):
        canvas.saveState()
        canvas.setFont(FONT, 7)
        canvas.setFillColor(GRAPHITE)
        pied = etab.pied_rapport or "AfriCXR-AI — outil d'aide à la décision"
        canvas.drawString(16 * mm, 9 * mm, pied[:150])
        canvas.drawRightString(A4[0] - 16 * mm, 9 * mm, f"{data['examen']} · v{data['version']} · page {d.page}")
        canvas.restoreState()

    doc.build(els, onFirstPage=_page, onLaterPages=_page)
    return buf.getvalue()


def generer(db: Session, ex: Examen, v: Validation) -> Rapport:
    etab = db.get(Etablissement, ex.patient.etablissement_id)
    version = (max((r.version for r in ex.rapports), default=0)) + 1
    data = donnees_rapport(ex, v, etab, version)
    canon = json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode()
    empreinte = hashlib.sha256(canon).hexdigest()
    code = secrets.token_urlsafe(9)
    pdf = _pdf(data, ex, etab, empreinte, code)
    path = chemin_examen(ex.numero) / f"rapport_v{version}.pdf"
    path.write_bytes(pdf)
    for r in ex.rapports:
        if r.statut == "final":
            r.statut = "remplace"
    rapport = Rapport(
        examen_id=ex.id, validation_id=v.id, version=version, fichier=rel_path(path),
        empreinte_contenu=empreinte, empreinte_fichier=hashlib.sha256(pdf).hexdigest(), code=code,
    )
    db.add(rapport)
    db.flush()
    rapport.envoye_orthanc = exporter_orthanc(ex, pdf, version)
    return rapport


def exporter_orthanc(ex: Examen, pdf: bytes, version: int) -> bool:
    """Envoie le PDF encapsulé DICOM vers Orthanc si une URL est configurée."""
    import os

    url = os.environ.get("AFRICXR_ORTHANC_URL")
    if not url:
        return False
    try:
        import httpx
        from pydicom.dataset import FileDataset, FileMetaDataset
        from pydicom.uid import ExplicitVRLittleEndian, generate_uid

        meta = FileMetaDataset()
        meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.104.1"  # Encapsulated PDF
        meta.MediaStorageSOPInstanceUID = generate_uid()
        meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
        ds.SOPClassUID = meta.MediaStorageSOPClassUID
        ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
        ds.Modality = "DOC"
        ds.PatientID = ex.patient.pseudonyme
        ds.PatientName = ex.patient.pseudonyme
        ds.StudyInstanceUID = ex.dicom_uid or generate_uid()
        ds.SeriesInstanceUID = generate_uid()
        ds.AccessionNumber = ex.numero[:16]
        ds.DocumentTitle = f"AfriCXR {ex.numero} v{version}"
        ds.MIMETypeOfEncapsulatedDocument = "application/pdf"
        ds.EncapsulatedDocument = pdf if len(pdf) % 2 == 0 else pdf + b"\0"
        out = io.BytesIO()
        ds.save_as(out, enforce_file_format=True)
        r = httpx.post(f"{url.rstrip('/')}/instances", content=out.getvalue(), timeout=20)
        return r.status_code < 300
    except Exception:
        return False
