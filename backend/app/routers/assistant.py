"""P08 Assistant IA (spécifications §8).

Fonctionne hors ligne. Deux moteurs :
- par défaut, un moteur à règles qui explique les sorties structurées de l'analyse et
  cite la base documentaire validée (recherche par mots-clés) ;
- si AFRICXR_OLLAMA_URL est configurée, un modèle de langage local reçoit la question,
  le contexte non nominatif de l'analyse et les extraits documentaires retrouvés.

Garde-fous : pas de diagnostic ni de prescription, « je ne sais pas » si la base ne
contient pas la réponse, refus hors périmètre, mention « Générée par IA — à vérifier »,
journalisation de chaque échange.
"""
import asyncio
import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..config import settings
from ..db import get_db
from ..models import EchangeAssistant, Examen, Utilisateur
from ..security import has_role, require_roles
from ..triage import LIBELLES_CLASSES

router = APIRouter(prefix="/api/assistant", tags=["assistant"])
ACCES = ("medecin", "radiologue", "personnel", "referent_ia")
MENTION = "Réponse générée par IA — à vérifier."

DOCS_DIRS = [Path(__file__).resolve().parents[1] / "connaissances", settings.storage_dir / "connaissances"]


# ---- Base documentaire ------------------------------------------------------------

@dataclass
class Section:
    document: str
    titre: str
    texte: str
    fichier: str
    nature: str = "autre"  # national | reference | autre
    mots: frozenset = frozenset()
    mots_titre: frozenset = frozenset()


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


STOP = set("le la les de des du un une et ou a au aux en est que qui quoi pour par sur dans ce cette ces il elle on se sa son ses pas ne plus quel quelle quels quelles comment pourquoi l d qu s y ia".split())


def _racine(m: str) -> str:
    """Racine grossière : sans pluriel, 6 premières lettres (dépister ~ dépistage)."""
    if len(m) > 4 and m[-1] in "sx":
        m = m[:-1]
    return m[:6]


def _mots(s: str) -> set[str]:
    mots = {_racine(m) for m in re.findall(r"[a-z0-9]+", _norm(s)) if len(m) > 2 and m not in STOP}
    # Sigles médicaux de deux lettres écrits en capitales (MR, RR, TB, UR…).
    return mots | {m.lower() for m in re.findall(r"(?<![A-Za-z])[A-Z]{2}(?![A-Za-z])", s)}


_cache: dict = {"cle": None, "sections": [], "idf": {}}


def charger_base() -> list[Section]:
    """Lit les documents Markdown (sections « ## »). Mis en cache tant qu'aucun fichier ne change."""
    fichiers = sorted(f for d in DOCS_DIRS if d.exists() for f in d.glob("*.md"))
    cle = tuple((str(f), f.stat().st_mtime_ns) for f in fichiers)
    if cle == _cache["cle"]:
        return _cache["sections"]
    sections: list[Section] = []
    for f in fichiers:
        doc_titre, nature, titre, buf = f.stem, "autre", None, []

        def ajouter():
            if titre and buf:
                texte = " ".join(buf).strip()
                sections.append(Section(doc_titre, titre, texte, f.name, nature,
                                        frozenset(_mots(titre) | _mots(texte)), frozenset(_mots(titre))))

        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                doc_titre = line[2:].strip()
            elif line.startswith("Nature :") and titre is None:
                nature = line.split(":", 1)[1].strip()
            elif line.startswith("## "):
                ajouter()
                titre, buf = line[3:].strip(), []
            elif line.strip():
                buf.append(line.strip())
        ajouter()
    # Poids des mots (IDF) : un mot présent partout (« tuberculose ») compte peu.
    freq: dict[str, int] = {}
    for sec in sections:
        for m in sec.mots:
            freq[m] = freq.get(m, 0) + 1
    n = max(1, len(sections))
    _cache.update(cle=cle, sections=sections, idf={m: math.log(1 + n / f) for m, f in freq.items()})
    return sections


def rechercher(question: str, k: int = 3) -> list[Section]:
    q = _mots(question)
    sections = charger_base()
    idf = _cache["idf"]
    scored = []
    for s in sections:
        communs = q & s.mots
        if len(communs) < 2:
            continue
        score = sum(idf.get(m, 0) for m in communs) + sum(idf.get(m, 0) for m in q & s.mots_titre)
        scored.append((score, s))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:k]]


def _src(s: Section) -> dict:
    return {"document": s.document, "section": s.titre}


