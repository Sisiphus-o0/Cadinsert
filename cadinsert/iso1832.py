"""Parsing de la designation ISO 1832 des plaquettes de coupe amovibles.

Positions de la designation (norme ISO 1832) :

  1 forme, 2 angle de depouille, 3 classe de tolerance, 4 type de fixation /
  brise-copeaux, 5 taille, 6 epaisseur, 7 bec (rayon, ou facette de planage
  pour le fraisage : SEKN1203AF, APKT1604PD) -- obligatoires ;
  8 etat d'arete, 9 sens de coupe -- optionnels. Un code fabricant libre
  (geometrie de brise-copeaux, ex. "-PM") peut suivre apres un tiret : il
  est conserve en metadonnee, sans effet geometrique.

Les codes LETTRES (positions 1-4, 8, 9) sont repris des tables de la norme.

Taille (position 5) : le code est la partie entiere de la longueur d'arete
de coupe "l" en mm (lue telle quelle, puis arrondie au dixieme : 10.998 ->
"11"). Les plaquettes standard ont un
cercle inscrit (IC) pris dans une serie en pouces (6.35, 9.525, 12.7 ...) :
le code est decode en retrouvant l'IC de cette serie qui donne la longueur
codee. Exemples : C 12 -> IC 12.7 (l = 12.90) ; T 16 -> IC 9.525
(l = 16.50) ; W 08 -> IC 12.7 (l = 8.69). Les plaquettes rondes metriques
(rayon "M0", ou "MO" avec la lettre O comme l'ecrivent certains catalogues)
ont un diametre egal au code. Si aucun IC standard ne correspond, et pour
les formes sans cercle inscrit significatif (rectangle L, parallelogrammes
A/B/K), le code est pris comme une cote metrique directe, avec un
avertissement. Si plusieurs IC de la serie donnent le meme code (petites
tailles : C 04, W 03...), le plus petit est retenu, avec un avertissement
qui donne la cote --size de chaque autre candidat.

Epaisseur (position 6) : table normalisee (04 -> 4.76 mm, T3 -> 3.97 mm...).
Un code numerique hors table est pris comme une cote metrique directe, avec
un avertissement.

Utilisez les options --size / --thickness / --hole-diameter de la CLI pour
forcer des cotes exactes issues d'un catalogue.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .polygons import inscribed_diameter

_INCH_MM = 25.4

# ---------------------------------------------------------------------------
# Position 1 : forme de la plaquette
# ---------------------------------------------------------------------------
# family: "round" | "regular" (polygone regulier a n cotes) | "rhombus"
#         (losange defini par son angle aigu) | "parallelogram" | "rectangle"
#         | "triangle" | "trigon" (hexagone a symetrie 3, voir polygons.trigon)
# iso_size: False quand le code de taille ne peut pas etre rattache a la
#         serie normalisee de cercles inscrits (cote metrique directe).
SHAPES: dict[str, dict] = {
    "R": {"name": "Ronde", "family": "round"},
    "S": {"name": "Carree", "family": "regular", "n": 4},
    "T": {"name": "Triangulaire", "family": "triangle", "angle": 60.0},
    "P": {"name": "Pentagonale", "family": "regular", "n": 5},
    "H": {"name": "Hexagonale", "family": "regular", "n": 6},
    "O": {"name": "Octogonale", "family": "regular", "n": 8},
    "C": {"name": "Losange 80deg", "family": "rhombus", "angle": 80.0},
    "D": {"name": "Losange 55deg", "family": "rhombus", "angle": 55.0},
    "E": {"name": "Losange 75deg", "family": "rhombus", "angle": 75.0},
    "F": {"name": "Losange 50deg", "family": "rhombus", "angle": 50.0},
    "M": {"name": "Losange 86deg", "family": "rhombus", "angle": 86.0},
    "V": {"name": "Losange 35deg", "family": "rhombus", "angle": 35.0},
    # Parallelogrammes : la designation ne fixe que la longueur du grand cote
    # (arete de coupe). La largeur d'une designation est le cercle inscrit
    # standard le plus proche de PARALLELOGRAM_WIDTH_RATIO x longueur
    # (APKT1604, KNUX1604 : 9.525 mm pour 16 mm), voir `parallelogram_ratio` ;
    # "ratio" (grand cote / petit cote) ci-dessous sert aux parametres
    # explicites et se regle avec --ratio.
    "K": {"name": "Parallelogramme 55deg", "family": "parallelogram", "angle": 55.0,
          "ratio": math.sin(math.radians(55.0)) / 0.6, "iso_size": False},
    "A": {"name": "Parallelogramme 85deg", "family": "parallelogram", "angle": 85.0,
          "ratio": math.sin(math.radians(85.0)) / 0.6, "iso_size": False},
    "B": {"name": "Parallelogramme 82deg", "family": "parallelogram", "angle": 82.0,
          "ratio": math.sin(math.radians(82.0)) / 0.6, "iso_size": False},
    "L": {"name": "Rectangulaire", "family": "rectangle", "ratio": 2.0, "iso_size": False},
    "W": {"name": "Trigone 80deg", "family": "trigon", "angle": 80.0},
}

# ---------------------------------------------------------------------------
# Position 2 : angle de depouille (clearance angle)
# ---------------------------------------------------------------------------
CLEARANCE_ANGLES: dict[str, float] = {
    "N": 0.0,
    "A": 3.0,
    "B": 5.0,
    "C": 7.0,
    "P": 11.0,
    "D": 15.0,
    "E": 20.0,
    "F": 25.0,
    "G": 30.0,
}

# ---------------------------------------------------------------------------
# Position 3 : classe de tolerance -- metadonnee seulement, sans effet
# geometrique (les tolerances dimensionnelles ne sont pas modelisees).
# ---------------------------------------------------------------------------
TOLERANCE_CLASSES = {"A", "C", "E", "F", "G", "H", "J", "K", "L", "M", "N", "U"}

# ---------------------------------------------------------------------------
# Position 4 : type (trou de fixation / brise-copeaux)
# ---------------------------------------------------------------------------
# hole: "none" | "plain" | "countersunk_one" | "countersunk_both"
# chipbreaker: "none" | "one" | "both"
# countersink_angle: angle (inclus) de fraisure retenu. La norme distingue
#   les fraisures 40-60deg (W, T, Q, U) et 70-90deg (B, H, C, J) ; on retient
#   la borne haute de chaque plage (fraisure la moins profonde).
# La serie de diametres de trou catalogue se deduit du type : voir
# `hole_series`.
_CS_40_60 = 60.0
_CS_70_90 = 90.0
FIXING_TYPES: dict[str, dict] = {
    "N": {"hole": "none", "chipbreaker": "none"},
    "R": {"hole": "none", "chipbreaker": "one"},
    "F": {"hole": "none", "chipbreaker": "both"},
    "A": {"hole": "plain", "chipbreaker": "none"},
    "M": {"hole": "plain", "chipbreaker": "one"},
    "G": {"hole": "plain", "chipbreaker": "both"},
    "W": {"hole": "countersunk_one", "chipbreaker": "none", "countersink_angle": _CS_40_60},
    "T": {"hole": "countersunk_one", "chipbreaker": "one", "countersink_angle": _CS_40_60},
    "Q": {"hole": "countersunk_both", "chipbreaker": "none", "countersink_angle": _CS_40_60},
    "U": {"hole": "countersunk_both", "chipbreaker": "both", "countersink_angle": _CS_40_60},
    "B": {"hole": "countersunk_one", "chipbreaker": "none", "countersink_angle": _CS_70_90},
    "H": {"hole": "countersunk_one", "chipbreaker": "one", "countersink_angle": _CS_70_90},
    "C": {"hole": "countersunk_both", "chipbreaker": "none", "countersink_angle": _CS_70_90},
    "J": {"hole": "countersunk_both", "chipbreaker": "both", "countersink_angle": _CS_70_90},
}

def hole_series(fixing_code: str) -> str | None:
    """Serie de diametres de trou catalogue d'un type de fixation :
    "cylindrical" (A, M, G), "countersunk_40_60" (W, T, Q, U), None sinon
    (pas de trou, ou fraisure 70-90deg sans table)."""
    fixing = FIXING_TYPES[fixing_code]
    if fixing["hole"] == "plain":
        return "cylindrical"
    if fixing.get("countersink_angle") == _CS_40_60:
        return "countersunk_40_60"
    return None


# ---------------------------------------------------------------------------
# Position 5 : taille -- serie normalisee des cercles inscrits (pouces)
# ---------------------------------------------------------------------------
STANDARD_IC_MM: tuple[float, ...] = tuple(
    round(inch * _INCH_MM, 4)
    for inch in (5 / 32, 3 / 16, 7 / 32, 1 / 4, 5 / 16, 3 / 8, 1 / 2, 5 / 8, 3 / 4, 1.0, 5 / 4)
)

# ---------------------------------------------------------------------------
# Position 6 : epaisseur -- table normalisee (valeurs en pouces converties)
# ---------------------------------------------------------------------------
THICKNESS_CODES: dict[str, float] = {
    code: round(inch * _INCH_MM, 4)
    for code, inch in (
        ("01", 1 / 16), ("T1", 5 / 64), ("02", 3 / 32), ("T2", 7 / 64),
        ("03", 1 / 8), ("T3", 5 / 32), ("04", 3 / 16), ("05", 7 / 32),
        ("06", 1 / 4), ("07", 5 / 16), ("09", 3 / 8),
    )
}


# ---------------------------------------------------------------------------
# Position 7 : bec.
# - deux chiffres : rayon de bec, mm = code / 10 ; "00" = angle vif (ou ronde
#   en pouces) ;
# - "M0" : plaquette ronde metrique (pas de rayon de bec) ;
# - deux lettres (plaquettes de fraisage) : facette de planage au bec,
#   angle d'attaque kappa_r puis angle de depouille de la facette.
# ---------------------------------------------------------------------------
WIPER_LEAD_ANGLES = {"A": 45.0, "D": 60.0, "E": 75.0, "F": 85.0, "P": 90.0}
WIPER_CLEARANCE_ANGLES = {"A": 3.0, "B": 5.0, "C": 7.0, "D": 15.0, "E": 20.0, "F": 25.0,
                          "G": 30.0, "N": 0.0, "P": 11.0}


def corner_radius_from_code(code: str) -> float:
    if code in ("00", "M0") or code.isalpha():
        return 0.0
    return int(code) / 10.0


# ---------------------------------------------------------------------------
# Position 8 (optionnelle) : etat d'arete de coupe
# ---------------------------------------------------------------------------
EDGE_CONDITIONS = {
    "F": "vive (sharp)",
    "E": "arrondie / honee (honed)",
    "T": "chanfreinee (chamfered)",
    "S": "chanfreinee + honee",
    "K": "double chanfrein (modelise en chanfrein simple)",
    "P": "double chanfrein + honee (modelise en chanfrein simple + honage)",
}

# ---------------------------------------------------------------------------
# Position 9 (optionnelle) : sens de coupe -- metadonnee seulement
# ---------------------------------------------------------------------------
CUTTING_DIRECTIONS = {"R": "droite", "L": "gauche", "N": "neutre"}


DESIGNATION_RE = re.compile(
    r"^(?P<shape>[A-Z])"
    r"(?P<clearance>[A-Z])"
    r"(?P<tolerance>[A-Z])"
    r"(?P<fixing>[A-Z])"
    r"(?P<size>\d{2})"
    r"(?P<thickness>\d{2}|T\d)"
    r"(?P<corner>\d{2}|M[0O]|[ADEFPZ][ABCDEFGNPZ])"
    # Facette de planage apres un rayon (ADMT10T308PDER). Optionnelle et
    # "paresseuse" : en cas d'ambiguite (CNMG120408EN), lecture tournage
    # (etat d'arete E + sens N).
    r"(?P<wiper>[ADEFPZ][ABCDEFGNPZ])??"
    r"(?P<edge_cond>[" + "".join(EDGE_CONDITIONS) + r"])?"
    r"(?P<direction>[" + "".join(CUTTING_DIRECTIONS) + r"])?$"
)


# ---------------------------------------------------------------------------
# Decodage des cotes numeriques
# ---------------------------------------------------------------------------
def _unit_inscribed_diameter(shape: dict) -> float:
    return inscribed_diameter(shape["family"], size_mm=1.0, angle_deg=shape.get("angle"),
                              n=shape.get("n"), ratio=shape.get("ratio"))


def size_for_ic(shape_code: str, ic_mm: float) -> float:
    """Cote `size_mm` (au sens d'InsertParams) d'une plaquette de forme
    `shape_code` et de cercle inscrit `ic_mm` : l'IC lui-meme pour les
    formes rondes/regulieres, la longueur d'arete pour les autres."""
    shape = SHAPES[shape_code]
    if shape["family"] in ("round", "regular"):
        return ic_mm
    return ic_mm / _unit_inscribed_diameter(shape)


def iso_length_for_size(shape_code: str, size_mm: float) -> float:
    """Longueur "l" designee par le code de taille ISO, pour une cote
    `size_mm` au sens d'InsertParams (diametre pour une ronde, cote du
    polygone regulier, longueur d'arete sinon)."""
    shape = SHAPES[shape_code]
    if shape["family"] == "regular":
        return size_mm * math.tan(math.pi / shape["n"])
    return size_mm


PARALLELOGRAM_WIDTH_RATIO = 0.6


def parallelogram_ratio(shape_code: str, length_mm: float) -> float:
    """Rapport grand cote / petit cote d'un parallelogramme de grand cote
    `length_mm` : sa largeur (distance entre les grands cotes) est le cercle
    inscrit standard le plus proche de PARALLELOGRAM_WIDTH_RATIO x longueur."""
    target = PARALLELOGRAM_WIDTH_RATIO * length_mm
    width = min(STANDARD_IC_MM, key=lambda ic: abs(ic - target))
    return length_mm * math.sin(math.radians(SHAPES[shape_code]["angle"])) / width


def size_code_for_length(length_mm: float) -> str:
    """Code de taille ISO : partie entiere de la longueur arrondie au dixieme
    (ex. 16.498 -> 16.5 -> "16" ; 10.998 -> 11.0 -> "11")."""
    return f"{int(round(length_mm, 1)):02d}"


def resolve_size(shape_code: str, size_code: str, corner_code: str) -> tuple[float, str | None]:
    """Decode le code de taille. Retourne (size_mm, avertissement ou None).

    Un code atteint par plusieurs IC de la serie est ambigu : le plus petit
    IC est retenu et l'avertissement donne la cote `--size` des autres."""
    shape = SHAPES[shape_code]
    nominal = float(int(size_code))
    if nominal == 0:
        raise ValueError(f"Code de taille invalide: {size_code!r}.")
    if shape["family"] == "round" and corner_code == "M0":
        return nominal, None  # ronde metrique : diametre = code
    if not shape.get("iso_size", True):
        extra = (" ; largeur = cercle inscrit standard le plus proche de 0.6 x longueur "
                 "(--ratio = grand cote / petit cote)" if shape["family"] == "parallelogram" else "")
        return nominal, (
            f"taille {shape_code}..{size_code} : pas de correspondance normalisee pour la forme "
            f"{shape['name']} ; longueur d'arete {nominal:g} mm retenue (cote metrique directe)"
            f"{extra}, a verifier au catalogue (--size)."
        )
    # Deux passes : partie entiere stricte d'abord (S 04 -> IC 4.76 sans
    # ambiguite), puis apres arrondi au dixieme (T 11 -> IC 6.35, l = 10.998).
    # Une longueur a moins de 0.01 mm sous un entier (10.998, 21.997, 32.995)
    # n'est lue qu'arrondie : T 10, T 21 et T 32 n'existent pas.
    # Si plusieurs IC donnent le meme code dans une passe (C 04, W 03...), le
    # plus petit est retenu et l'avertissement donne la cote --size des autres.
    def strict_code(length: float) -> str | None:
        if math.ceil(length) - length < 0.01:
            return None
        return f"{int(length + 1e-9):02d}"

    for code_of in (strict_code, size_code_for_length):
        candidates = [
            ic for ic in STANDARD_IC_MM
            if code_of(iso_length_for_size(shape_code, size_for_ic(shape_code, ic))) == size_code
        ]
        if not candidates:
            continue
        size = size_for_ic(shape_code, candidates[0])
        if len(candidates) == 1:
            return size, None
        others = ", ".join(
            f"IC {ic:.3f} mm (--size {size_for_ic(shape_code, ic):.3f})" for ic in candidates[1:]
        )
        return size, (
            f"code de taille {size_code!r} ambigu pour la forme {shape['name']} : cercle inscrit "
            f"{candidates[0]:.3f} mm retenu, mais aussi possible : {others} ; a verifier au catalogue."
        )
    # Repli : le code est pris comme la longueur l en mm.
    if shape["family"] == "regular":
        size = nominal / math.tan(math.pi / shape["n"])
    else:
        size = nominal
    return size, (
        f"code de taille {size_code!r} : aucun cercle inscrit standard ne correspond pour la "
        f"forme {shape['name']} ; longueur d'arete {nominal:g} mm retenue (cote metrique "
        "directe), a verifier au catalogue (--size)."
    )


def resolve_thickness(code: str) -> tuple[float, str | None]:
    """Decode le code d'epaisseur. Retourne (epaisseur_mm, avertissement ou None)."""
    if code in THICKNESS_CODES:
        return THICKNESS_CODES[code], None
    if code.startswith("T"):
        raise ValueError(
            f"Code d'epaisseur inconnu: {code!r} (codes connus : {', '.join(THICKNESS_CODES)})."
        )
    value = float(int(code))
    return value, (
        f"code d'epaisseur {code!r} hors table normalisee ; {value:g} mm retenu (cote metrique "
        "directe), a verifier au catalogue (--thickness)."
    )


@dataclass
class Designation:
    """Designation ISO 1832 decodee."""

    raw: str
    shape_code: str
    clearance_code: str
    tolerance_code: str
    fixing_code: str
    size_code: str
    thickness_code: str
    corner_code: str
    edge_condition_code: str | None = None
    direction_code: str | None = None
    manufacturer_code: str | None = None
    wiper_code: str | None = None  # facette apres un rayon (ADMT10T308PD...)

    # -- valeurs derivees -------------------------------------------------
    shape_family: str = field(init=False)
    clearance_angle_deg: float = field(init=False)
    hole_style: str = field(init=False)
    chipbreaker_style: str = field(init=False)
    countersink_angle_deg: float | None = field(init=False)
    hole_series: str | None = field(init=False)  # serie de trous catalogue, voir hole_series()
    corner_radius_mm: float = field(init=False)
    wiper_angle_deg: float | None = field(init=False)       # kappa_r (fraisage), sinon None
    wiper_clearance_deg: float | None = field(init=False)   # metadonnee
    thickness_mm: float = field(init=False)
    size_mm: float = field(init=False)  # IC pour round/regular, longueur d'arete sinon
    ratio: float | None = field(init=False)  # grand cote / petit cote (rectangle, parallelogramme)
    inscribed_diameter_mm: float = field(init=False)
    # Approximations faites au decodage (cotes non normalisees...).
    notes: list[str] = field(init=False, default_factory=list)

    def __post_init__(self) -> None:
        for code, table, what in (
            (self.shape_code, SHAPES, "de forme"),
            (self.clearance_code, CLEARANCE_ANGLES, "d'angle de depouille"),
            (self.tolerance_code, TOLERANCE_CLASSES, "de classe de tolerance"),
            (self.fixing_code, FIXING_TYPES, "de type (trou/brise-copeaux)"),
        ):
            if code not in table:
                if table is FIXING_TYPES and code == "X":
                    raise ValueError(
                        "Type 'X' (conception speciale, hors table ISO) non pris en charge : "
                        "utilisez les parametres explicites (--shape, --hole-style, --chipbreaker...)."
                    )
                raise ValueError(f"Code {what} inconnu: {code!r}")
        if self.edge_condition_code is not None and self.edge_condition_code not in EDGE_CONDITIONS:
            raise ValueError(f"Code d'etat d'arete inconnu: {self.edge_condition_code!r}")
        if self.direction_code is not None and self.direction_code not in CUTTING_DIRECTIONS:
            raise ValueError(f"Code de sens de coupe inconnu: {self.direction_code!r}")

        shape = SHAPES[self.shape_code]
        if self.corner_code == "M0" and shape["family"] != "round":
            raise ValueError(
                f"Rayon 'M0' reserve aux plaquettes rondes (forme {self.shape_code} : "
                f"{shape['name']}) ; un angle vif se code '00'."
            )
        self.shape_family = shape["family"]
        self.clearance_angle_deg = CLEARANCE_ANGLES[self.clearance_code]
        fixing = FIXING_TYPES[self.fixing_code]
        self.hole_style = fixing["hole"]
        self.chipbreaker_style = fixing["chipbreaker"]
        self.countersink_angle_deg = fixing.get("countersink_angle")
        self.hole_series = hole_series(self.fixing_code)
        self.corner_radius_mm = corner_radius_from_code(self.corner_code)
        self.wiper_angle_deg = self.wiper_clearance_deg = None
        wiper = self.corner_code if self.corner_code.isalpha() else self.wiper_code
        if self.corner_code.isalpha() and self.wiper_code:
            raise ValueError(f"Deux codes de facette de planage: {self.corner_code + self.wiper_code!r}")
        if wiper:
            lead, relief = wiper
            if lead not in WIPER_LEAD_ANGLES:
                raise ValueError(
                    f"Angle d'attaque special ({wiper!r}, lettre Z) non pris en charge : "
                    "utilisez --wiper-angle."
                )
            self.wiper_angle_deg = WIPER_LEAD_ANGLES[lead]
            self.wiper_clearance_deg = WIPER_CLEARANCE_ANGLES.get(relief)

        self.notes = []
        if self.shape_family == "round" and self.corner_radius_mm > 0:
            self.notes.append(
                f"rayon de bec {self.corner_code!r} sans objet pour une plaquette ronde (attendu '00' ou "
                "'M0') : ignore."
            )
            self.corner_radius_mm = 0.0
        self.thickness_mm, note = resolve_thickness(self.thickness_code)
        if note:
            self.notes.append(note)
        self.size_mm, note = resolve_size(self.shape_code, self.size_code, self.corner_code)
        if note:
            self.notes.append(note)
        self.ratio = shape.get("ratio")
        if self.shape_family == "parallelogram":
            self.ratio = parallelogram_ratio(self.shape_code, self.size_mm)
        self.inscribed_diameter_mm = inscribed_diameter(
            self.shape_family, size_mm=self.size_mm, angle_deg=shape.get("angle"),
            n=shape.get("n"), ratio=self.ratio,
        )

    @property
    def shape_name(self) -> str:
        return SHAPES[self.shape_code]["name"]


_MANUFACTURER_RE = re.compile(r"^[A-Z0-9._+-]+$")

_FORMAT_HELP = (
    "Format attendu : 4 lettres, taille (2 chiffres), epaisseur (2 chiffres ou T+chiffre), "
    "bec (rayon sur 2 chiffres, M0 pour une ronde metrique, ou 2 lettres de facette de "
    "fraisage), puis eventuellement l'etat d'arete "
    f"({'/'.join(EDGE_CONDITIONS)}) et le sens de coupe ({'/'.join(CUTTING_DIRECTIONS)}). "
    "Un code fabricant se place apres un tiret. Ex. CNMG120408, CCMT09T304, "
    "RCMT1204M0, SEKN1203AFTN, CNMG120408-PM."
)


def parse_designation(text: str) -> Designation:
    """Parse une designation ISO 1832 de plaquette.

    Exemple: "CNMG120408" -> losange 80deg, depouille 0deg, tolerance M,
    trou cylindrique + brise-copeaux sur les 2 faces, IC 12.7 mm (arete
    12.90 mm), epaisseur 4.76 mm, rayon 0.8 mm.

    Les espaces sont ignores ; ce qui suit le premier tiret est conserve
    comme code fabricant (`manufacturer_code`). "MO" (lettre O) est lu
    comme "M0".
    """
    compact = re.sub(r"\s+", "", text).upper()
    base, _, manufacturer = compact.partition("-")
    m = DESIGNATION_RE.match(base)
    if not m:
        raise ValueError(f"Designation ISO 1832 invalide: {text.strip()!r}. {_FORMAT_HELP}")
    if manufacturer and not _MANUFACTURER_RE.match(manufacturer):
        # Il finit dans le nom du fichier .step par defaut.
        raise ValueError(
            f"Code fabricant invalide: {manufacturer!r} (lettres, chiffres et . _ + - seulement)."
        )
    d = m.groupdict()
    return Designation(
        raw=compact,
        shape_code=d["shape"],
        clearance_code=d["clearance"],
        tolerance_code=d["tolerance"],
        fixing_code=d["fixing"],
        size_code=d["size"],
        thickness_code=d["thickness"],
        corner_code="M0" if d["corner"] == "MO" else d["corner"],
        edge_condition_code=d["edge_cond"],
        direction_code=d["direction"],
        manufacturer_code=manufacturer or None,
        wiper_code=d["wiper"],
    )
