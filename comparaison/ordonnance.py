"""Import d'une ordonnance : PDF (cas normal), JSON ou CSV.

PDF : voir ordonnance_pdf.py (texte du PDF, ou OCR si c'est un scan, puis analyse des lignes).

JSON :
    {"patient": "…", "date": "2026-12-14", "prescripteur": "…",
     "lignes": [{"nom": "Valium", "substance": "diazépam", "dosage": "10 mg/2 ml",
                 "forme": "solution injectable", "quantite": 2, "cip13": ""}]}
CSV (séparateur ; ou ,) avec en-tête : nom;substance;dosage;forme;quantite;cip13

« quantite » est le nombre d'unités attendues (boîtes, ampoules, flacons). Au moins le nom
ou la substance est requis ; « forme » est facultative. Si la substance manque, elle est
retrouvée dans la BDPM à partir du nom (`completer_avec_bdpm`), car la comparaison
porte sur la molécule et non sur le nom commercial.
"""
import csv
import io
import json
from collections.abc import Callable
from pathlib import Path

from .ordonnance_pdf import PdfIllisible, analyser_lignes, lire_pdf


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
    for cle in ("texte", "posologie"):        # lignes lues dans un PDF : texte d'origine
        if brute.get(cle):
            ligne[cle] = brute[cle]
    ligne["ligne"] = numero
    return ligne


def lire_ordonnance(contenu: bytes | str, nom_fichier: str = "ordonnance.json",
                    ocr: Callable | None = None) -> dict:
    """Lit une ordonnance. `ocr(image) -> [lignes]` sert aux PDF scannés."""
    extension = Path(nom_fichier).suffix.lower()
    if extension == ".pdf":
        if isinstance(contenu, str):
            raise OrdonnanceInvalide("un PDF doit être fourni en octets")
        try:
            lignes, methode = lire_pdf(contenu, ocr)
        except PdfIllisible as e:
            raise OrdonnanceInvalide(str(e))
        ordonnance = analyser_lignes(lignes)
        ordonnance["lecture"] = methode
        ordonnance["texte"] = lignes
    else:
        if isinstance(contenu, bytes):
            try:
                contenu = contenu.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise OrdonnanceInvalide("fichier texte illisible (encodage UTF-8 attendu)")
        if extension == ".csv":
            dialecte = csv.Sniffer().sniff(contenu.splitlines()[0], delimiters=";,")
            lignes = list(csv.DictReader(io.StringIO(contenu), dialect=dialecte))
            ordonnance = {"patient": "", "date": "", "prescripteur": "", "lignes": lignes}
        else:
            try:
                ordonnance = json.loads(contenu)
            except json.JSONDecodeError as e:
                raise OrdonnanceInvalide(f"JSON illisible : {e}")
    if not ordonnance.get("lignes"):
        raise OrdonnanceInvalide("l'ordonnance ne contient aucune ligne de médicament reconnue")
    ordonnance["lignes"] = [_ligne(l, i) for i, l in enumerate(ordonnance["lignes"], start=1)]
    ordonnance["fichier"] = nom_fichier
    return ordonnance


def charger_ordonnance(chemin: str | Path, ocr: Callable | None = None) -> dict:
    chemin = Path(chemin)
    return lire_ordonnance(chemin.read_bytes(), chemin.name, ocr)


def completer_avec_bdpm(ordonnance: dict, bdpm) -> dict:
    """Retrouve la molécule des lignes qui n'ont qu'un nom commercial (« Doliprane »).

    On ne remplit que si la BDPM ne donne qu'une seule molécule possible ; sinon la
    ligne reste comparée sur son nom et l'interface le signale."""
    for ligne in ordonnance["lignes"]:
        if ligne["substance"] or not ligne["nom"] or bdpm is None:
            continue
        fiche = bdpm.par_texte([f"{ligne['nom']} {ligne['dosage']}"], [ligne["dosage"]] if ligne["dosage"] else [])
        substance = fiche["substance"] if fiche else ""
        # Ordonnance en DCI (« Paracétamol 1000 mg ») : le nom est déjà la molécule,
        # éventuellement abîmé par l'OCR d'un scan (« Paractamol »)
        substance = substance or bdpm.par_substance(ligne["nom"])
        if substance:
            ligne["substance"] = substance
            ligne["substance_deduite"] = True
    return ordonnance