def _extrait(s: Section, question: str, taille: int = 480) -> str:
    """Passage de la section le plus proche de la question (fenêtre de phrases)."""
    if len(s.texte) <= taille:
        return s.texte
    q = _mots(question)
    phrases = re.split(r"(?<=[.;:!?])\s+", s.texte)
    meilleur, score_max = 0, -1
    for i in range(len(phrases)):
        fenetre, j = "", i
        while j < len(phrases) and len(fenetre) < taille:
            fenetre += " " + phrases[j]
            j += 1
        score = len(q & _mots(fenetre))
        if score > score_max:
            meilleur, score_max = i, score
    out, j = "", meilleur
    while j < len(phrases) and len(out) < taille:
        out += " " + phrases[j]
        j += 1
    out = out.strip()
    return ("… " if meilleur > 0 else "") + out + (" …" if j < len(phrases) else "")


# ---- Contexte non nominatif de l'examen -------------------------------------------

def contexte_examen(ex: Examen) -> dict:
    """Seuls les résultats structurés et le contexte clinique non nominatif sont utilisés."""
    a = ex.analyses[-1] if ex.analyses else None
    qc = ex.controles[-1] if ex.controles else None
    return {
        "examen": ex.numero,
        "pseudonyme": ex.patient.pseudonyme,
        "statut": ex.statut,
        "image_secondaire": ex.image_secondaire,
        "qualite": {"verdict": qc.verdict, "score": qc.score, "defauts": [d.get("libelle") for d in qc.defauts]} if qc else None,
        "analyse": None if a is None else {
            "modele": f"{a.modele_nom} {a.modele_version}",
            "abstention": a.abstention,
            "incertitude": a.incertitude,
            "confiance": a.confiance,
            "scores": {r["classe"]: r["score"] for r in a.resultats.get("resultats", [])},
            "seuils": {c: (s or {}).get("valeur") for c, s in (a.seuils or {}).items()},
            "au_dessus": a.au_dessus,
            "priorite": a.priorite,
            "message": a.message,
            "localisations": a.resultats.get("localisations", []),
            "largeur": ex.largeur,
            "hauteur": ex.hauteur,
        },
        "contexte_clinique": ex.contexte or {},
    }


def _f(x) -> str:
    return "—" if x is None else f"{x:.2f}".replace(".", ",")


def _region(box: list[int], w: int | None, h: int | None) -> str:
    if not w or not h:
        return "zone signalée"
    cx, cy = (box[0] + box[2]) / 2 / w, (box[1] + box[3]) / 2 / h
    etage = "apicale" if cy < 0.38 else ("moyenne" if cy < 0.62 else "basale")
    # Incidence de face : la gauche de l'image correspond au côté droit du patient.
    cote = "droite" if cx < 0.5 else "gauche"
    return f"région {etage} {cote}"


# ---- Moteur à règles ---------------------------------------------------------------

DIAG = re.compile(r"\b(a[- ]t[- ]il|a[- ]t[- ]elle|est[- ]ce qu.{0,3}(il|elle|le patient|la patiente)\b.{0,15}\b(a|atteinte?|souffre)\b|confirme[rz]? (la|une) tub|prescri|traitement|posologie|dose|antibio)", re.I)
# « Diagnostic » n'est refusé que s'il vise un patient ou l'examen en cours, pas une question de méthode.
DIAG_PATIENT = re.compile(
    r"diagnosti.{0,40}\b(patient|patiente|ce cas|cet examen|cette (radio|image|radiographie))\b|\b(son|mon|quel est le) diagnostic", re.I)
HORS = re.compile(r"\b(meteo|football|politique|recette|blague|bourse|crypto)", re.I)


