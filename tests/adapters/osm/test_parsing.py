from pathlib import Path

import pytest

from parcel_intel.adapters.osm.parsing import (
    OverpassResponseError,
    parse_barriers,
    parse_timestamp,
    validate_response,
)

FIXTURES = Path(__file__).parents[2] / "fixtures" / "osm"


def test_una_respuesta_valida_se_ordena_por_tipo_e_id_y_reproyecta() -> None:
    body = (FIXTURES / "respuesta_valida.json").read_bytes()
    assert validate_response(body) == "2026-12-05T20:00:00Z"
    assert parse_timestamp(body) == "2026-12-05T20:00:00Z"
    barriers = parse_barriers(body, "fence")
    assert [len(b.points) for b in barriers] == [1, 2]
    assert {b.kind for b in barriers} == {"fence"}
    for x, y in (point for b in barriers for point in b.points):
        assert 400_000 < x < 600_000 and 4_000_000 < y < 5_000_000


def test_una_respuesta_con_etiquetas_no_valida_pero_el_parser_las_ignora() -> None:
    body = (FIXTURES / "respuesta_con_etiquetas.json").read_bytes()
    with pytest.raises(OverpassResponseError):
        validate_response(body)
    assert len(parse_barriers(body, "gate")) == 2


@pytest.mark.parametrize(
    "body",
    [b"[]", b"no es json", b'{"osm3s": {"timestamp_osm_base": 5}, "elements": []}'],
)
def test_cuerpos_incoherentes_fallan(body: bytes) -> None:
    with pytest.raises(OverpassResponseError):
        validate_response(body)
