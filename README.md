# MediScan

Vérification d'un sac de médicaments en vrac par imagerie, confrontée à une ordonnance
importée (Imagine & Make 2026, groupe 3).

Les médicaments glissent un par un le long d'une plaque de plexiglas. Deux appareils photo,
pilotés par **digiCamControl**, les photographient sur leurs deux faces. MediScan lit le
**Datamatrix** et le **texte** (OCR) des photos, identifie le médicament dans la base
publique des médicaments (**BDPM**) et le compare à l'**ordonnance PDF**. Les écarts sont
classés par urgence (critique, majeur, à vérifier, conforme), puis le pharmacien corrige et
valide.

**Prototype** : la machine n'a pas encore de caméras. Les médicaments sont photographiés au
téléphone et les JPEG sont importés dans l'onglet **Simulation** du site : ils passent dans
exactement la même chaîne d'analyse. La partie digiCamControl est codée et prête, mais n'a
pas été essayée avec de vrais appareils.

```
2 appareils photo ─USB─► digiCamControl ─JPEG─┐
                                              ├─► tri ─► Datamatrix ─► OCR ─► extraction ─► fusion ─► BDPM
photos du téléphone ─► onglet Simulation ─────┘                                                        │
ordonnance PDF ─► texte (ou OCR si scan) ─► lignes ─────────────► comparaison ◄─────────────────────────┘
                                                                     └─► rapport ─► corrections ─► validation
```

- **Cahier des charges de l'imagerie** (exigences, schéma des données, OCR, outils) :
  [docs/CAHIER_DES_CHARGES_IMAGERIE.md](docs/CAHIER_DES_CHARGES_IMAGERIE.md)
- **Comment tout marche** : [docs/FONCTIONNEMENT.md](docs/FONCTIONNEMENT.md)
- **Brancher les caméras** : [docs/DIGICAMCONTROL.md](docs/DIGICAMCONTROL.md)
- **Valider** (essais, mesures, risques) : [docs/VALIDATION.md](docs/VALIDATION.md)

