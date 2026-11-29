"""Generador de la FIXTURE SINTÉTICA de la descarga Shapefile de Catastro (historia #299).

Solo stdlib y sin importar `parcel_intel`: los escritores de `.shp`/`.shx`/`.dbf` son
independientes del lector que se prueba. Determinista (sin reloj ni azar): fechas fijas en los
ZIP y en los ficheros en disco. Ver `README.md`.

    units()                       # {carpeta de la unidad: {capa: {extensión: bytes}}}
    write(dest, layout, units())  # escribe una disposición y devuelve la entrada
    generate(dest, layout)        # las tres unidades base
"""

from __future__ import annotations

import io
import os
import struct
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from tests.fixtures.generate_caminos import ORIGIN_X, ORIGIN_Y, TILES, Tile, clockwise_ring

Layout = Literal["plana", "por_capa", "zip"]
Point = tuple[float, float]
Part = tuple[Point, ...]
Layers = dict[str, dict[str, bytes]]

FIXED_TIME = datetime(2026, 8, 1, 12, 0, 0, tzinfo=UTC)
ZIP_DATE_TIME = (2026, 8, 1, 12, 0, 0)
REQUEST_ZIP = "20260801120000_PETICION_DESCARGA_SHA.zip"

RA_99001 = "99_RA_01082026_SHP/99001"
UA_99001 = "99_UA_01082026_SHP/99001"
RA_28043 = "28_RA_01082026_SHP/28043"

PRJ_UTM30 = (
    'PROJCS["ETRS_1989_UTM_Zone_30N",GEOGCS["GCS_ETRS_1989",DATUM["D_ETRS_1989",'
    'SPHEROID["GRS_1980",6378137.0,298.257222101]],PRIMEM["Greenwich",0.0],'
    'UNIT["Degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
    'PARAMETER["False_Easting",500000.0],PARAMETER["False_Northing",0.0],'
    'PARAMETER["Central_Meridian",-3.0],PARAMETER["Scale_Factor",0.9996],'
    'PARAMETER["Latitude_Of_Origin",0.0],UNIT["Meter",1.0]]'
).encode("ascii")
PRJ_ETRS89_GEO = (
    'GEOGCS["GCS_ETRS_1989",DATUM["D_ETRS_1989",SPHEROID["GRS_1980",6378137.0,298.257222101]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
).encode("ascii")

# Centinelas: ningún informe ni mensaje puede contenerlos (CA6, CA13).
TITULAR_SENTINEL = "TITULAR CENTINELA"
NIF_SENTINEL = "00000000T"
LABEL_SENTINELS = ("Calle Mayor", "Casa de Titular Centinela", "Camino 9012")
DELETED_LABEL = "Camino Centinela De Baja"

NULL, POINT, POLYLINE, POLYGON = 0, 1, 3, 5
CURRENT = 99999999


@dataclass(frozen=True)
class Field:
    name: str
    type: str  # "C" o "N"
    length: int


def _dbf_value(value: object, spec: Field, encoding: str) -> bytes:
    if spec.type == "N":
        text = "" if value is None else str(value)
        raw = text.rjust(spec.length).encode("ascii")
    else:
        raw = ("" if value is None else str(value)).encode(encoding).ljust(spec.length, b" ")
    if len(raw) > spec.length:
        raise ValueError(f"{spec.name}: valor más largo que el campo")
    return raw


def dbf_bytes(
    fields: Sequence[Field],
    rows: Sequence[Mapping[str, object]],
    language_driver: int = 0x57,
    encoding: str = "cp1252",
    deleted: frozenset[int] = frozenset(),
) -> bytes:
    """dBase III. `deleted`: índices (desde 0) de registros con marca de borrado."""
    header_length = 32 + 32 * len(fields) + 1
    record_length = 1 + sum(f.length for f in fields)
    out = bytearray(
        struct.pack("<B3BIHH", 0x03, 126, 8, 1, len(rows), header_length, record_length)
    )
    out += bytes(17)
    out += bytes([language_driver, 0, 0])
    for spec in fields:
        name = spec.name.encode("ascii").ljust(11, b"\x00")
        out += name + spec.type.encode("ascii") + bytes(4) + bytes([spec.length, 0]) + bytes(14)
    out += b"\x0d"
    for index, row in enumerate(rows):
        out += b"*" if index in deleted else b" "
        for spec in fields:
            out += _dbf_value(row.get(spec.name), spec, encoding)
    out += b"\x1a"
    return bytes(out)


