# cadinsert

Générateur de modèles 3D (STEP, STL, glTF, BREP) de plaquettes d'usinage
(tournage et fraisage), à partir d'une désignation ISO 1832 ou de paramètres
explicites.

Construit sur [build123d](https://github.com/gumyr/build123d) (noyau
OpenCASCADE).

## Installation

Python ≥ 3.11 (exigé par build123d 0.13).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"        # outil + tests + aperçus PNG
# ou : pip install -e .           (outil seul)
#      pip install -e ".[preview]" (outil + aperçus PNG)
```

## Utilisation

```bash
# Depuis une désignation ISO 1832
cadinsert generate CNMG120408 -o CNMG120408.step

# Épaisseur codée "T3" (3.97 mm), plaquette ronde métrique "M0" ("MO" avec
# la lettre O est aussi accepté), code fabricant après un tiret (conservé,
# sans effet géométrique)
cadinsert generate CCMT09T304
cadinsert generate RCMT1204M0
cadinsert generate CNMG120408-PM

# Fraisage : facettes de planage (bec à deux lettres), parallélogrammes
cadinsert generate SEKN1203AFTN
cadinsert generate APKT1604PDR --corner-radius 0.8
cadinsert generate ADMT10T308PDER

# Autres formats (selon l'extension) et aperçu image
cadinsert generate CNMG120408 -o CNMG120408.stl
cadinsert generate CNMG120408 --format glb --preview CNMG120408.png

# Positionnement pour l'assemblage : pointe du bec à l'origine,
# face de coupe en z=0, puis rotation autour de Z
cadinsert generate CNMG120408 --origin corner --rotate 95

# Surcharge explicite de cotes issues d'un catalogue constructeur
cadinsert generate CNMG120408 --hole-diameter 5.2 -o precis.step

# Siège de vis courbe (sphérique/torique) au lieu du cône droit par défaut,
# et ajout d'un brise-copeaux sur une plaquette qui n'en a pas selon la
# norme (code W = fraisure une face, sans brise-copeaux)
cadinsert generate SCMW120404 --countersink-profile curved --chipbreaker one -o scmw_courbe.step

# Sans désignation, tout en paramètres explicites
cadinsert generate --shape S --size 19.05 --thickness 4.76 \
  --corner-radius 0.8 --clearance-angle 5 \
  --hole-style plain --hole-diameter 6 --chipbreaker both \
  -o custom.step

# Paramètres résolus (cercle inscrit, trou, fraisure, brise-copeaux...)
# sans rien construire
cadinsert generate CNMG120408 --info

# Toute une série depuis une liste (voir "Génération en lot")
cadinsert batch bibliotheque.txt -d sortie --preview svg --palette sortie/palette.step

