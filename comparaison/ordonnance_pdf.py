"""Lecture d'une ordonnance PDF.

1. Texte du PDF (pypdfium2) : une ordonnance imprimée depuis un logiciel médical contient
   son texte, lu tel quel, sans erreur de lecture.
2. PDF sans texte (ordonnance scannée ou photographiée) : chaque page est rendue en image
   et lue par l'OCR (PaddleOCR, le même moteur que pour les médicaments).
3. Analyse des lignes :
   - en-tête : date (JJ/MM/AAAA), prescripteur (« Dr … »), patient (« Patient : … », « Mme … ») ;
   - ligne de médicament : une ligne qui contient un dosage (« 500 mg », « 10 mg/2 ml ») ;
     le nom est le texte avant le dosage, la molécule celle écrite entre parenthèses
     (« Valium (diazépam) »), la forme une forme pharmaceutique connue de la ligne ;
   - quantité : « 2 boîtes », « Qté : 2 », « x 2 » sur la ligne ou les lignes de posologie
     qui suivent ; 1 par défaut. « 1 comprimé matin et soir » est une posologie, pas une quantité.

Une ordonnance est écrite librement : le résultat est affiché à l'écran pour être vérifié
avant le lancement (et le format JSON reste possible pour un import sans ambiguïté).
"""
import re
from collections.abc import Callable

import numpy as np

import config
from traitement.normalisation import normaliser

FORMES = sorted([
    "comprimé pelliculé", "comprimé effervescent", "comprimé orodispersible", "comprimé sécable", "comprimé",
    "gélule", "capsule", "solution injectable", "solution buvable", "suspension buvable", "solution",
    "suspension", "sirop", "poudre", "sachet", "granulés", "collyre", "pommade", "crème", "gel",
    "suppositoire", "patch", "dispositif transdermique", "seringue préremplie", "stylo prérempli",
    "gouttes", "spray", "inhalateur", "lyophilisat", "ovule", "ampoule",
], key=len, reverse=True)

_UNITE = r"(?:mg|g|µg|μg|ug|mcg|ml|mL|l|ui|UI|U\.I\.|%|microgrammes?|milligrammes?|grammes?)"
MOTIF_DOSAGE = re.compile(
    rf"\d+(?:[.,]\d+)?(?:\s*\d{{3}})*\s*{_UNITE}(?![a-zà-ÿ])"
    rf"(?:\s*(?:/|par)\s*\d*(?:[.,]\d+)?\s*(?:{_UNITE}|dose|j)(?![a-zà-ÿ]))*",
    re.IGNORECASE,
)
MOTIF_QUANTITE = re.compile(
    r"(?:\b(?:qt[ée]?|quantit[ée]?)\s*:?\s*(\d+)"
    r"|\b(\d+)\s*(?:bo[iî]?tes?|flacons?|tubes?|unit[ée]s?|conditionnements?|ampoules?|seringues?|stylos?)\b"
    r"|(?:^|\s)[x×]\s*(\d+)\b)",
    re.IGNORECASE,
)
# Après une quantité, ces mots signalent une posologie (« 1 ampoule par jour ») : on l'ignore
MOTIF_POSOLOGIE = re.compile(r"^\s*(?:par|/|matin|midi|soir|le |la |chaque|toutes|fois|pendant|au )", re.IGNORECASE)
MOTIF_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
MOTIF_PRESCRIPTEUR = re.compile(r"\b(?:Dr|Docteur|Pr|Professeur)\.?\s+([A-ZÀ-Ýa-zà-ÿ][\wÀ-ÿ'’ .-]{1,50})")
MOTIF_PATIENT = re.compile(
    r"(?:\bpatient(?:e)?\s*:?\s*|\bnom\s*:\s*|\b(?:M\.|Mme|Mlle|Monsieur|Madame)\s+)([A-ZÀ-Ýa-zà-ÿ][\wÀ-ÿ'’ .-]{1,60})",
    re.IGNORECASE,
)
# Lignes d'en-tête qui contiennent des nombres mais pas de médicament
MOTS_EN_TETE = re.compile(r"\b(poids|taille|kg|cm|n[ée]e? le|âge|age|t[ée]l|rpps|adeli|finess|sécu|ss)\b", re.IGNORECASE)
NUMEROTATION = re.compile(r"^\s*(?:\d{1,2}\s*[).\-]|[-•*·–])\s*")


class PdfIllisible(ValueError):
    pass


# --- 1 et 2. Texte du PDF --------------------------------------------------------
def texte_pdf(octets: bytes) -> list[str]:
    """Lignes de texte du PDF (vide si le PDF est un scan sans texte)."""
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(octets)
    except pdfium.PdfiumError as e:
        raise PdfIllisible(f"PDF illisible : {e}")
    lignes = []
    for page in document:
        texte = page.get_textpage().get_text_bounded()
        lignes += [l.strip() for l in texte.replace("\r", "\n").split("\n") if l.strip()]
    return lignes


