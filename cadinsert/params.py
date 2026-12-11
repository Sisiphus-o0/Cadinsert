"""Parametres geometriques explicites d'une plaquette, independants du
mode de saisie (designation ISO decodee, ou options CLI explicites).

C'est cette structure, et non la designation brute, que consomme le
constructeur de solide (`solid.py`). Cela permet de partir d'une
designation ISO 1832 puis de surcharger n'importe quelle cote via la CLI
(--size, --thickness, --hole-diameter, ...).

`InsertParams.resolved()` valide les parametres (ValueError avec un message
explicite) et calcule les valeurs derivees (trou, fraisure, brise-copeaux)
en garantissant qu'elles tiennent dans la plaquette. Il ecarte aussi, avec
un avertissement, le rayon de bec d'une plaquette ronde (sans objet).
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, replace

from .iso1832 import SHAPES, Designation
from .polygons import inscribed_diameter, insert_outline, max_corner_radius_for

SHAPE_FAMILIES = ("round", "regular", "triangle", "trigon", "rhombus", "parallelogram", "rectangle")
HANDS = (None, "R", "L", "N")
ORIGINS = ("center", "corner")
# Longueur de la facette de planage (elle ne figure pas dans la designation) :
# valeurs catalogue connues, par (famille, nb de cotes, cercle inscrit, angle
# d'attaque) -- SEKN1203AF (Hoffmann), TPKN1603PD (Widia) ; sinon une fraction
# du cercle inscrit.
STANDARD_WIPER_LENGTHS: dict[tuple[str, int | None, float, float], float] = {
    ("regular", 4, 12.7, 45.0): 2.33,
    ("triangle", None, 9.525, 90.0): 1.285,
}
DEFAULT_WIPER_LENGTH_RATIO = 0.15
HOLE_STYLES = ("none", "plain", "countersunk_one", "countersunk_both")
CHIPBREAKER_STYLES = ("none", "one", "both")
COUNTERSINK_PROFILES = ("conical", "curved")
KINDS = ("turning", "milling")

# Diametres de trou (d1, mm) des plaquettes de tournage standard, par cercle
# inscrit : valeurs identiques dans les catalogues Dormer Pramet, Mitsubishi,
# Korloy, Tungaloy et Kennametal (ex. CNMG1204 -> 5.16, CCMT09T3 -> 4.4).
STANDARD_HOLE_DIAMETERS: dict[str, dict[float, float]] = {
    # trou cylindrique (plaquettes negatives, bridage par levier/goupille)
    "cylindrical": {9.525: 3.81, 12.7: 5.16, 15.875: 6.35, 19.05: 7.93, 25.4: 9.12},
    # trou a fraisure 40-60deg (plaquettes positives vissees) ; 8, 10, 12 et
    # 16 mm : plaquettes rondes metriques (RCMT0803M0, 10T3M0, 1204M0, 1606M0)
    "countersunk_40_60": {6.35: 2.8, 8.0: 3.4, 9.525: 4.4, 10.0: 4.4, 12.0: 4.4, 12.7: 5.5,
                          16.0: 5.5},
}
# Hors table : diametre en fraction du cercle inscrit (IC). Tournage :
# CNMG1204 (IC 12.7) -> 5.08 mm, proche du catalogue (5.16) ; fraisage :
# trou proportionnellement plus large.
DEFAULT_HOLE_RATIO = {"turning": 0.40, "milling": 0.45}
_MIN_HOLE_DIAMETER_MM = 1.0

# Rapport diametre de fraisure / diametre d'alesage, par defaut.
COUNTERSINK_DIAMETER_RATIO = 1.7
# Profondeur maximale d'une fraisure, en fraction de l'epaisseur, pour
# conserver une partie cylindrique a l'alesage.
_COUNTERSINK_MAX_DEPTH = {"countersunk_one": 0.6, "countersunk_both": 0.35}
_COUNTERSINK_ANGLE_RANGE = (20.0, 150.0)

# Marge entre le bord du trou/de la fraisure et l'arete de la plaquette ou
# le debut de la gorge de brise-copeaux : evite une intersection en biseau
# (fraisure qui entame l'arete de coupe, micro-facettes).
_HOLE_CLEARANCE_MARGIN_MM = 0.3
_MIN_CHIPBREAKER_WIDTH_MM = 0.3
_MIN_CHIPBREAKER_LAND_MM = 0.2
# Profondeur maximale de gorge, en fraction de l'epaisseur.
_CHIPBREAKER_MAX_DEPTH = {"one": 0.6, "both": 0.35}
_MAX_CLEARANCE_ANGLE_DEG = 45.0
# Profondeur maximale de la preparation d'arete (chanfrein + arrondi), en
# fraction de la hauteur disponible : l'epaisseur, ou la demi-epaisseur pour
# une plaquette reversible (preparee sur les deux faces).
_EDGE_PREP_MAX_DEPTH = 0.5
_MIN_BOTTOM_INRADIUS_MM = 0.5

_EPS = 1e-9


def _floor(value: float, digits: int = 3) -> float:
    """Arrondi par defaut : une cote reduite pour tenir dans une limite ne
    doit pas la redepasser a cause de l'arrondi."""
    factor = 10 ** digits
    return math.floor(value * factor + _EPS) / factor


