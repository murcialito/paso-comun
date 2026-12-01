"""Genera las hojas SINTÉTICAS de la fixture (historia #307, ADR 0074).

Todo es inventado: una rejilla de cruces y unas lindes dibujadas con numpy, sin nada del
Catastro. Determinista (semilla fija). Dibuja con supersampling 4× y reduce por media de
bloques, de modo que los centros de los cruces quedan en subpíxel y su posición verdadera
se conoce exactamente. Los PDF resultantes están VERSIONADOS: el sha256 del JPEG depende
de la versión de libjpeg y no se puede regenerar en cada test.

Uso: `uv run python tests/fixtures/catastro_historico_cuadricula/generar.py`.
Las unidades por puntos de control de #384 (sin tocar los PDF):
`uv run python tests/fixtures/catastro_historico_cuadricula/generar.py puntos`.

También ofrece `build_pdf`, un constructor de PDF mínimo para los tests de formato
(longitud indirecta, filtros en lista, JPX, Flate+DCT, /Decode, varias imágenes…).
"""

import hashlib
import io
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

HERE = Path(__file__).parent
WIDTH, HEIGHT = 3200, 2400
SCALE = 5000
STEP_M = 500
# Pixel continuo (col, fila) -> ED50 UTM 30N de la hoja recta, con una anisotropía del 0,2 %.
E0, E_PER_COL = 466612.3, 0.6363
N0, N_PER_ROW = 4437890.7, 0.6350
NODES_E = (467000.0, 467500.0, 468000.0, 468500.0)
NODES_N = (4436500.0, 4437000.0, 4437500.0)
ARM_HALF_LENGTH_PX = 30.0
CROSS_WIDTH_PX = 3.0
CROSS_DARK = 0.88
LINDE_WIDTH_PX = 2.0
LINDE_DARK = (255 - 60) / 255
DISPLACED_NODE = (468000.0, 4437000.0)
DISPLACEMENT_PX = 20.0
SUPERSAMPLE = 4
SEED = 307

# Lindes (en píxeles de la hoja recta), lejos de los cruces.
LINDES = (
    ((700.0, 900.0), (1300.0, 900.0)),
    ((1500.0, 1000.0), (2100.0, 1000.0)),
    ((2300.0, 800.0), (2300.0, 1300.0)),
    ((800.0, 1600.0), (800.0, 2100.0)),
    ((1000.0, 1700.0), (1250.0, 1900.0)),
    ((1600.0, 1700.0), (2050.0, 1750.0)),
    ((2400.0, 1700.0), (2900.0, 1900.0)),
    ((300.0, 1300.0), (300.0, 2300.0)),
    ((3120.0, 300.0), (3120.0, 2000.0)),
    ((1500.0, 2300.0), (2000.0, 2300.0)),
    ((1000.0, 500.0), (1000.0, 560.0)),
)
# Negativos: una línea sola, una «T» y una esquina, sin cruce.
NEGATIVES: dict[str, dict[str, Any]] = {
    "linea": {
        "segmentos": [((300.0, 300.0), (900.0, 300.0))],
        "punto": (600.0, 300.0),
    },
    "te": {
        "segmentos": [((1100.0, 200.0), (1100.0, 420.0)), ((1100.0, 310.0), (1400.0, 310.0))],
        "punto": (1100.0, 310.0),
    },
    "esquina": {
        "segmentos": [((2300.0, 200.0), (2300.0, 420.0)), ((2300.0, 420.0), (2650.0, 420.0))],
        "punto": (2300.0, 420.0),
    },
}


def _truth_affine() -> tuple[float, float, float, float, float, float]:
    """(a, b, c, d, e, f): E = a·col + b·fila + c; N = d·col + e·fila + f (hoja recta)."""
    return (E_PER_COL, 0.0, E0, 0.0, -N_PER_ROW, N0)


