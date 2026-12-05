from datetime import UTC, datetime

import pytest

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.strip_parcel_sources import StripSignalName
from parcel_intel.domain.strip_review import (
    InvalidStripReviewError,
    StripIndicio,
    StripReview,
    StripReviewSet,
    is_piece_id,
    reconcile_strips,
    strip_fingerprint,
)
from parcel_intel.domain.strip_signals import STRIP_SIGNALS

WIDTH: StripSignalName = "estrechamiento_via_pecuaria"
AT = datetime(2026, 12, 3, 10, tzinfo=UTC)
SQUARE = Geometry(rings=(((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 0.0)),), srid=25830)


def _indicio(piece: str = "2804301", fraction: float = 0.2) -> StripIndicio:
    return StripIndicio(
        "28043", WIDTH, "m@1", piece, "2804301", "Vía", "Vereda", "media", fraction, SQUARE
    )


@pytest.mark.parametrize(
    ("value", "valid"),
    [("2804301", True), ("2805203,2", True), ("2804302-1", True), ("2805203,2-3", True),
     ("280430", False), ("2804301-", False), ("28043a1", False), ("", False)],
)  # fmt: skip
def test_formato_de_pieza(value: str, valid: bool) -> None:
    assert is_piece_id(value) is valid


def test_el_contrato_de_senales_esta_ordenado_y_completo() -> None:
    assert list(STRIP_SIGNALS) == sorted(STRIP_SIGNALS)
    assert set(STRIP_SIGNALS) == {
        "estrechamiento_via_pecuaria",
        "ocupacion_franja_sigpac",
        "parcela_en_franja",
    }
    assert STRIP_SIGNALS["ocupacion_franja_sigpac"].lists_all_pieces is False
    assert STRIP_SIGNALS[WIDTH].derived_from == "catastro"


def test_la_huella_es_estable_y_distingue_piezas() -> None:
    assert strip_fingerprint(_indicio()) == strip_fingerprint(_indicio())
    assert len(strip_fingerprint(_indicio())) == 64
    assert strip_fingerprint(_indicio()) != strip_fingerprint(_indicio("2804302"))
    assert strip_fingerprint(_indicio(fraction=0.2)) == strip_fingerprint(_indicio(fraction=0.2004))


def test_revision_invalida_nombra_el_elemento_y_no_el_valor() -> None:
    with pytest.raises(
        InvalidStripReviewError, match=r"^estrechamiento_via_pecuaria/2804301: "
    ) as e:
        StripReview(WIDTH, "2804301", "approved", "a", AT, None, None)
    assert "huella_sha256" in str(e.value)
    with pytest.raises(InvalidStripReviewError, match="rechazado necesita review_note"):
        StripReview(WIDTH, "2804301", "rejected", "a", AT)
    with pytest.raises(InvalidStripReviewError, match="zona horaria"):
        StripReview(WIDTH, "2804301", "rejected", "a", datetime(2026, 1, 1), None, "Nota.")


def test_indicio_repetido_o_revision_repetida() -> None:
    with pytest.raises(InvalidStripReviewError, match="indicio repetido"):
        reconcile_strips("28043", [_indicio(), _indicio()], StripReviewSet())
    review = StripReview(WIDTH, "2804301", "rejected", "Ana", AT, None, "Nota.")
    other = StripReview(WIDTH, "2804301", "rejected", "ana", AT, None, "Nota.")
    with pytest.raises(InvalidStripReviewError, match="reviewed_by repetido"):
        reconcile_strips("28043", [_indicio()], StripReviewSet((review, other)))
