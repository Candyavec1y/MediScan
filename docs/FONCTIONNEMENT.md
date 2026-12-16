# Comment fonctionne MediScan

Ce document explique la chaîne complète, de la photo au rapport validé. Les exigences
(E1 à E13) sont celles du [cahier des charges de l'imagerie](CAHIER_DES_CHARGES_IMAGERIE.md).

## 1. Vue d'ensemble

```
                       ┌──────────── Machine (page Lancement) ────────────┐
 2 appareils photo ─USB─► digiCamControl ─JPEG─► objet_XXX/cam1.jpg, cam2.jpg
                       └──────────────────────────────────────────────────┘
                       ┌──────────── Prototype (page Simulation) ─────────┐
 photos du téléphone ─────── import dans le site ─► objet_XXX/photo_01.jpg …
                       └──────────────────────────────────────────────────┘
                                         │ photos d'un objet
                                         ▼
               processus d'ANALYSE (BDPM + PaddleOCR chargés une fois)
      1 tri ─► 2 Datamatrix ─► 3 OCR ─► 4 extraction ─► 5 fusion ─► 6 identification
                                         │ résultat de l'objet (JSON + détail des étapes)
                                         ▼
 ordonnance PDF ─► lignes ─────► 7 COMPARAISON en direct ─► l'ordonnance se coche,
 (texte ou OCR)   (+ BDPM)                                  alerte si écart critique
                                         │
                                         ▼
                fin du lot ─► rapport par urgence ─► corrections ─► validation
```

Les deux sources de photos (machine et simulation) aboutissent au **même traitement** : ce qui
est testé avec les photos du téléphone est exactement ce qui tournera sur la machine.

## 2. Les programmes qui tournent en même temps

| Fil ou processus | Fichier | Rôle |
|---|---|---|
| Serveur web | `interface/app.py` | pages et API ; l'interface l'interroge toutes les 0,5 s pendant un lot |
| Voyant caméras | `interface/lancements.py` | interroge digiCamControl toutes les 3 s, sans bloquer l'interface |
| Lancement | `interface/lancements.py` | produit les photos : prises de vue (machine) ou import (simulation) |
| Analyse | `interface/lancements.py` | envoie chaque objet au processus d'analyse, compare à l'ordonnance |
| Processus d'analyse | `traitement/travailleur.py` | processus séparé : tri, Datamatrix, OCR, BDPM |

L'OCR occupe le processeur plusieurs secondes par photo. Dans un processus séparé, il ne
ralentit ni l'interface ni les prises de vue : l'objet précédent est analysé pendant que le
suivant est photographié.

## 3. Au démarrage

`python -m interface.app`, puis http://127.0.0.1:5050 :

1. la **BDPM** est chargée en mémoire (pour compléter les ordonnances) ;
2. le **processus d'analyse** démarre et charge à son tour la BDPM et PaddleOCR (quelques
   secondes) : voyant « BDPM » vert quand c'est prêt, orange si seule la mini-BDPM de démo
   est présente (`python outils/telecharger_bdpm.py` pour la vraie) ;
3. **digiCamControl** est interrogé : voyant « Caméras » vert s'il répond avec ses appareils.
   Sur un Mac ou sans caméras, il reste rouge : seule la Simulation est utilisable.

## 4. Importer l'ordonnance

Bloc « Ordonnance » des pages Lancement et Simulation. Formats acceptés : **PDF**, JSON, CSV.

Un PDF ([comparaison/ordonnance_pdf.py](../comparaison/ordonnance_pdf.py)) est lu ainsi :

1. **texte du PDF** (pypdfium2) : un PDF imprimé par un logiciel médical contient son texte,
   lu sans erreur ;
2. si le PDF n'a presque pas de texte (moins de `CARACTERES_MIN_PDF` caractères), c'est un
   **scan** : chaque page est rendue en image et lue par **PaddleOCR** dans le processus
   d'analyse ;
