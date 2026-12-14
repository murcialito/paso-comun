"""Caché de ficheros del BOCM histórico (historia #807): disposición heredada, sin sobrescribir."""

from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.bocm_historico.cache_files import BocmHistoricCacheFiles
from parcel_intel.domain.bocm_historic import BulletinTextRecord, parse_bulletin_slug
from parcel_intel.ports.bocm_historic import HistoricBulletinCacheError
from tests.bocm_historic_support import legacy_cache

URL = "https://www.bocm.es/boletin/CM_Boletin_BOCM/1901/01/05/00300.pdf"


def _record(part: str, pages: int) -> BulletinTextRecord:
    return BulletinTextRecord(
        parse_bulletin_slug(part), URL, date(2026, 12, 14), "a" * 64, pages, "l", "pypdf 7"
    )


def test_guarda_lee_y_nunca_sobrescribe(tmp_path: Path) -> None:
    cache = BocmHistoricCacheFiles(tmp_path)
    cache.save_part(_record("bocm-19010105-3-p1", 2), b"%PDF", ("uno", "dos"))
    assert cache.has_part("bocm-19010105-3-p1")
    assert cache.pages("bocm-19010105-3-p1") == ("uno", "dos")
    record = cache.record("bocm-19010105-3-p1")
    assert record is not None and record.extractor == "pypdf 7" and record.pages == 2
    assert cache.problems(1901) == ()
    with pytest.raises(HistoricBulletinCacheError):
        cache.save_part(_record("bocm-19010105-3-p1", 2), b"%PDF", ("uno", "dos"))


def test_parte_sin_paginas(tmp_path: Path) -> None:
    cache = BocmHistoricCacheFiles(tmp_path)
    cache.save_part(_record("bocm-19010105-3", 0), b"%PDF", ())
    assert cache.pages("bocm-19010105-3") == ()
    assert cache.problems(1901) == ()


def test_registro_de_fallos_y_hechos(tmp_path: Path) -> None:
    log = tmp_path / "recorrido"
    log.mkdir()
    (log / "fallos_antes.txt").write_text("bocm-19010105-3\tu\tviejo\n\n", encoding="utf-8")
    (log / "hechos.txt").write_text("bocm-19010101-1", encoding="utf-8")  # sin salto final
    cache = BocmHistoricCacheFiles(tmp_path)
    cache.record_failure("bocm-19010105-3", "u2", "nuevo\tcon tab")
    cache.mark_done("bocm-19010102-2")
    assert cache.failure_log() == (
        ("bocm-19010105-3", "nuevo con tab"),
        ("bocm-19010105-3", "viejo"),
    )
    assert cache.issues_done() == frozenset({"bocm-19010101-1", "bocm-19010102-2"})


def test_registros_del_año_ignoran_procedencias_rotas(tmp_path: Path) -> None:
    legacy_cache(tmp_path, 1901, {"bocm-19010105-3": ["a"], "bocm-19010106-4": ["b"]})
    (tmp_path / "texto" / "1901" / "bocm-19010106-4.procedencia.json").write_text("{")
    cache = BocmHistoricCacheFiles(tmp_path)
    assert [r.slug.part_id for r in cache.text_records(1901)] == ["bocm-19010105-3"]
    assert cache.text_records(1902) == ()
    reasons = [p.reason for p in cache.problems(1901)]
    assert reasons == ["procedencia que no es JSON"]
