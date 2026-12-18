from pathlib import Path

import config
from traitement.bdpm import BDPM, nom_court
from traitement.datamatrix import GS, decoder_gs1
from traitement.extraction import extraire_champs, normaliser_date
from traitement.fusion import fusionner, voter
from traitement.normalisation import dosage_canonique, memes_dosages


# --- Datamatrix ------------------------------------------------------------
def test_gs1_format_lisible():
    d = decoder_gs1("(01)03400955832072(17)270930(10)15A12(21)ABC")
    assert d == {"cip13": "3400955832072", "peremption": "09/2027", "lot": "15A12", "serie": "ABC"}


def test_gs1_format_brut_avec_separateur():
    d = decoder_gs1("]d20103400955832072172709001015A12" + GS + "21XYZ")
    assert d["cip13"] == "3400955832072" and d["peremption"] == "09/2027"
    assert d["lot"] == "15A12" and d["serie"] == "XYZ"


def test_gs1_separateur_ecrit_par_zxing3():
    d = decoder_gs1("0103400955832072172709301015A12<GS>21XYZ")
    assert d["lot"] == "15A12" and d["serie"] == "XYZ"


def test_gs1_invalide_ne_devine_rien():
    assert decoder_gs1("bonjour") == {"cip13": "", "peremption": "", "lot": "", "serie": ""}
    assert decoder_gs1("(01)05012345678900(17)271330")["cip13"] == ""   # pas un CIP français
    assert decoder_gs1("(17)271330")["peremption"] == ""                # mois 13


# --- Extraction ------------------------------------------------------------
def test_normaliser_date():
    assert normaliser_date("09/2027") == "09/2027"
    assert normaliser_date("9-27") == "09/2027"
    assert normaliser_date("2027-09") == "09/2027"
    assert normaliser_date("30/09/2027") == "09/2027"
    assert normaliser_date("SEP 2027") == "09/2027"
    assert normaliser_date("JUIN 2027") == "06/2027"
    assert normaliser_date("JUIL. 2027") == "07/2027"
    assert normaliser_date("13/2027") == ""
    assert normaliser_date("JUI 2027") == ""   # juin ou juillet ? on ne devine pas


def test_extraire_lot_et_peremption():
    champs = extraire_champs([("Doliprane 1000 mg", 0.98), ("Lot : 15A12", 0.95), ("EXP 09/2027", 0.9)])
    assert champs["lot"] == [("15A12", 0.95)]
    assert champs["peremption"] == [("09/2027", 0.9)]
    assert champs["dosage"] == [("1000 mg", 0.98)]


def test_extraire_mot_cle_et_valeur_sur_deux_lignes():
    champs = extraire_champs([("LOT", 0.99), ("15A12", 0.9), ("Pér.", 0.9), ("09-2027", 0.8)])
    assert ("15A12", 0.9) in champs["lot"]
    assert ("09/2027", 0.8) in champs["peremption"]


def test_extraire_ignore_les_faux_mots_cles():
    champs = extraire_champs([("LOTION 200 ml", 0.9), ("PILOTE", 0.9)])
    assert champs["lot"] == []


# --- Fusion ----------------------------------------------------------------
def test_vote_majoritaire():
    v = voter([("15A12", 0.9), ("15A12", 0.8), ("15AI2", 0.95)])
    assert v["valeur"] == "15A12" and not v["desaccord"]


def test_vote_sans_majorite_est_un_desaccord():
    v = voter([("15A12", 0.9), ("15AI2", 0.95)])
    assert v["desaccord"]


def test_datamatrix_prioritaire_et_desaccord_signale():
    dm = [{"cip13": "3400955832072", "lot": "15A12", "peremption": "09/2027", "serie": ""}]
    ocr = [{"lot": [("15A13", 0.9)], "peremption": [("09/2027", 0.9)], "dosage": []}]
    f = fusionner(dm, ocr)
    assert f["lot"]["valeur"] == "15A12" and f["lot"]["source"] == "datamatrix"
    assert len(f["alertes"]) == 1 and "lot" in f["alertes"][0]


def test_champ_illisible_reste_vide():
    f = fusionner([], [{"lot": [], "peremption": [], "dosage": []}])
    assert f["lot"]["valeur"] == "" and f["peremption"]["valeur"] == ""


# --- Dosages ---------------------------------------------------------------
def test_dosages_equivalents():
    assert dosage_canonique("1 g") == dosage_canonique("1000 mg")
    assert memes_dosages("500 mg", "0,5 g") is True
    assert memes_dosages("500 mg", "1 g") is False
    assert memes_dosages("", "1 g") is None


