"""Generador del ZIP SINTÉTICO del Callejero de la Comunidad de Madrid (historia #624).

`build_zip()` fabrica en memoria un `Callejero_CM.zip` con la forma del real
(`GDIE_G_CALLES.shp/.shx/.prj` y `gdie_g_calles.dbf`): PolyLine en EPSG:25830, DBF con los
**11 campos reales** en **CP850** (byte 29 = 0x02) y señuelos en `DSVIAL_NOR`, `DSPART` y
`CDVIAL_INE` que nunca deben llegar al derivado. Las coordenadas caen dentro de los límites
reales de `tests/fixtures/caminos/ign_au_ambito_7_municipios.xml`. Los nombres son inventados
o genéricos; ninguno es de una persona.

Las variantes incoherentes de CA6 se fabrican con los parámetros de `build_zip`.

`python tests/fixtures/callejero_madrid/generar_zip_sintetico.py` escribe
`callejero_sintetico.zip` junto a este fichero (reproducible byte a byte).
"""

import io
import struct
import zipfile
from dataclasses import dataclass, replace
from pathlib import Path

DIRECTORY = Path(__file__).parent
REAL_PRJ = (DIRECTORY / "gdie_g_calles.prj").read_bytes()
GEOGRAPHIC_PRJ = (
    b'GEOGCS["GCS_ETRS_1989",DATUM["D_ETRS_1989",SPHEROID["GRS_1980",6378137.0,'
    b'298.257222101]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)

Line = tuple[tuple[float, float], ...]

# Puntos interiores (comprobados en el test del generador con los límites reales del IGN).
COLMENAR = (460214.0, 4437278.0)
ARANJUEZ = (444270.0, 4428814.0)
CHINCHON = (459937.0, 4445442.0)
VILLACONEJOS = (457397.0, 4440372.0)
MADRID = (440000.0, 4474000.0)  # Madrid capital (079): fuera del ámbito


def _segment(origin: tuple[float, float], dx: float, dy: float = 0.0) -> Line:
    x, y = origin
    return ((x, y), (x + dx / 2, y + dy / 2), (x + dx, y + dy))


@dataclass(frozen=True)
class Record:
    """Un vial sintético. Los textos son `bytes` ya en CP850 (como en el DBF real)."""

    municipio: bytes  # CDMUNICIPI, 3 dígitos
    cdvial: bytes
    cdtvia: bytes
    dsvial: bytes
    parts: tuple[Line, ...]
    deleted: bool = False
    shape_type: int = 3  # 3 = PolyLine; 0 = forma nula; 5 = polígono...


def _shifted(origin: tuple[float, float], dx: float, dy: float) -> tuple[float, float]:
    return (origin[0] + dx, origin[1] + dy)


RECORDS: tuple[Record, ...] = (
    # Cmno multiparte con las dos partes dentro de Colmenar.
    Record(
        b"043",
        b"04300001",
        b"Cmno",
        b"Huerta Vieja",
        (_segment(COLMENAR, 200.0), _segment(_shifted(COLMENAR, 0, 300), 200.0)),
    ),
    # Cmno con una parte dentro y otra en Aranjuez: sale con una sola parte.
    Record(
        b"043",
        b"04300002",
        b"Cmno",
        b"Valdelobos",
        (_segment(_shifted(COLMENAR, 0, -300), 250.0), _segment(ARANJUEZ, 250.0)),
    ),
    # Vial de Colmenar enteramente en Aranjuez: se descarta y se cuenta.
    Record(b"043", b"043A0003", b"Cmno", b"Lejano", (_segment(ARANJUEZ, 0.0, 300.0),)),
    # «C¤ada» (0xA4 = ñ en CP850) con un nombre con 0xA2 (ó): tipo «Cañada».
    Record(
        b"043",
        b"04300004",
        b"C\xa4ada",
        b"de Chinch\xa2n",
        (_segment(_shifted(COLMENAR, 0, 600), 300.0),),
    ),
    # Cmno «Ca¤ada Morena»: tipo_y_nombre.
    Record(
        b"043",
        b"04300005",
        b"Cmno",
        b"Ca\xa4ada Morena",
        (_segment(_shifted(COLMENAR, 0, 900), 150.0),),
    ),
    # Calle «Camino del Cementerio»: nombre.
    Record(
        b"043",
        b"04300006",
        b"Calle",
        b"Camino del Cementerio",
        (_segment(_shifted(COLMENAR, 0, 1200), 120.0),),
    ),
    # Calle «Calle Mayor» y «Caminos Nuevos»: no son camino.
    Record(
        b"043",
        b"04300007",
        b"Calle",
        b"Calle Mayor",
        (_segment(_shifted(COLMENAR, 0, 1500), 80.0),),
    ),
    Record(
        b"043",
        b"04300008",
        b"Calle",
        b"Caminos Nuevos",
        (_segment(_shifted(COLMENAR, 0, 1800), 90.0),),
    ),
    # Registro borrado: se salta y se cuenta.
    Record(
        b"043",
        b"04300009",
        b"Cmno",
        b"Borrado",
        (_segment(_shifted(COLMENAR, 0, 2100), 100.0),),
        deleted=True,
    ),
    # Cmno que cruza de Colmenar a Chinchón: se recorta; lo de fuera no pasa a Chinchón.
    Record(
        b"043",
        b"04300010",
        b"Cmno",
        b"de la Raya",
        ((COLMENAR, _shifted(COLMENAR, 0, 4000), CHINCHON),),
    ),
    # Chinchón: una Calle «Cañada» (nombre).
    Record(
        b"052",
        b"05200001",
        b"Calle",
        b"Ca\xa4ada",
        (_segment(CHINCHON, 200.0),),
    ),
    # Villaconejos: solo calles (CA5).
    Record(b"170", b"17000001", b"Calle", b"Mayor", (_segment(VILLACONEJOS, 100.0),)),
    Record(b"170", b"17000002", b"Plaza", b"de Espa\xa4a", (_segment(VILLACONEJOS, 0, 60.0),)),
    # Viales de un municipio no pedido.
    Record(b"079", b"07900001", b"Cmno", b"Ajeno", (_segment(MADRID, 500.0),)),
)

DECOY_NOR = b"SENUELO NORMALIZADO"
DECOY_PART = b"SENUEL"
DECOY_INE = b"99999"
DECOYS = (DECOY_NOR, DECOY_PART, DECOY_INE)

# (nombre, tipo, longitud, decimales) de los 11 campos reales de gdie_g_calles.dbf.
FIELDS: tuple[tuple[str, bytes, int, int], ...] = (
    ("CDID", b"N", 10, 0),
    ("CDMUNICIPI", b"C", 3, 0),
    ("CDVIAL", b"C", 8, 0),
    ("CDTVIA", b"C", 5, 0),
    ("DSPART", b"C", 6, 0),
    ("DSVIAL", b"C", 50, 0),
    ("DSVIAL_25", b"C", 25, 0),
    ("DSVIAL_NOR", b"C", 50, 0),
    ("CDVIAL_INE", b"C", 5, 0),
    ("TIPOLOGIA", b"N", 5, 0),
    ("GEOMETRY1_", b"F", 19, 11),
)


def _bbox(parts: tuple[Line, ...]) -> tuple[float, float, float, float]:
    xs = [x for part in parts for x, _ in part]
    ys = [y for part in parts for _, y in part]
    return (min(xs), min(ys), max(xs), max(ys))


def _shape_content(record: Record) -> bytes:
    if record.shape_type == 0:
        return struct.pack("<i", 0)
    points = [point for part in record.parts for point in part]
    starts: list[int] = []
    position = 0
    for part in record.parts:
        starts.append(position)
        position += len(part)
    return (
        struct.pack("<i", record.shape_type)
        + struct.pack("<4d", *_bbox(record.parts))
        + struct.pack("<ii", len(record.parts), len(points))
        + struct.pack(f"<{len(starts)}i", *starts)
        + b"".join(struct.pack("<2d", x, y) for x, y in points)
    )


def _shp_and_shx(records: tuple[Record, ...], header_shape_type: int) -> tuple[bytes, bytes]:
    body = b""
    index = b""
    offset = 100
    for number, record in enumerate(records, start=1):
        content = _shape_content(record)
        body += struct.pack(">ii", number, len(content) // 2) + content
        index += struct.pack(">ii", offset // 2, len(content) // 2)
        offset += 8 + len(content)
    all_parts = tuple(part for r in records for part in r.parts) or ((COLMENAR, COLMENAR),)
    bbox = _bbox(all_parts)

    def header(length_bytes: int) -> bytes:
        return (
            struct.pack(">i", 9994)
            + b"\x00" * 20
            + struct.pack(">i", length_bytes // 2)
            + struct.pack("<ii", 1000, header_shape_type)
            + struct.pack("<4d", *bbox)
            + b"\x00" * 32
        )

    return header(100 + len(body)) + body, header(100 + len(index)) + index


def _pad(value: bytes, length: int, numeric: bool = False) -> bytes:
    if len(value) > length:
        raise ValueError("valor más largo que el campo")
    return value.rjust(length) if numeric else value.ljust(length)


def _dbf(records: tuple[Record, ...], extra_records: int) -> bytes:
    record_length = 1 + sum(length for _, _, length, _ in FIELDS)
    header_length = 32 + 32 * len(FIELDS) + 1
    rows = list(records) + [records[-1]] * extra_records
    header = struct.pack(
        "<BBBBIHH20x", 3, 125, 12, 5, len(rows), header_length, record_length
    )
    header = header[:29] + b"\x02" + header[30:]  # LDID 0x02: página de códigos 850
    descriptors = b""
    for name, kind, length, decimals in FIELDS:
        descriptors += (
            name.encode("ascii").ljust(11, b"\x00")
            + kind
            + b"\x00" * 4
            + bytes([length, decimals])
            + b"\x00" * 14
        )
    body = b""
    for number, record in enumerate(rows, start=1):
        length_m = sum(
            ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
            for part in record.parts
            for (x1, y1), (x2, y2) in zip(part, part[1:], strict=False)
        )
        values = {
            "CDID": str(number).encode(),
            "CDMUNICIPI": record.municipio,
            "CDVIAL": record.cdvial,
            "CDTVIA": record.cdtvia,
            "DSPART": DECOY_PART,
            "DSVIAL": record.dsvial,
            "DSVIAL_25": record.dsvial[:25],
            "DSVIAL_NOR": DECOY_NOR,
            "CDVIAL_INE": DECOY_INE,
            "TIPOLOGIA": b"0",
            "GEOMETRY1_": f"{length_m:.11f}".encode()[:19],
        }
        body += b"*" if record.deleted else b" "
        for name, kind, length, _ in FIELDS:
            body += _pad(values[name], length, numeric=kind in (b"N", b"F"))
    return header + descriptors + b"\x0d" + body + b"\x1a"


def build_zip(
    records: tuple[Record, ...] = RECORDS,
    *,
    prj: bytes | None = REAL_PRJ,
    drop: tuple[str, ...] = (),
    header_shape_type: int = 3,
    extra_dbf_records: int = 0,
) -> bytes:
    """ZIP sintético. `drop` quita miembros por extensión (`"shp"`, `"dbf"`); `prj=None` no
    incluye `.prj`; `extra_dbf_records` añade registros al DBF que no están en el SHP."""
    shp, shx = _shp_and_shx(records, header_shape_type)
    members = {
        "GDIE_G_CALLES.shp": shp,
        "GDIE_G_CALLES.shx": shx,
        "gdie_g_calles.dbf": _dbf(records, extra_dbf_records),
    }
    if prj is not None:
        members["GDIE_G_CALLES.prj"] = prj
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            if name.rsplit(".", 1)[-1].lower() in drop:
                continue
            info = zipfile.ZipInfo(name, date_time=(2025, 12, 4, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    return buffer.getvalue()


def with_record(index: int, **changes: object) -> tuple[Record, ...]:
    """Copia de `RECORDS` con el registro `index` cambiado."""
    records = list(RECORDS)
    records[index] = replace(records[index], **changes)  # type: ignore[arg-type]
    return tuple(records)


if __name__ == "__main__":
    (DIRECTORY / "callejero_sintetico.zip").write_bytes(build_zip())
