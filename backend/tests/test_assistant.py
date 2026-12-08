"""Garde-fous de l'assistant (spécifications §8) et recherche documentaire."""
from app.routers import assistant
from app.routers.assistant import repondre_regles


def test_refuse_diagnostic_patient():
    for q in ("Quel est le diagnostic de ce patient ?", "A-t-il la tuberculose ?", "Quelle posologie prescrire ?",
              "Est-ce qu'il a la tuberculose ?", "Est-ce que le patient est atteint de TB ?"):
        assert repondre_regles(q, None)[0].startswith("Je ne pose pas de diagnostic"), q


def test_question_de_methode_acceptee():
    for q in ("Quel est l'intérêt de la radiographie dans le diagnostic de la tuberculose ?",
              "Qu'est-ce que la tuberculose MR-RR ?", "Qu'est-ce qu'un test LF-LAM ?"):
        assert not repondre_regles(q, None)[0].startswith("Je ne pose pas"), q


def test_diagnostic_refuse_dans_le_contexte_d_un_examen():
    assert repondre_regles("diagnostic ?", {"analyse": None})[0].startswith("Je ne pose pas")


def test_hors_sujet_je_ne_sais_pas():
    assert repondre_regles("Quelle est la capitale du Japon ?", None)[0].startswith("Je ne sais pas")


def test_reference_internationale_signalee(tmp_path, monkeypatch):
    (tmp_path / "guide.md").write_text(
        "# Guide de référence\nNature : reference\n\n## 6.2.1 Contacts d'une personne atteinte — p. 81\n"
        "Un dépistage doit être réalisé chez tous les contacts familiaux et proches du patient index.\n",
        encoding="utf-8")
    monkeypatch.setattr(assistant, "DOCS_DIRS", [tmp_path])
    monkeypatch.setitem(assistant._cache, "cle", None)
    r, sources, _ = repondre_regles("Quels contacts dépister autour d'un cas ?", None)
    assert sources == [{"document": "Guide de référence", "section": "6.2.1 Contacts d'une personne atteinte — p. 81"}]
    assert "protocole national s'applique" in r


# ---- Moteur Claude (client simulé : aucun appel réseau) ------------------------------

import asyncio
import json
from types import SimpleNamespace


class _FauxMessages:
    def __init__(self, sortie, stop="end_turn"):
        self.sortie, self.stop, self.appels = sortie, stop, []

    async def create(self, **kw):
        self.appels.append(kw)
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text=json.dumps(self.sortie))])


def _faux_client(monkeypatch, sortie, stop="end_turn"):
    msgs = _FauxMessages(sortie, stop)
    monkeypatch.setattr(assistant, "_client_claude", lambda: SimpleNamespace(beta=SimpleNamespace(messages=msgs)))
    return msgs


def _base(tmp_path, monkeypatch):
    (tmp_path / "guide.md").write_text(
        "# Guide national TB\nNature : national\n\n## 4.1 Dépistage des contacts — p. 12\n"
        "Tous les contacts familiaux d'un cas de tuberculose pulmonaire doivent bénéficier d'un dépistage systématique.\n",
        encoding="utf-8")
    monkeypatch.setattr(assistant, "DOCS_DIRS", [tmp_path])
    monkeypatch.setitem(assistant._cache, "cle", None)


CTX = {
    "examen": "EX-2026-0001", "pseudonyme": "PSEUDO-ABC", "statut": "a_valider", "image_secondaire": False,
    "qualite": {"verdict": "bon", "score": 0.9, "defauts": []},
    "analyse": {"modele": "cls 1.0", "abstention": False, "incertitude": 0.1, "confiance": "élevée",
                "scores": {"tuberculose": 0.81}, "seuils": {"tuberculose": 0.5}, "au_dessus": ["tuberculose"],
                "priorite": "haute", "message": "Suspicion", "localisations": [], "largeur": 100, "hauteur": 100},
    "contexte_clinique": {"toux_2_semaines": True, "autre": "M. Koffi, voisin de Mme Adjo", "motif": "Jean Dupont"},
}


def test_contexte_externe_sans_identifiant():
    ext = json.dumps(assistant.contexte_externe(CTX), ensure_ascii=False)
    for interdit in ("EX-2026-0001", "PSEUDO-ABC", "Koffi", "Adjo", "Dupont"):
        assert interdit not in ext
    assert '"toux_2_semaines": true' in ext and "0.81" in ext


def test_claude_reponse_sourcee(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    msgs = _faux_client(monkeypatch, {"reponse": "Le guide prévoit un dépistage systématique des contacts [1].",
                                      "sources": [1, 1, 9], "brouillon": ""})
    r, sources, brouillon = asyncio.run(assistant.repondre_claude("Quels contacts dépister autour d'un cas de tuberculose ?", CTX, []))
    assert r.endswith("[1].") and brouillon is None
    assert sources == [{"document": "Guide national TB", "section": "4.1 Dépistage des contacts — p. 12"}]
    envoye = json.dumps(msgs.appels[0]["messages"], ensure_ascii=False)
    assert "PSEUDO-ABC" not in envoye and "Koffi" not in envoye
    assert msgs.appels[0]["output_config"]["format"]["type"] == "json_schema"


def test_claude_refus_securite(tmp_path, monkeypatch):
    _base(tmp_path, monkeypatch)
    _faux_client(monkeypatch, {}, stop="refusal")
    r, sources, _ = asyncio.run(assistant.repondre_claude("question", None, []))
    assert r.startswith("Je ne peux pas répondre") and sources == []


def test_garde_fou_avant_claude():
    assert assistant.refus_patient("A-t-il la tuberculose ?", None)
    assert assistant.refus_patient("Quelle posologie pour ce patient ?", CTX)
    # Question générale sur un protocole, hors examen : transmise au modèle.
    assert not assistant.refus_patient("Que prévoit le guide pour le traitement de la tuberculose MR ?", None)