def _node_pixel_straight(easting: float, northing: float) -> tuple[float, float]:
    return ((easting - E0) / E_PER_COL, (N0 - northing) / N_PER_ROW)


@dataclass(frozen=True)
class SheetGeometry:
    """Cómo se pasa de un punto de la hoja recta a un punto de esta hoja."""

    name: str
    rotation_deg: float  # giro alrededor del centro; 180 es el escaneado al revés

    def to_sheet(self, point: tuple[float, float]) -> tuple[float, float]:
        cx, cy = WIDTH / 2, HEIGHT / 2
        angle = math.radians(self.rotation_deg)
        dx, dy = point[0] - cx, point[1] - cy
        return (
            cx + dx * math.cos(angle) - dy * math.sin(angle),
            cy + dx * math.sin(angle) + dy * math.cos(angle),
        )

    def axes(self) -> dict[str, list[float]]:
        angle = math.radians(self.rotation_deg)

        def rotate(v: tuple[float, float]) -> list[float]:
            return [
                v[0] * math.cos(angle) - v[1] * math.sin(angle),
                v[0] * math.sin(angle) + v[1] * math.cos(angle),
            ]

        return {"este": rotate((1.0, 0.0)), "norte": rotate((0.0, -1.0))}

    def affine(self) -> list[float]:
        """Afín píxel de esta hoja -> (E, N) ED50, exacta."""
        angle = math.radians(self.rotation_deg)
        cos, sin = math.cos(angle), math.sin(angle)
        cx, cy = WIDTH / 2, HEIGHT / 2
        # q = c + R(-θ)(p - c)
        qa, qb = cos, sin
        qc = cx - cos * cx - sin * cy
        qd, qe = -sin, cos
        qf = cy + sin * cx - cos * cy
        a, b, c, d, e, f = _truth_affine()
        return [
            a * qa + b * qd,
            a * qb + b * qe,
            a * qc + b * qf + c,
            d * qa + e * qd,
            d * qb + e * qe,
            d * qc + e * qf + f,
        ]


GEOMETRIES = (
    SheetGeometry("recta", 0.0),
    SheetGeometry("giro_leve", 1.5),
    SheetGeometry("giro_180", 180.0),
    SheetGeometry("cruce_desplazado", 0.0),
)


def _draw_segment(
    dark: np.ndarray, p0: tuple[float, float], p1: tuple[float, float], width: float, value: float
) -> None:
    margin = width / 2 + 2
    x_lo = max(0, int(math.floor(min(p0[0], p1[0]) - margin)))
    x_hi = min(WIDTH, int(math.ceil(max(p0[0], p1[0]) + margin)))
    y_lo = max(0, int(math.floor(min(p0[1], p1[1]) - margin)))
    y_hi = min(HEIGHT, int(math.ceil(max(p0[1], p1[1]) + margin)))
    if x_lo >= x_hi or y_lo >= y_hi:
        return
    xs = x_lo + (np.arange((x_hi - x_lo) * SUPERSAMPLE) + 0.5) / SUPERSAMPLE
    ys = y_lo + (np.arange((y_hi - y_lo) * SUPERSAMPLE) + 0.5) / SUPERSAMPLE
    gx, gy = np.meshgrid(xs, ys)
    vx, vy = p1[0] - p0[0], p1[1] - p0[1]
    length_sq = vx * vx + vy * vy
    t = np.clip(((gx - p0[0]) * vx + (gy - p0[1]) * vy) / length_sq, 0.0, 1.0)
    dist = np.hypot(gx - (p0[0] + t * vx), gy - (p0[1] + t * vy))
    mask = (dist <= width / 2).astype(np.float64)
    h, w = y_hi - y_lo, x_hi - x_lo
    coverage = mask.reshape(h, SUPERSAMPLE, w, SUPERSAMPLE).mean(axis=(1, 3))
    region = dark[y_lo:y_hi, x_lo:x_hi]
    np.maximum(region, coverage * value, out=region)


