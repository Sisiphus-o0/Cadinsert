# cadinsert

Générateur de fichiers `.step` pour plaquettes d'usinage (tournage et
fraisage), à partir d'une désignation ISO 1832 ou de paramètres explicites.

Construit sur [build123d](https://github.com/gumyr/build123d) (noyau
OpenCASCADE).

## Installation

Python ≥ 3.11 (exigé par build123d 0.13).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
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

# Fraisage (même moteur, trou par défaut plus large)
cadinsert generate SEHT120408 --kind milling

# Surcharge explicite de cotes issues d'un catalogue constructeur
cadinsert generate CNMG120408 --hole-diameter 5.16 -o precis.step

# Siège de vis courbe (sphérique/torique) au lieu du cône droit par défaut,
# et ajout d'un brise-copeaux sur une plaquette qui n'en a pas selon la
# norme (code W = fraisure une face, sans brise-copeaux)
cadinsert generate SCMW120404 --countersink-profile curved --chipbreaker one -o scmw_courbe.step

# Sans désignation, tout en paramètres explicites
cadinsert generate --shape S --size 19.05 --thickness 4.76 \
  --corner-radius 0.8 --clearance-angle 5 \
  --hole-style plain --hole-diameter 6 --chipbreaker both \
  -o custom.step

# Aperçu des paramètres résolus (cercle inscrit, trou, fraisure,
# brise-copeaux...) sans exporter
cadinsert generate CNMG120408 --info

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

Format : `[Forme][Dépouille][Tolérance][Trou/BC][Taille(2)][Épaisseur(2)][Rayon(2)][Arête][Sens][-Fabricant]`

