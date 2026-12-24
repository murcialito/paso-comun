"""Ayudantes de las pruebas de #981: lotes sintéticos de descarga manual (sin titularidad ni
referencias reales) y ZIP partidos en volúmenes."""

import io
import json
import struct
import zipfile
from pathlib import Path

PARCELA_FIELDS = ["NINTERNO", "MAPA", "DELEGACIO", "MUNICIPIO", "MASA", "PARCELA", "AREA"]
PROVENANCE = {"url": "https://example.test/descarga", "fecha_descarga": "2026-08-14"}


def dbf_bytes(fields: list[str]) -> bytes:
    """DBF sin registros con campos de texto de 10 caracteres."""
    header_length = 32 + 32 * len(fields) + 1
    record_length = 1 + 10 * len(fields)
    head = bytearray(32)
    head[0] = 3
    struct.pack_into("<IHH", head, 4, 0, header_length, record_length)
    descriptors = b"".join(
        name.encode("latin-1").ljust(11, b"\x00") + b"C" + b"\x00" * 4 + bytes([10]) + b"\x00" * 15
        for name in fields
    )
    return bytes(head) + descriptors + b"\r"


def zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        for name, data in members.items():
            archive.writestr(zipfile.ZipInfo(name, (2026, 8, 14, 0, 0, 0)), data)
    return buffer.getvalue()


def write_split(directory: Path, stem: str, members: dict[str, bytes]) -> tuple[Path, Path]:
    """`<stem>.z01` + `<stem>.zip`: un ZIP normal partido con el EOCD parcheado (disco 1 y
    directorio central en el disco 1)."""
    whole = zip_bytes(members)
    eocd_at = len(whole) - 22
    _, _, _, _, entries, size, offset, _ = struct.unpack_from("<IHHHHIIH", whole, eocd_at)
    last = whole[offset : offset + size] + struct.pack(
        "<IHHHHIIH", 0x06054B50, 1, 1, entries, entries, size, 0, 0
    )
    first = directory / f"{stem}.z01"
    second = directory / f"{stem}.zip"
    first.write_bytes(whole[:offset])
    second.write_bytes(last)
    return first, second


def write_provenance(directory: Path, data: dict[str, str] | None = None) -> None:
    (directory / "procedencia.json").write_text(json.dumps(data or PROVENANCE))


def nested_zip(fields: list[str], layer: str = "PARCELA") -> bytes:
    """ZIP que lleva otro ZIP que lleva `28/<capa>.dbf` (dos niveles)."""
    inner = zip_bytes({f"28/{layer}.dbf": dbf_bytes(fields), f"28/{layer}.shp": b"x"})
    return zip_bytes({"UA/inner.zip": inner})


def fit_lot(raw: Path, lot: str = "lote_a") -> Path:
    """Lote apto: un ZIP de dos niveles con las 2 tablas, su procedencia y un `.prj`."""
    directory = raw / "catastro_shapefile" / lot
    directory.mkdir(parents=True)
    (directory / "outer.zip").write_bytes(nested_zip(PARCELA_FIELDS))
    (directory / "capa.prj").write_text("PROJCS[x]")
    write_provenance(directory)
    return directory
