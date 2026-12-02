from collections.abc import Iterator

import psycopg
import pytest

from parcel_intel.adapters.postgis.connection import get_connection
from parcel_intel.adapters.postgis.repository import PostgisParcelRepository
from parcel_intel.adapters.postgis.rule_repository import PostgisRuleRepository
from tests.red_support import run_with_service_retries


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
