"""Comprobaciones sin red de `docs/runbook-piloto-candidatos.md` (historia #512)."""

from __future__ import annotations

import inspect
import re
import shlex
from dataclasses import dataclass
from pathlib import Path

import pytest

from parcel_intel.cli import main
from parcel_intel.domain.cadastre_codes import CADASTRE_MUNICIPALITIES

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")

RUNBOOK = Path(__file__).resolve().parents[2] / "docs" / "runbook-piloto-candidatos.md"
REGISTRY = Path(__file__).resolve().parents[2] / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
INE_ROW = re.compile(r"^\|\s*[^|]+\|\s*(\d{5})\s*\|")
CADASTRE_REFERENCE_SHAPE = re.compile(r"\b\d{7}[A-Z]{2}\d{4}[A-Z]\d{4}[A-Z]{2}\b|\b\d{14}\b")
HEX16 = re.compile(r"\b[0-9a-f]{16}\b")


@dataclass(frozen=True)
class RunbookRow:
    name: str
    ine: str
    boundary_name: str
    cadastre_code: str
    status: str
    command: str


def runbook_text() -> str:
    return RUNBOOK.read_text(encoding="utf-8")


def runbook_rows() -> list[RunbookRow]:
    rows: list[RunbookRow] = []
    for line in runbook_text().splitlines():
        if not INE_ROW.match(line):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        name, ine, boundary, code, status, command = cells
        rows.append(RunbookRow(name, ine, boundary, code, status, command.strip("`")))
    return rows


def template_block() -> str:
    match = re.search(r"```\n(- <Municipio>.*?)```", runbook_text(), re.DOTALL)
    assert match is not None
    return match.group(1)


def test_tabla_coincide_con_la_tabla_de_codigos() -> None:
    rows = {row.ine: row for row in runbook_rows()}
    assert len(rows) == len(runbook_rows())
    assert set(rows) == {entry.ine_code for entry in CADASTRE_MUNICIPALITIES}
    for entry in CADASTRE_MUNICIPALITIES:
        row = rows[entry.ine_code]
        assert row.boundary_name == entry.name
        assert row.cadastre_code == entry.cadastre_code
        assert row.status == entry.status.value


def test_ordenes_de_catastro_caminos_las_acepta_el_parser() -> None:
    parser = main._build_parser()
    for row in runbook_rows():
        entry = next(e for e in CADASTRE_MUNICIPALITIES if e.ine_code == row.ine)
        args = parser.parse_args(shlex.split(row.command)[5:])
        assert args.func is main._catastro_caminos
        assert args.codigo == row.ine
        assert args.provincia == "MADRID"
        assert args.municipio == entry.cadastre_name


def test_orden_de_la_pasada() -> None:
    text = runbook_text()
    steps = [
        "vias-pecuarias-municipios",
        "camino-actual-municipios",
        "catastro-caminos --codigo",
        "discrepancias --ambito",
        "candidatos-corte --ambito",
        "imagenes-comparacion --municipio",
        "paquete-evidencia --ambito",
        "datos-privados subir-paquetes --municipio",
        "armar-backoffice --municipio",
    ]
    positions = [text.index(step) for step in steps]
    assert positions == sorted(positions)


def test_pendiente_local_y_tesela_de_comprobacion() -> None:
    text = runbook_text()
    assert "pendiente_local" in text
    assert "publicar-candidatos" in text and "no se ejecuta" in text
    assert "tesela de comprobación" in text and "CA6" in text


def test_plantilla_sin_formas_prohibidas() -> None:
    block = template_block()
    assert not CADASTRE_REFERENCE_SHAPE.search(block)
    assert not HEX16.search(block)
    for word in ("trail_id", "candidate_id", "propietari", "titular"):
        assert word not in block.lower()
    for field in (
        "fecha",
        "comandos ejecutados",
        "parcelas de camino",
        "candidatos",
        "ventanas de imagen",
        "paquetes",
        "bytes del despliegue armado",
        "fallos",
    ):
        assert f"{field}:" in block
    assert "Pasada local del piloto (#512)" in runbook_text()


def test_verificacion_por_paso_y_sin_candidatos() -> None:
    text = runbook_text()
    assert "revision-candidatos --municipio" in text
    assert "<ine>: N paquetes ->" in text
    assert "sin candidatos" in text and "no es un fallo" in text


def test_despliegue_remite_al_runbook_del_backoffice_y_no_manda_wrangler() -> None:
    text = runbook_text()
    assert "runbook-backoffice.md" in text and "#11-" in text
    assert "wrangler deploy" not in text and "npx wrangler" not in text
    for ban in ("site/", "ningún workflow", "ninguna credencial", "ningún agente"):
        assert ban in text


def test_registry_tiene_la_seccion_de_la_pasada() -> None:
    assert "## Pasada local del piloto (#512)" in REGISTRY.read_text(encoding="utf-8")


def test_orden_de_subir_paquetes_la_acepta_el_parser() -> None:
    """Historia #652: la orden del runbook pasa por el analizador del CLI (lección de #512)."""
    lines = [
        line
        for line in runbook_text().splitlines()
        if line.startswith("uv run") and "datos-privados subir-paquetes" in line
    ]
    assert len(lines) == 1
    command = lines[0].replace("<ine>", "28043").replace(" [--municipio ...]", "")
    args = main._build_parser().parse_args(shlex.split(command)[5:])
    # #963: los comandos que publican o curan van envueltos por la guarda de tandas.
    assert inspect.unwrap(args.func) is main._datos_privados_subir_paquetes
    assert args.municipio == ["28043"]
