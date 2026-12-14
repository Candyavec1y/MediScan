# Thème MediScan

Toutes les valeurs ci-dessous sont des variables CSS définies dans
[interface/static/css/theme.css](interface/static/css/theme.css). Pour changer le style, on modifie ce
fichier, sans toucher au reste du CSS. Ce sont des choix provisoires, à revoir en équipe.

## Polices

| Usage | Police | Pourquoi | Repli hors ligne |
|---|---|---|---|
| Titres | **Space Grotesk** (500–700) | géométrique, technique, lisible en grand | Segoe UI, system-ui |
| Corps | **Inter** (400–600) | très lisible à l'écran, chiffres nets | Segoe UI, system-ui |
| Codes (CIP13, lot, dates) | **JetBrains Mono** | les caractères proches (0/O, 1/l) se distinguent | Consolas, monospace |

Les polices viennent de Google Fonts. Sans connexion, le navigateur utilise la police de repli.

## Palette

### Base

| Rôle | Variable | Couleur |
|---|---|---|
| Texte principal, en-tête | `--encre` | `#14213D` bleu nuit |
| Texte secondaire | `--texte-doux` | `#5B6B7F` |
| Fond de page | `--fond` | `#F4F6F8` |
| Cartes | `--surface` | `#FFFFFF` |
| Bordures | `--bordure` | `#DDE3EA` |
| Action principale (Lancer) | `--primaire` | `#0F7C78` sarcelle |
| Survol de l'action principale | `--primaire-fonce` | `#0B5F5C` |
| Fond d'accent | `--primaire-clair` | `#E3F2F1` |

### Niveaux d'urgence

Chaque niveau a une couleur forte (bordure, pastille) et un fond clair (carte). Le texte reste
toujours en `--encre` : le jaune n'est jamais utilisé pour écrire.

| Niveau | Couleur forte | Fond | Affichage |
|---|---|---|---|
| Critique | `--critique` `#C8323C` | `#FDECEE` | en tête de liste, bloque la validation |
| Majeur | `--majeur` `#E07B1F` | `#FFF2E5` | |
| À vérifier | `--a-verifier` `#D9A800` | `#FFF8DB` | contrôle humain demandé |
| Conforme | `--conforme` `#2E8B57` | `#E8F5EE` | |

Le niveau est toujours écrit en toutes lettres à côté de la couleur (pastille « Critique », « Majeur »…),
pour rester lisible par les personnes qui distinguent mal les couleurs.

## Formes

- Rayon des cartes : `--rayon` 12 px ; boutons et champs : `--rayon-petit` 6 px
- Ombre légère : `--ombre`
- Bouton **Lancer** : rond, sarcelle. Bouton **Arrêt d'urgence** : rond, rouge cerclé de jaune,
  comme un arrêt d'urgence physique.

## Animation

Pendant l'acquisition, des gélules et des comprimés aux couleurs de la palette tombent en
arrière-plan ([interface/static/js/lancement.js](interface/static/js/lancement.js)). L'animation est désactivée quand le système
demande de réduire les animations (`prefers-reduced-motion`).
