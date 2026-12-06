import math

import pytest

from cadinsert.polygons import (
    TRIGON_PRIMARY_VERTICES,
    equilateral_triangle,
    inscribed_diameter,
    max_corner_radius,
    regular_polygon,
    rhombus,
    trigon,
)


def test_regular_polygon_vertex_count_and_inscribed_circle():
    pts = regular_polygon(ic_mm=10.0, n=6)
    assert len(pts) == 6
    apothem = min(math.hypot(*p) * math.cos(math.pi / 6) for p in pts)
    assert math.isclose(apothem, 5.0, rel_tol=1e-6)


def test_equilateral_triangle_edge_length():
    pts = equilateral_triangle(edge_mm=12.0)
    for i in range(3):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % 3]
        edge = math.hypot(x2 - x1, y2 - y1)
        assert math.isclose(edge, 12.0, rel_tol=1e-6)


def test_rhombus_angle():
    pts = rhombus(edge_mm=12.0, acute_angle_deg=80.0)
    right, top, left, bottom = pts
    v1 = (top[0] - right[0], top[1] - right[1])
    v2 = (bottom[0] - right[0], bottom[1] - right[1])
    dot = v1[0] * v2[0] + v1[1] * v2[1]
    n1 = math.hypot(*v1)
    n2 = math.hypot(*v2)
    angle = math.degrees(math.acos(dot / (n1 * n2)))
    assert math.isclose(angle, 80.0, rel_tol=1e-3)


def test_trigon_segments_angles_and_inscribed_circle():
    pts = trigon(8.7, 80.0)  # WNMG 08 : l = 8.7 mm, IC 12.7 mm
    assert len(pts) == 6
    for i in range(6):
        assert math.dist(pts[i], pts[(i + 1) % 6]) == pytest.approx(8.7)
    for i in range(6):
        prev, v, nxt = pts[i - 1], pts[i], pts[(i + 1) % 6]
        a1 = math.atan2(prev[1] - v[1], prev[0] - v[0])
        a2 = math.atan2(nxt[1] - v[1], nxt[0] - v[0])
        angle = math.degrees(abs(a1 - a2)) % 360
        angle = min(angle, 360 - angle)
        assert angle == pytest.approx(80.0 if i in TRIGON_PRIMARY_VERTICES else 160.0, abs=1e-6)
    assert inscribed_diameter("trigon", size_mm=8.7, angle_deg=80.0) == pytest.approx(12.7, abs=0.05)


@pytest.mark.parametrize("family, kwargs, expected", [
    ("round", {"size_mm": 12.0}, 12.0),
    ("regular", {"size_mm": 12.7, "n": 4}, 12.7),
    ("triangle", {"size_mm": 16.5}, 16.5 / math.sqrt(3)),
    ("rhombus", {"size_mm": 12.9, "angle_deg": 80.0}, 12.9 * math.sin(math.radians(80))),
    ("rectangle", {"size_mm": 10.0, "ratio": 2.0}, 10.0),
])
def test_inscribed_diameter(family, kwargs, expected):
    assert inscribed_diameter(family, **kwargs) == pytest.approx(expected)


def test_max_corner_radius():
    # Carre : tangence = r de chaque cote -> r max = cote / 2.
    assert max_corner_radius("regular", size_mm=10.0, n=4) == pytest.approx(5.0)
    # Trigone : seules les 3 pointes sont arrondies -> r max = l * tan(40deg).
    assert max_corner_radius("trigon", size_mm=8.7, angle_deg=80.0) == pytest.approx(
        8.7 * math.tan(math.radians(40.0)))
    assert max_corner_radius("round", size_mm=12.0) == math.inf


def test_parallelogram_sides_and_angle():
    from cadinsert.polygons import parallelogram
    pts = parallelogram(16.0, 85.0, 1.6)
    assert math.dist(pts[0], pts[1]) == pytest.approx(16.0)
    assert math.dist(pts[1], pts[2]) == pytest.approx(10.0)
    assert inscribed_diameter("parallelogram", size_mm=16.0, angle_deg=85.0, ratio=1.6) == pytest.approx(
        10.0 * math.sin(math.radians(85)))


def test_wiper_facets_square_45():
    from cadinsert.polygons import insert_outline
    pts, facet_ends = insert_outline("regular", size_mm=12.7, n=4, wiper_angle_deg=45.0,
                                     wiper_length_mm=1.5)
    assert len(pts) == 8 and len(facet_ends) == 8
    for i in range(0, 8, 2):
        assert math.dist(pts[i], pts[i + 1]) == pytest.approx(1.5)


def test_wiper_facet_lead_angle():
    from cadinsert.polygons import insert_outline
    # Carre, kappa_r 75deg, sens R : la facette fait 75deg avec l'arete qui arrive au bec.
    pts, _ = insert_outline("regular", size_mm=12.7, n=4, wiper_angle_deg=75.0, wiper_length_mm=1.5,
                            hand="R")
    a, b, prev = pts[0], pts[1], pts[-1]
    main = (a[0] - prev[0], a[1] - prev[1])
    facet = (b[0] - a[0], b[1] - a[1])
    cos = (main[0] * facet[0] + main[1] * facet[1]) / (math.hypot(*main) * math.hypot(*facet))
    assert math.degrees(math.acos(cos)) == pytest.approx(75.0)


def test_wiper_facet_too_long_raises():
    from cadinsert.polygons import insert_outline
    with pytest.raises(ValueError, match="trop longue"):
        insert_outline("regular", size_mm=12.7, n=4, wiper_angle_deg=45.0, wiper_length_mm=12.0)