def _draw_cross(
    dark: np.ndarray, centre: tuple[float, float], axes: dict[str, list[float]]
) -> None:
    for key in ("este", "norte"):
        ux, uy = axes[key]
        p0 = (centre[0] - ARM_HALF_LENGTH_PX * ux, centre[1] - ARM_HALF_LENGTH_PX * uy)
        p1 = (centre[0] + ARM_HALF_LENGTH_PX * ux, centre[1] + ARM_HALF_LENGTH_PX * uy)
        _draw_segment(dark, p0, p1, CROSS_WIDTH_PX, CROSS_DARK)


def _nodes_straight() -> list[tuple[float, float, float, float]]:
    out = []
    for easting in NODES_E:
        for northing in NODES_N:
            col, row = _node_pixel_straight(easting, northing)
            out.append((easting, northing, col, row))
    return out


def _check_lindes_far_from_nodes() -> None:
    for p0, p1 in LINDES:
        for _, _, col, row in _nodes_straight():
            vx, vy = p1[0] - p0[0], p1[1] - p0[1]
            t = max(0.0, min(1.0, ((col - p0[0]) * vx + (row - p0[1]) * vy) / (vx * vx + vy * vy)))
            assert math.hypot(col - (p0[0] + t * vx), row - (p0[1] + t * vy)) >= 100.0


def render(geometry: SheetGeometry) -> np.ndarray:
    rng = np.random.default_rng(SEED)
    dark = np.zeros((HEIGHT, WIDTH), dtype=np.float64)
    axes = geometry.axes()
    for easting, northing, col, row in _nodes_straight():
        if geometry.name == "cruce_desplazado" and (easting, northing) == DISPLACED_NODE:
            col += DISPLACEMENT_PX
        _draw_cross(dark, geometry.to_sheet((col, row)), axes)
    for p0, p1 in LINDES:
        _draw_segment(
            dark, geometry.to_sheet(p0), geometry.to_sheet(p1), LINDE_WIDTH_PX, LINDE_DARK
        )
    for case in NEGATIVES.values():
        for p0, p1 in case["segmentos"]:
            _draw_segment(
                dark, geometry.to_sheet(p0), geometry.to_sheet(p1), LINDE_WIDTH_PX, LINDE_DARK
            )
    # «Texto» del margen: bloques pequeños en las franjas exteriores.
    for _ in range(60):
        strip = int(rng.integers(0, 4))
        if strip < 2:
            x0 = int(rng.integers(20, 160)) if strip == 0 else int(rng.integers(3040, 3170))
            y0 = int(rng.integers(20, HEIGHT - 40))
        else:
            y0 = int(rng.integers(20, 160)) if strip == 2 else int(rng.integers(2240, 2370))
            x0 = int(rng.integers(20, WIDTH - 40))
        dark[y0 : y0 + 12, x0 : x0 + 6] = np.maximum(dark[y0 : y0 + 12, x0 : x0 + 6], 0.8)
    dark = np.clip(dark + rng.normal(0.0, 0.004, dark.shape), 0.0, 1.0)
    return dark


def encode_jpeg(dark: np.ndarray, *, exif_orientation: int | None = None) -> bytes:
    grey = np.rint(255.0 * (1.0 - dark)).astype(np.uint8)
    image = Image.fromarray(grey, mode="L")
    buffer = io.BytesIO()
    kwargs: dict[str, object] = {"format": "JPEG", "quality": 90, "dpi": (200, 200)}
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        kwargs["exif"] = exif
    image.save(buffer, **kwargs)  # type: ignore[arg-type]
    return buffer.getvalue()


@dataclass
class ImageSpec:
    data: bytes
    width: int
    height: int
    filter: str = "/DCTDecode"
    length_mode: str = "direct"  # "direct" | "indirect"
    extra: str = ""
    color_space: str = "/DeviceGray"


