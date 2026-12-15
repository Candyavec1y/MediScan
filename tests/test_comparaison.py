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


def test_generique_meme_molecule_conforme():
    # La comparaison porte sur la molécule, pas sur le nom commercial
    generique = dict(nom="AMOXICILLINE BIOGARAN 500 mg, gélule", substance="AMOXICILLINE", dosage="500 mg", forme="gélule")
    r = comparer([objet(1, **PARA), objet(2, **generique), objet(3, **generique)], ORDONNANCE, AUJOURDHUI)
    assert r["niveau_global"] == "conforme"


def test_mauvaise_forme_critique():
    o = lire_ordonnance('{"lignes": [{"substance": "diazépam", "dosage": "10 mg/2 ml", "forme": "solution injectable"}]}')
    comprime = dict(nom="VALIUM 10 mg, comprimé sécable", substance="DIAZÉPAM", dosage="10 mg/2 ml", forme="comprimé sécable")
    r = comparer([objet(1, **comprime)], o, AUJOURDHUI)
    assert "mauvaise_forme" in codes(r) and r["validation_bloquee"]


def test_forme_prescrite_plus_generale_acceptee():
    o = lire_ordonnance('{"lignes": [{"substance": "ibuprofène", "dosage": "400 mg", "forme": "comprimé"}]}')
    ibu = dict(nom="IBUPROFENE DEMO 400 mg", substance="IBUPROFÈNE", dosage="400 mg", forme="comprimé pelliculé")
    assert comparer([objet(1, **ibu)], o, AUJOURDHUI)["niveau_global"] == "conforme"


def test_en_direct_ligne_en_attente_puis_manquante_en_fin_de_lot():
    en_direct = comparer([objet(1, **PARA)], ORDONNANCE, AUJOURDHUI, final=False)
    assert "manquant" not in codes(en_direct)
    assert [l["etat"] for l in en_direct["lignes"]] == ["complet", "en_attente"]
    fin = comparer([objet(1, **PARA)], ORDONNANCE, AUJOURDHUI, final=True)
    assert "manquant" in codes(fin)


def test_quantite_en_trop_signalee_en_direct():
    r = comparer([objet(1, **PARA), objet(2, **PARA)], ORDONNANCE, AUJOURDHUI, final=False)
    assert "quantite" in codes(r) and r["lignes"][0]["etat"] == "excedent"


def test_ordonnance_completee_par_la_bdpm():
    import config
    from comparaison.ordonnance import completer_avec_bdpm
    from traitement.bdpm import BDPM

    o = lire_ordonnance('{"lignes": [{"nom": "Paracetamol demo", "dosage": "1000 mg", "quantite": 1}]}')
    completer_avec_bdpm(o, BDPM(config.DOSSIER_BDPM_DEMO))
    assert o["lignes"][0]["substance"] and o["lignes"][0]["substance_deduite"]
