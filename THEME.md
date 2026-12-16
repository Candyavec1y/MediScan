# Thème MediScan

Toutes les valeurs ci-dessous sont des variables CSS définies dans
[interface/static/css/theme.css](interface/static/css/theme.css). Pour changer le style, on modifie ce
fichier, sans toucher au reste du CSS. Ce sont des choix provisoires, à revoir en équipe.

## Identité

Le thème reprend la présentation « Projet Mediscan » (Imagine & Make 2026, groupe 3) :
fond beige, bleu-violet électrique, bleu nuit, logo en croix avec flèche, astérisque bleu
et flèche beige en décor.

## Polices

| Usage | Police | Pourquoi | Repli hors ligne |
|---|---|---|---|
| Titres, logo | **Sora** (600–800) | géométrique et épaisse, proche du titre de la présentation | Segoe UI, system-ui |
| Corps | **Urbanist** (400–700) | géométrique et légère, proche des noms de l'équipe | Segoe UI, system-ui |
| Codes (CIP13, lot, dates) | **JetBrains Mono** | les caractères proches (0/O, 1/l) se distinguent | Consolas, monospace |

Sora et Urbanist sont des équivalents Google Fonts : si la présentation utilise une autre
police, il suffit de changer `--police-titres` et `--police-corps`.

## Palette

### Base

| Rôle | Variable | Couleur |
|---|---|---|
| Texte principal, « Medi » du logo | `--encre` | `#0B1033` bleu nuit |
| Texte secondaire | `--texte-doux` | `#6E6862` gris chaud |
| Fond de page, en-tête | `--fond` | `#E3DED9` beige |
| Flèche décorative | `--fond-decor` | `#D5CBC4` beige foncé |
| Cartes | `--surface` | `#FAF8F6` blanc cassé |
| Bordures | `--bordure` | `#D6CEC7` |
| Action principale, « scan » du logo, astérisque | `--primaire` | `#4F46F0` bleu-violet |
| Survol, bas du dégradé du logo | `--primaire-fonce` | `#1D35E8` bleu profond |
| Haut du dégradé du logo | `--violet` | `#7357F6` |
| Fond d'accent | `--primaire-clair` | `#E7E5FB` |
| Dégradé du logo et du bouton Lancer | `--degrade` | `#7357F6` → `#4F46F0` → `#1D35E8` |

### Niveaux d'urgence

Chaque niveau a une couleur forte (bordure, pastille) et un fond clair (carte). Le texte reste
toujours en `--encre` : le jaune n'est jamais utilisé pour écrire.

| Niveau | Couleur forte | Fond | Affichage |
|---|---|---|---|
| Critique | `--critique` `#C8323C` | `#FBE9EA` | en tête de liste, bloque la validation |
| Majeur | `--majeur` `#E07B1F` | `#FDF0E3` | |
| À vérifier | `--a-verifier` `#D9A800` | `#FBF4D9` | contrôle humain demandé |
| Conforme | `--conforme` `#2E8B57` | `#E6F2EB` | |

Le niveau est toujours écrit en toutes lettres à côté de la couleur (pastille « Critique », « Majeur »…),
pour rester lisible par les personnes qui distinguent mal les couleurs.

## Formes

- Rayon des cartes : `--rayon` 18 px ; boutons et champs : `--rayon-petit` 10 px (formes arrondies du logo)
- Ombre légère : `--ombre`
- Bouton **Lancer** : rond, dégradé du logo. Bouton **Arrêt d'urgence** : rond, rouge cerclé de jaune,
  comme un arrêt d'urgence physique.

## Éléments des pages Lancement et Simulation

- **Voyants** (caméras digiCamControl, BDPM) : pastilles arrondies, point vert `--conforme` si tout
  va bien, jaune `--a-verifier` en attente ou en mode démo, rouge `--critique` en panne. Le texte
  à côté dit toujours l'état en toutes lettres.
- **Dernières photos** des deux caméras : côte à côte sur un cadre au fond `--encre`.
- **Schéma de la chaîne** (Simulation) : 7 étapes en cartes `--surface`, numérotées dans une
  pastille au dégradé du logo, reliées par des flèches `--primaire`.
- **Détail de l'analyse** (rapport) : dépliable ; photos écartées en transparence, « retenue »
  en `--conforme`, « écartée » en `--critique`.
- **Alerte critique** : bandeau plein `--critique`, texte blanc, qui clignote 3 fois (pas de
  clignotement si le système demande de réduire les animations), accompagné d'un bip.
- **Ordonnance qui se coche** : case vide en attente, cochée `--conforme` quand la quantité est
  atteinte (ligne barrée), « ! » `--majeur` s'il y a une unité en trop.
- **Corrections** : formulaire sur fond `--fond`, champs sur `--surface`.

## Animation

Pendant les prises de vue, des gélules et des comprimés aux couleurs de la palette (bleu-violet, violet, bleu nuit, beige) tombent en
arrière-plan ([interface/static/js/lancement.js](interface/static/js/lancement.js)). L'animation est désactivée quand le système
demande de réduire les animations (`prefers-reduced-motion`).