# Tables des codes ISO supportés
cadinsert shapes
```

En cas de paramètres incohérents (rayon de bec trop grand, trou ou
préparation d'arête qui ne tient pas dans la plaquette, épaisseur nulle...),
ou d'option sans effet (`--shape` avec une désignation, `--n-sides` hors
polygone régulier, `--angle` hors losange/trigone, `--ratio` hors
rectangle), la commande s'arrête avec un message `Erreur: ...` explicite et
le code de sortie 1. Les approximations (cote hors table normalisée, code de
taille ambigu, cote par défaut réduite pour tenir, élément écarté) sont
signalées par des lignes `Attention: ...`. `cadinsert --debug generate ...`
affiche la trace complète de l'erreur.

## Désignation ISO 1832

Format : `[Forme][Dépouille][Tolérance][Trou/BC][Taille(2)][Épaisseur(2)][Bec][Arête][Sens][-Fabricant]`

| Position | Contenu | Exemples |
|---|---|---|
| 1 | forme | C losange 80°, T triangle, W trigone, R ronde, A parallélogramme 85°... |
| 2 | angle de dépouille | N 0°, B 5°, C 7°, P 11°... |
| 3 | classe de tolérance (métadonnée) | M, G, U... |
| 4 | trou de fixation / brise-copeaux | G trou + BC 2 faces, T fraisure 1 face + BC 1 face... |
| 5 | taille (longueur d'arête) | `12`, `16`, `09`... |
| 6 | épaisseur | `04` = 4.76 mm, `T3` = 3.97 mm... |
| 7 | bec | `08` rayon 0.8 mm, `00` angle vif (ou ronde en pouces), `M0` ronde métrique, `AF`/`PD` facette de planage (fraisage), `08PD` rayon + facette |
| 8 (opt.) | état d'arête | F, E, T, S, K, P |
| 9 (opt.) | sens de coupe | R, L, N |
| après `-` | code fabricant (métadonnée) | `-PM`, `-MF`... |

Exemple `CNMG120408` : losange 80°, dépouille 0° (négative), tolérance
classe M, trou cylindrique + brise-copeaux sur les **deux** faces, cercle
inscrit 12.7 mm (arête 12.9 mm), épaisseur 4.76 mm, rayon de bec 0.8 mm,
trou Ø 5.16 mm.

Exemple `SEKN1203AFTN` (fraisage) : carré, dépouille 20°, sans trou,
IC 12.7 mm, épaisseur 3.18 mm, facettes de planage à 45° (`A`) au lieu du
rayon de bec, dépouille de facette 25° (`F`, métadonnée), arête
chanfreinée (`T`), sens neutre (`N`).

Les espaces et la casse sont ignorés (`cnmg 120408` est accepté). Le code
fabricant ne peut contenir que des lettres, des chiffres et `. _ + -` (il
entre dans le nom du fichier par défaut). Voir `cadinsert shapes` pour la
liste complète des codes.

### Décodage des cotes

- **Taille (position 5)** : le code est la partie entière de la longueur
  d'arête de coupe *l*. Les plaquettes standard ont un cercle inscrit (IC)
  pris dans une série en pouces (3.97, 4.76, 5.56, 6.35, 7.94, 9.525, 12.7,
  15.875, 19.05, 25.4, 31.75 mm) ; le code est décodé en retrouvant l'IC qui
  donne cette longueur. Par exemple :

  | Code | IC | Arête *l* |
  |---|---|---|
  | C 12 / S 12 | 12.7 | 12.90 / 12.70 |
  | C 09 | 9.525 | 9.67 |
  | T 16 / T 11 | 9.525 / 6.35 | 16.50 / 11.00 |
  | D 15 / D 11 | 12.7 / 9.525 | 15.50 / 11.63 |
  | V 16 / V 11 | 9.525 / 6.35 | 16.61 / 11.07 |
  | W 08 / W 06 | 12.7 / 9.525 | 8.69 / 6.52 |

  Plaquettes rondes : bec `M0` (ou `MO`) = série métrique (diamètre = code,
  `RCMT1204M0` → 12 mm), bec `00` = série en pouces (`RNMG120400` →
  12.7 mm). Un autre code de rayon sur une ronde est ignoré, avec un
  avertissement ; `M0` sur une autre forme est refusé.

  Le code est d'abord comparé à la partie entière stricte de *l* (S 04 →
  IC 4.76 sans ambiguïté), puis à *l* arrondie au dixième (T 11 → IC 6.35,
  *l* = 10.998). Si deux cercles inscrits donnent malgré tout le même code
  (C 04 : IC 3.97 ou 4.76 ; W 03 : IC 4.76 ou 5.56...), le plus petit est
  retenu, avec un avertissement qui donne la cote `--size` de chaque autre
  candidat : vérifiez au catalogue.
- **Épaisseur (position 6)** : table normalisée — 01 = 1.59, T1 = 1.98,
  02 = 2.38, T2 = 2.78, 03 = 3.18, T3 = 3.97, 04 = 4.76, 05 = 5.56,
  06 = 6.35, 07 = 7.94, 09 = 9.525 mm.
- **Bec (position 7)** : deux chiffres = rayon (code / 10 mm, sans objet
  pour une ronde) ; deux lettres = facette de planage : angle d'attaque κr
  (`A` 45°, `D` 60°, `E` 75°, `F` 85°, `P` 90°) puis dépouille de la
  facette (`A` 3° ... `N` 0°, `P` 11°).
- **Trou de fixation** : diamètre catalogue pour les tailles standard de
  tournage — trou cylindrique : IC 9.525 → 3.81, 12.7 → 5.16,
  15.875 → 6.35, 19.05 → 7.93, 25.4 → 9.12 mm ; trou à fraisure 40–60° :
  IC 6.35 → 2.8, 9.525 → 4.4, 12.7 → 5.5 mm, et rondes métriques
  Ø 8 → 3.4, Ø 10 et 12 → 4.4, Ø 16 → 5.5 mm (valeurs des catalogues
  Dormer Pramet, Mitsubishi, Korloy, Tungaloy, Kennametal, Widia). La série
  dépend du type de fixation de la désignation, pas de l'angle de fraisure.
  Hors table : 0.40 × IC en tournage, 0.45 × IC en fraisage.

Un code de taille sans IC standard correspondant (`PNMN120408`), une
épaisseur hors table, ou une forme sans cercle inscrit significatif
(rectangle L, parallélogrammes A/B/K) sont pris en cote métrique directe,
avec un avertissement. **Utilisez `--size`, `--thickness`,
`--hole-diameter`, `--ratio` pour forcer des cotes catalogue.**

## Ce qui est exact vs approximatif

- **Codes lettres** (forme, dépouille, tolérance, trou/brise-copeaux,
  bec de fraisage, état d'arête, sens de coupe) : tables de la norme ISO
  1832. Position 4 : `W`/`T` = fraisure sur une face, respectivement sans /
  avec brise-copeaux sur une face (`CCMW` vs `CCMT`) ; `Q`/`U` = fraisure
  sur les deux faces, sans / avec brise-copeaux sur les deux faces ;
  `B`/`H`/`C`/`J` = même logique avec une fraisure 70–90° au lieu de 40–60°.
- **Cotes** : le cercle inscrit, l'épaisseur et le trou des plaquettes
  standard sont exacts ; la fraisure et le brise-copeaux sont des valeurs
  par défaut génériques.
- **Fraisure** : angle 60° pour W/T/Q/U, 90° pour B/H/C/J (borne haute de
  la plage normalisée), diamètre 1.7 × trou, profondeur limitée (0.6 ×
  épaisseur pour une face, 0.35 × épaisseur par face pour deux faces). Le
  trou et la fraisure restent toujours à 0.3 mm au moins du bord de la face
  de coupe et de la face d'appui, plus la largeur de la préparation
  d'arête : une valeur par défaut est réduite pour tenir, une valeur
  explicite trop grande est refusée.
- **Brise-copeaux** : modélisé de façon générique (gorge annulaire à
  distance paramétrable de l'arête, sur chaque face concernée, mesurée
  depuis le contour de cette face), pas comme la géométrie propriétaire
  d'un fabricant donné. Cotes par défaut : terre 0.10 × IC, largeur
  0.18 × IC, profondeur 0.08 × épaisseur, réduites si nécessaire pour
  laisser un plateau autour du trou (avec avertissement si la gorge doit
  être supprimée). Ajustable via `--chipbreaker-land/-width/-depth`.
- **Préparation d'arête** (position 8) : `E` arrondi 0.03 mm ; `T`
  chanfrein 0.15 mm incliné de 20° par rapport à la face de coupe ; `S`
  chanfrein + arrondi ; `K`/`P` (double chanfrein) approximés par un
  chanfrein simple. Appliquée au contour de la face de coupe, et aussi à
  celui de la face d'appui pour une plaquette réversible (négative, sans
  brise-copeaux ni fraisure d'un seul côté). Le trou par défaut se réduit
  pour lui laisser la place ; elle ne doit pas descendre au-delà de la
  moitié de l'épaisseur (de la demi-épaisseur pour une plaquette
  réversible), sinon elle est refusée. Chaque opération du noyau est
  contrôlée : un résultat qui déborde de la pièce ou dont la perte de volume
  est sans rapport avec la cote est rejeté (OpenCASCADE rend parfois un
  solide « valide » mais aberrant) ; en secours, seules des cotes plus
  petites sont essayées. Quand le rayon de bec est inférieur ou égal à
  épaisseur × tan(dépouille) (ex. CCMT09T304 : 0.4 < 0.49 mm), OpenCASCADE
  approxime les flancs du bec et ses arrondis/chanfreins n'y sont pas
  fiables : le chanfrein est alors taillé par opération booléenne
  (géométrie identique) et l'arrondi est approché par un micro-chanfrein
  reliant ses points de tangence (signalé par un avertissement), avec les
  mêmes contrôles.
- **Facettes de planage (fraisage)** : chaque pointe de coupe est remplacée
  par une facette faisant l'angle κr avec l'arête principale (celle qui
  arrive au bec dans le sens trigonométrique pour `R`/`N`, celle qui en part
  pour `L` ; le grand côté pour un parallélogramme). Longueur : valeur
  catalogue quand elle est connue (SEKN1203AF : 2.33 mm, TPKN1603PD :
  1.285 mm), sinon 0.15 × IC, allongée si un rayon de bec doit y tenir
  (`--wiper-length`).
  La dépouille propre de la facette n'est pas modélisée (métadonnée).
- **Forme "trigone" (W)** : hexagone à symétrie 3 (6 sommets), angles
  alternés 80°/160°, rayon de bec sur les 3 pointes seulement. La taille
  (code ISO comme `--size`) est la longueur de chacun des 6 segments.
- **Parallélogrammes (A, B, K)** : grand côté = arête de coupe (code de
  taille), largeur = cercle inscrit standard le plus proche de
  0.6 × longueur (16 mm → 9.525 mm), réglable par `--ratio` (grand côté /
  petit côté). Valeur par défaut non recoupée au catalogue ; l'épaisseur des
  APKT varie aussi selon le fabricant (4.76 ou 5.76 mm pour un code `04`).
  Les versions `R` et `L` sont l'image miroir l'une de l'autre.
- **Fraisage** : même moteur géométrique que le tournage (le vocabulaire
  de lettres ISO 1832 est partagé) ; une désignation avec facette de
  planage est traitée en fraisage automatiquement (trou par défaut plus
  large), sinon `--kind milling`.

## Convention de dépouille

Le contour nominal (IC / longueur d'arête) est défini à la face du haut,
qui représente l'arête de coupe. L'angle de dépouille est une pente continue
sur toute l'épaisseur : la face du bas (face d'appui) est plus petite que la
face du haut, retirée de épaisseur × tan(dépouille). Une dépouille nulle
(type N, plaquette négative) donne un prisme droit. Sur la face de coupe
d'une plaquette positive, la terre du brise-copeaux est toujours plus large
que ce retrait sur la hauteur de la gorge, pour que celle-ci ne débouche pas
sur le flanc. Le cas d'une plaquette double face positive (brise-copeaux sur
les deux faces + dépouille > 0) n'est pas modélisé avec sa forme "taille de
guêpe" propre.

## Positionnement

Par défaut (`--origin center`), la plaquette est centrée sur l'origine,
plan médian en z=0. Avec `--origin corner`, la **pointe théorique** du bec
de référence (intersection des deux arêtes, avant rayon de bec ou facette)
est à l'origine, la face de coupe en z=0 (la plaquette est en dessous) et la
bissectrice du bec pointe vers +X : la matière se trouve côté −X, le rayon
de bec la recule de r × (1/sin(angle/2) − 1). `--rotate` tourne ensuite le
tout autour de Z, par exemple pour reproduire l'orientation d'un
porte-outil. Bec de référence : un sommet aigu pour les losanges et
parallélogrammes, une pointe pour le trigone, le point du cercle sur +X pour
une plaquette ronde.

## Export et aperçus

Le format de sortie suit l'extension de `-o` : `.step`/`.stp`, `.stl`,
`.gltf`/`.glb`, `.brep` (`--format` choisit l'extension du nom par défaut).
`--preview` écrit en plus un aperçu : `.svg` (vue isométrique en traits,
arêtes cachées en pointillé, sans dépendance) ou `.png` (rendu ombré,
demande l'extra `preview`).

## Génération en lot

`cadinsert batch LISTE` génère une plaquette par ligne de `LISTE` (ou de
l'entrée standard avec `-`). Chaque ligne contient une désignation (ou des
paramètres explicites) suivie, au besoin, des mêmes options que `generate`
(`-o` relatif au dossier de sortie) ; `#` commence un commentaire :