def repondre_regles(question: str, ctx: dict | None) -> tuple[str, list[dict], str | None]:
    qn = _norm(question)
    if DIAG.search(qn) or DIAG_PATIENT.search(qn) or (ctx and "diagnosti" in qn):
        return (
            "Je ne pose pas de diagnostic et je ne propose pas de prescription. Les résultats de l'IA sont des scores de "
            "suspicion ; la conclusion appartient au professionnel qui valide l'examen. Une suspicion de tuberculose doit "
            "être confirmée par un test biologique selon le parcours diagnostique standard.",
            [{"document": "Notice d'utilisation AfriCXR-AI", "section": "Objet de l'outil"}],
            None,
        )
    if HORS.search(qn):
        return ("Cette question sort du périmètre de l'assistant, limité à l'analyse en cours, aux protocoles chargés "
                "dans la base documentaire et à l'utilisation du logiciel.", [], None)

    a = (ctx or {}).get("analyse")

    if ctx and re.search(r"brouillon|conclusion|redige", qn):
        if a is None:
            return ("Aucune analyse IA n'est disponible pour cet examen : je ne peux pas proposer de brouillon.", [], None)
        if a["abstention"]:
            brouillon = ("Analyse automatique non concluante (incertitude élevée). Lecture humaine : [à compléter]. "
                         "Conduite à tenir : [à compléter].")
        else:
            sus = [LIBELLES_CLASSES.get(c, c).lower() for c in a["au_dessus"]]
            if sus:
                brouillon = (f"Radiographie thoracique de face. L'aide à la lecture signale une suspicion de {', '.join(sus)}. "
                             "Lecture du professionnel : [à compléter — confirmer ou infirmer les anomalies]. ")
                if "tuberculose" in a["au_dessus"]:
                    brouillon += "Orientation vers un test de confirmation de la tuberculose."
            else:
                brouillon = ("Radiographie thoracique de face. L'aide à la lecture ne signale pas d'anomalie au-dessus des seuils "
                             "locaux. Lecture du professionnel : [à compléter].")
        return ("Voici un brouillon de conclusion. Il doit être relu, complété et validé par le médecin avant tout "
                "enregistrement.", [{"document": "Notice d'utilisation AfriCXR-AI", "section": "Validation et rapport"}], brouillon)

    if ctx and re.search(r"absten|non conclu|incertitude", qn):
        if a is None:
            return ("Aucune analyse n'a été produite pour cet examen.", [], None)
        if not a["abstention"]:
            return (f"L'IA ne s'est pas abstenue sur cet examen : incertitude {_f(a['incertitude'])}, sous le seuil "
                    "d'abstention de 0,30.", [{"document": "Notice d'utilisation AfriCXR-AI", "section": "Abstention"}], None)
        q = ctx.get("qualite") or {}
        causes = [d for d in (q.get("defauts") or []) if d]
        txt = f"L'IA s'est abstenue car son incertitude ({_f(a['incertitude'])}) dépasse le seuil d'abstention (0,30)."
        if q.get("verdict") == "limite" or causes:
            txt += f" Le contrôle qualité a jugé l'image « {q.get('verdict')} »" + (f" ({', '.join(causes)})" if causes else "") + "."
        if ctx.get("image_secondaire"):
            txt += " Il s'agit d'une image secondaire (photo de film), moins fiable."
        txt += " Recommandation : lecture humaine et, si la qualité est en cause, nouvelle acquisition."
        return txt, [{"document": "Notice d'utilisation AfriCXR-AI", "section": "Abstention"}], None

    if ctx and re.search(r"zone|influenc|carte|attention|ou se situe|localis", qn):
        if a is None or a["abstention"]:
            return ("Aucune carte d'attention n'est mise en avant pour cet examen.", [], None)
        locs = a["localisations"]
        cible = "tuberculose" if "tb" in qn.split() or "tuberculose" in qn else None
        if cible:
            locs = [l for l in locs if l["classe"] == cible]
        if not locs:
            return ("Aucune zone n'a été localisée au-dessus du seuil pour cette classe. La carte d'attention reste "
                    "consultable dans le visualiseur.", [{"document": "Notice d'utilisation AfriCXR-AI", "section": "Carte d'attention"}], None)
        parts = [f"{LIBELLES_CLASSES.get(l['classe'], l['classe'])} : {_region(l['boite'], a['largeur'], a['hauteur'])} "
                 f"(confiance de localisation {_f(l['confiance'])})" for l in locs]
        return ("Zones ayant le plus influencé le score : " + " ; ".join(parts) + ". La carte d'attention indique les régions "
                "déterminantes pour le modèle, pas les limites exactes d'une lésion : vérifiez qu'elles se situent bien dans "
                "les champs pulmonaires.", [{"document": "Notice d'utilisation AfriCXR-AI", "section": "Carte d'attention"}], None)

    if ctx and re.search(r"expliqu|resultat|pourquoi.*(score|eleve)|score", qn) and not re.search(r"protocole|national", qn):
        if a is None:
            return ("Aucune analyse IA n'est disponible pour cet examen.", [], None)
        if a["abstention"]:
            return ("Analyse non concluante — lecture humaine requise. Aucun score n'est mis en avant.",
                    [{"document": "Notice d'utilisation AfriCXR-AI", "section": "Abstention"}], None)
        lignes = []
        for c in a["au_dessus"]:
            lignes.append(f"{LIBELLES_CLASSES.get(c, c)} : score {_f(a['scores'].get(c))}, au-dessus du seuil local {_f(a['seuils'].get(c))}")
        zones = [f"{LIBELLES_CLASSES.get(l['classe'], l['classe'])} en {_region(l['boite'], a['largeur'], a['hauteur'])}" for l in a["localisations"]]
        if lignes:
            txt = "Résumé : " + " ; ".join(lignes) + "."
            if zones:
                txt += " Zone(s) d'attention : " + ", ".join(zones) + "."
        else:
            txt = "Aucune classe ne dépasse son seuil local. Cela ne signifie pas que la radiographie est normale : la validation reste requise."
        txt += f" Niveau de confiance : {a['confiance'] or '—'} ; priorité : {a['priorite']} ({a['message']})."
        if "tuberculose" in a["au_dessus"]:
            txt += " Le score signale une suspicion à confirmer par un test de confirmation."
        return txt, [{"document": "Notice d'utilisation AfriCXR-AI", "section": "Interprétation des scores"}], None

    # Questions générales : recherche documentaire.
    secs = rechercher(question)
    protocole = re.search(r"protocole|national|que faire|conduite", qn)
    national_charge = any(s.nature == "national" for s in charger_base())
    if protocole and not national_charge and not any(s.nature == "reference" for s in secs):
        return ("Je ne sais pas : le guide du programme national de lutte contre la tuberculose n'est pas encore chargé "
                "dans la base documentaire validée. Le référent médical peut l'ajouter depuis la page Assistant. "
                "En tout état de cause, une suspicion de tuberculose doit être confirmée par un test biologique.", [], None)
    if not secs:
        return ("Je ne sais pas : la base documentaire validée ne contient pas d'information sur cette question.", [], None)
    # Extraits fidèles (aucune reformulation par le moteur à règles), avec leur source.
    retenus = secs[:2]
    txt = "\n\n".join(f"« {_extrait(s, question)} » ({s.titre})" for s in retenus)
    if any(s.nature == "reference" for s in retenus) and not national_charge:
        txt += ("\n\nSource : référence internationale. Le guide du programme national n'est pas chargé ; "
                "en cas de divergence, le protocole national s'applique.")
    sources = [_src(s) for s in retenus]
    return txt, [x for i, x in enumerate(sources) if x not in sources[:i]], None


