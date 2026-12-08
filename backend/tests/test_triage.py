"""Règles de triage (spécifications §10), appliquées dans l'ordre."""
from app.triage import PRIORITE_ORDRE, evaluer, niveau_confiance


def test_qualite_insuffisante_prime_sur_tout():
    d = evaluer("insuffisante", True, {"pneumothorax"})
    assert (d.priorite, d.regle) == ("qualite_insuffisante", 1)


def test_abstention_prime_sur_les_scores():
    d = evaluer("acceptable", True, {"pneumothorax", "tuberculose"})
    assert (d.priorite, d.regle) == ("non_concluant", 2)


def test_pneumothorax_urgent():
    assert evaluer("acceptable", False, {"pneumothorax", "tuberculose"}).priorite == "urgent"


def test_tuberculose_prioritaire_avec_test_de_confirmation():
    d = evaluer("limite", False, {"tuberculose"})
    assert d.priorite == "prioritaire" and d.regle == 4
    assert "confirmation" in d.message


def test_autres_anomalies_prioritaires():
    for classe in ("pneumonie", "epanchement_pleural", "opacite_pulmonaire", "cardiomegalie"):
        assert evaluer("acceptable", False, {classe}).priorite == "prioritaire"


def test_standard_ne_dit_jamais_normal():
    d = evaluer("acceptable", False, set())
    assert d.priorite == "standard" and d.regle == 6
    assert "normal" not in d.message.lower()
    assert "validation requise" in d.message


def test_ordre_de_la_file():
    ordre = sorted(["standard", "qualite_insuffisante", "urgent", "non_concluant", "prioritaire"], key=PRIORITE_ORDRE.get)
    assert ordre == ["urgent", "prioritaire", "non_concluant", "qualite_insuffisante", "standard"]


def test_niveau_confiance():
    assert niveau_confiance(None) is None
    assert niveau_confiance(0.05) == "elevee"
    assert niveau_confiance(0.15) == "moderee"
    assert niveau_confiance(0.29) == "faible"
