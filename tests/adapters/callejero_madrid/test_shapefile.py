import io
import zipfile

import pytest
from shapely.geometry import LineString, Polygon

from parcel_intel.adapters.callejero_madrid.shapefile import (
    check_callejero_zip,
    check_prj,
    read_callejero_zip,
)
from parcel_intel.ports.errors import StreetDirectoryFormatError
from tests.fixtures.callejero_madrid import generar_zip_sintetico as gen
from tests.municipal_layer_fixtures import municipal_boundaries

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")


def test_prj_real_es_utm30_etrs89() -> None:
    check_prj(gen.REAL_PRJ.decode("latin-1"))
    with pytest.raises(StreetDirectoryFormatError, match="UTM"):
        check_prj(gen.GEOGRAPHIC_PRJ.decode("latin-1"))
    with pytest.raises(StreetDirectoryFormatError):
        check_prj(gen.REAL_PRJ.decode("latin-1").replace("-3.0", "-9.0"))


def test_lee_solo_los_municipios_pedidos_en_cp850() -> None:
    raw = read_callejero_zip(gen.build_zip(), ["28043", "28052"])
    assert raw.deleted_records == 1
    ids = [s.cdvial for s in raw.streets]
    assert "04300009" not in ids  # borrado
    assert "17000001" not in ids and "07900001" not in ids
    by_id = {s.cdvial: s for s in raw.streets}
    assert by_id["04300004"].type_code == "Cñada"
    assert by_id["04300004"].name == "de Chinchón"
    assert by_id["05200001"].ine_code == "28052"
    assert len(by_id["04300001"].parts) == 2


def test_sin_prj_se_lee() -> None:
    raw = read_callejero_zip(gen.build_zip(prj=None), ["28043"])
    assert raw.streets


def test_registros_fuera_de_la_comunidad_fallan() -> None:
    far = gen.with_record(13, parts=(((100.0, 100.0), (200.0, 100.0)),))
    with pytest.raises(StreetDirectoryFormatError, match="fuera de la Comunidad"):
        read_callejero_zip(gen.build_zip(far), ["28043"])


def test_cdmunicipi_sin_forma_falla_sin_repetir_el_valor() -> None:
    bad = gen.with_record(13, municipio=b"7X9")
    with pytest.raises(StreetDirectoryFormatError) as error:
        read_callejero_zip(gen.build_zip(bad), ["28043"])
    assert "7X9" not in str(error.value)


def test_cdvial_mal_formado_de_un_municipio_no_pedido_no_importa() -> None:
    other = gen.with_record(13, cdvial=b"079-0001")
    assert read_callejero_zip(gen.build_zip(other), ["28043"]).streets


def test_check_callejero_zip() -> None:
    check_callejero_zip(gen.build_zip())
    with pytest.raises(StreetDirectoryFormatError, match="no es un ZIP"):
        check_callejero_zip(b"<html/>")
    with pytest.raises(StreetDirectoryFormatError, match="GDIE_G_CALLES.DBF"):
        check_callejero_zip(gen.build_zip(drop=("dbf",)))


def test_dos_shp_en_el_zip_falla() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(gen.build_zip())) as source:
        with zipfile.ZipFile(buffer, "w") as target:
            for info in source.infolist():
                target.writestr(info, source.read(info))
            target.writestr("otra/gdie_g_calles.shp", source.read("GDIE_G_CALLES.shp"))
    with pytest.raises(StreetDirectoryFormatError, match=r"\(2\)"):
        check_callejero_zip(buffer.getvalue())


def test_puntos_del_generador_dentro_de_sus_terminos() -> None:
    """Los puntos interiores del generador caen dentro de los límites reales del IGN."""
    polygons = {b.ine_code: Polygon(b.geometry.rings[0]) for b in municipal_boundaries()}
    for ine, point in (
        ("28043", gen.COLMENAR),
        ("28013", gen.ARANJUEZ),
        ("28052", gen.CHINCHON),
        ("28170", gen.VILLACONEJOS),
    ):
        assert polygons[ine].contains(LineString([point, (point[0] + 1, point[1])]))
    inside = [r for r in gen.RECORDS if r.municipio == b"043" and r.cdvial != b"043A0003"]
    for record in inside[:2] + inside[3:8]:
        assert polygons["28043"].covers(LineString(record.parts[0])), record.cdvial
