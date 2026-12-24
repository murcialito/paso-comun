import json
from datetime import date
from pathlib import Path

import pytest
import requests

from parcel_intel.adapters.pnoa import provisionales as prov
from parcel_intel.adapters.raw_cache.cache import CachedRawFetcher
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from tests.adapters.pnoa.helpers import PROVISIONALES_FIXTURES as FX
from tests.adapters.pnoa.helpers import ProvisionalesFakeHttpGet

BLANK = (FX / "getmap_vacio_667b.jpg").read_bytes()
REAL = (FX / "getmap_con_imagen_dana_torrent.jpg").read_bytes()
TODAY = date(2026, 12, 24)


def boundary(ine: str = "28043", name: str = "Colmenar de Oreja") -> MunicipalBoundary:
    ring = (
        (440000.0, 4430000.0),
        (450000.0, 4430000.0),
        (450000.0, 4440000.0),
        (440000.0, 4440000.0),
        (440000.0, 4430000.0),
    )
    return MunicipalBoundary(
        ine_code=ine,
        name=name,
        geometry=Geometry(rings=(ring,), srid=25830),
        provenance=Provenance(source="ign", url="u", retrieved_at=TODAY, license=None),
    )


def fetcher(http: ProvisionalesFakeHttpGet, tmp_path: Path) -> CachedRawFetcher:
    return CachedRawFetcher(http, tmp_path, lambda: TODAY, sleep=lambda _s: None)


def all_blank() -> dict[str, bytes]:
    return {layer: BLANK for layer in prov.LAYERS}


def test_blank_fixture_is_blank_and_real_is_not() -> None:
    assert prov.is_blank(BLANK)
    assert not prov.is_blank(REAL)


def test_sample_windows_cover_the_bbox_with_fixed_cap() -> None:
    windows = prov.sample_windows(boundary())
    assert len(windows) == prov.MAX_REQUESTS_PER_MUNICIPALITY_LAYER == 9
    xs = sorted({round((b[0] + b[2]) / 2) for _, b in windows})
    assert xs[0] < 442000 and xs[-1] > 448000
    assert len({cell for cell, _ in windows}) == 9


def test_sin_cobertura_when_everything_is_blank(tmp_path: Path) -> None:
    http = ProvisionalesFakeHttpGet(all_blank())
    result = prov.probe_municipality(boundary(), fetcher(http, tmp_path))
    assert result.estado == prov.SIN_COBERTURA
    assert result.ventanas_muestreadas == 18
    assert len(http.calls) == 18


def test_con_cobertura_reports_layer_windows_and_date(tmp_path: Path) -> None:
    http = ProvisionalesFakeHttpGet(
        {"OrtoimagenExpedita": BLANK, "OrtoimagenRapida": REAL},
        feature_info=(FX / "getfeatureinfo_sintetico_con_fecha.xml").read_bytes(),
    )
    result = prov.probe_municipality(boundary(), fetcher(http, tmp_path))
    assert result.estado == prov.CON_COBERTURA
    assert result.capa == "OrtoimagenRapida"
    assert len(result.ventanas_con_imagen["OrtoimagenRapida"]) == 9
    assert "OrtoimagenExpedita" not in result.ventanas_con_imagen
    assert result.fecha == "2026-09-14"


def test_fecha_is_null_when_feature_info_is_empty(tmp_path: Path) -> None:
    http = ProvisionalesFakeHttpGet(
        {"OrtoimagenExpedita": REAL, "OrtoimagenRapida": BLANK},
        feature_info=(FX / "getfeatureinfo_vacio.xml").read_bytes(),
    )
    result = prov.probe_municipality(boundary(), fetcher(http, tmp_path))
    assert result.estado == prov.CON_COBERTURA
    assert result.fecha is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (b"<a><fecha_vuelo>2026-03-02</fecha_vuelo></a>", "2026-03-02"),
        (b'<Attribute name="Fecha" value="05/04/2026"/>', "2026-04-05"),
        (b"<a><fecha>no es fecha</fecha></a>", None),
        (b"<a><fecha>2026-13-45</fecha></a>", None),
        (b"", None),
    ],
)
def test_parse_flight_date(text: bytes, expected: str | None) -> None:
    assert prov.parse_flight_date(text) == expected


def test_service_exception_is_error_not_blank(tmp_path: Path) -> None:
    exception = (FX / "getmap_service_exception.xml").read_bytes()
    http = ProvisionalesFakeHttpGet({"OrtoimagenExpedita": exception, "OrtoimagenRapida": BLANK})
    result = prov.probe_municipality(boundary(), fetcher(http, tmp_path))
    assert result.estado == prov.ERROR
    assert result.error is not None


def test_http_error_is_error(tmp_path: Path) -> None:
    http = ProvisionalesFakeHttpGet(
        all_blank(), fail_on={"OrtoimagenRapida": requests.HTTPError("503")}
    )
    result = prov.probe_municipality(boundary(), fetcher(http, tmp_path))
    assert result.estado == prov.ERROR
    assert "503" in (result.error or "")


def test_state_json_has_no_coordinates_and_new_coverage(tmp_path: Path) -> None:
    http = ProvisionalesFakeHttpGet({"OrtoimagenExpedita": REAL, "OrtoimagenRapida": BLANK})
    result = prov.probe([boundary()], fetcher(http, tmp_path), TODAY)
    data = json.loads(prov.to_state_json(result))
    item = data["municipios"][0]
    assert item["url_base"] == prov.WMS_PROVISIONALES_URL
    assert item["fecha_comprobacion"] == "2026-12-24"
    assert "bbox" not in prov.to_state_json(result)
    assert prov.new_coverage(result, {}) == result.municipios
    assert prov.new_coverage(result, {"28043": "con_cobertura"}) == ()
    assert prov.new_coverage(result, {"28043": "sin_cobertura"}) == result.municipios
    assert "| 28043 |" in prov.notice_table(result, result.municipios)


def test_read_previous_states_missing_file(tmp_path: Path) -> None:
    assert prov.read_previous_states(tmp_path / "no.json") == {}