# --- BDPM ------------------------------------------------------------------
def test_nom_court():
    assert nom_court("DOLIPRANE 1000 mg, comprimé") == "DOLIPRANE"
    assert nom_court("AMOXICILLINE BIOGARAN 500 mg, gélule") == "AMOXICILLINE BIOGARAN"


def test_bdpm_par_cip13():
    bdpm = BDPM(config.DOSSIER_BDPM_DEMO)
    fiche = bdpm.par_cip13("3400999000042")
    assert fiche["nom"].startswith("METFORMINE DEMO")
    assert fiche["substance"] == "METFORMINE"      # fraction thérapeutique préférée
    assert fiche["dosage"] == "850 mg"              # dosage de la boîte, pas 662,9 mg
    assert bdpm.par_cip13("3400000000000") is None


def test_bdpm_par_texte_approche():
    bdpm = BDPM(config.DOSSIER_BDPM_DEMO)
    fiche = bdpm.par_texte(["Amoxiciline DEM0", "500 mg", "gélules"], ["500 mg"])
    assert fiche and fiche["cis"] == "60000002" and not fiche["ambigu"]
    assert bdpm.par_texte(["texte sans rapport"], []) is None


def test_bdpm_lit_le_windows_1252(tmp_path: Path):
    for nom in ("CIS_bdpm.txt", "CIS_CIP_bdpm.txt", "CIS_COMPO_bdpm.txt"):
        contenu = (config.DOSSIER_BDPM_DEMO / nom).read_text(encoding="utf-8")
        (tmp_path / nom).write_bytes(contenu.encode("cp1252"))
    assert BDPM(tmp_path).par_cip13("3400999000011")["substance"] == "PARACÉTAMOL"


def test_dosages_en_toutes_lettres():
    assert dosage_canonique("75 microgrammes") == dosage_canonique("0,075 mg")
    assert dosage_canonique("1 gramme") == dosage_canonique("1000 mg")


def test_bdpm_prefere_la_presentation_la_plus_precise(tmp_path: Path):
    lignes = {
        "CIS_bdpm.txt": "1\tVALIUM 10 mg, comprimé sécable\n2\tVALIUM 10 mg/2 ml, solution injectable\n",
        "CIS_CIP_bdpm.txt": "",
        "CIS_COMPO_bdpm.txt": "1\tc\t1\tDIAZÉPAM\t10 mg\tx\tSA\t1\n2\ts\t1\tDIAZÉPAM\t0,50 g\tx\tSA\t1\n",
    }
    for nom, contenu in lignes.items():
        (tmp_path / nom).write_text(contenu, encoding="utf-8")
    fiche = BDPM(tmp_path).par_texte(["VALIUM", "Diazépam", "10 mg - 2 mL"], ["10 mg", "2 ml"])
    assert fiche["cis"] == "2" and not fiche["ambigu"]


def test_mots_cles_abimes_par_un_reflet():
    # Lu sur une vraie photo de flacon : « Lot » et « EXP » ont perdu une lettre
    champs = extraire_champs([("Lt:25052301", 0.99), ("EP:12 2028", 0.99)])
    assert champs["lot"] == [("25052301", 0.99)]
    assert champs["peremption"] == [("12/2028", 0.99)]
    assert extraire_champs([("ALT 25", 0.9), ("STEP 12 2028", 0.9)]) == {"lot": [], "peremption": [], "dosage": []}


def test_plusieurs_dosages_lus_ne_sont_pas_un_desaccord():
    f = fusionner([], [{"lot": [], "peremption": [], "dosage": [("10 mg", 0.98), ("2 ml", 0.99)]}])
    assert f["alertes"] == []


def test_bdpm_nom_d_un_seul_mot_exige_une_forte_ressemblance(tmp_path: Path):
    for nom, contenu in {"CIS_bdpm.txt": "1\tALPRESS L.P. 5 mg, comprimé\n", "CIS_CIP_bdpm.txt": "",
                         "CIS_COMPO_bdpm.txt": "1\tc\t1\tPRAZOSINE\t5 mg\tx\tSA\t1\n"}.items():
        (tmp_path / nom).write_text(contenu, encoding="utf-8")
    bdpm = BDPM(tmp_path)
    assert bdpm.par_texte(["Durée de conservation après ouverture"], []) is None   # « après » ≠ ALPRESS
    assert bdpm.par_texte(["ALPRES 5 mg"], ["5 mg"])["dosage"] == "5 mg"


