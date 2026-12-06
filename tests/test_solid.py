import math
import warnings
from dataclasses import replace
from itertools import cycle

import pytest
from build123d import Axis, GeomType

from cadinsert.iso1832 import FIXING_TYPES, SHAPES, parse_designation
from cadinsert.milling import milling_params_from_designation
from cadinsert.params import params_from_designation
from cadinsert.solid import build_turning_insert, export_insert_step


def P(designation: str):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return params_from_designation(parse_designation(designation))


def build(params):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return build_turning_insert(params)


def planar_faces_at(part, top: bool):
    bb = part.bounding_box()
    z = bb.max.Z if top else bb.min.Z
    return [f for f in part.faces() if f.geom_type == GeomType.PLANE and abs(f.center().Z - z) < 1e-6]


def _matrix():
    clearances = cycle("NCPG")
    for shape in SHAPES:
        size = {"W": "08", "H": "09", "P": "09", "O": "06", "T": "16", "V": "16", "D": "15",
                "A": "16", "B": "16", "K": "16"}.get(shape, "12")
        corner = "M0" if shape == "R" else "04"
        for fixing in FIXING_TYPES:
            yield f"{shape}{next(clearances)}M{fixing}{size}04{corner}"


@pytest.mark.parametrize("designation", list(_matrix()))
def test_every_shape_and_fixing_builds_a_clean_solid(designation):
    # Combinaisons parfois extremes (depouille 30deg + trou fraise 2 faces) : les
    # ajustements de cotes par defaut sont attendus, pas les avertissements de
    # construction.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            p = P(designation).resolved()
        except ValueError:
            # Refus explicite admis seulement pour une geometrie extreme (face
            # d'appui reduite de plus de moitie par la depouille).
            raw = P(designation)
            assert raw.bottom_inscribed_diameter_mm < 0.5 * raw.inscribed_diameter_mm
            return
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # aucun avertissement de construction
        part = build_turning_insert(p)
    valid = part.is_valid() if callable(part.is_valid) else part.is_valid
    assert valid
    assert len(part.solids()) == 1
    # Dessus : la face de coupe, plus le plateau interieur s'il y a une gorge.
    # Une fraisure qui entamerait l'arete fendrait la terre en plusieurs faces.
    assert len(planar_faces_at(part, top=True)) == 1 + (p.chipbreaker_style != "none")
    assert len(planar_faces_at(part, top=False)) == 1 + (p.chipbreaker_style == "both")


@pytest.mark.parametrize("designation", ["TCMT160408", "VBMT160408", "TCMW16T308"])
def test_countersink_does_not_breach_cutting_edge(designation):
    p = P(designation).resolved()
    part = build(p)
    top = planar_faces_at(part, top=True)
    assert len(top) == 1 + (p.chipbreaker_style != "none")
    outer = max(top, key=lambda f: f.bounding_box().size.X)
    bb = part.bounding_box()
    assert outer.bounding_box().size.X == pytest.approx(bb.size.X, abs=1e-3)


def test_trigon_has_catalogue_size_and_rounded_tips_only():
    p = P("WNMN080408").resolved()
    part = build(p)
    assert p.inscribed_diameter_mm == pytest.approx(12.7, abs=0.01)
    top = part.faces().sort_by(Axis.Z)[-1]
    circles = [e for e in top.edges() if e.geom_type == GeomType.CIRCLE]
    lines = [e for e in top.edges() if e.geom_type == GeomType.LINE]
    assert (len(circles), len(lines)) == (3, 6)


def test_chamfer_angle_changes_geometry():
    base = P("CNMA120408")
    v0 = build(base).volume
    removed = {a: v0 - build(replace(base, edge_chamfer_mm=0.3, edge_chamfer_angle_deg=a)).volume
               for a in (10, 20, 45)}
    # Section retiree ~ largeur^2 * tan(angle) / 2 : proportionnelle a tan(angle).
    assert removed[20] / removed[45] == pytest.approx(math.tan(math.radians(20)), rel=0.05)
    assert removed[10] / removed[45] == pytest.approx(math.tan(math.radians(10)), rel=0.05)


def test_edge_condition_s_applies_chamfer_and_honing():
    s = P("CNMA120408S")
    v_both = build(s).volume
    v_chamfer = build(replace(s, edge_honing_mm=0.0)).volume
    v_honing = build(replace(s, edge_chamfer_mm=0.0)).volume
    assert v_both < v_chamfer < v_honing


