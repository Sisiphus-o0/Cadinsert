from __future__ import annotations

import argparse
import sys
from dataclasses import replace

from .iso1832 import (
    CLEARANCE_ANGLES,
    FIXING_TYPES,
    SHAPES,
    parse_designation,
)
from .params import InsertParams, params_from_designation
from .milling import milling_params_from_designation
from .solid import build_turning_insert, export_insert_step


def _add_override_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument(
        "designation",
        nargs="?",
        help="Designation ISO 1832 (ex: CNMG120408). Optionnelle si --shape "
        "et les cotes sont fournis explicitement.",
    )
    sp.add_argument("--kind", choices=["turning", "milling"], default="turning",
                     help="Famille d'insert (defaut: turning).")
    sp.add_argument("--shape", choices=sorted(SHAPES), help="Code de forme (lettre ISO), "
                     "requis si aucune designation n'est fournie.")
    sp.add_argument("--n-sides", type=int, help="Nb de cotes (formes 'regular' "
                     "personnalisees, ex. heptagone).")
    sp.add_argument("--angle", type=float, help="Angle caracteristique en degres "
                     "(losange/trigone), surcharge la table ISO.")
    sp.add_argument("--ratio", type=float, help="Rapport longueur/largeur (forme rectangle).")
    sp.add_argument("--size", type=float, help="Cote nominale en mm : diametre du cercle "
                     "inscrit (formes round/regular) ou longueur d'arete (autres formes).")
    sp.add_argument("--thickness", type=float, help="Epaisseur en mm.")
    sp.add_argument("--corner-radius", type=float, help="Rayon de bec en mm.")
    sp.add_argument("--clearance-angle", type=float, help="Angle de depouille en degres "
                     "(0 = plaquette negative).")

    sp.add_argument("--hole-style", choices=["none", "plain", "countersunk_one", "countersunk_both"],
                     help="Style de trou de fixation.")
    sp.add_argument("--hole-diameter", type=float, help="Diametre du trou en mm.")
    sp.add_argument("--countersink-angle", type=float, help="Angle de fraisure en degres (defaut 90).")
    sp.add_argument("--countersink-profile", choices=["conical", "curved"],
                     help="Profil de la fraisure : conique droit (defaut), ou courbe/bombe "
                     "(siege spherique/torique, arc tangent a l'alesage).")

    sp.add_argument("--chipbreaker", choices=["none", "one", "both"], help="Brise-copeaux absent, "
                     "sur une face, ou sur les deux faces.")
    sp.add_argument("--chipbreaker-land", type=float, help="Largeur de la 'terre' (bandeau plat) "
                     "entre l'arete de coupe et le debut de la gorge, en mm.")
    sp.add_argument("--chipbreaker-width", type=float, help="Largeur de la gorge de brise-copeaux en mm.")
    sp.add_argument("--chipbreaker-depth", type=float, help="Profondeur de la gorge en mm.")

    sp.add_argument("--edge-honing", type=float, help="Rayon d'arrondi (honing) de l'arete de coupe en mm.")
    sp.add_argument("--edge-chamfer", type=float, help="Largeur de chanfrein de l'arete de coupe en mm.")
    sp.add_argument("--edge-chamfer-angle", type=float, help="Angle du chanfrein d'arete en degres (defaut 20).")

    sp.add_argument("-o", "--output", default=None, help="Fichier .step de sortie "
                     "(defaut: <designation ou 'insert'>.step).")
    sp.add_argument("--info", action="store_true", help="Affiche les parametres resolus sans exporter.")


def _params_from_args(args: argparse.Namespace) -> InsertParams:
    if args.designation:
        d = parse_designation(args.designation)
        params = (
            milling_params_from_designation(d)
            if args.kind == "milling"
            else params_from_designation(d)
        )
    else:
        if not args.shape:
            raise SystemExit("Erreur: fournissez une designation ISO 1832, ou --shape "
                              "avec --size/--thickness/--corner-radius/--clearance-angle.")
        missing = [n for n, v in (("--size", args.size), ("--thickness", args.thickness),
                                   ("--corner-radius", args.corner_radius),
                                   ("--clearance-angle", args.clearance_angle)) if v is None]
        if missing:
            raise SystemExit(f"Erreur: sans designation, ces options sont requises: {', '.join(missing)}")
        shape = SHAPES[args.shape]
        params = InsertParams(
            label=args.shape,
            shape_family=shape["family"],
            n=args.n_sides or shape.get("n"),
            angle_deg=args.angle if args.angle is not None else shape.get("angle"),
            ratio=args.ratio if args.ratio is not None else shape.get("ratio"),
            size_mm=args.size,
            thickness_mm=args.thickness,
            corner_radius_mm=args.corner_radius,
            clearance_angle_deg=args.clearance_angle,
            hole_style=args.hole_style or "none",
            chipbreaker_style=args.chipbreaker or "none",
        )

    overrides = {}
    if args.n_sides is not None:
        overrides["n"] = args.n_sides
    if args.angle is not None:
        overrides["angle_deg"] = args.angle
    if args.ratio is not None:
        overrides["ratio"] = args.ratio
    if args.size is not None:
        overrides["size_mm"] = args.size
    if args.thickness is not None:
        overrides["thickness_mm"] = args.thickness
    if args.corner_radius is not None:
        overrides["corner_radius_mm"] = args.corner_radius
    if args.clearance_angle is not None:
        overrides["clearance_angle_deg"] = args.clearance_angle
    if args.hole_style is not None:
        overrides["hole_style"] = args.hole_style
    if args.hole_diameter is not None:
        overrides["hole_diameter_mm"] = args.hole_diameter
    if args.countersink_angle is not None:
        overrides["countersink_angle_deg"] = args.countersink_angle
    if args.countersink_profile is not None:
        overrides["countersink_profile"] = args.countersink_profile
    if args.chipbreaker is not None:
        overrides["chipbreaker_style"] = args.chipbreaker
    if args.chipbreaker_land is not None:
        overrides["chipbreaker_land_mm"] = args.chipbreaker_land
    if args.chipbreaker_width is not None:
        overrides["chipbreaker_width_mm"] = args.chipbreaker_width
    if args.chipbreaker_depth is not None:
        overrides["chipbreaker_depth_mm"] = args.chipbreaker_depth
    if args.edge_honing is not None:
        overrides["edge_honing_mm"] = args.edge_honing
    if args.edge_chamfer is not None:
        overrides["edge_chamfer_mm"] = args.edge_chamfer
    if args.edge_chamfer_angle is not None:
        overrides["edge_chamfer_angle_deg"] = args.edge_chamfer_angle

    if overrides:
        params = replace(params, **overrides)
    return params


