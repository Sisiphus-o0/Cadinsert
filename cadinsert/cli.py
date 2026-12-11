from __future__ import annotations

import argparse
import os
import shlex
import sys
import warnings
from dataclasses import replace

from .iso1832 import (
    CLEARANCE_ANGLES,
    CUTTING_DIRECTIONS,
    EDGE_CONDITIONS,
    FIXING_TYPES,
    SHAPES,
    STANDARD_IC_MM,
    THICKNESS_CODES,
    TOLERANCE_CLASSES,
    WIPER_CLEARANCE_ANGLES,
    WIPER_LEAD_ANGLES,
    parse_designation,
)
from .export import (EXPORT_FORMATS, export_format, export_part, make_palette, preview_format,
                     write_preview)
from .milling import milling_params_from_designation
from .params import InsertParams, params_from_designation
from .solid import build_turning_insert, export_insert_step


def _add_override_args(sp: argparse.ArgumentParser) -> None:
    sp.add_argument(
        "designation",
        nargs="?",
        help="Designation ISO 1832 (ex: CNMG120408, CCMT09T304, RCMT1204M0, CNMG120408-PM). "
        "Optionnelle si --shape et les cotes sont fournis explicitement (--shape et designation "
        "sont exclusifs).",
    )
    sp.add_argument("--kind", choices=["turning", "milling"], default=None,
                     help="Famille d'insert. 'milling' elargit le trou par defaut. Defaut : milling si "
                     "la designation porte une facette de planage (ex. SEKN1203AFTN), turning sinon.")
    sp.add_argument("--shape", choices=sorted(SHAPES), help="Code de forme (lettre ISO), "
                     "requis si aucune designation n'est fournie, refuse sinon.")
    sp.add_argument("--n-sides", type=int, help="Nb de cotes (formes 'regular' seulement : "
                     "S, P, H, O personnalisees, ex. heptagone).")
    sp.add_argument("--angle", type=float, help="Angle caracteristique en degres "
                     "(losanges et parallelogrammes, trigone W seulement), surcharge la table ISO.")
    sp.add_argument("--ratio", type=float, help="Rapport grand cote / petit cote (rectangle L et "
                     "parallelogrammes A/B/K seulement).")
    sp.add_argument("--size", type=float, help="Cote nominale en mm : diametre du cercle "
                     "inscrit (formes round/regular) ou longueur d'arete de coupe (autres formes ; "
                     "pour le trigone W, longueur d'un des 6 segments).")
    sp.add_argument("--thickness", type=float, help="Epaisseur en mm.")
    sp.add_argument("--corner-radius", type=float, help="Rayon de bec en mm (sans objet pour une "
                     "plaquette ronde).")
    sp.add_argument("--clearance-angle", type=float, help="Angle de depouille en degres "
                     "(0 = plaquette negative).")

    sp.add_argument("--hole-style", choices=["none", "plain", "countersunk_one", "countersunk_both"],
                     help="Style de trou de fixation.")
    sp.add_argument("--hole-diameter", type=float, help="Diametre du trou en mm.")
    sp.add_argument("--countersink-angle", type=float, help="Angle (inclus) de fraisure en degres "
                     "(defaut : 60 pour les codes W/T/Q/U, 90 pour B/H/C/J et en parametres explicites).")
    sp.add_argument("--countersink-diameter", type=float, help="Diametre d'ouverture de la fraisure "
                     "en mm (defaut : 1.7 x diametre du trou, reduit si necessaire).")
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
    sp.add_argument("--edge-chamfer", type=float, help="Largeur de chanfrein de l'arete de coupe en mm, "
                     "mesuree sur la face de coupe.")
    sp.add_argument("--edge-chamfer-angle", type=float, help="Inclinaison du chanfrein d'arete par "
                     "rapport a la face de coupe, en degres (defaut 20).")

    sp.add_argument("--wiper-angle", type=float, help="Facette de planage au bec : angle d'attaque "
                     "kappa_r en degres (codes de bec A=45, D=60, E=75, F=85, P=90).")
    sp.add_argument("--wiper-length", type=float, help="Longueur de la facette de planage en mm "
                     "(defaut : 0.12 x cercle inscrit).")
    sp.add_argument("--hand", choices=["R", "L", "N"], help="Sens de coupe (orientation des facettes "
                     "et des parallelogrammes).")

    sp.add_argument("--origin", choices=["center", "corner"], help="Positionnement : 'center' "
                     "(defaut, centre a l'origine, plan median en z=0) ou 'corner' (pointe theorique du "
                     "bec de reference a l'origine, face de coupe en z=0, bissectrice du bec vers +X).")
    sp.add_argument("--rotate", type=float, help="Rotation finale autour de Z, en degres.")

    sp.add_argument("-o", "--output", default=None, help="Fichier de sortie ; le format suit "
                     "l'extension (.step, .stp, .stl, .gltf, .glb, .brep). Defaut : "
                     "<designation ou forme>[_surcharges].<format>.")
    sp.add_argument("--format", choices=sorted(set(EXPORT_FORMATS.values())), default="step",
                    help="Format du fichier de sortie par defaut, sans -o (defaut: step).")
    sp.add_argument("--preview", metavar="FICHIER", help="Ecrit aussi un apercu : .svg (traits, "
                    "sans dependance) ou .png (rendu ombre, extra 'preview').")
    sp.add_argument("--info", action="store_true", help="Affiche les parametres resolus sans exporter.")


