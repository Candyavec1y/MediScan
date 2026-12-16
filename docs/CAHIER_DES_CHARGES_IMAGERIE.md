# Cahier des charges — Analyse et imagerie

Projet MediScan · partie « analyse et imagerie » · version du 16/12/2026

## 1. Contexte

MediScan est une machine qui vérifie le contenu d'un sac de médicaments en vrac (boîtes,
plaquettes, flacons, ampoules, seringues…) et le confronte à une ordonnance importée.

Les médicaments glissent un par un le long d'une plaque de plexiglas. **Deux caméras**,
placées de part et d'autre, les photographient au passage. Les photos sont lues par un
**OCR** et par un lecteur de **Datamatrix**, le médicament est identifié dans la base
publique des médicaments, puis comparé à l'ordonnance.

Ce document couvre la partie imagerie : de la prise de vue jusqu'au rapport comparé à
l'ordonnance. La conception mécanique (plexiglas, chute, distribution un par un) est
traitée à part (voir le schéma mécanique).

## 2. Hypothèses

| # | Hypothèse | Origine |
|---|---|---|
| H1 | Deux appareils photo, un de chaque côté du plexiglas : chaque objet est vu sur ses deux faces. | projet |
| H2 | Les appareils sont pilotés par **digiCamControl** (Windows), qui enregistre des fichiers **JPEG**. | projet |
| H3 | Les médicaments passent **un par un** : une prise de vue (une photo par caméra) montre au plus un objet. | hypothèse de travail, à confirmer avec la conception mécanique |
| H4 | Le plexiglas vide, photographié au début du lot, sert de référence : une photo qui en diffère contient un objet. | hypothèse de travail |
| H5 | L'ordonnance est importée en **PDF** (texte ou scan). JSON et CSV restent acceptés pour les essais. | projet |
| H6 | **Prototype : pas de caméras.** On laisse l'acquisition en hypothèse : les médicaments sont photographiés au téléphone et les JPEG sont importés dans l'onglet **Simulation** du site. | projet |
| H7 | Tout le traitement se fait sur le PC du poste, sans Internet (la BDPM est téléchargée une fois). | confidentialité |

## 3. Schéma : comment les données sont transformées

```mermaid
flowchart LR
    subgraph Acquisition
        A1["2 caméras<br/>(digiCamControl)"] --> P["Photos JPEG<br/>2 par objet"]
        A2["Prototype : photos<br/>du téléphone<br/>(onglet Simulation)"] --> P
    end
    subgraph "Analyse d'un objet"
        P --> T["1. Tri<br/>netteté, doublons<br/>(OpenCV)"]
        T --> D["2. Datamatrix<br/>(zxing-cpp)"]
        T --> O["3. OCR<br/>(PaddleOCR)"]
        O -->|lignes de texte| X["4. Extraction<br/>(expressions<br/>régulières)"]
        D -->|CIP13, lot,<br/>péremption| F["5. Fusion<br/>vote entre photos"]
        X -->|candidats<br/>lot, date, dosage| F
        F --> I["6. Identification<br/>BDPM + rapidfuzz"]
    end
    subgraph Ordonnance
        R["Ordonnance PDF"] --> RT["Texte du PDF<br/>(pypdfium2)<br/>ou OCR si scan"]
        RT --> RL["Lignes : nom,<br/>dosage, forme,<br/>quantité"]
        RL --> RB["Molécule<br/>complétée par<br/>la BDPM"]
    end
    I -->|médicament,<br/>lot, péremption| C["7. Comparaison<br/>molécule, dosage,<br/>forme, date"]
    RB --> C
    C --> V["Rapport classé par urgence<br/>→ corrections → validation<br/>par le pharmacien"]
```

Ce que devient la donnée à chaque étape, sur l'exemple d'une ampoule d'Actisoufre (texte
lu sur une vraie photo d'essai ; le contenu du Datamatrix est un exemple de format) :

