import math

from cadinsert.polygons import equilateral_triangle, regular_polygon, rhombus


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
