import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.nomenclator_ign.adapter import MAX_PAGES, NgbeNamedPlaceAdapter
from parcel_intel.adapters.raw_cache import CachedRawFetcher
from parcel_intel.ports.errors import NamedPlaceDownloadError

FIXTURES = Path(__file__).parents[2] / "fixtures" / "nomenclator_ign"
PAGE1 = FIXTURES / "sintetica_pagina1.json"
PAGE2 = FIXTURES / "sintetica_pagina2.json"
PAGE3 = FIXTURES / "sintetica_pagina3_vacia.json"
BBOX = (468800.0, 4438400.0, 470800.0, 4440400.0)
D1 = date(2026, 12, 5)


class PagedHttp:
    """Sirve las tres páginas por `offset`: ninguno, 2 y 4; cualquier otro, la vacía."""

    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append(dict(params))
        offset = params.get("offset")
        return {None: PAGE1, "2": PAGE2}.get(offset, PAGE3).read_bytes()


def test_pagina_hasta_la_vacia_sin_duplicar_y_no_falla_por_number_matched() -> None:
    http = PagedHttp()
    download = NgbeNamedPlaceAdapter(http_get=http, today=lambda: D1).get_named_places_in_bbox(
        BBOX, 25830
    )

    assert [r.identifier for r in download.records] == ["2119007", "9000001", "9000002"]
    assert download.number_matched == 99  # se anota, no se compara con lo devuelto
    assert len(http.calls) == 3  # se para en la vacía aunque apunte un next
    assert all(call["f"] == "json" for call in http.calls)  # el next no lo trae: se añade
    assert download.provenance.source == "ign-ngbe"
    assert download.provenance.redistribution.value == "publicable"
    assert download.provenance.retrieved_at == D1
    assert download.provenance.license and "CC BY 4.0" in download.provenance.license


def test_el_punto_conocido_queda_en_25830_a_menos_de_un_metro() -> None:
    download = NgbeNamedPlaceAdapter(
        http_get=PagedHttp(), today=lambda: D1
    ).get_named_places_in_bbox(BBOX, 25830)
    known = next(r for r in download.records if r.identifier == "2119007")
    assert known.point[0] == pytest.approx(469709.0, abs=1.0)
    assert known.point[1] == pytest.approx(4439348.0, abs=1.0)
    assert (known.class_code, known.class_name) == ("5.5", "Hidrónimo puntual")


def test_el_bbox_va_en_lon_lat_con_margen() -> None:
    http = PagedHttp()
    NgbeNamedPlaceAdapter(http_get=http, today=lambda: D1).get_named_places_in_bbox(BBOX, 25830)
    lon_min, lat_min, lon_max, lat_max = (float(v) for v in http.calls[0]["bbox"].split(","))
    assert -4.0 < lon_min < lon_max < -3.0
    assert 40.0 < lat_min < lat_max < 40.3
    assert http.calls[0]["limit"] == "1000"


def test_next_ajeno_a_la_coleccion_falla() -> None:
    page = json.loads(PAGE1.read_text())
    page["links"][-1]["href"] = "https://example.invalid/otra?offset=2"
    adapter = NgbeNamedPlaceAdapter(http_get=lambda _u, _p: json.dumps(page).encode())
    with pytest.raises(NamedPlaceDownloadError, match="ajeno"):
        adapter.get_named_places_in_bbox(BBOX, 25830)


def test_id_repetido_con_otro_contenido_falla_sin_repetir_la_etiqueta() -> None:
    page2 = json.loads(PAGE2.read_text())
    page2["features"][0]["properties"]["fecha"] = "2024-01-01"

    def http(url: str, params: dict[str, str]) -> bytes:
        return json.dumps(page2).encode() if params.get("offset") == "2" else PAGE1.read_bytes()

    with pytest.raises(NamedPlaceDownloadError, match="otro contenido") as error:
        NgbeNamedPlaceAdapter(http_get=http).get_named_places_in_bbox(BBOX, 25830)
    assert "Tío" not in str(error.value)


def test_mas_de_50_paginas_falla() -> None:
    def http(url: str, params: dict[str, str]) -> bytes:
        offset = int(params.get("offset", "0"))
        page = json.loads(PAGE1.read_text())
        page["features"] = [dict(page["features"][0], id=str(1000 + offset))]
        page["links"][-1]["href"] = (
            f"https://api-features.ign.es/collections/namedplace/items?offset={offset + 1}"
        )
        return json.dumps(page).encode()

    with pytest.raises(NamedPlaceDownloadError, match=str(MAX_PAGES)):
        NgbeNamedPlaceAdapter(http_get=http).get_named_places_in_bbox(BBOX, 25830)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda f: f.update(id="abc"),
        lambda f: f["geometry"].update(coordinates=[200.0, 40.0]),
        lambda f: f["geometry"].update(type="LineString"),
        lambda f: f["properties"].update(fecha="05/07/2023"),
        lambda f: f["properties"].update(etiqueta=None),
        lambda f: f["properties"].pop("codigo_ngbe"),
    ],
)
def test_pagina_ilegible_falla_sin_repetir_valores(mutate: object) -> None:
    page = json.loads(PAGE1.read_text())
    mutate(page["features"][1])  # type: ignore[operator]
    adapter = NgbeNamedPlaceAdapter(http_get=lambda _u, _p: json.dumps(page).encode())
    with pytest.raises(NamedPlaceDownloadError, match="ilegible") as error:
        adapter.get_named_places_in_bbox(BBOX, 25830)
    assert "Tío" not in str(error.value)


def test_una_pagina_ilegible_no_entra_en_la_cache(tmp_path: Path) -> None:
    fetcher = CachedRawFetcher(
        lambda _u, _p: b"no es json",
        tmp_path,
        lambda: D1,
        sleep=lambda _s: None,
        min_interval_s=0.0,
    )
    with pytest.raises(NamedPlaceDownloadError, match="ilegible"):
        NgbeNamedPlaceAdapter(fetcher=fetcher).get_named_places_in_bbox(BBOX, 25830)
    assert list(tmp_path.rglob("*.json")) == []


def test_con_cache_completa_sin_red_da_lo_mismo_y_un_hueco_falla(tmp_path: Path) -> None:
    def fetcher(offline: bool) -> CachedRawFetcher:
        return CachedRawFetcher(
            PagedHttp(),
            tmp_path,
            lambda: D1,
            sleep=lambda _s: None,
            offline=offline,
            min_interval_s=0.0,
        )

    first = NgbeNamedPlaceAdapter(fetcher=fetcher(False), today=lambda: D1)
    again = NgbeNamedPlaceAdapter(fetcher=fetcher(True), today=lambda: D1)
    assert first.get_named_places_in_bbox(BBOX, 25830) == again.get_named_places_in_bbox(
        BBOX, 25830
    )
    with pytest.raises(NamedPlaceDownloadError, match="sin red"):
        NgbeNamedPlaceAdapter(fetcher=fetcher(True)).get_named_places_in_bbox(
            (1.0, 2.0, 3.0, 4.0), 25830
        )


def test_solo_admite_25830() -> None:
    with pytest.raises(NamedPlaceDownloadError, match="CRS"):
        NgbeNamedPlaceAdapter(http_get=PagedHttp()).get_named_places_in_bbox(BBOX, 4326)