| Étape | Entrée | Sortie | Exemple |
|---|---|---|---|
| Prise de vue | objet sur le plexiglas | 2 fichiers JPEG | `objet_001/cam1.jpg`, `cam2.jpg` |
| 1. Tri | photos | photos nettes, sans doublon | netteté 640 → retenue ; 95 → écartée (floue) |
| 2. Datamatrix | photo | contenu GS1 décodé | `(01)<CIP13>(17)261130(10)PA170` → CIP13, péremption 11/2026, lot PA170 |
| 3. OCR | photo | lignes de texte + confiance | `« Lot: PA 170 » 96 %`, `« EXP:01/11/26 » 100 %` |
| 4. Extraction | lignes de texte | candidats par champ | lot `PA170`, péremption `11/2026`, dosage `4 mg`, `50 mg` |
| 5. Fusion | candidats de toutes les photos | une valeur par champ + confiance | lot `PA170` (texte, 96 %) |
| 6. Identification | CIP13 ou mots lus + dosage | fiche BDPM | ACTISOUFRE 4 mg/50 mg par 10 ml, suspension buvable |
| 7. Comparaison | fiche + ordonnance | niveau d'urgence | « Périmé depuis 11/2026 » → critique |

## 4. À quoi sert l'OCR ?

L'**OCR** (*Optical Character Recognition*, reconnaissance optique de caractères) transforme
une **image** de texte en **texte** que l'ordinateur peut manipuler. Une photo n'est qu'un
tableau de pixels : sans OCR, le programme ne « sait » pas qu'il y a écrit « LOT PA170 ».

Dans MediScan, l'OCR lit ce qui est imprimé sur l'emballage :

- le **nom** du médicament et son **dosage** (« Clarithromycine 500 mg ») ;
- le **numéro de lot** (« LOT PA170 ») et la **date de péremption** (« EXP 11/2026 ») ;
- et, pour une ordonnance scannée, les lignes de l'ordonnance.

Outil retenu : **PaddleOCR** (libre, fonctionne hors ligne). Il détecte d'abord les zones
de texte de la photo, puis reconnaît les caractères de chaque zone, avec une confiance entre
0 et 1. Le texte des ampoules et seringues étant souvent écrit dans la longueur, MediScan
essaie aussi la photo tournée d'un quart de tour si la lecture droite est pauvre.

L'OCR ne comprend pas ce qu'il lit : c'est l'étape suivante (**extraction**, par
expressions régulières) qui repère « LOT » suivi d'un code, « EXP » suivi d'une date, ou un
nombre suivi de « mg ».

## 5. Quel outil reconnaît les médicaments ?

Il n'y a pas d'intelligence artificielle « qui reconnaît la boîte » à l'image : des milliers
de médicaments ont des emballages presque identiques (génériques, dosages différents), et
une erreur de dosage est grave. MediScan identifie donc le médicament **par ce qui est écrit
dessus**, avec trois outils :

1. **Le Datamatrix** (le petit code carré obligatoire sur les boîtes en France), lu par
   **zxing-cpp**. Il contient le **CIP13** (identifiant unique de la présentation), le lot
   et la date de péremption. C'est la source la plus sûre : aucune erreur de lecture possible.
2. **La BDPM** (Base de Données Publique des Médicaments, publiée par l'ANSM sur
   base-donnees-publique.medicaments.gouv.fr). Elle donne, pour chaque CIP13 et chaque nom
   commercial : la molécule, le dosage et la forme. C'est le « dictionnaire » des
   médicaments autorisés en France (environ 15 900 spécialités).
3. **rapidfuzz** (recherche approchée) quand il n'y a pas de Datamatrix lisible (ampoules,
   seringues) : les mots lus par l'OCR sont rapprochés des noms de la BDPM, même avec des
   erreurs de lecture (« Amoxiciline » → AMOXICILLINE), puis départagés par le dosage lu.

Si le dosage lu contredit le nom trouvé, ou si plusieurs médicaments restent possibles, le
médicament n'est **pas deviné** : il est laissé vide et marqué « à vérifier ».

## 6. Exigences

