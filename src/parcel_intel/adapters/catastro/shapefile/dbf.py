"""Lector dBase III con lista blanca (historia #299, ADR 0072).

De la cabecera se leen el número de registros, las longitudes y el byte de idioma; de los
descriptores, solo nombre, tipo y longitud de cada campo. De cada registro, `iter_dbf_fields`
devuelve la marca de borrado y los bytes de los campos pedidos: ningún otro campo se decodifica
ni se copia (lección de #220). Los mensajes de error nombran la capa, el campo y la posición,
nunca un valor.
"""

import struct
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from parcel_intel.ports.errors import ShapefileFormatError

_TERMINATOR = 0x0D
_DELETED = 0x2A  # «*»


@dataclass(frozen=True)
class DbfField:
    name: str  # en mayúsculas y sin tildes (`VÍA` → `VIA`)
    type: str
    length: int
    offset: int  # dentro del registro (el byte 0 es la marca de borrado)


@dataclass(frozen=True)
class DbfHeader:
    records: int
    header_length: int
    record_length: int
    language_driver: int
    fields: tuple[DbfField, ...]

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields)


def normalize_field_name(raw: str) -> str:
    decomposed = unicodedata.normalize("NFKD", raw)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).strip().upper()


def read_dbf_header(data: bytes, label: str) -> DbfHeader:
    """Cabecera y descriptores. `label` es la ruta y capa que nombran los mensajes."""
    if len(data) < 32:
        raise ShapefileFormatError(f"{label}: DBF corrupto (sin cabecera)")
    records, header_length, record_length = struct.unpack_from("<IHH", data, 4)
    language_driver = data[29]
    fields: list[DbfField] = []
    offset = 1
    position = 32
    while True:
        if position >= len(data) or position >= header_length:
            raise ShapefileFormatError(f"{label}: DBF corrupto (descriptores sin terminar)")
        if data[position] == _TERMINATOR:
            break
        descriptor = data[position : position + 32]
        if len(descriptor) < 32:
            raise ShapefileFormatError(f"{label}: DBF corrupto (descriptores sin terminar)")
        raw_name = descriptor[:11].split(b"\x00", 1)[0].decode("latin-1")
        length = descriptor[16]
        fields.append(
            DbfField(
                name=normalize_field_name(raw_name),
                type=chr(descriptor[11]),
                length=length,
                offset=offset,
            )
        )
        offset += length
        position += 32
    if offset != record_length:
        raise ShapefileFormatError(f"{label}: DBF corrupto (longitud de registro incoherente)")
    if header_length + records * record_length > len(data):
        raise ShapefileFormatError(f"{label}: DBF corrupto (truncado)")
    return DbfHeader(records, header_length, record_length, language_driver, tuple(fields))


def iter_dbf_fields(
    data: bytes, header: DbfHeader, fields: tuple[str, ...], label: str
) -> Iterator[tuple[bool, dict[str, bytes]]]:
    """`(borrado, {campo: bytes})` por registro, en orden de fichero, solo con `fields`.
    Un campo pedido que no existe → `ShapefileFormatError` con el nombre del campo."""
    by_name = {f.name: f for f in header.fields}
    wanted: list[DbfField] = []
    for name in fields:
        if name not in by_name:
            raise ShapefileFormatError(f"{label}: falta el campo {name}")
        wanted.append(by_name[name])
    for index in range(header.records):
        start = header.header_length + index * header.record_length
        deleted = data[start] == _DELETED
        yield (
            deleted,
            {f.name: data[start + f.offset : start + f.offset + f.length] for f in wanted},
        )
