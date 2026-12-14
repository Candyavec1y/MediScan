"""Étape 2 : lecture du Datamatrix (zxing-cpp) et décodage GS1.

Le Datamatrix des boîtes de médicaments suit le standard GS1 :
  (01) GTIN sur 14 chiffres -> « 0 » + CIP13
  (17) date de péremption AAMMJJ
  (10) numéro de lot (longueur variable)
  (21) numéro de série (longueur variable)
"""
import re

GS = "\x1d"  # séparateur de groupe : termine un champ de longueur variable

# AI de longueur fixe (nombre de caractères de la valeur)
_AI_FIXES = {"00": 18, "01": 14, "02": 14, "11": 6, "13": 6, "15": 6, "17": 6}
# AI de longueur variable que l'on sait reconnaître
_AI_VARIABLES = ("10", "21", "240", "710", "711", "712", "713", "714", "715")


def lire_datamatrix(image) -> list[str]:
    """Renvoie le contenu brut de chaque Datamatrix lisible dans l'image."""
    import zxingcpp  # import local : le reste du module reste utilisable sans zxing

    resultats = zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.DataMatrix)
    return [r.text for r in resultats if r.valid and r.text]


def _date_gs1(aammjj: str) -> str:
    """AAMMJJ -> MM/AAAA. Le jour peut valoir 00 (fin de mois)."""
    if not re.fullmatch(r"\d{6}", aammjj):
        return ""
    mois = int(aammjj[2:4])
    if not 1 <= mois <= 12:
        return ""
    return f"{mois:02d}/20{aammjj[0:2]}"


def _decouper_hri(texte: str) -> dict:
    """Format lisible « (01)03400...(17)270930(10)15A12 »."""
    return {ai: valeur for ai, valeur in re.findall(r"\((\d{2,4})\)([^(]*)", texte)}


def _decouper_brut(texte: str) -> dict:
    """Format brut « 0103400...17270930 10 15A12 <GS> 21... »."""
    champs = {}
    i = 0
    while i < len(texte):
        if texte[i] == GS:
            i += 1
            continue
        ai = next((a for a in _AI_FIXES if texte.startswith(a, i)), None)
        if ai:
            longueur = _AI_FIXES[ai]
            champs[ai] = texte[i + 2 : i + 2 + longueur]
            i += 2 + longueur
            continue
        ai = next((a for a in sorted(_AI_VARIABLES, key=len, reverse=True) if texte.startswith(a, i)), None)
        if not ai:
            break  # AI inconnu : on s'arrête plutôt que de deviner
        fin = texte.find(GS, i)
        fin = len(texte) if fin == -1 else fin
        champs[ai] = texte[i + len(ai) : fin]
        i = fin
    return champs


def decoder_gs1(texte: str) -> dict:
    """Extrait cip13, peremption (MM/AAAA), lot et serie d'un contenu GS1.

    Les champs absents ou invalides valent "".
    """
    # zxing-cpp 3.x écrit le séparateur sous la forme « <GS> » dans le texte décodé
    texte = (texte or "").strip().replace("<GS>", GS)
    for prefixe in ("]d2", "]C1", "]Q3"):  # identifiants de symbologie éventuels
        if texte.startswith(prefixe):
            texte = texte[len(prefixe):]
    champs = _decouper_hri(texte) if texte.startswith("(") else _decouper_brut(texte)

    gtin = champs.get("01", "")
    cip13 = ""
    if re.fullmatch(r"\d{14}", gtin) and gtin.startswith("0"):
        cip13 = gtin[1:]
    elif re.fullmatch(r"\d{13}", gtin):
        cip13 = gtin
    if cip13 and not cip13.startswith("34"):
        cip13 = ""  # ce n'est pas un code CIP français

    return {
        "cip13": cip13,
        "peremption": _date_gs1(champs.get("17", "")),
        "lot": champs.get("10", "").strip(),
        "serie": champs.get("21", "").strip(),
    }