Shape = tuple[Part, ...] | None
"""Partes de un polígono o de una polilínea; un punto es una parte de un solo punto."""


def _content(shape_type: int, shape: Shape) -> bytes:
    if shape is None:
        return struct.pack("<i", NULL)
    if shape_type == POINT:
        x, y = shape[0][0]
        return struct.pack("<idd", POINT, x, y)
    parts = shape
    points = [p for part in parts for p in part]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    indices: list[int] = []
    total = 0
    for part in parts:
        indices.append(total)
        total += len(part)
    out = struct.pack("<i4dii", shape_type, min(xs), min(ys), max(xs), max(ys), len(parts), total)
    out += struct.pack(f"<{len(parts)}i", *indices)
    out += b"".join(struct.pack("<dd", x, y) for x, y in points)
    return out


def _points(shapes: Sequence[Shape]) -> list[Point]:
    return [p for shape in shapes if shape is not None for part in shape for p in part]


def _shp_header(shape_type: int, length_words: int, points: list[Point]) -> bytes:
    xs = [p[0] for p in points] or [0.0]
    ys = [p[1] for p in points] or [0.0]
    out = struct.pack(">7i", 9994, 0, 0, 0, 0, 0, length_words)
    out += struct.pack("<ii", 1000, shape_type)
    out += struct.pack("<4d", min(xs), min(ys), max(xs), max(ys))
    out += struct.pack("<4d", 0.0, 0.0, 0.0, 0.0)
    return out


def shp_bytes(shape_type: int, shapes: Sequence[Shape]) -> tuple[bytes, bytes]:
    """`(.shp, .shx)` con la cabecera de 100 bytes de la especificación ESRI."""
    records = bytearray()
    index = bytearray()
    offset_words = 50
    for number, shape in enumerate(shapes, start=1):
        content = _content(shape_type, shape)
        words = len(content) // 2
        index += struct.pack(">ii", offset_words, words)
        records += struct.pack(">ii", number, words) + content
        offset_words += 4 + words
    points = _points(shapes)
    shp = _shp_header(shape_type, 50 + len(records) // 2, points) + bytes(records)
    shx = _shp_header(shape_type, 50 + len(index) // 2, points) + bytes(index)
    return shp, shx


def rect(x0: float, y0: float, x1: float, y1: float) -> Part:
    """Rectángulo en sentido horario (exterior, especificación ESRI)."""
    return ((x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0))


def hole(x0: float, y0: float, x1: float, y1: float) -> Part:
    """Rectángulo en sentido antihorario (hueco)."""
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))


def layer(
    shape_type: int,
    shapes: Sequence[Shape],
    fields: Sequence[Field],
    rows: Sequence[Mapping[str, object]],
    prj: bytes | None = PRJ_UTM30,
    cpg: bytes | None = None,
    language_driver: int = 0x57,
) -> dict[str, bytes]:
    shp, shx = shp_bytes(shape_type, shapes)
    files = {".shp": shp, ".shx": shx, ".dbf": dbf_bytes(fields, rows, language_driver)}
    if prj is not None:
        files[".prj"] = prj
    if cpg is not None:
        files[".cpg"] = cpg
    return files


# --- Capas -----------------------------------------------------------------------------------

PARCEL_FIELDS = (
    Field("NINTERNO", "N", 10),
    Field("MAPA", "N", 6),
    Field("DELEGACIO", "N", 2),
    Field("MUNICIPIO", "N", 3),
    Field("MASA", "C", 5),
    Field("HOJA", "C", 7),
    Field("TIPO", "C", 1),
    Field("PARCELA", "C", 5),
    Field("REFCAT", "C", 14),
    Field("COORX", "N", 9),
    Field("COORY", "N", 10),
    Field("VIA", "N", 5),
    Field("NUMERO", "N", 4),
    Field("NUMERODUP", "C", 1),
    Field("NUMSYMBOL", "N", 2),
    Field("AREA", "N", 10),
    Field("FECHAALTA", "N", 8),
    Field("FECHABAJA", "N", 8),
    Field("PCAT1", "C", 7),
    Field("PCAT2", "C", 7),
    Field("TITULAR", "C", 40),  # señuelo: fuera del modelo
    Field("NIF", "C", 9),  # señuelo: fuera del modelo
)


