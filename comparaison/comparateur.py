"""Comparaison des médicaments lus avec l'ordonnance, classée par urgence.

La comparaison porte sur la molécule + le dosage + la forme, et non sur le nom
commercial : un générique de la bonne molécule au bon dosage est conforme.

| Niveau     | Cas                                                              | Affichage                                    |
|------------|------------------------------------------------------------------|----------------------------------------------|
| critique   | mauvais médicament (molécule ou forme), mauvais dosage, périmé   | rouge, alerte immédiate, arrêt de la machine |
| majeur     | manquant (en fin de lot), quantité incorrecte, péremption proche | orange                                       |
| a_verifier | lot ou date illisible, désaccord entre lectures, non identifié   | jaune, contrôle humain demandé               |
| conforme   | tout correspond                                                  | vert                                         |

`comparer(..., final=False)` sert pendant le lancement : chaque objet est jugé dès son
identification et la liste de l'ordonnance se coche, mais une ligne pas encore trouvée
reste « en attente ». Avec `final=True` (fin du lot), elle passe en « manquant ».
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


def meme_forme(lue: str, prescrite: str) -> bool | None:
    """Tous les mots de la forme prescrite se retrouvent-ils dans la forme lue ?

    « comprimé » prescrit accepte « comprimé pelliculé » ; « solution injectable »
    n'accepte pas « solution buvable ». None si l'une des deux formes est inconnue.
    """
    mots_lus = normaliser(lue).replace(",", " ").split()
    mots_prescrits = [m for m in normaliser(prescrite).replace(",", " ").split() if len(m) > 2]
    if not mots_lus or not mots_prescrits:
        return None
    return all(any(fuzz.ratio(m, l) >= 85 for l in mots_lus) for m in mots_prescrits)


def _correspondance(objet: dict, ligne: dict) -> str | None:
    """Comment l'objet correspond à la ligne : "cip13", "substance", "nom" ou None.

    Le nom commercial ne sert qu'en dernier recours, quand la molécule n'est connue
    ni d'un côté ni de l'autre."""
    if objet.get("cip13") and objet["cip13"] == ligne.get("cip13"):
        return "cip13"
    if objet.get("substance") and ligne.get("substance"):
        return "substance" if _meme_substance(objet["substance"], ligne["substance"]) else None
    if objet.get("nom") and ligne.get("nom"):
        if fuzz.token_set_ratio(nom_court(objet["nom"]), normaliser(ligne["nom"])) >= 90:
            return "nom"
    return None


def titre_ligne(ligne: dict) -> str:
    return " ".join(x for x in (ligne.get("nom") or ligne.get("substance"), ligne.get("dosage"), ligne.get("forme")) if x)


def juger_objet(objet: dict, lignes: list[dict], avec_ordonnance: bool, mois_courant: int,
                mois_proche: int) -> tuple[list[dict], dict | None]:
    """Problèmes d'un objet et ligne de l'ordonnance à laquelle il correspond."""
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
    elif avec_ordonnance:
        candidates = [l for l in lignes if _correspondance(objet, l)]
        if not candidates:
            ajouter("critique", "mauvais_medicament", "Ce médicament n'est pas sur l'ordonnance")
        else:
            # D'abord une ligne au bon dosage et à la bonne forme, sinon la première qui correspond
            def accord(l):
                return (memes_dosages(objet.get("dosage", ""), l["dosage"]) is not False,
                        meme_forme(objet.get("forme", ""), l.get("forme", "")) is not False)
            ligne_trouvee = max(candidates, key=accord)
            dosage_ok = memes_dosages(objet.get("dosage", ""), ligne_trouvee["dosage"])
            forme_ok = meme_forme(objet.get("forme", ""), ligne_trouvee.get("forme", ""))
            if dosage_ok is False:
                ajouter("critique", "mauvais_dosage",
                        f"Dosage {objet['dosage']} au lieu de {ligne_trouvee['dosage']}")
            if forme_ok is False:
                ajouter("critique", "mauvaise_forme",
                        f"Forme « {objet['forme']} » au lieu de « {ligne_trouvee['forme']} »")
            if dosage_ok is False or forme_ok is False:
                ligne_trouvee = None
            elif dosage_ok is None and ligne_trouvee["dosage"]:
                ajouter("a_verifier", "dosage_illisible", "Dosage non vérifiable")
    return problemes, ligne_trouvee


def comparer(objets: list[dict], ordonnance: dict | None, aujourdhui: date | None = None,
             mois_proche: int = 6, final: bool = True) -> dict:
    """Renvoie le rapport : une entrée par objet et par ligne d'ordonnance manquante,
    triées du plus urgent au moins urgent, l'état de chaque ligne de l'ordonnance
    (liste à cocher) et l'indication de blocage de la validation."""
    aujourdhui = aujourdhui or date.today()
    mois_courant = aujourdhui.year * 12 + aujourdhui.month - 1
    lignes = (ordonnance or {}).get("lignes", [])
    entrees = []
    unites_par_ligne = defaultdict(list)

    for objet in objets:
        problemes, ligne = juger_objet(objet, lignes, bool(ordonnance), mois_courant, mois_proche)
        if ligne:
            unites_par_ligne[ligne["ligne"]].append(objet.get("objet"))
        entrees.append({
            "type": "objet",
            "objet": objet.get("objet"),
            "titre": objet.get("nom") or "Objet non identifié",
            "detail": " · ".join(x for x in (objet.get("substance"), objet.get("dosage"), objet.get("forme"),
                                            objet.get("lot") and f"lot {objet['lot']}",
                                            objet.get("peremption") and f"exp. {objet['peremption']}") if x),
            "ligne_ordonnance": ligne["ligne"] if ligne else None,
            "corrige": bool(objet.get("corrections")),
            "problemes": problemes,
            "niveau": _pire(p["niveau"] for p in problemes),
        })

    # Lignes de l'ordonnance : liste à cocher, puis manquants ou quantité incorrecte
    suivi_lignes = []
    for ligne in lignes:
        trouves = unites_par_ligne[ligne["ligne"]]
        attendu = ligne["quantite"]
        if len(trouves) == attendu:
            etat = "complet"
        elif len(trouves) > attendu:
            etat = "excedent"
        elif trouves:
            etat = "partiel"
        else:
            etat = "en_attente"
        suivi_lignes.append({"ligne": ligne["ligne"], "titre": titre_ligne(ligne), "attendu": attendu,
                             "trouve": len(trouves), "objets": trouves, "etat": etat})

        probleme = None
        if etat == "excedent":
            probleme = {"niveau": "majeur", "code": "quantite", "message": f"{len(trouves)} unité(s) au lieu de {attendu}"}
        elif final and etat == "en_attente":
            probleme = {"niveau": "majeur", "code": "manquant", "message": f"Manquant ({attendu} unité(s) prescrite(s))"}
        elif final and etat == "partiel":
            probleme = {"niveau": "majeur", "code": "quantite", "message": f"{len(trouves)} unité(s) au lieu de {attendu}"}
        if probleme:
            entrees.append({
                "type": "ligne", "objet": None, "titre": titre_ligne(ligne),
                "detail": f"Ligne {ligne['ligne']} de l'ordonnance", "ligne_ordonnance": ligne["ligne"],
                "corrige": False, "problemes": [probleme], "niveau": probleme["niveau"],
            })

    entrees.sort(key=lambda e: (_rang(e["niveau"]), e["objet"] is None, e["objet"] or 0))
    compte = {n: sum(e["niveau"] == n for e in entrees) for n in NIVEAUX}
    return {
        "date": aujourdhui.isoformat(),
        "final": final,
        "avec_ordonnance": bool(ordonnance),
        "niveau_global": _pire(e["niveau"] for e in entrees),
        "validation_bloquee": compte["critique"] > 0,
        "compte": compte,
        "entrees": entrees,
        "lignes": suivi_lignes,
    }
