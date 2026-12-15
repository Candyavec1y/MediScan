# MediScan

Reconnaissance des médicaments par imagerie (Imagine & Make 2026, groupe 3).

Chaque ampoule ou flacon roule sur une plaque transparente, poussé par une roue à pales.
Un iPhone placé sous la plaque filme toute sa surface en direct. Le Mac reçoit la vidéo,
lit le Datamatrix et le texte, identifie le médicament dans la base publique (BDPM) et le
compare à l'ordonnance pendant le passage des objets. Les écarts sont classés par urgence
(critique, majeur, à vérifier, conforme), puis le pharmacien corrige et valide.

```
iPhone (Blackmagic Camera) ──SRT──> MediaMTX (Mac) ──RTSP──> MediScan (Python, OpenCV)
                                                               │  rattache chaque image à son objet (QR de la pale)
Arduino (moteur, capteur de pale, LED, arrêt) <──USB──>        │  lit Datamatrix + texte, identifie (BDPM)
                                                               └─> interface web : direct, ordonnance, alertes, rapport
```

**Pour comprendre comment tout marche, lire [docs/FONCTIONNEMENT.md](docs/FONCTIONNEMENT.md).**

## Démarrage rapide (sans matériel)

Par défaut, MediScan tourne sur un **banc simulé** : un flux vidéo et un Arduino virtuels
rejouent des photos comme si les objets roulaient devant la caméra.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python outils/telecharger_bdpm.py    # BDPM complète (~10 Mo) ; sans elle, mini-base fictive de démo
python -m interface.app              # puis ouvrir http://127.0.0.1:5050
```

Dans l'interface : importer [exemples/ordonnance_demo.json](exemples/ordonnance_demo.json), puis **Lancer**.
Les trois voyants (flux, Arduino, BDPM) doivent être verts ; la BDPM est orange si seule la
mini-base de démo est présente. Avec la mini-base, la démo donne :

- **Critique** : ibuprofène périmé et absent de l'ordonnance (alerte sonore, arrêt de la machine) ;
- **Majeur** : amoxicilline proche de la péremption, metformine manquante en fin de lot ;
- **Conforme** : paracétamol.

Pour rejouer d'autres photos (un sous-dossier `objet_XXX` par objet) :

```bash
MEDISCAN_SIMULATION=acquisition/photos/essai_reel_2 python -m interface.app
```

Tests : `python -m pytest` (environ 1 min 30, dont le démarrage de l'OCR).

## Sur le vrai banc

1. Installer le récepteur SRT et régler l'iPhone : [docs/INSTALLATION_SRT.md](docs/INSTALLATION_SRT.md).
2. Tester le flux : `python outils/tester_flux.py --champ-mm 120` (résolution, cadence, coupures).
3. Imprimer les QR codes des pales (`python outils/generer_qr_pales.py`) et la mire de
   calibration (`python outils/mire.py`).
4. Brancher l'Arduino ([docs/ARDUINO.md](docs/ARDUINO.md)).
5. Lancer en mode réel :

```bash
MEDISCAN_SOURCE=srt python -m interface.app
```

Les essais de validation (E1 à E12) sont décrits dans [docs/VALIDATION.md](docs/VALIDATION.md).

## Rangement du dépôt

```
MediScan/
├── config.py                réglages communs (flux, banc, seuils, comparaison)
├── acquisition/             réception des images en direct
│   ├── flux.py              flux vidéo (OpenCV) dans son propre fil, reconnexion, coupures
│   ├── pales.py             lecture du QR code de la pale (rattachement des images, E8)
│   ├── arduino.py           dialogue USB avec l'Arduino (MARCHE, ARRET, LED, DEBUT n / FIN n)
│   ├── simulation.py        banc virtuel : flux et Arduino simulés
│   └── photos/              images retenues archivées (E11), un dossier par lancement
│       └── demo/            photos de démonstration (versionnées)
├── traitement/              des images au résultat de chaque objet
│   ├── direct.py            tri en direct : pale -> objet, images nettes réparties sur le tour, LED
│   ├── travailleur.py       processus d'analyse séparé (BDPM + OCR chargés une fois)
│   ├── nettete.py           netteté (Laplacien) et doublons (dHash)
│   ├── datamatrix.py        lecture du Datamatrix (zxing-cpp) et décodage GS1
│   ├── ocr.py               lecture du texte (PaddleOCR), choix du sens de lecture
│   ├── extraction.py        lot, péremption (MM/AAAA), dosages
│   ├── fusion.py            vote entre les lectures, priorité au Datamatrix
│   ├── bdpm.py              identification (CIP13, sinon recherche approchée nom + dosage)
│   ├── normalisation.py     textes et dosages (1 g = 1000 mg)
│   └── pipeline.py          enchaîne l'analyse d'un objet et écrit son JSON
├── comparaison/
│   ├── ordonnance.py        import JSON / CSV, molécule retrouvée dans la BDPM
│   └── comparateur.py       molécule + dosage + forme, niveaux d'urgence, liste à cocher
├── interface/               application web (Flask)
│   ├── app.py               pages, API, aperçu vidéo en direct (MJPEG)
│   ├── lancements.py        déroulement d'un lancement, corrections, validation, historique
│   ├── templates/           lancement en direct, historique, rapport d'un lancement
│   └── static/              thème, styles, script de la page en direct
├── arduino/mediscan/        programme Arduino de départ (à adapter)
├── outils/                  BDPM, démo, QR des pales, mire, test du flux, évaluation
├── data/bdpm/               BDPM complète (non versionnée, à télécharger)
├── data/bdpm_demo/          mini-BDPM fictive (démo et tests)
├── exemples/                ordonnances d'exemple, vérité terrain d'exemple
├── resultats/               un dossier par lancement : lancement.json + objets/objet_XXX.json
├── tests/
├── docs/                    fonctionnement, installation SRT, Arduino, validation
└── THEME.md                 polices, palette et règles visuelles
```

## Résultat d'un objet

`resultats/<lancement>/objets/objet_012.json`, également ajouté à `lancement.json` :

```json
{
  "objet": 12, "pale": 12, "arduino": 12,
  "cip13": "3400955832072", "nom": "…", "substance": "…", "dosage": "…", "forme": "…",
  "lot": "15A12", "peremption": "09/2027",
  "source": "datamatrix", "confiance": 0.97,
  "statut": "lu", "alertes": [],
  "images": ["objet_012/image_01.jpg", "objet_012/image_02.jpg"],
  "nb_images": 31, "delai_s": 2.4, "fin_lecture": "FIN 12"
}
```

`statut` vaut `lu`, `à vérifier`, ou après contrôle humain `contrôlé` / `corrigé`.
**Un champ illisible reste vide, il n'est jamais deviné (E6).**

## Limites connues

- **Délai d'affichage (E9)** : l'OCR « medium » prend 2 à 3 s par image sur le processeur du Mac.
  Avec un objet par seconde environ, les résultats prennent du retard. Pistes, par ordre de
  priorité : modèles OCR légers (`MEDISCAN_OCR_DET` / `MEDISCAN_OCR_REC`, voir [config.py](config.py)),
  Datamatrix lisible sur chaque objet (l'OCR ne lit alors que 2 images), ou moteur OCR d'Apple
  (Vision, très rapide sur M1). Voir [docs/FONCTIONNEMENT.md](docs/FONCTIONNEMENT.md#délai-e9).
- La résolution réelle du flux SRT de Blackmagic Camera et le décalage sont à mesurer (premier essai).
- La position de la LED et le nombre de pales sont à caler sur le banc (`ZONE_LED`, `NB_PALES`).
- Pas de notion d'utilisateur : la validation n'enregistre pas qui a validé.
