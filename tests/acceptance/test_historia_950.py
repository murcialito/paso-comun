"""Historia #950: sondeo por lotes de las ortofotos provisionales del PNOA (hija A de #948)."""

import json
import re
from datetime import date
from pathlib import Path

import pytest
import requests

import parcel_intel.cli.main as cli
from parcel_intel.adapters.pnoa import provisionales as prov
from parcel_intel.adapters.raw_cache.cache import CachedRawFetcher
from tests.adapters.pnoa.helpers import PROVISIONALES_FIXTURES as FX
from tests.adapters.pnoa.helpers import ProvisionalesFakeHttpGet
from tests.adapters.pnoa.test_provisionales import BLANK, REAL, TODAY, boundary

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).parents[2]


def _fetcher(http: ProvisionalesFakeHttpGet, tmp_path: Path) -> CachedRawFetcher:
    return CachedRawFetcher(http, tmp_path, lambda: TODAY, sleep=lambda _s: None)


def test_ca1_sin_cobertura_y_sin_aviso(tmp_path: Path) -> None:
    """Dado un municipio del ámbito y una respuesta `GetMap` de las capas `OrtoimagenExpedita` y
    `OrtoimagenRapida` con imagen vacía en todas las ventanas de muestra, cuando se ejecuta el
    sondeo, entonces el municipio sale `sin_cobertura` y no se produce aviso."""
    http = ProvisionalesFakeHttpGet({layer: BLANK for layer in prov.LAYERS})
    result = prov.probe([boundary()], _fetcher(http, tmp_path), TODAY)
    assert result.municipios[0].estado == "sin_cobertura"
    assert prov.new_coverage(result, {}) == ()


def test_ca2_con_cobertura_capa_ventanas_y_fecha(tmp_path: Path) -> None:
    """Dado un municipio con imagen real en alguna ventana de muestra, cuando se ejecuta el
    sondeo, entonces sale `con_cobertura` e indica capa y ventanas con imagen; la fecha del vuelo
    sale de `GetFeatureInfo` de `OI.MosaicElement` si lo devuelve, y si no, `fecha: null`, nunca
    inventada."""
    con_fecha = ProvisionalesFakeHttpGet(
        {"OrtoimagenExpedita": REAL, "OrtoimagenRapida": BLANK},
        feature_info=(FX / "getfeatureinfo_sintetico_con_fecha.xml").read_bytes(),
    )
    item = prov.probe([boundary()], _fetcher(con_fecha, tmp_path / "a"), TODAY).municipios[0]
    assert (item.estado, item.capa, item.fecha) == (
        "con_cobertura",
        "OrtoimagenExpedita",
        "2026-09-14",
    )
    assert item.ventanas_con_imagen["OrtoimagenExpedita"]

    sin_fecha = ProvisionalesFakeHttpGet(
        {"OrtoimagenExpedita": BLANK, "OrtoimagenRapida": REAL},
        feature_info=(FX / "getfeatureinfo_vacio.xml").read_bytes(),
    )
    result = prov.probe([boundary()], _fetcher(sin_fecha, tmp_path / "b"), TODAY)
    assert result.municipios[0].fecha is None
    assert json.loads(prov.to_state_json(result))["municipios"][0]["fecha"] is None


def test_ca3_ventanas_repartidas_con_tope_fijo(tmp_path: Path) -> None:
    """Las ventanas de muestra se reparten por todo el término del municipio (rejilla sobre su bbox
    en EPSG:25830, tope fijo de peticiones por municipio y capa), para que un vuelo que cubre solo
    una parte no se pierda. Mismo tope y pausa que el ADR 0152 §4."""
    windows = prov.sample_windows(boundary())
    assert len(windows) == prov.MAX_REQUESTS_PER_MUNICIPALITY_LAYER
    centres_x = {round((b[0] + b[2]) / 2) for _, b in windows}
    centres_y = {round((b[1] + b[3]) / 2) for _, b in windows}
    assert len(centres_x) == len(centres_y) == prov.GRID_SIDE
    http = ProvisionalesFakeHttpGet({layer: BLANK for layer in prov.LAYERS})
    sleeps: list[float] = []
    fetcher = CachedRawFetcher(
        http, tmp_path, lambda: TODAY, sleep=sleeps.append, monotonic=lambda: 0.0
    )
    prov.probe_municipality(boundary(), fetcher)
    assert len(http.calls) == 2 * prov.MAX_REQUESTS_PER_MUNICIPALITY_LAYER
    assert fetcher._min_interval_s == 1.0
    assert sleeps and all(s == 1.0 for s in sleeps)


