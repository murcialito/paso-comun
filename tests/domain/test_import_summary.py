"""Unidad de `split_by_fingerprint` y de `resumen_importacion@1` (#709)."""

from collections.abc import Callable
from typing import Any

import pytest

from parcel_intel.domain.import_summary import (
    ImportSummary,
    InvalidImportSummaryError,
    MunicipalSummary,
    parse_summary,
    summary_document,
)
from parcel_intel.domain.review_import import split_by_fingerprint

ID_A, ID_B = "0123456789abcdef", "fedcba9876543210"


def test_split_ordena_y_no_repite() -> None:
    split = split_by_fingerprint(
        [("b", "1"), ("a", "9"), ("a", "9"), ("z", "1"), ("y", "1"), ("c", "2")],
        {"a": "1", "b": "1", "c": "2"},
    )
    assert split.current == ("b", "c")
    assert split.stale == ("a",)
    assert split.missing == ("y", "z")


def test_split_con_claves_de_campo() -> None:
    split = split_by_fingerprint(
        [(("indicios", "x"), "1"), (("candidatos", "y"), "2")], {("indicios", "x"): "1"}
    )
    assert split.current == (("indicios", "x"),) and split.missing == (("candidatos", "y"),)


def test_resumen_va_y_vuelve_igual() -> None:
    summary = ImportSummary(
        "candidatos",
        (
            MunicipalSummary("28043", "importado", 1, 2, 3, 4, 5, (ID_A,), (ID_B,)),
            MunicipalSummary("28099", "fallo"),
        ),
    )
    assert parse_summary(summary_document(summary)) == summary


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(extra=1),
        lambda m: m.update(nuevas=-1),
        lambda m: m.update(nuevas=True),
        lambda m: m.update(caducadas=[ID_B, ID_A]),
        lambda m: m.update(caducadas=[ID_A, ID_A]),
        lambda m: m.update(municipio="2804"),
        lambda m: m.update(estado="otro"),
        lambda m: m.update(estado="fallo"),
        lambda m: m.update(ausentes="no es lista"),
    ],
)
def test_resumen_rechaza_lo_que_no_cumple_el_esquema(
    change: Callable[[dict[str, Any]], object],
) -> None:
    document = summary_document(
        ImportSummary("candidatos", (MunicipalSummary("28043", "importado", 1, stale=(ID_A,)),))
    )
    change(document["municipios"][0])
    with pytest.raises(InvalidImportSummaryError):
        parse_summary(document)


def test_resumen_de_campo_exige_la_coleccion_y_el_orden() -> None:
    unsorted = MunicipalSummary(
        "28043", "importado", stale=(f"indicios/{ID_A}", f"candidatos/{ID_B}")
    )
    with pytest.raises(InvalidImportSummaryError):
        ImportSummary("campo", (unsorted,))
    ok = MunicipalSummary("28043", "importado", stale=(f"candidatos/{ID_B}", f"indicios/{ID_A}"))
    assert ImportSummary("campo", (ok,)).municipalities == (ok,)


def test_resumen_de_franjas_admite_ids_de_trozos_retirados() -> None:
    ids = ("franjas/parcela_en_franja/2804302-2", "franjas/retirado/2804302-2/1")
    summary = ImportSummary("franjas", (MunicipalSummary("28043", "importado", stale=ids),))
    assert parse_summary(summary_document(summary)) == summary
    bad = MunicipalSummary("28043", "importado", stale=("franjas/retirado/2804302-2/0",))
    with pytest.raises(InvalidImportSummaryError):
        ImportSummary("franjas", (bad,))
