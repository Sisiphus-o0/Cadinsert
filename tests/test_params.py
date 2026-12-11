import math
import warnings
from dataclasses import replace

import pytest

from cadinsert.iso1832 import SHAPES, parse_designation
from cadinsert.milling import milling_params_from_designation
from cadinsert.params import InsertParams, params_from_designation


def P(designation: str) -> InsertParams:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return params_from_designation(parse_designation(designation))


def _designation(shape: str, fixing: str, clearance: str = "C") -> str:
    size = {"W": "08", "H": "09", "P": "09", "O": "06", "T": "16", "V": "16", "D": "15",
            "A": "16", "B": "16", "K": "16"}.get(shape, "12")
    corner = "M0" if shape == "R" else "04"
    return f"{shape}{clearance}M{fixing}{size}04{corner}"


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.parametrize("fixing", ["A", "T", "B", "Q", "J"])
def test_default_hole_stays_inside_insert(shape, fixing):
    p = P(_designation(shape, fixing)).resolved()
    hg = p.hole_geometry()
    top_extent = hg.countersink_radius
    bottom_extent = hg.countersink_radius if p.hole_style == "countersunk_both" else hg.bore_radius
    assert top_extent + 0.3 <= p.inscribed_diameter_mm / 2 + 1e-9
    assert bottom_extent + 0.3 <= p.bottom_inscribed_diameter_mm / 2 + 1e-9
    if hg.countersink_depth:
        assert hg.countersink_depth <= 0.6 * p.thickness_mm + 1e-9


def test_resolved_is_idempotent_and_silent_the_second_time():
    for designation in ("CNMG120408", "CCMT09T304", "TCMT16T308T", "RCMT1204M0", "WNMG080408",
                        "VBMT160408", "SNMU120408", "SPMR120304E", "CCMT09T304S", "SCMT120408E"):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # ajustements de la 1re resolution
            once = P(designation).resolved()
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            twice = once.resolved()
        assert twice == once


def test_explicit_hole_too_large_raises():
    with pytest.raises(ValueError, match="trop grand"):
        replace(P("CNMA120408"), hole_diameter_mm=13.0).resolved()


def test_explicit_countersink_too_large_raises():
    with pytest.raises(ValueError, match="Fraisure"):
        replace(P("CCMW09T304"), countersink_diameter_mm=9.4).resolved()


def test_default_countersink_reduced_around_explicit_hole():
    with pytest.warns(UserWarning, match="Fraisure reduite"):
        p = replace(P("CCMB09T304"), hole_diameter_mm=5.5).resolved()
    assert p.countersink_diameter_mm / 2 + 0.3 <= p.inscribed_diameter_mm / 2 + 1e-9


def test_explicit_chipbreaker_too_wide_raises():
    with pytest.raises(ValueError, match="Brise-copeaux trop large"):
        replace(P("CNMR120408"), chipbreaker_land_mm=3.0, chipbreaker_width_mm=4.0).resolved()


def test_default_chipbreaker_removed_with_warning():
    p = replace(P("SNMG060204"), hole_diameter_mm=5.0)
    with pytest.warns(UserWarning, match="Brise-copeaux supprime"):
        r = p.resolved()
    assert r.chipbreaker_style == "none"


def test_land_must_exceed_clearance_drop():
    # Depouille 30deg : une terre etroite ferait deboucher la gorge sur le flanc.
    with pytest.raises(ValueError, match="trop etroite"):
        replace(P("SGMR120408"), chipbreaker_land_mm=0.2, chipbreaker_depth_mm=0.4).resolved()
    r = P("SGMR120408").resolved()
    assert r.chipbreaker_land_mm >= 0.2 + r.chipbreaker_depth_mm * math.tan(math.radians(30)) - 1e-9


@pytest.mark.parametrize("override, message", [
    ({"thickness_mm": 0.0}, "epaisseur"),
    ({"size_mm": -5.0}, "taille"),
    ({"clearance_angle_deg": 89.0}, "depouille"),
    ({"countersink_angle_deg": 0.0}, "fraisure"),
    ({"corner_radius_mm": 8.0}, "Rayon de bec"),
    ({"edge_chamfer_angle_deg": 95.0}, "chanfrein"),
    ({"chipbreaker_depth_mm": 3.0}, "trop profonde"),
])
def test_invalid_parameters_raise_value_error(override, message):
    with pytest.raises(ValueError, match=message):
        replace(P("CNMG120408"), **override).resolved()


def test_milling_kind_enlarges_default_hole():
    turning = P("SEHT120408").resolved()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        milling = milling_params_from_designation(parse_designation("SEHT120408")).resolved()
    assert milling.hole_diameter_mm > turning.hole_diameter_mm
    # Le trou par defaut depend du champ `kind`, pas du chemin de saisie.
    assert replace(P("SEHT120408"), kind="milling").resolved().hole_diameter_mm == milling.hole_diameter_mm


def test_edge_conditions():
    s = P("CNMA120408S")
    assert s.edge_chamfer_mm > 0 and s.edge_honing_mm > 0
    with pytest.warns(UserWarning, match="double chanfrein"):
        k = params_from_designation(parse_designation("CNMA120408K"))
    assert k.edge_chamfer_mm > 0


