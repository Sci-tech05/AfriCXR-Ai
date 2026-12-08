"""Garde-fous de l'assistant (spécifications §8) et recherche documentaire."""
from app.routers import assistant
from app.routers.assistant import repondre_regles


def test_refuse_diagnostic_patient():
    for q in ("Quel est le diagnostic de ce patient ?", "A-t-il la tuberculose ?", "Quelle posologie prescrire ?"):
        assert repondre_regles(q, None)[0].startswith("Je ne pose pas de diagnostic"), q


def test_question_de_methode_acceptee():
    r = repondre_regles("Quel est l'intérêt de la radiographie dans le diagnostic de la tuberculose ?", None)[0]
    assert not r.startswith("Je ne pose pas")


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
