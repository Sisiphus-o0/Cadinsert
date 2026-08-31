"""Construction du solide 3D d'une plaquette de tournage a partir d'un
`InsertParams`, et export STEP.

Conventions geometriques retenues (a documenter cote utilisateur) :

- Le contour nominal (IC ou longueur d'arete selon la forme) est defini a
  la face du haut (z=+epaisseur/2), qui represente l'arete de coupe.
- L'angle de depouille (clearance angle) est une pente continue sur toute
  l'epaisseur : la face du bas (z=-epaisseur/2, face d'appui) est plus
  petite que la face du haut, dans le rapport donne par l'angle. Une
  depouille nulle (type N, plaquette negative) donne un prisme droit. Ceci
  correspond a la geometrie d'une plaquette positive a face de coupe
  unique (le cas le plus courant) ; le cas plus rare d'une plaquette
  double face positive (brise-copeaux "both" + depouille > 0) n'est pas
  modelise avec sa forme "taille de guepe" propre et reutilise la meme
  pente simple.
- Le trou de fixation, quand il existe, est cylindrique, avec fraisure(s)
  optionnelles selon le code de fixation ISO -- profil conique droit par
  defaut (`countersink_profile="conical"`), ou siege courbe/bombe
  (`"curved"`, arc tangent a l'alesage) sur demande explicite.
- Le brise-copeaux est modelise de facon generique (et non conforme a un
  brise-copeaux constructeur precis) : une gorge annulaire suivant le
  contour, a distance `land` de l'arete, de largeur `width` et de
  profondeur `depth`, sur une ou deux faces selon le code ISO.
"""

from __future__ import annotations

import math
import warnings
from typing import Callable

from build123d import (
    Axis,
    BuildLine,
    BuildSketch,
    Circle,
    Cone,
    Cylinder,
    Line,
    Location,
    Part,
    Plane,
    Polyline,
    TangentArc,
    chamfer,
    export_step,
    fillet,
    make_face,
    offset,
    revolve,
)

from .params import COUNTERSINK_DIAMETER_RATIO, InsertParams
from .polygons import profile_for_shape


def _try_edge_break(edges, value: float, op: Callable[[object, float], Part], label: str) -> Part | None:
    """Tente `op(edges, value)` (fillet ou chamfer OCCT), avec quelques
    valeurs voisines en secours : ces operations sont numeriquement
    fragiles sur de tres petites cotes, en particulier lorsqu'une depouille
    est deja appliquee sur les memes faces. Renvoie None si tout echoue,
    plutot que de lever une exception."""
    for factor in (1.0, 0.75, 1.5, 0.5, 2.0, 0.25):
        v = value * factor
        if v <= 0:
            continue
        try:
            result = op(edges, v)
        except Exception:
            continue
        if factor != 1.0:
            warnings.warn(
                f"{label}: {value} mm a echoue sur cette geometrie, valeur {v:.4g} mm "
                "utilisee a la place.",
                stacklevel=3,
            )
        return result
    return None


def _base_sketch(params: InsertParams):
    profile = profile_for_shape(
        params.shape_family,
        size_mm=params.size_mm,
        angle_deg=params.angle_deg,
        n=params.n,
        ratio=params.ratio,
    )
    with BuildSketch() as sk:
        if profile is None:
            Circle(params.size_mm / 2.0)
        else:
            with BuildLine():
                Polyline(*profile, close=True)
            make_face()
            if params.corner_radius_mm > 0:
                fillet(sk.vertices(), radius=params.corner_radius_mm)
    return sk.sketch


def _chipbreaker_pocket(base_sketch, params: InsertParams, *, at_z: float, into_sign: float) -> Part:
    """Pocket annulaire (gorge de brise-copeaux) pret a etre soustrait, positionne
    en z=`at_z`, creuse vers l'interieur de la plaquette (`into_sign` = -1 pour
    la face du haut qui creuse vers le bas, +1 pour la face du bas)."""
    from build123d import extrude

    land = params.chipbreaker_land_mm
    width = params.chipbreaker_width_mm
    depth = params.chipbreaker_depth_mm

    land_sketch = offset(base_sketch, amount=-land)
    plateau_sketch = offset(base_sketch, amount=-(land + width))
    ring = land_sketch - plateau_sketch
    pocket = extrude(ring, amount=into_sign * depth)
    return pocket.moved(Location((0, 0, at_z)))