| Position | Contenu | Exemples |
|---|---|---|
| 1 | forme | C losange 80°, T triangle, W trigone, R ronde... |
| 2 | angle de dépouille | N 0°, B 5°, C 7°, P 11°... |
| 3 | classe de tolérance (métadonnée) | M, G, U... |
| 4 | trou de fixation / brise-copeaux | G trou + BC 2 faces, T fraisure 1 face + BC 1 face... |
| 5 | taille (longueur d'arête) | `12`, `16`, `09`... |
| 6 | épaisseur | `04` = 4.76 mm, `T3` = 3.97 mm... |
| 7 | rayon de bec | `08` = 0.8 mm, `00` angle vif (ou ronde en pouces), `M0` ronde métrique |
| 8 (opt.) | état d'arête | F, E, T, S, K, P |
| 9 (opt.) | sens de coupe (métadonnée) | R, L, N |
| après `-` | code fabricant (métadonnée) | `-PM`, `-MF`... |

Exemple `CNMG120408` : losange 80°, dépouille 0° (négative), tolérance
classe M, trou cylindrique + brise-copeaux sur les **deux** faces, cercle
inscrit 12.7 mm (arête 12.9 mm), épaisseur 4.76 mm, rayon de bec 0.8 mm.

Les espaces et la casse sont ignorés (`cnmg 120408` est accepté). Le code
fabricant ne peut contenir que des lettres, des chiffres et `. _ + -` (il
entre dans le nom du fichier par défaut). Voir `cadinsert shapes` pour la
liste complète des codes.

### Décodage des cotes

- **Taille (position 5)** : le code est la partie entière de la longueur
  d'arête de coupe *l* (arrondie au dixième). Les plaquettes standard ont un
  cercle inscrit (IC) pris dans une série en pouces (3.97, 4.76, 5.56,
  6.35, 7.94, 9.525, 12.7, 15.875, 19.05, 25.4, 31.75 mm) ; le code est
  décodé en retrouvant l'IC qui donne cette longueur. Par exemple :

  | Code | IC | Arête *l* |
  |---|---|---|
  | C 12 / S 12 | 12.7 | 12.90 / 12.70 |
  | C 09 | 9.525 | 9.67 |
  | T 16 / T 11 | 9.525 / 6.35 | 16.50 / 11.00 |
  | D 15 / D 11 | 12.7 / 9.525 | 15.50 / 11.63 |
  | V 16 / V 11 | 9.525 / 6.35 | 16.61 / 11.07 |
  | W 08 / W 06 | 12.7 / 9.525 | 8.69 / 6.52 |

  Plaquettes rondes : rayon `M0` = série métrique (diamètre = code,
  `RCMT1204M0` → 12 mm), rayon `00` = série en pouces (`RNMG120400` →
  12.7 mm). Un autre code de rayon sur une ronde est ignoré, avec un
  avertissement ; `M0` sur une autre forme est refusé.

  Aux petites tailles, deux cercles inscrits de la série peuvent donner le
  même code (C 04 : IC 3.97 ou 4.76 ; W 03 : IC 4.76 ou 5.56 ; aussi S/R/E/M
  04, P 04, H 02/03, O 02/03). Le plus petit est retenu, avec un
  avertissement qui donne la cote `--size` de chaque autre candidat :
  vérifiez au catalogue.
- **Épaisseur (position 6)** : table normalisée — 01 = 1.59, T1 = 1.98,
  02 = 2.38, T2 = 2.78, 03 = 3.18, T3 = 3.97, 04 = 4.76, 05 = 5.56,
  06 = 6.35, 07 = 7.94, 09 = 9.525 mm.
- **Rayon de bec (position 7)** : code / 10 mm (sans objet pour une ronde).

Un code de taille sans IC standard correspondant (`PNMN120408`), une
épaisseur hors table, ou une forme sans cercle inscrit significatif
(rectangle L, parallélogrammes A/B/K) sont pris en cote métrique directe,
avec un avertissement. **Utilisez `--size`, `--thickness`,
`--hole-diameter` pour forcer des cotes catalogue.**

## Ce qui est exact vs approximatif

- **Codes lettres** (forme, dépouille, tolérance, trou/brise-copeaux,
  état d'arête, sens de coupe) : tables de la norme ISO 1832. Position 4 :
  `W`/`T` = fraisure sur une face, respectivement sans / avec brise-copeaux
  sur une face (`CCMW` vs `CCMT`) ; `Q`/`U` = fraisure sur les deux faces,
  sans / avec brise-copeaux sur les deux faces ; `B`/`H`/`C`/`J` = même
  logique avec une fraisure 70–90° au lieu de 40–60°.
- **Cotes** : voir « Décodage des cotes » ci-dessus. Le cercle inscrit et
  l'épaisseur des plaquettes standard sont exacts ; le diamètre de trou,
  la fraisure et le brise-copeaux sont des valeurs par défaut génériques.
- **Trou de fixation** : diamètre par défaut 0.40 × IC en tournage
  (CNMG1204 → 5.08 mm, catalogue 5.16), 0.45 × IC en fraisage. Fraisure :
  angle 60° pour W/T/Q/U, 90° pour B/H/C/J (borne haute de la plage
  normalisée), diamètre 1.7 × trou, profondeur limitée (0.6 × épaisseur
  pour une face, 0.35 × épaisseur par face pour deux faces). Le trou et la
  fraisure restent toujours à 0.3 mm au moins du bord de la face de coupe
  et de la face d'appui, plus la largeur de la préparation d'arête : une
  valeur par défaut est réduite pour tenir, une valeur explicite trop grande
  est refusée.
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
  brise-copeaux ni fraisure d'un seul côté). Le trou par défaut se
  réduit pour lui laisser la place ; elle ne doit pas descendre au-delà de
  la moitié de l'épaisseur (de la demi-épaisseur pour une plaquette
  réversible), sinon elle est refusée. Chaque
  opération du noyau est contrôlée : un résultat qui déborde de la pièce ou
  dont la perte de volume est sans rapport avec la cote est rejeté. En
  secours, seules des cotes plus petites sont essayées, avec un
  avertissement.
- **Forme "trigone" (W)** : hexagone à symétrie 3 (6 sommets), angles
  alternés 80°/160°, rayon de bec sur les 3 pointes seulement. La taille
  (code ISO comme `--size`) est la longueur de chacun des 6 segments.
- **Parallélogrammes (A, B, K)** : la désignation ne fixe qu'une longueur
  d'arête ; ils sont modélisés en losange (côtés égaux) de même angle.
- **Fraisage** : réutilise le même moteur géométrique que le tournage (le
  vocabulaire de lettres ISO 1832 est partagé) avec un trou par défaut plus
  large. La désignation des plaquettes de fraisage est moins standardisée
  dans l'industrie ; préférez les overrides explicites pour une cote
  précise.

## Convention de dépouille

Le contour nominal (IC / longueur d'arête) est défini à la face du haut
(z=+épaisseur/2), qui représente l'arête de coupe. L'angle de dépouille
est une pente continue sur toute l'épaisseur : la face du bas (face
d'appui) est plus petite que la face du haut, retirée de
épaisseur × tan(dépouille). Une dépouille nulle (type N, plaquette
négative) donne un prisme droit. Sur la face de coupe d'une plaquette
positive, la terre du brise-copeaux est toujours plus large que ce retrait
sur la hauteur de la gorge, pour que celle-ci ne débouche pas sur le flanc.
Le cas d'une plaquette double face positive (brise-copeaux sur les deux
faces + dépouille > 0) n'est pas modélisé avec sa forme "taille de guêpe"
propre.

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

Les tests couvrent le décodage ISO (valeurs catalogue), la validation des
paramètres, la construction de toutes les combinaisons forme × type de
fixation (solide valide, aucune fraisure ni gorge qui entame une arête) et
la CLI, et vérifient qu'aucun solide (palette d'exemple comprise) ne déborde
de son contour nominal. Ils tournent en intégration continue (GitHub
Actions, Python 3.11, 3.13 et 3.14).

## Limites connues

- Précision dimensionnelle : géométrie générique, pas une géométrie
  certifiée conforme catalogue constructeur — utile pour du mockup, de la
  vérification d'encombrement/assemblage, pas pour une cote garantie.
- Dépouilles composées (double facette, codes H/J/K/L/M/O/R/S en position
  2) non gérées.
- Sens de coupe (R/L, position 9), classe de tolérance et code fabricant
  stockés en métadonnée, sans effet géométrique (brise-copeaux symétrique).
- Type `X` (conception spéciale) en position 4 : non pris en charge,
  utilisez les paramètres explicites.
- Préparation d'arête sur une plaquette positive dont le rayon de bec est
  inférieur ou égal à épaisseur × tan(dépouille) (ex. CCMT09T304 : 0.4 <
  0.49 mm ; SPMR120304 : 0.4 < 0.62 mm) : OpenCASCADE approxime alors les
  flancs du bec, et un arrondi ou un chanfrein y donne un échec ou un solide
  « valide » mais aberrant. La préparation est donc écartée dès la
  résolution des paramètres, avec un avertissement (visible aussi avec
  `--info`) ; la plaquette garde une arête vive.
- Désignations de fraisage à format propre (`SEKN1203AFTN`,
  `APKT1604PDR`...) non reconnues : utilisez les paramètres explicites.

## Licence

MIT -- voir [LICENSE](LICENSE).
