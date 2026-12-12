"""Comprobación de coherencia de los trozos retirados (historia #783, ADR 0138)."""

import pytest

from parcel_intel.application import withdrawn_pieces_check as check
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_METHOD
from parcel_intel.domain.withdrawn_pieces import StoredWithdrawnPieces
from parcel_intel.ports.errors import PublishedIndicioFileError, WithdrawnPiecesFileError

INE = "28043"
EMPTY_FINGERPRINT = "x"


class _Withdrawn:
    def __init__(self, value: StoredWithdrawnPieces | Exception | None) -> None:
        self._value = value

    def read(self, municipality_code: str) -> StoredWithdrawnPieces | None:
        if isinstance(self._value, Exception):
            raise self._value
        return self._value


class _Published:
    def __init__(self, value: PublishedIndicioFile | Exception | None) -> None:
        self._value = value

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        if isinstance(self._value, Exception):
            raise self._value
        return self._value


def _file() -> PublishedIndicioFile:
    return PublishedIndicioFile(INE, "Colmenar", None, "", (), {}, ())


def _stored(
    method: str = WITHDRAWAL_METHOD, fingerprint: str | None = None
) -> StoredWithdrawnPieces:
    from parcel_intel.domain.infrastructure_crossing import publication_fingerprint

    return StoredWithdrawnPieces(INE, method, fingerprint or publication_fingerprint(()), ())


def _reason(withdrawn: _Withdrawn, published: _Published) -> str:
    with pytest.raises(check.WithdrawnCheckError) as caught:
        check.checked_withdrawn_pieces(INE, withdrawn, published)
    return caught.value.reason


def test_coherente_devuelve_el_fichero() -> None:
    stored = _stored()
    assert check.checked_withdrawn_pieces(INE, _Withdrawn(stored), _Published(_file())) is stored


def test_sin_ninguno_de_los_dos_devuelve_none() -> None:
    assert check.checked_withdrawn_pieces(INE, _Withdrawn(None), _Published(None)) is None


def test_motivos_fijos() -> None:
    assert (
        _reason(_Withdrawn(WithdrawnPiecesFileError("x")), _Published(_file()))
        == check.REASON_WITHDRAWN_INVALID
    )
    assert _reason(_Withdrawn(None), _Published(_file())) == check.REASON_WITHDRAWN_MISSING
    assert (
        _reason(_Withdrawn(None), _Published(PublishedIndicioFileError("x")))
        == check.REASON_WITHDRAWN_MISSING
    )
    assert (
        _reason(_Withdrawn(_stored("otro@1")), _Published(_file()))
        == check.REASON_WITHDRAWN_OTHER_METHOD
    )
    assert _reason(_Withdrawn(_stored()), _Published(None)) == check.REASON_DISCREPANCIES_MISSING
    assert (
        _reason(_Withdrawn(_stored()), _Published(PublishedIndicioFileError("x")))
        == check.REASON_DISCREPANCIES_INVALID
    )
    assert (
        _reason(_Withdrawn(_stored(fingerprint="ab" * 32)), _Published(_file()))
        == check.REASON_WITHDRAWN_STALE
    )
