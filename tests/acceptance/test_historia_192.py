"""Historia #192: comando `dossier --tramo <id>` para un tramo aprobado a mano.

Entradas SINTÉTICAS: la fixture de #168 (`tests/fixtures/candidatos_revision/`): `aprobado`
(vigente, nota real), `rechazado`, `propuesto`, `caducado` (aprobación con otra huella sin
caducar en la nota), `sin_revision` y una revisión huérfana. Sin red ni PostGIS.
"""

import dataclasses
import json
import re
import shutil
import socket
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

import parcel_intel.application.generate_dossier as generate_dossier
from parcel_intel.adapters.comparison_files import (
    CachedComparisonImageReader,
    JsonComparisonManifestReader,
)
from parcel_intel.adapters.curated_candidates import (
    CuratedCandidateInventoryFiles,
    CuratedCandidateReviewFiles,
)
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.adapters.curated_normative import CuratedNormativeCatalogFile
from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateReader
from parcel_intel.adapters.published_layers.trail_geometry_source import (
    PublishedTrailGeometrySource,
)
from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.application.compute_inventory_official_width import (
    ComputeInventoryOfficialWidthUseCase,
)
from parcel_intel.application.generate_dossier import GenerateDossierUseCase
from parcel_intel.cli import main
from parcel_intel.domain.dossier_checks import RULE_BANNED_WORD, DossierViolation
from tests.fixtures.candidatos_revision import generar
from tests.fixtures.dossier import comparacion, ficha

pytestmark = pytest.mark.acceptance

INE = generar.INE
FIXTURE = Path(generar.DIRECTORY)
CANDIDATES = generar.candidates()
APPROVED_ID = CANDIDATES["aprobado"].candidate_id
DATE = date(2026, 11, 28)
REPO = Path(__file__).resolve().parents[2]


def _inputs(base: Path, note: str | None = None) -> tuple[Path, Path]:
    comparacion.write_inputs(base, CANDIDATES["aprobado"])  # imágenes de #193
    entrada = base / "candidatos"
    curated = base / "curated"
    shutil.copytree(FIXTURE / "candidatos", entrada)
    shutil.copytree(FIXTURE / "curated", curated)
    ficha.write_ficha_inputs(base)
    if note is not None:
        path = curated / INE / "revision.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        for review in document["revisiones"]:
            if review["candidate_id"] == APPROVED_ID:
                review["review_note"] = note
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return entrada, curated


def _run(base: Path, tramos: Sequence[str], *, note: str | None = None) -> tuple[int, Path]:
    entrada, curated = _inputs(base, note)
    salida = base / "salida"
    args = ["dossier", "--entrada", str(entrada), "--curated", str(curated)]
    args += ["--salida", str(salida)]
    args += ["--comparacion", str(base / "comparacion"), "--cache", str(base / "raw")]
    args += ficha.ficha_args(base)
    for tramo in tramos:
        args += ["--tramo", tramo]
    parsed = main._build_parser().parse_args(args)
    code: int = parsed.func(parsed)
    return code, salida


