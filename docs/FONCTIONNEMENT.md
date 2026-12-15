# Comment fonctionne MediScan

Ce document explique le logiciel de bout en bout : ce qui tourne sur le Mac, ce qui se
passe pendant un lancement, et comment chaque exigence du cahier des charges (E1 à E12)
est prise en charge.

## 1. Vue d'ensemble

```
             réseau local (câble USB, partage de connexion)
iPhone ───────────── SRT ─────────────> MediaMTX ── RTSP local ──> fil de CAPTURE
Blackmagic Camera                        (Mac)                      │ une image = un « cadre »
                                                                     v
Arduino <──── USB ────> fil d'ÉCOUTE ARDUINO                    fil de TRI (Rattacheur)
 MARCHE / ARRET / LED     DEBUT n, FIN n,                          │ QR de pale -> objet
 DEBUT n / FIN n          FIN_LOT, ARRET_URGENCE ──────────────────>│ netteté, case du tour, Datamatrix
                                                                    │ objet terminé
                                                                    v
                                                               fil d'ANALYSE ──> PROCESSUS D'ANALYSE
                                                                    │  archive les images   (BDPM + PaddleOCR)
                                                                    │  <── résultat JSON ──
                                                                    v
                                                               comparaison à l'ordonnance (en direct)
                                                                    v
                                                               interface web (rafraîchie 2 fois par seconde)
```

Plusieurs tâches tournent en parallèle, pour que l'analyse d'un objet ne ralentisse jamais
la réception des images du suivant :

| Tâche | Où | Rôle |
|---|---|---|
| Capture | `acquisition/flux.py` | lit le flux vidéo en continu, signale les coupures, se reconnecte |
| Écoute Arduino | `interface/lancements.py` | reçoit DEBUT / FIN / FIN_LOT / ARRET_URGENCE à tout moment |
| Tri | `traitement/direct.py` | rattache chaque image à son objet, garde les plus nettes |
| Analyse | `interface/lancements.py` | archive les images, envoie l'objet au processus d'analyse, compare |
| Processus d'analyse | `traitement/travailleur.py` | OCR, fusion, BDPM : un processus à part, car l'OCR occupe le processeur |
| Interface | `interface/app.py` | pages web, API, aperçu vidéo |

## 2. Au démarrage de l'application

`python -m interface.app` (ou `MEDISCAN_SOURCE=srt python -m interface.app` sur le vrai banc) :

1. **Flux vidéo** ouvert tout de suite : l'aperçu s'affiche avant même le lancement, pour
   régler la netteté. Le voyant « Flux vidéo » montre la résolution et la cadence reçues.
2. **Arduino** recherché sur les ports USB (`/dev/cu.usbmodem…`), avec reconnexion automatique
   si le câble est débranché. Le bouton d'arrêt physique est donc écouté en permanence.
3. **BDPM** chargée en mémoire (environ 15 000 spécialités), et **processus d'analyse** démarré :
   il charge à son tour la BDPM et PaddleOCR (quelques secondes). Le voyant « BDPM » passe au vert
   quand tout est prêt.

En simulation (`SOURCE = "simulation"`, par défaut), le flux et l'Arduino sont remplacés par
le banc virtuel (§ 9) : tout le reste du code est identique.

## 3. Un lancement, pas à pas

1. **Import de l'ordonnance** (JSON ou CSV). Si une ligne ne donne que le nom commercial
   (« Valium »), la molécule est retrouvée dans la BDPM, car la comparaison se fait sur la molécule.
2. **Lancer** :
   1. *Mesure du décalage du flux* : le Mac envoie `LED` à l'Arduino et note l'heure ; il
      surveille la zone de la LED dans l'image (`ZONE_LED`) et note l'heure d'arrivée du flash.
      L'écart est le décalage du flux (environ 1 s en SRT). Si le flash n'est pas vu, la valeur
      par défaut `DECALAGE_DEFAUT_S` est prise et une alerte jaune le signale.
   2. *Tri* : le Rattacheur s'abonne au flux (§ 4 et § 5).
   3. *Marche* : le Mac envoie `MARCHE`. La roue tourne, les objets passent un par un.
