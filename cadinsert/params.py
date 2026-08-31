"""Parametres geometriques explicites d'une plaquette, independants du
mode de saisie (designation ISO decodee, ou options CLI explicites).

C'est cette structure, et non la designation brute, que consomme le
constructeur de solide (`solid.py`). Cela permet de partir d'une
designation ISO 1832 puis de surcharger n'importe quelle cote via la CLI
(--ic, --thickness, --hole-diameter, ...).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from .iso1832 import SHAPES, Designation

# Rapport diametre de fraisure / diametre d'alesage (voir solid.py::_hole_cutter).
# Partage ici pour pouvoir verifier le degagement avec le brise-copeaux.
COUNTERSINK_DIAMETER_RATIO = 1.7

# Marge de securite entre le bord de la fraisure/trou et le debut de la
# gorge de brise-copeaux, pour eviter une intersection en biseau qui
# produirait un fouillis de micro-facettes (visible comme un chanfrein
# "bombe" et des rainures mal formees).
_HOLE_CLEARANCE_MARGIN_MM = 0.3
_MIN_CHIPBREAKER_WIDTH_MM = 0.3
_MIN_CHIPBREAKER_LAND_MM = 0.2


def _nominal_inradius_mm(shape_family: str, size_mm: float, angle_deg: float | None) -> float:
    """Distance nominale du centre au bord (avant conge/depouille), pour
    verifier qu'une gorge de brise-copeaux erodee de `land+width` reste bien
    en dehors du trou/de la fraisure centrale."""
    if shape_family in ("round", "regular"):
        return size_mm / 2.0  # size_mm = IC (diametre du cercle inscrit)
    if shape_family in ("triangle", "trigon"):
        return size_mm / (2.0 * math.sqrt(3.0))
    if shape_family == "rhombus":
        assert angle_deg is not None
        return size_mm * math.sin(math.radians(angle_deg)) / 2.0
    if shape_family == "rectangle":
        return size_mm / 2.0  # size_mm = petit cote
    raise ValueError(f"Famille de forme inconnue: {shape_family!r}")


@dataclass
class InsertParams:
    label: str

    shape_family: str          # "round" | "regular" | "triangle" | "trigon" | "rhombus" | "rectangle"
    n: int | None               # nb de cotes (famille "regular")
    angle_deg: float | None     # angle aigu / caracteristique (rhombus, trigon)
    ratio: float | None         # grand cote / petit cote (rectangle)

    size_mm: float               # IC (round/regular) ou longueur d'arete (autres)
    thickness_mm: float
    corner_radius_mm: float
    clearance_angle_deg: float  # angle de depouille (0 = face laterale verticale)

    hole_style: str = "none"     # "none" | "plain" | "countersunk_one" | "countersunk_both"
    hole_diameter_mm: float | None = None
    countersink_angle_deg: float = 90.0
    countersink_profile: str = "conical"  # "conical" | "curved" (siege spherique/torique)

    chipbreaker_style: str = "none"  # "none" | "one" | "both"
    chipbreaker_land_mm: float | None = None
    chipbreaker_width_mm: float | None = None
    chipbreaker_depth_mm: float | None = None

    edge_honing_mm: float = 0.0
    edge_chamfer_mm: float = 0.0
    edge_chamfer_angle_deg: float = 20.0

    def resolved(self) -> "InsertParams":
        """Retourne une copie avec les valeurs par defaut derivees calculees
        (diametre de trou, cotes de brise-copeaux) quand elles ne sont pas
        deja fixees explicitement.
        """
        p = replace(self)
        if p.hole_style != "none" and p.hole_diameter_mm is None:
            # Ratio usuel constructeur : trou ~ 35% de la cote nominale.
            p.hole_diameter_mm = round(p.size_mm * 0.35, 2)
        if p.chipbreaker_style != "none":
            if p.chipbreaker_land_mm is None:
                p.chipbreaker_land_mm = max(0.3, round(p.size_mm * 0.10, 2))
            if p.chipbreaker_width_mm is None:
                p.chipbreaker_width_mm = max(0.5, round(p.size_mm * 0.18, 2))
            if p.chipbreaker_depth_mm is None:
                p.chipbreaker_depth_mm = max(0.05, round(p.thickness_mm * 0.08, 3))
            p._clamp_chipbreaker_to_hole()
        return p

    def _clamp_chipbreaker_to_hole(self) -> None:
        """Reduit (ou desactive) la gorge de brise-copeaux si elle empieterait
        sur le trou/la fraisure centrale, ce qui produirait sinon une
        intersection degeneree (chanfrein "bombe", micro-facettes)."""
        if self.hole_style == "none" or not self.hole_diameter_mm:
            return
        if self.hole_style in ("countersunk_one", "countersunk_both"):
            hole_extent_radius = self.hole_diameter_mm * COUNTERSINK_DIAMETER_RATIO / 2.0
        else:
            hole_extent_radius = self.hole_diameter_mm / 2.0
        clearance_needed = hole_extent_radius + _HOLE_CLEARANCE_MARGIN_MM

        inradius = _nominal_inradius_mm(self.shape_family, self.size_mm, self.angle_deg)
        max_erosion = inradius - clearance_needed

        land = self.chipbreaker_land_mm or 0.0
        width = self.chipbreaker_width_mm or 0.0
        if land + width <= max_erosion:
            return  # deja assez de degagement

        if max_erosion <= _MIN_CHIPBREAKER_LAND_MM + _MIN_CHIPBREAKER_WIDTH_MM:
            # Pas assez de place pour une gorge exploitable : on la retire.
            self.chipbreaker_style = "none"
            self.chipbreaker_land_mm = None
            self.chipbreaker_width_mm = None
            self.chipbreaker_depth_mm = None
            return

        width = max(_MIN_CHIPBREAKER_WIDTH_MM, max_erosion - land)
        if land + width > max_erosion:
            land = max(_MIN_CHIPBREAKER_LAND_MM, max_erosion - width)
        self.chipbreaker_land_mm = round(land, 3)
        self.chipbreaker_width_mm = round(width, 3)


EDGE_CONDITION_DEFAULTS = {
    "F": {},  # arete vive : rien
    "E": {"edge_honing_mm": 0.03},
    "T": {"edge_chamfer_mm": 0.15, "edge_chamfer_angle_deg": 20.0},
    "S": {"edge_honing_mm": 0.02, "edge_chamfer_mm": 0.15, "edge_chamfer_angle_deg": 20.0},
}


def params_from_designation(d: Designation) -> InsertParams:
    shape = SHAPES[d.shape_code]
    p = InsertParams(
        label=d.raw,
        shape_family=shape["family"],
        n=shape.get("n"),
        angle_deg=shape.get("angle"),
        ratio=shape.get("ratio"),
        size_mm=d.size_mm,
        thickness_mm=d.thickness_mm,
        corner_radius_mm=d.corner_radius_mm,
        clearance_angle_deg=d.clearance_angle_deg,
        hole_style=d.hole_style,
        chipbreaker_style=d.chipbreaker_style,
    )
    if d.edge_condition_code and d.edge_condition_code in EDGE_CONDITION_DEFAULTS:
        for k, v in EDGE_CONDITION_DEFAULTS[d.edge_condition_code].items():
            setattr(p, k, v)
    return p
