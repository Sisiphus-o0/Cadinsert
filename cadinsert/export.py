"""Export du solide (STEP, STL, glTF, BREP) et apercus (SVG, PNG).

Le format est deduit de l'extension du fichier. L'apercu SVG (vue
isometrique en traits, aretes cachees en pointille) ne demande aucune
dependance supplementaire ; l'apercu PNG (rendu ombre) demande matplotlib :
`pip install "cadinsert[preview]"`.
"""

from __future__ import annotations

import os

from build123d import (
    Compound,
    ExportSVG,
    LineType,
    Location,
    Part,
    Vector,
    export_brep,
    export_gltf,
    export_step,
    export_stl,
)

EXPORT_FORMATS = {
    ".step": "step", ".stp": "step",
    ".stl": "stl",
    ".gltf": "gltf", ".glb": "glb",
    ".brep": "brep",
}
PREVIEW_FORMATS = (".svg", ".png")

# Finesse du maillage (STL, glTF, PNG) : ecart de corde max en mm, angle en rad.
_MESH_TOLERANCE_MM = 0.005
_MESH_ANGULAR_TOLERANCE = 0.1


def _extension(path: str) -> str:
    return os.path.splitext(path)[1].lower()


def _check_folder(path: str) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        raise OSError(f"Dossier de sortie inexistant: {folder}")


def export_format(path: str) -> str:
    """Format d'export deduit de l'extension ; ValueError si inconnue."""
    ext = _extension(path)
    if ext not in EXPORT_FORMATS:
        raise ValueError(
            f"Format de sortie inconnu {ext or '(sans extension)'!r} pour {path!r} : "
            f"extensions acceptees {', '.join(EXPORT_FORMATS)}."
        )
    return EXPORT_FORMATS[ext]


def export_part(part: Part, path: str) -> None:
    """Exporte `part` au format deduit de l'extension de `path`. Leve
    ValueError (extension inconnue) ou OSError (ecriture impossible)."""
    fmt = export_format(path)
    _check_folder(path)
    try:
        if fmt == "step":
            ok = export_step(part, path)
        elif fmt == "stl":
            ok = export_stl(part, path, tolerance=_MESH_TOLERANCE_MM,
                            angular_tolerance=_MESH_ANGULAR_TOLERANCE)
        elif fmt in ("gltf", "glb"):
            ok = export_gltf(part, path, binary=(fmt == "glb"), linear_deflection=_MESH_TOLERANCE_MM,
                             angular_deflection=_MESH_ANGULAR_TOLERANCE)
        else:
            ok = export_brep(part, path)
    except (RuntimeError, OSError) as e:
        raise OSError(f"Echec de l'ecriture du fichier {path!r}: {e}") from e
    if ok is False:
        raise OSError(f"Echec de l'ecriture du fichier {path!r}.")


def make_palette(parts: list[tuple[str, Part]], columns: int = 4, gap_mm: float = 4.0) -> Compound:
    """Regroupe des plaquettes en grille dans un seul assemblage (une par
    cellule, etiquetee), pour un export unique."""
    spacing = max(max(p.bounding_box().size.X, p.bounding_box().size.Y) for _, p in parts) + gap_mm
    children = []
    for i, (label, part) in enumerate(parts):
        row, col = divmod(i, columns)
        center = part.bounding_box().center()
        moved = part.moved(Location((col * spacing - center.X, -row * spacing - center.Y, 0)))
        moved.label = label
        children.append(moved)
    return Compound(children=children)


def preview_format(path: str) -> str:
    """Extension d'apercu (".svg" ou ".png") ; ValueError si inconnue."""
    ext = _extension(path)
    if ext not in PREVIEW_FORMATS:
        raise ValueError(f"Format d'apercu inconnu {ext or '(sans extension)'!r} pour {path!r} : "
                         f"{' ou '.join(PREVIEW_FORMATS)}.")
    return ext


def write_preview(part: Part, path: str, title: str | None = None) -> None:
    """Ecrit un apercu SVG (traits) ou PNG (ombre) de `part`."""
    ext = preview_format(path)
    _check_folder(path)
    if ext == ".svg":
        _write_svg(part, path)
    else:
        _write_png(part, path, title)


def _iso_viewpoint(part: Part) -> tuple[Vector, Vector]:
    bb = part.bounding_box()
    center = bb.center()
    return center + Vector(1.0, -1.0, 1.7) * (3.0 * bb.diagonal), center


