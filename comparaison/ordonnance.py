"""Import d'une ordonnance (JSON ou CSV).

JSON :
    {"patient": "…", "date": "2026-12-14", "prescripteur": "…",
     "lignes": [{"nom": "Doliprane", "substance": "paracétamol", "dosage": "1000 mg",
                 "quantite": 2, "cip13": ""}]}
CSV (séparateur ; ou ,) avec en-tête : nom;substance;dosage;quantite;cip13

« quantite » est le nombre de boîtes attendues. Au moins le nom ou la substance est requis.
"""
import csv
import io
import json
from pathlib import Path


class OrdonnanceInvalide(ValueError):
    pass


def _ligne(brute: dict, numero: int) -> dict:
    ligne = {cle: str(brute.get(cle) or "").strip() for cle in ("nom", "substance", "dosage", "cip13")}
    if not ligne["nom"] and not ligne["substance"]:
        raise OrdonnanceInvalide(f"ligne {numero} : il faut au moins un nom ou une substance")
    try:
        ligne["quantite"] = int(brute.get("quantite") or 1)
    except ValueError:
        raise OrdonnanceInvalide(f"ligne {numero} : quantité invalide « {brute.get('quantite')} »")
    ligne["ligne"] = numero
    return ligne


def lire_ordonnance(contenu: str, nom_fichier: str = "ordonnance.json") -> dict:
    if nom_fichier.lower().endswith(".csv"):
        dialecte = csv.Sniffer().sniff(contenu.splitlines()[0], delimiters=";,")
        lignes = list(csv.DictReader(io.StringIO(contenu), dialect=dialecte))
        ordonnance = {"patient": "", "date": "", "prescripteur": "", "lignes": lignes}
    else:
        try:
            ordonnance = json.loads(contenu)
        except json.JSONDecodeError as e:
            raise OrdonnanceInvalide(f"JSON illisible : {e}")
    if not ordonnance.get("lignes"):
        raise OrdonnanceInvalide("l'ordonnance ne contient aucune ligne")
    ordonnance["lignes"] = [_ligne(l, i) for i, l in enumerate(ordonnance["lignes"], start=1)]
    ordonnance["fichier"] = nom_fichier
    return ordonnance


def charger_ordonnance(chemin: str | Path) -> dict:
    chemin = Path(chemin)
    return lire_ordonnance(chemin.read_text(encoding="utf-8-sig"), chemin.name)
