"""Plaquettes de fraisage.

Contrairement au tournage (ISO 1832 tres largement standardise et stable
d'un fabricant a l'autre), la designation des plaquettes de fraisage
reutilise le meme vocabulaire de lettres (forme, angle de depouille,
tolerance, trou/brise-copeaux -- voir `iso1832.py`) mais les combinaisons
usuelles et les cotes numeriques varient davantage selon le fabricant et
la gamme de fraise (surfacage, epaulement, rainurage...).

Ce module reutilise donc le meme moteur de parsing/construction que le
tournage (`iso1832.parse_designation` + `solid.build_turning_insert`), en
ne modifiant que les valeurs par defaut typiques du fraisage (trou de
fixation proportionnellement plus large : `kind="milling"`, cf.
`params.DEFAULT_HOLE_RATIO`). Pour une plaquette de fraisage precise issue
d'un catalogue, utilisez de preference les options explicites de la CLI
plutot que de vous fier aux seules valeurs par defaut.
"""

from __future__ import annotations

from dataclasses import replace

from build123d import Part

from .iso1832 import Designation, parse_designation
from .params import InsertParams, params_from_designation
from .solid import build_turning_insert

MillingDesignation = Designation


def parse_milling_designation(text: str) -> Designation:
    return parse_designation(text)


def milling_params_from_designation(d: Designation) -> InsertParams:
    return replace(params_from_designation(d), kind="milling")


def build_milling_insert(params: InsertParams) -> Part:
    if params.kind != "milling":
        params = replace(params, kind="milling")
    return build_turning_insert(params)
