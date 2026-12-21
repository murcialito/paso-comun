from collections.abc import Iterator

import psycopg
import pytest

from parcel_intel.adapters.postgis.connection import get_connection
from parcel_intel.adapters.postgis.repository import PostgisParcelRepository
from parcel_intel.adapters.postgis.rule_repository import PostgisRuleRepository
from tests.red_support import run_with_service_retries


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