@dataclass(frozen=True)
class HoleGeometry:
    bore_radius: float
    countersink_radius: float  # = bore_radius sans fraisure
    countersink_depth: float   # 0 sans fraisure


@dataclass
class InsertParams:
    label: str

    shape_family: str          # une des SHAPE_FAMILIES
    n: int | None               # nb de cotes (famille "regular")
    angle_deg: float | None     # angle aigu / caracteristique (rhombus, parallelogram, trigon)
    ratio: float | None         # grand cote / petit cote (rectangle, parallelogram)

    size_mm: float               # IC (round/regular) ou longueur d'arete (autres)
    thickness_mm: float
    corner_radius_mm: float
    clearance_angle_deg: float  # angle de depouille (0 = face laterale verticale)

    hole_style: str = "none"     # "none" | "plain" | "countersunk_one" | "countersunk_both"
    hole_diameter_mm: float | None = None
    countersink_angle_deg: float = 90.0
    countersink_profile: str = "conical"  # "conical" | "curved" (siege spherique/torique)

    chipbreaker_style: str = "none"  # "none" | "one" | "both"
    chipbreaker_land_mm: float | None = None
    chipbreaker_width_mm: float | None = None
    chipbreaker_depth_mm: float | None = None

    edge_honing_mm: float = 0.0
    edge_chamfer_mm: float = 0.0
    edge_chamfer_angle_deg: float = 20.0  # inclinaison du chanfrein par rapport a la face de coupe

    countersink_diameter_mm: float | None = None  # defaut : COUNTERSINK_DIAMETER_RATIO x trou
    kind: str = "turning"        # "turning" | "milling" (influe sur le trou par defaut)

    # Facette de planage au bec (plaquettes de fraisage) : angle d'attaque
    # kappa_r, None = pas de facette.
    wiper_angle_deg: float | None = None
    wiper_length_mm: float | None = None  # defaut : DEFAULT_WIPER_LENGTH_RATIO x IC
    hand: str | None = None      # sens de coupe "R" | "L" | "N" (facettes, parallelogrammes)

    # Positionnement du solide : "center" (centre de la plaquette a l'origine,
    # plan median en z=0) ou "corner" (pointe theorique du bec de reference a
    # l'origine, face de coupe en z=0, bissectrice du bec vers +X), puis
    # rotation de `rotation_deg` autour de Z.
    origin: str = "center"
    rotation_deg: float = 0.0

    # Serie de diametres de trou catalogue du type de fixation ISO d'origine
    # ("cylindrical" | "countersunk_40_60"), "" si le type n'a pas de table,
    # None sans designation (la serie se deduit alors du style de trou et de
    # l'angle de fraisure).
    hole_series: str | None = None

    # -- grandeurs derivees ---------------------------------------------------
    @property
    def inscribed_diameter_mm(self) -> float:
        """Cercle inscrit de la face de coupe (face du haut)."""
        return inscribed_diameter(self.shape_family, size_mm=self.size_mm, angle_deg=self.angle_deg,
                                  n=self.n, ratio=self.ratio)

    def _wiper_length(self) -> float | None:
        if self.wiper_angle_deg is None or self.wiper_length_mm is not None:
            return self.wiper_length_mm
        ic = self.inscribed_diameter_mm
        length = DEFAULT_WIPER_LENGTH_RATIO * ic
        for (family, n, table_ic, lead), value in STANDARD_WIPER_LENGTHS.items():
            if (family == self.shape_family and n == (self.n if family == "regular" else None)
                    and abs(ic - table_ic) < 0.01 and abs(self.wiper_angle_deg - lead) < 1e-6):
                length = value
        if self.corner_radius_mm > 0:
            # Allonger la facette pour loger le rayon de bec a ses extremites.
            for _ in range(20):
                try:
                    r_max = max_corner_radius_for(*replace(self, wiper_length_mm=length).outline())
                except ValueError:
                    break  # facette trop longue : la validation le signalera
                if r_max > 1.1 * self.corner_radius_mm:
                    break
                length *= 1.2
        return _floor(length, 3)

    def outline(self) -> tuple[list[tuple[float, float]] | None, tuple[int, ...]]:
        """Contour de la face de coupe (avant rayon de bec) et sommets arrondis."""
        length = self.wiper_length_mm
        if self.wiper_angle_deg is not None and length is None:
            length = self._wiper_length()  # parametres pas encore resolus
        return insert_outline(self.shape_family, size_mm=self.size_mm, angle_deg=self.angle_deg,
                              n=self.n, ratio=self.ratio, wiper_angle_deg=self.wiper_angle_deg,
                              wiper_length_mm=length, hand=self.hand)

    @property
    def clearance_inset_mm(self) -> float:
        """Retrait du contour de la face d'appui par rapport a la face de coupe."""
        return self.thickness_mm * math.tan(math.radians(self.clearance_angle_deg))

    @property
    def bottom_inscribed_diameter_mm(self) -> float:
        """Cercle inscrit de la face d'appui (face du bas), plus petite si depouille > 0."""
        return self.inscribed_diameter_mm - 2.0 * self.clearance_inset_mm

    @property
    def double_sided(self) -> bool:
        """Plaquette reversible (negative, aretes de coupe sur les deux faces)."""
        return (
            self.clearance_angle_deg == 0
            and self.chipbreaker_style != "one"
            and self.hole_style != "countersunk_one"
        )

    def standard_hole_diameter_mm(self) -> float | None:
        """Diametre de trou catalogue pour ce cercle inscrit et ce type de
        trou (tournage seulement), ou None hors table."""
        if self.kind != "turning" or self.hole_style == "none":
            return None
        if self.hole_style == "plain":
            series = "cylindrical"
        elif self.hole_series is not None:
            # Type de fixation connu : la serie ne depend pas de l'angle de
            # fraisure, que l'utilisateur peut surcharger.
            series = self.hole_series if self.hole_series != "cylindrical" else ""
        else:
            series = "countersunk_40_60" if self.countersink_angle_deg <= 60.0 else ""
        table = STANDARD_HOLE_DIAMETERS.get(series)
        if table is None:
            return None
        ic = self.inscribed_diameter_mm
        for table_ic, d in table.items():
            if abs(ic - table_ic) < 0.01:
                return d
        return None

    def hole_geometry(self) -> HoleGeometry | None:
        """Geometrie du trou, a appeler sur des parametres resolus."""
        if self.hole_style == "none" or not self.hole_diameter_mm:
            return None
        r = self.hole_diameter_mm / 2.0
        if self.hole_style == "plain":
            return HoleGeometry(r, r, 0.0)
        cs_d = self.countersink_diameter_mm or self.hole_diameter_mm * COUNTERSINK_DIAMETER_RATIO
        cs_r = cs_d / 2.0
        depth = (cs_r - r) / math.tan(math.radians(self.countersink_angle_deg / 2.0))
        return HoleGeometry(r, cs_r, depth)

    # -- validation ------------------------------------------------------------
    def validate(self) -> None:
        """Verifie la coherence des parametres ; leve ValueError sinon."""
        errors: list[str] = []

        def check(cond: bool, msg: str) -> None:
            if not cond:
                errors.append(msg)

        check(self.shape_family in SHAPE_FAMILIES, f"famille de forme inconnue: {self.shape_family!r}")
        if self.shape_family == "regular":
            check(self.n is not None and self.n >= 3, "polygone regulier : au moins 3 cotes (--n-sides)")
        if self.shape_family == "rhombus":
            check(self.angle_deg is not None and 0 < self.angle_deg < 180,
                  "losange : angle (--angle) entre 0 et 180 deg exclus")
        if self.shape_family == "trigon":
            check(self.angle_deg is not None and 60 < self.angle_deg < 180,
                  "trigone : angle de pointe (--angle) entre 60 et 180 deg exclus")
        if self.shape_family == "parallelogram":
            check(self.angle_deg is not None and 0 < self.angle_deg < 180,
                  "parallelogramme : angle (--angle) entre 0 et 180 deg exclus")
        if self.shape_family in ("rectangle", "parallelogram"):
            check(self.ratio is not None and self.ratio > 0,
                  f"{self.shape_family} : rapport (--ratio) > 0")
        check(self.hand in HANDS, f"sens de coupe inconnu: {self.hand!r} (R, L ou N)")
        check(self.origin in ORIGINS, f"origine inconnue: {self.origin!r} ({' ou '.join(ORIGINS)})")
        if self.wiper_angle_deg is not None:
            check(self.shape_family != "round", "pas de facette de planage sur une plaquette ronde")
            check(0 < self.wiper_angle_deg < 180,
                  f"angle d'attaque de facette entre 0 et 180 deg attendu, recu {self.wiper_angle_deg}")
        check(self.wiper_length_mm is None or self.wiper_length_mm > 0,
              f"longueur de facette > 0 attendue, recu {self.wiper_length_mm}")
        check(self.size_mm > 0, f"taille (--size) > 0 attendue, recu {self.size_mm}")
        check(self.thickness_mm > 0, f"epaisseur (--thickness) > 0 attendue, recu {self.thickness_mm}")
        check(self.corner_radius_mm >= 0, f"rayon de bec >= 0 attendu, recu {self.corner_radius_mm}")
        check(0 <= self.clearance_angle_deg < _MAX_CLEARANCE_ANGLE_DEG,
              f"angle de depouille entre 0 et {_MAX_CLEARANCE_ANGLE_DEG:g} deg attendu, "
              f"recu {self.clearance_angle_deg}")
        check(self.hole_style in HOLE_STYLES, f"style de trou inconnu: {self.hole_style!r}")
        check(self.countersink_profile in COUNTERSINK_PROFILES,
              f"profil de fraisure inconnu: {self.countersink_profile!r}")
        check(self.chipbreaker_style in CHIPBREAKER_STYLES,
              f"style de brise-copeaux inconnu: {self.chipbreaker_style!r}")
        check(self.kind in KINDS, f"famille d'insert inconnue: {self.kind!r}")
        check(self.hole_diameter_mm is None or self.hole_diameter_mm > 0,
              f"diametre de trou > 0 attendu, recu {self.hole_diameter_mm}")
        lo, hi = _COUNTERSINK_ANGLE_RANGE
        check(lo <= self.countersink_angle_deg <= hi,
              f"angle de fraisure entre {lo:g} et {hi:g} deg attendu, recu {self.countersink_angle_deg}")
        if self.countersink_diameter_mm is not None and self.hole_diameter_mm is not None:
            check(self.countersink_diameter_mm > self.hole_diameter_mm,
                  "diametre de fraisure superieur au diametre du trou attendu")
        for value, name in ((self.chipbreaker_land_mm, "terre de brise-copeaux"),
                            (self.chipbreaker_width_mm, "largeur de brise-copeaux"),
                            (self.chipbreaker_depth_mm, "profondeur de brise-copeaux")):
            check(value is None or value > 0, f"{name} > 0 attendue, recu {value}")
        check(self.edge_honing_mm >= 0, f"arrondi d'arete >= 0 attendu, recu {self.edge_honing_mm}")
        check(self.edge_chamfer_mm >= 0, f"chanfrein d'arete >= 0 attendu, recu {self.edge_chamfer_mm}")
        check(0 < self.edge_chamfer_angle_deg < 90,
              f"angle de chanfrein entre 0 et 90 deg exclus attendu, recu {self.edge_chamfer_angle_deg}")
        if errors:
            raise ValueError("Parametres invalides :\n  - " + "\n  - ".join(errors))

        # Leve ValueError si la facette de planage ne tient pas.
        r_max = max_corner_radius_for(*replace(self, wiper_length_mm=self._wiper_length()).outline())
        if self.corner_radius_mm >= r_max:
            raise ValueError(
                f"Rayon de bec de {self.corner_radius_mm} mm trop grand pour cette forme "
                f"(maximum {_floor(0.99 * r_max, 2)} mm)."
            )
        if self.bottom_inscribed_diameter_mm / 2.0 < _MIN_BOTTOM_INRADIUS_MM:
            raise ValueError(
                f"Depouille de {self.clearance_angle_deg} deg trop forte pour une epaisseur de "
                f"{self.thickness_mm} mm : la face d'appui disparait."
            )

    # -- resolution ------------------------------------------------------------
    def resolved(self) -> "InsertParams":
        """Retourne une copie validee, avec les valeurs derivees (trou, fraisure,
        brise-copeaux) calculees quand elles ne sont pas fixees explicitement.

        Une valeur explicite qui ne tient pas dans la plaquette leve ValueError ;
        une valeur par defaut est reduite pour tenir (avec avertissement si
        l'element est supprime ou reduit sensiblement). Idempotent.
        """
        p = replace(self)
        p.validate()
        p.wiper_length_mm = p._wiper_length()
        p._drop_round_corner_radius()
        p._resolve_hole()
        p._resolve_chipbreaker()
        p._check_edge_preparation()
        return p

    def _drop_round_corner_radius(self) -> None:
        if self.shape_family == "round" and self.corner_radius_mm > 0:
            warnings.warn(f"Rayon de bec ({self.corner_radius_mm} mm) sans objet pour une plaquette "
                          "ronde : ignore.", stacklevel=4)
            self.corner_radius_mm = 0.0

    def _check_edge_preparation(self) -> None:
        """La preparation d'arete doit laisser un plateau autour du trou et ne
        pas descendre trop bas sur le flanc (sur une plaquette reversible, les
        deux faces sont preparees). Avec un brise-copeaux, `_resolve_chipbreaker`
        la garde deja sur la terre."""
        chamfer, honing = self.edge_chamfer_mm, self.edge_honing_mm
        if chamfer == 0 and honing == 0:
            return
        m = _HOLE_CLEARANCE_MARGIN_MM
        top_ext, bottom_ext = self._hole_extents()
        room = self.inscribed_diameter_mm / 2.0 - top_ext - m
        if self.double_sided:
            room = min(room, self.bottom_inscribed_diameter_mm / 2.0 - bottom_ext - m)
        if chamfer + honing > room + _EPS:
            raise ValueError(
                f"Preparation d'arete trop large (chanfrein {chamfer} mm + arrondi {honing} mm) : "
                f"{_floor(max(room, 0.0), 2)} mm disponibles entre l'arete et "
                f"{'le trou' if top_ext else 'le centre'}."
            )
        depth = chamfer * math.tan(math.radians(self.edge_chamfer_angle_deg)) + honing
        height = self.thickness_mm / 2.0 if self.double_sided else self.thickness_mm
        max_depth = _EDGE_PREP_MAX_DEPTH * height
        if depth > max_depth + _EPS:
            raise ValueError(
                f"Preparation d'arete trop profonde : {depth:.3f} mm (chanfrein {chamfer} mm a "
                f"{self.edge_chamfer_angle_deg:g} deg + arrondi {honing} mm), {_floor(max_depth)} mm "
                f"maximum ({_EDGE_PREP_MAX_DEPTH:g} x {'demi-' if self.double_sided else ''}epaisseur"
                f"{' : plaquette reversible, preparee sur les deux faces' if self.double_sided else ''})."
            )

    def _resolve_hole(self) -> None:
        if self.hole_style == "none":
            if self.hole_diameter_mm is not None or self.countersink_diameter_mm is not None:
                warnings.warn("Diametre de trou/fraisure ignore : la plaquette n'a pas de trou.",
                              stacklevel=4)
            self.hole_diameter_mm = None
            self.countersink_diameter_mm = None
            return

        m = _HOLE_CLEARANCE_MARGIN_MM
        ic = self.inscribed_diameter_mm
        # La preparation d'arete (chanfrein + arrondi, mesuree sur la face) doit
        # tenir entre l'arete et le trou : le trou par defaut, generique, lui
        # laisse la place ; un trou explicite qui ne la laisse pas est refuse.
        prep = self.edge_chamfer_mm + self.edge_honing_mm
        top_room = ic / 2.0 - m - prep
        bottom_room = self.bottom_inscribed_diameter_mm / 2.0 - m - (prep if self.double_sided else 0.0)
        bore_limit = min(top_room, bottom_room)
        countersunk = self.hole_style in ("countersunk_one", "countersunk_both")
        cs_limit = top_room if self.hole_style == "countersunk_one" else bore_limit
        margin = f"marge {m} mm au bord" + (f" + {prep:g} mm de preparation d'arete" if prep else "")
        bottom_r = self.bottom_inscribed_diameter_mm / 2.0

        if self.hole_diameter_mm is None:
            d = self.standard_hole_diameter_mm() or DEFAULT_HOLE_RATIO[self.kind] * ic
            d_max = 2.0 * bore_limit
            if countersunk and self.countersink_diameter_mm is None:
                d_max = min(d_max, 2.0 * cs_limit / COUNTERSINK_DIAMETER_RATIO)
            if d > d_max + _EPS:
                d = d_max
                warnings.warn(f"Diametre de trou par defaut reduit a {_floor(d, 2)} mm pour tenir "
                              "dans la plaquette.", stacklevel=4)
            d = _floor(d, 2)
            if d < _MIN_HOLE_DIAMETER_MM:
                raise ValueError(
                    f"Pas assez de place pour un trou de fixation (cercle inscrit {ic:.2f} mm, "
                    f"face d'appui {2 * bottom_r:.2f} mm, {margin}) : utilisez --hole-style none."
                )
            self.hole_diameter_mm = d
        elif self.hole_diameter_mm / 2.0 > bore_limit + _EPS:
            raise ValueError(
                f"Trou de {self.hole_diameter_mm} mm trop grand : {_floor(2 * bore_limit, 2)} mm "
                f"maximum (cercle inscrit {ic:.2f} mm, face d'appui {2 * bottom_r:.2f} mm, "
                f"{margin})."
            )

        if not countersunk:
            if self.countersink_diameter_mm is not None:
                warnings.warn("Diametre de fraisure ignore : trou sans fraisure.", stacklevel=4)
            self.countersink_diameter_mm = None
            return

        r = self.hole_diameter_mm / 2.0
        tan_half = math.tan(math.radians(self.countersink_angle_deg / 2.0))
        max_depth = _COUNTERSINK_MAX_DEPTH[self.hole_style] * self.thickness_mm
        depth_limit = r + max_depth * tan_half  # rayon max a profondeur max
        explicit_cs = self.countersink_diameter_mm is not None
        cs_r = self.countersink_diameter_mm / 2.0 if explicit_cs else r * COUNTERSINK_DIAMETER_RATIO
        limit = min(cs_limit, depth_limit)
        if cs_r > limit + _EPS:
            if explicit_cs:
                raise ValueError(
                    f"Fraisure de {self.countersink_diameter_mm} mm trop grande : "
                    f"{_floor(2 * limit, 2)} mm maximum (bord de la plaquette a {2 * cs_limit:.2f} mm "
                    f"avec la {margin}, "
                    f"profondeur limitee a {_COUNTERSINK_MAX_DEPTH[self.hole_style]:g} x epaisseur "
                    f"a {self.countersink_angle_deg:g} deg)."
                )
            if cs_limit < depth_limit:
                warnings.warn(f"Fraisure reduite a {_floor(2 * limit, 2)} mm pour rester dans la "
                              "plaquette.", stacklevel=4)
            cs_r = limit
        if cs_r - r < 0.05:
            raise ValueError(
                f"Pas de place pour une fraisure autour d'un trou de {self.hole_diameter_mm} mm : "
                "reduisez --hole-diameter ou utilisez --hole-style plain."
            )
        self.countersink_diameter_mm = _floor(2.0 * cs_r, 3)

    def _hole_extents(self) -> tuple[float, float]:
        """Rayon occupe par le trou/la fraisure sur la face du haut et du bas."""
        hg = self.hole_geometry()
        if hg is None:
            return 0.0, 0.0
        top = hg.countersink_radius if self.hole_style in ("countersunk_one", "countersunk_both") \
            else hg.bore_radius
        bottom = hg.countersink_radius if self.hole_style == "countersunk_both" else hg.bore_radius
        return top, bottom

    def _resolve_chipbreaker(self) -> None:
        if self.chipbreaker_style == "none":
            if any(v is not None for v in (self.chipbreaker_land_mm, self.chipbreaker_width_mm,
                                           self.chipbreaker_depth_mm)):
                warnings.warn("Cotes de brise-copeaux ignorees : pas de brise-copeaux.", stacklevel=4)
            self.chipbreaker_land_mm = self.chipbreaker_width_mm = self.chipbreaker_depth_mm = None
            return

        ic = self.inscribed_diameter_mm
        explicit_land = self.chipbreaker_land_mm is not None
        explicit_width = self.chipbreaker_width_mm is not None

        max_depth = _CHIPBREAKER_MAX_DEPTH[self.chipbreaker_style] * self.thickness_mm
        if self.chipbreaker_depth_mm is None:
            depth = min(max(0.05, round(self.thickness_mm * 0.08, 3)), _floor(max_depth))
        elif self.chipbreaker_depth_mm > max_depth + _EPS:
            raise ValueError(
                f"Gorge de brise-copeaux de {self.chipbreaker_depth_mm} mm trop profonde : "
                f"{_floor(max_depth)} mm maximum ({_CHIPBREAKER_MAX_DEPTH[self.chipbreaker_style]:g} "
                "x epaisseur)."
            )
        else:
            depth = self.chipbreaker_depth_mm

        # Sur la face de coupe d'une plaquette positive, le flanc rentre de
        # depth*tan(depouille) sur la hauteur de la gorge : la terre doit etre
        # plus large, sinon la gorge debouche sur le flanc et detache la bordure.
        min_land = _MIN_CHIPBREAKER_LAND_MM + depth * math.tan(math.radians(self.clearance_angle_deg))
        # La preparation d'arete (chanfrein, arrondi) doit rester sur la terre.
        min_land = max(min_land, self.edge_chamfer_mm + self.edge_honing_mm + 0.1)
        if explicit_land and self.chipbreaker_land_mm < min_land - _EPS:
            raise ValueError(
                f"Terre de brise-copeaux de {self.chipbreaker_land_mm} mm trop etroite : "
                f"{math.ceil(min_land * 1000) / 1000} mm minimum (gorge de {depth} mm a "
                f"{self.clearance_angle_deg:g} deg de depouille : la gorge ne doit pas deboucher sur "
                "le flanc ; et la preparation d'arete doit tenir sur la terre)."
            )
        land = self.chipbreaker_land_mm if explicit_land else max(min_land, round(ic * 0.10, 2), 0.3)
        width = self.chipbreaker_width_mm if explicit_width else max(0.5, round(ic * 0.18, 2))

        # Erosion maximale (terre + largeur) laissant un plateau autour du trou,
        # mesuree depuis le contour de chaque face portant une gorge.
        m = _HOLE_CLEARANCE_MARGIN_MM
        top_ext, bottom_ext = self._hole_extents()
        max_erosion = ic / 2.0 - top_ext - m
        if self.chipbreaker_style == "both":
            max_erosion = min(max_erosion, self.bottom_inscribed_diameter_mm / 2.0 - bottom_ext - m)

        def too_big(detail: str) -> ValueError:
            return ValueError(
                f"Brise-copeaux trop large (terre {land} mm + largeur {width} mm) : {detail} "
                f"({_floor(max(max_erosion, 0.0), 2)} mm disponibles entre l'arete et "
                f"{'le trou' if top_ext else 'le centre'})."
            )

        if land + width > max_erosion + _EPS:
            if explicit_land and explicit_width:
                raise too_big("reduisez --chipbreaker-land / --chipbreaker-width")
            if max_erosion < min_land + _MIN_CHIPBREAKER_WIDTH_MM:
                if explicit_land or explicit_width:
                    raise too_big("pas de place pour une gorge")
                warnings.warn(
                    f"Brise-copeaux supprime : pas assez de place entre l'arete et le trou "
                    f"({_floor(max(max_erosion, 0.0), 2)} mm disponibles).", stacklevel=4,
                )
                self.chipbreaker_style = "none"
                self.chipbreaker_land_mm = self.chipbreaker_width_mm = self.chipbreaker_depth_mm = None
                return
            # Seules les valeurs par defaut sont ajustees. Arrondis : la terre
            # vers le haut (minimum a respecter), la largeur vers le bas.
            if explicit_land:
                width = _floor(max_erosion - land)
                if width < _MIN_CHIPBREAKER_WIDTH_MM:
                    raise too_big("reduisez --chipbreaker-land")
            elif explicit_width:
                land = _floor(max_erosion - width)
                if land < min_land - _EPS:
                    raise too_big("reduisez --chipbreaker-width")
            else:
                # Reduction proportionnelle de la terre et de la gorge.
                k = max_erosion / (land + width)
                land = max(min_land, land * k)
                width = max_erosion - land
                if width < _MIN_CHIPBREAKER_WIDTH_MM:
                    width = _MIN_CHIPBREAKER_WIDTH_MM
                    land = max(min_land, max_erosion - width)
                land = math.ceil(land * 1000 - _EPS) / 1000
                width = _floor(max_erosion - land) if land + width > max_erosion else _floor(width)

        self.chipbreaker_land_mm = land
        self.chipbreaker_width_mm = width
        self.chipbreaker_depth_mm = depth