@dataclass(frozen=True)
class SyntheticParcel:
    reference: str
    number: str
    kind: str
    area: int
    start: int
    rings: tuple[Part, ...]
    end: int = CURRENT


def parcel_layer(
    parcels: Sequence[SyntheticParcel], delegation: int, municipality: int, prj: bytes = PRJ_UTM30
) -> dict[str, bytes]:
    rows = []
    for index, item in enumerate(parcels, start=1):
        xs = [x for ring in item.rings for x, _ in ring]
        ys = [y for ring in item.rings for _, y in ring]
        rows.append(
            {
                "NINTERNO": index,
                "MAPA": 1,
                "DELEGACIO": delegation,
                "MUNICIPIO": municipality,
                "MASA": item.reference[6:9] if item.kind != "U" else item.reference[:5],
                "HOJA": item.reference[5] if item.kind != "U" else item.reference[7:],
                "TIPO": item.kind,
                "PARCELA": item.number,
                "REFCAT": item.reference,
                "COORX": int((min(xs) + max(xs)) / 2),
                "COORY": int((min(ys) + max(ys)) / 2),
                "VIA": 0,
                "NUMERO": 0,
                "NUMERODUP": "",
                "NUMSYMBOL": 1,
                "AREA": item.area,
                "FECHAALTA": item.start,
                "FECHABAJA": item.end,
                "PCAT1": item.reference[:7],
                "PCAT2": item.reference[7:],
                "TITULAR": TITULAR_SENTINEL,
                "NIF": NIF_SENTINEL,
            }
        )
    return layer(POLYGON, [p.rings for p in parcels], PARCEL_FIELDS, rows, prj=prj)


def _map_layer(kind: str, delegation: int, municipality: int) -> dict[str, bytes]:
    fields = (
        Field("NINTERNO", "N", 10),
        Field("MAPA", "N", 6),
        Field("TIPO", "C", 1),
        Field("DELEGACIO", "N", 2),
        Field("MUNICIPIO", "N", 3),
        Field("FECHAALTA", "N", 8),
        Field("FECHABAJA", "N", 8),
    )
    row = {
        "NINTERNO": 1,
        "MAPA": 1,
        "TIPO": kind,
        "DELEGACIO": delegation,
        "MUNICIPIO": municipality,
        "FECHAALTA": 20100101,
        "FECHABAJA": CURRENT,
    }
    return layer(POLYGON, [(rect(0, 0, 1000, 1000),)], fields, [row])


X0, Y0 = 400000.0, 4400000.0


def _r(x0: float, y0: float, x1: float, y1: float) -> Part:
    return rect(X0 + x0, Y0 + y0, X0 + x1, Y0 + y1)


def _h(x0: float, y0: float, x1: float, y1: float) -> Part:
    return hole(X0 + x0, Y0 + y0, X0 + x1, Y0 + y1)


