# Validation de la partie imagerie

## Essais, dans l'ordre

1. **Flux SRT iPhone → Mac** : résolution réelle, cadence, coupures et décalage
   ([INSTALLATION_SRT.md](INSTALLATION_SRT.md), `outils/tester_flux.py`).
2. **Ampoules roulées à la main** au-dessus de l'iPhone : régler la distance, l'éclairage et
   les paramètres de Blackmagic Camera. Vérifier sur la mire : texte de 1 mm lisible,
   4 Datamatrix lus (`tester_flux.py --mire`).
3. **Délai d'analyse par objet** (E9) : lancer MediScan, faire passer quelques objets et lire
   le délai de chaque objet sur la page de résultats (« résultat en … s ») ou dans le rapport.
4. **Intégration avec la roue à pales numérotées et l'Arduino** : QR collés sur les pales
   (`outils/generer_qr_pales.py`), décalage mesuré avec la LED, contrôle croisé
   caméra / Arduino sans écart.
5. **Essai complet avec une ordonnance**, y compris des ordonnances piégées (mauvais dosage,
   mauvaise forme, médicament absent, périmé) pour E7.

## Jeu de test

Au moins **10 références** d'ampoules et de flacons, **5 passages** chacune. Pour chaque
objet, noter à la main le nom, la molécule si possible, le dosage, le lot et la date.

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
| Coupures du flux | E10 = 0 | coupures comptées pendant chaque lancement |
| Images au bon objet | E8 = 100 % | contrôle croisé caméra / Arduino (et vérification visuelle des images archivées) |
| Décalage SRT | à mesurer | valeur mesurée par la LED à chaque lancement |

À noter aussi à la main : la **casse** (objets abîmés), et pour E7 la détection de chaque
erreur volontaire des ordonnances de test.

Pour E8, ouvrir le rapport de quelques lancements et vérifier que les vignettes de chaque
objet montrent bien le même objet : les images archivées dans
`acquisition/photos/<lancement>/objet_XXX/` sont exactement celles qui ont servi à l'analyse.

## Risques et parades

| Risque | Parade |
|---|---|
| Flux SRT coupé ou dégradé | réseau local par câble USB, alerte dans l'interface, reconnexion automatique, objets touchés « à vérifier » |
| Résolution limitée au 1080p | champ réduit à environ 90 mm |
| Décalage du flux | rattachement par les QR des pales, décalage mesuré par la LED à chaque lancement |
| iPhone qui chauffe ou se décharge | alimentation permanente, séances limitées |
| Récepteur SRT plus technique | procédure écrite et testée tôt ([INSTALLATION_SRT.md](INSTALLATION_SRT.md)) |
| Analyse trop lente (E9) | modèles OCR légers, Datamatrix, OCR d'Apple (voir [FONCTIONNEMENT.md](FONCTIONNEMENT.md#délai-e9)) |
