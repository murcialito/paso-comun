"""Ámbito del backoffice como dato (historia #987, ADR 0168): `domain/backoffice_scope.py`."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.domain import scope
from parcel_intel.domain.backoffice_scope import (
    BACKOFFICE_SCOPE_MAX_BYTES,
    OUT_OF_SCOPE_MESSAGE,
    DeployedCollection,
    OutOfBackofficeScopeError,
    backoffice_scope,
    backoffice_scope_document,
    backoffice_scope_problems,
    render_backoffice_scope,
)

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "backoffice_ambito"


def _deployed() -> dict[str, frozenset[DeployedCollection]]:
    deployed: dict[str, frozenset[DeployedCollection]] = {
        code: frozenset({"indicios", "franjas"}) for code in scope.published_codes()
    }
    deployed["28043"] = frozenset({"candidatos", "indicios", "franjas"})
    return deployed


def _with_table(monkeypatch: pytest.MonkeyPatch, stage: scope.ScopeStage) -> None:
    other = scope.ScopeMunicipality(
        "lote-prueba",
        scope.CadastreMunicipality(
            "28999",
            "28999",
            "Municipio de prueba",
            None,
            scope.CadastreCodeStatus.VERIFIED,
            "prueba",
        ),
    )
    monkeypatch.setattr(
        scope,
        "SCOPE_BATCHES",
        (
            *scope.SCOPE_BATCHES,
            scope.ScopeBatch("lote-prueba", stage, date(2026, 12, 24), "prueba"),
        ),
    )
    monkeypatch.setattr(scope, "SCOPE_MUNICIPALITIES", (*scope.SCOPE_MUNICIPALITIES, other))


def test_el_documento_del_piloto_es_la_fixture_byte_a_byte() -> None:
    document = backoffice_scope_document(backoffice_scope((), _deployed()))
    assert render_backoffice_scope(document) == (FIXTURES / "ambito_piloto.json").read_bytes()
    assert backoffice_scope_problems(document, len(render_backoffice_scope(document))) == []


def test_las_tandas_y_municipios_siguen_el_orden_de_la_tabla() -> None:
    result = backoffice_scope((), {})
    # Solo las tandas publicadas, en el orden de la tabla: una en revisión (lote-1, #990)
    # no llega al backoffice sin que se pida.
    publicadas = [b.batch_id for b in scope.SCOPE_BATCHES if b.stage is scope.ScopeStage.PUBLISHED]
    assert [b.batch_id for b in result.batches] == publicadas
    assert "lote-1" not in [b.batch_id for b in result.batches]
    assert result.codes() == scope.published_codes()
    assert all(m.collections == () for b in result.batches for m in b.municipalities)
    names = {m.ine_code: m.name for b in result.batches for m in b.municipalities}
    assert names["28043"] == "Colmenar de Oreja"
    assert result.review_codes() == ()


def test_las_colecciones_van_en_el_orden_fijo() -> None:
    result = backoffice_scope((), {"28043": frozenset({"franjas", "candidatos"})})
    first = result.batches[0].municipalities[0]
    assert first.collections == ("candidatos", "franjas")


def test_una_tanda_en_preparacion_nunca_entra_ni_sus_nombres(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _with_table(monkeypatch, scope.ScopeStage.PREPARATION)
    result = backoffice_scope((), {})
    assert "28999" not in result.codes()
    assert "Municipio de prueba" not in json.dumps(backoffice_scope_document(result))
    with pytest.raises(OutOfBackofficeScopeError) as error:
        backoffice_scope((), {"28999": frozenset({"indicios"})})
    assert error.value.codes == ("28999",)
    assert OUT_OF_SCOPE_MESSAGE in str(error.value)
    with pytest.raises(ValueError, match="no está en revisión"):
        backoffice_scope(("lote-prueba",), {})
    with pytest.raises(scope.UnknownScopeBatchError):
        backoffice_scope(("no-existe",), {})


def test_un_municipio_inexistente_en_la_tabla_esta_fuera_del_ambito() -> None:
    with pytest.raises(OutOfBackofficeScopeError) as error:
        backoffice_scope((), {"28043": frozenset({"indicios"}), "99999": frozenset({"indicios"})})
    assert error.value.codes == ("99999",)


def test_un_municipio_de_otra_provincia_exige_su_fila(monkeypatch: pytest.MonkeyPatch) -> None:
    other = scope.ScopeMunicipality(
        "piloto",
        replace(scope.SCOPE_MUNICIPALITIES[0].cadastre, ine_code="45001", cadastre_code="45001"),
    )
    monkeypatch.setattr(scope, "SCOPE_MUNICIPALITIES", (*scope.SCOPE_MUNICIPALITIES, other))
    with pytest.raises(ValueError, match="provincia"):
        backoffice_scope((), {})


def test_el_patron_de_id_de_tanda_es_el_de_scope() -> None:
    from parcel_intel.domain import backoffice_scope as module

    assert module._BATCH_ID.pattern == scope._BATCH_ID.pattern


def _cases() -> list[tuple[str, object, int | None, list[str]]]:
    document = json.loads((FIXTURES / "formas_rotas.json").read_text(encoding="utf-8"))
    return [(c["caso"], c["documento"], c.get("bytes"), c["motivos"]) for c in document["casos"]]


@pytest.mark.parametrize(("name", "document", "size", "reasons"), _cases())
def test_formas_rotas_compartidas_con_el_worker(
    name: str, document: object, size: int | None, reasons: list[str]
) -> None:
    measured = size if size is not None else len(json.dumps(document).encode("utf-8"))
    assert backoffice_scope_problems(document, measured) == reasons, name


def test_los_motivos_no_llevan_valores() -> None:
    document = json.loads((FIXTURES / "ambito_piloto.json").read_text(encoding="utf-8"))
    document["tandas"][0]["municipios"][0]["nombre"] = "SECRETO\x07"
    document["tandas"][0]["municipios"][0]["titular"] = "SECRETO"
    found = backoffice_scope_problems(document, 10)
    assert found and all("SECRETO" not in item for item in found)


def test_el_tope_de_bytes() -> None:
    document = json.loads((FIXTURES / "ambito_piloto.json").read_text(encoding="utf-8"))
    assert backoffice_scope_problems(document, BACKOFFICE_SCOPE_MAX_BYTES) == []
    assert backoffice_scope_problems(document, BACKOFFICE_SCOPE_MAX_BYTES + 1) == [
        "documento: supera el tope de 64 KiB"
    ]


def test_cada_clave_de_mas_a_cualquier_nivel_se_rechaza() -> None:
    base = json.loads((FIXTURES / "ambito_piloto.json").read_text(encoding="utf-8"))
    levels: list[Callable[[dict[str, object]], dict[str, object]]] = [
        lambda d: d,
        lambda d: d["tandas"][0],  # type: ignore[index]
        lambda d: d["tandas"][0]["municipios"][0],  # type: ignore[index]
    ]
    for level in levels:
        document = json.loads(json.dumps(base))
        level(document)["referencia"] = "x"
        assert any("clave no permitida" in p for p in backoffice_scope_problems(document, 10))
