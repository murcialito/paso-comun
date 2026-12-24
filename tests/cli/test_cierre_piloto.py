"""`cierre-piloto` (historia #960): cifras agregadas de revisión y validación, sin ids."""

import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.validation_cases.congelacion import versiones
from parcel_intel.cli import main
from tests.fixtures.backoffice_indicios.generar import write_published
from tests.fixtures.candidatos_doble import generar as doble
from tests.fixtures.candidatos_revision import generar as revision
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    review_entry,
    write_reviews,
)
from tests.network_guard import no_network

ROOT = Path(__file__).resolve().parents[2]
CANDIDATES = ROOT / "tests" / "fixtures" / "candidatos_revision" / "candidatos"
CANDIDATE_CURATED = ROOT / "tests" / "fixtures" / "candidatos_doble" / "curated"
INE = doble.INE
A, B = doble.REVIEWER_A, doble.REVIEWER_B

FORBIDDEN = (
    re.compile(r"\b[0-9a-f]{16}(?:-\d+)?\b"),  # ids de tramo y de candidato, huellas
    re.compile(r"\b[0-9a-f]{64}\b"),
    re.compile(r"revisora-sintetica|murcialito"),
    re.compile(r"\b\d{2}\.\d{3,}\b"),  # coordenadas decimales
    re.compile(r"\b[0-9A-Z]{14}(?:[0-9A-Z]{6})?\b(?<![0-9]{14})"),  # referencia catastral
    re.compile(r"Cordel|Vereda|Colada", re.IGNORECASE),  # nombres de vía
)


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in main.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


def _cli(*argv: str) -> int:
    args = main._build_parser().parse_args(list(argv))
    with no_network():
        code: int = args.func(args)
    return code


def _indicios(tmp_path: Path) -> Path:
    """Tres tramos del fixture: uno aprobado por las dos revisoras, uno rechazado por las
    dos y uno con una sola aprobación (propuesto). Devuelve la raíz de `curated/indicios`."""
    write_published(tmp_path / "pub")
    _candidates(tmp_path)
    root = tmp_path / "curated" / "indicios"
    for user in (A, B):
        write_reviews(
            root,
            user,
            [
                review_entry(ID_A, INDICIO_AB, user),
                review_entry(
                    ID_B, INDICIO_AB, user, review="rechazado", note="Se ve el paso abierto."
                ),
            ]
            + ([review_entry(ID_D, INDICIO_D, user)] if user == A else []),
        )
    return root


def _candidates(tmp_path: Path, orphan: bool = False) -> Path:
    """`curated/candidatos` de la fixture de doble revisión, sin la huérfana salvo `orphan`."""
    root = tmp_path / "curated" / "candidatos"
    shutil.copytree(CANDIDATE_CURATED, root)
    if not orphan:
        path = root / INE / "revisiones" / f"{A}.json"
        document = json.loads(path.read_text(encoding="utf-8"))
        document["revisiones"] = [
            r for r in document["revisiones"] if r["candidate_id"] != revision.orphan_id()
        ]
        path.write_text(json.dumps(document), encoding="utf-8")
    return root


def _args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "cierre-piloto",
        "--municipio",
        INE,
        "--curated-indicios",
        str(tmp_path / "curated" / "indicios"),
        "--curated-candidatos",
        str(tmp_path / "curated" / "candidatos"),
        "--revisoras",
        str(tmp_path / "curated" / "candidatos" / "revisoras.json"),
        "--publicado",
        str(tmp_path / "pub"),
        "--revisables",
        str(tmp_path / "sin_revisables"),
        "--entrada",
        str(CANDIDATES),
        "--comparacion",
        str(tmp_path / "sin_comparacion"),
        "--prioridad",
        str(tmp_path / "sin_prioridad"),
        "--casos",
        str(ROOT / "docs" / "validacion" / "casos.json"),
        "--medicion",
        str(tmp_path / "medicion.json"),
        *extra,
    ]


def _resumen(capsys: pytest.CaptureFixture[str], command: str, *argv: str) -> dict[str, int]:
    capsys.readouterr()
    assert _cli(command, "--municipio", INE, *argv) in (0, 1)
    out = capsys.readouterr().out
    line = next(item for item in out.splitlines() if item.startswith(f"resumen {INE}:"))
    return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}


def _rows(out: str) -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for line in out.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("|") and cells[0] == INE:
            rows[cells[1]] = cells[2:]
    return rows


