"""Genera `recintos_sintetico.zip`, el ZIP SIGPAC SINTÉTICO de la historia #239.

Solo stdlib y reproducible byte a byte (miembros sin comprimir, `ZipInfo` con fecha fija).
El DBF usa los 20 descriptores reales de `recinto_dbf_cabecera.bin` (historia #216) más un
campo señuelo `TITULAR` (C 40) con un valor inventado; `DN_PK`, `POLIGONO` y `PARCELA` llevan
valores sintéticos (≥ 9000). Ninguna geometría ni ningún valor es real.

Registros, cerca de (-3,5; 40,1), en grados ETRS89 (x = longitud, y = latitud):
  1. cuadrado `TA` (vértice de referencia de CA2: -3,5; 40,1);
  2. dos partes separadas `OV` (CA10);
  3. exterior con hueco `PR` y 4. isla `CA` que llena ese hueco (CA10);
  5. pajarita autointersecante `VI` → reparado (CA7);
  6. forma nula → `geometria_vacia`;
  7. puntos alineados, ida y vuelta (sin área) → `geometria_invalida_no_reparable`;
  8. `USO_SIGPAC` en blanco → "";
  9. uso `ZZ` → desconocido;
  10. registro con marca de borrado → `registro_borrado`;
  11. exterior en sentido antihorario (sin anillo horario) → exterior y reparado.

Uso: `uv run python tests/fixtures/sigpac/generar_zip_sintetico.py` (reescribe el ZIP).
Un test regenera en memoria y compara con el versionado.
"""

import io
import struct
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

DIRECTORY = Path(__file__).parent
ZIP_PATH = DIRECTORY / "recintos_sintetico.zip"
DBF_HEADER = (DIRECTORY / "recinto_dbf_cabecera.bin").read_bytes()

PRJ_ETRS89 = (DIRECTORY / "recinto.prj").read_text(encoding="latin-1")
PRJ_UTM = (
    'PROJCS["ETRS_1989_UTM_Zone_30N",GEOGCS["GCS_ETRS_1989",DATUM["D_ETRS_1989",'
    'SPHEROID["GRS_1980",6378137.0,298.257222101]],PRIMEM["Greenwich",0.0],'
    'UNIT["Degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
    'PARAMETER["False_Easting",500000.0],PARAMETER["False_Northing",0.0],'
    'PARAMETER["Central_Meridian",-3.0],PARAMETER["Scale_Factor",0.9996],'
    'PARAMETER["Latitude_Of_Origin",0.0],UNIT["Meter",1.0]]'
)
PRJ_WGS84 = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
    'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]'
)

DECOY_FIELD = "TITULAR"
DECOY_VALUE = "SENUELO TITULAR INVENTADO 239"
"""Señuelo de titularidad: ni el nombre ni el valor pueden aparecer en nada escrito (CA1)."""

Ring = tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class SyntheticRecord:
    rings: tuple[Ring, ...] | None  # None = forma nula
    use: str
    deleted: bool = False


def square(lon: float, lat: float, side: float = 0.001, clockwise: bool = True) -> Ring:
    """Cuadrado cerrado con esquina inferior izquierda en (lon, lat)."""
    a, b, c, d = (lon, lat), (lon, lat + side), (lon + side, lat + side), (lon + side, lat)
    ring = (a, b, c, d, a)  # horario en (x = lon, y = lat)
    return ring if clockwise else tuple(reversed(ring))


HOLE = square(-3.491, 40.101, clockwise=False)
ISLAND = square(-3.491, 40.101)

RECORDS: tuple[SyntheticRecord, ...] = (
    SyntheticRecord((square(-3.5, 40.1),), "TA"),
    SyntheticRecord((square(-3.497, 40.1), square(-3.495, 40.1)), "OV"),
    SyntheticRecord((square(-3.492, 40.1, side=0.003), HOLE), "PR"),
    SyntheticRecord((ISLAND,), "CA"),
    SyntheticRecord(
        (((-3.486, 40.1), (-3.485, 40.101), (-3.485, 40.1), (-3.486, 40.101), (-3.486, 40.1)),),
        "VI",
    ),
    SyntheticRecord(None, "TA"),
    # Ida y vuelta sobre la misma recta: sigue sin área tras cualquier proyección (un anillo
    # de puntos alineados sobre un paralelo deja de serlo en UTM y sale un triángulo finísimo).
    SyntheticRecord(
        (((-3.48, 40.1), (-3.479, 40.1), (-3.478, 40.1), (-3.479, 40.1), (-3.48, 40.1)),), "PR"
    ),
    SyntheticRecord((square(-3.476, 40.1),), "  "),
    SyntheticRecord((square(-3.473, 40.1),), "ZZ"),
    SyntheticRecord((square(-3.47, 40.1),), "TA", deleted=True),
    SyntheticRecord((square(-3.467, 40.1, clockwise=False),), "FO"),
)


