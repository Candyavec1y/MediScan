# MediScan

Projet de reconnaissance des médicaments par imagerie : un banc photographie chaque boîte ou
flacon qui roule sur une plaque transparente. Le logiciel lit le Datamatrix et le texte, identifie
le médicament dans la base publique (BDPM), puis compare le résultat à l'ordonnance et classe
les anomalies par urgence.

> Première version. Le pilotage de l'appareil photo et la synchronisation avec la mécanique
> sont à caler avec le pôle conception (valeurs marquées « À CALER » dans [config.py](config.py)).

## Démarrage rapide (sans matériel)

```bash
python3.12 -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python outils/generer_demo.py        # images de démonstration (déjà présentes dans le dépôt)
python -m interface.app              # puis ouvrir http://127.0.0.1:5000
```

Dans l'interface, importer [exemples/ordonnance_demo.json](exemples/ordonnance_demo.json), puis cliquer sur **Lancer**.
La démo rejoue trois objets fictifs et doit produire :

- **Critique** : ibuprofène périmé et absent de l'ordonnance ;
- **Majeur** : metformine manquante, amoxicilline proche de la péremption ;
- **Conforme** : paracétamol.

Pour identifier de vrais médicaments, télécharger la BDPM (environ 10 Mo) :

```bash
python outils/telecharger_bdpm.py
```

Sans elle, MediScan utilise la mini-base fictive de [data/bdpm_demo/](data/bdpm_demo/).

Tests : `python -m pytest`

## Rangement du dépôt

```
MediScan/
├── config.py               réglages communs (caméra, seuils, dossiers)
├── acquisition/            pilotage de l'appareil photo
│   ├── camera.py           digiCamControl + mode simulation, arrêt d'urgence
│   └── photos/             images brutes : un dossier par lancement, puis objet_XXX/
│       └── demo/           images de démonstration (versionnées)
├── traitement/             des images au JSON de chaque objet
│   ├── nettete.py          1. sélection des images nettes (Laplacien) et suppression des doublons
│   ├── datamatrix.py       2. lecture du Datamatrix (zxing-cpp) et décodage GS1
│   ├── ocr.py              3. lecture du texte (PaddleOCR)
│   ├── extraction.py       4. lot, péremption (MM/AAAA), dosages
│   ├── fusion.py           5. vote entre les lectures, priorité au Datamatrix
│   ├── bdpm.py             6. identification dans la BDPM (CIP13, sinon recherche approchée)
│   ├── normalisation.py    textes et dosages (1 g = 1000 mg)
│   └── pipeline.py         enchaîne les étapes et 7. écrit le résultat
├── comparaison/            confrontation avec l'ordonnance
│   ├── ordonnance.py       import JSON / CSV
│   └── comparateur.py      niveaux critique / majeur / à vérifier / conforme
├── interface/              application web (Flask)
│   ├── app.py              pages et API
│   ├── lancements.py       déroulement d'un lancement, historique, validation
│   ├── templates/          lancement, historique, détail d'un lancement
│   └── static/             thème, styles, animation
├── data/bdpm/              BDPM complète (non versionnée, à télécharger)
├── data/bdpm_demo/         mini-BDPM fictive (démo et tests)
├── exemples/               ordonnances d'exemple (JSON et CSV)
├── resultats/              un dossier par lancement : lancement.json + objets/objet_XXX.json
├── outils/                 téléchargement BDPM, génération de la démo
├── tests/
└── THEME.md                polices, palette et règles visuelles
```

## Acquisition

La caméra est **sous la plaque transparente** et vise vers le haut. Chaque objet roule, poussé par
une pale : sa surface défile devant l'objectif et l'étiquette se « déroule ». Seule une bande
d'environ **60° autour de la ligne de contact** est plate et nette, d'où **6 à 8 images par tour au
minimum** (`IMAGES_PAR_TOUR = 8`). On prend un peu plus d'un tour (`NB_TOURS = 1.25`) pour couvrir
le raccord. Les photos sont espacées de `DUREE_TOUR_S / IMAGES_PAR_TOUR` secondes, à des instants
fixes pour que l'angle entre deux photos reste constant.

**digiCamControl** (Windows) est piloté par son serveur web :

1. dans digiCamControl, ouvrir *Settings > Webserver*, cocher *Use web server* (port 5513), puis redémarrer ;
2. dans [config.py](config.py), mettre `SOURCE = "digicam"` ;
3. à chaque objet, MediScan règle le dossier de session sur `acquisition/photos/<lancement>/objet_XXX/`,
   déclenche les photos, puis les renomme en `image_001.jpg`, `image_002.jpg`…

**À définir avec le pôle conception** : le signal « un nouvel objet est en place » et la fin du lot
(`SourceDigicam.attendre_objet_suivant` dans [acquisition/camera.py](acquisition/camera.py)), ainsi
que la durée d'un tour. L'arrêt d'urgence logiciel stoppe les prises de vue entre deux photos ; il
ne remplace pas un arrêt d'urgence matériel sur les moteurs.

### Photo ou vidéo ? (à trancher)

Cette version prend des **photos**. Proposition :