def _countersink_local(profile: str, bore_r: float, cs_r: float, depth: float) -> Part:
    """Fraisure locale : ouverture au plan z=0, creusee vers z<0.

    - "conical" : cone droit (angle constant, defini par `countersink_angle_deg`).
    - "curved"  : siege courbe (arc tangent a l'alesage en bas et evasant vers
      le haut), pour un profil bombe de type siege spherique/torique, comme
      sur certaines vis a tete fraisee bombee.
    """
    if profile == "conical":
        cone = Cone(bottom_radius=bore_r, top_radius=cs_r, height=depth)
        return cone.moved(Location((0, 0, -depth / 2.0)))
    if profile == "curved":
        p_bore = (bore_r, -depth)
        p_open = (cs_r, 0.0)
        with BuildSketch(Plane.XZ) as sk:
            with BuildLine():
                TangentArc(p_bore, p_open, tangent=(0, 1))
                Line(p_open, (bore_r, 0.0))
                Line((bore_r, 0.0), p_bore)
            make_face()
        return revolve(sk.sketch, axis=Axis.Z)
    raise ValueError(f"Profil de fraisure inconnu: {profile!r}")


def _hole_cutter(params: InsertParams, thickness: float) -> Part | None:
    if params.hole_style == "none" or not params.hole_diameter_mm:
        return None
    d = params.hole_diameter_mm
    tall = thickness * 3
    cutter = Cylinder(radius=d / 2.0, height=tall)

    if params.hole_style == "plain":
        return cutter

    half_angle = math.radians(params.countersink_angle_deg / 2.0)
    cs_dia = d * COUNTERSINK_DIAMETER_RATIO
    cs_depth = max(0.05, (cs_dia - d) / 2.0 / math.tan(half_angle))
    bore_r, cs_r = d / 2.0, cs_dia / 2.0

    if params.hole_style == "countersunk_one":
        cs = _countersink_local(params.countersink_profile, bore_r, cs_r, cs_depth)
        cs = cs.moved(Location((0, 0, thickness / 2.0)))
        return cutter + cs
    if params.hole_style == "countersunk_both":
        cs_top = _countersink_local(params.countersink_profile, bore_r, cs_r, cs_depth)
        cs_top = cs_top.moved(Location((0, 0, thickness / 2.0)))
        cs_bot = _countersink_local(params.countersink_profile, bore_r, cs_r, cs_depth)
        cs_bot = cs_bot.mirror(Plane.XY).moved(Location((0, 0, -thickness / 2.0)))
        return cutter + cs_top + cs_bot

    raise ValueError(f"Style de trou inconnu: {params.hole_style!r}")


def build_turning_insert(params: InsertParams) -> Part:
    """Construit le solide (build123d `Part`) d'une plaquette de tournage."""
    from build123d import extrude

    p = params.resolved()
    t = p.thickness_mm

    base = _base_sketch(p)

    # `base` porte la cote nominale de la plaquette (arete de coupe, face
    # du haut). La depouille est une seule pente continue sur toute
    # l'epaisseur : elle retrecit en descendant vers la face d'appui
    # (bas), comme sur une plaquette positive reelle -- pas deux pentes
    # symetriques partant du milieu.
    part = extrude(base, amount=-t, taper=p.clearance_angle_deg)
    part = part.moved(Location((0, 0, t / 2.0)))

    if p.edge_honing_mm > 0:
        top_edges = part.faces().sort_by(Axis.Z)[-1].edges()
        bot_edges = part.faces().sort_by(Axis.Z)[0].edges()
        broken = _try_edge_break(top_edges + bot_edges, p.edge_honing_mm,
                                  lambda edges, v: fillet(edges, radius=v), "Arrondi d'arete")
        if broken is not None:
            part = broken
        else:
            warnings.warn(
                f"Arrondi d'arete (honing, {p.edge_honing_mm} mm) impossible sur cette "
                "geometrie (echec du fillet OCCT, frequent quand une depouille est combinee "
                "a un petit rayon) -- ignore, la plaquette garde une arete vive.",
                stacklevel=2,
            )
    elif p.edge_chamfer_mm > 0:
        top_edges = part.faces().sort_by(Axis.Z)[-1].edges()
        bot_edges = part.faces().sort_by(Axis.Z)[0].edges()
        broken = _try_edge_break(top_edges + bot_edges, p.edge_chamfer_mm,
                                  lambda edges, v: chamfer(edges, length=v), "Chanfrein d'arete")
        if broken is not None:
            part = broken
        else:
            warnings.warn(
                f"Chanfrein d'arete ({p.edge_chamfer_mm} mm) impossible sur cette geometrie "
                "(echec du chamfer OCCT) -- ignore, la plaquette garde une arete vive.",
                stacklevel=2,
            )

    cutter = _hole_cutter(p, t)
    if cutter is not None:
        part = part - cutter

    if p.chipbreaker_style in ("one", "both"):
        part = part - _chipbreaker_pocket(base, p, at_z=t / 2.0, into_sign=-1)
    if p.chipbreaker_style == "both":
        part = part - _chipbreaker_pocket(base, p, at_z=-t / 2.0, into_sign=1)

    part.label = p.label
    return part


def export_insert_step(part: Part, path: str) -> None:
    export_step(part, path)