def pages_en_images(octets: bytes, echelle: float | None = None) -> list[np.ndarray]:
    """Rend chaque page en image BGR (pour l'OCR des ordonnances scannées)."""
    import cv2
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(octets)
    images = []
    for page in document:
        rgb = np.array(page.render(scale=echelle or config.ECHELLE_RENDU_PDF).to_pil().convert("RGB"))
        images.append(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    return images


def lire_pdf(octets: bytes, ocr: Callable[[np.ndarray], list[str]] | None = None) -> tuple[list[str], str]:
    """Renvoie (lignes, méthode) ; méthode : « texte du PDF » ou « OCR du PDF scanné »."""
    lignes = texte_pdf(octets)
    if sum(len(l) for l in lignes) >= config.CARACTERES_MIN_PDF:
        return lignes, "texte du PDF"
    if ocr is None:
        raise PdfIllisible("PDF sans texte (scan) et OCR indisponible")
    lignes = [l for image in pages_en_images(octets) for l in ocr(image)]
    if not lignes:
        raise PdfIllisible("aucun texte lu dans le PDF, même par OCR")
    return lignes, "OCR du PDF scanné"


# --- 3. Analyse des lignes --------------------------------------------------------
def _date_iso(texte: str) -> str:
    m = MOTIF_DATE.search(texte)
    if not m:
        return ""
    jour, mois, annee = (int(x) for x in m.groups())
    return f"{annee:04d}-{mois:02d}-{jour:02d}" if 1 <= jour <= 31 and 1 <= mois <= 12 else ""


def _variantes(texte: str) -> set[str]:
    """Le texte sans accents (« gelule ») et sans ses lettres accentuées (« glule ») :
    l'OCR d'un scan perd souvent les accents (« comprim », « gølule »)."""
    return {re.sub(r"[^a-z ]", "", normaliser(texte).lower()), re.sub(r"[^a-z ]", "", texte.lower())}


def _forme(texte: str) -> str:
    variantes = _variantes(texte)
    for forme in FORMES:
        if any(re.search(rf"\b{v}", t) for v in _variantes(forme) for t in variantes):
            return forme
    return ""


def _quantite(textes: list[str]) -> int | None:
    for texte in textes:
        for m in MOTIF_QUANTITE.finditer(texte):
            if MOTIF_POSOLOGIE.match(texte[m.end():]):
                continue
            return int(next(g for g in m.groups() if g))
    return None


def ligne_medicament(texte: str) -> dict | None:
    """Comprend une ligne « Amoxicilline 500 mg gélule, 2 boîtes ». None si ce n'en est pas une."""
    if MOTS_EN_TETE.search(texte) or MOTIF_DATE.search(texte):
        return None
    m = MOTIF_DOSAGE.search(texte)
    if not m:
        return None
    avant = NUMEROTATION.sub("", texte[:m.start()]).strip(" ,;:-–")
    substance = ""
    parentheses = re.search(r"\(([^)]+)\)", avant)
    if parentheses:
        substance = parentheses.group(1).strip()
        avant = (avant[:parentheses.start()] + avant[parentheses.end():]).strip(" ,;:-–")
    if len(re.findall(r"[A-Za-zÀ-ÿ]", avant)) < 3:
        return None
    reste = texte[m.end():]
    return {"nom": re.sub(r"\s+", " ", avant), "substance": substance,
            "dosage": re.sub(r"\s+", " ", m.group(0)).strip(), "forme": _forme(reste),
            "quantite": _quantite([reste])}


def analyser_lignes(lignes: list[str]) -> dict:
    """Transforme les lignes d'une ordonnance en ordonnance MediScan (avant validation)."""
    ordonnance = {"patient": "", "date": "", "prescripteur": "", "lignes": []}
    courante = None
    for texte in lignes:
        medicament = ligne_medicament(texte)
        if medicament:
            medicament["texte"] = texte
            ordonnance["lignes"].append(medicament)
            courante = medicament
            continue
        # Ligne d'en-tête ou de posologie (rattachée au dernier médicament)
        en_tete = bool(MOTIF_DATE.search(texte) or MOTIF_PRESCRIPTEUR.search(texte) or MOTS_EN_TETE.search(texte))
        if courante is not None and not en_tete:
            if not courante["forme"]:
                courante["forme"] = _forme(texte)
            if courante["quantite"] is None:
                courante["quantite"] = _quantite([texte])
            courante["posologie"] = (courante.get("posologie", "") + " " + texte).strip()
        if not ordonnance["date"]:
            ordonnance["date"] = _date_iso(texte)
        if not ordonnance["prescripteur"] and (m := MOTIF_PRESCRIPTEUR.search(texte)):
            ordonnance["prescripteur"] = "Dr " + m.group(1).strip()
        if not ordonnance["patient"] and not MOTIF_PRESCRIPTEUR.search(texte) and (m := MOTIF_PATIENT.search(texte)):
            ordonnance["patient"] = m.group(1).strip()
    for ligne in ordonnance["lignes"]:
        ligne["quantite"] = ligne["quantite"] or 1
    return ordonnance
