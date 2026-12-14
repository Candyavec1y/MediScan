"""Normalisation des textes et des dosages (partagée par le traitement et la comparaison)."""
import re
import unicodedata

_UNITES = {
    # unité lue -> (unité de base, facteur)
    "g": ("mg", 1000.0),
    "mg": ("mg", 1.0),
    "µg": ("mg", 0.001),
    "μg": ("mg", 0.001),
    "ug": ("mg", 0.001),
    "mcg": ("mg", 0.001),
    "microgramme": ("mg", 0.001),
    "milligramme": ("mg", 1.0),
    "gramme": ("mg", 1000.0),
    "ml": ("ml", 1.0),
    "l": ("ml", 1000.0),
    "ui": ("ui", 1.0),
    "%": ("%", 1.0),
}

MOTIF_DOSAGE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(microgramme|milligramme|gramme|mg|g|µg|μg|ug|mcg|ml|ui|%)s?(?![a-z])", re.IGNORECASE
)


def normaliser(texte: str) -> str:
    """Majuscules, sans accents, espaces simplifiés."""
    if not texte:
        return ""
    sans_accents = unicodedata.normalize("NFKD", texte)
    sans_accents = "".join(c for c in sans_accents if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents).strip().upper()


def extraire_dosages(texte: str) -> list[str]:
    """Renvoie les dosages trouvés dans un texte, sous forme lisible (« 1000 mg »)."""
    resultats = []
    for valeur, unite in MOTIF_DOSAGE.findall(texte or ""):
        resultats.append(f"{valeur.replace(',', '.')} {unite.lower()}")
    return resultats


def dosage_canonique(texte: str) -> frozenset:
    """Ensemble des dosages d'un texte, convertis en unité de base.

    « 1 g » et « 1000 mg » donnent le même résultat. « 500 mg + 62,5 mg »
    donne deux éléments. Un texte sans dosage reconnu donne un ensemble vide.
    """
    canon = set()
    for valeur, unite in MOTIF_DOSAGE.findall(texte or ""):
        base, facteur = _UNITES[unite.lower()]
        nombre = float(valeur.replace(",", ".")) * facteur
        canon.add((round(nombre, 4), base))
    return frozenset(canon)


def memes_dosages(a: str, b: str) -> bool | None:
    """True/False si les deux dosages sont comparables, None si l'un est illisible."""
    ca, cb = dosage_canonique(a), dosage_canonique(b)
    if not ca or not cb:
        return None
    return ca == cb
