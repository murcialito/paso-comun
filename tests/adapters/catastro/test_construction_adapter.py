"""`CatastroConstructionAdapter` sobre fixtures sintéticas de `generate_catastro`, sin red
(historia #414)."""

from datetime import date
from pathlib import Path

import pytest
import requests

from parcel_intel.adapters.catastro.client import WFS_BUILDING_URL
from parcel_intel.adapters.catastro.construction_adapter import CatastroConstructionAdapter
from parcel_intel.adapters.catastro.parsing import parse_wfs_construction_collection
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import (
    AreaQueryLimitExceededError,
    CadastralServiceError,
    TruncatedAreaQueryError,
)
from tests.adapters.catastro.helpers import FIXTURES_DIR
from tests.fixtures import generate_catastro

BBOX = generate_catastro.ZONA_TILE_A


def _xml(name: str) -> bytes:
    return (FIXTURES_DIR / name).read_bytes()


class _Http:
    def __init__(self, building: bytes, other: bytes, parts: bytes | None = None) -> None:
        self._by_type = {
            "bu:Building": building,
            "bu:OtherConstruction": other,
            "bu:BuildingPart": _xml("wfsBU_zona_vacia.xml") if parts is None else parts,
        }
        self.calls: list[tuple[str, str]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, params["typenames"]))
        return self._by_type[params["typenames"]]


def _adapter(tmp_path: Path, http: _Http) -> CatastroConstructionAdapter:
    fetcher = CachedRawFetcher(http, tmp_path, lambda: date(2026, 11, 30), sleep=lambda _s: None)
    return CatastroConstructionAdapter(fetcher)


def _ok_http() -> _Http:
    return _Http(
        _xml("wfsBU_zona_edificios_tesela_a.xml"),
        _xml("wfsBU_zona_otras_tesela_a.xml"),
        _xml("wfsBU_zona_partes_tesela_a.xml"),
    )


def test_pide_edificios_y_otras_construcciones_y_las_clasifica(tmp_path: Path) -> None:
    http = _ok_http()
    result = _adapter(tmp_path, http).get_constructions_in_bbox(BBOX)
    assert http.calls == [
        (WFS_BUILDING_URL, "bu:Building"),
        (WFS_BUILDING_URL, "bu:OtherConstruction"),
        (WFS_BUILDING_URL, "bu:BuildingPart"),
    ]
    # De las tres partes, la de solo sótano (P2) no cuenta.
    assert [f.kind for f in result.footprints] == (
        ["edificio"] * 3 + ["otra_construccion"] * 2 + ["parte_edificio"] * 2
    )
    # El edificio de dos cuerpos conserva los dos anillos (lección 0001).
    assert [len(f.geometry.rings) for f in result.footprints] == [1, 1, 2, 1, 1, 1, 1]
    assert all(f.geometry.srid == 25830 for f in result.footprints)
    assert [p.source for p in result.provenance] == [
        "catastro_wfs_bu_edificios",
        "catastro_wfs_bu_otras_construcciones",
        "catastro_wfs_bu_partes_edificio",
    ]
    for provenance in result.provenance:
        assert provenance.url.startswith(WFS_BUILDING_URL + "?")
        assert provenance.retrieved_at == date(2026, 11, 30)
        assert provenance.redistribution is Redistribution.INTERNAL_ONLY
        assert provenance.license is not None and "INSPIRE" in provenance.license


def test_tesela_vacia_trae_procedencia(tmp_path: Path) -> None:
    empty = _xml("wfsBU_zona_vacia.xml")
    result = _adapter(tmp_path, _Http(empty, empty)).get_constructions_in_bbox(BBOX)
    assert result.footprints == ()
    assert len(result.provenance) == 3


def test_el_parser_solo_lee_los_anillos(tmp_path: Path) -> None:
    """Lista blanca (lección de #220): ni `gml:id`, ni referencia, ni atributos."""
    raw = parse_wfs_construction_collection(_xml("wfsBU_zona_con_contadores.xml"), "Building")
    assert raw["number_matched"] == raw["number_returned"] == 3
    assert all(set(item) == {"rings", "floors_above_ground"} for item in raw["constructions"])
    # Las plantas solo se leen en las partes de edificio.
    assert all(item["floors_above_ground"] is None for item in raw["constructions"])
    parts = parse_wfs_construction_collection(
        _xml("wfsBU_zona_partes_tesela_a.xml"), "BuildingPart"
    )
    assert [item["floors_above_ground"] for item in parts["constructions"]] == [2, 0, None]
    result = _adapter(tmp_path, _ok_http()).get_constructions_in_bbox(BBOX)
    text = repr(result)
    for sentinel in (
        generate_catastro.ZONA_CENTINELA,
        generate_catastro.ZONA_E1.reference,
        "ES.SDGC",
    ):
        assert sentinel not in text


