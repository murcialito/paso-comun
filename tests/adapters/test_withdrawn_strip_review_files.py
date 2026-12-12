"""Lector del registro interno `curated/franjas/<ine>/retirados/` (historia #783, ADR 0138)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_strips import (
    CuratedStripReviewFiles,
    CuratedWithdrawnStripReviewFiles,
)
from parcel_intel.ports.errors import StripReviewFileError

INE = "28043"
SHA = "ab" * 32


def _entry(**changes: object) -> dict[str, object]:
    entry: dict[str, object] = {
        "pieza": "2804301,2-3",
        "trozo": 1,
        "review": "aprobado",
        "reviewed_by": "revisora-a",
        "reviewed_at": "2026-12-03T10:00:00+01:00",
        "huella_sha256": SHA,
    }
    return {**entry, **changes}


def _write(root: Path, entries: list[dict[str, object]], name: str = "revisora-a") -> Path:
    directory = root / INE / "retirados"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}.json"
    path.write_text(json.dumps({"municipio": INE, "retirados": entries}), encoding="utf-8")
    return path


def _reader(root: Path) -> CuratedWithdrawnStripReviewFiles:
    return CuratedWithdrawnStripReviewFiles(root, root / "revisoras.json")


def test_sin_directorio_no_hay_decisiones(tmp_path: Path) -> None:
    assert _reader(tmp_path).reviews(INE).reviews == ()


def test_lee_una_decision_con_id_con_coma(tmp_path: Path) -> None:
    _write(tmp_path, [_entry(), _entry(trozo=2, review="rechazado", review_note="calle urbana")])
    reviews = _reader(tmp_path).reviews(INE).reviews
    assert [(r.key, r.status) for r in reviews] == [
        ("retirado/2804301,2-3/1", "approved"),
        ("retirado/2804301,2-3/2", "rejected"),
    ]


@pytest.mark.parametrize(
    "changes",
    [
        {"trozo": True},
        {"trozo": "1"},
        {"pieza": "mal"},
        {"review": "propuesto"},
        {"reviewed_by": "otra"},
        {"huella_sha256": "xx"},
        {"km": [[0, 1]]},
        {"linea": [[0, 1]]},
        {"motivo": "zona_edificada"},
    ],
)
def test_un_fichero_no_valido_se_rechaza_sin_repetir_valores(
    tmp_path: Path, changes: dict[str, object]
) -> None:
    _write(tmp_path, [_entry(**changes)])
    with pytest.raises(StripReviewFileError) as caught:
        _reader(tmp_path).reviews(INE)
    assert "xx" not in caught.value.detail and "propuesto" not in caught.value.detail


def test_repetidos_y_ficheros_ajenos(tmp_path: Path) -> None:
    _write(tmp_path, [_entry(), _entry()])
    with pytest.raises(StripReviewFileError, match="repetidos"):
        _reader(tmp_path).reviews(INE)
    (tmp_path / INE / "retirados" / "revisora-a.json").unlink()
    (tmp_path / INE / "retirados" / "notas.txt").write_text("x", encoding="utf-8")
    with pytest.raises(StripReviewFileError):
        _reader(tmp_path).reviews(INE)


def test_cada_lector_ignora_el_directorio_del_otro(tmp_path: Path) -> None:
    _write(tmp_path, [_entry()])
    roster = tmp_path / "revisoras.json"
    assert CuratedStripReviewFiles(tmp_path, roster).reviews(INE).reviews == ()
    directory = tmp_path / INE / "revisiones"
    directory.mkdir()
    (directory / "revisora-a.json").write_text(
        json.dumps({"municipio": INE, "revisiones": []}), encoding="utf-8"
    )
    assert _reader(tmp_path).reviews(INE).reviews[0].key == "retirado/2804301,2-3/1"