PARCELS_99001_RA = (
    SyntheticParcel("99001A99100001", "00001", "R", 5000, 20190101, (_r(0, 0, 100, 50),)),
    SyntheticParcel("99001A99100002", "00002", "R", 5000, 20200315, (_r(0, 50, 100, 100),)),
    SyntheticParcel("99001A99100003", "00003", "R", 5000, 20250601, (_r(0, 100, 100, 150),)),
    # Serie 9000 con hueco: 100 × 100 − 20 × 10 = 9 800 m² (AREA declarada 10 000).
    SyntheticParcel(
        "99001A99109001",
        "09001",
        "R",
        10000,
        20210101,
        (_r(200, 0, 300, 100), _h(220, 20, 240, 30)),
    ),
    # Serie 9000 multiparte: 50 × 20 + 30 × 10 = 1 300 m².
    SyntheticParcel(
        "99001A99109002", "09002", "R", 1300, 20220202, (_r(400, 0, 450, 20), _r(400, 50, 430, 60))
    ),
    # De baja: fuera de todo (40 × 40).
    SyntheticParcel(
        "99001A99109003", "09003", "R", 1600, 20150101, (_r(500, 0, 540, 40),), end=20200101
    ),
    # Expediente abierto (mil años sumados): vigente, 60 × 10 = 600 m².
    SyntheticParcel("99001A99109004", "09004", "R", 600, 30251010, (_r(600, 0, 660, 10),)),
    # Artificio 09000, TIPO X: excluida.
    SyntheticParcel("99001A99109000", "09000", "X", 250000, 20240101, (_r(-500, -500, 0, 0),)),
)

PARCELS_99001_UA = (
    SyntheticParcel("9999901VK9990N", "01", "U", 200, 20230101, (_r(1000, 1000, 1010, 1020),)),
    SyntheticParcel("9999902VK9990N", "02", "U", 200, 20230101, (_r(1010, 1000, 1020, 1020),)),
)

LINE_FIELDS = (
    Field("NINTERNO", "N", 10),
    Field("MAPA", "N", 6),
    Field("TTGGSS", "C", 6),
    Field("VIA", "N", 10),
    Field("NUMSYMBOL", "N", 2),
    Field("FECHAALTA", "N", 8),
    Field("FECHABAJA", "N", 8),
)

LINES_99001: tuple[tuple[str, tuple[Part, ...], int], ...] = (
    ("060402", (((X0, Y0 + 200), (X0 + 100, Y0 + 200)),), CURRENT),  # 100 m
    ("060402", (((X0, Y0 + 210), (X0 + 50, Y0 + 210)),), CURRENT),  # 50 m
    ("060404", (((X0 + 10, Y0 + 300), (X0 + 13, Y0 + 304)),), CURRENT),  # 5 m
    (
        "030102",
        (
            ((X0, Y0 + 400), (X0 + 10, Y0 + 400)),
            ((X0, Y0 + 410), (X0 + 10, Y0 + 410), (X0 + 20, Y0 + 410)),
        ),
        CURRENT,
    ),  # 10 + 20 = 30 m
    ("999999", (((X0, Y0 + 500), (X0 + 7, Y0 + 500)),), CURRENT),  # 7 m, sin descripción
    ("060402", (((X0, Y0 + 600), (X0 + 1000, Y0 + 600)),), 20200101),  # de baja
)


def line_layer() -> dict[str, bytes]:
    shapes: list[Shape] = [parts for _, parts, _ in LINES_99001]
    rows = [
        {
            "NINTERNO": i,
            "MAPA": 1,
            "TTGGSS": code,
            "VIA": 0,
            "NUMSYMBOL": 1,
            "FECHAALTA": 20200101,
            "FECHABAJA": end,
        }
        for i, (code, _, end) in enumerate(LINES_99001, start=1)
    ]
    return layer(POLYLINE, shapes, LINE_FIELDS, rows)


LABEL_FIELDS = (
    Field("NINTERNO", "N", 10),
    Field("MAPA", "N", 6),
    Field("TTGGSS", "C", 6),
    Field("ROTULO", "C", 32),
    Field("NUMSYMBOL", "N", 2),
    Field("FECHAALTA", "N", 8),
    Field("FECHABAJA", "N", 8),
)

LABELS_99001: tuple[tuple[str, str, int], ...] = (
    *(("189803", f"Camino Ficticio {chr(ord('A') + i)}", CURRENT) for i in range(25)),
    ("189803", "CAÑADA REAL SINTÉTICA", CURRENT),
    ("189203", "Paraje El Ensayo", CURRENT),
    ("189301", "Calle Mayor", CURRENT),
    ("189300", "Casa de Titular Centinela", CURRENT),
    ("189401", "Camino 9012", CURRENT),
    ("189803", DELETED_LABEL, 20200101),
)


