"""Historia #708 — los importadores de decisiones corren en el workflow del repo privado con las
huellas de los paquetes (hija A1 de #707; ADR 0127).

Todo por la CLI, con `--curated` y las entradas en `tmp_path` o en las fixtures (lección de
#315), sin red (`no_network`). El `indice.json` se escribe a partir de las huellas del fichero
interno de candidatos de #168, con la forma de `indice_paquetes@1`.
"""

import copy
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.candidate_review import (
    CandidateReviewSet,
    ReviewerRoster,
    fingerprints_of,
    reconcile,
    resolve_reviews,
)
from parcel_intel.domain.evidence_package import (
    EVIDENCE_INDEX_SCHEMA,
    INDEX_ORDER_TEXT,
    PACKAGE_NOTICE,
    package_document_problems,
)
from tests.acceptance import test_historia_658 as campo
from tests.fixtures.backoffice.exportaciones import generar_exportaciones as gen
from tests.fixtures.backoffice_indicios.generar import write_published
from tests.fixtures.candidatos_revision import generar as revision
from tests.fixtures.indicios_revision import INE as CAMPO_INE
from tests.network_guard import no_network

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CANDIDATES = ROOT / "tests" / "fixtures" / "candidatos_revision" / "candidatos"
EXPORTS = ROOT / "tests" / "fixtures" / "backoffice" / "exportaciones"
INE = gen.INE
A, B = gen.REVIEWER_A, gen.REVIEWER_B
SENTINEL = "CENTINELA708"
PRIVATE = "murcialito/paso-comun-datos"


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in (*cli.PRIVATE_DATA_ENV_GUARD, "GITHUB_REPOSITORY"):
        monkeypatch.delenv(name, raising=False)
    with no_network():
        yield


def _index() -> dict[str, Any]:
    fingerprints = fingerprints_of(revision.report())
    return {
        "esquema": EVIDENCE_INDEX_SCHEMA,
        "aviso": PACKAGE_NOTICE,
        "municipio": INE,
        "metodo": "candidato_corte@1",
        "orden": INDEX_ORDER_TEXT,
        "candidatos": [
            {
                "candidate_id": candidate_id,
                "candidate_sha256": sha,
                "fichero": f"{candidate_id}.json",
                "puntuacion": 1,
                "sin_prioridad": None,
                "confianza": 0.5,
                "longitud_m": 10.0,
                "condiciones": ["dentro_de_cierre"],
            }
            for candidate_id, sha in fingerprints.entries
        ],
    }


def _write_index(root: Path, document: object | bytes, ine: str = INE) -> Path:
    directory = root / ine
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "indice.json"
    if isinstance(document, bytes):
        path.write_bytes(document)
    else:
        path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return root


def _tree(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(p.relative_to(directory)): p.read_bytes() if p.is_file() else b"<dir>"
        for p in sorted(directory.rglob("*"))
    }