async def repondre_llm(question: str, ctx: dict | None) -> tuple[str, list[dict]] | None:
    if not settings.ollama_url:
        return None
    secs = rechercher(question, k=4)
    docs = "\n\n".join(f"[{i + 1}] {s.document} — {s.titre}\n{s.texte}" for i, s in enumerate(secs))
    systeme = (
        "Tu es l'assistant d'AfriCXR-AI, outil d'aide à la décision en radiographie thoracique. Réponds en français, "
        "brièvement. N'utilise QUE le contexte d'analyse et les extraits fournis ; cite les extraits par leur numéro [n]. "
        "Si l'information manque, réponds « Je ne sais pas ». Ne pose jamais de diagnostic, ne prescris jamais, ne "
        "contredis pas la validation du médecin. Parle de suspicion et de score, jamais de diagnostic."
    )
    contenu = f"Contexte de l'analyse (non nominatif) : {ctx}\n\nExtraits :\n{docs or '(aucun)'}\n\nQuestion : {question}"
    try:
        async with httpx.AsyncClient(timeout=90) as c:
            r = await c.post(f"{settings.ollama_url.rstrip('/')}/api/chat", json={
                "model": settings.ollama_model, "stream": False,
                "messages": [{"role": "system", "content": systeme}, {"role": "user", "content": contenu}],
            })
            r.raise_for_status()
            return r.json()["message"]["content"].strip(), [_src(s) for s in secs]
    except Exception:
        return None


# ---- Routes -----------------------------------------------------------------------

class QuestionIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    examen_id: int | None = None


def echange_dict(e: EchangeAssistant) -> dict:
    return {"id": e.id, "examen_id": e.examen_id, "question": e.question, "reponse": e.reponse, "sources": e.sources,
            "brouillon": e.brouillon, "signale": e.signale, "mention": MENTION, "cree_le": e.cree_le}


@router.post("/questions")
async def poser(body: QuestionIn, user: Utilisateur = Depends(require_roles(*ACCES)), db: Session = Depends(get_db)):
    ctx = None
    ex = None
    if body.examen_id:
        ex = db.get(Examen, body.examen_id)
        if ex is None or ex.patient.etablissement_id != user.etablissement_id:
            raise HTTPException(404, "Examen introuvable")
        ctx = contexte_examen(ex)
    reponse, sources, brouillon = repondre_regles(body.question, ctx)
    # Le LLM local n'est sollicité que hors refus (diagnostic / hors sujet) et hors brouillon.
    if brouillon is None and not reponse.startswith(("Je ne pose pas", "Cette question sort")):
        llm = await repondre_llm(body.question, ctx)
        if llm:
            reponse, sources = llm
    e = EchangeAssistant(utilisateur_id=user.id, examen_id=ex.id if ex else None, question=body.question,
                         reponse=reponse, sources=sources, brouillon=brouillon)
    db.add(e)
    db.commit()
    audit.log(db, "assistant_question", user=user, objet=f"examen:{ex.numero}" if ex else None,
              details={"echange": e.id, "sources": len(sources)})
    return echange_dict(e)


