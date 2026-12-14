"""Télécharge les fichiers de la BDPM utilisés par MediScan dans data/bdpm/.

    python outils/telecharger_bdpm.py

Source : https://base-donnees-publique.medicaments.gouv.fr/telechargement
(licence ouverte, voir la page). La base est mise à jour régulièrement : relancer
le script de temps en temps.
"""
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402
from traitement.bdpm import FICHIERS  # noqa: E402

URL = "https://base-donnees-publique.medicaments.gouv.fr/download/file/{}"


def main():
    config.DOSSIER_BDPM.mkdir(parents=True, exist_ok=True)
    for nom in FICHIERS:
        cible = config.DOSSIER_BDPM / nom
        print(f"Téléchargement de {nom}…", end=" ", flush=True)
        with urllib.request.urlopen(URL.format(nom), timeout=60) as reponse:
            donnees = reponse.read()
        if donnees.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
            sys.exit(f"\nLe site a renvoyé une page HTML au lieu de {nom} : vérifier l'URL sur la page de téléchargement.")
        cible.write_bytes(donnees)
        print(f"{len(donnees) / 1e6:.1f} Mo")
    print(f"BDPM enregistrée dans {config.DOSSIER_BDPM}")


if __name__ == "__main__":
    main()
