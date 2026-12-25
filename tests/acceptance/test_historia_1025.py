"""Historia #1025: decisión de grupo en la API del backoffice (`decisiones-grupo` y `conflictos_grupo`), hija B de #1018.

La API es JavaScript en `infra/revision-worker/src/`. Sus casos de Node (`H1025 CA<n>: …`, en
`infra/revision-worker/test/grupos-api.test.mjs`) se lanzan por nombre con `node --test`, sin red.
CA4 además exporta una decisión de grupo con el propio Worker (`escenarios-exportacion-grupo.mjs`)
y la importa con `importar-decisiones-indicios` sin cambiar el importador.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from tests.fixtures.backoffice_indicios.generar import write_published
from tests.fixtures.indicios_revision import ID_A, ID_B, fingerprint_of
from tests.infra.nodo_revision import (
    WORKER,
    assert_node_tests_pass,
    run_node_script,
    written_case_names,
)
from tests.network_guard import no_network

# ruff: noqa: E501  (las docstrings copian el criterio literal)

pytestmark = pytest.mark.acceptance

HISTORIA = 1025
CASOS = {1: 2, 2: 4, 3: 2, 4: 1, 5: 3, 6: 2}
INE = "28043"


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= CASOS[criterio], (criterio, len(escritos))
    resultado = assert_node_tests_pass(f"^H{HISTORIA} CA{criterio}:", len(escritos))
    faltan = [n for n in escritos if n not in set(resultado.passed)]
    assert not faltan, f"casos escritos que no han pasado: {faltan}"


@pytest.fixture(autouse=True)
def _sin_red_ni_guarda(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


def test_ca1_dos_decisiones_ordinarias() -> None:
    """CA1. Dado un grupo desplegado, cuando se hace `POST /api/indicios/decisiones-grupo` con `{municipio, decision, nota?, calificativos?, tramos: [{tramo_id, tramo_sha256} ×2]}` y las huellas vigentes, entonces quedan en R2 dos `decision_indicio@1`, una por tramo con su id y su huella, con el mismo `decidido_en` y la misma decisión, nota y calificativos, y un `decision_id` propio. Responde 201 con `{decidido_en, tramos, saltados}`."""
    _casos(1)


def test_ca2_errores_sin_escribir_y_tramo_saltado() -> None:
    """CA2. Si el par no es un grupo del `grupos.json` desplegado (o no lo hay, o no vale) da 409 `grupo_desconocido`. Si alguna huella está caducada, 409 `huella_caducada`. Si los dos tramos están cerrados para quien decide, 409 `revision_completa`. Un cuerpo con claves de más, tres tramos o un tramo repetido da 400, y un rechazo sin nota, 422. En ningún caso se escribe nada. Un tramo cerrado se salta y sale en `saltados`. Con un tramo en desempate, la nota es obligatoria como hoy."""
    _casos(2)


def test_ca3_segundo_put_falla() -> None:
    """CA3. Dado que falla el segundo `put`, entonces la respuesta es 503 y `mis-decisiones` da la decisión solo en un tramo. El test lo simula con el doble de R2."""
    _casos(3)


def _write(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def test_ca4_exportar_e_importar_sin_cambiar_el_importador(tmp_path: Path) -> None:
    """CA4. Dada una decisión de grupo, cuando se llama a `/api/indicios/exportar`, entonces salen dos entradas ordinarias, sin ninguna clave nueva. Un test de aceptación en Python las importa con `importar-decisiones-indicios` sin cambios en el importador."""
    _casos(4)
    alias, exportadora = "revisora-a", "murcialito"
    tramos = [{"id": t, "sha": fingerprint_of(t)} for t in (ID_A, ID_B)]
    salida: dict[str, Any] = json.loads(
        run_node_script(
            WORKER / "test" / "escenarios-exportacion-grupo.mjs",
            json.dumps({"tramos": tramos, "alias": alias, "exportadora": exportadora}),
        )
    )
    exportacion = salida["exportacion"]
    assert exportacion["esquema"] == "exportacion_indicios@1"
    assert sorted(d["tramo_id"] for d in exportacion["decisiones"]) == sorted((ID_A, ID_B))
    assert {d["decidido_en"] for d in exportacion["decisiones"]} == {
        salida["documentos"][0]["decidido_en"]
    }
    for documento in salida["documentos"]:
        assert not {"grupo", "grupos", "tramos"} & set(documento)
    for decision in exportacion["decisiones"]:
        assert not {"grupo", "grupos", "tramos"} & set(decision)

    write_published(tmp_path / "pub")
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": [], "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )
    entrada = _write(tmp_path / "e.json", exportacion)
    curated = tmp_path / "curated" / "indicios"
    args: argparse.Namespace = cli._build_parser().parse_args(
        [
            "importar-decisiones-indicios",
            "--municipio",
            INE,
            "--entrada",
            str(entrada),
            "--curated",
            str(curated),
            "--publicado",
            str(tmp_path / "pub"),
            "--revisoras",
            str(tmp_path / "revisoras.json"),
        ]
    )
    assert int(args.func(args)) == 0
    fichero = curated / INE / "revisiones" / f"{alias}.json"
    entradas = json.loads(fichero.read_text("utf-8"))["revisiones"]
    assert sorted(e["tramo"] for e in entradas) == sorted((ID_A, ID_B))
    assert {e["huella_sha256"] for e in entradas} == {fingerprint_of(ID_A), fingerprint_of(ID_B)}


def test_ca5_conflictos_de_grupo_solo_para_quien_desempata() -> None:
    """CA5. Dado un grupo cuyos tramos tienen decisiones decisivas vigentes (directas o copias trasladadas) con `aprobado` en uno y `rechazado` en el otro, cuando quien desempata pide `mis-decisiones`, entonces la respuesta trae `conflictos_grupo` con las decisiones por tramo (alias, decisión y fecha). A cualquier otra persona la respuesta no le cambia. Sin `grupos.json`, tampoco cambia para nadie."""
    _casos(5)


def test_ca6_presupuesto_errores_y_sin_red() -> None:
    """CA6. Cada petición se queda en `OPERACIONES_MAX`, ningún error repite el cuerpo, la nota ni un alias ajeno, y sin red (`prohibirRed`)."""
    _casos(6)
