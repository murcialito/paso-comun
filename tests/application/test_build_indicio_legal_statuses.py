"""Caso de uso del estado jurídico de los indicios (historia #399, ADR 0088)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_status import parse_legal_statuses
from parcel_intel.adapters.curated_legal_widths import parse_legal_widths
from parcel_intel.application.build_indicio_legal_statuses import (
    REASON_LAYER_INVALID,
    REASON_LAYER_MISMATCH,
    REASON_LAYER_MISSING,
    REASON_LAYER_OUTDATED,
    IndicioLegalStatusError,
)
from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain.published_legal_status import LivestockTrailPiece
from parcel_intel.ports.errors import (
    LegalStatusCatalogFileError,
    LivestockTrailLayerOutdatedError,
    TrailLayerFileError,
    TrailLayerUnavailableError,
)
from tests.legal_status_publication_support import (
    FakePieces,
    FakeStatusCatalog,
    FakeWidthCatalog,
    legal_statuses_use_case,
)
from tests.legal_status_support import colmenar_document, document, widths_document

ASPERILLAS_1 = LivestockTrailPiece(
    "VP-1", "2818003,1", "Vereda de las Asperillas. Tramo 1º", "Vereda", "28180"
)
ASPERILLAS_2 = LivestockTrailPiece(
    "VP-2", "2818003,2", "Vereda de las Asperillas. Tramo 2º", "Vereda", "28180"
)
MESA = LivestockTrailPiece("VP-3", "2804301", "Vereda de la Mesa", "Vereda", "28043")
OUTSIDE = LivestockTrailPiece("VP-4", "2899901", "Vereda Lejana", "Vereda", "28999")
ANEJO = LivestockTrailPiece("VP-5", "280430A", "Abrevadero", "Abrevadero", "28043")
PIECES = (ASPERILLAS_1, ASPERILLAS_2, MESA, OUTSIDE, ANEJO)


def _catalogs() -> tuple[FakeStatusCatalog, FakeWidthCatalog]:
    statuses = FakeStatusCatalog(
        {
            "28180": parse_legal_statuses(json.dumps(document()), "28180"),
            "28043": parse_legal_statuses(json.dumps(colmenar_document()), "28043"),
        }
    )
    widths = FakeWidthCatalog({"28180": parse_legal_widths(json.dumps(widths_document()), "28180")})
    return statuses, widths


def test_sin_indicios_no_lee_nada() -> None:
    pieces = FakePieces(error=AssertionError("no debe leerse"))
    statuses = FakeStatusCatalog()
    assert legal_statuses_use_case(pieces, statuses).execute("28043", []) == {}
    assert pieces.calls == [] and statuses.calls == []


def test_estados_por_indicio_con_el_fichero_del_municipio_de_cada_tramo() -> None:
    pieces = FakePieces(PIECES)
    statuses, widths = _catalogs()
    result = legal_statuses_use_case(pieces, statuses, widths).execute(
        "28043",
        [
            ("r1", "p1", ("VP-1", "VP-2")),
            ("r2", "p2", ("VP-3", "VP-4")),
            ("r3", "p3", ("VP-5",)),
        ],
    )
    assert [(s.trail_name, s.state) for s in result["r1"]] == [
        ("Vereda de las Asperillas", "deslindada"),
        ("Vereda de las Asperillas", "clasificada_sin_deslinde_localizado"),
    ]
    assert [(s.trail_name, s.state) for s in result["r2"]] == [
        ("Vereda de la Mesa", "antecedente_sin_deslinde_aprobado"),
        ("Vereda Lejana", "sin_datos"),
    ]
    assert "r3" not in result  # solo un anejo
    assert pieces.calls == ["28043"]
    # Memorizado por municipio; nunca se lee el de fuera del ámbito.
    assert sorted(statuses.calls) == ["28043", "28180"]


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (TrailLayerUnavailableError("via_pecuaria_oficial", "28043", "x"), REASON_LAYER_MISSING),
        (LivestockTrailLayerOutdatedError("28043"), REASON_LAYER_OUTDATED),
        (TrailLayerFileError("/ruta/secreta: pydantic dice algo"), REASON_LAYER_INVALID),
    ],
)
def test_capa_ausente_antigua_o_no_valida(error: Exception, reason: str) -> None:
    use_case = legal_statuses_use_case(FakePieces(error=error))
    with pytest.raises(IndicioLegalStatusError) as info:
        use_case.execute("28043", [("r1", "p1", ("VP-1",))])
    assert info.value.reason == reason
    assert "secreta" not in info.value.reason


def test_capa_que_no_casa_con_el_informe() -> None:
    use_case = legal_statuses_use_case(FakePieces(PIECES))
    with pytest.raises(IndicioLegalStatusError) as info:
        use_case.execute("28043", [("r1", "p1", ("VP-9",))])
    assert info.value.reason == REASON_LAYER_MISMATCH
    assert "VP-9" not in info.value.reason


def test_fichero_ajeno_no_valido_nombra_su_municipio() -> None:
    statuses = FakeStatusCatalog(
        {
            "28180": LegalStatusCatalogFileError(
                "curated/vias_pecuarias/28180/estado_juridico.json", "vía 1: falta nombre"
            )
        }
    )
    use_case = legal_statuses_use_case(FakePieces(PIECES), statuses)
    with pytest.raises(IndicioLegalStatusError) as info:
        use_case.execute("28043", [("r1", "p1", ("VP-1",))])
    assert info.value.reason.startswith("dato curado de 28180: ")
    assert "28180/estado_juridico.json" in info.value.reason


def test_conflicto_y_tipo_desconocido_nombran_el_indicio_publico() -> None:
    statuses, widths = _catalogs()
    conflict = LivestockTrailPiece(
        "VP-1", "2818003,2", "Vereda de las Asperillas. Tramo 1º", "Vereda", "28180"
    )
    unknown = LivestockTrailPiece("VP-2", "2818003,2", "Vereda X", "Raro", "28180")
    for piece, reason in (
        (conflict, pls.REASON_TRAMO_CONFLICT_PUBLIC),
        (unknown, pls.REASON_UNKNOWN_TYPE),
    ):
        use_case = legal_statuses_use_case(FakePieces([piece]), statuses, widths)
        with pytest.raises(IndicioLegalStatusError) as info:
            use_case.execute("28043", [("record-secreto", "pub1", (piece.piece_id,))])
        assert info.value.reason == f"indicio pub1: {reason}"
        assert "record-secreto" not in info.value.reason
        assert "2818003" not in info.value.reason


def test_vocabulario_del_fuente() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "parcel_intel"
    source = (root / "application" / "build_indicio_legal_statuses.py").read_text(encoding="utf-8")
    assert "no existe" not in source.casefold()