3. **Pendant le lancement**, pour chaque objet :
   - l'Arduino envoie `DEBUT n` quand l'objet entre dans la zone de lecture, `FIN n` quand il sort ;
   - les images de l'objet sont triées au fil de l'eau ;
   - l'objet est **terminé** quand la pale suivante apparaît à l'image, ou à l'heure de
     `FIN n` + décalage + marge (`MARGE_FIN_OBJET_S`), selon ce qui arrive en premier ;
   - il part en **analyse** pendant que l'objet suivant roule ;
   - son résultat s'affiche, il est **comparé à l'ordonnance**, qui se coche ;
   - en cas d'**écart critique** : bandeau rouge, bip sonore et, si `ARRET_AUTO_CRITIQUE`
     (à confirmer), ordre `ARRET` à la machine.
4. **Fin du lot** : message `FIN_LOT` de l'Arduino, ou bouton « Terminer le lot ». Le Mac
   attend les dernières images (décalage + marge), envoie `ARRET`, termine l'analyse des
   objets en attente, puis établit le **rapport final** : les lignes de l'ordonnance non
   trouvées passent en « manquant ».
5. **Arrêt d'urgence** (bouton de l'interface ou bouton physique) : `ARRET` immédiat, le lot
   est marqué « interrompu ». Les objets déjà lus sont analysés et gardés, mais un lot
   interrompu ne peut pas être validé.
6. **Rapport, corrections et validation** : voir § 8.

## 4. Rattacher chaque image au bon objet (E8)

Le flux arrive avec environ une seconde de retard, et ce retard varie : l'heure d'arrivée
d'une image ne suffit pas pour savoir à quel objet elle appartient. Chaque pale de la roue
porte donc un **QR code « PALE-07 »**, visible dans le champ à côté de l'objet qu'elle pousse.

Pour chaque image ([traitement/direct.py](../traitement/direct.py)) :

- le QR est cherché sur une image réduite (rapide) ;
- **aucun QR lisible** : l'image est écartée (pale cachée, image floue, entre deux objets) ;
- **deux pales différentes visibles** : l'image est écartée, car elle est ambiguë ;
- **même pale que l'objet en cours** : l'image est ajoutée à cet objet ;
- **nouvelle pale** : il faut la lire sur `CADRES_CONFIRMATION_PALE` (3) images de suite
  avant de commencer un nouvel objet. Une lecture isolée (reflet, transition) ne crée pas
  d'objet fantôme.

On préfère perdre une image que l'attribuer au mauvais objet : sur la trentaine d'images
par tour, 6 à 8 suffisent.

**Contrôle croisé avec l'Arduino** : chaque objet retient le numéro du dernier `DEBUT n`
arrivé avant lui (heure du message + décalage). Si ce numéro diffère du numéro de l'objet
vu par la caméra, l'objet passe « à vérifier ». En fin de lot, les nombres d'objets vus par
la caméra et annoncés par l'Arduino sont comparés.

## 5. Choisir les images : toute la surface, et nettes (E1, E2)

Le tour de l'objet (`DUREE_TOUR_S`) est découpé en `IMAGES_RETENUES` (8) **cases**. Chaque
image tombe dans une case selon le temps écoulé depuis le début de l'objet. Dans chaque case,
on garde l'image la plus **nette** (variance du Laplacien, avec le QR et la LED masqués pour
ne mesurer que l'objet). Les images retenues sont ainsi réparties sur toute la circonférence.
Sous `SEUIL_NETTETE`, une image n'est jamais retenue. À la fin, les doublons (objet qui n'a pas
tourné) sont retirés grâce à une empreinte d'image (dHash).

Quand une case reçoit une meilleure image, le **Datamatrix** est cherché tout de suite sur
une version réduite de l'image. S'il n'est pas trouvé ainsi, le processus d'analyse réessaie
en pleine résolution.

Si le tri prend du retard (plus de `TRI_FILE_MAX` images en attente), les nouvelles images
sont sautées et comptées : jamais mal attribuées.

## 6. Analyser un objet (processus d'analyse)

Les images retenues sont d'abord **archivées** dans `acquisition/photos/<lancement>/objet_XXX/`
(E11), puis le processus d'analyse ([traitement/travailleur.py](../traitement/travailleur.py),
[traitement/pipeline.py](../traitement/pipeline.py)) enchaîne :

1. **Datamatrix** (zxing-cpp) : s'il est lu, il donne le CIP13, le lot et la péremption (norme GS1).
   C'est la source prioritaire.
2. **Texte** (PaddleOCR). L'image droite est lue d'abord ; si elle donne peu de texte, l'image
   est tournée d'un quart de tour dans chaque sens (le texte des ampoules court souvent dans la
   longueur). Le sens trouvé est gardé pour les images suivantes du même objet. Si le Datamatrix
   est complet, le texte n'est lu que sur `IMAGES_OCR_SI_DATAMATRIX` (2) images, pour le contrôle
   croisé : c'est un gain de temps important.
