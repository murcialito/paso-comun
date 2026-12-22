"""CLI `trasladar-revisiones` (historia #847, ADR 0148) sobre ficheros sintéticos."""

import json
import sys
from pathlib import Path

import pytest

from parcel_intel.cli import main
from tests.fixtures import traslados as tr
from tests.fixtures.traslados import NEW_CRITERION, OLD_CRITERION, Spec

INE = tr.INE


def _run(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", ["parcel_intel.cli.main", "trasladar-revisiones", *argv])
    with pytest.raises(SystemExit) as exit_info:
        main.main()
    code = exit_info.value.code
    return code if isinstance(code, int) else 1


def _layer(root: Path, specs: list[Spec], criterion: str) -> None:
    directory = root / "discrepancias"
    directory.mkdir(parents=True)
    (directory / f"{INE}.geojson").write_text(
        json.dumps(tr.document(specs, criterion)), encoding="utf-8"
    )


def _discrepancies(root: Path, covered: tuple[str, ...] = ()) -> Path:
    """Informe interno de discrepancias nuevo, solo con los ids cubiertos por la red del IGN
    (#845, ADR 0151): `trasladar-revisiones` lo lee con --discrepancias."""
    from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyWriter
    from parcel_intel.domain.discrepancy_detection import criterion_label
    from parcel_intel.domain.discrepancy_report import CriterionChange, MunicipalDiscrepancyReport

    change = CriterionChange("discrepancia_trazados@3", (), (), road_covered_previous_ids=covered)
    report = MunicipalDiscrepancyReport(INE, criterion_label(), (), (), False, None, change)
    GeoJsonDiscrepancyWriter(root, publishable=False).write(report)
    return root


def test_escribe_el_traslado_y_lista_lo_que_no_se_traslada(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = [
        Spec("a000000000000001", "c000000000000001"),
        Spec("a000000000000002", "c000000000000002"),
    ]
    new = [Spec("b000000000000001", "d000000000000001", previous=("c000000000000001",))]
    _layer(tmp_path / "antes", old, OLD_CRITERION)
    _layer(tmp_path / "nuevo", new, NEW_CRITERION)
    curated = tmp_path / "curated"
    reviews = curated / "indicios" / INE / "revisiones"
    reviews.mkdir(parents=True)
    entries = []
    for item in tr.items(old):
        review = tr.review(item)
        entries.append(
            {
                "tramo": review.tramo_id,
                "indicio": review.indicio,
                "review": "aprobado",
                "reviewed_by": review.reviewed_by,
                "reviewed_at": review.reviewed_at.isoformat(),
                "huella_sha256": review.indicio_sha256,
            }
        )
    (reviews / "revisora-uno.json").write_text(
        json.dumps({"municipio": INE, "revisiones": entries}), encoding="utf-8"
    )
    code = _run(
        monkeypatch,
        "--municipio", INE,
        "--anterior-indicios", str(tmp_path / "antes"),
        "--anterior-revisables", str(tmp_path / "no-hay"),
        "--nuevo-indicios", str(tmp_path / "nuevo"),
        "--nuevo-revisables", str(tmp_path / "no-hay-2"),
        "--curated", str(curated),
        "--fecha", "2026-12-21",
        "--commit-anterior", "abcdef1",
        "--discrepancias", str(_discrepancies(tmp_path / "disc")),
    )  # fmt: skip
    assert code == 0
    out = capsys.readouterr().out
    assert "28043 indicios: 1 trasladados, 1 sin traslado (sin_pareja 1)" in out
    assert "sin traslado a000000000000002: sin_pareja" in out
    written = curated / "indicios" / INE / "traslados" / "2026-12-21-discrepancia_trazados-v4.json"
    document = json.loads(written.read_text(encoding="utf-8"))
    assert document["procedencia"]["commit_site_datos"] == "abcdef1"


def test_codigo_o_fecha_no_validos(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    base = ("--nuevo-indicios", str(tmp_path), "--nuevo-revisables", str(tmp_path))
    assert _run(monkeypatch, *base) == 1
    assert _run(monkeypatch, "--municipio", "123", *base) == 1
    assert _run(monkeypatch, "--municipio", INE, "--fecha", "ayer", *base) == 1


def test_motivo_cubierto_por_red_ign_y_fallo_sin_informe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#845 (ADR 0151): un indicio sin pareja cuyo id está en los cubiertos por la red del IGN
    sale con su motivo; sin informe de discrepancias del municipio, FALLO con mensaje fijo."""
    old = [Spec("a000000000000002", "c000000000000002")]
    _layer(tmp_path / "antes", old, OLD_CRITERION)
    _layer(tmp_path / "nuevo", [], NEW_CRITERION)
    curated = tmp_path / "curated"
    reviews = curated / "indicios" / INE / "revisiones"
    reviews.mkdir(parents=True)
    [item] = tr.items(old)
    review = tr.review(item)
    entry = {
        "tramo": review.tramo_id,
        "indicio": review.indicio,
        "review": "aprobado",
        "reviewed_by": review.reviewed_by,
        "reviewed_at": review.reviewed_at.isoformat(),
        "huella_sha256": review.indicio_sha256,
    }
    (reviews / "revisora-uno.json").write_text(
        json.dumps({"municipio": INE, "revisiones": [entry]}), encoding="utf-8"
    )
    base = (
        "--municipio", INE,
        "--anterior-indicios", str(tmp_path / "antes"),
        "--anterior-revisables", str(tmp_path / "no-hay"),
        "--nuevo-indicios", str(tmp_path / "nuevo"),
        "--nuevo-revisables", str(tmp_path / "no-hay-2"),
        "--curated", str(curated),
        "--fecha", "2026-12-22",
        "--commit-anterior", "abcdef1",
    )  # fmt: skip
    disc = _discrepancies(tmp_path / "disc", ("c000000000000002",))
    assert _run(monkeypatch, *base, "--discrepancias", str(disc)) == 0
    assert "sin traslado a000000000000002: cubierto_por_red_ign" in capsys.readouterr().out
    assert _run(monkeypatch, *base, "--discrepancias", str(tmp_path / "no-existe")) == 1
    assert "no hay informe de discrepancias nuevo" in capsys.readouterr().err