# (attribut argparse, champ InsertParams, suffixe du nom de fichier par defaut)
_OVERRIDES = [
    ("n_sides", "n", "n"),
    ("angle", "angle_deg", "ang"),
    ("ratio", "ratio", "ratio"),
    ("size", "size_mm", "sz"),
    ("thickness", "thickness_mm", "t"),
    ("corner_radius", "corner_radius_mm", "r"),
    ("clearance_angle", "clearance_angle_deg", "cl"),
    ("hole_style", "hole_style", "hole"),
    ("hole_diameter", "hole_diameter_mm", "d"),
    ("countersink_angle", "countersink_angle_deg", "csa"),
    ("countersink_diameter", "countersink_diameter_mm", "csd"),
    ("countersink_profile", "countersink_profile", "cs"),
    ("chipbreaker", "chipbreaker_style", "cb"),
    ("chipbreaker_land", "chipbreaker_land_mm", "land"),
    ("chipbreaker_width", "chipbreaker_width_mm", "cbw"),
    ("chipbreaker_depth", "chipbreaker_depth_mm", "cbd"),
    ("edge_honing", "edge_honing_mm", "hon"),
    ("edge_chamfer", "edge_chamfer_mm", "cham"),
    ("edge_chamfer_angle", "edge_chamfer_angle_deg", "chama"),
    ("wiper_angle", "wiper_angle_deg", "wpa"),
    ("wiper_length", "wiper_length_mm", "wpl"),
    ("hand", "hand", "hand"),
    ("origin", "origin", "org"),
    ("rotate", "rotation_deg", "rot"),
]


# Options de forme : (attribut argparse, option, familles qui s'en servent).
_SHAPE_OPTIONS = [
    ("n_sides", "--n-sides", ("regular",)),
    ("angle", "--angle", ("rhombus", "parallelogram", "trigon")),
    ("ratio", "--ratio", ("rectangle", "parallelogram")),
    ("wiper_angle", "--wiper-angle", ("regular", "triangle", "trigon", "rhombus", "parallelogram",
                                      "rectangle")),
]


