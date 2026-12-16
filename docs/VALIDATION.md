# Validation de la partie imagerie

Exigences E1 à E13 : voir le [cahier des charges](CAHIER_DES_CHARGES_IMAGERIE.md).

## Essais, dans l'ordre

1. **Prototype, photos du téléphone** (onglet Simulation) : photographier chaque médicament
   sur ses deux faces, à travers un plexiglas si possible, et importer les photos (2 par objet).
   Objectif : mesurer E3 à E7 avant d'avoir les caméras, et repérer ce qui gêne la lecture
   (reflets, flou, texte trop petit). Premiers constats (essais du 15/12) : reflets sur le
   plexiglas et les blisters, objets trop petits dans le champ pour lire un Datamatrix.
2. **Ordonnances** : importer des PDF texte et des scans ; vérifier que chaque ligne est bien
   comprise (nom, dosage, forme, quantité) ; corriger les formats mal compris dans
   `comparaison/ordonnance_pdf.py`.
3. **Caméras et digiCamControl** ([DIGICAMCONTROL.md](DIGICAMCONTROL.md)) : voyant vert,
   `outils/verifier_photos.py --digicam --champ-mm <largeur>` sur la mire : résolution sur
   l'objet (E2 ≥ 20 px/mm), netteté, 4 Datamatrix lus.
4. **Prises de vue en chute** : régler la vitesse d'obturation, l'éclairage,
   `INTERVALLE_CAPTURE_S` et `SEUIL_PRESENCE` ; vérifier qu'aucun objet n'est manqué ni
   compté deux fois (E8).
5. **Délai** (E9) : lire le délai de chaque objet (« résultat en … s ») dans le rapport.
6. **Essai complet avec une ordonnance**, y compris des ordonnances piégées (mauvais dosage,
   mauvaise forme, médicament absent, périmé, en trop) pour E7.

## Jeu de test

Au moins **10 références** (boîtes, plaquettes, flacons, ampoules, seringues), **5 passages**
chacune. Pour chaque objet, noter à la main le nom, la molécule si possible, le dosage, le lot
et la date.

La vérité terrain se remplit dans un CSV (séparateur `;`), une ligne par objet passé, avec
l'identifiant du lancement (nom du dossier dans `resultats/`) et le numéro de l'objet :

```
lancement;objet;nom;substance;dosage;lot;peremption
2026-12-15_151000;1;Actisoufre;;4 mg/50 mg par 10 ml;PA170;11/2026
```

Exemple : [exemples/verite_terrain_exemple.csv](../exemples/verite_terrain_exemple.csv).

## Mesures

```bash
python outils/evaluer.py verite_terrain.csv
```

| Mesure | Exigence | Source |
|---|---|---|
| Lots exacts / objets | E3 ≥ 95 % | lot lu comparé à la vérité terrain |
| Dates exactes / objets | E4 ≥ 95 % | péremption MM/AAAA |
| Médicament et dosage corrects | E5 ≥ 98 % | molécule (ou nom) et dosage |
| Erreurs silencieuses | E6 = 0 | valeur fausse sur un objet au statut « lu » |
| Part d'objets « à vérifier » | à suivre | statut ≠ « lu » |
| Délai d'affichage | E9 ≤ 3 s | `delai_s` de chaque objet : moyenne, maximum, part sous la cible |
| Photos au bon objet | E8 = 100 % | vérification visuelle des photos archivées, compteurs de prises vides |

À noter aussi à la main : la **casse** (objets abîmés), et pour E7 la détection de chaque
erreur volontaire des ordonnances de test.

Pour E8 et E11, ouvrir le rapport de quelques lancements : les vignettes de chaque objet et
le « détail de l'analyse » montrent exactement les photos et le texte qui ont servi.

## Risques et parades

| Risque | Parade |
|---|---|
| Reflets sur le plexiglas et les emballages | éclairage diffus, angle des caméras, filtre polarisant |
| Objet trop petit dans la photo (Datamatrix illisible) | caméras plus proches ou objectif plus long, contrôle E2 avec la mire |
| Objet flou en chute | vitesse d'obturation rapide (1/1000 s ou plus), éclairage puissant |
| Deux objets dans la même prise | distribution un par un (conception mécanique) ; sinon découpage à prévoir |
| digiCamControl ou un appareil qui décroche | voyant, arrêt du lot en erreur avec alerte, jamais d'analyse à l'aveugle |
| Ordonnance PDF mal comprise | lignes affichées pour vérification, format JSON possible |
| Analyse trop lente (E9) | modèles OCR légers, carte graphique, OCR réduit quand le Datamatrix est lu |