EDGE_CONDITION_DEFAULTS = {
    "F": {},  # arete vive : rien
    "E": {"edge_honing_mm": 0.03},
    "T": {"edge_chamfer_mm": 0.15, "edge_chamfer_angle_deg": 20.0},
    "S": {"edge_honing_mm": 0.02, "edge_chamfer_mm": 0.15, "edge_chamfer_angle_deg": 20.0},
    # Double chanfrein : approxime par un chanfrein simple.
    "K": {"edge_chamfer_mm": 0.15, "edge_chamfer_angle_deg": 20.0},
    "P": {"edge_honing_mm": 0.02, "edge_chamfer_mm": 0.15, "edge_chamfer_angle_deg": 20.0},
}


def params_from_designation(d: Designation) -> InsertParams:
    """Parametres d'une designation ISO decodee. Les approximations faites au
    decodage (cotes hors table normalisee...) sont signalees par
    avertissement."""
    for note in d.notes:
        warnings.warn(note, stacklevel=2)
    shape = SHAPES[d.shape_code]
    p = InsertParams(
        label=d.raw,
        shape_family=shape["family"],
        n=shape.get("n"),
        angle_deg=shape.get("angle"),
        ratio=d.ratio,
        size_mm=d.size_mm,
        thickness_mm=d.thickness_mm,
        corner_radius_mm=d.corner_radius_mm,
        clearance_angle_deg=d.clearance_angle_deg,
        hole_style=d.hole_style,
        chipbreaker_style=d.chipbreaker_style,
        wiper_angle_deg=d.wiper_angle_deg,
        hand=d.direction_code,
        hole_series=d.hole_series or "",
    )
    if d.countersink_angle_deg is not None:
        p.countersink_angle_deg = d.countersink_angle_deg
    if d.edge_condition_code in ("K", "P"):
        warnings.warn(f"Etat d'arete {d.edge_condition_code!r} (double chanfrein) modelise par un "
                      "chanfrein simple.", stacklevel=2)
    if d.edge_condition_code and d.edge_condition_code in EDGE_CONDITION_DEFAULTS:
        for k, v in EDGE_CONDITION_DEFAULTS[d.edge_condition_code].items():
            setattr(p, k, v)
    return p