def _params_from_args(args: argparse.Namespace) -> InsertParams:
    if args.designation and args.shape:
        raise ValueError("--shape ne s'utilise que sans designation (la forme est la 1re lettre de "
                         "la designation).")
    if args.designation:
        d = parse_designation(args.designation)
        kind = args.kind or ("milling" if d.wiper_angle_deg is not None else "turning")
        params = (
            milling_params_from_designation(d)
            if kind == "milling"
            else params_from_designation(d)
        )
    else:
        if not args.shape:
            raise ValueError("fournissez une designation ISO 1832, ou --shape avec "
                             "--size/--thickness/--corner-radius/--clearance-angle.")
        shape = SHAPES[args.shape]
        required = [("--size", args.size), ("--thickness", args.thickness),
                    ("--clearance-angle", args.clearance_angle)]
        if shape["family"] != "round":
            required.append(("--corner-radius", args.corner_radius))
        missing = [n for n, v in required if v is None]
        if missing:
            raise ValueError(f"sans designation, ces options sont requises: {', '.join(missing)}")
        params = InsertParams(
            label=args.shape,
            shape_family=shape["family"],
            n=shape.get("n"),
            angle_deg=shape.get("angle"),
            ratio=shape.get("ratio"),
            size_mm=args.size,
            thickness_mm=args.thickness,
            corner_radius_mm=args.corner_radius if args.corner_radius is not None else 0.0,
            clearance_angle_deg=args.clearance_angle,
            kind=args.kind or "turning",
        )

    for attr, option, families in _SHAPE_OPTIONS:
        if getattr(args, attr) is not None and params.shape_family not in families:
            raise ValueError(f"{option} est sans effet sur la forme {params.shape_family} "
                             f"(reserve a : {', '.join(families)}).")

    overrides = {
        field: getattr(args, attr)
        for attr, field, _ in _OVERRIDES
        if getattr(args, attr) is not None
    }
    if overrides:
        params = replace(params, **overrides)
    if args.wiper_length is not None and params.wiper_angle_deg is None:
        raise ValueError("--wiper-length est sans effet sans facette de planage (--wiper-angle, ou "
                         "designation a bec de fraisage comme SEKN1203AFTN).")
    return params


def _default_output_name(args: argparse.Namespace, params: InsertParams) -> str:
    """Nom de fichier par defaut. Reprend la designation/forme de base, et
    ajoute un suffixe pour chaque surcharge CLI explicite -- pour eviter
    qu'un fichier different (ex: fraisure courbe vs conique) n'ecrase ou ne
    se confonde avec celui de la designation nue."""
    base = params.label or "insert"
    suffix = "".join(
        f"_{tag}-{getattr(args, attr)}"
        for attr, _, tag in _OVERRIDES
        if getattr(args, attr) is not None
    )
    if args.kind == "milling":
        suffix += "_milling"
    return f"{base}{suffix}.{args.format}"


def _describe(params: InsertParams) -> None:
    print(f"Forme: {params.shape_family} (taille nominale {params.size_mm:.3f} mm, "
          f"cercle inscrit {params.inscribed_diameter_mm:.3f} mm)")
    print(f"Epaisseur: {params.thickness_mm:.3f} mm, rayon de bec: {params.corner_radius_mm} mm, "
          f"depouille: {params.clearance_angle_deg} deg")
    hole = f"Trou: {params.hole_style}"
    if params.hole_diameter_mm:
        hole += f" (diam. {params.hole_diameter_mm} mm"
        if params.hole_diameter_mm == params.standard_hole_diameter_mm():
            hole += " catalogue"
        if params.countersink_diameter_mm:
            hole += (f", fraisure {params.countersink_profile} diam. {params.countersink_diameter_mm} mm "
                     f"a {params.countersink_angle_deg:g} deg")
        hole += ")"
    print(hole)
    print(f"Brise-copeaux: {params.chipbreaker_style}"
          + (f" (terre {params.chipbreaker_land_mm} mm, largeur {params.chipbreaker_width_mm} mm, "
             f"profondeur {params.chipbreaker_depth_mm} mm)" if params.chipbreaker_style != "none" else ""))
    if params.wiper_angle_deg is not None:
        print(f"Facette de planage: angle d'attaque {params.wiper_angle_deg:g} deg, "
              f"longueur {params.wiper_length_mm} mm" + (f", sens {params.hand}" if params.hand else ""))
    if params.edge_chamfer_mm or params.edge_honing_mm:
        parts = []
        if params.edge_chamfer_mm:
            parts.append(f"chanfrein {params.edge_chamfer_mm} mm a {params.edge_chamfer_angle_deg:g} deg")
        if params.edge_honing_mm:
            parts.append(f"arrondi {params.edge_honing_mm} mm")
        print("Arete: " + " + ".join(parts))


