"""Construction du solide 3D d'une plaquette a partir d'un `InsertParams`,
et export STEP.

Conventions geometriques retenues (documentees au README) :

- Le contour nominal (IC ou longueur d'arete selon la forme) est defini a
  la face du haut (z=+epaisseur/2), qui represente l'arete de coupe.
- L'angle de depouille (clearance angle) est une pente continue sur toute
  l'epaisseur : la face du bas (z=-epaisseur/2, face d'appui) est plus
  petite que la face du haut, dans le rapport donne par l'angle. Une
  depouille nulle (type N, plaquette negative) donne un prisme droit. Le
  cas d'une plaquette double face positive (forme "taille de guepe") n'est
  pas modelise : la meme pente simple est utilisee.
- Le trou de fixation, quand il existe, est cylindrique, avec fraisure(s)
  selon le code de fixation ISO (angle 60deg pour W/T/Q/U, 90deg pour
  B/H/C/J) -- profil conique droit par defaut (`countersink_profile=
  "conical"`), ou siege courbe (`"curved"`, arc tangent a l'alesage).
  Ses dimensions sont verifiees par `InsertParams.resolved()` pour ne
  jamais entamer l'arete de coupe.
- Le brise-copeaux est modelise de facon generique (et non conforme a un
  brise-copeaux constructeur precis) : une gorge annulaire suivant le
  contour de chaque face qui en porte un, a distance `land` de l'arete de
  cette face, de largeur `width` et de profondeur `depth`.
- La preparation d'arete (arrondi, chanfrein) s'applique aux aretes de la
  face de coupe, et aussi a celles de la face du bas pour une plaquette
  reversible (negative, sans brise-copeaux ni fraisure d'un seul cote).
"""

from __future__ import annotations

import math
import os
import warnings
from typing import Callable

from build123d import (
    Axis,
    BuildLine,
    BuildSketch,
    Circle,
    Cone,
    Cylinder,
    GeomType,
    Line,
    Location,
    Part,
    Plane,
    Polyline,
    TangentArc,
    chamfer,
    export_step,
    extrude,
    fillet,
    make_face,
    offset,
    revolve,
)

from .params import InsertParams
from .polygons import corner_vertex_indices, profile_for_shape


def _is_clean(part: Part) -> bool:
    valid = part.is_valid() if callable(part.is_valid) else part.is_valid
    return bool(valid) and len(part.solids()) == 1


def _try_edge_break(edges, value: float, op: Callable[[object, float], Part], label: str) -> Part | None:
    """Tente `op(edges, value)` (fillet ou chamfer OCCT), avec quelques
    valeurs voisines en secours : ces operations sont numeriquement
    fragiles sur de tres petites cotes, en particulier lorsqu'une depouille
    est deja appliquee sur les memes faces. Renvoie None si tout echoue,
    plutot que de lever une exception."""
    if not edges:
        return None
    for factor in (1.0, 0.75, 1.5, 0.5, 2.0, 0.25):
        v = value * factor
        if v <= 0:
            continue
        try:
            result = op(edges, v)
        except Exception:
            continue
        if not _is_clean(result):
            continue  # OCCT "reussit" parfois en rendant un solide invalide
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
                # Rayon de bec sur les pointes de coupe seulement (pas sur les
                # coudes a 160deg du trigone).
                corners = [profile[i] for i in corner_vertex_indices(params.shape_family, len(profile))]
                vertices = [
                    v for v in sk.vertices()
                    if any(math.dist((v.X, v.Y), c) < 1e-6 for c in corners)
                ]
                fillet(vertices, radius=params.corner_radius_mm)
    return sk.sketch


def _chipbreaker_pocket(face, params: InsertParams, *, direction: float) -> Part:
    """Gorge annulaire de brise-copeaux, prete a etre soustraite, suivant le
    contour de `face` (face du haut ou du bas de la plaquette brute) et
    creusee selon `direction` (-1 : vers le bas, +1 : vers le haut)."""
    land = params.chipbreaker_land_mm
    width = params.chipbreaker_width_mm
    land_face = offset(face, amount=-land)
    plateau_face = offset(face, amount=-(land + width))
    ring = land_face - plateau_face
    return extrude(ring, amount=params.chipbreaker_depth_mm, dir=(0, 0, direction))