def _default_output_name(args: argparse.Namespace, params: InsertParams) -> str:
    """Nom de fichier par defaut. Reprend la designation/forme de base, et
    ajoute un suffixe pour chaque surcharge CLI explicite -- pour eviter
    qu'un fichier different (ex: fraisure courbe vs conique) n'ecrase ou ne
    se confonde avec celui de la designation nue."""
    base = params.label or "insert"
    suffix_specs = [
        (args.countersink_profile, "cs", args.countersink_profile),
        (args.chipbreaker, "cb", args.chipbreaker),
        (args.hole_style, "hole", args.hole_style),
        (args.hole_diameter, "d", args.hole_diameter),
        (args.thickness, "t", args.thickness),
        (args.corner_radius, "r", args.corner_radius),
        (args.clearance_angle, "cl", args.clearance_angle),
        (args.size, "sz", args.size),
        (args.countersink_angle, "csa", args.countersink_angle),
        (args.chipbreaker_land, "land", args.chipbreaker_land),
        (args.chipbreaker_width, "cbw", args.chipbreaker_width),
        (args.chipbreaker_depth, "cbd", args.chipbreaker_depth),
        (args.edge_honing, "hon", args.edge_honing),
        (args.edge_chamfer, "cham", args.edge_chamfer),
    ]
    suffix = "".join(f"_{tag}-{val}" for present, tag, val in suffix_specs if present is not None)
    return f"{base}{suffix}.step"


def cmd_generate(args: argparse.Namespace) -> int:
    params = _params_from_args(args).resolved()

    print(f"Forme: {params.shape_family} (taille nominale {params.size_mm} mm)")
    print(f"Epaisseur: {params.thickness_mm} mm, rayon de bec: {params.corner_radius_mm} mm, "
          f"depouille: {params.clearance_angle_deg} deg")
    print(f"Trou: {params.hole_style}"
          + (f" (diam. {params.hole_diameter_mm} mm)" if params.hole_diameter_mm else ""))
    print(f"Brise-copeaux: {params.chipbreaker_style}"
          + (f" (terre {params.chipbreaker_land_mm} mm, largeur {params.chipbreaker_width_mm} mm, "
             f"profondeur {params.chipbreaker_depth_mm} mm)" if params.chipbreaker_style != "none" else ""))

    if args.info:
        return 0

    part = build_turning_insert(params)
    output = args.output or _default_output_name(args, params)
    export_insert_step(part, output)
    print(f"-> {output} (volume {part.volume:.2f} mm3)")
    return 0


def cmd_shapes(_args: argparse.Namespace) -> int:
    print(f"{'code':<5}{'nom':<28}{'famille':<12}")
    for code, s in SHAPES.items():
        print(f"{code:<5}{s['name']:<28}{s['family']:<12}")
    print()
    print("Angles de depouille:", ", ".join(f"{k}={v}deg" for k, v in CLEARANCE_ANGLES.items()))
    print()
    print(f"{'code':<5}{'trou':<20}{'brise-copeaux':<15}")
    for code, f in FIXING_TYPES.items():
        print(f"{code:<5}{f['hole']:<20}{f['chipbreaker']:<15}")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cadinsert",
        description="Generateur de fichiers .step pour plaquettes d'usinage (tournage/fraisage) "
        "selon la norme ISO 1832.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Genere un fichier .step pour une plaquette.")
    _add_override_args(gen)
    gen.set_defaults(func=cmd_generate)

    shapes = sub.add_parser("shapes", help="Liste les codes ISO 1832 supportes (formes, "
                             "angles de depouille, types de trou/brise-copeaux).")
    shapes.set_defaults(func=cmd_shapes)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ValueError as e:
        print(f"Erreur: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
