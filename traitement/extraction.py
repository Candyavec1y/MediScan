"""Étape 4 : extraction du lot, de la péremption et des dosages dans le texte OCR."""
import re

from .normalisation import extraire_dosages, normaliser

_MOIS = {
    "JAN": 1, "FEV": 2, "FEB": 2, "MAR": 3, "AVR": 4, "APR": 4, "MAI": 5, "MAY": 5,
    "JUN": 6, "JUIN": 6, "JUIL": 7, "JUL": 7, "AOU": 8, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}

# Les reflets abîment souvent une lettre du mot-clé (« Lt: », « EP: ») : on accepte ces
# formes courtes seulement si elles sont suivies de « : » ou « . », pour éviter les faux positifs.
_MOT_LOT = r"(?<![A-Z])(?:N[°O]?\s*DE\s*LOT|LOT\s*N[°O]|LOT|BATCH|L[O0.]?T(?=\s*[:.]))(?![A-Z])"   # pas « LOTION »
_MOT_EXP = r"(?<![A-Z])(?:EXP(?:IRY)?|PER(?:EMPTION)?|UTILISER\s+AVANT(?:\s+LE)?|USE\s+BY|E[XK.]?P(?=\s*[:.]))"

# Valeur du lot : « 15A12 », ou un préfixe en lettres séparé des chiffres (« PA 170 » -> PA170).
# On ne colle jamais deux valeurs chiffrées (« 15A12 09/2027 » reste 15A12).
MOTIF_LOT = re.compile(_MOT_LOT + r"\s*[:.]?\s*([A-Z]{1,4}\s[0-9][A-Z0-9\-/]{1,15}|[A-Z0-9][A-Z0-9\-/]{1,19})")
MOTIF_EXP = re.compile(_MOT_EXP + r"\s*[:.]?\s*([0-9A-Z][0-9A-Z ./\-]{3,12})")
_NG_POUR_MG = re.compile(r"(\d\s*)NG(?![A-Z])")


def normaliser_date(texte: str) -> str:
    """Met une date lue au format MM/AAAA. Renvoie "" si la date n'est pas sûre."""
    t = normaliser(texte).replace(" ", "/").replace("-", "/").replace(".", "/")
    t = re.sub(r"/+", "/", t).strip("/")

    def valide(mois: int, annee: int) -> str:
        if annee < 100:
            annee += 2000
        # Bornes réalistes : évite de prendre « 10.00 ml » pour 10/2000.
        if 1 <= mois <= 12 and 2010 <= annee <= 2060:
            return f"{mois:02d}/{annee}"
        return ""

    if m := re.fullmatch(r"\d{1,2}/(\d{1,2})/(\d{4}|\d{2})", t):          # JJ/MM/AAAA
        return valide(int(m.group(1)), int(m.group(2)))
    if m := re.fullmatch(r"(\d{4})/(\d{1,2})", t):                         # AAAA/MM
        return valide(int(m.group(2)), int(m.group(1)))
    if m := re.fullmatch(r"(\d{1,2})/(\d{4}|\d{2})", t):                   # MM/AAAA ou MM/AA
        return valide(int(m.group(1)), int(m.group(2)))
    if m := re.fullmatch(r"([A-Z]{3,})/?(\d{4}|\d{2})", t):              # SEP 2027
        mot = m.group(1)
        mois = _MOIS.get(mot[:4]) or _MOIS.get(mot[:3])
        return valide(mois, int(m.group(2))) if mois else ""
    return ""


def _fenetres(lignes):
    """Chaque ligne seule, puis chaque ligne collée à la suivante : le mot-clé
    (« LOT ») et la valeur sont parfois lus sur deux lignes séparées."""
    for i, (texte, score) in enumerate(lignes):
        yield texte, score
        if i + 1 < len(lignes):
            suivant, score_suivant = lignes[i + 1]
            yield f"{texte} {suivant}", min(score, score_suivant)


def extraire_champs(lignes: list[tuple[str, float]]) -> dict:
    """Extrait les candidats de chaque champ à partir des lignes OCR d'une image.

    Renvoie {"lot": [(valeur, score)], "peremption": [...], "dosage": [...]}.
    """
    lignes = [(normaliser(t), s) for t, s in lignes if t and t.strip()]
    champs = {"lot": [], "peremption": [], "dosage": []}
    vus = set()

    for texte, score in _fenetres(lignes):
        for m in MOTIF_LOT.finditer(texte):
            lot = m.group(1).strip("-/").replace(" ", "")
            if any(c.isdigit() for c in lot) and ("lot", lot, texte) not in vus:
                vus.add(("lot", lot, texte))
                champs["lot"].append((lot, score))
        for m in MOTIF_EXP.finditer(texte):
            date = _date_dans(m.group(1))
            if date:
                champs["peremption"].append((date, score))

    for texte, score in lignes:
        # L'OCR lit souvent « mg » comme « ng » (le jambage du m disparaît) ; aucun
        # médicament ne se dose en nanogrammes sur une étiquette.
        texte = _NG_POUR_MG.sub(r"\1MG", texte)
        for dosage in extraire_dosages(texte):
            champs["dosage"].append((dosage, score))

    # Une même valeur trouvée seule puis dans la fenêtre double ne compte qu'une fois par image
    return {cle: _dedoublonner(valeurs) for cle, valeurs in champs.items()}


def _date_dans(fragment: str) -> str:
    """Essaie les débuts du fragment, du plus long au plus court."""
    mots = fragment.split()
    for n in range(len(mots), 0, -1):
        date = normaliser_date(" ".join(mots[:n]))
        if date:
            return date
    return ""


def _dedoublonner(valeurs):
    meilleures = {}
    for valeur, score in valeurs:
        meilleures[valeur] = max(score, meilleures.get(valeur, 0.0))
    return list(meilleures.items())
