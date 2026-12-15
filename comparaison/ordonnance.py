"""Import d'une ordonnance (JSON ou CSV). Format définitif à fixer avec l'hôpital.

JSON :
    {"patient": "…", "date": "2026-12-14", "prescripteur": "…",
     "lignes": [{"nom": "Valium", "substance": "diazépam", "dosage": "10 mg/2 ml",
                 "forme": "solution injectable", "quantite": 2, "cip13": ""}]}
CSV (séparateur ; ou ,) avec en-tête : nom;substance;dosage;forme;quantite;cip13

« quantite » est le nombre d'unités attendues (ampoules, flacons). Au moins le nom ou la
substance est requis ; « forme » est facultative. Si la substance manque, elle est
retrouvée dans la BDPM à partir du nom (`completer_avec_bdpm`), car la comparaison
porte sur la molécule et non sur le nom commercial.
"""
import csv
import io
import json
from pathlib import Path


class OrdonnanceInvalide(ValueError):
    pass


def _ligne(brute: dict, numero: int) -> dict:
    ligne = {cle: str(brute.get(cle) or "").strip() for cle in ("nom", "substance", "dosage", "forme", "cip13")}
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


def completer_avec_bdpm(ordonnance: dict, bdpm) -> dict:
    """Retrouve la molécule des lignes qui n'ont qu'un nom commercial (« Doliprane »).

    On ne remplit que si la BDPM ne donne qu'une seule molécule possible ; sinon la
    ligne reste comparée sur son nom et l'interface le signale."""
    for ligne in ordonnance["lignes"]:
        if ligne["substance"] or not ligne["nom"] or bdpm is None:
            continue
        fiche = bdpm.par_texte([f"{ligne['nom']} {ligne['dosage']}"], [ligne["dosage"]] if ligne["dosage"] else [])
        if fiche and fiche["substance"]:
            ligne["substance"] = fiche["substance"]
            ligne["substance_deduite"] = True
    return ordonnance
