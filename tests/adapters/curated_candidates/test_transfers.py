"""Ficheros de traslado de revisiones (historia #847, ADR 0148). Datos sintéticos."""

import json
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_candidates import CuratedCandidateReviewFiles
from parcel_intel.adapters.curated_candidates.transfers import (
    CuratedReviewTransferFiles,
    file_name,
    parse_transfer_file,
    read_transfers,
    transfer_document,
)
from parcel_intel.adapters.curated_field_checks.files import CuratedFieldCheckFiles
from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.domain.review_transfer import NoTransfer, ReviewTransfer, ReviewTransferFile
from parcel_intel.ports.errors import (
    CandidateReviewFileError,
    IndicioReviewFileError,
    ReviewTransferFileError,
)

INE = "28043"
TRANSFER = ReviewTransfer(
    "indicios", "a000000000000001", "c000000000000001", "1" * 64,
    "b000000000000001", "d000000000000001", "2" * 64, 0.9,
)  # fmt: skip


def _file(collection: str = "indicios", **changes: Any) -> ReviewTransferFile:
    transfers = (TRANSFER,) if collection == "indicios" else ()
    values: dict[str, Any] = {
        "collection": collection,
        "municipality_code": INE,
        "date": "2026-12-21",
        "origin_criterion": "discrepancia_trazados v4",
        "target_criterion": "discrepancia_trazados v5",
        "threshold": 0.5,
        "commit": "a" * 40,
        "previous_candidates": "data/derived/candidatos/anterior",
        "transfers": transfers,
        "no_transfers": (
            NoTransfer(collection, "a000000000000002", "ambiguo_varios_destinos",  # type: ignore[arg-type]
                       ("b000000000000002", "b000000000000003")),
        ),
    }  # fmt: skip
    values.update(changes)
    return ReviewTransferFile(**values)


def test_ida_y_vuelta_y_nombre_por_fecha_y_criterio(tmp_path: Path) -> None:
    document = _file()
    sink = CuratedReviewTransferFiles(tmp_path)
    written = sink.write(document)
    assert written == "indicios/28043/traslados/2026-12-21-discrepancia_trazados-v5.json"
    assert file_name(document) == "2026-12-21-discrepancia_trazados-v5.json"
    text = (tmp_path / written).read_text(encoding="utf-8")
    parsed = parse_transfer_file(text, "indicios", INE, file_name(document))
    assert parsed == document
    assert json.loads(text) == transfer_document(document)
    assert read_transfers(tmp_path / "indicios" / INE, "indicios", INE) == (TRANSFER,)


def test_nunca_se_edita_un_fichero_existente(tmp_path: Path) -> None:
    sink = CuratedReviewTransferFiles(tmp_path)
    sink.write(_file())
    with pytest.raises(ReviewTransferFileError, match="nunca se edita"):
        sink.write(_file())


def test_candidatos_sin_indicios(tmp_path: Path) -> None:
    transfer = ReviewTransfer(
        "candidatos", "a000000000000001", None, "1" * 64, "b000000000000001", None, "2" * 64, 1.0
    )
    document = _file("candidatos", transfers=(transfer,))
    CuratedReviewTransferFiles(tmp_path).write(document)
    (path,) = (tmp_path / "candidatos" / INE / "traslados").iterdir()
    entry = json.loads(path.read_text(encoding="utf-8"))["traslados"][0]
    assert "origen_indicio" not in entry and "destino_indicio" not in entry
    reviews = CuratedCandidateReviewFiles(tmp_path / "candidatos").reviews(INE)
    assert reviews.transfers == (transfer,)


@pytest.mark.parametrize(
    ("path", "value", "reason"),
    [
        (["traslados", 0, "huella_destino"], "SECRETO", "huella está mal formada"),
        (["traslados", 0, "huella_destino"], 7, "huella está mal formada"),
        (["sin_traslado", 0, "motivo"], "SECRETO", "motivo de sin_traslado es desconocido"),
        (["traslados", 0, "destino"], "SECRETO", "id no cumple el formato"),
        (["metodo"], "SECRETO", "metodo no es"),
        (["fecha"], "2026-12-22", "no empieza por su fecha"),
        (["procedencia", "candidatos_anteriores"], "/Users/SECRETO path", "procedencia"),
    ],
)
def test_motivos_fijos_sin_valores(
    tmp_path: Path, path: list[str | int], value: object, reason: str
) -> None:
    document: Any = transfer_document(_file())
    target = document
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    directory = tmp_path / "indicios" / INE / "traslados"
    directory.mkdir(parents=True)
    (directory / "2026-12-21-discrepancia_trazados-v5.json").write_text(
        json.dumps(document), encoding="utf-8"
    )
    with pytest.raises(IndicioReviewFileError) as error:
        CuratedIndicioReviewFiles(tmp_path / "indicios", tmp_path / "revisoras.json").reviews(INE)
    assert reason in error.value.detail
    assert "SECRETO" not in error.value.detail


def test_clave_desconocida_y_nombre_no_valido(tmp_path: Path) -> None:
    document: Any = transfer_document(_file())
    document["nota"] = "SECRETO"
    directory = tmp_path / INE / "traslados"
    directory.mkdir(parents=True)
    (directory / "2026-12-21-x.json").write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ReviewTransferFileError) as error:
        read_transfers(tmp_path / INE, "indicios", INE)
    assert "SECRETO" not in error.value.detail
    (directory / "2026-12-21-x.json").unlink()
    (directory / "SECRETO.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ReviewTransferFileError) as error:
        read_transfers(tmp_path / INE, "indicios", INE)
    assert "SECRETO" not in error.value.detail


def test_campo_lee_los_traslados_de_las_dos_colecciones(tmp_path: Path) -> None:
    curated = tmp_path / "curated"
    CuratedReviewTransferFiles(curated).write(_file())
    field = curated / "campo" / INE
    field.mkdir(parents=True)
    (field / "ana.json").write_text(
        json.dumps({"formato": "campo@1", "municipio": INE, "comprobaciones": []}),
        encoding="utf-8",
    )
    checks = CuratedFieldCheckFiles(curated / "campo").checks(INE)
    assert checks.transfers == (TRANSFER,)


def test_lector_de_candidatos_convierte_el_error(tmp_path: Path) -> None:
    directory = tmp_path / INE / "traslados"
    directory.mkdir(parents=True)
    (directory / "2026-12-21-x.json").write_text("no es json", encoding="utf-8")
    with pytest.raises(CandidateReviewFileError):
        CuratedCandidateReviewFiles(tmp_path).reviews(INE)
