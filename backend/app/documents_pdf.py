"""Conversion d'un guide PDF en Markdown pour la base documentaire de l'assistant.

Le découpage suit les signets du PDF (chapitres, sous-sections, annexes) ; chaque
section est coupée en extraits d'environ 1 500 caractères, titrés avec la page, pour
que l'assistant cite une source précise (« 3.1 Tuberculose active — p. 45 »).
Sans signets, le texte est découpé par pages.

Usage en ligne de commande (depuis backend/) :
    python -m app.documents_pdf "guide.pdf" "Titre du document" [national|reference|autre]
"""
import io
import re
import sys
import unicodedata
from pathlib import Path

TAILLE_EXTRAIT = 1500
SERVICE = re.compile(r"^(acronymes|abr[ée]viations|sigles|remerciements|table des mati[èe]res|sommaire|liste des (tableaux|figures)|r[ée]f[ée]rences|bibliographie)", re.I)
NATURES = {"national": "Guide du programme national", "reference": "Référence internationale", "autre": "Document validé"}


def _propre(s: str) -> str:
    s = s.replace("\xa0", " ").replace("’", "'")
    s = re.sub(r"-\n(?=[a-zà-ÿ])", "", s)  # césures de fin de ligne
    return re.sub(r"[ \t]+", " ", s)


def _cle(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if not unicodedata.combining(c)))


def _signets(reader) -> list[tuple[str, int]]:
    out: list[tuple[str, int]] = []

    def parcourir(items):
        for x in items:
            if isinstance(x, list):
                parcourir(x)
                continue
            try:
                page = reader.get_destination_page_number(x)
            except Exception:
                continue
            titre = re.sub(r"\s+", " ", _propre(x.title)).strip()
            if titre:
                out.append((titre, page))

    parcourir(reader.outline or [])
    # Doublons (signets répétés par certains logiciels de mise en page), ordre conservé.
    vus, uniques = set(), []
    for t, p in out:
        if (t, p) not in vus:
            vus.add((t, p))
            uniques.append((t, p))
    uniques.sort(key=lambda t: t[1])  # tri stable
    return uniques


def _sommaire(pages: list[str]) -> list[tuple[str, int]]:
    """Sans signets : lit la table des matières imprimée (« Titre ....... 12 ») et
    retrouve chaque titre dans le corps du document, à partir de la page annoncée."""
    entrees: list[tuple[str, int]] = []
    for texte in pages[:15]:
        for ligne in texte.splitlines():
            m = re.match(r"\s*(.+?)\s*[.…]{4,}\s*(\d{1,4})\s*$", ligne)
            if m:
                entrees.append((re.sub(r"\s+", " ", m.group(1)).strip(), int(m.group(2))))
    if len(entrees) < 3:
        return []
    fin_sommaire = max(i for i, t in enumerate(pages[:15]) if re.search(r"[.…]{4,}\s*\d", t))
    out, depart = [], fin_sommaire + 1
    for titre, page_imprimee in entrees:
        # Le numéro imprimé peut être décalé par rapport à la page du PDF : on cherche autour.
        candidats = sorted(range(depart, len(pages)), key=lambda q: abs(q + 1 - page_imprimee))[:6]
        trouve = next((q for q in sorted(candidats) if _position(pages[q], titre) is not None), None)
        if trouve is not None:
            out.append((titre, trouve))
            depart = trouve
    return out


def _position(texte: str, titre: str) -> int | None:
    """Position du titre dans le texte d'une page (comparaison sans espaces ni accents)."""
    cible = _cle(titre)[:30]
    if len(cible) < 4:
        return None
    cles, index = [], []
    for i, c in enumerate(texte):
        k = _cle(c)
        if k:
            cles.append(k)
            index.extend([i] * len(k))
    pos = "".join(cles).find(cible)
    return index[pos] if pos >= 0 else None


def _extraits(morceaux: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Regroupe (page, texte) en extraits d'environ TAILLE_EXTRAIT caractères."""
    out, page0, buf = [], None, ""
    for page, texte in morceaux:
        for para in re.split(r"\n(?=[A-ZÀ-Ý•\-–\d])", texte):
            para = re.sub(r"\s*\n\s*", " ", para).strip()
            if not para:
                continue
            if page0 is None:
                page0 = page
            if len(buf) + len(para) > TAILLE_EXTRAIT and buf:
                out.append((page0, buf))
                page0, buf = page, ""
            buf = f"{buf} {para}".strip()
    if buf:
        out.append((page0, buf))
    return out


def pdf_en_markdown(data: bytes, titre: str, nature: str = "autre") -> tuple[str, int]:
    """Renvoie (markdown, nombre d'extraits)."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = [_propre(p.extract_text() or "") for p in reader.pages]
    signets = _signets(reader) or _sommaire(pages)
    sections: list[tuple[str, list[tuple[int, str]]]] = []
    if signets:
        for i, (t, p) in enumerate(signets):
            fin_page = signets[i + 1][1] if i + 1 < len(signets) else len(pages) - 1
            suivant = signets[i + 1][0] if i + 1 < len(signets) else None
            morceaux = []
            for q in range(p, fin_page + 1):
                texte = pages[q]
                if q == p:
                    debut = _position(texte, t)
                    texte = texte[debut:] if debut is not None else texte
                if q == fin_page and suivant is not None:
                    coupe = _position(texte, suivant)
                    if coupe is not None:
                        texte = texte[:coupe]
                    elif q != p:
                        continue  # la section suivante occupe cette page
                morceaux.append((q + 1, texte))
            sections.append((t, morceaux))
    else:
        sections = [(f"Pages {q + 1}–{min(q + 2, len(pages))}", [(q + 1, pages[q]), *([(q + 2, pages[q + 1])] if q + 1 < len(pages) else [])])
                    for q in range(0, len(pages), 2)]

    lignes = [f"# {titre}", f"Nature : {nature}", ""]
    n = 0
    for t, morceaux in sections:
        if SERVICE.search(t):
            continue  # pages de service : rien à citer
        for page, texte in _extraits(morceaux):
            if len(texte) < 80 or len(re.sub(r"[\d\s]+", " ", texte.replace(t, "")).strip()) < 120:
                continue  # titres seuls, pages de garde de chapitre, pages blanches
            if len(re.findall(r"\.{5,}|…{3,}", texte)) >= 3:
                continue  # table des matières (lignes de points de conduite)
            lignes += [f"## {t} — p. {page}", texte.lstrip("#").strip(), ""]
            n += 1
    return "\n".join(lignes), n


if __name__ == "__main__":
    from .config import settings

    chemin, titre = Path(sys.argv[1]), sys.argv[2]
    nature = sys.argv[3] if len(sys.argv) > 3 else "autre"
    md, n = pdf_en_markdown(chemin.read_bytes(), titre, nature)
    nom = re.sub(r"[^a-z0-9]+", "_", _cle(titre) and unicodedata.normalize("NFKD", titre.lower()).encode("ascii", "ignore").decode()).strip("_")[:60]
    dest = settings.storage_dir / "connaissances" / f"{nom}.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(md, encoding="utf-8")
    print(f"{n} extraits écrits dans {dest}")
