"""Enchaîne les 7 étapes du traitement d'un objet et écrit le résultat.

Utilisation en ligne de commande (sur un dossier d'images déjà acquises) :
    python -m traitement.pipeline acquisition/photos/demo/objet_001
"""
import json
import logging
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


class Traitement:
    """Garde en mémoire la BDPM et le moteur OCR entre deux objets."""

    def __init__(self, bdpm: BDPM | None = None, ocr: MoteurOCR | None = None):
        self.bdpm = bdpm or BDPM.depuis_config()
        self.ocr = ocr or MoteurOCR(config.LANGUE_OCR, config.TAILLE_MAX_OCR)

    def traiter_objet(self, numero: int, chemins: list[Path], racine_images: Path) -> dict:
        # 1. Sélection des images nettes, sans doublon
        retenues = selectionner_images(chemins, config.SEUIL_NETTETE, config.DISTANCE_DOUBLON)

        lectures_dm, lectures_ocr, lignes_texte = [], [], []
        # L'objet roule autour de son axe : le sens du texte ne change pas d'une
        # image à l'autre. On le cherche sur les premières images, puis on le garde.
        orientation = None
        for info in retenues:
            image = charger(info["chemin"])
            # 2. Datamatrix (source prioritaire)
            for contenu in lire_datamatrix(image):
                decode = decoder_gs1(contenu)
                if any(decode.values()):
                    lectures_dm.append(decode)
            # 3. Texte
            lignes, sens = self.ocr.lire_orientee(image, orientation)
            if orientation is None and masse_texte(lignes) >= config.MASSE_ORIENTATION:
                orientation = sens
            lignes_texte += [texte for texte, _ in lignes]
            # 4. Extraction des champs
            lectures_ocr.append(extraire_champs(lignes))

        # 5. Fusion
        fusion = fusionner(lectures_dm, lectures_ocr)
        alertes = list(fusion["alertes"])

        # 6. Identification
        cip13 = fusion["cip13"]["valeur"]
        fiche, confiance_id = None, 0.0
        if cip13:
            fiche = self.bdpm.par_cip13(cip13)
            confiance_id = 1.0 if fiche else 0.0
            if not fiche:
                alertes.append(f"CIP13 {cip13} absent de la BDPM")
        if not fiche:
            dosages = [d for lecture in lectures_ocr for d, _ in lecture["dosage"]]
            fiche = self.bdpm.par_texte(lignes_texte, dosages, config.SEUIL_FUZZY_NOM)
            if fiche:
                confiance_id = fiche["score"]
                if fiche["remarque"]:
                    alertes.append(fiche["remarque"])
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
            "lot": fusion["lot"]["valeur"],
            "peremption": fusion["peremption"]["valeur"],
            "source": "datamatrix" if lectures_dm else ("ocr" if any(lignes_texte) else ""),
            "confiance": round(sum(confiances) / len(confiances), 2),
            "statut": "à vérifier" if alertes else "lu",
            "alertes": alertes,
            "images": [Path(i["chemin"]).relative_to(racine_images).as_posix() for i in retenues],
            "nb_images": len(chemins),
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
