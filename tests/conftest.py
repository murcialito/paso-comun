from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest

from parcel_intel.adapters.postgis.connection import get_connection
from parcel_intel.adapters.postgis.repository import PostgisParcelRepository
from parcel_intel.adapters.postgis.rule_repository import PostgisRuleRepository
from tests.red_support import run_with_service_retries

pytest_plugins = ["tests.ambito_support", "tests.fragmentos_support"]


@pytest.fixture(scope="session", autouse=True)
def _crossings_default_in_tmp(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """`publicar-discrepancias` escribe por defecto en `data/derived/cruces_infraestructura/
    interno` (#745): los tests que no pasan `--cruces` lo hacen en un directorio temporal."""
    patch = pytest.MonkeyPatch()
    patch.setattr(
        "parcel_intel.cli.main.DEFAULT_CROSSINGS_DIR",
        tmp_path_factory.mktemp("cruces_por_defecto"),
    )
    yield
    patch.undo()


@pytest.fixture(scope="session", autouse=True)
def _strip_published_default_in_tmp(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """`paquete-franjas` lee por defecto las capas publicadas de `site/datos` (#784): los tests que
    no pasan `--publicado` ni `--sin-retirados` las leen de un directorio temporal vacío."""
    patch = pytest.MonkeyPatch()
    patch.setattr(
        "parcel_intel.cli.main.DEFAULT_STRIP_PUBLISHED_DIR",
        tmp_path_factory.mktemp("publicado_por_defecto"),
    )
    yield
    patch.undo()


@pytest.fixture(scope="session", autouse=True)
def _withdrawn_default_in_tmp(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """`publicar-discrepancias` escribe por defecto en `data/derived/retirada/interno` (#772):
    los tests que no pasan `--retirados` lo hacen en un directorio temporal."""
    patch = pytest.MonkeyPatch()
    patch.setattr(
        "parcel_intel.cli.main.DEFAULT_WITHDRAWN_DIR",
        tmp_path_factory.mktemp("retirados_por_defecto"),
    )
    yield
    patch.undo()


@pytest.fixture(autouse=True)
def _serie_sintetica_en_publicar_candidatos(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`publicar-candidatos` exige el manifiesto v3 (#879, ADR 0155). Las fixtures de las
    historias anteriores solo tienen el v2: si el v3 no existe, un doble **sintético** lo
    deriva del v2 (`tests/series_support.py`). Los tests que prueban la ausencia del v3 llevan
    `@pytest.mark.serie_real`."""
    if request.node.get_closest_marker("serie_real") is not None:
        return
    from parcel_intel.adapters.comparison_files import (
        JsonComparisonManifestReader,
        JsonComparisonSeriesReader,
    )
    from parcel_intel.cli import main
    from tests.series_support import FallbackSeriesSource

    real = main.build_publish_candidates_use_case

    def con_serie_sintetica(*args: Any, **kwargs: Any) -> Any:
        # Posicionales: medición, candidatos, curated, comparación, serie, ...
        comparison_dir = args[3] if len(args) > 3 else kwargs["comparison_dir"]
        series_dir = args[4] if len(args) > 4 else kwargs["series_dir"]
        kwargs["series"] = FallbackSeriesSource(
            JsonComparisonSeriesReader(series_dir), JsonComparisonManifestReader(comparison_dir)
        )
        return real(*args, **kwargs)

    monkeypatch.setattr(main, "build_publish_candidates_use_case", con_serie_sintetica)


@pytest.fixture(scope="session", autouse=True)
def _revisables_default_in_tmp(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """`publicar-discrepancias` escribe por defecto en `data/derived/discrepancias/revisables`
    (#870) y los comandos de revisión lo leen: los tests que no pasan `--revisables` usan un
    directorio temporal (aquí, el de los fixtures de módulo)."""
    patch = pytest.MonkeyPatch()
    patch.setattr(
        "parcel_intel.cli.main.DEFAULT_REVISABLES_DIR",
        tmp_path_factory.mktemp("revisables_por_defecto"),
    )
    yield
    patch.undo()


@pytest.fixture(autouse=True)
def _revisables_default_fresh(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un directorio revisable vacío por test: una colección escrita por otro test no puede
    hacer que un lector de otro municipio publicado falle por «otra publicación» (#870)."""
    monkeypatch.setattr(
        "parcel_intel.cli.main.DEFAULT_REVISABLES_DIR", tmp_path_factory.mktemp("revisables")
    )


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """Tests `red` (historia #386): un servicio que no responde se reintenta y, si sigue
    sin responder, se omite; un fallo de aserción o de programación falla como siempre."""
    if pyfuncitem.get_closest_marker("red") is None:
        return None
    kwargs = {name: pyfuncitem.funcargs[name] for name in pyfuncitem._fixtureinfo.argnames}
    run_with_service_retries(
        lambda: pyfuncitem.obj(**kwargs),
        service=pyfuncitem.nodeid.split("::")[0],
        skip=pytest.skip,
    )
    return True


@pytest.fixture
def db_connection() -> Iterator[psycopg.Connection]:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "TRUNCATE building, parcel, rule, historic_trail, historic_georeference "
            "RESTART IDENTITY CASCADE"
        )
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def repository(db_connection: psycopg.Connection) -> PostgisParcelRepository:
    return PostgisParcelRepository(db_connection)


@pytest.fixture
def rule_repository(db_connection: psycopg.Connection) -> PostgisRuleRepository:
    return PostgisRuleRepository(db_connection)


_SERIE_REAL_DE_INDICIOS = {"activa": False}


@pytest.fixture(autouse=True)
def _marca_serie_real_en_indicios(request: pytest.FixtureRequest) -> Iterator[None]:
    """Anota si el test lleva `@pytest.mark.serie_real` (ver `_serie_sintetica_en_publicar_
    discrepancias`)."""
    _SERIE_REAL_DE_INDICIOS["activa"] = request.node.get_closest_marker("serie_real") is not None
    yield
    _SERIE_REAL_DE_INDICIOS["activa"] = False


@pytest.fixture(scope="session", autouse=True)
def _serie_sintetica_en_publicar_discrepancias() -> Iterator[None]:
    """`publicar-discrepancias` exige el manifiesto v3 de los indicios (#880, ADR 0155). Las
    fixtures de las historias anteriores solo tienen el v2: si el v3 no existe, un doble
    **sintético** lo deriva del v2 (`tests/series_support.py`). Es de sesión porque hay fixtures
    de módulo que publican; los tests que prueban la ausencia del v3 llevan
    `@pytest.mark.serie_real` (el cambio de comportamiento lo marca `_SERIE_REAL_DE_INDICIOS`)."""
    from parcel_intel.adapters.comparison_files import (
        JsonComparisonManifestReader,
        JsonComparisonSeriesReader,
    )
    from parcel_intel.cli import main
    from tests.series_support import FallbackSeriesSource

    real = main.build_publish_discrepancies_use_case

    def con_serie_sintetica(*args: Any, **kwargs: Any) -> Any:
        if not _SERIE_REAL_DE_INDICIOS["activa"]:
            # Posicionales: entrada, interno, comparación, ...
            comparison_dir = args[2] if len(args) > 2 else kwargs["comparison_dir"]
            series_dir = kwargs.get("series_dir", Path("data/derived/comparacion_serie_indicios"))
            kwargs["series"] = FallbackSeriesSource(
                JsonComparisonSeriesReader(series_dir),
                JsonComparisonManifestReader(comparison_dir),
            )
        return real(*args, **kwargs)

    patch = pytest.MonkeyPatch()
    patch.setattr(main, "build_publish_discrepancies_use_case", con_serie_sintetica)
    yield
    patch.undo()


@pytest.fixture(scope="session", autouse=True)
def _eje_rapido_en_publicar_vias() -> Iterator[None]:
    """`publicar-vias` calcula el eje de cada vía con el Voronoi real (#1148, ADR 0184), que
    tarda minutos con las fixtures de los 7 municipios. En los tests, un doble **sintético**
    (`tests/route_axis_support.py`); los que prueban el eje inyectan el suyo."""
    from parcel_intel.cli import main
    from tests.route_axis_support import BoundingBoxSkeleton

    patch = pytest.MonkeyPatch()
    patch.setattr(main, "route_axis_skeleton", BoundingBoxSkeleton)
    yield
    patch.undo()


_CURATED_DEL_REPO = (Path(__file__).resolve().parent.parent / "curated").resolve()


@pytest.fixture(scope="session", autouse=True)
def _sin_traslados_del_repo() -> Iterator[None]:
    """Los traslados reales de `curated/<colección>/<ine>/traslados/` (#847, ADR 0148) apuntan a
    ids de la última pasada real: con indicios o candidatos **sintéticos** su destino no está
    publicado y §7 hace fallar la publicación. Los tests que publican fixtures sintéticas leen el
    `curated/` del repo por defecto (revisoras, revisiones, rótulos); para ellos los traslados
    del repo no existen. Los de un `curated/` temporal (los de #847) se leen como siempre. Es de
    sesión porque hay fixtures de módulo que publican. No relaja la validación: solo cambia qué
    ficheros ve el lector."""
    from parcel_intel.adapters.curated_candidates import transfers

    real = transfers._read_files

    def sin_los_del_repo(directory: Path, *args: Any, **kwargs: Any) -> Any:
        if directory.resolve().is_relative_to(_CURATED_DEL_REPO):
            return []
        return real(directory, *args, **kwargs)

    patch = pytest.MonkeyPatch()
    patch.setattr(transfers, "_read_files", sin_los_del_repo)
    yield
    patch.undo()
