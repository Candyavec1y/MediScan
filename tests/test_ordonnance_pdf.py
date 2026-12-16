"""Lecture des ordonnances PDF : texte du PDF, scan (OCR), analyse des lignes."""
import pytest

import config
from comparaison.ordonnance import OrdonnanceInvalide, charger_ordonnance, lire_ordonnance
from comparaison.ordonnance_pdf import analyser_lignes, ligne_medicament

EXEMPLES = config.RACINE / "exemples"


def test_ligne_de_medicament():
    l = ligne_medicament("2) Valium (diazépam) 10 mg/2 ml solution injectable, 3 ampoules")
    assert (l["nom"], l["substance"], l["dosage"], l["forme"], l["quantite"]) == \
        ("Valium", "diazépam", "10 mg/2 ml", "solution injectable", 3)
    assert ligne_medicament("Actisoufre 4 mg/50 mg par 10 ml suspension buvable")["dosage"] == "4 mg/50 mg par 10 ml"
    assert ligne_medicament("Poids : 70 kg") is None
    assert ligne_medicament("Paris, le 14/12/2026") is None
    assert ligne_medicament("1 comprimé matin et soir") is None


def test_posologie_n_est_pas_une_quantite():
    o = analyser_lignes(["Doliprane 1000 mg comprimé", "1 comprimé 3 fois par jour", "2 boîtes"])
    assert o["lignes"][0]["quantite"] == 2
    o = analyser_lignes(["Lovenox 4000 UI/0,4 ml seringue", "1 seringue par jour pendant 10 jours"])
    assert o["lignes"][0]["quantite"] == 1


def test_en_tete():
    o = analyser_lignes(["Dr Claire Exemple", "Le 14/12/2026", "Patient : Jean Dupont", "Amoxicilline 1 g"])
    assert (o["prescripteur"], o["date"], o["patient"]) == ("Dr Claire Exemple", "2026-12-14", "Jean Dupont")


def test_pdf_avec_texte():
    o = charger_ordonnance(EXEMPLES / "ordonnance_demo.pdf")
    assert o["lecture"] == "texte du PDF"
    assert [(l["nom"], l["dosage"], l["forme"], l["quantite"]) for l in o["lignes"]] == [
        ("Paracétamol", "1000 mg", "comprimé", 1), ("Amoxicilline", "500 mg", "gélule", 1),
        ("Metformine", "850 mg", "comprimé", 1)]


def test_pdf_scanne_passe_par_l_ocr():
    lus = []

    def faux_ocr(image):
        lus.append(image.shape)
        return ["Dr Exemple", "Patient : Patient Démo", "Metformine 850 mg comprimé"]

    o = charger_ordonnance(EXEMPLES / "ordonnance_demo_scan.pdf", ocr=faux_ocr)
    assert o["lecture"] == "OCR du PDF scanné" and len(lus) == 1
    assert o["lignes"][0]["nom"] == "Metformine"
    with pytest.raises(OrdonnanceInvalide, match="OCR indisponible"):
        charger_ordonnance(EXEMPLES / "ordonnance_demo_scan.pdf")


def test_pdf_invalide():
    with pytest.raises(OrdonnanceInvalide):
        lire_ordonnance(b"pas un pdf", "o.pdf")


def test_ligne_abimee_par_l_ocr():
    # Lu par l'OCR sur un scan : accents perdus ou remplacés
    o = analyser_lignes(["1) Paractamol 1000 mg comprim", "1 comprim 3 fois par jour - 2 bote",
                         "2) Amoxicilline 500 mg gølule", "Qt: 3"])
    assert [(l["forme"], l["quantite"]) for l in o["lignes"]] == [("comprimé", 2), ("gélule", 3)]


def test_molecule_retrouvee_malgre_l_ocr():
    from comparaison.ordonnance import completer_avec_bdpm
    from traitement.bdpm import BDPM

    o = completer_avec_bdpm(analyser_lignes(["Paractamol 1000 mg comprimé"]), BDPM(config.DOSSIER_BDPM_DEMO))
    assert o["lignes"][0]["substance"].upper().startswith("PARAC") and o["lignes"][0]["substance_deduite"]
