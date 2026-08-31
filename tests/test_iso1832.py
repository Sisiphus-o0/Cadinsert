import pytest

from cadinsert.iso1832 import parse_designation


def test_parse_cnmg120408():
    d = parse_designation("CNMG120408")
    assert d.shape_code == "C"
    assert d.shape_family == "rhombus"
    assert d.clearance_angle_deg == 0.0
    assert d.hole_style == "plain"
    assert d.chipbreaker_style == "both"
    assert d.size_mm == 12.0
    assert d.thickness_mm == 4.0
    assert d.corner_radius_mm == 0.8


def test_parse_with_optional_suffix():
    d = parse_designation("TNMA160408T")
    assert d.edge_condition_code == "T"
    assert d.direction_code is None


def test_parse_lowercase_accepted():
    d = parse_designation("cnmg120408")
    assert d.shape_code == "C"


@pytest.mark.parametrize("bad", ["", "CNM120408", "CNMG12040", "ZNMG120408"])
def test_parse_invalid_raises(bad):
    with pytest.raises(ValueError):
        parse_designation(bad)