def cmd_generate(args: argparse.Namespace) -> int:
    params = _params_from_args(args).resolved()
    _describe(params)

    if args.info:
        return 0

    output = args.output or _default_output_name(args, params)
    export_format(output)  # extensions verifiees avant la construction
    if args.preview:
        preview_format(args.preview)
    part = build_turning_insert(params)
    export_insert_step(part, output)
    print(f"-> {output} (volume {part.volume:.2f} mm3)")
    if args.preview:
        write_preview(part, args.preview, title=params.label)
        print(f"-> {args.preview} (apercu)")
    return 0


class _LineParser(argparse.ArgumentParser):
    """Parseur d'une ligne de lot : leve ValueError au lieu de quitter."""

    def error(self, message: str):  # type: ignore[override]
        raise ValueError(f"options invalides : {message}")


def _read_batch_lines(source: str) -> list[tuple[int, str]]:
    if source == "-":
        text = sys.stdin.read()
    else:
        try:
            # utf-8-sig : tolere le BOM des fichiers enregistres sous Windows.
            with open(source, encoding="utf-8-sig") as f:
                text = f.read()
        except OSError as e:
            raise OSError(f"Liste illisible {source!r}: {e}") from e
    text = text.lstrip("\ufeff")
    entries = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if line:
            entries.append((number, line))
    return entries


def _in_folder(folder: str, path: str) -> str:
    return path if os.path.isabs(path) else os.path.join(folder, path)


def cmd_batch(args: argparse.Namespace) -> int:
    entries = _read_batch_lines(args.list)
    if not entries:
        raise ValueError(f"Aucune designation dans {args.list!r}.")
    if args.palette:
        export_format(args.palette)
    os.makedirs(args.dir, exist_ok=True)
    item_parser = _LineParser(prog="ligne", add_help=False)
    _add_override_args(item_parser)
    item_parser.set_defaults(format=args.format)

    done: list[tuple[str, object]] = []
    failures = 0
    for number, line in entries:
        name = line.split()[0]
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                item = item_parser.parse_args(shlex.split(line))
                if item.info:
                    raise ValueError("--info ne s'utilise pas dans une ligne de lot (essayez "
                                     "'cadinsert generate ... --info').")
                params = _params_from_args(item).resolved()
                output = _in_folder(args.dir, item.output or _default_output_name(item, params))
                export_format(output)
                if item.preview:
                    preview = _in_folder(args.dir, item.preview)
                    preview_format(preview)
                elif args.preview:
                    preview = os.path.splitext(output)[0] + "." + args.preview
                else:
                    preview = None
                part = build_turning_insert(params)
                export_insert_step(part, output)
                if preview:
                    write_preview(part, preview, title=params.label)
            except (ValueError, OSError, SystemExit) as e:
                if args.debug and not isinstance(e, SystemExit):
                    raise
                failures += 1
                print(f"Erreur ligne {number} ({name}): {e}", file=sys.stderr)
                continue
            except Exception as e:  # echec du noyau OCCT
                if args.debug:
                    raise
                failures += 1
                print(f"Erreur ligne {number} ({name}): la construction du solide a echoue "
                      f"({type(e).__name__}: {e}).", file=sys.stderr)
                continue
            finally:
                for w in caught:
                    print(f"Attention ligne {number} ({name}): {w.message}", file=sys.stderr)
        done.append((params.label, part))
        print(f"-> {output}")

    if args.palette and done:
        export_part(make_palette(done), args.palette)
        print(f"-> {args.palette} (palette de {len(done)} plaquettes)")
    print(f"{len(done)} plaquette(s) generee(s), {failures} erreur(s).")
    return 1 if failures else 0