3. **analyse des lignes** :
   - une ligne qui contient un dosage (« 500 mg », « 10 mg/2 ml », « 4 mg/50 mg par 10 ml »)
     est un médicament : le **nom** est le texte avant le dosage (numérotation retirée), la
     **molécule** celle écrite entre parenthèses (« Valium (diazépam) »), la **forme** une forme
     connue (comprimé, gélule, solution injectable…) ;
   - la **quantité** vient de « 2 boîtes », « Qté : 2 », « x 2 » sur la ligne ou les lignes de
     posologie qui suivent ; « 1 comprimé matin et soir » est une posologie, pas une quantité ;
     1 par défaut ;
   - en-tête : date (JJ/MM/AAAA), prescripteur (« Dr … »), patient (« Patient : … », « Mme … ») ;
   - l'OCR d'un scan perd souvent les accents (« comprim », « gølule ») : les formes sont
     comparées avec et sans lettres accentuées ;
4. la **molécule** de chaque ligne est complétée par la BDPM : à partir du nom commercial
   (« Doliprane » → paracétamol), ou du nom en DCI même abîmé (« Paractamol » → PARACÉTAMOL).

Les lignes comprises s'affichent : **il faut les vérifier**, car une ordonnance est écrite
librement. Le texte d'origine de chaque ligne apparaît au survol.

## 5. Produire les photos

### 5a. Machine : bouton « Lancer » (digiCamControl)

[acquisition/digicam.py](../acquisition/digicam.py), [acquisition/presence.py](../acquisition/presence.py).
Installation : [DIGICAMCONTROL.md](DIGICAMCONTROL.md).

1. **Référence** : chaque caméra photographie le plexiglas vide (`fond/fond_cam1.jpg`…).
2. **Prises de vue** : toutes les `INTERVALLE_CAPTURE_S`, MediScan envoie un ordre `capture`
   à chaque appareil, l'un juste après l'autre, avec le chemin du fichier à écrire. Il attend
   que les deux JPEG soient entièrement écrits (taille stable et marqueur de fin de JPEG).
3. **Présence** : chaque photo est comparée à la référence de sa caméra (image réduite et
   floutée, écart moyen des pixels). Si aucune ne dépasse `SEUIL_PRESENCE`, la paire est
   **vide** : supprimée sans analyse. Sinon, c'est un **objet** : la paire est rangée dans
   `objet_XXX/cam1.jpg` et `cam2.jpg` et part en analyse (E1, E8).
4. **Fin** : bouton « Terminer le lot », ou `CAPTURES_VIDES_FIN` paires vides de suite si ce
   réglage est activé. Le bouton « Arrêt d'urgence » interrompt le lot (il ne pourra pas être
   validé).

Si digiCamControl ne répond plus ou qu'une photo n'arrive pas, le lot s'arrête en erreur avec
une alerte : on ne continue jamais à l'aveugle.

### 5b. Prototype : onglet « Simulation »

1. Importer les photos JPEG (ou PNG) : par fichiers, ou par dossier (un sous-dossier par objet).
2. Choisir le regroupement : 1 photo = 1 objet, 2 photos par objet (comme les deux caméras),
   3, 4, ou toutes en un seul objet. On peut ensuite fusionner un objet avec le précédent ou
   le retirer.
3. **Lancer l'analyse**. Les photos sont rangées dans `objet_XXX/photo_01.jpg`… (le JPEG
   d'origine, sans recompression) et envoyées une à une au même traitement que la machine.
4. « Essayer avec les photos de démo » lance trois objets fictifs (`acquisition/photos/demo`).

La barre de progression indique l'objet en cours d'analyse ; les résultats et l'ordonnance se
mettent à jour à chaque objet.

## 6. Analyser un objet

[traitement/pipeline.py](../traitement/pipeline.py), exécuté dans le processus d'analyse.

1. **Tri** ([nettete.py](../traitement/nettete.py)) : chaque photo reçoit un score de
   **netteté** (variance du Laplacien sur les zones les plus détaillées, indépendante de la
   résolution). Une photo sous `SEUIL_NETTETE` est écartée comme floue ; deux photos presque
   identiques (empreinte dHash) sont des **doublons** : on garde la plus nette. Si toutes
   sont floues, la moins floue est gardée quand même, avec une alerte.