```text
# bibliothèque tournage
CNMG120408
CCMT09T304 --origin corner
DCMT11T304 -o dcmt.stl
SEKN1203AFTN
--shape S --size 12.7 --thickness 4.76 --corner-radius 0.8 --clearance-angle 0 -o custom.step
```

```bash
cadinsert batch bibliotheque.txt -d sortie --format step --preview svg --palette sortie/palette.step
```

Une ligne en erreur est signalée (`Erreur ligne N ...`) sans arrêter la
série ; le bilan final compte les plaquettes générées et les erreurs, et le
code de sortie vaut 1 s'il y en a eu. `--palette` regroupe toutes les
plaquettes réussies en grille dans un seul fichier.

## Exemples

`examples/showcase.py` génère une "palette" : un unique `.step` regroupant
une quinzaine de plaquettes représentatives (formes variées, trous,
brise-copeaux, profil de fraisure courbe, fraisage, paramètres explicites)
côte à côte, pour visualiser d'un coup l'étendue de l'outil.

```bash
python examples/showcase.py [sortie.step]
```

## Tests

```bash
python -m pytest
```

`tests/catalogue.csv` est un banc de comparaison : les cotes catalogue de
26 plaquettes réelles (cercle inscrit, arête, épaisseur, trou, rayon,
facette), chacune avec sa source, que le décodage doit retrouver à chaque
modification (`tests/test_catalogue.py`). Pour l'étendre, ajoutez une
ligne ; une case vide n'est pas vérifiée.

