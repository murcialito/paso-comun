import dataclasses
import io
import struct
import zipfile

import pytest

from parcel_intel.adapters.sigpac.shapefile import (
    RawRecord,
    check_prj,
    check_recinto_zip,
    read_recinto_zip,
)
from parcel_intel.ports.errors import SigpacFormatError
from tests.fixtures.sigpac import generar_zip_sintetico as gen


def rezip(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def members_of(content: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_el_zip_versionado_es_el_del_generador() -> None:
    assert (gen.DIRECTORY / "recintos_sintetico.zip").read_bytes() == gen.build_zip()


def test_lee_los_once_registros_con_uso_y_marca_de_borrado() -> None:
    records = read_recinto_zip(gen.build_zip(), "28043")
    assert [r.record_number for r in records] == list(range(1, 12))
    assert [r.use_code for r in records] == [r.use.strip() for r in gen.RECORDS]
    assert [r.deleted for r in records] == [r.deleted for r in gen.RECORDS]
    assert records[5].rings is None
    assert records[1].rings is not None and len(records[1].rings) == 2
    assert records[0].rings == gen.RECORDS[0].rings


def test_el_registro_crudo_solo_tiene_la_lista_blanca() -> None:
    assert {f.name for f in dataclasses.fields(RawRecord)} == {
        "record_number", "deleted", "use_code", "rings",
    }  # fmt: skip


def test_zip_sin_recintos() -> None:
    assert read_recinto_zip(gen.build_zip(records=()), "28043") == ()


def test_miembros_por_nombre_base_sin_distinguir_mayusculas() -> None:
    renamed = {
        f"carpeta/{name.lower()}": data for name, data in members_of(gen.build_zip()).items()
    }
    assert len(read_recinto_zip(rezip(renamed), "28043")) == 11


@pytest.mark.parametrize("missing", ["RECINTO.prj", "RECINTO.shp", "RECINTO.dbf"])
def test_falta_un_miembro(missing: str) -> None:
    content = gen.build_zip(omit=frozenset({missing}))
    with pytest.raises(SigpacFormatError, match=f"exactamente un {missing.upper()}"):
        check_recinto_zip(content, "28043")
    with pytest.raises(SigpacFormatError):
        read_recinto_zip(content, "28043")


def test_miembro_repetido() -> None:
    members = members_of(gen.build_zip())
    members["otra/RECINTO.prj"] = members["RECINTO.prj"]
    with pytest.raises(SigpacFormatError, match=r"exactamente un RECINTO.PRJ \(2\)"):
        read_recinto_zip(rezip(members), "28043")


def test_numero_de_registros_distinto_entre_shp_y_dbf() -> None:
    with pytest.raises(SigpacFormatError, match="11 registros y RECINTO.dbf 10"):
        read_recinto_zip(gen.build_zip(dbf_drop_last=1), "28043")


def test_html_de_error_no_es_zip() -> None:
    with pytest.raises(SigpacFormatError, match="no es un ZIP"):
        check_recinto_zip(b"<html>error</html>", "28043")
    with pytest.raises(SigpacFormatError, match="no es un ZIP"):
        read_recinto_zip(b"<html>error</html>", "28043")


def test_tipo_de_forma_no_admitido() -> None:
    members = members_of(gen.build_zip())
    shp = bytearray(members["RECINTO.shp"])
    struct.pack_into("<i", shp, 32, 15)  # PolygonZ
    members["RECINTO.shp"] = bytes(shp)
    with pytest.raises(SigpacFormatError, match="tipo de forma 15"):
        read_recinto_zip(rezip(members), "28043")


def test_dbf_sin_uso_sigpac() -> None:
    members = members_of(gen.build_zip())
    members["RECINTO.dbf"] = members["RECINTO.dbf"].replace(b"USO_SIGPAC", b"USO_OTRO\x00\x00")
    with pytest.raises(SigpacFormatError, match="no tiene el campo USO_SIGPAC"):
        read_recinto_zip(rezip(members), "28043")


def test_el_error_no_repite_valores_del_dbf() -> None:
    members = members_of(gen.build_zip())
    members["RECINTO.dbf"] = members["RECINTO.dbf"].replace(b"USO_SIGPAC", b"USO_OTRO\x00\x00")
    with pytest.raises(SigpacFormatError) as error:
        read_recinto_zip(rezip(members), "28043")
    assert gen.DECOY_VALUE not in str(error.value) and gen.dn_pk(1) not in str(error.value)


@pytest.mark.parametrize(
    "prj",
    [gen.PRJ_UTM, gen.PRJ_WGS84, "", 'GEOGCS["GCS_ETRS_1989",DATUM["D_ETRS_1989"],UNIT["Grad",1]]'],
)
def test_prj_que_no_es_etrs89_geograficas(prj: str) -> None:
    with pytest.raises(SigpacFormatError, match="EPSG:4258"):
        check_prj(prj, "28043")


def test_prj_real_aceptado() -> None:
    check_prj(gen.PRJ_ETRS89, "28043")