def test_cifras_iguales_a_los_resumen_de_origen(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    indicios = _indicios(tmp_path)
    ind = _resumen(
        capsys,
        "revision-indicios",
        "--publicado",
        str(tmp_path / "pub"),
        "--curated",
        str(indicios),
        "--revisoras",
        str(tmp_path / "curated" / "candidatos" / "revisoras.json"),
        "--revisables",
        str(tmp_path / "sin_revisables"),
    )
    cand = _resumen(
        capsys,
        "revision-candidatos",
        "--curated",
        str(tmp_path / "curated" / "candidatos"),
        "--entrada",
        str(CANDIDATES),
        "--comparacion",
        str(tmp_path / "sin_comparacion"),
        "--prioridad",
        str(tmp_path / "sin_prioridad"),
    )
    capsys.readouterr()
    code = _cli(*_args(tmp_path))
    out = capsys.readouterr().out
    rows = _rows(out)
    assert code in (0, 1)
    for name, resumen, total in (
        ("tramos", ind, ind["tramos"]),
        ("candidatos", cand, 5),
    ):
        total_cell, proposed, approved, rejected, stale, dispute, precision = rows[name]
        assert [int(x) for x in (total_cell, proposed, approved, rejected, stale, dispute)] == [
            total,
            resumen["propuestos"],
            resumen["aprobados"],
            resumen["rechazados"],
            resumen["caducados"],
            resumen["en_disputa"],
        ]
        reviewed = resumen["aprobados"] + resumen["rechazados"]
        expected = f"{resumen['aprobados'] / reviewed * 100:.1f} %" if reviewed else "n/d"
        assert precision == expected


def test_la_salida_no_lleva_ids_ni_nombres(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _indicios(tmp_path)
    salida = tmp_path / "cierre.md"
    _cli(*_args(tmp_path, "--salida", str(salida)))
    out = capsys.readouterr().out
    assert out and salida.read_text(encoding="utf-8") == out
    for pattern in FORBIDDEN:
        assert not pattern.search(out), pattern.pattern


def test_municipio_sin_nada_sale_con_ceros_y_nd(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _indicios(tmp_path)
    code = _cli(*_args(tmp_path, "--municipio", "28999"))
    out = capsys.readouterr().out
    assert code == 0
    assert "| 28999 | tramos | 0 | 0 | 0 | 0 | 0 | 0 | n/d |" in out
    assert "| 28999 | candidatos | 0 | 0 | 0 | 0 | 0 | 0 | n/d |" in out


def test_huerfana_bloqueante_sale_con_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _indicios(tmp_path)
    _candidates(tmp_path / "otro", orphan=True)
    args = _args(tmp_path)
    args[args.index("--curated-candidatos") + 1] = str(tmp_path / "otro" / "curated" / "candidatos")
    code = _cli(*args)
    out, err = capsys.readouterr()
    assert code == 1 and "|" not in out
    assert f"FALLO {INE}: revisión ilegible o no vigente" in err


def test_fichero_ilegible_sale_con_1_y_mensaje_fijo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    indicios = _indicios(tmp_path)
    (indicios / INE / "revisiones" / f"{A}.json").write_text("{no es json", encoding="utf-8")
    code = _cli(*_args(tmp_path))
    out, err = capsys.readouterr()
    assert code == 1
    assert f"FALLO {INE}: revisión ilegible o no vigente" in err
    assert "|" not in out and "no es json" not in err


def _medicion(path: Path, label: str | None) -> None:
    path.write_text(
        json.dumps(
            {
                "etiqueta": label,
                "casos_total": 6,
                "evaluables": {"total": 0},
                "no_evaluables": {"por_motivo": {"fuera_del_ambito": 4, "sin_geometria": 2}},
                "precision": {"candidatos_acertados": 0},
            }
        ),
        encoding="utf-8",
    )


def test_bloque_de_validacion_y_avisos(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _indicios(tmp_path)
    _cli(*_args(tmp_path))
    assert "no existe el informe de `medir-candidatos`" in capsys.readouterr().out
    current = versiones(ROOT / "docs" / "validacion")[-1].etiqueta
    _medicion(tmp_path / "medicion.json", current)
    _cli(*_args(tmp_path))
    out = capsys.readouterr().out
    assert f"Etiqueta del conjunto: {current}" in out
    for text in ("Casos totales: 6", "Evaluables: 0", "Fuera de ámbito: 4", "Sin trazado: 2"):
        assert text in out
    assert "otro conjunto" not in out
    _medicion(tmp_path / "medicion.json", "validacion-v0")
    _cli(*_args(tmp_path))
    assert "otro conjunto" in capsys.readouterr().out