def test_bottom_chipbreaker_follows_bottom_contour():
    # Depouille 7deg : la face d'appui est retreinte de 0.58 mm ; avec une terre
    # de 0.4 mm mesuree sur le contour du haut, la gorge debouchait sur le flanc.
    p = replace(P("SCMF120408"), chipbreaker_land_mm=0.4).resolved()
    part = build(p)
    bottom = planar_faces_at(part, top=False)
    assert len(bottom) == 2
    outer = max(bottom, key=lambda f: f.bounding_box().size.X)
    expected = p.inscribed_diameter_mm - 2 * p.clearance_inset_mm  # carre : largeur = IC
    assert outer.bounding_box().size.X == pytest.approx(expected, abs=1e-3)


def test_export_step(tmp_path):
    part = build(P("CNMG120408"))
    out = tmp_path / "x.step"
    export_insert_step(part, str(out))
    assert out.stat().st_size > 1000
    with pytest.raises(OSError, match="inexistant"):
        export_insert_step(part, str(tmp_path / "absent" / "x.step"))


@pytest.mark.parametrize("edge", ["E", "T", "S"])
@pytest.mark.parametrize("designation", ["CCMT09T304", "TCMT16T308", "SCMT120408", "CNMG120408",
                                         "WNMG080408", "RCMT1204M0", "DNMG150608", "VBMT160408"])
def test_edge_preparation_with_hole_and_chipbreaker(designation, edge):
    p = P(designation + edge).resolved()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        part = build_turning_insert(p)
    messages = [str(w.message) for w in caught]
    # Seul avertissement admis : l'arrondi approche par un micro-chanfrein quand
    # les flancs sont approches par OCCT (rayon de bec < retrait de depouille).
    assert all("micro-chanfrein" in m for m in messages), messages
    if messages:
        assert p.corner_radius_mm < p.clearance_inset_mm
    assert part.is_valid
    assert len(part.solids()) == 1
    # La preparation d'arete a bien enleve de la matiere.
    assert part.volume < build(replace(p, edge_chamfer_mm=0.0, edge_honing_mm=0.0)).volume


def test_honing_on_positive_insert_with_hole_and_chipbreaker():
    # Cas du showcase : l'arrondi applique avant le percage donnait un solide
    # invalide en 2 morceaux.
    from cadinsert.params import InsertParams
    p = InsertParams(label="custom", shape_family="regular", n=4, angle_deg=None, ratio=None,
                     size_mm=19.05, thickness_mm=4.76, corner_radius_mm=0.8, clearance_angle_deg=11.0,
                     hole_style="plain", hole_diameter_mm=6.35, chipbreaker_style="both",
                     edge_honing_mm=0.03)
    part = build(p)
    assert part.is_valid
    assert len(part.solids()) == 1


@pytest.mark.parametrize("designation", ["SEKN1203AFTN", "SEHT1204AFFN", "SEKN1203EFTL", "APKT1604PDR",
                                         "APKT1604PDL", "APMT1604PDER", "CNMG120408PDR", "TPKN1603PDR"])
def test_milling_inserts_with_wiper_facets(designation):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p = milling_params_from_designation(parse_designation(designation)).resolved()
    part = build(p)
    assert part.is_valid
    assert len(part.solids()) == 1
    assert len(planar_faces_at(part, top=True)) == 1 + (p.chipbreaker_style != "none")


def test_parallelogram_hands_are_mirror_images():
    def bb(des):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            p = milling_params_from_designation(parse_designation(des)).resolved()
        return build(p)
    r, l_ = bb("APKT1604PDR"), bb("APKT1604PDL")
    assert r.volume == pytest.approx(l_.volume, rel=1e-6)
    rb, lb = r.bounding_box(), l_.bounding_box()
    assert (rb.min.X, rb.max.X) == pytest.approx((-lb.max.X, -lb.min.X), abs=1e-6)


@pytest.mark.parametrize("designation, corner_angle", [
    ("CNMG120408", 80), ("TNMG160408", 60), ("SNMG120408", 90), ("VBMT160408", 35), ("WNMG080408", 80),
])
def test_origin_corner_puts_theoretical_tip_at_origin(designation, corner_angle):
    p = replace(P(designation), origin="corner")
    bb = build(p).bounding_box()
    # Le rayon de bec recule la matiere de r * (1/sin(angle/2) - 1) derriere la pointe theorique.
    setback = p.corner_radius_mm * (1 / math.sin(math.radians(corner_angle / 2)) - 1)
    assert bb.max.X == pytest.approx(-setback, abs=1e-3)
    assert bb.min.Y == pytest.approx(-bb.max.Y, abs=1e-3)  # bissectrice sur l'axe X
    assert bb.max.Z == pytest.approx(0.0, abs=1e-6)        # face de coupe en z=0


def test_rotation_about_z():
    p = replace(P("CNMG120408"), origin="corner", rotation_deg=90.0)
    bb = build(p).bounding_box()
    assert bb.max.Y == pytest.approx(-0.445, abs=1e-3)
    assert bb.min.X == pytest.approx(-bb.max.X, abs=1e-3)
