"""Enchaîne les étapes du traitement d'un objet et écrit le résultat.

    photos JPEG d'un objet (une par caméra, ou importées dans l'onglet Simulation)
      1. tri          : netteté (variance du Laplacien), doublons (dHash)        -> photos retenues
      2. Datamatrix   : zxing-cpp, décodage GS1                                  -> CIP13, lot, péremption
      3. OCR          : PaddleOCR, avec recherche du sens de lecture             -> lignes de texte
      4. extraction   : expressions régulières (« LOT », « EXP », dosages)       -> candidats par champ
      5. fusion       : vote entre photos, Datamatrix prioritaire                -> une valeur par champ
      6. identification : BDPM, par CIP13 ou recherche approchée (rapidfuzz)     -> médicament
      7. résultat     : JSON de l'objet, avec le détail de chaque étape

Utilisation en ligne de commande (sur un dossier de photos) :
    python -m traitement.pipeline acquisition/photos/demo/objet_001
"""
import json
import logging
import time
from pathlib import Path

import config

from .bdpm import BDPM
from .datamatrix import decoder_gs1, lire_datamatrix
from .extraction import extraire_champs
from .fusion import fusionner
from .nettete import charger, selectionner_images
from .ocr import MoteurOCR, masse_texte

log = logging.getLogger(__name__)

EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}


def images_du_dossier(dossier: Path) -> list[Path]:
    return sorted(p for p in Path(dossier).iterdir() if p.suffix.lower() in EXTENSIONS)


def _relatif(chemin, racine: Path) -> str:
    try:
        return Path(chemin).relative_to(racine).as_posix()
    except ValueError:
        return Path(chemin).name