# Valores sintéticos de los identificadores SIGPAC (≥ 9000, únicos): CA1 los busca en lo escrito.
def dn_pk(index: int) -> str:
    return f"98765432100{index:04d}77"


def poligono(index: int) -> str:
    return f"9{index:02d}913"


def parcela(index: int) -> str:
    return f"975310{index:03d}91"


def _shp(records: Sequence[SyntheticRecord]) -> bytes:
    body = io.BytesIO()
    for number, record in enumerate(records, start=1):
        if record.rings is None:
            content = struct.pack("<i", 0)
        else:
            points = [p for ring in record.rings for p in ring]
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            starts, total = [], 0
            for ring in record.rings:
                starts.append(total)
                total += len(ring)
            content = struct.pack(
                f"<i4dii{len(starts)}i{2 * len(points)}d",
                5,
                min(xs),
                min(ys),
                max(xs),
                max(ys),
                len(record.rings),
                len(points),
                *starts,
                *(c for p in points for c in p),
            )
        body.write(struct.pack(">ii", number, len(content) // 2))
        body.write(content)
    data = body.getvalue()
    header = struct.pack(">7i", 9994, 0, 0, 0, 0, 0, (100 + len(data)) // 2)
    header += struct.pack("<2i8d", 1000, 5, -3.5, 40.1, -3.466, 40.103, 0, 0, 0, 0)
    return header + data


def _field_values(index: int, record: SyntheticRecord) -> dict[str, str]:
    return {
        "DN_PK": dn_pk(index),
        "DN_OID": dn_pk(index),
        "DN_VERSION": "1",
        "DN_INITIAL": "20230101",
        "DN_ENDDATE": "",
        "SUPERFICIE": "1000.00000",
        "PROVINCIA": "28",
        "MUNICIPIO": "999",
        "AGREGADO": "0",
        "ZONA": "0",
        "POLIGONO": poligono(index),
        "PARCELA": parcela(index),
        "RECINTO": str(index),
        "CSP 2023": "0",
        "PENDIENTE": "0",
        "ALTITUD": "700",
        "COEF_REGAD": "0",
        "USO_SIGPAC": record.use,
        "INCIDENCIA": "",
        "REGION": "1",
        DECOY_FIELD: DECOY_VALUE,
    }


def _descriptors() -> list[tuple[bytes, str, int, str]]:
    found = []
    position = 32
    while DBF_HEADER[position] != 0x0D:
        raw = DBF_HEADER[position : position + 32]
        name = raw[:11].split(b"\x00", 1)[0].decode("latin-1")
        found.append((raw, chr(raw[11]), raw[16], name))
        position += 32
    decoy = DECOY_FIELD.encode("latin-1").ljust(11, b"\x00") + b"C" + bytes(4) + bytes([40, 0])
    found.append((decoy.ljust(32, b"\x00"), "C", 40, DECOY_FIELD))
    return found


def _dbf(records: Sequence[SyntheticRecord]) -> bytes:
    descriptors = _descriptors()
    header_length = 32 + 32 * len(descriptors) + 1
    record_length = 1 + sum(length for _, _, length, _ in descriptors)
    header = bytearray(DBF_HEADER[:32])
    struct.pack_into("<IHH", header, 4, len(records), header_length, record_length)
    out = bytearray(header)
    for raw, _, _, _ in descriptors:
        out += raw
    out += b"\x0d"
    for index, record in enumerate(records, start=1):
        values = _field_values(index, record)
        out += b"*" if record.deleted else b" "
        for _, kind, length, name in descriptors:
            value = values[name]
            text = value.rjust(length) if kind == "N" else value.ljust(length)
            out += text.encode("latin-1")[:length]
    out += b"\x1a"
    return bytes(out)


def build_zip(
    records: Sequence[SyntheticRecord] = RECORDS,
    *,
    prj: str = PRJ_ETRS89,
    omit: frozenset[str] = frozenset(),
    dbf_drop_last: int = 0,
) -> bytes:
    """ZIP SIGPAC sintético. Variantes de error: `prj` distinto, `omit` de un miembro
    («RECINTO.prj»…), o `dbf_drop_last` registros menos en el DBF que en el SHP."""
    dbf_records = list(records)[: len(records) - dbf_drop_last]
    members = {
        "RECINTO.shp": _shp(records),
        "RECINTO.dbf": _dbf(dbf_records),
        "RECINTO.prj": prj.encode("latin-1"),
        "LEEME_sintetico.txt": "Fixture sintética de la historia #239.\n".encode(),
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in sorted(members):
            if name in omit:
                continue
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            archive.writestr(info, members[name])
    return buffer.getvalue()


def main() -> None:
    ZIP_PATH.write_bytes(build_zip())


if __name__ == "__main__":
    main()