def test_double_sided():
    assert P("CNMG120408").double_sided
    assert not P("CNMM120408").double_sided      # brise-copeaux une face
    assert not P("CCMT09T304").double_sided      # positive


@pytest.mark.parametrize("designation, hole", [
    ("CNMG120408", 5.16), ("TNMG160408", 3.81), ("CNMG160608", 6.35), ("SNMG190612", 7.93),
    ("SNMG250724", 9.12), ("CCMT09T304", 4.4), ("CCMT060204", 2.8), ("CCMT120408", 5.5),
    ("VBMT160408", 4.4), ("DCMT11T304", 4.4),
])
def test_catalogue_hole_diameters(designation, hole):
    assert P(designation).resolved().hole_diameter_mm == hole


def test_hole_ratio_used_outside_catalogue_table():
    assert P("RCMT2006M0").resolved().hole_diameter_mm == pytest.approx(0.40 * 20.0)  # ronde hors table
    assert P("CNMB120408").resolved().hole_diameter_mm == pytest.approx(0.40 * 12.7, abs=0.01)  # 90deg
    milling = replace(P("CNMG120408"), kind="milling").resolved()
    assert milling.hole_diameter_mm == pytest.approx(0.45 * 12.7, abs=0.01)


def test_edge_preparation_kept_when_corner_radius_below_clearance_inset():
    # SPMR120304 : rayon 0.4 < 3.18 x tan(11deg) = 0.62 mm. La preparation
    # d'arete n'est plus ecartee : elle est construite par decoupe booleenne
    # (voir test_solid.test_honing_never_corrupts_positive_insert).
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        p = P("SPMR120304E").resolved()
    assert p.edge_honing_mm > 0
    assert P("SPMR120308E").resolved().edge_honing_mm > 0


def test_round_insert_ignores_corner_radius():
    with pytest.warns(UserWarning, match="sans objet"):
        p = replace(P("RCMT1204M0"), corner_radius_mm=0.8).resolved()
    assert p.corner_radius_mm == 0.0
    # Pas de faux positif "rayon < retrait" sur une ronde.
    assert P("RCMT1204M0E").resolved().edge_honing_mm > 0


@pytest.mark.parametrize("designation, override, message", [
    # Trou explicite qui ne laisse pas la place au chanfrein explicite.
    ("CNMA120408", {"edge_chamfer_mm": 3.6, "edge_chamfer_angle_deg": 10.0, "hole_diameter_mm": 5.08},
     "trop grand"),
    # Sans trou : le chanfrein ne doit pas atteindre le centre.
    ("CNMN120408", {"edge_chamfer_mm": 6.2, "edge_chamfer_angle_deg": 5.0}, "trop large"),
    # Plaquette reversible : les deux faces sont preparees.
    ("CNMA120408", {"edge_chamfer_mm": 1.5, "edge_chamfer_angle_deg": 70.0}, "trop profonde"),
])
def test_explicit_edge_preparation_must_fit(designation, override, message):
    with pytest.raises(ValueError, match=message):
        replace(P(designation), **override).resolved()


def test_default_hole_leaves_room_for_edge_preparation():
    # Le trou par defaut, generique, cede la place a la preparation d'arete.
    with pytest.warns(UserWarning, match="Diametre de trou par defaut reduit"):
        p = replace(P("CNMA120408"), edge_chamfer_mm=3.6, edge_chamfer_angle_deg=10.0).resolved()
    assert p.hole_diameter_mm / 2 + 0.3 + 3.6 <= p.inscribed_diameter_mm / 2 + 1e-9
    # Petit parallelogramme fraise (8 x 4.8 mm) : le chanfrein du code T tient
    # entre l'arete et la fraisure par defaut.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        q = milling_params_from_designation(parse_designation("KNMT080200T")).resolved()
    assert q.edge_chamfer_mm == 0.15
    assert q.countersink_diameter_mm / 2 + 0.3 + 0.15 <= q.inscribed_diameter_mm / 2 + 1e-9


def test_countersink_angle_override_keeps_catalogue_hole():
    assert replace(P("CCMT09T304"), countersink_angle_deg=90.0).resolved().hole_diameter_mm == 4.4
    # Type B (fraisure 70-90deg) : pas de table, meme en forcant l'angle a 60.
    assert replace(P("CCMB09T304"), countersink_angle_deg=60.0).resolved().hole_diameter_mm == \
        pytest.approx(0.40 * 9.525, abs=0.01)
    # Sans designation, la serie se deduit du style de trou et de l'angle.
    explicit = InsertParams(label="x", shape_family="rhombus", n=None, angle_deg=80.0, ratio=None,
                            size_mm=9.672, thickness_mm=3.97, corner_radius_mm=0.4,
                            clearance_angle_deg=7.0, hole_style="countersunk_one",
                            countersink_angle_deg=60.0)
    assert explicit.resolved().hole_diameter_mm == 4.4


def test_outline_before_resolution_with_wiper_facet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p = milling_params_from_designation(parse_designation("SEKN1203AFTN"))
    vertices, facet_ends = p.outline()
    assert len(vertices) == 8 and len(facet_ends) == 8
    assert p.outline() == p.resolved().outline()
