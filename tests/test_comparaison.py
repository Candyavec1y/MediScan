from datetime import date

import pytest

from comparaison.comparateur import comparer
from comparaison.ordonnance import OrdonnanceInvalide, lire_ordonnance

AUJOURDHUI = date(2026, 12, 14)

ORDONNANCE = lire_ordonnance("""{"patient": "Test", "lignes": [
  {"nom": "Paracétamol", "substance": "paracétamol", "dosage": "1000 mg", "quantite": 1},
  {"nom": "Amoxicilline", "substance": "amoxicilline", "dosage": "500 mg", "quantite": 2}
]}""")


def objet(numero, **champs):
    base = {"objet": numero, "cip13": "", "nom": "", "substance": "", "dosage": "", "lot": "L1",
            "peremption": "09/2028", "statut": "lu", "alertes": []}
    return base | champs


PARA = dict(nom="PARACETAMOL DEMO 1000 mg, comprimé", substance="PARACÉTAMOL", dosage="1000 mg")
AMOX = dict(nom="AMOXICILLINE DEMO 500 mg, gélule", substance="AMOXICILLINE", dosage="500 mg")


def codes(rapport):
    return {p["code"] for e in rapport["entrees"] for p in e["problemes"]}


def test_tout_conforme():
    r = comparer([objet(1, **PARA), objet(2, **AMOX), objet(3, **AMOX)], ORDONNANCE, AUJOURDHUI)
    assert r["niveau_global"] == "conforme" and not r["validation_bloquee"]
    assert r["compte"]["conforme"] == 3


def test_perime_est_critique_et_bloque():
    r = comparer([objet(1, **PARA, peremption="11/2026"), objet(2, **AMOX), objet(3, **AMOX)], ORDONNANCE, AUJOURDHUI)
    assert "perime" in codes(r) and r["validation_bloquee"]
    assert r["entrees"][0]["niveau"] == "critique"   # en tête de liste


def test_mauvais_medicament_et_manquant():
    ibu = dict(nom="IBUPROFENE DEMO 400 mg", substance="IBUPROFÈNE", dosage="400 mg")
    r = comparer([objet(1, **ibu), objet(2, **AMOX), objet(3, **AMOX)], ORDONNANCE, AUJOURDHUI)
    assert {"mauvais_medicament", "manquant"} <= codes(r)
    assert [e["niveau"] for e in r["entrees"]] == ["critique", "majeur", "conforme", "conforme"]


def test_mauvais_dosage():
    r = comparer([objet(1, **(PARA | {"dosage": "500 mg"})), objet(2, **AMOX), objet(3, **AMOX)], ORDONNANCE, AUJOURDHUI)
    assert "mauvais_dosage" in codes(r) and r["validation_bloquee"]


def test_dosage_equivalent_en_grammes():
    r = comparer([objet(1, **(PARA | {"dosage": "1 g"})), objet(2, **AMOX), objet(3, **AMOX)], ORDONNANCE, AUJOURDHUI)
    assert r["niveau_global"] == "conforme"


def test_quantite_incorrecte_et_peremption_proche():
    r = comparer([objet(1, **PARA, peremption="03/2027"), objet(2, **AMOX)], ORDONNANCE, AUJOURDHUI)
    assert {"quantite", "peremption_proche"} <= codes(r)
    assert r["niveau_global"] == "majeur" and not r["validation_bloquee"]


def test_illisible_et_desaccord_a_verifier():
    r = comparer([objet(1, **PARA, lot="", alertes=["lot : lectures du texte en désaccord"]),
                  objet(2, **AMOX), objet(3, **AMOX)], ORDONNANCE, AUJOURDHUI)
    assert {"lot_illisible", "desaccord"} <= codes(r)
    assert r["niveau_global"] == "a_verifier"


def test_sans_ordonnance_pas_de_comparaison():
    r = comparer([objet(1, **PARA)], None, AUJOURDHUI)
    assert r["niveau_global"] == "conforme" and not r["avec_ordonnance"]


def test_ordonnance_csv():
    o = lire_ordonnance("nom;substance;dosage;quantite\nDoliprane;paracétamol;1000 mg;2\n", "o.csv")
    assert o["lignes"][0]["quantite"] == 2 and o["lignes"][0]["substance"] == "paracétamol"


def test_ordonnance_invalide():
    with pytest.raises(OrdonnanceInvalide):
        lire_ordonnance('{"lignes": [{"quantite": 1}]}')
    with pytest.raises(OrdonnanceInvalide):
        lire_ordonnance('{"lignes": []}')
