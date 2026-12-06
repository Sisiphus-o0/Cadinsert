"""Generation des contours 2D (vue de dessus) des plaquettes, centres en (0,0).

Chaque fonction retourne une liste de sommets (x, y) en mm, dans l'ordre
(sens trigonometrique), formant le contour de la plaquette avant application
du rayon de bec.

Ce module ne depend que de `math` : il sert aussi au decodage des tailles
ISO (iso1832.py) et aux verifications de parametres (params.py).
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
    """Losange : cote et angle aigu donnes.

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


def parallelogram(edge_mm: float, acute_angle_deg: float, ratio: float) -> list[tuple[float, float]]:
    """Parallelogramme : grand cote `edge_mm` (arete de coupe principale, le
    long de X), petit cote `edge_mm / ratio`, angle aigu donne. Le premier
    sommet est un sommet aigu."""
    a = edge_mm
    b = edge_mm / ratio
    theta = math.radians(acute_angle_deg)
    bx, by = b * math.cos(theta), b * math.sin(theta)
    pts = [(0.0, 0.0), (a, 0.0), (a + bx, by), (bx, by)]
    cx = sum(p[0] for p in pts) / 4.0
    cy = sum(p[1] for p in pts) / 4.0
    return [(x - cx, y - cy) for x, y in pts]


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


# Indices des sommets "principaux" (pointes de coupe) du trigone retourne
# par `trigon()` ; les autres sommets sont les coudes a 240 - angle.
TRIGON_PRIMARY_VERTICES = (1, 3, 5)


def trigon(segment_mm: float, corner_angle_deg: float) -> list[tuple[float, float]]:
    """Trigone : hexagone a symetrie 3, sommets alternant un angle de coin
    "principal" (`corner_angle_deg`, les 3 pointes de coupe -- 80deg pour la
    forme W) et un angle "secondaire" (240 - corner_angle_deg), un coude au
    milieu de chaque cote du triangle de base. C'est ce qui distingue un
    trigone (W) d'un triangle simple (T) : 6 sommets et 6 aretes, pas 3.

    La somme des angles interieurs d'un hexagone valant 720deg, on a bien
    3*corner_angle_deg + 3*secondary_angle_deg = 720deg par construction.

    `segment_mm` est la longueur de chacun des 6 segments, qui est la
    longueur d'arete de coupe "l" designee par le code de taille ISO 1832
    (ex. WNMG 08... : l = 8.7 mm pour un cercle inscrit de 12.7 mm).
    """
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
    if shape_family == "parallelogram":
        assert angle_deg is not None and ratio is not None
        return parallelogram(size_mm, angle_deg, ratio)
    if shape_family == "rectangle":
        assert ratio is not None
        return rectangle(size_mm, ratio)
    raise ValueError(f"Famille de forme inconnue: {shape_family!r}")


def corner_vertex_indices(shape_family: str, vertex_count: int) -> tuple[int, ...]:
    """Sommets recevant le rayon de bec : les pointes de coupe seulement pour
    le trigone, tous les sommets pour les autres formes."""
    if shape_family == "trigon":
        return TRIGON_PRIMARY_VERTICES
    return tuple(range(vertex_count))


def cutting_corner_indices(shape_family: str, vertex_count: int) -> tuple[int, ...]:
    """Pointes de coupe : les sommets aigus des losanges et parallelogrammes,
    les 3 pointes du trigone, tous les sommets des autres formes. Le premier
    indice est le bec de reference (positionnement, `reference_corner`)."""
    if shape_family in ("rhombus", "parallelogram"):
        return (0, 2)
    return corner_vertex_indices(shape_family, vertex_count)


def _distance_origin_to_line(a: tuple[float, float], b: tuple[float, float]) -> float:
    (ax, ay), (bx, by) = a, b
    return abs(ax * by - ay * bx) / math.dist(a, b)


