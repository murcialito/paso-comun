"""Tests unitarios de `domain/applicable_regulation.py` (historia #189)."""

from datetime import date

import pytest

from parcel_intel.domain.applicable_regulation import (
    APPLICABLE_REGULATION_VALIDATION,
    InvalidApplicableRegulationError,
    build_applicable_regulation,
    compute_text_hash,
    render_applicable_regulation,
)
from parcel_intel.domain.normative_citation import (
    BOE_REUSE_LICENSE,
    NormativeCatalog,
    NormativeCitation,
    build_catalog,
    text_fingerprint,
)


def _catalog() -> NormativeCatalog:
    text = "Texto sintético de prueba."
    cita = NormativeCitation(
        citation_id="sintetica-01",
        norm_title="Ley sintética 9/2090",
        identifier="BOE-A-9999-1",
        article="Artículo 1",
        norm_date=date(2090, 3, 23),
        last_updated=date(2090, 3, 23),
        text=text,
        url="https://www.boe.es/buscar/act.php?id=BOE-A-9999-1",
        retrieved_at=date(2099, 1, 1),
        license=BOE_REUSE_LICENSE,
        catalog_version=1,
        text_sha256=text_fingerprint(text),
        source_kinds=("via_pecuaria_oficial",),
    )
    return build_catalog(1, [cita])


def test_huella_calculada_coincide_con_la_validada() -> None:
    assert compute_text_hash() == APPLICABLE_REGULATION_VALIDATION.text_hash


def test_render_incluye_texto_fijo_cita_y_aviso() -> None:
    block = build_applicable_regulation(_catalog(), ["via_pecuaria_oficial"])
    assert block is not None
    out = render_applicable_regulation(block)
    assert out.endswith("\n")
    assert "«Texto sintético de prueba.»" in out
    assert "meramente informativo" in out


def test_cadena_suelta_como_coleccion_se_rechaza() -> None:
    with pytest.raises(InvalidApplicableRegulationError):
        build_applicable_regulation(_catalog(), "via_pecuaria_oficial")  # type: ignore[arg-type]