Les tests couvrent le décodage ISO (valeurs catalogue), la validation des
paramètres, la construction de toutes les combinaisons forme × type de
fixation (solide valide, aucune fraisure ni gorge qui entame une arête), le
fraisage, la préparation d'arête (y compris les cas où OpenCASCADE rendait
un solide aberrant), le positionnement, les exports, le lot et la CLI, et
vérifient qu'aucun solide (palette d'exemple comprise) ne déborde de son
contour nominal. Ils tournent en intégration continue (GitHub Actions,
Python 3.11, 3.13 et 3.14).

## Limites connues

- Précision dimensionnelle : géométrie générique, pas une géométrie
  certifiée conforme catalogue constructeur — utile pour du mockup, de la
  vérification d'encombrement/assemblage, de la simulation, pas pour une
  cote garantie.
- Dépouilles composées (double facette, codes H/J/K/L/M/O/R/S en position
  2) non gérées ; dépouille propre des facettes de planage non modélisée.
- Classe de tolérance et code fabricant stockés en métadonnée, sans effet
  géométrique ; le sens de coupe n'agit que sur les facettes de planage et
  les parallélogrammes (brise-copeaux symétrique).
- Codes spéciaux non pris en charge : type `X` en position 4, angle
  d'attaque `Z` en position 7. Utilisez les paramètres explicites
  (`--hole-style`, `--wiper-angle`...).
- Arrondi d'arête approché par un micro-chanfrein quand le rayon de bec est
  inférieur ou égal à épaisseur × tan(dépouille) (voir plus haut).

## Licence

MIT -- voir [LICENSE](LICENSE).
