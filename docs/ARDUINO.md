# Arduino de la machine

L'Arduino est relié au Mac par câble USB. Il pilote le moteur de la roue à pales, annonce
chaque objet, fait clignoter la LED de synchronisation et relaie le bouton d'arrêt physique.

Un programme de départ, à adapter au câblage réel, est dans
[arduino/mediscan/mediscan.ino](../arduino/mediscan/mediscan.ino).

## Protocole

Liaison série USB à **115 200 bauds**, un message par ligne (fin de ligne `\n`), en texte.

| Sens | Message | Signification |
|---|---|---|
| Mac → Arduino | `MARCHE` | démarrer le moteur (bouton Lancer) |
| Mac → Arduino | `ARRET` | arrêter le moteur (fin de lot, arrêt d'urgence, écart critique) |
| Mac → Arduino | `LED` | allumer la LED de synchronisation environ 300 ms |
| Arduino → Mac | `PRET` | l'Arduino a démarré |
| Arduino → Mac | `DEBUT n` | l'objet n entre dans la zone de lecture |
| Arduino → Mac | `FIN n` | l'objet n sort de la zone de lecture |
| Arduino → Mac | `FIN_LOT` | plus d'objet à passer |
| Arduino → Mac | `ARRET_URGENCE` | le bouton physique a été pressé (moteur déjà coupé) |

Le Mac trouve l'Arduino tout seul (premier port `/dev/cu.usbmodem…` ou `usbserial`). Pour
forcer un port : `MEDISCAN_ARDUINO=/dev/cu.usbmodem14101 MEDISCAN_SOURCE=srt python -m interface.app`.

## À quoi servent les messages

- **DEBUT n / FIN n** : contrôle croisé avec les QR codes des pales (le numéro annoncé doit
  correspondre à l'objet vu par la caméra) et déclenchement de la fin d'analyse d'un objet.
  Le flux vidéo étant en retard, le Mac attend `FIN n` + décalage + `MARGE_FIN_OBJET_S` avant
  de clore l'objet.
- **LED** : au début de chaque lancement, le Mac envoie `LED` et mesure le temps avant que le
  flash apparaisse à l'image. C'est le **décalage du flux**. La LED doit être visible par la
  caméra, à l'endroit décrit par `ZONE_LED` dans [config.py](../config.py) (en fractions de
  l'image : `(x, y, largeur, hauteur)`).
- **ARRET_URGENCE** : l'interface affiche l'arrêt et interrompt le lot.

## Câblage supposé par le programme de départ

| Broche | Élément |
|---|---|
| 8 | commande du moteur (relais ou driver) |
| 2 | capteur de pale (fourche optique) à l'entrée de la zone de lecture |
| 3 | bouton d'arrêt d'urgence, contact normalement fermé |
| 6 | LED de synchronisation, visible dans le champ de la caméra |

Chaque passage de pale devant le capteur signifie « l'objet précédent sort, le suivant entre » :
le programme envoie `FIN n` puis `DEBUT n+1`. La fin de lot est à définir avec le pôle conception
(capteur de fin, nombre d'objets, bac vide…).

**Sécurité** : le bouton d'arrêt physique doit couper l'alimentation du moteur
électriquement. Le programme et le logiciel ne sont qu'une sécurité supplémentaire.

## Tester sans le Mac

Moniteur série de l'IDE Arduino à 115 200 bauds, fin de ligne « Nouvelle ligne » : taper
`MARCHE`, `LED`, `ARRET`, et vérifier les messages `DEBUT n` / `FIN n` en faisant passer
une pale devant le capteur.