def label_layer(labels: Sequence[tuple[str, str, int]] = LABELS_99001) -> dict[str, bytes]:
    shapes: list[Shape] = [(((X0 + 10.0 * i, Y0 + 700.0),),) for i in range(len(labels))]
    rows = [
        {
            "NINTERNO": i,
            "MAPA": 1,
            "TTGGSS": code,
            "ROTULO": text,
            "NUMSYMBOL": 1,
            "FECHAALTA": 20200101,
            "FECHABAJA": end,
        }
        for i, (code, text, end) in enumerate(labels, start=1)
    ]
    return layer(POINT, shapes, LABEL_FIELDS, rows, cpg=b"1252")


def _header_only_layers() -> Layers:
    masa_fields = (
        Field("NINTERNO", "N", 10),
        Field("MAPA", "N", 6),
        Field("DELEGACIO", "N", 2),
        Field("MUNICIPIO", "N", 3),
        Field("MASA", "C", 5),
        Field("HOJA", "C", 7),
        Field("TIPO", "C", 1),
        Field("FECHAALTA", "N", 8),
        Field("FECHABAJA", "N", 8),
    )
    masa_row = {
        "NINTERNO": 1,
        "MAPA": 1,
        "DELEGACIO": 99,
        "MUNICIPIO": 1,
        "MASA": "991",
        "HOJA": "A",
        "TIPO": "R",
        "FECHAALTA": 20100101,
        "FECHABAJA": CURRENT,
    }
    sub_fields = (
        Field("NINTERNO", "N", 10),
        Field("MAPA", "N", 6),
        Field("DELEGACIO", "N", 2),
        Field("MUNICIPIO", "N", 3),
        Field("MASA", "C", 5),
        Field("PARCELA", "C", 5),
        Field("REFCAT", "C", 14),
        Field("SUBPARCE", "C", 4),
        Field("TIPO", "C", 1),
        Field("FECHAALTA", "N", 8),
        Field("FECHABAJA", "N", 8),
    )
    sub_rows = [
        {
            "NINTERNO": i,
            "MAPA": 1,
            "DELEGACIO": 99,
            "MUNICIPIO": 1,
            "MASA": "991",
            "PARCELA": f"0000{i}",
            "REFCAT": f"99001A9910000{i}",
            "SUBPARCE": "a",
            "TIPO": "R",
            "FECHAALTA": 20100101,
            "FECHABAJA": CURRENT,
        }
        for i in (1, 2)
    ]
    ejes_fields = (
        Field("NINTERNO", "N", 10),
        Field("MAPA", "N", 6),
        Field("TTGGSS", "C", 6),
        Field("VIA", "N", 10),
        Field("NUMSYMBOL", "N", 2),
        Field("FECHAALTA", "N", 8),
        Field("FECHABAJA", "N", 8),
    )
    ejes_row = {
        "NINTERNO": 1,
        "MAPA": 1,
        "TTGGSS": "161101",
        "VIA": 0,
        "NUMSYMBOL": 1,
        "FECHAALTA": 20100101,
        "FECHABAJA": CURRENT,
    }
    return {
        "MASA": layer(POLYGON, [(_r(0, 0, 700, 700),)], masa_fields, [masa_row]),
        "SUBPARCE": layer(
            POLYGON, [(_r(0, 0, 100, 50),), (_r(0, 50, 100, 100),)], sub_fields, sub_rows
        ),
        "EJES": layer(
            POLYLINE,
            [(((X0, Y0 + 800), (X0 + 100, Y0 + 800)),)],
            ejes_fields,
            [ejes_row],
            language_driver=0,
        ),
    }


def _tile(reference: str) -> Tile:
    return next(t for t in TILES if t.ref == reference)


def _moved_corner(tile: Tile, dx: float) -> Part:
    """Anillo de la tesela con la esquina NE desplazada `dx` m en X."""
    ring = list(clockwise_ring(tile))
    x, y = ring[2]
    ring[2] = (x + dx, y)
    return tuple(ring)


def _moved_east_side(tile: Tile, dx: float) -> Part:
    x0, x1 = ORIGIN_X + tile.x0, ORIGIN_X + tile.x1 + dx
    y0, y1 = ORIGIN_Y + tile.y0, ORIGIN_Y + tile.y1
    return rect(x0, y0, x1, y1)