def test_date_annee_irrealiste_rejetee():
    # « 10.00 ml » lu après « EXP » ne doit pas devenir 10/2000
    from traitement.extraction import normaliser_date
    assert normaliser_date("10.00") == ""
    assert normaliser_date("01/11/26") == "11/2026"


def test_masse_texte_prefere_la_lecture_la_plus_riche():
    from traitement.ocr import masse_texte
    droite = [("Lo:A 170", 0.8), ("a", 0.6)]
    tournee = [("Lot: PA170", 0.96), ("EXP:01/11/26", 1.0)]
    assert masse_texte(tournee) > masse_texte(droite)
    assert masse_texte([("bruit", 0.3)]) == 0


def test_lot_avec_prefixe_separe():
    lots = lambda texte: [v for v, _ in extraire_champs([(texte, 0.9)])["lot"]]
    assert lots("Lot: PA 170") == ["PA170"]
    assert lots("LOT 15A12 09/2027") == ["15A12"]
    assert lots("Lot: 25052301") == ["25052301"]


def test_nom_contredit_par_le_dosage_non_retenu(tmp_path):
    # Vidéo de la seringue Lovenox : « énoxapare » + « 40 mg » rapprochés de NOXAP (gaz
    # médicinal, dosages en ppm). Le nom n'est pas adopté : objet non identifié, alerte.
    import numpy as np
    from traitement.pipeline import Traitement

    for nom, contenu in {"CIS_bdpm.txt": "1\tNOXAP 200 ppm mole/mole, gaz médicinal comprimé\n",
                         "CIS_CIP_bdpm.txt": "",
                         "CIS_COMPO_bdpm.txt": "1\tg\t1\tMONOXYDE D'AZOTE\t200 ppm\tx\tSA\t1\n"}.items():
        (tmp_path / nom).write_text(contenu, encoding="utf-8")

    class FauxOCR:
        disponible = True
        def lire_orientee(self, image, sens):
            return [("NOXAP", 0.95), ("énoxapare", 0.9), ("(40 mg", 0.9)], 0

    traitement = Traitement(bdpm=BDPM(tmp_path), ocr=FauxOCR())
    resultat = traitement.analyser(1, [(tmp_path / "a.jpg", np.zeros((10, 10, 3), np.uint8))], [], tmp_path, 1)
    assert resultat["nom"] == ""
    assert resultat["statut"] == "à vérifier"
    assert any("pour NOXAP : rapprochement non retenu" in a for a in resultat["alertes"])


def test_nom_d_un_seul_mot_abime_accepte_si_le_dosage_confirme(tmp_path: Path):
    # Lu sur une vraie photo de flacon d'Oramorph : « Iramorph » et « 20ng/1ml »
    for nom, contenu in {"CIS_bdpm.txt": "1\tORAMORPH 20 mg/1 ml, solution buvable en gouttes\n",
                         "CIS_CIP_bdpm.txt": "",
                         "CIS_COMPO_bdpm.txt": "1\ts\t1\tSULFATE DE MORPHINE\t20 mg\tx\tSA\t1\n"}.items():
        (tmp_path / nom).write_text(contenu, encoding="utf-8")
    champs = extraire_champs([("Iramorph", 0.99), ("20ng/1ml", 0.94)])
    assert [d for d, _ in champs["dosage"]] == ["20 mg", "1 ml"]
    bdpm = BDPM(tmp_path)
    assert bdpm.par_texte(["Iramorph"], []) is None                       # sans dosage : trop incertain
    assert bdpm.par_texte(["Iramorph", "20ng/1ml"], ["20 mg", "1 ml"])["cis"] == "1"


def test_deux_faces_d_un_meme_objet_ne_sont_pas_des_doublons():
    import cv2
    import numpy as np
    from traitement.nettete import dhash

    fond = np.full((400, 600), 200, np.uint8)
    face_a, face_b = fond.copy(), fond.copy()
    cv2.putText(face_a, "ORAMORPH 20 mg", (150, 200), cv2.FONT_HERSHEY_SIMPLEX, 1, 0, 2)
    cv2.rectangle(face_b, (150, 170), (450, 230), 0, 2)                  # code-barres de l'autre face
    for x in range(160, 440, 8):
        cv2.line(face_b, (x, 175), (x, 225), 0, 3)
    assert np.count_nonzero(dhash(face_a) != dhash(face_b)) > config.DISTANCE_DOUBLON
    assert np.count_nonzero(dhash(face_a) != dhash(face_a.copy())) == 0
