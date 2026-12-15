"""Réglages communs à tout MediScan.

Les valeurs marquées « À CALER » se mesurent sur le banc (voir docs/VALIDATION.md).
Les valeurs marquées « À CONFIRMER » sont des choix d'équipe encore ouverts.
"""
import os
from pathlib import Path

RACINE = Path(__file__).resolve().parent

# --- Dossiers -------------------------------------------------------------
DOSSIER_PHOTOS = RACINE / "acquisition" / "photos"      # images retenues archivées (E11), un dossier par lancement
DOSSIER_DEMO = DOSSIER_PHOTOS / "demo"                  # images de démonstration (mode simulation)
DOSSIER_RESULTATS = RACINE / "resultats"                # un dossier par lancement : lancement.json + objets/
DOSSIER_BDPM = RACINE / "data" / "bdpm"                 # BDPM complète (téléchargée)
DOSSIER_BDPM_DEMO = RACINE / "data" / "bdpm_demo"       # mini-BDPM fictive pour la démo et les tests

# --- Interface ------------------------------------------------------------
PORT = 5050                   # 5000 est pris par AirPlay sur macOS

# --- Source des images ----------------------------------------------------
# "simulation" : banc virtuel (flux vidéo + Arduino simulés), aucun matériel nécessaire
# "srt"        : iPhone (Blackmagic Camera) -> SRT -> MediaMTX sur le Mac -> OpenCV, Arduino en USB
SOURCE = os.environ.get("MEDISCAN_SOURCE", "simulation")

# Flux vidéo. MediaMTX reçoit le SRT de l'iPhone et le republie en RTSP, qu'OpenCV lit
# de façon fiable (voir docs/INSTALLATION_SRT.md).
FLUX_URL = os.environ.get("MEDISCAN_FLUX", "rtsp://127.0.0.1:8554/mediscan")
DELAI_COUPURE_S = 2.0         # sans image pendant ce délai, le flux est déclaré coupé (E10)
DELAI_RECONNEXION_S = 1.0     # attente avant de rouvrir un flux coupé
TAILLE_APERCU = 960           # largeur de l'aperçu en direct dans l'interface

# Arduino (USB). "auto" : premier port qui ressemble à un Arduino (/dev/cu.usbmodem…).
ARDUINO_PORT = os.environ.get("MEDISCAN_ARDUINO", "auto")
ARDUINO_VITESSE = 115200

# --- Banc -----------------------------------------------------------------
NB_PALES = 12                 # pales numérotées de la roue, chacune porte le QR « PALE-07 ». À CALER
PREFIXE_QR_PALE = "PALE-"
CADRES_CONFIRMATION_PALE = 3  # une nouvelle pale doit être lue sur 3 images de suite (évite les erreurs E8)
DUREE_TOUR_S = 1.0            # un tour d'objet en environ 1 s. À CALER avec le pôle conception
IMAGES_RETENUES = 8           # images gardées par objet, réparties sur le tour (6 à 8)
TRI_FILE_MAX = 30             # images en attente de tri au-delà desquelles on saute les suivantes
DECALAGE_DEFAUT_S = 1.0       # décalage du flux si la LED n'a pas pu être mesurée
MARGE_FIN_OBJET_S = 0.3       # attente après « FIN n » + décalage, pour recevoir les dernières images
ZONE_LED = (0.0, 0.0, 0.08, 0.08)   # position de la LED dans l'image (x, y, largeur, hauteur en fractions). À CALER
SEUIL_LED = 60                # hausse de luminosité (0-255) qui signale le flash de la LED
DELAI_MESURE_LED_S = 5.0      # au-delà, on renonce à mesurer et on prend DECALAGE_DEFAUT_S

# --- Simulation -----------------------------------------------------------
# Dossier rejoué (sous-dossiers objet_XXX). Pour rejouer d'autres photos :
#   MEDISCAN_SIMULATION=acquisition/photos/essai_reel python -m interface.app
DOSSIER_SIMULATION = Path(os.environ.get("MEDISCAN_SIMULATION", DOSSIER_DEMO))
SIM_FPS = 15                  # cadence du flux simulé
SIM_DECALAGE_S = 0.6          # retard simulé du flux par rapport aux messages de l'Arduino
SIM_DUREE_OBJET_S = 1.3       # temps de passage d'un objet devant la caméra
SIM_PAUSE_S = 0.4             # temps entre deux objets (pale sans QR visible)
SIM_TAILLE_MAX = 2000         # les photos rejouées sont réduites à ce grand côté

# --- Traitement -----------------------------------------------------------
SEUIL_NETTETE = 150.0         # score de netteté (voir nettete.py) sous lequel l'image est floue. À CALER
                              # mesuré sur photos : nettes 600 à 12000, légèrement floues ~450, floues < 100
DISTANCE_DOUBLON = 4          # distance de Hamming (dHash 64 bits) sous laquelle 2 images sont des doublons
LANGUE_OCR = "fr"
TAILLE_MAX_OCR = 2000         # les images plus grandes sont réduites avant l'OCR (vitesse)
MASSE_ORIENTATION = 40.0      # texte lu (caractères × confiance) pour fixer le sens de lecture d'un objet
# Modèles PaddleOCR (None = modèles par défaut, « medium », précis mais lents : 2 à 3 s par image sur CPU).
# Pour tenir E9, essayer les modèles légers : "PP-OCRv5_mobile_det" et "latin_PP-OCRv5_mobile_rec"
# (téléchargés automatiquement au premier lancement, connexion Internet nécessaire une fois).
OCR_MODELE_DETECTION = os.environ.get("MEDISCAN_OCR_DET") or None
OCR_MODELE_RECONNAISSANCE = os.environ.get("MEDISCAN_OCR_REC") or None
IMAGES_OCR_SI_DATAMATRIX = 2  # Datamatrix complet : le texte n'est lu que sur 2 images (contrôle croisé)
SEUIL_FUZZY_NOM = 80          # score rapidfuzz minimal pour accepter un nom lu par OCR
DELAI_CIBLE_S = 3.0           # E9 : délai visé entre la sortie d'un objet et l'affichage de son résultat. À CONFIRMER

# --- Comparaison ----------------------------------------------------------
MOIS_PEREMPTION_PROCHE = 6    # en dessous, la péremption est « proche » (niveau majeur)
ARRET_AUTO_CRITIQUE = True    # un écart critique arrête la machine. À CONFIRMER
