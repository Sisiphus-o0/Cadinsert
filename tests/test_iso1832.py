import pytest

from cadinsert.iso1832 import (
    FIXING_TYPES,
    iso_length_for_size,
    parse_designation,
    size_code_for_length,
)


def test_parse_cnmg120408():
    d = parse_designation("CNMG120408")
    assert d.shape_code == "C"
    assert d.shape_family == "rhombus"
    assert d.clearance_angle_deg == 0.0
    assert d.hole_style == "plain"
    assert d.chipbreaker_style == "both"  # G = trou + brise-copeaux 2 faces
    assert d.inscribed_diameter_mm == pytest.approx(12.7)
    assert d.size_mm == pytest.approx(12.896, abs=1e-3)  # longueur d'arete
    assert d.thickness_mm == pytest.approx(4.7625)
    assert d.corner_radius_mm == 0.8
    assert d.notes == []


# Valeurs catalogue : (designation, cercle inscrit, longueur d'arete l)
@pytest.mark.parametrize("designation, ic, length", [
    ("SNMG120408", 12.7, 12.7),
    ("TNMG160408", 9.525, 16.5),
    ("TNMG220408", 12.7, 22.0),
    ("TCMT110204", 6.35, 11.0),
    ("TCMT090204", 5.556, 9.6),
    ("DNMG150608", 12.7, 15.5),
    ("DCMT11T304", 9.525, 11.6),
    ("VBMT160408", 9.525, 16.6),
    ("VCMT110304", 6.35, 11.1),
    ("CCMT060204", 6.35, 6.4),
    ("CCMT09T304", 9.525, 9.7),
    ("WNMG080408", 12.7, 8.7),
    ("WNMG060408", 9.525, 6.5),
    ("FNMG160408", 12.7, 16.6),
])
def test_size_code_decodes_to_catalogue_dimensions(designation, ic, length):
    d = parse_designation(designation)
    assert d.inscribed_diameter_mm == pytest.approx(ic, abs=1e-3)
    assert iso_length_for_size(d.shape_code, d.size_mm) == pytest.approx(length, abs=0.05)
    assert d.notes == []


@pytest.mark.parametrize("designation, thickness", [
    ("CCMT060204", 2.381),
    ("VCMT110304", 3.175),
    ("CCMT09T304", 3.969),
    ("CNMG120408", 4.763),
    ("DNMG150608", 6.350),
])
def test_thickness_table(designation, thickness):
    assert parse_designation(designation).thickness_mm == pytest.approx(thickness, abs=1e-3)


def test_round_metric_vs_inch():
    metric = parse_designation("RCMT1204M0")
    assert metric.size_mm == 12.0
    assert metric.corner_radius_mm == 0.0
    inch = parse_designation("RNMG120400")
    assert inch.size_mm == pytest.approx(12.7)


def test_size_code_rounding():
    assert size_code_for_length(21.997) == "22"  # T, IC 12.7
    assert size_code_for_length(10.998) == "11"  # T, IC 6.35
    assert size_code_for_length(9.623) == "09"   # T, IC 5.56
    assert size_code_for_length(16.498) == "16"  # T, IC 9.525


def test_fixing_t_has_chipbreaker_and_w_does_not():
    assert FIXING_TYPES["T"] == {"hole": "countersunk_one", "chipbreaker": "one", "countersink_angle": 60.0}
    assert FIXING_TYPES["W"]["chipbreaker"] == "none"
    assert parse_designation("SCMT120404").chipbreaker_style == "one"
    assert parse_designation("SCMW120404").chipbreaker_style == "none"


@pytest.mark.parametrize("code, angle", [("W", 60), ("T", 60), ("Q", 60), ("U", 60),
                                         ("B", 90), ("H", 90), ("C", 90), ("J", 90)])
def test_countersink_angle_by_fixing_code(code, angle):
    assert parse_designation(f"SNM{code}120408").countersink_angle_deg == angle


def test_optional_suffixes():
    d = parse_designation("TNMA160408T")
    assert d.edge_condition_code == "T"
    assert d.direction_code is None
    d = parse_designation("CNMG120408R")  # sens de coupe seul : pas confondu avec l'etat d'arete
    assert d.edge_condition_code is None
    assert d.direction_code == "R"
    d = parse_designation("CNMG120408EN")
    assert (d.edge_condition_code, d.direction_code) == ("E", "N")


def test_manufacturer_code_and_spaces():
    d = parse_designation("cnmg 120408-pm")
    assert d.shape_code == "C"
    assert d.manufacturer_code == "PM"
    assert d.raw == "CNMG120408-PM"


def test_tolerance_n_and_shape_f_supported():
    parse_designation("SNNN120408")
    assert parse_designation("FNMG160408").shape_family == "rhombus"


