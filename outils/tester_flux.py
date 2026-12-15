"""Teste le flux vidéo de l'iPhone sur le Mac : résolution réelle, cadence, coupures, décalage.

C'est le premier essai à faire (voir docs/INSTALLATION_SRT.md), avant de figer l'option SRT.

    python outils/tester_flux.py                         # 30 s sur le flux par défaut (config.FLUX_URL)
    python outils/tester_flux.py --duree 120 --champ-mm 120
    python outils/tester_flux.py --mire                  # mire sur la plaque : netteté, Datamatrix
    python outils/tester_flux.py --arduino               # mesure le décalage avec la LED de l'Arduino
    python outils/tester_flux.py --url "srt://0.0.0.0:8890?mode=listener"   # SRT direct, sans MediaMTX

À la fin : une image du flux est enregistrée dans outils/sortie/capture_flux.jpg.
"""
import argparse
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from acquisition.flux import FluxVideo  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=config.FLUX_URL)
    parser.add_argument("--duree", type=float, default=30.0, help="durée de la mesure en secondes")
    parser.add_argument("--champ-mm", type=float, help="largeur du champ filmé en mm, pour calculer les px/mm (E2)")
    parser.add_argument("--mire", action="store_true", help="lire les Datamatrix et la netteté de la mire")
    parser.add_argument("--arduino", action="store_true", help="mesurer le décalage avec la LED de l'Arduino")
    args = parser.parse_args()

    print(f"Ouverture de {args.url} …")
    flux = FluxVideo(args.url)
    debut = time.monotonic()
    flux.demarrer()
    while flux.dernier is None and time.monotonic() - debut < 20:
        time.sleep(0.1)
    if flux.dernier is None:
        print("Aucune image reçue en 20 s. Vérifier : MediaMTX lancé, diffusion démarrée dans "
              "Blackmagic Camera, adresse IP et port (docs/INSTALLATION_SRT.md).")
        sys.exit(1)
    print(f"Première image après {time.monotonic() - debut:.1f} s")

    fin = time.monotonic() + args.duree
    nb_debut = flux.numero
    while time.monotonic() < fin:
        e = flux.etat()
        print(f"\r{e['largeur']}×{e['hauteur']}  {e['fps']:5.1f} i/s  coupures : {e['coupures']}  "
              f"{'reçu' if e['recu'] else 'COUPÉ'}   ", end="", flush=True)
        time.sleep(0.5)
    print()

    e = flux.etat()
    cadence = (flux.numero - nb_debut) / args.duree
    print("\n=== Résultat ===")
    print(f"Résolution reçue : {e['largeur']} × {e['hauteur']} px")
    print(f"Cadence moyenne  : {cadence:.1f} images/s")
    print(f"Coupures (E10)   : {e['coupures']}")
    if args.champ_mm:
        px_mm = e["largeur"] / args.champ_mm
        print(f"Résolution sur la plaque (E2) : {px_mm:.1f} px/mm "
              f"({'OK' if px_mm >= 20 else 'insuffisant : réduire le champ'}, objectif ≥ 20 px/mm)")

    image = flux.dernier.image
    if args.mire:
        from traitement.datamatrix import lire_datamatrix
        from traitement.nettete import score_nettete

        print(f"Netteté de l'image : {score_nettete(image):.0f} (seuil actuel {config.SEUIL_NETTETE})")
        print(f"Datamatrix lus     : {len(lire_datamatrix(image))} sur 4 (mire : 0,20 / 0,25 / 0,33 / 0,50 mm)")

    if args.arduino:
        from acquisition.arduino import ArduinoSerie
        from traitement.direct import mesurer_decalage

        arduino = ArduinoSerie(config.ARDUINO_PORT, config.ARDUINO_VITESSE)
        attente = time.monotonic() + 5
        while not arduino.connecte and time.monotonic() < attente:
            time.sleep(0.2)
        if not arduino.connecte:
            print("Arduino non trouvé sur les ports USB.")
        else:
            mesures = [mesurer_decalage(flux, arduino, config.DELAI_MESURE_LED_S) for _ in range(5)]
            valides = [m for m in mesures if m is not None]
            print(f"Décalage du flux : {valides} s" if valides else "Flash de la LED non vu : vérifier ZONE_LED dans config.py")

    sortie = Path(__file__).resolve().parent / "sortie"
    sortie.mkdir(exist_ok=True)
    cv2.imwrite(str(sortie / "capture_flux.jpg"), image)
    print(f"Image enregistrée : {sortie / 'capture_flux.jpg'}")
    flux.arreter()


if __name__ == "__main__":
    main()