## Démarrage rapide (prototype, sans caméras)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python outils/telecharger_bdpm.py    # BDPM complète (~10 Mo) ; sans elle, mini-base fictive de démo
python -m interface.app              # puis ouvrir http://127.0.0.1:5050
```

Onglet **Simulation** :

1. importer l'ordonnance [exemples/ordonnance_demo.pdf](exemples/ordonnance_demo.pdf) ;
2. cliquer **Essayer avec les photos de démo** (ou importer ses propres photos JPEG) ;
3. suivre les résultats en direct, puis **Voir le détail de l'analyse et corriger**.

Avec la mini-base de démo, la démo donne :

- **Critique** : ibuprofène périmé et absent de l'ordonnance (alerte sonore) ;
- **Majeur** : amoxicilline proche de la péremption, metformine manquante en fin de lot ;
- **Conforme** : paracétamol.

Tests : `python -m pytest` (environ 1 min 30, dont le démarrage de l'OCR).

## Sur la machine (deux caméras)

1. Installer digiCamControl et activer son serveur web : [docs/DIGICAMCONTROL.md](docs/DIGICAMCONTROL.md).
2. Installer MediScan sur le même PC Windows (commandes ci-dessus).
3. Imprimer la mire (`python outils/mire.py`), la poser sur le plexiglas et vérifier les photos :
   `python outils/verifier_photos.py --digicam --champ-mm 120` (résolution ≥ 20 px/mm, netteté,
   Datamatrix lus).
4. Page **Lancement** : voyant « Caméras » vert, importer l'ordonnance, **Lancer**, faire glisser
   les médicaments, **Terminer le lot**.

## Organisation du dépôt

```
├── config.py                réglages communs (caméras, seuils, comparaison)
├── acquisition/
│   ├── digicam.py           pilotage des 2 appareils par digiCamControl (HTTP), attente des JPEG
│   ├── presence.py          y a-t-il un objet ? (écart avec la photo du plexiglas vide)
│   └── photos/              photos archivées par lancement ; demo/ : photos de démonstration
├── traitement/
│   ├── pipeline.py          enchaîne les étapes d'un objet, garde le détail de chaque étape
│   ├── travailleur.py       processus d'analyse séparé (BDPM + OCR chargés une fois)
│   ├── nettete.py           tri : netteté, doublons
│   ├── datamatrix.py        lecture du Datamatrix (zxing-cpp) et décodage GS1
│   ├── ocr.py               PaddleOCR, recherche du sens de lecture
│   ├── extraction.py        lot, péremption, dosages dans le texte lu
│   ├── fusion.py            vote entre les photos, Datamatrix prioritaire
│   ├── bdpm.py              base publique des médicaments : CIP13, noms, molécules, formes
│   └── normalisation.py     textes et dosages comparables (1 g = 1000 mg)
├── comparaison/
│   ├── ordonnance.py        import PDF, JSON ou CSV ; molécule complétée par la BDPM
│   ├── ordonnance_pdf.py    texte du PDF ou OCR du scan, puis lignes de médicaments
│   └── comparateur.py       objets lus ↔ ordonnance, niveaux d'urgence
├── interface/
│   ├── app.py               pages et API
│   ├── lancements.py        lancements (machine ou simulation), direct, corrections, validation
│   ├── templates/           Lancement, Simulation, rapport, historique (+ morceaux/ communs)
│   └── static/              thème, styles, scripts
├── outils/                  BDPM, photos de démo, ordonnances PDF d'exemple, mire,
│                            vérification des photos, évaluation
├── exemples/                ordonnances (PDF, scan, JSON, CSV), vérité terrain
├── data/                    BDPM complète (téléchargée) et mini-BDPM de démo
├── tests/                   dont faux_digicam.py : faux serveur digiCamControl
├── docs/                    cahier des charges, fonctionnement, digiCamControl, validation
└── THEME.md                 polices, palette et règles visuelles
```

## Résultat d'un objet

`resultats/<lancement>/objets/objet_001.json`, également ajouté à `lancement.json` :

```json
{
  "objet": 1,
  "cip13": "3400955832072", "nom": "…", "substance": "…", "dosage": "…", "forme": "…",
  "lot": "15A12", "peremption": "09/2027",
  "source": "datamatrix", "confiance": 0.97,
  "statut": "lu", "alertes": [],
  "images": ["objet_001/cam1.jpg", "objet_001/cam2.jpg"],
  "nb_images": 2, "delai_s": 6.1,
  "details": {"photos": ["netteté, Datamatrix, texte lu, champs extraits…"],
              "fusion": {}, "identification": {}, "durees_s": {}}
}
```

`statut` vaut `lu`, `à vérifier`, ou après contrôle humain `contrôlé` / `corrigé`.
**Un champ illisible reste vide, il n'est jamais deviné (E6).**

## Limites connues

- **Caméras non essayées** : digiCamControl est piloté par ses commandes documentées et testé
  contre un faux serveur ; le premier branchement réel suit [docs/DIGICAMCONTROL.md](docs/DIGICAMCONTROL.md).
- **Délai (E9)** : l'OCR prend 2 à 10 s par photo sur un processeur sans carte graphique.
  Pistes : modèles OCR légers (`MEDISCAN_OCR_DET` / `MEDISCAN_OCR_REC`, voir [config.py](config.py)),
  carte graphique, Datamatrix lisible (l'OCR ne lit alors que 2 photos).
- **Ordonnance PDF** : comprise par règles (une ligne avec un dosage = un médicament) ; les
  lignes affichées doivent être vérifiées.
- **Un objet par prise de vue** : hypothèse à confirmer avec la conception mécanique.
- Pas de notion d'utilisateur : la validation n'enregistre pas qui a validé.