def test_non_standard_codes_are_flagged():
    assert parse_designation("PNMN120408").notes          # taille hors serie IC
    assert parse_designation("CNMG120808").notes          # epaisseur hors table
    assert parse_designation("KNMA160405").notes          # parallelogramme : cote directe
    assert parse_designation("PNMN090408").notes == []


# S 04 n'est pas ambigu : partie entiere stricte de l = IC (4.76 -> 04,
# 3.97 -> 03) ; voir test_small_square_size_codes.
@pytest.mark.parametrize("designation, candidates", [
    ("CCMT040102", ("3.969", "4.763")),
    ("WCMT030204", ("4.763", "5.556")),
])
def test_ambiguous_size_code_is_flagged(designation, candidates):
    d = parse_designation(designation)
    assert d.inscribed_diameter_mm == pytest.approx(float(candidates[0]), abs=1e-3)
    assert len(d.notes) == 1
    note = d.notes[0]
    assert "ambigu" in note and "--size" in note
    assert all(c in note for c in candidates)


def test_round_corner_codes():
    d = parse_designation("RCMT1204MO")  # lettre O, graphie de certains catalogues
    assert d.corner_code == "M0" and d.size_mm == 12.0 and d.notes == []
    d = parse_designation("RCMT120412")  # rayon de bec sans objet sur une ronde
    assert d.corner_radius_mm == 0.0
    assert any("sans objet" in n for n in d.notes)


def test_m0_is_reserved_to_round_inserts():
    with pytest.raises(ValueError, match="reserve aux plaquettes rondes"):
        parse_designation("CNMG1204M0")


def test_manufacturer_code_is_filename_safe():
    assert parse_designation("CNMG120408-MF.2").manufacturer_code == "MF.2"
    with pytest.raises(ValueError, match="Code fabricant invalide"):
        parse_designation("CNMG120408-PM/4325")


def test_unknown_code_message():
    with pytest.raises(ValueError, match="Code d'angle de depouille inconnu: 'O'"):
        parse_designation("COMG120408")


@pytest.mark.parametrize("bad", ["", "CNM120408", "CNMG12040", "ZNMG120408", "CNMG120408XX",
                                 "CNMG12T908", "CNMX120408", "CNMG120408MA", "CNMG1204M0"])
def test_parse_invalid_raises(bad):
    with pytest.raises(ValueError):
        parse_designation(bad)


@pytest.mark.parametrize("designation, lead, radius, edge, direction", [
    ("SEKN1203AFTN", 45.0, 0.0, "T", "N"),
    ("SEHT1204AFFN", 45.0, 0.0, "F", "N"),
    ("APKT1604PDR", 90.0, 0.0, None, "R"),
    ("ADMT10T308PDER", 90.0, 0.8, "E", "R"),   # rayon + facette
    ("SEKN1203EFTN", 75.0, 0.0, "T", "N"),
])
def test_milling_corner_codes(designation, lead, radius, edge, direction):
    d = parse_designation(designation)
    assert d.wiper_angle_deg == lead
    assert d.corner_radius_mm == radius
    assert (d.edge_condition_code, d.direction_code) == (edge, direction)


def test_turning_reading_wins_when_ambiguous():
    d = parse_designation("CNMG120408EN")  # E + N, pas une facette "EN"
    assert d.wiper_angle_deg is None
    assert (d.edge_condition_code, d.direction_code) == ("E", "N")


def test_special_lead_angle_rejected():
    with pytest.raises(ValueError, match="special"):
        parse_designation("SEKN1203ZFTN")


def test_parallelogram_shapes():
    d = parse_designation("APKT1604PDR")
    assert d.shape_family == "parallelogram"
    assert d.size_mm == 16.0
    # Largeur : cercle inscrit standard le plus proche de 0.6 x longueur.
    assert d.inscribed_diameter_mm == pytest.approx(9.525)
    assert parse_designation("APKT1003PDR").inscribed_diameter_mm == pytest.approx(6.35)


def test_small_square_size_codes():
    assert parse_designation("SNMG040408").inscribed_diameter_mm == pytest.approx(4.7625)
    assert parse_designation("SNMG030408").inscribed_diameter_mm == pytest.approx(3.96875, abs=1e-3)


def test_zero_size_code_is_refused():
    for designation in ("CNMG000408", "SNMG000408", "APKT0004PDR", "RCMT0004M0"):
        with pytest.raises(ValueError, match="Code de taille invalide"):
            parse_designation(designation)


def test_triangle_codes_just_below_an_integer_length():
    # l = 10.998, 21.997, 32.995 : codes reels 11, 22, 33 ; 10, 21, 32 n'existent pas.
    for code, ic in (("11", 6.35), ("22", 12.7), ("33", 19.05)):
        d = parse_designation(f"TNMG{code}0408")
        assert d.inscribed_diameter_mm == pytest.approx(ic, abs=1e-3) and d.notes == []
    for code in ("10", "21", "32"):
        assert parse_designation(f"TNMG{code}0408").notes  # hors serie : signale
