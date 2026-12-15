# Installer le flux vidéo iPhone → Mac (SRT)

C'est **le premier essai à faire** avant de figer cette option : savoir quelle résolution
passe vraiment et quel est le décalage.

```
iPhone (Blackmagic Camera) ── SRT, câble USB ──> MediaMTX (Mac, port 8890)
                                                   └── RTSP local (port 8554) ──> MediScan / tester_flux.py
```

MediaMTX reçoit le flux SRT de l'iPhone et le republie en RTSP sur le Mac. OpenCV lit le
RTSP de façon fiable, alors que sa prise en charge directe du SRT dépend de sa compilation.

## 1. Réseau : iPhone relié au Mac par câble USB

1. Brancher l'iPhone au Mac en USB (le câble recharge aussi le téléphone).
2. Sur l'iPhone : **Réglages > Partage de connexion**, activer « Autoriser d'autres utilisateurs ».
   Désactiver le Wi-Fi et le Bluetooth du Mac si besoin, pour que le Mac passe bien par le câble.
3. Sur le Mac, trouver son adresse sur ce réseau (en général `172.20.10.x`) :

   ```bash
   ifconfig | grep "inet 172.20.10"
   ```

   L'adresse affichée (par exemple `172.20.10.2`) est celle à donner à l'iPhone.

Ce réseau est fermé : rien ne passe par le Wi-Fi de l'école ou de l'hôpital (E10, E12).
Solution de secours : un petit routeur Wi-Fi dédié au banc, avec des adresses IP fixes.

## 2. Récepteur sur le Mac : MediaMTX

```bash
brew install mediamtx
mediamtx
```

La configuration par défaut suffit : SRT sur le port **8890**, RTSP sur le port **8554**,
chemins de publication libres. Laisser la fenêtre ouverte : elle affiche les connexions.

La première fois, macOS demande d'autoriser les connexions entrantes : accepter.

## 3. iPhone : Blackmagic Camera

Installer **Blackmagic Camera** (gratuite, App Store), puis bloquer tous les réglages :

| Réglage | Valeur |
|---|---|
| Objectif | Principal (1x), sans macro automatique |
| Cadence | 30 images/s (60 si le flou persiste) |
| Vitesse d'obturation | 1/1000 s, bloquée |
| ISO | bloqué, aussi bas que l'éclairage le permet |
| Balance des blancs | manuelle, bloquée |
| Mise au point | manuelle, réglée sur la mire avec l'aide « peaking », puis bloquée |
| Stabilisation | désactivée |
| Orientation | verrouillée |
| Flash, lampe | éteints |

**Diffusion** (menu de diffusion en direct, plateforme personnalisée / SRT) [noms exacts des
menus à vérifier dans l'application] :

- serveur : `srt://172.20.10.2:8890` (l'adresse du Mac trouvée au § 1) ;
- identifiant de flux (*stream ID*) : `publish:mediscan` ;
- résolution : la plus haute proposée ; débit élevé ;
- latence SRT : la plus basse qui ne provoque pas de coupure (quelques centaines de ms).

Démarrer la diffusion : MediaMTX doit afficher une ligne du type
`[SRT] [conn …] is publishing to path 'mediscan'`.

## 4. Tester le flux

```bash
python outils/tester_flux.py --duree 60 --champ-mm 120
```

Le script affiche en continu la résolution, la cadence et les coupures, puis un résumé :

- **résolution reçue** : si elle est en 4K (3840 px de large) avec 120 mm de champ, on a
  environ 32 px/mm ; si elle est limitée à 1080p (1920 px), il faut réduire le champ à environ
  90 mm pour rester au-dessus de 20 px/mm (E2) ;
- **cadence** : 30 images/s attendues ;
- **coupures** : 0 attendu (E10).

Une image du flux est enregistrée dans `outils/sortie/capture_flux.jpg` : elle sert à vérifier
le cadrage et à repérer la position de la LED (`ZONE_LED`).

Avec la mire de calibration posée sur la plaque (`python outils/mire.py`, imprimée à 100 %) :

```bash
python outils/tester_flux.py --mire
```

affiche la netteté et le nombre de Datamatrix lus sur les 4 de la mire.

Avec l'Arduino branché :

```bash
python outils/tester_flux.py --arduino
```

mesure 5 fois le **décalage du flux** grâce à la LED.

## 5. Lancer MediScan sur le vrai banc

```bash
MEDISCAN_SOURCE=srt python -m interface.app
```

Si le flux n'est pas à l'adresse par défaut (`rtsp://127.0.0.1:8554/mediscan`) :

```bash
MEDISCAN_SOURCE=srt MEDISCAN_FLUX="rtsp://127.0.0.1:8554/autre" python -m interface.app
```

## En cas de problème

| Symptôme | Piste |
|---|---|
| `tester_flux.py` : aucune image en 20 s | MediaMTX lancé ? diffusion démarrée sur l'iPhone ? même adresse IP ? `publish:mediscan` bien saisi ? |
| MediaMTX ne voit aucune connexion | pare-feu du Mac (Réglages > Réseau > Coupe-feu), adresse IP du Mac changée (la revérifier au § 1) |
| Coupures fréquentes | augmenter la latence SRT dans Blackmagic Camera, baisser le débit, vérifier le câble |
| Image floue en mouvement | vitesse d'obturation plus rapide (et plus de lumière), ou 60 images/s, ou roue plus lente |
| Reflets sur l'étiquette | LED en biais et diffusées, jamais dans l'axe de l'objectif ; filtre polarisant |
| Texte vu en miroir à travers la plaque | capot sombre au-dessus de la zone de lecture |
| L'iPhone chauffe | rester branché, limiter la durée des séances |

Essai possible sans MediaMTX (si OpenCV a été compilé avec SRT) :
`python outils/tester_flux.py --url "srt://0.0.0.0:8890?mode=listener"`, en configurant l'iPhone
vers le port 8890 du Mac sans identifiant de flux.