def _files(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def test_ca1_tramo_aprobado_vigente_genera_el_html(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un tramo con aprobación vigente (huella igual a la actual) y revisión sin marca
    de prueba, cuando ejecuto `dossier --tramo <id>`, entonces se escribe
    `data/derived/dossier/<ine>/<id>.html` con el dossier de #190 (cabecera, ficha, aviso
    fijo, procedencia) y el comando sale con 0."""
    code, salida = _run(tmp_path, [APPROVED_ID])
    assert code == 0
    assert _files(salida) == [f"{INE}/{APPROVED_ID}.html"]
    html = (salida / INE / f"{APPROVED_ID}.html").read_text(encoding="utf-8")
    assert "Paso Común" in html and "https://pasocomun.org/" in html
    for title in ("Ficha de evidencia", "Aviso", "Procedencia y atribuciones"):
        assert title in html
    assert APPROVED_ID not in html  # el candidate_id no entra en el HTML


def test_ca1_ruta_por_defecto_es_data_derived_dossier() -> None:
    parsed = main._build_parser().parse_args(["dossier", "--tramo", APPROVED_ID])
    assert parsed.salida == Path("data/derived/dossier")
    assert parsed.municipio == "28043"


@pytest.mark.parametrize(
    ("role", "reason"),
    [
        ("propuesto", "propuesto"),
        ("rechazado", "rechazado"),
        ("caducado", "caducada"),
        ("sin_revision", "propuesto"),
    ],
)
def test_ca2_tramos_no_aprobados_vigentes_fallan(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], role: str, reason: str
) -> None:
    """Dado un `--tramo` propuesto, rechazado, con aprobación caducada (la huella no
    coincide), huérfano o inexistente, cuando ejecuto el comando, entonces sale con 1, el
    mensaje indica el motivo con el `candidate_id` y no se escribe fichero para él."""
    candidate_id = CANDIDATES[role].candidate_id
    code, salida = _run(tmp_path, [candidate_id])
    err = capsys.readouterr().err
    assert code == 1
    assert candidate_id in err and reason in err
    assert _files(salida) == []


def test_ca2_huerfano_e_inexistente(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    orphan = generar.orphan_id()
    missing = "0123456789abcdef"
    code, salida = _run(tmp_path, [orphan, missing])
    err = capsys.readouterr().err
    assert code == 1
    assert f"{orphan}: revisión huérfana" in err
    assert f"{missing}: no existe" in err
    assert _files(salida) == []


def test_ca3_revision_de_prueba_se_niega(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un tramo aprobado vigente cuya `review_note` contiene la marca de prueba,
    cuando ejecuto el comando, entonces sale con 1, explica que la revisión es provisional
    y no se escribe nada."""
    for note in ("Aprobación provisional de prueba.", "REVISIÓN PROVISIONAL", "es de Prueba"):
        code, salida = _run(tmp_path / re.sub(r"\W", "", note), [APPROVED_ID], note=note)
        err = capsys.readouterr().err
        assert code == 1
        assert "provisional" in err and APPROVED_ID in err
        assert note not in err  # nunca la review_note
        assert _files(salida) == []


class _RecordingSink:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    def write(self, municipality_code: str, candidate_id: str, html: str) -> str:
        self.calls.append((municipality_code, candidate_id, html))
        return f"{municipality_code}/{candidate_id}.html"


def _use_case(base: Path, sink: _RecordingSink) -> GenerateDossierUseCase:
    entrada, curated = _inputs(base)
    return GenerateDossierUseCase(
        candidates=GeoJsonCutCandidateReader(entrada),
        reviews=CuratedCandidateReviewFiles(curated),
        comparisons=JsonComparisonManifestReader(base / "comparacion"),
        image_bytes=CachedComparisonImageReader(base / "raw"),
        sink=sink,
        inventory=CuratedCandidateInventoryFiles(curated),
        connections=ComputeInventoryConnectionsUseCase(
            PublishedTrailGeometrySource(base / "publicado")
        ),
        official_width=ComputeInventoryOfficialWidthUseCase(
            CuratedLegalWidthCatalog(base / "anchuras"),
            CuratedNormativeCatalogFile(ficha.NORMATIVE_DIR),
        ),
    )


def test_ca4_infracciones_de_texto_no_escriben(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado un dossier para el que `check_dossier` (#191) devuelve infracciones, cuando
    ejecuto el comando, entonces sale con 1, nombra las reglas incumplidas (no el texto
    ofensivo) y no se escribe el fichero (se comprueba antes de escribir, con un sink doble
    que registra llamadas)."""
    monkeypatch.setattr(
        generate_dossier,
        "check_dossier",
        lambda html, forbidden=(): (DossierViolation(RULE_BANNED_WORD, 1, "secreto"),),
    )
    sink = _RecordingSink()
    result = _use_case(tmp_path, sink).execute(INE, [APPROVED_ID], DATE)
    assert sink.calls == []
    (outcome,) = result.outcomes
    assert outcome.path is None and outcome.reason is not None
    assert RULE_BANNED_WORD in outcome.reason
    assert "secreto" not in outcome.reason


def test_ca5_lote_con_un_fallo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Dado un lote con varios `--tramo` donde uno falla, cuando ejecuto el comando,
    entonces los demás se escriben, el que falla no, y el comando sale con 1 con un resumen
    por tramo (generado / fallido)."""
    proposed = CANDIDATES["propuesto"].candidate_id
    code, salida = _run(tmp_path, [proposed, APPROVED_ID])
    captured = capsys.readouterr()
    assert code == 1
    assert _files(salida) == [f"{INE}/{APPROVED_ID}.html"]
    assert f"generado {APPROVED_ID}" in captured.out
    assert f"fallido {proposed}" in captured.err
    assert "1 generados, 1 fallidos" in captured.err


def test_ca6_fecha_inyectada_y_salida_reproducible(tmp_path: Path) -> None:
    """Dada una fecha inyectada, cuando se genera el dossier, entonces el HTML contiene esa
    fecha y dos ejecuciones con la misma entrada producen ficheros idénticos byte a byte;
    el caso de uso no importa `datetime.now`/`date.today` (el reloj solo está en `cli/`)."""
    first, second = _RecordingSink(), _RecordingSink()
    _use_case(tmp_path / "a", first).execute(INE, [APPROVED_ID], DATE)
    _use_case(tmp_path / "b", second).execute(INE, [APPROVED_ID], DATE)
    assert first.calls and first.calls == second.calls
    assert "28 de noviembre de 2026" in first.calls[0][2] or "2026-11-28" in first.calls[0][2]
    source = Path(generate_dossier.__file__).read_text(encoding="utf-8")
    assert not re.search(r"datetime\.now|date\.today|\.utcnow|\btime\.time", source)
    assert "import datetime" not in source


def test_ca6_el_comando_inyecta_la_fecha_del_reloj(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "_today", lambda: date(2031, 1, 2))
    code, salida = _run(tmp_path, [APPROVED_ID])
    html = (salida / INE / f"{APPROVED_ID}.html").read_text(encoding="utf-8")
    assert code == 0
    assert "2031" in html


@pytest.mark.parametrize("tramos", [[APPROVED_ID], ["0123456789abcdef"], []])
def test_ca7_recordatorio_en_stderr_siempre(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], tramos: list[str]
) -> None:
    """Cuando el comando termina (con éxito o no), entonces imprime en stderr el
    recordatorio de que el dossier no es un dictamen y solo debe entregarse tras revisión
    humana real."""
    _run(tmp_path, tramos)
    err = capsys.readouterr().err
    assert "no es un dictamen" in err and "revisión humana real" in err


def test_ca8_sin_red_ni_base_y_solo_escribe_en_salida(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dado cualquier `--tramo`, cuando el comando corre, entonces no hace ninguna llamada
    de red ni consulta la base y no escribe nada fuera de `--salida` (en particular, nada
    en `site/`)."""

    def _no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("el comando no debe usar red")

    monkeypatch.setattr(socket, "socket", _no_network)
    monkeypatch.setattr(socket, "create_connection", _no_network)
    monkeypatch.setattr(main, "get_connection", _no_network)
    site_before = _files(REPO / "site")
    code, salida = _run(tmp_path, [APPROVED_ID])
    assert code == 0
    # Fuera de las entradas copiadas y de `--salida`, no hay nada en tmp_path.
    outside = [
        p
        for p in _files(tmp_path)
        if not p.startswith(
            ("salida/", "candidatos/", "curated/", "comparacion/", "raw/", "publicado/")
        )
    ]
    assert outside == []
    assert _files(salida) == [f"{INE}/{APPROVED_ID}.html"]
    assert _files(REPO / "site") == site_before


def test_ca9_claude_md_documenta_el_comando() -> None:
    """`CLAUDE.md` documenta el comando (opciones, ruta, negativa ante revisión de prueba)
    y `lint-imports` y `mypy` siguen en verde."""
    text = (REPO / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "main dossier --tramo" in text
    for fragment in ("data/derived/dossier", "--salida", "provisional", "--municipio"):
        assert fragment in text


def test_sin_tramo_sale_con_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, salida = _run(tmp_path, [])
    assert code == 1
    assert _files(salida) == []
    assert dataclasses.is_dataclass(generate_dossier.DossierOutcome)
