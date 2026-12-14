"""Réglages communs à tout MediScan.

Les valeurs marquées « À CALER » dépendent de la mécanique (pôle conception)
et doivent être ajustées une fois le banc monté.
"""
from pathlib import Path

RACINE = Path(__file__).resolve().parent

# --- Dossiers -------------------------------------------------------------
DOSSIER_PHOTOS = RACINE / "acquisition" / "photos"      # images brutes, un sous-dossier par lancement
DOSSIER_DEMO = DOSSIER_PHOTOS / "demo"                  # images de démonstration (mode simulation)
DOSSIER_RESULTATS = RACINE / "resultats"                # un sous-dossier par lancement (JSON)
DOSSIER_BDPM = RACINE / "data" / "bdpm"                 # fichiers BDPM complets (téléchargés)
DOSSIER_BDPM_DEMO = RACINE / "data" / "bdpm_demo"       # mini-BDPM fictive pour la démo et les tests

# --- Acquisition ----------------------------------------------------------
# "simulation" : rejoue les images de DOSSIER_DEMO (aucun matériel nécessaire)
# "digicam"    : pilote l'appareil via le serveur web de digiCamControl (Windows)
SOURCE = "simulation"
DIGICAM_URL = "http://localhost:5513"   # Paramètres digiCamControl > Webserver
IMAGES_PAR_TOUR = 8                     # minimum 6 à 8 (bande nette d'environ 60°)
NB_TOURS = 1.25                         # un peu plus d'un tour pour couvrir le raccord. À CALER
DUREE_TOUR_S = 4.0                      # durée d'un tour complet de l'objet. À CALER
NB_OBJETS_MAX = 50                      # garde-fou pour un lancement

# --- Traitement -----------------------------------------------------------
SEUIL_NETTETE = 60.0          # variance du Laplacien en dessous de laquelle l'image est floue. À CALER
DISTANCE_DOUBLON = 4          # distance de Hamming (dHash 64 bits) en dessous de laquelle 2 images sont des doublons
LANGUE_OCR = "fr"
SEUIL_FUZZY_NOM = 80          # score rapidfuzz minimal pour accepter un nom lu par OCR

# --- Comparaison ----------------------------------------------------------
MOIS_PEREMPTION_PROCHE = 6    # en dessous, la péremption est « proche » (niveau majeur)