def _countersink_local(profile: str, bore_r: float, cs_r: float, depth: float) -> Part:
    """Fraisure locale : ouverture au plan z=0, creusee vers z<0.

    - "conical" : cone droit.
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
    hg = params.hole_geometry()
    if hg is None:
        return None
    cutter = Cylinder(radius=hg.bore_radius, height=thickness * 3)
    if params.hole_style == "plain":
        return cutter

    def countersink() -> Part:
        return _countersink_local(params.countersink_profile, hg.bore_radius,
                                  hg.countersink_radius, hg.countersink_depth)

    cutter = cutter + countersink().moved(Location((0, 0, thickness / 2.0)))
    if params.hole_style == "countersunk_both":
        cutter = cutter + countersink().mirror(Plane.XY).moved(Location((0, 0, -thickness / 2.0)))
    return cutter


def _chamfer_cutting_edges(part: Part, params: InsertParams, *, top: bool) -> list:
    """Aretes de coupe apres chanfrein : limite entre les facettes de
    chanfrein et la face de depouille, sur la face du haut ou du bas."""
    cos_angle = math.cos(math.radians(params.edge_chamfer_angle_deg))
    z_face = params.thickness_mm / 2.0 * (1 if top else -1)
    chamfer_faces = [
        f for f in part.faces()
        if abs(abs(f.normal_at().Z) - cos_angle) < 0.02
        and abs(f.center().Z - z_face) < 0.4 * params.thickness_mm
        and math.hypot(f.center().X, f.center().Y) > params.inscribed_diameter_mm / 4.0
    ]
    if not chamfer_faces:
        return []
    z_min = min(f.bounding_box().min.Z for f in chamfer_faces)
    z_max = max(f.bounding_box().max.Z for f in chamfer_faces)
    drop = z_max - z_min
    z_far = z_min if top else z_max
    edges = []
    for f in chamfer_faces:
        for e in f.edges():
            if abs(e.center().Z - z_far) < 0.25 * drop and e.bounding_box().size.Z < 0.25 * drop \
                    and not any(e.is_same(x) for x in edges):
                edges.append(e)
    return edges


def _rake_face(part: Part, p: InsertParams, *, top: bool):
    """Face plane exterieure du dessus (ou du dessous) : toute la face s'il n'y
    a pas de gorge, la terre (bandeau le long de l'arete) sinon."""
    z = p.thickness_mm / 2.0 * (1 if top else -1)
    faces = [f for f in part.faces()
             if f.geom_type == GeomType.PLANE and abs(f.center().Z - z) < 1e-6]
    return max(faces, key=lambda f: f.bounding_box().diagonal)


def _edge_break_failure_reason(p: InsertParams) -> str:
    if 0 < p.corner_radius_mm < p.clearance_inset_mm:
        return (f"rayon de bec ({p.corner_radius_mm} mm) inferieur au retrait de depouille "
                f"({p.clearance_inset_mm:.2f} mm = epaisseur x tan(depouille)) : les flancs sont "
                "approches par OCCT et ne se pretent pas a un arrondi/chanfrein")
    return "echec de l'operation OCCT"


def _apply_edge_preparation(part: Part, p: InsertParams) -> Part:
    """Arrondi / chanfrein des aretes de coupe (contour exterieur de la face de
    coupe, et de la face du bas pour une plaquette reversible). Applique en
    dernier : un arrondi OCCT suivi d'un percage donne des solides invalides."""
    sides = [True, False] if p.double_sided else [True]
    for top in sides:
        face = _rake_face(part, p, top=top)
        edges = face.outer_wire().edges()
        if p.edge_chamfer_mm > 0:
            broken = _try_edge_break(
                edges, p.edge_chamfer_mm,
                lambda edges, v, face=face: chamfer(edges, length=v, angle=p.edge_chamfer_angle_deg,
                                                    reference=face),
                "Chanfrein d'arete",
            )
            if broken is None:
                warnings.warn(
                    f"Chanfrein d'arete ({p.edge_chamfer_mm} mm) impossible "
                    f"({_edge_break_failure_reason(p)}) -- ignore, la plaquette garde une arete vive.",
                    stacklevel=3,
                )
                continue
            part = broken
            if p.edge_honing_mm > 0:
                honed = _try_edge_break(
                    _chamfer_cutting_edges(part, p, top=top), p.edge_honing_mm,
                    lambda edges, v: fillet(edges, radius=v), "Arrondi d'arete",
                )
                if honed is None:
                    warnings.warn(
                        f"Arrondi d'arete ({p.edge_honing_mm} mm) apres chanfrein impossible "
                        f"({_edge_break_failure_reason(p)}) -- ignore, l'arete reste chanfreinee "
                        "sans arrondi.",
                        stacklevel=3,
                    )
                else:
                    part = honed
        elif p.edge_honing_mm > 0:
            honed = _try_edge_break(edges, p.edge_honing_mm,
                                    lambda edges, v: fillet(edges, radius=v), "Arrondi d'arete")
            if honed is None:
                warnings.warn(
                    f"Arrondi d'arete (honing, {p.edge_honing_mm} mm) impossible "
                    f"({_edge_break_failure_reason(p)}) -- ignore, la plaquette garde une arete vive.",
                    stacklevel=3,
                )
            else:
                part = honed
    return part


def _check_result(part: Part, label: str) -> None:
    valid = part.is_valid() if callable(part.is_valid) else part.is_valid
    solids = len(part.solids())
    if not valid or solids != 1:
        warnings.warn(
            f"{label}: le solide genere est suspect (valide={valid}, {solids} solide(s)) ; "
            "verifiez la coherence des cotes.",
            stacklevel=3,
        )


def build_turning_insert(params: InsertParams) -> Part:
    """Construit le solide (build123d `Part`) d'une plaquette.

    Leve ValueError si les parametres sont incoherents (voir
    `InsertParams.resolved`)."""
    p = params.resolved()
    t = p.thickness_mm

    # Le contour nominal (arete de coupe) est celui de la face du haut. La
    # depouille est une seule pente continue sur toute l'epaisseur : elle
    # retrecit en descendant vers la face d'appui.
    if p.shape_family == "round" and p.clearance_angle_deg > 0:
        # Cone exact (la depouille OCCT d'un cercle donne une surface approchee).
        r_top = p.size_mm / 2.0
        raw = Cone(bottom_radius=r_top - p.clearance_inset_mm, top_radius=r_top, height=t)
    else:
        raw = extrude(_base_sketch(p), amount=-t, taper=p.clearance_angle_deg).moved(
            Location((0, 0, t / 2.0)))
    raw_faces = raw.faces().sort_by(Axis.Z)
    top_face, bottom_face = raw_faces[-1], raw_faces[0]

    part = raw
    cutter = _hole_cutter(p, t)
    if cutter is not None:
        part = part - cutter

    # Chaque gorge suit le contour de sa propre face : sur une plaquette
    # positive, la face du bas est plus petite que celle du haut.
    if p.chipbreaker_style in ("one", "both"):
        part = part - _chipbreaker_pocket(top_face, p, direction=-1)
    if p.chipbreaker_style == "both":
        part = part - _chipbreaker_pocket(bottom_face, p, direction=1)

    part = _apply_edge_preparation(part, p)

    _check_result(part, p.label)
    part.label = p.label
    return part


def export_insert_step(part: Part, path: str) -> None:
    """Exporte en STEP. Leve OSError si le fichier ne peut pas etre ecrit."""
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise OSError(f"Dossier de sortie inexistant: {folder}")
    try:
        ok = export_step(part, path)
    except RuntimeError as e:
        raise OSError(f"Echec de l'ecriture du fichier STEP {path!r}: {e}") from e
    if ok is False:
        raise OSError(f"Echec de l'ecriture du fichier STEP {path!r}.")
