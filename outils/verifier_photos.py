"""Vérifie des photos (ou fait prendre une paire par digiCamControl) : résolution, netteté, Datamatrix.

C'est le premier essai à faire avec les caméras (voir docs/DIGICAMCONTROL.md), puis à
chaque réglage. Avec la mire (outils/mire.py) posée sur le plexiglas :

    python outils/verifier_photos.py photo1.jpg photo2.jpg --champ-mm 120
    python outils/verifier_photos.py --digicam --champ-mm 120     # une photo par caméra, via digiCamControl

--champ-mm : largeur du plexiglas visible sur la photo, en mm (mesurée avec la règle de 50 mm
de la mire), pour calculer la résolution sur l'objet (E2 : au moins 20 px/mm).
Avec --digicam, les photos sont enregistrées dans outils/sortie/.
"""
import argparse
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from traitement.datamatrix import lire_datamatrix  # noqa: E402
from traitement.nettete import score_nettete  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("photos", nargs="*", type=Path, help="photos JPEG à vérifier")
    parser.add_argument("--digicam", action="store_true", help="prendre une photo par caméra avec digiCamControl")
    parser.add_argument("--champ-mm", type=float, help="largeur du champ photographié en mm (E2)")
    args = parser.parse_args()

    photos = list(args.photos)
    if args.digicam:
        from acquisition.digicam import DigiCamControl, ErreurDigiCam

        sortie = Path(__file__).resolve().parent / "sortie"
        cameras = DigiCamControl(dossier_local=sortie)
        try:
            etat = cameras.etat()
            print(f"digiCamControl ({cameras.url}) : {len(etat['cameras'])} appareil(s) {etat['cameras']} {etat['erreur']}")
            photos += cameras.photographier(sortie, "verification")
        except ErreurDigiCam as e:
            print(f"Échec : {e}\nVoir docs/DIGICAMCONTROL.md (serveur web activé ? appareils allumés en USB ?)")
            sys.exit(1)
    if not photos:
        parser.print_help()
        sys.exit(1)

    for chemin in photos:
        image = cv2.imread(str(chemin))
        if image is None:
            print(f"\n{chemin} : illisible")
            continue
        hauteur, largeur = image.shape[:2]
        nettete = score_nettete(image)
        datamatrix = lire_datamatrix(image)
        print(f"\n{chemin}")
        print(f"  Résolution : {largeur} × {hauteur} px")
        if args.champ_mm:
            px_mm = max(largeur, hauteur) / args.champ_mm
            print(f"  Sur l'objet (E2) : {px_mm:.1f} px/mm "
                  f"({'OK' if px_mm >= 20 else 'insuffisant : rapprocher la caméra ou zoomer'}, objectif ≥ 20)")
        print(f"  Netteté : {nettete:.0f} ({'nette' if nettete >= config.SEUIL_NETTETE else 'FLOUE'}, "
              f"seuil {config.SEUIL_NETTETE:.0f})")
        print(f"  Datamatrix lus : {len(datamatrix)} (mire : 4 attendus, modules de 0,20 à 0,50 mm)")


if __name__ == "__main__":
    main()