| | Photos (choix actuel) | Vidéo |
|---|---|---|
| Résolution | pleine résolution du capteur | 1080p ou 4K compressé |
| Netteté en mouvement | bonne avec une vitesse ≥ 1/500 s | flou de mouvement, effet « rolling shutter » |
| Synchronisation | il faut déclencher au bon moment | aucune : on extrait les images ensuite |
| Volume de données | 8 à 10 images par objet | des centaines d'images à trier |

Avec une vitesse d'obturation courte et un bon éclairage, **il n'est pas nécessaire d'arrêter
l'objet** pour chaque photo : il continue de rouler et on déclenche à intervalle fixe. Si le texte
s'avère trop petit ou flou, on testera la vidéo : le reste du traitement accepte n'importe quelle
liste d'images.

## Traitement d'un objet

1. **Images nettes** : score de netteté (variance du Laplacien, OpenCV). On élimine les images sous
   `SEUIL_NETTETE` et les doublons (empreinte perceptuelle dHash), en gardant la plus nette.
2. **Datamatrix** (zxing-cpp) : s'il est lu, il donne le CIP13, le lot et la péremption. C'est la
   source prioritaire.
3. **Texte** (PaddleOCR) sur les images retenues. PaddleOCR gère le texte incliné ; c'est la
   rotation de l'objet qui rend lisible le texte courbé.
4. **Extraction** : lot et péremption repérés par leurs mots-clés (LOT, EXP, PER…), date mise au
   format MM/AAAA, dosages.
5. **Fusion** : pour chaque champ, la valeur la plus fréquente, puis la mieux notée. En cas de
   désaccord entre le Datamatrix et le texte, le Datamatrix l'emporte et l'objet passe « à vérifier ».
6. **Identification** dans la BDPM : par le CIP13 si le Datamatrix est lu, sinon par une recherche
   approchée du nom et du dosage lus (rapidfuzz). La substance (DCI) vient du fichier de composition.
7. **Résultat** : `resultats/<lancement>/objets/objet_012.json`, ajouté à `lancement.json`.

```json
{
  "objet": 12,
  "cip13": "3400955832072",
  "nom": "…",
  "substance": "…",
  "dosage": "…",
  "lot": "15A12",
  "peremption": "09/2027",
  "source": "datamatrix",
  "confiance": 0.97,
  "statut": "lu",
  "alertes": [],
  "images": ["objet_012/image_004.jpg", "objet_012/image_009.jpg"],
  "nb_images": 10
}
```

`statut` vaut `lu` ou `à vérifier`, et `alertes` explique pourquoi. **Un champ illisible reste vide,
il n'est jamais deviné** : si le nom lu correspond à plusieurs dosages, le dosage reste vide ; si le
nom n'est reconnu qu'approximativement (moins de 95 %), l'objet passe « à vérifier ».

Pour traiter un dossier d'images à la main :
`python -m traitement.pipeline acquisition/photos/demo/objet_001`

## Comparaison avec l'ordonnance

| Niveau | Cas | Affichage |
|---|---|---|
| **Critique** | mauvais médicament, mauvais dosage, produit périmé | rouge, en tête de liste, **bloque la validation** |
| **Majeur** | médicament manquant, quantité incorrecte, péremption proche (< `MOIS_PEREMPTION_PROCHE` = 6 mois) | orange |
| **À vérifier** | lot ou date illisible, désaccord entre lectures, médicament non identifié | jaune, contrôle humain demandé |
| **Conforme** | tout correspond | vert |

Un objet est rattaché à une ligne de l'ordonnance par son CIP13, sinon par sa substance, sinon par
son nom. Les dosages sont comparés après conversion (1 g = 1000 mg). La validation d'un lancement
est refusée s'il reste une anomalie critique. S'il reste des éléments « à vérifier », il faut cocher
« J'ai contrôlé les éléments à vérifier ».

Format d'ordonnance (JSON, ou CSV avec les colonnes `nom;substance;dosage;quantite;cip13`) :

```json
{
  "patient": "…", "date": "2026-12-14", "prescripteur": "…",
  "lignes": [{"nom": "Doliprane", "substance": "paracétamol", "dosage": "1000 mg", "quantite": 2}]
}
```

`quantite` est le nombre de boîtes attendues.

## Interface

- **Lancement** : import de l'ordonnance (clic ou glisser-déposer), bouton **Lancer**, bouton
  **Arrêt d'urgence**, suivi des objets lus en direct et pluie de médicaments pendant l'acquisition.
- **Historique** : tous les lancements, avec leur résultat global ; le détail d'un lancement montre
  le rapport classé par urgence, les objets lus avec leurs images retenues, et l'ordonnance.

Le style (polices, palette) est décrit dans [THEME.md](THEME.md).

## Limites connues de cette version

- PaddleOCR n'a pas encore été testé sur de vraies photos du banc : seuils et motifs d'extraction à ajuster.
- `SEUIL_NETTETE` dépend de l'appareil, de l'éclairage et de la résolution : à calibrer sur des photos réelles.
- La recherche approchée retrouve bien la substance et le dosage ; le laboratoire peut être
  approximatif (l'objet passe alors « à vérifier »).
- Pas de notion d'utilisateur : la validation n'enregistre pas qui a validé.
