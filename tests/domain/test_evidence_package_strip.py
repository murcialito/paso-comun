"""Bloque `parcelas_franja` del paquete de evidencia (historia #468, enmienda del ADR 0080)."""

from dataclasses import replace

import pytest

from parcel_intel.domain.evidence_package import (
    EVIDENCE_INDEX_SCHEMA,
    EVIDENCE_PACKAGE_SCHEMA,
    STRIP_PARCELS_PACKAGE_NOTICE,
    STRIP_PARCELS_PACKAGE_TITLE,
    InvalidEvidencePackageError,
    package_document_problems,
    package_strip_parcels,
)
from parcel_intel.domain.strip_parcel_sources import (
    PieceStripSources,
    TramoStripSources,
    reading_from_signal,
)
from tests.strip_sources_support import catastro_file, signal, sigpac_file


def _tramo(*pairs: tuple[str, str]) -> TramoStripSources:
    """Una pieza `VP-<i>` por par (resultado de Catastro, resultado de SIGPAC)."""
    catastro = catastro_file(*(signal(f"VP-{i}", outcome=c) for i, (c, _) in enumerate(pairs)))  # type: ignore[arg-type]
    sigpac = sigpac_file(*(signal(f"VP-{i}") for i, (_, s) in enumerate(pairs) if s == "indicio"))
    pieces = tuple(
        PieceStripSources(
            f"VP-{i}",
            f"VP-{i}",
            f"Vía {i}",
            reading_from_signal(catastro.piece(f"VP-{i}"), catastro, "sin fichero"),
            reading_from_signal(sigpac.piece(f"VP-{i}"), sigpac, "sin fichero"),
        )
        for i in range(len(pairs))
    )
    return TramoStripSources(
        "t", pieces, catastro.provenance, sigpac.provenance, catastro.method, sigpac.method
    )


def test_el_bloque_marca_la_convergencia_y_lleva_los_textos_fijos() -> None:
    block = package_strip_parcels(_tramo(("indicio", "indicio"), ("sin_indicio", "sin_indicio")))
    assert block.convergent is True
    assert [p.coincidence for p in block.pieces] == ["convergente", "ninguna"]
    assert block.title == STRIP_PARCELS_PACKAGE_TITLE
    assert block.notice == STRIP_PARCELS_PACKAGE_NOTICE
    assert [p.name for p in block.pieces] == ["Vía 0", "Vía 1"]


def test_la_procedencia_de_catastro_lleva_su_cita_y_la_de_sigpac_no() -> None:
    block = package_strip_parcels(_tramo(("indicio", "indicio")))
    assert block.sigpac_provenance and all(p.citation is None for p in block.sigpac_provenance)
    assert block.catastro_provenance


def test_sin_convergencia_en_ninguna_pieza() -> None:
    block = package_strip_parcels(_tramo(("indicio", "sin_indicio")))
    assert block.convergent is False
    assert block.pieces[0].coincidence == "solo_catastro"


def test_un_bloque_incoherente_se_rechaza() -> None:
    block = package_strip_parcels(_tramo(("indicio", "sin_indicio")))
    with pytest.raises(InvalidEvidencePackageError):
        replace(block, convergent=True)
    with pytest.raises(InvalidEvidencePackageError):
        replace(block, pieces=())


def test_el_esquema_es_paquete_2_y_el_indice_no_cambia() -> None:
    assert EVIDENCE_PACKAGE_SCHEMA == "paquete@2"
    assert EVIDENCE_INDEX_SCHEMA == "indice_paquetes@1"
    assert "esquema: no es el esquema esperado" in package_document_problems(
        {"esquema": "paquete@1"}, "paquete"
    )