def cmd_shapes(_args: argparse.Namespace) -> int:
    print(f"{'code':<5}{'nom':<46}{'famille':<12}")
    for code, s in SHAPES.items():
        print(f"{code:<5}{s['name']:<46}{s['family']:<12}")
    print()
    print("Angles de depouille:", ", ".join(f"{k}={v:g}deg" for k, v in CLEARANCE_ANGLES.items()))
    print("Classes de tolerance (metadonnee):", ", ".join(sorted(TOLERANCE_CLASSES)))
    print()
    print(f"{'code':<5}{'trou':<20}{'brise-copeaux':<15}{'fraisure':<10}")
    for code, f in FIXING_TYPES.items():
        cs = f"{f['countersink_angle']:g}deg" if "countersink_angle" in f else ""
        print(f"{code:<5}{f['hole']:<20}{f['chipbreaker']:<15}{cs:<10}")
    print()
    print("Epaisseurs:", ", ".join(f"{k}={v:.3f}" for k, v in THICKNESS_CODES.items()), "(mm)")
    print("Cercles inscrits standard:", ", ".join(f"{ic:.3f}" for ic in STANDARD_IC_MM), "(mm)")
    print("Etats d'arete:", ", ".join(f"{k}={v}" for k, v in EDGE_CONDITIONS.items()))
    print("Sens de coupe:", ", ".join(f"{k}={v}" for k, v in CUTTING_DIRECTIONS.items()))
    print("Bec de fraisage (2 lettres) -- angle d'attaque:",
          ", ".join(f"{k}={v:g}deg" for k, v in WIPER_LEAD_ANGLES.items()),
          "; depouille de facette:", ", ".join(f"{k}={v:g}deg" for k, v in WIPER_CLEARANCE_ANGLES.items()))
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cadinsert",
        description="Generateur de fichiers .step pour plaquettes d'usinage (tournage/fraisage) "
        "selon la norme ISO 1832.",
    )
    parser.add_argument("--debug", action="store_true",
                        help="Affiche la trace complete en cas d'erreur.")
    sub = parser.add_subparsers(dest="command", required=True)

    gen = sub.add_parser("generate", help="Genere un fichier .step pour une plaquette.")
    _add_override_args(gen)
    gen.set_defaults(func=cmd_generate)

    batch = sub.add_parser("batch", help="Genere une serie de plaquettes depuis une liste.",
                           description="Chaque ligne de la liste contient une designation (ou des "
                           "parametres explicites) suivie eventuellement des memes options que "
                           "'generate' ; '#' commence un commentaire. Les erreurs d'une ligne "
                           "n'arretent pas la serie ; le code de sortie vaut 1 s'il y en a eu.")
    batch.add_argument("list", help="Fichier liste, ou '-' pour l'entree standard.")
    batch.add_argument("-d", "--dir", default=".", help="Dossier de sortie (cree au besoin).")
    batch.add_argument("--format", choices=sorted(set(EXPORT_FORMATS.values())), default="step",
                       help="Format des fichiers sans -o explicite (defaut: step).")
    batch.add_argument("--preview", choices=["svg", "png"], help="Ecrit aussi un apercu par plaquette.")
    batch.add_argument("--palette", metavar="FICHIER", help="Ecrit aussi toutes les plaquettes en "
                       "grille dans un seul fichier (.step, .stl, .glb...).")
    batch.set_defaults(func=cmd_batch)

    shapes = sub.add_parser("shapes", help="Liste les codes ISO 1832 supportes (formes, "
                             "angles de depouille, types de trou/brise-copeaux, epaisseurs).")
    shapes.set_defaults(func=cmd_shapes)

    return parser


def _show_warning(message, category, filename, lineno, file=None, line=None) -> None:
    print(f"Attention: {message}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    with warnings.catch_warnings():
        warnings.simplefilter("default")
        warnings.showwarning = _show_warning
        try:
            return args.func(args)
        except (ValueError, OSError) as e:
            if args.debug:
                raise
            print(f"Erreur: {e}", file=sys.stderr)
            return 1
        except Exception as e:  # echec du noyau OCCT
            if args.debug:
                raise
            print(f"Erreur: la construction du solide a echoue ({type(e).__name__}: {e}). "
                  "Verifiez la coherence des cotes, ou relancez avec --debug.", file=sys.stderr)
            return 1


if __name__ == "__main__":
    sys.exit(main())