def test_busca_por_nombre_local_no_por_prefijo() -> None:
    xml = _xml("wfsBU_zona_edificios_tesela_a.xml").replace(b"bu-ext2d:Building", b"bu:Building")
    xml = xml.replace(b"xmlns:bu-base=", b'xmlns:bu="urn:x:bu" xmlns:bu-base=')
    assert len(parse_wfs_construction_collection(xml, "Building")["constructions"]) == 3
    assert parse_wfs_construction_collection(xml, "OtherConstruction")["constructions"] == []


def test_limite_de_area_es_su_error(tmp_path: Path) -> None:
    limit = _xml("wfsBU_zona_limite.xml")
    with pytest.raises(AreaQueryLimitExceededError):
        _adapter(tmp_path, _Http(limit, limit)).get_constructions_in_bbox(BBOX)


def test_limite_de_area_en_espanol_tambien(tmp_path: Path) -> None:
    limit = _xml("wfsBU_zona_limite.xml").replace(
        b"Area of extension out of limits", "Área fuera de los límites".encode("latin-1")
    )
    with pytest.raises(AreaQueryLimitExceededError):
        _adapter(tmp_path, _Http(limit, limit)).get_constructions_in_bbox(BBOX)


def test_otra_excepcion_es_error_del_servicio(tmp_path: Path) -> None:
    content = (
        b'<ExceptionReport xmlns="http://www.opengis.net/ows/1.1" version="2.0.0">'
        b"<Exception><ExceptionText>otro fallo</ExceptionText></Exception></ExceptionReport>"
    )
    with pytest.raises(CadastralServiceError, match="otro fallo"):
        _adapter(tmp_path, _Http(content, content)).get_constructions_in_bbox(BBOX)


def test_respuesta_truncada_no_se_devuelve_ni_se_cachea(tmp_path: Path) -> None:
    http = _Http(_xml("wfsBU_zona_truncada.xml"), _xml("wfsBU_zona_vacia.xml"))
    with pytest.raises(TruncatedAreaQueryError):
        _adapter(tmp_path, http).get_constructions_in_bbox(BBOX)
    assert not list(tmp_path.rglob("*.json"))


def test_una_capa_que_falla_tumba_la_tesela(tmp_path: Path) -> None:
    """Si falla la segunda consulta, la tesela entera es un error (nunca media tesela)."""
    http = _Http(_xml("wfsBU_zona_edificios_tesela_a.xml"), _xml("wfsBU_zona_truncada.xml"))
    with pytest.raises(TruncatedAreaQueryError):
        _adapter(tmp_path, http).get_constructions_in_bbox(BBOX)


def test_respuesta_sin_contadores_se_da_por_completa(tmp_path: Path) -> None:
    """`wfsBU.aspx` no trae `numberMatched`/`numberReturned` (2026-11-30): una respuesta
    válida sin ellos se acepta y se cachea (decisión del fundador en la PR de #414)."""
    raw = parse_wfs_construction_collection(_xml("wfsBU_zona_edificios_tesela_a.xml"), "Building")
    assert (raw["number_matched"], raw["number_returned"]) == (None, None)
    result = _adapter(tmp_path, _ok_http()).get_constructions_in_bbox(BBOX)
    assert len(result.footprints) == 7
    assert len(list(tmp_path.rglob("*.json"))) == 3


def test_con_contadores_completos_tambien_vale(tmp_path: Path) -> None:
    http = _Http(_xml("wfsBU_zona_con_contadores.xml"), _xml("wfsBU_zona_vacia.xml"))
    result = _adapter(tmp_path, http).get_constructions_in_bbox(BBOX)
    assert [f.kind for f in result.footprints] == ["edificio"] * 3


def test_parte_de_solo_sotano_no_cuenta_y_con_plantas_si(tmp_path: Path) -> None:
    """Solo cuentan las `bu:BuildingPart` con plantas sobre rasante (decisión del fundador,
    2026-11-30); una sin el dato cuenta (sesgo hacia `si`)."""
    empty = _xml("wfsBU_zona_vacia.xml")
    http = _Http(empty, empty, _xml("wfsBU_zona_partes_tesela_a.xml"))
    result = _adapter(tmp_path, http).get_constructions_in_bbox(BBOX)
    bboxes = [f.geometry.rings[0] for f in result.footprints]
    assert [f.kind for f in result.footprints] == ["parte_edificio"] * 2
    xs = sorted({x for ring in bboxes for x, _y in ring})
    # P1 (450420–450530) y P3 (450440–450460); P2 (450600–450720), de solo sótano, fuera.
    assert min(xs) == 450420.0 and max(xs) == 450530.0


def test_un_http_error_de_una_tesela_es_cadastral_service_error_y_no_se_cachea(
    tmp_path: Path,
) -> None:
    class _Http500(_Http):
        def __call__(self, url: str, params: dict[str, str]) -> bytes:
            response = requests.Response()
            response.status_code = 500
            response.url = url
            response.raise_for_status()
            raise AssertionError("inalcanzable")

    http = _Http500(b"", b"")
    with pytest.raises(CadastralServiceError, match="HTTPError"):
        _adapter(tmp_path, http).get_constructions_in_bbox(BBOX)
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]
