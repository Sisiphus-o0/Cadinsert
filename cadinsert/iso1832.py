"""Parsing de la designation ISO 1832 des plaquettes de tournage.

Reference generale (norme ISO 1832 "Indexable inserts for cutting tools -
Designation"). Les codes LETTRES (forme, angle de depouille, type de
fixation/brise-copeaux, condition d'arete, sens de coupe) sont normalises
et sans ambiguite : ils sont repris tels quels ci-dessous.

Les codes NUMERIQUES (taille, epaisseur) derivent historiquement de series
imperiales et varient legerement d'un fabricant a l'autre selon la forme.
Ce module applique la convention "metrique directe" couramment documentee
(le code correspond a la cote nominale en mm) : c'est une approximation
raisonnable pour un desin generique, mais PAS une garantie de conformite
catalogue constructeur. Utilisez les options --ic/--edge-length/--thickness
de la CLI pour forcer des cotes exactes issues d'un catalogue.

Le rayon de bec (position 8) suit en revanche une table numerique exacte
et sans ambiguite (mm = code / 10), reprise telle quelle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re


# ---------------------------------------------------------------------------
# Position 1 : forme de la plaquette
# ---------------------------------------------------------------------------
# family: "round" | "regular" (polygone regulier a n cotes) | "rhombus"
#         (losange/parallelogramme defini par angle aigu) | "rectangle"
#         | "triangle" | "trigon" (triangle a coins alternes, approxime ici
#         par un triangle equilateral -- limitation documentee au README)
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
    "M": {"name": "Losange 86deg", "family": "rhombus", "angle": 86.0},
    "V": {"name": "Losange 35deg", "family": "rhombus", "angle": 35.0},
    "K": {"name": "Parallelogramme 55deg", "family": "rhombus", "angle": 55.0},
    "A": {"name": "Parallelogramme 85deg", "family": "rhombus", "angle": 85.0},
    "B": {"name": "Parallelogramme 82deg", "family": "rhombus", "angle": 82.0},
    "L": {"name": "Rectangulaire", "family": "rectangle", "ratio": 2.0},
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
# Position 3 : classe de tolerance -- metadata seulement, sans effet
# geometrique (les tolerances dimensionnelles ne sont pas modelisees).
# ---------------------------------------------------------------------------
TOLERANCE_CLASSES = {"A", "C", "E", "F", "G", "H", "J", "K", "L", "M", "U"}

# ---------------------------------------------------------------------------
# Position 4 : type (trou de fixation / brise-copeaux)
# ---------------------------------------------------------------------------
# hole: "none" | "plain" | "countersunk_one" | "countersunk_both"
# chipbreaker: "none" | "one" | "both"
FIXING_TYPES: dict[str, dict] = {
    "N": {"hole": "none", "chipbreaker": "none"},
    "R": {"hole": "none", "chipbreaker": "one"},
    "F": {"hole": "none", "chipbreaker": "both"},
    "A": {"hole": "plain", "chipbreaker": "none"},
    "B": {"hole": "countersunk_one", "chipbreaker": "none"},
    "C": {"hole": "countersunk_both", "chipbreaker": "none"},
    "M": {"hole": "plain", "chipbreaker": "one"},
    "H": {"hole": "countersunk_one", "chipbreaker": "one"},
    "G": {"hole": "plain", "chipbreaker": "both"},
    "J": {"hole": "countersunk_both", "chipbreaker": "both"},
    "T": {"hole": "countersunk_one", "chipbreaker": "none"},
    "W": {"hole": "countersunk_one", "chipbreaker": "none"},
    "Q": {"hole": "countersunk_both", "chipbreaker": "none"},
    "U": {"hole": "countersunk_both", "chipbreaker": "both"},
}

# ---------------------------------------------------------------------------
# Position 8 : rayon de bec -- table exacte, mm = code / 10
# ---------------------------------------------------------------------------
def corner_radius_from_code(code: str) -> float:
    if code == "00":
        return 0.0
    return int(code) / 10.0


# ---------------------------------------------------------------------------
# Position 9 (optionnelle) : condition d'arete de coupe
# ---------------------------------------------------------------------------
EDGE_CONDITIONS = {
    "F": "vive (sharp)",
    "E": "arrondie / honee (honed)",
    "T": "chanfreinee (chamfered)",
    "S": "chanfreinee + honee",
}

# ---------------------------------------------------------------------------
# Position 10 (optionnelle) : sens de coupe
# ---------------------------------------------------------------------------
CUTTING_DIRECTIONS = {"R": "droite", "L": "gauche", "N": "neutre"}


DESIGNATION_RE = re.compile(
    r"^(?P<shape>[A-Z])"
    r"(?P<clearance>[A-Z])"
    r"(?P<tolerance>[A-Z])"
    r"(?P<fixing>[A-Z])"
    r"(?P<size>\d{2})"
    r"(?P<thickness>\d{2})"
    r"(?P<corner>\d{2})"
    r"(?P<edge_cond>[A-Z])?"
    r"(?P<direction>[A-Z])?$"
)


@dataclass
class Designation:
    """Designation ISO 1832 decodee (plaquette de tournage)."""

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

    # -- valeurs derivees -------------------------------------------------
    shape_family: str = field(init=False)
    clearance_angle_deg: float = field(init=False)
    hole_style: str = field(init=False)
    chipbreaker_style: str = field(init=False)
    corner_radius_mm: float = field(init=False)
    thickness_mm: float = field(init=False)
    size_mm: float = field(init=False)  # IC pour round/regular, edge length sinon

    def __post_init__(self) -> None:
        shape = SHAPES[self.shape_code]
        self.shape_family = shape["family"]
        self.clearance_angle_deg = CLEARANCE_ANGLES[self.clearance_code]
        fixing = FIXING_TYPES[self.fixing_code]
        self.hole_style = fixing["hole"]
        self.chipbreaker_style = fixing["chipbreaker"]
        self.corner_radius_mm = corner_radius_from_code(self.corner_code)
        # Convention metrique directe -- voir docstring du module.
        self.thickness_mm = float(int(self.thickness_code))
        self.size_mm = float(int(self.size_code))

    @property
    def shape_name(self) -> str:
        return SHAPES[self.shape_code]["name"]


def parse_designation(text: str) -> Designation:
    """Parse une designation ISO 1832 de plaquette de tournage.

    Exemple: "CNMG120408" -> losange 80deg, depouille 0deg, tolerance M,
    trou + brise-copeaux 1 face, taille 12mm, epaisseur 4mm, rayon 0.8mm.
    """
    text = text.strip().upper()
    m = DESIGNATION_RE.match(text)
    if not m:
        raise ValueError(
            f"Designation ISO 1832 invalide: {text!r}. "
            "Format attendu: 4 lettres + 6 chiffres (+2 lettres optionnelles), "
            "ex. CNMG120408."
        )
    d = m.groupdict()
    if d["shape"] not in SHAPES:
        raise ValueError(f"Code de forme inconnu: {d['shape']!r}")
    if d["clearance"] not in CLEARANCE_ANGLES:
        raise ValueError(f"Code d'angle de depouille inconnu: {d['clearance']!r}")
    if d["tolerance"] not in TOLERANCE_CLASSES:
        raise ValueError(f"Code de classe de tolerance inconnu: {d['tolerance']!r}")
    if d["fixing"] not in FIXING_TYPES:
        raise ValueError(f"Code de type (trou/brise-copeaux) inconnu: {d['fixing']!r}")

    return Designation(
        raw=text,
        shape_code=d["shape"],
        clearance_code=d["clearance"],
        tolerance_code=d["tolerance"],
        fixing_code=d["fixing"],
        size_code=d["size"],
        thickness_code=d["thickness"],
        corner_code=d["corner"],
        edge_condition_code=d.get("edge_cond"),
        direction_code=d.get("direction"),
    )