3. **Extraction** : lot et péremption repérés par leurs mots-clés (LOT, EXP, PER…), même abîmés
   par l'OCR (« Lt: », « EP: »). Les dates sont mises au format MM/AAAA ; une année hors de
   2010-2060 est refusée (« 10.00 ml » n'est pas une date).
4. **Fusion** : pour chaque champ, la valeur la plus fréquente, puis la mieux notée. Désaccord
   entre Datamatrix et texte : le Datamatrix l'emporte et l'objet passe « à vérifier ».
5. **Identification** dans la BDPM : par le CIP13 ; sinon par une recherche approchée sur les
   mots lus (rapidfuzz), départagée par le dosage lu, puis par les mots de la forme
   (« libération modifiée »). La molécule vient du fichier de composition, la forme du fichier
   des spécialités. **Si plusieurs dosages restent possibles, le dosage reste vide** (E6).
   **Si le dosage lu n'existe pas pour le nom trouvé, le nom n'est pas retenu** (E5) :
   l'objet reste non identifié et l'alerte cite le nom proche. Exemple réel : « énoxapare
   40 mg » lu sur une seringue Lovenox rapprochait NOXAP, un gaz médicinal.
6. **Résultat** : `resultats/<lancement>/objets/objet_XXX.json`, avec les images retenues, le
   numéro de pale, le numéro Arduino et le délai d'affichage (`delai_s`, E9).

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
| **Critique** | mauvais médicament (molécule ou forme), mauvais dosage, périmé | rouge, bandeau, bip, arrêt de la machine (à confirmer), bloque la validation |
| **Majeur** | manquant (en fin de lot), quantité incorrecte, péremption à moins de 6 mois | orange |
| **À vérifier** | lot ou date illisible, désaccord entre lectures, non identifié, flux coupé pendant le passage, écart avec l'Arduino | jaune, contrôle humain demandé |
| **Conforme** | tout correspond | vert |

**En direct**, chaque objet est jugé dès son analyse et la liste de l'ordonnance se coche
(« 1 / 2 · partiel », « trouvé », « en trop »). Une ligne pas encore vue reste « en attente » :
elle ne passe en « manquant » qu'en fin de lot. Une unité en trop est signalée tout de suite.
La quantité est un nombre d'unités (ampoules, flacons).

## 8. L'interface

**Page de lancement** (`/`) :

- voyants : flux vidéo (résolution, cadence), Arduino, BDPM ;
- image en direct (MJPEG, `/flux.mjpg`), numéro de l'objet en cours, décalage mesuré ;
- boutons **Lancer**, **Arrêt d'urgence**, puis **Terminer le lot** pendant la lecture ;
- ordonnance qui se coche au fil des objets ;
- résultats objet par objet (le plus récent en haut), avec leur niveau et leur délai ;
- alertes : bandeau rouge clignotant et bip pour un écart critique, bandeau orange si le flux
  est coupé (E10).

**Rapport d'un lancement** (`/lancement/<id>`) : rapport classé par urgence, mesures du
lancement (durée, décalage, délai moyen et maximal, coupures, images écartées, contrôle croisé),
objets lus avec leurs images, ordonnance avec les objets trouvés.

- **Corriger** : pour chaque objet, le pharmacien peut modifier le nom, la molécule, le dosage,
  la forme, le lot ou la péremption, avec un commentaire. Sans modification, l'objet est marqué
  « contrôlé ». Les valeurs d'origine sont conservées dans l'historique des corrections, et le
  rapport est recalculé.
- **Valider** : refusé s'il reste un écart critique ou si le lot a été interrompu ; s'il reste
  des éléments « à vérifier », il faut cocher « J'ai contrôlé les éléments à vérifier ».

**Historique** (`/historique`) : tous les lancements, avec date, patient, nombre d'objets,
résultat, nombre de corrections et validation.

## 9. Le banc simulé

[acquisition/simulation.py](../acquisition/simulation.py) permet de travailler sans matériel :

- l'**Arduino simulé** répond à `MARCHE` en faisant « passer » les objets de
  `DOSSIER_SIMULATION` (un dossier `objet_XXX` par objet), avec `DEBUT n` / `FIN n` / `FIN_LOT` ;
- le **flux simulé** montre les photos de l'objet en cours avec un retard de `SIM_DECALAGE_S`,
  le QR code de sa pale à gauche, et la LED en haut à gauche quand `LED` est demandé.

Le rattachement, la mesure du décalage, l'analyse et la comparaison sont donc testés avec le
même code que sur le vrai banc.

## Délai E9

E9 demande le résultat d'un objet au plus 3 s (à confirmer) après sa sortie de la zone de
lecture. Mesure actuelle sur le Mac de développement, avec les modèles PaddleOCR « medium » :
**2 à 3 s par image lue**. Avec un Datamatrix complet (2 images lues), un objet prend environ
5 s. Sans Datamatrix, il faut lire les 6 à 8 images. Comme un objet passe en 1 à 2 s, les
résultats s'accumulent : **E9 n'est pas tenu pour l'instant**. Le délai de chaque objet est
mesuré et affiché (`delai_s`) pour suivre les progrès.

Pistes, par ordre de priorité :

1. **Modèles OCR légers** : `MEDISCAN_OCR_DET=PP-OCRv5_mobile_det MEDISCAN_OCR_REC=latin_PP-OCRv5_mobile_rec`
   (plusieurs fois plus rapides, à télécharger une fois). Vérifier que la précision suffit (E3 à E5).
2. **Moins d'images lues** : arrêter l'OCR dès que nom, lot et péremption sont confirmés par
   deux images.
3. **OCR d'Apple** (framework Vision, via la bibliothèque `ocrmac`) : très rapide sur M1 grâce
   au processeur neuronal. Il remplacerait PaddleOCR, ce qui est à discuter en équipe.
4. **Ralentir la roue** : une cadence plus lente laisse plus de temps à l'analyse.

## 10. Exigences du cahier des charges

| Réf. | Exigence | Prise en charge | État |
|---|---|---|---|
| E1 | Toute la surface | 8 cases réparties sur le tour, une image retenue par case | à mesurer sur le banc |
| E2 | ≥ 20 px/mm | mesuré avec `tester_flux.py --champ-mm` et la règle de la mire | à mesurer |
| E3 | Lot ≥ 95 % | Datamatrix prioritaire, motifs LOT tolérants, vote | à mesurer (`evaluer.py`) |
| E4 | Péremption ≥ 95 % | idem, dates normalisées MM/AAAA, années plausibles | à mesurer |
| E5 | Médicament ≥ 98 % | CIP13, sinon recherche approchée nom + dosage + forme | à mesurer |
| E6 | Ne jamais inventer | champ vide si illisible ou ambigu, « à vérifier » | fait, mesuré par `evaluer.py` (erreurs silencieuses) |
| E7 | Écarts graves détectés | molécule, dosage, forme, péremption ; alerte + arrêt | fait, à valider avec des ordonnances piégées |
| E8 | Images au bon objet | QR des pales, confirmation sur 3 images, images ambiguës écartées, contrôle croisé Arduino | fait, à mesurer |
| E9 | Résultat ≤ 3 s | processus d'analyse séparé, délai mesuré par objet | **non tenu** avec l'OCR actuel (voir ci-dessus) |
| E10 | Flux stable | capture dans son fil, reconnexion, coupures comptées, alerte, objets touchés « à vérifier » | fait, à mesurer |
| E11 | Traçabilité | images retenues archivées, JSON par objet, corrections historisées | fait |
| E12 | Confidentialité | flux en réseau local, tout le traitement sur le Mac, rien sur Internet | fait (la BDPM se télécharge une fois) |

## 11. Réglages à caler sur le banc

Tous dans [config.py](../config.py) :

| Réglage | Rôle | Comment le caler |
|---|---|---|
| `FLUX_URL` | adresse du flux sur le Mac | docs/INSTALLATION_SRT.md |
| `NB_PALES` | nombre de pales numérotées | compter les pales de la roue |
| `DUREE_TOUR_S` | durée d'un tour d'objet | filmer un objet marqué, ou calculer depuis la vitesse du moteur |
| `ZONE_LED` | position de la LED dans l'image | capture de `tester_flux.py`, en fractions de la largeur et de la hauteur |
| `SEUIL_LED` | hausse de luminosité du flash | `tester_flux.py --arduino` |
| `SEUIL_NETTETE` | seuil de flou | scores affichés par `tester_flux.py --mire`, objet immobile puis en mouvement |
| `MARGE_FIN_OBJET_S` | attente après FIN n + décalage | si les dernières images d'un objet manquent, l'augmenter |
| `DELAI_CIBLE_S` | cible E9 | à confirmer en équipe |
| `ARRET_AUTO_CRITIQUE` | arrêt de la machine sur écart critique | à confirmer en équipe |
