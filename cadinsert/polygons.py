"""Generation des contours 2D (vue de dessus) des plaquettes, centres en (0,0).

Chaque fonction retourne une liste de sommets (x, y) en mm, dans l'ordre
(sens trigonometrique), formant le contour de la plaquette avant application
du rayon de bec.
"""

from __future__ import annotations

import math


def round_profile_radius(ic_mm: float) -> float:
    """Plaquette ronde : retourne simplement le rayon (pas de polygone)."""
    return ic_mm / 2.0


def regular_polygon(ic_mm: float, n: int) -> list[tuple[float, float]]:
    """Polygone regulier a n cotes, de cercle inscrit (IC) donne."""
    apothem = ic_mm / 2.0
    vertex_radius = apothem / math.cos(math.pi / n)
    # Premier sommet en haut a droite, orientation symetrique par rapport
    # aux axes X et Y pour un rendu previsible.
    start_angle = math.pi / n
    return [
        (
            vertex_radius * math.cos(start_angle + 2 * math.pi * k / n),
            vertex_radius * math.sin(start_angle + 2 * math.pi * k / n),
        )
        for k in range(n)
    ]


def equilateral_triangle(edge_mm: float) -> list[tuple[float, float]]:
    circumradius = edge_mm / math.sqrt(3)
    angles = [math.pi / 2, math.pi / 2 + 2 * math.pi / 3, math.pi / 2 + 4 * math.pi / 3]
    return [(circumradius * math.cos(a), circumradius * math.sin(a)) for a in angles]


def rhombus(edge_mm: float, acute_angle_deg: float) -> list[tuple[float, float]]:
    """Losange/parallelogramme : cote et angle aigu donnes.

    Sommets aigus sur l'axe X, sommets obtus sur l'axe Y.
    """
    theta = math.radians(acute_angle_deg)
    d1 = 2 * edge_mm * math.cos(theta / 2)  # grande diagonale (X)
    d2 = 2 * edge_mm * math.sin(theta / 2)  # petite diagonale (Y)
    return [
        (d1 / 2, 0.0),
        (0.0, d2 / 2),
        (-d1 / 2, 0.0),
        (0.0, -d2 / 2),
    ]


def rectangle(edge_mm: float, ratio: float) -> list[tuple[float, float]]:
    """Rectangle : `edge_mm` = petit cote, `ratio` = grand/petit cote."""
    width = edge_mm
    length = edge_mm * ratio
    return [
        (length / 2, width / 2),
        (-length / 2, width / 2),
        (-length / 2, -width / 2),
        (length / 2, -width / 2),
    ]


def _trigon_hexagon(segment_mm: float, corner_angle_deg: float) -> list[tuple[float, float]]:
    """Hexagone brut a symetrie 3, avec `segment_mm` la longueur de chacun
    des 6 petits segments (pas la cote nominale de la plaquette -- voir
    `trigon()`)."""
    secondary_angle_deg = 240.0 - corner_angle_deg
    ext_primary = 180.0 - corner_angle_deg
    ext_secondary = 180.0 - secondary_angle_deg
    turns = [ext_primary, ext_secondary] * 3

    x, y = 0.0, 0.0
    heading = 0.0
    pts = [(x, y)]
    for turn in turns[:-1]:
        x += segment_mm * math.cos(math.radians(heading))
        y += segment_mm * math.sin(math.radians(heading))
        pts.append((x, y))
        heading += turn

    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [(px - cx, py - cy) for px, py in pts]


def trigon(edge_mm: float, corner_angle_deg: float) -> list[tuple[float, float]]:
    """Trigone : hexagone a symetrie 3, sommets alternant un angle de coin
    "principal" (`corner_angle_deg`, les 3 pointes de coupe -- 80deg pour la
    forme W) et un angle "secondaire" complementaire (240 - corner_angle_deg),
    un leger coude au milieu de chaque cote nominal du triangle. C'est ce qui
    distingue visuellement un trigone (W) d'un triangle simple (T) : 6
    sommets et 6 aretes, pas 3.

    La somme des angles interieurs d'un hexagone valant 720deg, on a bien
    3*corner_angle_deg + 3*secondary_angle_deg = 720deg par construction.

    `edge_mm` est la cote nominale de l'arete de coupe : la distance en
    ligne droite entre deux pointes principales consecutives (comme pour
    les autres formes non-round/regular), pas la longueur des petits
    segments de l'hexagone -- ceux-ci sont recalcules pour que cette corde
    fasse bien `edge_mm`.
    """
    unit = _trigon_hexagon(1.0, corner_angle_deg)
    primaries = [unit[i] for i in (1, 3, 5)]
    chord = math.hypot(primaries[0][0] - primaries[1][0], primaries[0][1] - primaries[1][1])
    scale = edge_mm / chord
    return [(x * scale, y * scale) for x, y in unit]


def profile_for_shape(shape_family: str, *, size_mm: float, angle_deg: float | None,
                       n: int | None, ratio: float | None) -> list[tuple[float, float]] | None:
    """Retourne le contour polygonal, ou None pour une forme ronde (cercle pur)."""
    if shape_family == "round":
        return None
    if shape_family == "regular":
        assert n is not None
        return regular_polygon(size_mm, n)
    if shape_family == "triangle":
        return equilateral_triangle(size_mm)
    if shape_family == "trigon":
        assert angle_deg is not None
        return trigon(size_mm, angle_deg)
    if shape_family == "rhombus":
        assert angle_deg is not None
        return rhombus(size_mm, angle_deg)
    if shape_family == "rectangle":
        assert ratio is not None
        return rectangle(size_mm, ratio)
    raise ValueError(f"Famille de forme inconnue: {shape_family!r}")