def parcels_28043() -> tuple[SyntheticParcel, ...]:
    """Desde la tabla de `generate_caminos` (importada, no copiada). Oráculos:
    09101 idéntica; 09102 esquina movida 1 mm (Δ = 0,001 × 10 / 2 = 0,005 m²); 09201 lado este
    desplazado 2 m (Δ = 2 × 10 = 20 m²); 09202 de baja (solo INSPIRE); 09203 solo Shapefile."""
    t9101, t9102 = _tile("28043A99109101"), _tile("28043A99109102")
    t9201, t9202 = _tile("28043A99209201"), _tile("28043A99209202")
    t0001 = _tile("28043A99100001")
    only = rect(ORIGIN_X + 600, ORIGIN_Y, ORIGIN_X + 610, ORIGIN_Y + 10)
    return (
        SyntheticParcel(t0001.ref, "00001", "R", t0001.area, 20200101, (clockwise_ring(t0001),)),
        SyntheticParcel(t9101.ref, "09101", "R", t9101.area, 20200101, (clockwise_ring(t9101),)),
        SyntheticParcel(
            t9102.ref, "09102", "R", t9102.area, 20200101, (_moved_corner(t9102, 0.001),)
        ),
        SyntheticParcel(
            t9201.ref, "09201", "R", t9201.area, 20200101, (_moved_east_side(t9201, 2.0),)
        ),
        SyntheticParcel(
            t9202.ref, "09202", "R", t9202.area, 20200101, (clockwise_ring(t9202),), end=20200101
        ),
        SyntheticParcel("28043A99209203", "09203", "R", 100, 20200101, (only,)),
    )


def units() -> dict[str, Layers]:
    rural: Layers = {
        "PARCELA": parcel_layer(PARCELS_99001_RA, 99, 1),
        "MAPA": _map_layer("R", 99, 1),
        "ELEMLIN": line_layer(),
        "ELEMTEX": label_layer(),
        **_header_only_layers(),
    }
    urban: Layers = {
        "PARCELA": parcel_layer(PARCELS_99001_UA, 99, 1),
        "MAPA": _map_layer("U", 99, 1),
    }
    colmenar: Layers = {
        "PARCELA": parcel_layer(parcels_28043(), 28, 43),
        "MAPA": _map_layer("R", 28, 43),
    }
    return {RA_99001: rural, UA_99001: urban, RA_28043: colmenar}


# --- Disposiciones -----------------------------------------------------------------------------


def _member_names(layers: Layers, layout: Layout) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for name, parts in sorted(layers.items()):
        for extension, content in sorted(parts.items()):
            if layout == "plana":
                files[f"{name}{extension}"] = content
            elif layout == "por_capa":
                files[f"{name}/{name}{extension.upper()}"] = content
            else:
                files[f"{name.lower()}{extension}"] = content
    return files


def zip_bytes(members: Mapping[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in sorted(members):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, members[name])
    return buffer.getvalue()


def write_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    stamp = FIXED_TIME.timestamp()
    os.utime(path, (stamp, stamp))


def write(dest: Path, layout: Layout, unit_layers: Mapping[str, Layers]) -> Path:
    """Escribe las unidades en `dest` y devuelve la entrada del comando (`dest`)."""
    if layout != "zip":
        for unit, layers in sorted(unit_layers.items()):
            for name, content in _member_names(layers, layout).items():
                write_file(dest / unit / name, content)
        return dest
    by_kind: dict[str, dict[str, bytes]] = {}
    for unit, layers in sorted(unit_layers.items()):
        kind_dir, municipality = unit.split("/")
        by_kind.setdefault(f"{kind_dir}.zip", {})[f"{municipality}.zip"] = zip_bytes(
            _member_names(layers, layout)
        )
    request = {name: zip_bytes(members) for name, members in by_kind.items()}
    write_file(dest / REQUEST_ZIP, zip_bytes(request))
    return dest


def generate(dest: Path, layout: Layout) -> Path:
    return write(dest, layout, units())