2. **Datamatrix** (zxing-cpp) : s'il est lu, il donne le CIP13, le lot et la péremption
   (norme GS1). C'est la source prioritaire.
3. **OCR** (PaddleOCR) : la photo droite est lue d'abord ; si elle donne peu de texte, elle est
   tournée d'un quart de tour dans chaque sens (le texte des ampoules court souvent dans la
   longueur). Le sens trouvé est gardé pour les autres photos du même objet. Si le Datamatrix
   est complet, le texte n'est lu que sur `IMAGES_OCR_SI_DATAMATRIX` (2) photos, pour le
   contrôle croisé.
4. **Extraction** ([extraction.py](../traitement/extraction.py)) : lot et péremption repérés
   par leurs mots-clés (LOT, EXP, PER…), même abîmés par l'OCR (« Lt: », « EP: ») ; dosages
   (« 500 mg »). Les dates sont mises au format MM/AAAA ; une année hors de 2010-2060 est
   refusée (« 10.00 ml » n'est pas une date).
5. **Fusion** ([fusion.py](../traitement/fusion.py)) : pour chaque champ, la valeur la plus
   fréquente entre les photos, puis la mieux notée. Désaccord entre Datamatrix et texte : le
   Datamatrix l'emporte et l'objet passe « à vérifier ».
6. **Identification** ([bdpm.py](../traitement/bdpm.py)) : par le CIP13 ; sinon par une
   recherche approchée des mots lus parmi les noms de la BDPM (rapidfuzz), départagée par le
   dosage lu puis par les mots de la forme (« libération modifiée »).
   - **Si plusieurs dosages restent possibles, le dosage reste vide** (E6).
   - **Si le dosage lu n'existe pas pour le nom trouvé, le nom n'est pas retenu** (E6) : l'objet
     reste non identifié et l'alerte cite le nom proche. Exemple réel : « énoxapare 40 mg » lu
     sur une seringue Lovenox rapprochait NOXAP, un gaz médicinal.
7. **Résultat** : `resultats/<lancement>/objets/objet_XXX.json`, avec les photos retenues, le
   délai entre la photo et le résultat (`delai_s`, E9) et un bloc **`details`** : pour chaque
   photo sa netteté, retenue ou non et pourquoi, le Datamatrix lu, le texte lu ligne par ligne
   avec sa confiance, les champs extraits ; puis la fusion, l'identification et les durées
   (E11). Ce détail s'affiche dans la page du lancement.

## 7. Comparer à l'ordonnance

[comparaison/comparateur.py](../comparaison/comparateur.py). Un objet est rattaché à une ligne :

1. par le **CIP13** s'il figure sur l'ordonnance ;
2. sinon par la **molécule** (un générique est donc conforme) ;
3. le nom commercial ne sert qu'en dernier recours, quand la molécule est inconnue des deux côtés.

Puis le **dosage** est comparé après conversion (1 g = 1000 mg), ainsi que la **forme** :
« comprimé » prescrit accepte « comprimé pelliculé », mais « solution injectable » n'accepte
pas « solution buvable ».

| Niveau | Cas | Affichage |
|---|---|---|
| **Critique** | mauvais médicament (molécule ou forme), mauvais dosage, périmé | rouge, bandeau, bip, bloque la validation ; sur la machine, arrête les prises de vue si `ARRET_AUTO_CRITIQUE` |
| **Majeur** | manquant (en fin de lot), quantité incorrecte, péremption à moins de 6 mois | orange |
| **À vérifier** | lot ou date illisible, désaccord entre lectures, non identifié, photos floues | jaune, contrôle humain demandé |
| **Conforme** | tout correspond | vert |

**En direct**, chaque objet est jugé dès son analyse et la liste de l'ordonnance se coche
(« 1 / 2 · partiel », « trouvé », « en trop »). Une ligne pas encore vue reste « en attente » :
elle ne passe en « manquant » qu'en fin de lot. Une unité en trop est signalée tout de suite.
La quantité est un nombre d'unités (boîtes, ampoules, flacons).

En simulation, un écart critique n'interrompt pas l'analyse : on va au bout pour voir tous les
résultats.

## 8. L'interface

**Lancement** (`/`, la machine) : voyants Caméras et BDPM ; dernières photos des deux caméras ;
compteurs (photos prises, paires vides, objets) ; boutons **Lancer**, **Arrêt d'urgence**,
**Terminer le lot** ; ordonnance qui se coche ; résultats objet par objet ; alertes (bandeau
rouge clignotant et bip pour un écart critique).

**Simulation** (`/simulation`, le prototype) : schéma de la chaîne de traitement avec ses
outils ; import et regroupement des photos ; ordonnance ; barre de progression ; résultats en
direct ; lien vers le détail de l'analyse.

**Rapport d'un lancement** (`/lancement/<id>`) : rapport classé par urgence ; mesures (durée,
délai d'affichage moyen et maximal, photos prises et vides) ; objets lus avec leurs photos et,
pour chacun, le **détail de l'analyse** dépliable ; ordonnance avec les objets trouvés.

- **Corriger** : pour chaque objet, le pharmacien peut modifier le nom, la molécule, le dosage,
  la forme, le lot ou la péremption, avec un commentaire. Sans modification, l'objet est marqué
  « contrôlé ». Les valeurs d'origine sont conservées dans l'historique des corrections, et le
  rapport est recalculé.
- **Valider** : refusé s'il reste un écart critique ou si le lot a été interrompu ; s'il reste
  des éléments « à vérifier », il faut cocher « J'ai contrôlé les éléments à vérifier ».

**Historique** (`/historique`) : tous les lancements, avec date, source (machine ou
simulation), patient, nombre d'objets, résultat, corrections et validation.

## 9. Ce qui est archivé (E11)

```
acquisition/photos/<lancement>/
    fond/fond_cam1.jpg, fond_cam2.jpg       (machine : plexiglas vide)
    objet_001/cam1.jpg, cam2.jpg            (machine) ou photo_01.jpg… (simulation)
resultats/<lancement>/
    lancement.json                          ordonnance, objets, alertes, rapport, corrections, validation
    objets/objet_001.json                   résultat et détail de chaque étape
```

## 10. Tests

`python -m pytest` (environ 1 min 30) :

- `test_traitement.py` : Datamatrix GS1, extraction, fusion, BDPM, nom contredit par le dosage ;
- `test_comparaison.py` : tous les niveaux d'écart, formes, quantités, direct et fin de lot ;
- `test_ordonnance_pdf.py` : lignes d'ordonnance, PDF texte, PDF scanné, OCR sans accents ;
- `test_acquisition.py` : digiCamControl contre un faux serveur (liste, capture, JPEG écrit en
  deux temps, appareil absent, serveur injoignable), détection de présence ;
- `test_bout_en_bout.py` : par l'API du site, avec le vrai OCR : ordonnance scannée, simulation
  de démo puis correction et validation, simulation par import de photos, lot complet sur la
  machine (faux digiCamControl : fond, 3 objets, prises vides, fin automatique), arrêt
  automatique sur écart critique, arrêt d'urgence.

## 11. Réglages à caler

Dans [config.py](../config.py), marqués « À CALER » ou « À CONFIRMER » :

| Réglage | Rôle | Comment le caler |
|---|---|---|
| `INTERVALLE_CAPTURE_S` | une paire de photos toutes les N s | vitesse de chute des médicaments |
| `SEUIL_PRESENCE` | écart avec le fond qui signale un objet | écarts mesurés pour des prises vides et avec objet |
| `CAPTURES_VIDES_FIN` | fin automatique du lot | choix d'équipe |
| `SEUIL_NETTETE` | seuil de flou | `outils/verifier_photos.py` sur la mire, objet immobile puis en mouvement |
| `DELAI_CIBLE_S` | délai visé (E9) | à confirmer avec l'équipe |
| `ARRET_AUTO_CRITIQUE` | arrêt des prises de vue sur écart critique | à confirmer avec l'équipe |
| `OCR_MODELE_*` | modèles OCR plus légers (vitesse) | comparer exactitude et délai avec `outils/evaluer.py` |
