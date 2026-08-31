# cadinsert

Générateur de fichiers `.step` pour plaquettes d'usinage (tournage et
fraisage), à partir d'une désignation ISO 1832 ou de paramètres explicites.

Construit sur [build123d](https://github.com/gumyr/build123d) (noyau
OpenCASCADE).

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Utilisation

```bash
# Depuis une désignation ISO 1832
cadinsert generate CNMG120408 -o CNMG120408.step

# Fraisage (même moteur, hypothèses de trou différentes)
cadinsert generate RCMT120400 --kind milling -o RCMT120400.step

# Surcharge explicite de cotes issues d'un catalogue constructeur
cadinsert generate CNMG120408 --thickness 4.76 --hole-diameter 5.16 -o precis.step

# Siege de vis courbe (spherique/torique) au lieu du cone droit par defaut,
# et ajout d'un brise-copeaux meme si le code ISO du 4e caractere n'en
# prevoit pas nativement (ici SCMT120404 = code "T", sans brise-copeaux
# selon la norme -- --chipbreaker force son ajout)
cadinsert generate SCMT120404 --countersink-profile curved --chipbreaker one -o scmt_courbe.step

# Sans désignation, tout en paramètres explicites
cadinsert generate --shape S --size 19.05 --thickness 4.76 \
  --corner-radius 0.8 --clearance-angle 5 \
  --hole-style plain --hole-diameter 6 --chipbreaker both \
  -o custom.step

# Aperçu des paramètres résolus sans exporter
cadinsert generate CNMG120408 --info

# Table des codes ISO supportés (formes, dépouilles, trous/brise-copeaux)
cadinsert shapes
```

## Désignation ISO 1832

Format : `[Forme][Dépouille][Tolérance][Trou/BC][Taille(2)][Épaisseur(2)][Rayon(2)][ArêteOpt][SensOpt]`

Exemple `CNMG120408` : losange 80°, dépouille 0° (négative), tolérance
classe M, trou + brise-copeaux 1 face, taille nominale 12 mm, épaisseur
4 mm, rayon de bec 0.8 mm.

Voir `cadinsert shapes` pour la liste complète des codes.

## Ce qui est exact vs approximatif

- **Codes lettres** (forme, angle de dépouille, type de trou/brise-copeaux,
  rayon de bec en position 8) : repris de la norme ISO 1832:2004. La table
  du type de trou/brise-copeaux (position 4) a été vérifiée contre le
  texte de la norme (voir `iso1832.FIXING_TYPES`) — par exemple `T` est
  un trou avec fraisure sur **une seule face** (côté vis), pas les deux.
- **Codes numériques taille/épaisseur** (positions 5-7) : ces codes
  dérivent historiquement de séries impériales et varient légèrement selon
  le fabricant et la forme. Ce générateur applique la convention "métrique
  directe" (le code = la cote nominale en mm), courante mais pas
  garantie conforme à un catalogue précis. **Utilisez `--size`,
  `--thickness`, `--hole-diameter` pour forcer des cotes exactes.**
- **Brise-copeaux** : modélisé de façon générique (gorge annulaire à
  distance paramétrable de l'arête), pas comme la géométrie propriétaire
  d'un fabricant donné. Ajustable via `--chipbreaker-land/-width/-depth`.
- **Forme "trigone" (W)** : hexagone à symétrie 3 (6 sommets, pas 3),
  angles alternés 80°/160°, distincte d'un triangle simple (T). La
  longueur nominale correspond à la corde entre deux pointes de coupe
  consécutives, comme pour les autres formes non round/regular.
- **Fraisage** : réutilise le même moteur géométrique que le tournage (le
  vocabulaire de lettres ISO 1832 est partagé) avec un ratio de trou par
  défaut différent. La désignation des plaquettes de fraisage est moins
  standardisée dans l'industrie ; préférez les overrides explicites pour
  une cote précise.

## Convention de dépouille

Le contour nominal (IC / longueur d'arête) est défini à la face du haut
(z=+épaisseur/2), qui représente l'arête de coupe. L'angle de dépouille
est une pente continue sur toute l'épaisseur : la face du bas (face
d'appui) est plus petite que la face du haut. Une dépouille nulle (type N,
plaquette négative) donne un prisme droit. C'est la géométrie d'une
plaquette positive à face de coupe unique (le cas le plus courant) ; le
cas d'une plaquette double face positive (brise-copeaux sur les deux
faces + dépouille > 0) n'est pas modélisé avec sa forme "taille de guêpe"
propre.

## Exemples

`examples/showcase.py` genere une "palette" : un unique `.step` regroupant
une douzaine de plaquettes representatives (formes variees, trous,
brise-copeaux, profil de fraisure courbe, fraisage, parametres explicites)
cote a cote, pour visualiser d'un coup l'etendue de l'outil.

```bash
python examples/showcase.py [sortie.step]
```

## Tests

```bash
python -m pytest
```

## Limites connues

- Precision dimensionnelle des codes numeriques ISO : voir "Ce qui est
  exact vs approximatif" plus haut. Ce n'est pas une geometrie certifiee
  conforme catalogue constructeur -- utile pour du mockup, de la
  verification d'encombrement/assemblage, pas pour une cote garantie.
- Depouilles composees (double facette, codes H/J/K/L/M/O/R/S en position
  2) non gerees.
- Sens de coupe (R/L, position 10) stocke en metadonnee, sans effet
  geometrique (brise-copeaux symetrique, pas asymetrique par arete).

## Licence

MIT -- voir [LICENSE](LICENSE).
