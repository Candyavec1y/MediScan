"""Fabrique des ordonnances PDF d'exemple pour essayer l'import.

    python outils/generer_ordonnance_pdf.py

Écrit dans exemples/ :
  - ordonnance_demo.pdf      : PDF avec texte (comme un PDF imprimé par un logiciel médical),
                               même contenu que ordonnance_demo.json (photos de démo) ;
  - ordonnance_demo_scan.pdf : la même ordonnance en image seule, comme un scan (lue par OCR) ;
  - ordonnance_essai_reel.pdf : les médicaments des photos d'essai (Actisoufre, Clarithromycine, Valium).
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config  # noqa: E402

DEMO = [
    "Dr Claire Exemple",
    "Médecine générale - 12 rue des Lilas, 75000 Paris",
    "RPPS 10000000000",
    "",
    "Paris, le 14/12/2026",
    "Patient : Patient Démo",
    "",
    "1) Paracétamol 1000 mg comprimé",
    "   1 comprimé jusqu'à 3 fois par jour - 1 boîte",
    "2) Amoxicilline 500 mg gélule",
    "   2 gélules matin et soir pendant 7 jours - 1 boîte",
    "3) Metformine 850 mg comprimé",
    "   1 comprimé matin et soir - Qté : 1",
]
ESSAI_REEL = [
    "Dr Équipe MediScan",
    "Essai du prototype",
    "",
    "Le 15/12/2026",
    "Patient : Essai banc",
    "",
    "- Actisoufre 4 mg/50 mg par 10 ml suspension buvable, 1 boîte",
    "  1 ampoule par jour",
    "- Clarithromycine 500 mg comprimé, 1 boîte",
    "- Valium (diazépam) 10 mg/2 ml solution injectable, 1 ampoule",
]


def _echapper(texte: str) -> bytes:
    octets = texte.encode("cp1252", "replace")
    return octets.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def pdf_texte(lignes: list[str]) -> bytes:
    """PDF d'une page A4, police Helvetica, texte réel (sélectionnable)."""
    flux = b"BT /F1 12 Tf 15 TL 60 780 Td " + b"".join(b"(" + _echapper(l) + b") ' " for l in lignes) + b"ET"
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux + b"\nendstream",
    ]
    sortie = bytearray(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n"
    xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
    sortie += b"".join(f"{p:010d} 00000 n \n".encode() for p in positions)
    sortie += f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(sortie)


def pdf_scan(lignes: list[str], chemin: Path):
    """La même page en image seule (aucun texte dans le PDF), à 150 dpi."""
    image = Image.new("RGB", (1240, 1754), "white")
    dessin = ImageDraw.Draw(image)
    police = ImageFont.load_default(size=30)
    for i, ligne in enumerate(lignes):
        dessin.text((120, 140 + i * 46), ligne, fill=(20, 20, 30), font=police)
    image.save(chemin, "PDF", resolution=150)


def main():
    dossier = config.RACINE / "exemples"
    (dossier / "ordonnance_demo.pdf").write_bytes(pdf_texte(DEMO))
    pdf_scan(DEMO, dossier / "ordonnance_demo_scan.pdf")
    (dossier / "ordonnance_essai_reel.pdf").write_bytes(pdf_texte(ESSAI_REEL))
    print("Écrit : ordonnance_demo.pdf, ordonnance_demo_scan.pdf, ordonnance_essai_reel.pdf dans", dossier)


if __name__ == "__main__":
    main()