def inscribed_diameter(shape_family: str, *, size_mm: float, angle_deg: float | None = None,
                       n: int | None = None, ratio: float | None = None) -> float:
    """Diametre du plus grand cercle centre en (0,0) contenu dans le contour :
    le cercle inscrit (IC) pour toutes les formes qui en ont un, la largeur
    pour le rectangle. Independant du rayon de bec (les conges ne touchent
    pas le milieu des aretes)."""
    profile = profile_for_shape(shape_family, size_mm=size_mm, angle_deg=angle_deg, n=n, ratio=ratio)
    if profile is None:
        return size_mm
    k = len(profile)
    return 2.0 * min(_distance_origin_to_line(profile[i], profile[(i + 1) % k]) for i in range(k))


def _interior_angle(prev: tuple[float, float], vertex: tuple[float, float],
                    nxt: tuple[float, float]) -> float:
    v1 = (prev[0] - vertex[0], prev[1] - vertex[1])
    v2 = (nxt[0] - vertex[0], nxt[1] - vertex[1])
    cos_a = (v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
    return math.acos(max(-1.0, min(1.0, cos_a)))


def _unit(dx: float, dy: float) -> tuple[float, float]:
    length = math.hypot(dx, dy)
    return dx / length, dy / length


def wiper_facets(profile: list[tuple[float, float]], corners: tuple[int, ...], *,
                 lead_angle_deg: float, facet_mm: float,
                 hand: str | None = None) -> tuple[list[tuple[float, float]], tuple[int, ...]]:
    """Remplace chaque sommet de `corners` par une facette de planage (plaquettes
    de fraisage, position 7 a deux lettres de l'ISO 1832).

    La facette, de longueur `facet_mm`, est parallele a l'avance : elle fait
    l'angle d'attaque `lead_angle_deg` (kappa_r) avec l'arete principale. Pour
    le sens "R" (ou neutre), l'arete principale est celle qui arrive au sommet
    dans l'ordre trigonometrique ; pour "L", celle qui en part.

    Retourne le nouveau contour et les indices des extremites des facettes.
    Leve ValueError si la facette ne tient pas.
    """
    k = len(profile)
    cut = {}
    for i in corners:
        prev, v, nxt = profile[i - 1], profile[i], profile[(i + 1) % k]
        phi = _interior_angle(prev, v, nxt)
        kappa = math.radians(lead_angle_deg)
        if kappa <= 0 or phi + kappa >= math.pi - 1e-9:
            raise ValueError(
                f"Angle d'attaque de {lead_angle_deg:g} deg impossible sur un bec de "
                f"{math.degrees(phi):.4g} deg (il doit rester inferieur a "
                f"{180 - math.degrees(phi):.4g} deg)."
            )
        main_len = facet_mm * math.sin(phi + kappa) / math.sin(phi)  # le long de l'arete principale
        other_len = facet_mm * math.sin(kappa) / math.sin(phi)
        d_in, d_out = (other_len, main_len) if hand == "L" else (main_len, other_len)
        u_in = _unit(prev[0] - v[0], prev[1] - v[1])
        u_out = _unit(nxt[0] - v[0], nxt[1] - v[1])
        a = (v[0] + d_in * u_in[0], v[1] + d_in * u_in[1])
        b = (v[0] + d_out * u_out[0], v[1] + d_out * u_out[1])
        cut[i] = (a, b, d_in, d_out)
    # Les facettes des deux extremites d'une arete ne doivent pas se chevaucher.
    for i in range(k):
        j = (i + 1) % k
        used = (cut[i][3] if i in cut else 0.0) + (cut[j][2] if j in cut else 0.0)
        if used >= math.dist(profile[i], profile[j]) - 1e-6:
            raise ValueError(
                f"Facette de planage de {facet_mm} mm trop longue pour cette plaquette "
                "(--wiper-length)."
            )
    out: list[tuple[float, float]] = []
    facet_ends: list[int] = []
    for i, v in enumerate(profile):
        if i in cut:
            facet_ends += [len(out), len(out) + 1]
            out += [cut[i][0], cut[i][1]]
        else:
            out.append(v)
    return out, tuple(facet_ends)


def insert_outline(shape_family: str, *, size_mm: float, angle_deg: float | None = None,
                   n: int | None = None, ratio: float | None = None,
                   wiper_angle_deg: float | None = None, wiper_length_mm: float | None = None,
                   hand: str | None = None) -> tuple[list[tuple[float, float]] | None, tuple[int, ...]]:
    """Contour final de la face de coupe (avant rayon de bec) et indices des
    sommets qui recoivent le rayon de bec. (None, ()) pour une forme ronde."""
    profile = profile_for_shape(shape_family, size_mm=size_mm, angle_deg=angle_deg, n=n, ratio=ratio)
    if profile is None:
        return None, ()
    if shape_family == "parallelogram" and hand == "L":
        # Les parallelogrammes "L" sont l'image miroir des "R".
        profile = [(-x, y) for x, y in reversed(profile)]
        profile = profile[-1:] + profile[:-1]  # garder le bec de reference en tete
    if wiper_angle_deg is None:
        return profile, corner_vertex_indices(shape_family, len(profile))
    corners = cutting_corner_indices(shape_family, len(profile))
    if shape_family == "parallelogram":
        # L'arete principale est le grand cote : celui qui part du bec dans
        # l'ordre trigonometrique pour "R", celui qui y arrive pour le miroir "L".
        hand = "R" if hand == "L" else "L"
    return wiper_facets(profile, corners, lead_angle_deg=wiper_angle_deg,
                        facet_mm=wiper_length_mm, hand=hand)


def reference_corner(shape_family: str, *, size_mm: float, angle_deg: float | None = None,
                     n: int | None = None, ratio: float | None = None,
                     hand: str | None = None) -> tuple[tuple[float, float], float]:
    """Pointe theorique (intersection des aretes, avant rayon de bec et
    facette) du bec de reference, et direction de sa bissectrice exterieure
    (radians). Pour une plaquette ronde : le point du cercle sur +X."""
    profile, _ = insert_outline(shape_family, size_mm=size_mm, angle_deg=angle_deg, n=n,
                                ratio=ratio, hand=hand)
    if profile is None:
        return (size_mm / 2.0, 0.0), 0.0
    k = len(profile)
    i = cutting_corner_indices(shape_family, k)[0]
    prev, v, nxt = profile[i - 1], profile[i], profile[(i + 1) % k]
    u_in = _unit(prev[0] - v[0], prev[1] - v[1])
    u_out = _unit(nxt[0] - v[0], nxt[1] - v[1])
    return v, math.atan2(-(u_in[1] + u_out[1]), -(u_in[0] + u_out[0]))


def max_corner_radius_for(vertices: list[tuple[float, float]] | None,
                          filleted_indices: tuple[int, ...]) -> float:
    """Plus grand rayon de bec geometriquement possible sur un contour : sur
    chaque arete, les longueurs de tangence des conges de ses deux extremites
    (r / tan(angle/2)) doivent tenir dans la longueur de l'arete."""
    if vertices is None:
        return math.inf
    profile = vertices
    k = len(profile)
    filleted = set(filleted_indices)
    # Longueur de tangence par mm de rayon, a chaque sommet.
    per_radius = [
        1.0 / math.tan(_interior_angle(profile[i - 1], profile[i], profile[(i + 1) % k]) / 2.0)
        if i in filleted else 0.0
        for i in range(k)
    ]
    limits = []
    for i in range(k):
        j = (i + 1) % k
        coeff = per_radius[i] + per_radius[j]
        if coeff > 0:
            limits.append(math.dist(profile[i], profile[j]) / coeff)
    return min(limits) if limits else math.inf


def max_corner_radius(shape_family: str, *, size_mm: float, angle_deg: float | None = None,
                      n: int | None = None, ratio: float | None = None) -> float:
    """Plus grand rayon de bec d'une forme de base (sans facette). `math.inf`
    pour une forme ronde."""
    return max_corner_radius_for(*insert_outline(shape_family, size_mm=size_mm, angle_deg=angle_deg,
                                                 n=n, ratio=ratio))