def _write_svg(part: Part, path: str) -> None:
    origin, center = _iso_viewpoint(part)
    visible, hidden = part.project_to_viewport(origin, viewport_up=(0, 0, 1), look_at=center)
    size = Compound(children=list(visible)).bounding_box().size
    exporter = ExportSVG(scale=120.0 / max(size.X, size.Y), margin=5)
    exporter.add_layer("Visible", line_weight=0.3)
    exporter.add_layer("Hidden", line_color="darkgray", line_type=LineType.ISO_DOT,
                       line_weight=0.15)
    exporter.add_shape(visible, layer="Visible")
    exporter.add_shape(hidden, layer="Hidden")
    try:
        exporter.write(path)
    except OSError as e:
        raise OSError(f"Echec de l'ecriture de l'apercu {path!r}: {e}") from e


def _write_png(part: Part, path: str, title: str | None) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    except ImportError as e:
        raise ValueError(
            "L'apercu PNG demande matplotlib : pip install \"cadinsert[preview]\" "
            "(ou utilisez un apercu .svg)."
        ) from e

    triangles = []
    for face in part.faces():
        try:
            vertices, tris = face.tessellate(_MESH_TOLERANCE_MM * 2, 0.2)
        except Exception:
            continue  # face non maillable : sans effet notable sur un apercu
        if tris:
            pts = np.array([(v.X, v.Y, v.Z) for v in vertices])
            triangles.append(pts[np.array(tris)])
    polys = np.concatenate(triangles)
    pts = polys.reshape(-1, 3)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    center, half = (lo + hi) / 2.0, (hi - lo).max() / 2.0

    elev, azim = np.radians(50.0), np.radians(-60.0)
    camera = np.array([np.cos(elev) * np.cos(azim), np.cos(elev) * np.sin(azim), np.sin(elev)])
    normals = np.cross(polys[:, 1] - polys[:, 0], polys[:, 2] - polys[:, 0])
    normals /= np.linalg.norm(normals, axis=1, keepdims=True) + 1e-12
    # matplotlib trie les polygones par profondeur moyenne : on ecarte les faces
    # tournees vers l'arriere et on subdivise les grands triangles, sinon des
    # triangles caches sont dessines par-dessus les faces visibles.
    front = normals @ camera > 0.0
    polys, normals = polys[front], normals[front]
    polys, normals = _subdivide(np, polys, normals, max_edge=half / 8.0)
    light = np.array([0.3, -0.4, 0.85])
    light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.clip(normals @ light, 0.0, 1.0)

    fig = plt.figure(figsize=(6, 6))
    ax = fig.add_subplot(projection="3d")
    colors = np.outer(shade, [0.74, 0.77, 0.84])
    # Aretes de la couleur des faces : masque les joints entre triangles.
    ax.add_collection3d(Poly3DCollection(polys, facecolors=colors, edgecolors=colors,
                                         linewidths=0.3))
    ax.set_xlim(center[0] - half, center[0] + half)
    ax.set_ylim(center[1] - half, center[1] + half)
    ax.set_zlim(center[2] - half, center[2] + half)
    ax.view_init(elev=np.degrees(elev), azim=np.degrees(azim))
    ax.set_axis_off()
    if title:
        ax.set_title(title, fontsize=10)
    try:
        fig.savefig(path, dpi=150, bbox_inches="tight")
    finally:
        plt.close(fig)


def _subdivide(np, polys, normals, max_edge: float):
    """Decoupe en 4 les triangles dont une arete depasse `max_edge`."""
    for _ in range(8):
        edges = np.linalg.norm(polys - np.roll(polys, 1, axis=1), axis=2).max(axis=1)
        big = edges > max_edge
        if not big.any():
            break
        a, b, c = polys[big, 0], polys[big, 1], polys[big, 2]
        ab, bc, ca = (a + b) / 2.0, (b + c) / 2.0, (c + a) / 2.0
        split = np.concatenate([
            np.stack([a, ab, ca], axis=1), np.stack([ab, b, bc], axis=1),
            np.stack([ca, bc, c], axis=1), np.stack([ab, bc, ca], axis=1),
        ])
        polys = np.concatenate([polys[~big], split])
        normals = np.concatenate([normals[~big], np.tile(normals[big], (4, 1))])
    return polys, normals