@dataclass
class _Pdf:
    parts: list[bytes] = field(default_factory=list)
    offsets: list[int] = field(default_factory=list)

    def add(self, number: int, body: bytes) -> None:
        self.offsets.append(sum(len(p) for p in self.parts))
        self.parts.append(b"%d 0 obj\n" % number + body + b"\nendobj\n")


def build_pdf(images: list[ImageSpec], *, rotate: int = 0, encrypt: bool = False) -> bytes:
    """PDF mínimo con una página y las imágenes dadas, escrito con la stdlib."""
    pdf = _Pdf()
    head = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    pdf.parts.append(head)
    first_image = 4
    content_obj = first_image + len(images)
    length_obj = content_obj + 1
    xobjects = " ".join(f"/Im{k} {first_image + k} 0 R" for k in range(len(images)))
    resources = f"/Resources << /XObject << {xobjects} >> >>" if images else "/Resources << >>"
    pdf.add(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    pdf.add(2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    pdf.add(
        3,
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Rotate {rotate} "
            f"{resources} /Contents {content_obj} 0 R >>"
        ).encode(),
    )
    indirect_lengths: list[tuple[int, int]] = []
    for k, spec in enumerate(images):
        if spec.length_mode == "indirect":
            length_ref = f"{length_obj + len(indirect_lengths)} 0 R"
            indirect_lengths.append((length_obj + len(indirect_lengths), len(spec.data)))
        else:
            length_ref = str(len(spec.data))
        dictionary = (
            f"<< /Type /XObject /Subtype /Image /Width {spec.width} /Height {spec.height} "
            f"/ColorSpace {spec.color_space} /BitsPerComponent 8 /Filter {spec.filter} "
            f"{spec.extra} /Length {length_ref} >>"
        ).encode()
        pdf.add(first_image + k, dictionary + b"\nstream\n" + spec.data + b"\nendstream")
    pdf.add(content_obj, b"<< /Length 0 >>\nstream\n\nendstream")
    for number, length in indirect_lengths:
        pdf.add(number, b"%d" % length)
    xref_at = sum(len(p) for p in pdf.parts)
    count = len(pdf.offsets) + 1
    xref = b"xref\n0 %d\n0000000000 65535 f \n" % count
    base = len(head)
    for offset in pdf.offsets:
        xref += b"%010d 00000 n \n" % (offset + base)
    encrypt_entry = b" /Encrypt 99 0 R" if encrypt else b""
    trailer = b"trailer\n<< /Size %d /Root 1 0 R%s >>\nstartxref\n%d\n%%%%EOF\n" % (
        count,
        encrypt_entry,
        xref_at,
    )
    return b"".join(pdf.parts) + xref + trailer


def _write_fixture_pdfs() -> dict[str, dict[str, object]]:
    _check_lindes_far_from_nodes()
    sheets: dict[str, dict[str, object]] = {}
    for geometry in GEOMETRIES:
        jpeg = encode_jpeg(render(geometry))
        pdf = build_pdf([ImageSpec(jpeg, WIDTH, HEIGHT)])
        name = f"hoja_{geometry.name}.pdf"
        (HERE / name).write_bytes(pdf)
        nodes = []
        for easting, northing, col, row in _nodes_straight():
            drawn_col, drawn_row = geometry.to_sheet((col, row))
            entry: dict[str, object] = {
                "E": easting,
                "N": northing,
                "col": drawn_col,
                "row": drawn_row,
            }
            if geometry.name == "cruce_desplazado" and (easting, northing) == DISPLACED_NODE:
                entry["dibujado_col"] = drawn_col + DISPLACEMENT_PX
                entry["dibujado_row"] = drawn_row
            nodes.append(entry)
        sheets[geometry.name] = {
            "pdf": name,
            "pdf_sha256": hashlib.sha256(pdf).hexdigest(),
            "imagen_sha256": hashlib.sha256(jpeg).hexdigest(),
            "giro_grados": geometry.rotation_deg,
            "afin_pixel_a_ed50": geometry.affine(),
            "ejes": geometry.axes(),
            "nodos": nodes,
            "negativos": {
                key: list(geometry.to_sheet(case["punto"]))
                for key, case in NEGATIVES.items()
            },
        }
    return sheets


# --- Unidades por puntos de control sobre PNOA (historia #384) -------------------------------
#
# No regeneran los PDF (su sha256 depende de libjpeg, lección de #307): reutilizan
# `hoja_recta.pdf` y `hoja_giro_leve.pdf`, sus sha256 y su `afin_pixel_a_ed50` de `verdad.json`.
# Los puntos de control y de comprobación son píxeles inventados llevados a ED50 con la afín
# verdadera y a EPSG:25830 con la tubería literal de EPSG:1632 (la del adapter); los de control
# llevan un ruido determinista de 0,4 m. Las lecturas del margen se generan sobre el borde.

POINT_UNITS_PREFIX = "99999-2R-PUNTOS"
CONTROL_PIXELS: tuple[tuple[str, float, float, str], ...] = (
    ("P01", 400.0, 350.0, "cruce_caminos"),
    ("P02", 1600.0, 300.0, "esquina_edificio"),
    ("P03", 2850.0, 420.0, "vertice_parcela"),
    ("P04", 300.0, 1250.0, "hito"),
    ("P05", 1650.0, 1150.0, "cruce_caminos"),
    ("P06", 2950.0, 1300.0, "puente"),
    ("P07", 450.0, 2100.0, "vertice_parcela"),
    ("P08", 1500.0, 2150.0, "esquina_edificio"),
    ("P09", 2800.0, 2050.0, "cruce_caminos"),  # descartado: dudoso_en_pnoa (desplazado 15 m)
)
CHECK_PIXELS: tuple[tuple[str, float, float], ...] = (
    ("K01", 1000.0, 800.0),
    ("K02", 2300.0, 1700.0),
    ("K03", 900.0, 1750.0),
)
CONTROL_NOISE_M = 0.4
DISCARDED_SHIFT_M = 15.0
# Desplazamientos de la comprobación de la unidad «fuera de umbral» (CA11 de #384, CA13 de #437):
# ~7,5 m, por encima del umbral de 6,5 m del «encaje aproximado» y por debajo del máximo de 9 m.
CHECK_OFFSETS_M = {"K01": (5.3, 5.3), "K02": (-5.3, 5.3), "K03": (0.0, -7.5)}
# Unidad «encaje aproximado» (historia #437): un punto de control más (P10, retenido), así que
# 9 retenidos y 1 descartado en 4 cuadrantes; los objetivos de control llevan un error de lectura
# determinista de 2-3,5 m y los de comprobación ~6 m. Las cifras se fijaron ejecutándolo: RMSE
# 3,06 m, residuo máximo 4,43 m, RMSE LOO 4,74 m y comprobación 5,75 m (máximo 5,85 m).
APPROX_EXTRA_CONTROL = ("P10", 2200.0, 700.0, "vertice_parcela")
APPROX_CONTROL_OFFSETS_M = {
    "P01": (3.0, -1.5),
    "P02": (-2.5, -2.0),
    "P03": (2.0, 2.5),
    "P04": (-3.0, 1.0),
    "P05": (2.5, 2.0),
    "P06": (-1.5, -3.0),
    "P07": (3.0, 0.5),
    "P08": (-2.5, 2.0),
    "P10": (-1.0, -3.0),
}
APPROX_CHECK_OFFSETS_M = {"K01": (4.5, -4.0), "K02": (-4.0, -4.5), "K03": (4.0, 4.5)}
MARGIN_E = 467000.0  # una vertical rotulada en el borde superior (fila 0)
MARGIN_N = 4437500.0  # una horizontal rotulada en el borde izquierdo (columna 0)


def _ed50(affine: list[float], col: float, row: float) -> tuple[float, float]:
    """`afin_pixel_a_ed50` = [b, c, a, e, f, d]: E = b·col + c·fila + a; N = e·col + f·fila + d."""
    return (
        affine[0] * col + affine[1] * row + affine[2],
        affine[3] * col + affine[4] * row + affine[5],
    )


def _transformer() -> Any:
    from pyproj import Transformer

    from parcel_intel.adapters.catastro_historico.datum import ED50_TO_ETRS89_1632

    return Transformer.from_pipeline(ED50_TO_ETRS89_1632)


def _etrs89(transformer: Any, affine: list[float], col: float, row: float) -> tuple[float, float]:
    x, y = transformer.transform(*_ed50(affine, col, row))
    return (float(x), float(y))


def _solve_on_border(value_of: Any, target: float, start: float) -> float:
    """Raíz de `value_of(t) = target` por secante (la función es casi lineal en t)."""
    t0, t1 = start, start + 100.0
    for _ in range(50):
        f0, f1 = value_of(t0) - target, value_of(t1) - target
        if f1 == f0:
            break
        t0, t1 = t1, t1 - f1 * (t1 - t0) / (f1 - f0)
        if abs(t1 - t0) < 1e-9:
            break
    return t1


def _margin_rows(transformer: Any, affine: list[float], crs: str) -> list[str]:
    """M01: eje E en el borde superior; M02: eje N en el borde izquierdo. Los píxeles salen de la
    afín verdadera en el sistema `crs` (EPSG:23030 o EPSG:25830)."""

    def coords(col: float, row: float) -> tuple[float, float]:
        if crs == "EPSG:23030":
            return _ed50(affine, col, row)
        return _etrs89(transformer, affine, col, row)

    col = _solve_on_border(lambda c: coords(c, 0.0)[0], MARGIN_E, 600.0)
    row = _solve_on_border(lambda r: coords(0.0, r)[1], MARGIN_N, 600.0)
    return [f"M01,E,{col:.2f},0.00,{MARGIN_E:.0f}", f"M02,N,0.00,{row:.2f},{MARGIN_N:.0f}"]


def _point_unit(
    name: str,
    sheet: str,
    truth: dict[str, Any],
    *,
    margin_crs: str,
    check_offsets: dict[str, tuple[float, float]] | None = None,
    control_offsets: dict[str, tuple[float, float]] | None = None,
    extra_controls: tuple[tuple[str, float, float, str], ...] = (),
) -> dict[str, bytes]:
    data = truth["hojas"][sheet]
    affine = data["afin_pixel_a_ed50"]
    transformer = _transformer()
    unit_id = f"{POINT_UNITS_PREFIX}{name}"
    hoja = {
        "formato": "hoja_renovacion_puntos@1",
        "unit_id": unit_id,
        "municipio_ine": "99999",
        "producto": "2R",
        "poligono": 1,
        "hoja": unit_id.split("-")[-1],
        "pdf": data["pdf"],
        "pdf_sha256": data["pdf_sha256"],
        "imagen_sha256": data["imagen_sha256"],
        "imagen_ancho_px": truth["ancho_px"],
        "imagen_alto_px": truth["alto_px"],
        "procedencia": "sintetica.procedencia.json",
        "fecha_acceso": "2026-11-29",
        "escala": truth["escala"],
        "crs_declarado": "EPSG:23030",
        "encajado_por": "fixture-sintetica",
        "encajado_en": "2026-11-29T10:00:00+01:00",
    }
    controls = [
        "punto_id,col,row,x_25830,y_25830,fuente_coordenada,detalle,estado,motivo_descarte"
    ]
    for k, (point_id, col, row, detail) in enumerate(CONTROL_PIXELS + extra_controls):
        x, y = _etrs89(transformer, affine, col, row)
        angle = 2.1 * (k + 1)
        x += CONTROL_NOISE_M * math.cos(angle)
        y += CONTROL_NOISE_M * math.sin(angle)
        dx, dy = (control_offsets or {}).get(point_id, (0.0, 0.0))
        x += dx
        y += dy
        if point_id == "P09":
            x += DISCARDED_SHIFT_M
            state = "descartado,dudoso_en_pnoa"
        else:
            state = "retenido,"
        controls.append(
            f"{point_id},{col:.2f},{row:.2f},{x:.3f},{y:.3f},PNOA 2009,{detail},{state}"
        )
    checks = ["punto_id,col,row,x_25830,y_25830,fuente_coordenada"]
    for point_id, col, row in CHECK_PIXELS:
        x, y = _etrs89(transformer, affine, col, row)
        dx, dy = (check_offsets or {}).get(point_id, (0.0, 0.0))
        checks.append(f"{point_id},{col:.2f},{row:.2f},{x + dx:.3f},{y + dy:.3f},PNOA 2023")
    margin = ["lectura_id,eje,col,row,valor", *_margin_rows(transformer, affine, margin_crs)]
    return {
        "hoja.json": (json.dumps(hoja, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        "puntos_control.csv": ("\n".join(controls) + "\n").encode("utf-8"),
        "comprobacion.csv": ("\n".join(checks) + "\n").encode("utf-8"),
        "margen.csv": ("\n".join(margin) + "\n").encode("utf-8"),
    }


def write_point_units(root: Path = HERE / "curated") -> list[str]:
    """Escribe las unidades por puntos (#384 y #437) bajo `root` y devuelve sus `unit_id`:
    - `99999-2R-PUNTOS` (giro leve): aceptable, margen en ED50 (`confirmada`);
    - `99999-2R-PUNTOS_MARGEN25830` (recta): margen generado en EPSG:25830 (`contradicha`);
    - `99999-2R-PUNTOS_COMPROBACION` (recta): comprobación fuera de umbral (CA11, CA13 de #437);
    - `99999-2R-PUNTOS_APROX` (giro leve): errores de lectura de 3-5 m, aceptable solo como
      «encaje aproximado» (#437)."""
    truth = json.loads((HERE / "verdad.json").read_text(encoding="utf-8"))
    units = {
        "": _point_unit("", "giro_leve", truth, margin_crs="EPSG:23030"),
        "_MARGEN25830": _point_unit("_MARGEN25830", "recta", truth, margin_crs="EPSG:25830"),
        "_COMPROBACION": _point_unit(
            "_COMPROBACION",
            "recta",
            truth,
            margin_crs="EPSG:23030",
            check_offsets=CHECK_OFFSETS_M,
        ),
        "_APROX": _point_unit(
            "_APROX",
            "giro_leve",
            truth,
            margin_crs="EPSG:23030",
            check_offsets=APPROX_CHECK_OFFSETS_M,
            control_offsets=APPROX_CONTROL_OFFSETS_M,
            extra_controls=(APPROX_EXTRA_CONTROL,),
        ),
    }
    written = []
    for name, files in units.items():
        unit_id = f"{POINT_UNITS_PREFIX}{name}"
        directory = root / unit_id
        directory.mkdir(parents=True, exist_ok=True)
        for file_name, content in files.items():
            (directory / file_name).write_bytes(content)
        written.append(unit_id)
    return written


def main() -> None:
    truth = {
        "formato": "verdad_cuadricula_sintetica@1",
        "ancho_px": WIDTH,
        "alto_px": HEIGHT,
        "escala": SCALE,
        "crs": "EPSG:23030",
        "paso_rejilla_m": STEP_M,
        "hojas": _write_fixture_pdfs(),
    }
    (HERE / "verdad.json").write_text(
        json.dumps(truth, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["puntos"]:
        write_point_units()
    else:
        main()