def _decisions(curated: Path, *source: str) -> int:
    curated.mkdir(parents=True, exist_ok=True)
    (curated / "revisoras.json").write_text(
        json.dumps({"revisoras": [A, B], "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )
    parsed = cli._build_parser().parse_args(
        [
            "importar-decisiones",
            "--municipio",
            INE,
            "--entrada",
            str(EXPORTS / "doble.json"),
            "--curated",
            str(curated),
            *source,
        ]
    )
    code: int = parsed.func(parsed)
    return code


# --- CA1 ---------------------------------------------------------------------------------------


def test_ca1_decisiones_dan_los_mismos_bytes_con_fichero_interno_y_con_indice(
    tmp_path: Path,
) -> None:
    """CA1. Dados un fichero interno de candidatos y el `indice.json` de `paquete-evidencia`
    generado de ese fichero, y una `exportacion@1` con huellas vigentes, `importar-decisiones`
    escribe byte a byte lo mismo con `--entrada-candidatos` que con `--paquetes-candidatos`."""
    packages = _write_index(tmp_path / "paquetes", _index())
    assert _decisions(tmp_path / "a", "--entrada-candidatos", str(CANDIDATES)) == 0
    assert _decisions(tmp_path / "b", "--paquetes-candidatos", str(packages)) == 0
    written = _tree(tmp_path / "a")
    assert any(name.endswith(f"{A}.json") for name in written)
    assert written == _tree(tmp_path / "b")


def test_ca1_campo_da_los_mismos_bytes_con_fichero_interno_y_con_indice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dados un fichero interno de candidatos y el `indice.json` de ese fichero, y una
    `exportacion_campo@1` con huellas vigentes, `importar-campo` escribe byte a byte lo mismo con
    `--entrada-candidatos` que con `--paquetes-candidatos`."""
    packages = _write_index(tmp_path / "paquetes", _index(), CAMPO_INE)
    entry = campo._entry(tmp_path)
    write_published(tmp_path / "pub")
    results = []
    for name, source in (
        ("a", ("--entrada-candidatos", str(CANDIDATES))),
        ("b", ("--paquetes-candidatos", str(packages))),
    ):
        curated = tmp_path / name / "campo"
        parsed = cli._build_parser().parse_args(
            [
                "importar-campo",
                "--municipio",
                CAMPO_INE,
                "--entrada",
                str(entry),
                "--curated",
                str(curated),
                "--publicado",
                str(tmp_path / "pub"),
                *source,
            ]
        )
        assert (parsed.func(parsed), capsys.readouterr().err) == (0, "")
        results.append(_tree(curated))
    assert results[0] and results[0] == results[1]


# --- CA2 ---------------------------------------------------------------------------------------


def _changed(change: Callable[[dict[str, Any]], None]) -> bytes:
    document = copy.deepcopy(_index())
    change(document)
    return json.dumps(document).encode()


def _case(name: str) -> bytes:
    document = _index()
    if name == "esquema":
        return _changed(lambda d: d.update(esquema=SENTINEL))
    if name == "municipio_ajeno":
        return _changed(lambda d: d.update(municipio="28099"))
    if name == "id_repetido":
        return _changed(lambda d: d["candidatos"].append(dict(d["candidatos"][0])))
    if name == "huella_mal_formada":
        return _changed(lambda d: d["candidatos"][0].update(candidate_sha256=SENTINEL))
    if name == "huella_en_mayusculas":
        sha = document["candidatos"][0]["candidate_sha256"].upper()
        return _changed(lambda d: d["candidatos"][0].update(candidate_sha256=sha))
    if name == "clave_repetida":
        text = json.dumps(document)
        return text.replace(
            '"municipio": ', f'"municipio": "{SENTINEL}", "municipio": ', 1
        ).encode()
    if name == "demasiado_grande":
        return json.dumps(document).encode() + b" " * 2_000_001
    if name == "no_utf8":
        return b"\xff\xfe" + SENTINEL.encode()
    raise AssertionError(name)


@pytest.mark.parametrize(
    "name",
    [
        "esquema",
        "municipio_ajeno",
        "id_repetido",
        "huella_mal_formada",
        "huella_en_mayusculas",
        "clave_repetida",
        "demasiado_grande",
        "no_utf8",
    ],
)
def test_ca2_indice_no_valido_falla_sin_escribir_y_sin_repetir_valores(
    name: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un `indice.json` con el esquema mal, el `municipio` de otro, un id repetido, una
    huella mal formada, una clave duplicada o más de 2.000.000 bytes, el municipio falla sin
    escribir y ningún mensaje repite un valor del fichero."""
    packages = _write_index(tmp_path / "paquetes", _case(name))
    curated = tmp_path / "curated"
    assert _decisions(curated, "--paquetes-candidatos", str(packages)) == 1
    captured = capsys.readouterr()
    assert f"FALLO {INE}: huellas de candidatos no válidas: " in captured.err
    assert SENTINEL not in captured.err + captured.out
    assert not (curated / INE).exists()


def test_ca2_sin_indice_es_sin_huellas(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA2 (complemento). Sin `indice.json` el municipio falla con «sin huellas de candidatos»
    y sin escribir."""
    curated = tmp_path / "curated"
    assert _decisions(curated, "--paquetes-candidatos", str(tmp_path / "vacio")) == 1
    assert f"FALLO {INE}: sin huellas de candidatos" in capsys.readouterr().err
    assert not (curated / INE).exists()


# --- CA3 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("command", ["importar-decisiones", "importar-campo"])
def test_ca3_las_dos_fuentes_a_la_vez_salen_con_1_sin_leer(
    command: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. Dados `--entrada-candidatos` y `--paquetes-candidatos` a la vez, el comando sale con
    1 sin leer nada."""

    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("no debe construir nada")

    for name in ("build_import_decisions", "build_import_field_checks"):
        monkeypatch.setattr(cli, name, forbidden)
    parsed = cli._build_parser().parse_args(
        [
            command,
            "--municipio",
            INE,
            "--entrada",
            str(tmp_path / "x.json"),
            "--entrada-candidatos",
            str(CANDIDATES),
            "--paquetes-candidatos",
            str(tmp_path),
        ]
    )
    assert parsed.func(parsed) == 1
    assert cli.CANDIDATE_SOURCES_CLASH in capsys.readouterr().err


# --- CA4 ---------------------------------------------------------------------------------------

IMPORTERS = (
    ("importar-decisiones", cli.IMPORT_DECISIONS_REFUSAL),
    ("importar-decisiones-indicios", cli.IMPORT_INDICIO_DECISIONS_REFUSAL),
    ("importar-campo", cli.IMPORT_FIELD_CHECKS_REFUSAL),
)


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
@pytest.mark.parametrize(
    "repository",
    [None, "murcialito/paso-comun", "Murcialito/paso-comun-datos", " murcialito/paso-comun-datos"],
)
def test_ca4_los_importadores_se_niegan_salvo_en_el_repo_privado_exacto(
    variable: str,
    repository: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA4. Dadas `CI` o `GITHUB_ACTIONS` definidas y `GITHUB_REPOSITORY` ausente,
    `murcialito/paso-comun`, `Murcialito/paso-comun-datos` o ` murcialito/paso-comun-datos`, los
    tres importadores se niegan sin leer. Con el valor exacto siguen. `datos-privados
    subir-paquetes` y `avisos` se siguen negando con el valor exacto."""
    monkeypatch.setenv(variable, "true")
    if repository is not None:
        monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    missing = tmp_path / "no-existe.json"
    for command, refusal in IMPORTERS:
        parsed = cli._build_parser().parse_args(
            [command, "--municipio", INE, "--entrada", str(missing)]
        )
        assert parsed.func(parsed) == 1
        assert capsys.readouterr().err == refusal + "\n"
    # Con el valor exacto el importador pasa la guarda (y falla después por la entrada ausente).
    monkeypatch.setenv("GITHUB_REPOSITORY", PRIVATE)
    for command, refusal in IMPORTERS:
        parsed = cli._build_parser().parse_args(
            [
                command,
                "--municipio",
                INE,
                "--entrada",
                str(missing),
                "--curated",
                str(tmp_path / "curated" / command),
            ]
        )
        parsed.func(parsed)
        assert refusal not in capsys.readouterr().err
    # Siguen cerrados aunque el repositorio sea el privado.
    upload = cli._build_parser().parse_args(
        ["datos-privados", "subir-paquetes", "--municipio", INE]
    )
    assert upload.func(upload) == 1
    assert capsys.readouterr().err == cli.PRIVATE_UPLOAD_REFUSAL + "\n"
    notices = cli._build_parser().parse_args(["avisos", "listar"])
    assert notices.func(notices) == 1
    assert capsys.readouterr().err == cli.NOTICES_REFUSAL + "\n"


# --- CA5 ---------------------------------------------------------------------------------------


def test_ca5_el_nucleo_compartido_da_los_mismos_estados_que_reconcile() -> None:
    """CA5. `reconcile` da el mismo `CandidateReviewState` que antes en toda la suite existente:
    el núcleo compartido no cambia ningún estado; aquí, `resolve_reviews` y `reconcile` coinciden
    candidato a candidato sobre la fixture de #168."""
    report = revision.report()
    reviews = CandidateReviewSet(roster=ReviewerRoster((A, B)))
    state = reconcile(report, reviews)
    resolved = resolve_reviews(fingerprints_of(report), reviews)
    assert [
        (c.candidate.candidate_id, c.fingerprint, c.status, c.mode) for c in state.candidates
    ] == [(r.candidate_id, r.fingerprint, r.status, r.mode) for r in resolved]
    assert package_document_problems(_index(), "indice") == ()
