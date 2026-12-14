"""Comparaison des médicaments lus avec l'ordonnance, classée par urgence.

| Niveau     | Cas                                                        | Affichage                              |
|------------|------------------------------------------------------------|----------------------------------------|
| critique   | mauvais médicament, mauvais dosage, produit périmé         | rouge, en tête, bloque la validation   |
| majeur     | médicament manquant, quantité incorrecte, péremption proche| orange                                 |
| a_verifier | lot ou date illisible, désaccord entre lectures            | jaune, contrôle humain demandé         |
| conforme   | tout correspond                                            | vert                                   |
"""
from collections import defaultdict
from datetime import date

from rapidfuzz import fuzz

from traitement.bdpm import nom_court
from traitement.normalisation import memes_dosages, normaliser

NIVEAUX = ["critique", "majeur", "a_verifier", "conforme"]   # du plus au moins urgent
LIBELLES = {"critique": "Critique", "majeur": "Majeur", "a_verifier": "À vérifier", "conforme": "Conforme"}


def _rang(niveau: str) -> int:
    return NIVEAUX.index(niveau)


def _pire(niveaux) -> str:
    return min(niveaux, key=_rang, default="conforme")


def _mois(peremption: str) -> int | None:
    """« 09/2027 » -> nombre de mois depuis l'an 0, pour comparer facilement."""
    try:
        mois, annee = peremption.split("/")
        return int(annee) * 12 + int(mois) - 1
    except (ValueError, AttributeError):
        return None


def _meme_substance(a: str, b: str) -> bool:
    a, b = normaliser(a), normaliser(b)
    return bool(a and b) and fuzz.token_set_ratio(a, b) >= 90


def _correspondance(objet: dict, ligne: dict) -> str | None:
    """Comment l'objet correspond à la ligne : "cip13", "substance", "nom" ou None."""
    if objet.get("cip13") and objet["cip13"] == ligne.get("cip13"):
        return "cip13"
    if _meme_substance(objet.get("substance", ""), ligne.get("substance", "")):
        return "substance"
    if objet.get("nom") and ligne.get("nom"):
        if fuzz.token_set_ratio(nom_court(objet["nom"]), normaliser(ligne["nom"])) >= 90:
            return "nom"
    return None


def comparer(objets: list[dict], ordonnance: dict | None, aujourdhui: date | None = None,
             mois_proche: int = 6) -> dict:
    """Renvoie le rapport : une entrée par objet et par ligne d'ordonnance manquante,
    triées du plus urgent au moins urgent, et l'indication de blocage de la validation."""
    aujourdhui = aujourdhui or date.today()
    mois_courant = aujourdhui.year * 12 + aujourdhui.month - 1
    lignes = (ordonnance or {}).get("lignes", [])
    entrees = []
    boites_par_ligne = defaultdict(int)

    for objet in objets:
        problemes = []

        def ajouter(niveau, code, message):
            problemes.append({"niveau": niveau, "code": code, "message": message})

        # Péremption
        m = _mois(objet.get("peremption", ""))
        if m is not None:
            if m < mois_courant:
                ajouter("critique", "perime", f"Périmé depuis {objet['peremption']}")
            elif m - mois_courant < mois_proche:
                ajouter("majeur", "peremption_proche", f"Péremption proche : {objet['peremption']}")

        # Lisibilité
        if not objet.get("lot"):
            ajouter("a_verifier", "lot_illisible", "Lot illisible")
        if m is None:
            ajouter("a_verifier", "date_illisible", "Date de péremption illisible")
        for alerte in objet.get("alertes", []):
            if not alerte.startswith("illisible"):
                ajouter("a_verifier", "desaccord", alerte[:1].upper() + alerte[1:])

        # Correspondance avec l'ordonnance
        ligne_trouvee = None
        if not objet.get("nom") and not objet.get("substance"):
            ajouter("a_verifier", "non_identifie", "Médicament non identifié : contrôle visuel nécessaire")
        elif ordonnance:
            candidates = [(l, _correspondance(objet, l)) for l in lignes]
            candidates = [(l, c) for l, c in candidates if c]
            if not candidates:
                ajouter("critique", "mauvais_medicament", "Ce médicament n'est pas sur l'ordonnance")
            else:
                # D'abord une ligne au bon dosage, sinon la première qui correspond
                bon_dosage = [l for l, _ in candidates if memes_dosages(objet.get("dosage", ""), l["dosage"]) is not False]
                ligne_trouvee = (bon_dosage or [candidates[0][0]])[0]
                verdict = memes_dosages(objet.get("dosage", ""), ligne_trouvee["dosage"])
                if verdict is False:
                    ajouter("critique", "mauvais_dosage",
                            f"Dosage {objet['dosage']} au lieu de {ligne_trouvee['dosage']}")
                    ligne_trouvee = None
                else:
                    if verdict is None and ligne_trouvee["dosage"]:
                        ajouter("a_verifier", "dosage_illisible", "Dosage non vérifiable")
                    boites_par_ligne[ligne_trouvee["ligne"]] += 1

        entrees.append({
            "type": "objet",
            "objet": objet.get("objet"),
            "titre": objet.get("nom") or "Objet non identifié",
            "detail": " · ".join(x for x in (objet.get("substance"), objet.get("dosage"),
                                            objet.get("lot") and f"lot {objet['lot']}",
                                            objet.get("peremption") and f"exp. {objet['peremption']}") if x),
            "ligne_ordonnance": ligne_trouvee["ligne"] if ligne_trouvee else None,
            "problemes": problemes,
            "niveau": _pire(p["niveau"] for p in problemes),
        })

    # Lignes de l'ordonnance : manquantes ou quantité incorrecte
    for ligne in lignes:
        recues = boites_par_ligne[ligne["ligne"]]
        titre = " ".join(x for x in (ligne["nom"] or ligne["substance"], ligne["dosage"]) if x)
        if recues == 0:
            probleme = {"niveau": "majeur", "code": "manquant", "message": f"Manquant ({ligne['quantite']} boîte(s) prescrite(s))"}
        elif recues != ligne["quantite"]:
            probleme = {"niveau": "majeur", "code": "quantite",
                        "message": f"{recues} boîte(s) au lieu de {ligne['quantite']}"}
        else:
            continue
        entrees.append({
            "type": "ligne", "objet": None, "titre": titre, "detail": f"Ligne {ligne['ligne']} de l'ordonnance",
            "ligne_ordonnance": ligne["ligne"], "problemes": [probleme], "niveau": probleme["niveau"],
        })

    entrees.sort(key=lambda e: (_rang(e["niveau"]), e["objet"] is None, e["objet"] or 0))
    compte = {n: sum(e["niveau"] == n for e in entrees) for n in NIVEAUX}
    return {
        "date": aujourdhui.isoformat(),
        "avec_ordonnance": bool(ordonnance),
        "niveau_global": _pire(e["niveau"] for e in entrees),
        "validation_bloquee": compte["critique"] > 0,
        "compte": compte,
        "entrees": entrees,
    }
