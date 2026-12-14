"""Étape 5 : fusion des lectures d'un même objet.

Un objet est photographié plusieurs fois : chaque image donne une lecture.
Pour chaque champ on garde la valeur la plus fréquente, puis la mieux notée.
Le Datamatrix est prioritaire sur le texte ; un désaccord rend l'objet « à vérifier ».
"""
from collections import defaultdict


def voter(candidats: list[tuple[str, float]]) -> dict:
    """Choisit une valeur parmi les candidats [(valeur, score)].

    Renvoie {"valeur", "confiance", "desaccord"} ; valeur vaut "" sans candidat.
    Il y a désaccord quand la valeur gagnante n'a pas la majorité absolue des lectures.
    """
    if not candidats:
        return {"valeur": "", "confiance": 0.0, "desaccord": False}
    groupes = defaultdict(list)
    for valeur, score in candidats:
        groupes[valeur].append(score)
    valeur, scores = max(groupes.items(), key=lambda kv: (len(kv[1]), sum(kv[1]) / len(kv[1])))
    total = len(candidats)
    confiance = (sum(scores) / len(scores)) * (len(scores) / total)
    return {
        "valeur": valeur,
        "confiance": round(confiance, 3),
        "desaccord": len(groupes) > 1 and len(scores) * 2 <= total,
    }


def _comparable(valeur: str) -> str:
    return valeur.replace(" ", "").upper()


def fusionner(lectures_dm: list[dict], lectures_ocr: list[dict]) -> dict:
    """Fusionne les lectures Datamatrix (dicts de decoder_gs1) et OCR (dicts d'extraire_champs).

    Renvoie {champ: {"valeur", "source", "confiance"}} pour cip13, lot, peremption, dosage,
    plus "alertes" : liste de textes expliquant les désaccords.
    """
    resultat, alertes = {}, []

    for champ in ("cip13", "lot", "peremption", "dosage"):
        vote_dm = voter([(d[champ], 1.0) for d in lectures_dm if d.get(champ)])
        vote_ocr = voter([c for lecture in lectures_ocr for c in lecture.get(champ, [])])

        if vote_dm["valeur"]:
            resultat[champ] = {"valeur": vote_dm["valeur"], "source": "datamatrix", "confiance": vote_dm["confiance"]}
            if vote_dm["desaccord"]:
                alertes.append(f"{champ} : plusieurs Datamatrix différents")
            if vote_ocr["valeur"] and _comparable(vote_ocr["valeur"]) != _comparable(vote_dm["valeur"]):
                alertes.append(
                    f"{champ} : Datamatrix « {vote_dm['valeur']} » ≠ texte « {vote_ocr['valeur']} » (Datamatrix retenu)"
                )
        elif vote_ocr["valeur"]:
            resultat[champ] = {"valeur": vote_ocr["valeur"], "source": "ocr", "confiance": vote_ocr["confiance"]}
            # Une étiquette porte souvent plusieurs dosages (« 10 mg - 2 mL ») : pas un désaccord
            if vote_ocr["desaccord"] and champ != "dosage":
                alertes.append(f"{champ} : lectures du texte en désaccord")
        else:
            resultat[champ] = {"valeur": "", "source": "", "confiance": 0.0}

    resultat["alertes"] = alertes
    return resultat