class Traitement:
    """Garde en mémoire la BDPM et le moteur OCR entre deux objets."""

    def __init__(self, bdpm: BDPM | None = None, ocr: MoteurOCR | None = None):
        self.bdpm = bdpm or BDPM.depuis_config()
        self.ocr = ocr or MoteurOCR(config.LANGUE_OCR, config.TAILLE_MAX_OCR, config.OCR_MODELE_DETECTION,
                                    config.OCR_MODELE_RECONNAISSANCE, config.MASSE_ORIENTATION)

    def traiter_objet(self, numero: int, chemins: list[Path], racine_images: Path) -> dict:
        """Analyse un objet à partir de ses photos. `racine_images` sert à écrire des chemins relatifs."""
        debut = time.monotonic()
        racine_images = Path(racine_images)

        # 1. Tri des photos
        photos = selectionner_images(chemins, config.SEUIL_NETTETE, config.DISTANCE_DOUBLON)
        retenues = [(Path(p["chemin"]), charger(p["chemin"])) for p in photos if p["retenue"]]
        details_photos = {p["chemin"]: {"image": _relatif(p["chemin"], racine_images), "nettete": p["nettete"],
                                        "retenue": p["retenue"], "raison": p["raison"]} for p in photos}

        # 2. Datamatrix (source prioritaire)
        lectures_dm = []
        for chemin, image in retenues:
            contenus = lire_datamatrix(image)
            details_photos[str(chemin)]["datamatrix"] = contenus
            lectures_dm += [d for contenu in contenus if any((d := decoder_gs1(contenu)).values())]
        duree_dm = time.monotonic() - debut

        resultat = self.analyser(numero, retenues, lectures_dm, racine_images, len(chemins), details_photos)
        resultat["details"]["durees_s"]["tri_et_datamatrix"] = round(duree_dm, 2)
        resultat["details"]["durees_s"]["total"] = round(time.monotonic() - debut, 2)
        if not retenues:
            resultat["alertes"].append("aucune photo lisible")
        elif not any(p["retenue"] and not p["raison"] for p in photos):
            resultat["alertes"].append("toutes les photos sont floues : lecture peu fiable")
        resultat["statut"] = "à vérifier" if resultat["alertes"] else "lu"
        return resultat

    def analyser(self, numero: int, images: list[tuple[Path, "np.ndarray"]], lectures_dm: list[dict],
                 racine_images: Path, nb_images: int, details_photos: dict | None = None) -> dict:
        """Étapes 3 à 7 sur les photos retenues d'un objet (Datamatrix déjà lus)."""
        debut = time.monotonic()
        details_photos = details_photos if details_photos is not None else {
            str(c): {"image": _relatif(c, racine_images), "retenue": True} for c, _ in images}
        lectures_ocr, lignes_texte = [], []
        # Le sens du texte ne change pas d'une photo à l'autre d'un même objet :
        # on le cherche sur les premières photos, puis on le garde.
        orientation = None
        dm_complet = any(d.get("cip13") and d.get("lot") and d.get("peremption") for d in lectures_dm)
        for rang, (chemin, image) in enumerate(images):
            detail = details_photos.setdefault(str(chemin), {"image": _relatif(chemin, racine_images)})
            # Datamatrix complet : il donne déjà CIP13, lot et péremption. Le texte ne sert
            # plus qu'au contrôle croisé : deux photos suffisent (gain de temps).
            if dm_complet and rang >= config.IMAGES_OCR_SI_DATAMATRIX:
                detail["ocr_saute"] = True
                continue
            # 3. Texte
            lignes, sens = self.ocr.lire_orientee(image, orientation)
            if orientation is None and masse_texte(lignes) >= config.MASSE_ORIENTATION:
                orientation = sens
            lignes_texte += [texte for texte, _ in lignes]
            # 4. Extraction des champs
            champs = extraire_champs(lignes)
            lectures_ocr.append(champs)
            detail.update(orientation=sens, texte=[[t, round(s, 2)] for t, s in lignes],
                          champs={k: [[v, round(s, 2)] for v, s in vs] for k, vs in champs.items()})
        duree_ocr = time.monotonic() - debut

        # 5. Fusion
        fusion = fusionner(lectures_dm, lectures_ocr)
        alertes = list(fusion["alertes"])

        # 6. Identification
        cip13 = fusion["cip13"]["valeur"]
        fiche, confiance_id = None, 0.0
        identification = {"methode": "", "score": 0.0, "candidat": "", "remarque": ""}
        if cip13:
            fiche = self.bdpm.par_cip13(cip13)
            confiance_id = 1.0 if fiche else 0.0
            identification.update(methode="CIP13 du Datamatrix", score=confiance_id)
            if not fiche:
                alertes.append(f"CIP13 {cip13} absent de la BDPM")
        if not fiche:
            dosages = [d for lecture in lectures_ocr for d, _ in lecture["dosage"]]
            fiche = self.bdpm.par_texte(lignes_texte, dosages, config.SEUIL_FUZZY_NOM)
            if fiche:
                confiance_id = fiche["score"]
                identification.update(methode="nom lu (recherche approchée)", score=fiche["score"],
                                      candidat=fiche["nom"], remarque=fiche["remarque"])
                if fiche["remarque"]:
                    # Le dosage lu contredit le nom trouvé : le rapprochement est douteux
                    # (« énoxapare » a ainsi donné NOXAP, un gaz médicinal). On ne l'adopte
                    # pas (E6 : ne jamais inventer) ; le nom proche reste dans l'alerte.
                    alertes.append(f"{fiche['remarque']} : rapprochement non retenu")
                    fiche, confiance_id = None, 0.0
                elif fiche["ambigu"]:
                    alertes.append(f"plusieurs médicaments possibles pour « {fiche['nom']} » : dosage à contrôler")
                elif fiche["score"] < 0.95:
                    alertes.append(f"nom reconnu approximativement ({fiche['score']:.0%}) : vérifier le médicament")
        fiche = fiche or {}

        champs_lus = [fusion["lot"], fusion["peremption"]]
        confiances = [confiance_id] + [c["confiance"] for c in champs_lus]
        manquants = [nom for nom, c in (("lot", fusion["lot"]), ("peremption", fusion["peremption"])) if not c["valeur"]]
        if not fiche.get("nom"):
            manquants.append("médicament")
        if manquants:
            alertes.append("illisible : " + ", ".join(manquants))

        # 7. Résultat
        return {
            "objet": numero,
            "cip13": cip13,
            "nom": fiche.get("nom", ""),
            "substance": fiche.get("substance", ""),
            "dosage": fiche.get("dosage", ""),
            "forme": fiche.get("forme", ""),
            "lot": fusion["lot"]["valeur"],
            "peremption": fusion["peremption"]["valeur"],
            "source": "datamatrix" if lectures_dm else ("ocr" if any(lignes_texte) else ""),
            "confiance": round(sum(confiances) / len(confiances), 2),
            "statut": "à vérifier" if alertes else "lu",
            "alertes": alertes,
            "images": [_relatif(chemin, racine_images) for chemin, _ in images],
            "nb_images": nb_images,
            "details": {
                "photos": list(details_photos.values()),
                "datamatrix": lectures_dm,
                "fusion": {champ: fusion[champ] for champ in ("cip13", "lot", "peremption", "dosage")},
                "identification": identification,
                "durees_s": {"ocr_et_identification": round(duree_ocr, 2)},
            },
        }


def ecrire_resultat(resultat: dict, dossier_lancement: Path) -> Path:
    """Écrit objet_XXX.json et l'ajoute à la liste des objets de lancement.json."""
    dossier_lancement = Path(dossier_lancement)
    dossier_objets = dossier_lancement / "objets"
    dossier_objets.mkdir(parents=True, exist_ok=True)
    chemin = dossier_objets / f"objet_{resultat['objet']:03d}.json"
    chemin.write_text(json.dumps(resultat, ensure_ascii=False, indent=2), encoding="utf-8")

    fichier_lancement = dossier_lancement / "lancement.json"
    lancement = json.loads(fichier_lancement.read_text(encoding="utf-8")) if fichier_lancement.exists() else {}
    lancement.setdefault("objets", [])
    lancement["objets"] = [o for o in lancement["objets"] if o["objet"] != resultat["objet"]] + [resultat]
    fichier_lancement.write_text(json.dumps(lancement, ensure_ascii=False, indent=2), encoding="utf-8")
    return chemin


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)
    dossier = Path(sys.argv[1])
    resultat = Traitement().traiter_objet(1, images_du_dossier(dossier), dossier.parent)
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
