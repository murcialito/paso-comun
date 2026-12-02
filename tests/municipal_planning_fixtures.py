"""Fixtures compartidas de la capa de planeamiento por municipio (historia #398).

Las respuestas del IGN (las de vías pecuarias) y de IDEM (3 reales, `VPLA_V_CLASIFICACION` por
`CD_MUNICIPIO`, 2026-12-02) se sirven por un getter falso que no toca la red.
"""

from datetime import date
from pathlib import Path

from parcel_intel.cli.main import build_municipal_planning_layers
from parcel_intel.domain.municipal_planning import MunicipalPlanningLayer
from tests.municipal_layer_fixtures import FakeIgnHttp

PLANNING_FIXTURES = Path(__file__).parent / "fixtures" / "idem_planeamiento"
PLANNING_MUNICIPIOS = ("28043", "28052", "28157")

EMPTY_WFS = (
    b'<?xml version="1.0" encoding="UTF-8"?><wfs:FeatureCollection '
    b'xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="0" numberReturned="0"/>'
)


def planning_fixture_for(ine_code: str) -> Path:
    return PLANNING_FIXTURES / f"wfs_clasificacion_municipio_{ine_code}.xml"


class FakePlanningIdemHttp:
    """Sirve la fixture real del municipio de `CQL_FILTER=CD_MUNICIPIO='<3 dígitos>'`."""

    def __init__(self, empty: tuple[str, ...] = ()) -> None:
        self.calls = 0
        self._empty = empty

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls += 1
        local = params["CQL_FILTER"].split("'")[1]
        ine = f"28{local}"
        if ine in self._empty:
            return EMPTY_WFS
        return planning_fixture_for(ine).read_bytes()


def prepare_planning_cache(cache_dir: Path, today: date) -> tuple[MunicipalPlanningLayer, ...]:
    """Rellena la caché cruda desde las fixtures y devuelve las capas de esa primera pasada."""
    return build_municipal_planning_layers(
        cache_dir,
        offline=False,
        ine_codes=PLANNING_MUNICIPIOS,
        ign_http_get=FakeIgnHttp(),
        idem_http_get=FakePlanningIdemHttp(),
        today=lambda: today,
        sleep=lambda _: None,
    )
