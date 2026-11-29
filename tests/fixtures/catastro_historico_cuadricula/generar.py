"""Genera las hojas SINTÉTICAS de la fixture (historia #307, ADR 0074).

Todo es inventado: una rejilla de cruces y unas lindes dibujadas con numpy, sin nada del
Catastro. Determinista (semilla fija). Dibuja con supersampling 4× y reduce por media de
bloques, de modo que los centros de los cruces quedan en subpíxel y su posición verdadera
se conoce exactamente. Los PDF resultantes están VERSIONADOS: el sha256 del JPEG depende
de la versión de libjpeg y no se puede regenerar en cada test.

Uso: `uv run python tests/fixtures/catastro_historico_cuadricula/generar.py`.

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
    main()
