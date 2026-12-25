"""Pruebas de `split_zip` (historia #981): directorio central del último volumen, sin extraer."""

from pathlib import Path

from parcel_intel.adapters.catastro.shapefile.split_zip import (
    ZipMemberKey,
    central_directory,
    last_volume_members,
    members_of,
    volume_count,
)
from tests.raw_source_support import write_split, zip_bytes

MEMBERS = {"a/uno.dbf": b"1" * 50, "b.txt": b"hola"}


def test_directorio_del_ultimo_volumen_igual_al_del_zip_unido(tmp_path: Path) -> None:
    _, last = write_split(tmp_path, "juego", MEMBERS)
    joined = tmp_path / "unido.zip"
    joined.write_bytes(zip_bytes(MEMBERS))
    result = last_volume_members(last)
    assert result is not None
    members, volumes = result
    assert volumes == 2
    assert frozenset(members) == frozenset(members_of(joined) or ())
    assert ZipMemberKey("b.txt", members_of(joined)[1].crc, 4) in members  # type: ignore[index]


def test_zip_normal_y_basura(tmp_path: Path) -> None:
    whole = zip_bytes(MEMBERS)
    assert central_directory(whole) is not None
    assert central_directory(b"no es un zip") is None
    assert volume_count(b"") is None
    assert members_of(tmp_path / "no_existe.zip") is None


def test_directorio_en_otro_disco_es_opaco(tmp_path: Path) -> None:
    _, last = write_split(tmp_path, "juego", MEMBERS)
    data = bytearray(last.read_bytes())
    data[-22 + 6 : -22 + 8] = (0).to_bytes(2, "little")  # el directorio dice estar en el disco 0
    assert central_directory(bytes(data)) is None
