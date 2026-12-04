"""Genere une "palette" : un unique .step regroupant plusieurs plaquettes
representatives, cote a cote, pour visualiser d'un coup l'etendue de ce que
`cadinsert` sait produire (formes, depouilles, trous, brise-copeaux,
profils de fraisure, fraisage, parametres explicites).

Usage:
    python examples/showcase.py [sortie.step]
"""

from __future__ import annotations

import sys
from dataclasses import replace

from build123d import Compound, Location, export_step

from cadinsert.iso1832 import parse_designation
from cadinsert.params import InsertParams, params_from_designation
from cadinsert.milling import milling_params_from_designation, build_milling_insert
from cadinsert.solid import build_turning_insert


def turning(designation: str, label: str, **overrides) -> tuple[str, object]:
    p = params_from_designation(parse_designation(designation))
    if overrides:
        p = replace(p, **overrides)
    return label, build_turning_insert(p)


def milling(designation: str, label: str, **overrides) -> tuple[str, object]:
    p = milling_params_from_designation(parse_designation(designation))
    if overrides:
        p = replace(p, **overrides)
    return label, build_milling_insert(p)


def build_parts() -> list[tuple[str, object]]:
    parts = [
        turning("CNMG120408", "CNMG120408 (losange 80, negative, trou + BC 2 faces)"),
        turning("SCMT120404", "SCMT120404 (fraisure 60deg + BC 1 face) + fraisure courbe",
                countersink_profile="curved"),
        turning("CCMT09T304", "CCMT09T304 (epaisseur T3 = 3.97 mm)"),
        turning("TNMG160408", "TNMG160408 (triangle, negative)"),
        turning("WNMG080408", "WNMG080408 (trigone, 6 sommets 80/160, IC 12.7)"),
        turning("RCMT1204M0", "RCMT1204M0 (ronde metrique, positive)"),
        turning("DNMG150608", "DNMG150608 (losange 55)"),
        turning("VBMT160408", "VBMT160408 (losange 35, depouille 5deg)"),
        turning("PNMN090408", "PNMN090408 (pentagone, sans trou/BC)"),
        turning("HNMN090608", "HNMN090608 (hexagone, sans trou/BC)"),
        turning("CNMH120408", "CNMH120408 (trou fraise 90deg + BC, degagement auto)"),
        turning("TCMT16T308T", "TCMT16T308T (arete chanfreinee, code T)"),
        milling("SEHT120408", "SEHT120408 --kind milling"),
    ]
    # Exemple "parametres explicites", sans designation ISO du tout. Depouille
    # 5deg : le rayon de bec (0.8 mm) reste superieur au retrait de depouille
    # (4.76 x tan 5deg = 0.42 mm), condition pour que l'arrondi d'arete soit
    # construit (sinon il est ecarte avec un avertissement).
    explicit = InsertParams(
        label="custom-S19-explicit",
        shape_family="regular",
        n=4,
        angle_deg=None,
        ratio=None,
        size_mm=19.05,
        thickness_mm=4.76,
        corner_radius_mm=0.8,
        clearance_angle_deg=5.0,
        hole_style="plain",
        hole_diameter_mm=6.35,
        chipbreaker_style="both",
        edge_honing_mm=0.03,
    )
    parts.append(("custom S19.05 -- parametres explicites", build_turning_insert(explicit)))
    return parts


def main(out_path: str = "showcase_palette.step") -> None:
    parts = build_parts()
    cols = 4
    # Pas de grille deduit de la plus grande plaquette (le losange 35deg depasse
    # 25 mm de long), pour qu'aucune ne chevauche sa voisine.
    spacing = max(max(p.bounding_box().size.X, p.bounding_box().size.Y) for _, p in parts) + 4.0
    children = []
    for i, (label, part) in enumerate(parts):
        row, col = divmod(i, cols)
        x, y = col * spacing, -row * spacing
        moved = part.moved(Location((x, y, 0)))
        moved.label = label
        children.append(moved)
        print(f"[{i}] {label} -> pos ({x:.1f}, {y:.1f})")

    palette = Compound(children=children)
    if export_step(palette, out_path) is False:
        raise SystemExit(f"Echec de l'ecriture de {out_path}")
    print(f"\n-> {out_path} ({len(children)} plaquettes)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "showcase_palette.step")