| # | Exigence | Critère d'acceptation | Comment c'est vérifié |
|---|---|---|---|
| E1 | Les deux faces de chaque objet sont photographiées | 2 photos par objet, prises au même passage | photos archivées par objet |
| E2 | Résolution suffisante pour lire le lot et la date | ≥ 20 px/mm sur l'objet | mire + `outils/verifier_photos.py` |
| E3 | Lecture du numéro de lot | ≥ 95 % exacts | `outils/evaluer.py` sur vérité terrain |
| E4 | Lecture de la date de péremption | ≥ 95 % exactes | idem |
| E5 | Identification (molécule + dosage) | ≥ 98 % exactes | idem |
| E6 | Ne jamais inventer | un champ illisible reste vide et l'objet passe « à vérifier » ; 0 erreur silencieuse | idem (erreurs silencieuses comptées) |
| E7 | Détecter les écarts avec l'ordonnance | périmé, non prescrit, mauvais dosage, mauvaise forme, manquant, en trop, péremption proche | tests automatiques |
| E8 | Chaque photo est attribuée au bon objet | une prise = un objet ; prises vides écartées | contrôle visuel des photos archivées |
| E9 | Résultat rapide | ≤ 3 s entre la photo et le résultat affiché [à confirmer] | délai mesuré par objet |
| E10 | Import de l'ordonnance PDF | PDF texte et PDF scanné ; lignes comprises affichées pour vérification | tests automatiques |
| E11 | Traçabilité | photos, texte lu, détail de chaque étape, corrections et validation archivés | page de chaque lancement |
| E12 | Confidentialité | aucune donnée patient envoyée hors du poste | tout est local |
| E13 | Prototype sans caméras | onglet Simulation : import de JPEG, même chaîne d'analyse | utilisation du site |

Niveaux d'urgence du rapport :

| Niveau | Cas |
|---|---|
| **Critique** (rouge, alerte sonore, validation bloquée) | périmé, médicament non prescrit, mauvais dosage, mauvaise forme |
| **Majeur** (orange) | péremption dans moins de 6 mois, quantité incorrecte, médicament manquant |
| **À vérifier** (jaune, contrôle humain) | lot, date ou médicament illisible, lectures en désaccord |
| **Conforme** (vert) | tout correspond |

## 7. Outils utilisés

| Rôle | Outil | Pourquoi |
|---|---|---|
| Pilotage des 2 appareils photo | **digiCamControl** (Windows, libre) | commande à distance par HTTP, enregistrement JPEG au chemin voulu |
| Traitement d'image (netteté, présence d'objet) | **OpenCV** | standard, rapide |
| Lecture du Datamatrix | **zxing-cpp** | lit Datamatrix et QR, rapide, libre |
| OCR | **PaddleOCR** | bonne lecture du français, hors ligne, libre |
| Extraction des champs | expressions régulières (Python) | règles simples et vérifiables |
| Base des médicaments | **BDPM** (ANSM) | référence officielle, gratuite |
| Recherche approchée des noms | **rapidfuzz** | tolère les fautes de lecture |
| Lecture des ordonnances PDF | **pypdfium2** (+ PaddleOCR si scan) | texte exact quand le PDF en contient |
| Interface | **Flask** (site web local) | utilisable depuis n'importe quel navigateur du poste |

## 8. Prototype : l'onglet Simulation

Le prototype n'a pas de caméras. L'onglet **Simulation** du site remplace l'acquisition :

1. importer l'ordonnance (PDF) ;
2. importer les photos JPEG prises au téléphone, et les regrouper par objet
   (1 photo = 1 objet, 2 photos par objet comme les deux caméras, ou un dossier par objet) ;
3. lancer l'analyse : chaque objet passe dans **exactement la même chaîne** que sur la
   machine (étapes 1 à 7), et le résultat s'affiche en direct ;
4. ouvrir le rapport : pour chaque objet, le détail de l'analyse montre ce que chaque étape
   a produit (photos retenues, Datamatrix, texte lu, champs, fusion, identification).

La partie digiCamControl est codée et prête (`acquisition/digicam.py`, page **Lancement**) ;
elle est testée contre un faux serveur digiCamControl, pas encore avec les vrais appareils.

## 9. Points ouverts

- Confirmer H3 avec la conception mécanique : si deux objets peuvent passer ensemble, il
  faudra découper chaque photo en plusieurs objets.
- Mesurer la résolution réelle (E2) et la vitesse de chute : elles fixent la distance des
  caméras, l'objectif et `INTERVALLE_CAPTURE_S`.
- E9 : l'OCR prend 2 à 10 s par photo sur un PC sans carte graphique. Pistes : modèles OCR
  légers, carte graphique, OCR seulement si le Datamatrix est illisible.
- Éclairage : les reflets sur le plexiglas et les emballages plastiques gênent la lecture
  (essais vidéo du 15/12) ; prévoir un éclairage diffus.
- Format des ordonnances : l'analyse d'un PDF libre est une heuristique ; un export
  structuré de l'hôpital (JSON) serait plus sûr.