@router.get("/historique")
def historique(examen_id: int | None = None, user: Utilisateur = Depends(require_roles(*ACCES)), db: Session = Depends(get_db)):
    stmt = select(EchangeAssistant).where(EchangeAssistant.utilisateur_id == user.id)
    if examen_id:
        stmt = stmt.where(EchangeAssistant.examen_id == examen_id)
    rows = db.scalars(stmt.order_by(EchangeAssistant.id.desc()).limit(100)).all()
    return [echange_dict(e) for e in reversed(rows)]


class SignalIn(BaseModel):
    motif: str = Field(min_length=3, max_length=1000)


@router.post("/echanges/{eid}/signaler")
def signaler(eid: int, body: SignalIn, user: Utilisateur = Depends(require_roles(*ACCES)), db: Session = Depends(get_db)):
    e = db.get(EchangeAssistant, eid)
    if e is None or e.utilisateur_id != user.id:
        raise HTTPException(404)
    e.signale = True
    e.motif_signalement = body.motif
    db.commit()
    audit.log(db, "assistant_signalement", user=user, technique=True, details={"echange": e.id, "motif": body.motif})
    return {"ok": True}


@router.get("/signalements")
def signalements(user: Utilisateur = Depends(require_roles("referent_ia")), db: Session = Depends(get_db)):
    rows = db.scalars(select(EchangeAssistant).where(EchangeAssistant.signale.is_(True)).order_by(EchangeAssistant.id.desc())).all()
    return [{"id": e.id, "question": e.question, "reponse": e.reponse, "motif": e.motif_signalement, "cree_le": e.cree_le} for e in rows]


@router.get("/documents")
def documents(user: Utilisateur = Depends(require_roles(*ACCES, "admin"))):
    docs = {}
    for s in charger_base():
        d = docs.setdefault(s.fichier, {"fichier": s.fichier, "titre": s.document, "nature": s.nature, "sections": [], "extraits": 0})
        d["extraits"] += 1
        t = s.titre.split(" — p. ")[0]
        if t not in d["sections"]:
            d["sections"].append(t)
    return {"documents": list(docs.values()), "moteur": "llm_local" if settings.ollama_url else "regles"}


@router.post("/documents")
async def ajouter_document(fichier: UploadFile = File(...), titre: str = Form(..., min_length=3, max_length=150),
                           nature: str = Form("autre"),
                           user: Utilisateur = Depends(require_roles("medecin", "radiologue")), db: Session = Depends(get_db)):
    """Ajout d'un document validé par un médecin référent : PDF, Markdown (sections « ## ») ou texte."""
    from ..documents_pdf import NATURES, pdf_en_markdown

    if nature not in NATURES:
        raise HTTPException(400, "Nature inconnue (national, reference ou autre)")
    nom_fichier = (fichier.filename or "").lower()
    if not nom_fichier.endswith((".md", ".txt", ".pdf")):
        raise HTTPException(400, "Format attendu : PDF, Markdown (.md) ou texte (.txt)")
    data = await fichier.read()
    if len(data) > 80 * 1024 * 1024:
        raise HTTPException(413, "Document trop volumineux (80 Mo maximum)")
    if nom_fichier.endswith(".pdf"):
        try:
            contenu, n = await asyncio.to_thread(pdf_en_markdown, data, titre, nature)
        except Exception as exc:
            raise HTTPException(400, "PDF illisible (document scanné sans texte ?)") from exc
        if n == 0:
            raise HTTPException(400, "Aucun texte exploitable dans ce PDF (document scanné ?)")
    else:
        texte = data.decode("utf-8", errors="replace")
        if "## " not in texte:
            texte = f"## {titre}\n{texte}"
        contenu = f"# {titre}\nNature : {nature}\n\n{texte}"
    nom = re.sub(r"[^a-z0-9]+", "_", _norm(titre)).strip("_")[:60] or "document"
    d = settings.storage_dir / "connaissances"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{nom}.md").write_text(contenu, encoding="utf-8")
    audit.log(db, "document_assistant_ajoute", user=user, objet=f"document:{nom}", details={"nature": nature})
    return {"ok": True}
