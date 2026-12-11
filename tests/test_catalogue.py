"""Banc de comparaison : les cotes decodees d'une designation doivent
retrouver celles des catalogues (tests/catalogue.csv, une source par ligne)."""

import csv
import warnings
from pathlib import Path

import pytest

from cadinsert.iso1832 import iso_length_for_size, parse_designation
from cadinsert.milling import milling_params_from_designation
from cadinsert.params import params_from_designation

# Ecart admis (mm) : les catalogues arrondissent l'arete au dixieme ; le
# reste est exact au centieme.
TOLERANCES = {"ic": 0.005, "edge": 0.06, "thickness": 0.01, "hole": 0.005, "radius": 1e-9, "facet": 0.005}


def _rows():
    path = Path(__file__).with_name("catalogue.csv")
    with open(path, encoding="utf-8", newline="") as f:
        lines = [line for line in f if not line.startswith("#")]
    return list(csv.DictReader(lines))


ROWS = _rows()


def _decoded(designation: str) -> dict[str, float | None]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        d = parse_designation(designation)
        # Comme la CLI : fraisage si la designation porte une facette de planage.
        make = milling_params_from_designation if d.wiper_angle_deg is not None else params_from_designation
        p = make(d).resolved()
    return {
        "ic": p.inscribed_diameter_mm,
        "edge": iso_length_for_size(d.shape_code, p.size_mm),
        "thickness": p.thickness_mm,
        "hole": p.hole_diameter_mm,
        "radius": p.corner_radius_mm,
        "facet": p.wiper_length_mm,
    }


def test_catalogue_is_substantial():
    assert len(ROWS) >= 25
    for row in ROWS:
        assert all(url.startswith("https://") for url in row["source"].split(" | ")), row


@pytest.mark.parametrize("row", ROWS, ids=[row["designation"] for row in ROWS])
def test_decoded_dimensions_match_catalogue(row):
    decoded = _decoded(row["designation"])
    mismatches = []
    for column, tolerance in TOLERANCES.items():
        if row[column] == "":
            continue
        expected, actual = float(row[column]), decoded[column]
        if actual is None or abs(actual - expected) > tolerance:
            mismatches.append(f"{column}: catalogue {expected}, decode {actual}")
    assert not mismatches, f"{row['designation']} ({row['source']}): " + " ; ".join(mismatches)
