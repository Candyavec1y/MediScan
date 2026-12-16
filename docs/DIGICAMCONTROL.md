# Brancher les deux caméras avec digiCamControl

Le code est prêt (`acquisition/digicam.py`) mais n'a pas encore été essayé avec de vrais
appareils : il est testé contre un faux digiCamControl (`tests/faux_digicam.py`). Ce guide
sert au premier branchement.

## 1. Principe

```
Appareil photo 1 ──USB──┐                                   ┌── MediScan (Python)
                        ├── digiCamControl (PC Windows) ◄───┤   commandes HTTP, port 5513
Appareil photo 2 ──USB──┘    enregistre les JPEG ──────────►┘   lit les JPEG sur le disque
```

digiCamControl est un logiciel libre pour Windows qui pilote des reflex et hybrides
(Canon, Nikon, Sony…) en USB. Il contient un petit serveur web : MediScan lui envoie des
ordres sous la forme

```
http://127.0.0.1:5513/?slc=capture&param1=C:\mediscan\lot\capture_0001_cam1.jpg&param2=&camera=<numéro de série>
```

Commandes utilisées (documentation : https://digicamcontrol.com/doc/userguide/singlecmd) :

| Commande | Rôle dans MediScan |
|---|---|
| `list cameras` | voyant « Caméras » : appareils branchés (toutes les 3 s) |
| `capture <chemin>` + `camera=<série>` | une photo avec cet appareil, enregistrée à ce chemin |

## 2. Installation (une fois)

1. Installer digiCamControl sur le PC Windows : https://digicamcontrol.com/download.
2. Brancher les deux appareils en USB, les allumer, mode **M** (manuel), et vérifier qu'ils
   apparaissent dans digiCamControl.
3. Dans digiCamControl : **File > Settings > Webserver** : cocher « Use web server », port
   **5513**, puis redémarrer digiCamControl.
   Vérification dans un navigateur du PC : http://127.0.0.1:5513/?slc=list&param1=cameras&param2=
   doit afficher les numéros de série des deux appareils.
4. Pour chaque appareil, dans digiCamControl :
   - format **JPEG seul** (pas de RAW : MediScan attend un fichier `.jpg`) ;
   - transfert **« Save to PC only »** (la photo arrive directement sur le disque) ;
   - mise au point **manuelle**, réglée une fois sur la mire posée sur le plexiglas ;
   - vitesse rapide (1/1000 s ou plus) pour figer l'objet qui glisse ; ISO et ouverture
     fixes, balance des blancs fixe (pas d'automatisme qui change d'une photo à l'autre).
5. Installer MediScan sur le **même PC** (voir README) : c'est le plus simple, les chemins
   des photos sont alors les mêmes pour les deux logiciels.

## 3. Réglages de MediScan

Par variables d'environnement (ou dans `config.py`) :

| Variable | Rôle | Exemple |
|---|---|---|
| `MEDISCAN_DIGICAM` | adresse du serveur digiCamControl | `http://127.0.0.1:5513` |
| `MEDISCAN_CAMERAS` | numéros de série dans l'ordre face 1, face 2 (vide : ordre de digiCamControl) | `3071234,3075678` |
| `MEDISCAN_CAPTURES` | dossier où arrivent les photos, vu par MediScan | `C:\mediscan\captures` |
| `MEDISCAN_CAPTURES_DISTANT` | le même dossier vu par digiCamControl, s'il est sur un autre PC | `D:\mediscan\captures` |

Si digiCamControl tourne sur un autre PC que MediScan, le dossier des captures doit être
partagé en réseau entre les deux, et `MEDISCAN_DIGICAM` doit donner l'adresse IP du PC
Windows (pare-feu : autoriser le port 5513).

Dans `config.py`, à caler sur la machine :

| Réglage | Rôle |
|---|---|
| `INTERVALLE_CAPTURE_S` | une paire de photos toutes les N secondes (selon la vitesse de chute) |
| `SEUIL_PRESENCE` | écart avec le plexiglas vide au-delà duquel une photo contient un objet |
| `CAPTURES_VIDES_FIN` | fin automatique du lot après N paires vides de suite (0 : bouton « Terminer le lot ») |
| `DIGICAM_DELAI_PHOTO_S` | délai maximal d'arrivée d'une photo sur le disque |

## 4. Premier essai

1. Lancer digiCamControl (serveur web actif), puis MediScan : `python -m interface.app`.
2. Page **Lancement** : le voyant « Caméras » doit être vert avec 2 appareils.
3. Poser la mire (`python outils/mire.py`, imprimée à 100 %) sur le plexiglas et lancer
   `python outils/verifier_photos.py --digicam --champ-mm <largeur photographiée en mm>` :
   les deux photos arrivent dans `outils/sortie/`, avec la résolution en px/mm (objectif
   ≥ 20), la netteté et le nombre de Datamatrix lus (4 attendus).
4. Lancer un lot : **Lancer** photographie d'abord le plexiglas vide (référence), puis une
   paire toutes les `INTERVALLE_CAPTURE_S`. Faire glisser un médicament : il apparaît comme
   objet 1. **Terminer le lot** quand le sac est vide.

## 5. Si ça ne marche pas

| Symptôme | Piste |
|---|---|
| Voyant rouge « digiCamControl injoignable » | serveur web non activé, digiCamControl fermé, mauvaise adresse ou pare-feu |
| « appareil(s) absent(s) » | numéro de série de `MEDISCAN_CAMERAS` faux : comparer avec `list cameras` |
| « photo jamais arrivée » | format RAW au lieu de JPEG, transfert « Save to camera only », dossier non partagé |
| Toutes les prises sont « vides » | `SEUIL_PRESENCE` trop haut, ou fond pris avec un objet devant |
| Prises vides comptées comme objets | lumière qui change (fenêtre), `SEUIL_PRESENCE` trop bas |
| Les deux photos d'un objet ne montrent pas le même instant | les ordres partent l'un après l'autre : vérifier l'écart ; sinon passer par la commande `do CaptureAll` de digiCamControl |