@pytest.mark.parametrize("fallo", ["http", "service_exception"])
def test_ca4_un_fallo_nunca_es_blanco(tmp_path: Path, fallo: str) -> None:
    """Un error HTTP, un tipo de contenido no imagen o un `ServiceException` XML no cuentan como
    «sin cobertura»: el sondeo termina con error para ese municipio y lo dice (un fallo nunca es
    blanco)."""
    if fallo == "http":
        http = ProvisionalesFakeHttpGet(
            {layer: BLANK for layer in prov.LAYERS},
            fail_on={"OrtoimagenRapida": requests.HTTPError("500")},
        )
    else:
        exc = (FX / "getmap_service_exception.xml").read_bytes()
        http = ProvisionalesFakeHttpGet({"OrtoimagenExpedita": exc, "OrtoimagenRapida": BLANK})
    result = prov.probe(
        [boundary(), boundary("28013", "Aranjuez")], _fetcher(http, tmp_path), TODAY
    )
    assert result.municipios[0].estado == "error"
    assert result.municipios[0].error
    assert result.hay_errores()


def test_ca5_estado_json_sin_datos_de_indicios(tmp_path: Path) -> None:
    """Salida: `data/derived/provisionales/estado.json` con, por municipio, estado, capa, fecha si
    hay, fecha de la comprobación y la URL base (procedencia). Sin coordenadas de indicios, ids ni
    nombres de vía."""
    http = ProvisionalesFakeHttpGet({"OrtoimagenExpedita": REAL, "OrtoimagenRapida": BLANK})
    result = prov.probe([boundary()], _fetcher(http, tmp_path), TODAY)
    text = prov.to_state_json(result)
    item = json.loads(text)["municipios"][0]
    for key in ("estado", "capa", "fecha", "fecha_comprobacion", "url_base"):
        assert key in item
    assert item["url_base"] == "https://wms-pnoa.idee.es/pnoa-provisionales"
    assert not re.search(r"\d{6}\.\d", text), "sin coordenadas"
    assert cli.AMBITO_HITO_INE and "indicio" not in text.lower()


def test_ca6_comando_documentado_y_determinista(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Comando del CLI documentado en `docs/comandos.md`, determinista con la misma caché y sin
    LLM."""
    assert "sondear-provisionales" in (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    http = ProvisionalesFakeHttpGet({layer: BLANK for layer in prov.LAYERS})

    def fake_probe(*_args: object, **_kwargs: object) -> prov.SondeoProvisionales:
        return prov.probe([boundary()], _fetcher(http, tmp_path / "cache"), TODAY)

    monkeypatch.setattr(cli, "build_provisionales_probe", fake_probe)
    parser = cli._build_parser()
    salidas = []
    for name in ("uno", "dos"):
        args = parser.parse_args(
            ["sondear-provisionales", "--ambito", "--salida", str(tmp_path / name)]
        )
        assert args.func(args) == 0
        salidas.append((tmp_path / name / "estado.json").read_text(encoding="utf-8"))
    assert salidas[0] == salidas[1]
    assert not (tmp_path / "uno" / "aviso.md").exists()


def test_ca7_workflow_semanal_con_aviso_sin_duplicar() -> None:
    """Workflow programado (semanal) del repo público y lanzable a mano. Si algún municipio pasa de
    `sin_cobertura` a `con_cobertura`, abre una issue de aviso (una sola, sin duplicar si ya hay una
    abierta) con la tabla del resultado. No publica nada ni toca `site/` ni `curated/`."""
    text = (ROOT / ".github" / "workflows" / "sondear-provisionales.yml").read_text(
        encoding="utf-8"
    )
    assert re.search(r"cron: \"\d+ \d+ \* \* \d\"", text)
    assert "workflow_dispatch:" in text
    assert "gh issue list --state open" in text and "gh issue create" in text
    assert "--anterior" in text and "aviso.md" in text
    assert "contents: read" in text
    assert "site/" not in text.replace("`site/`", "") and "curated/" not in text.replace(
        "`curated/`", ""
    )


def test_ca8_fixtures_grabadas_sin_red() -> None:
    """Los tests no llaman a red: fixtures grabadas de `GetCapabilities`, `GetMap` vacío (667 bytes)
    y una respuesta con imagen sintética para el caso con cobertura."""
    assert (FX / "getcapabilities.xml").stat().st_size == 31678
    assert (FX / "getmap_vacio_667b.jpg").stat().st_size == 667
    assert not prov.is_blank((FX / "getmap_con_imagen_dana_torrent.jpg").read_bytes())
    assert date(2026, 12, 24) == TODAY
