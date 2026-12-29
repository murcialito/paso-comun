from collections.abc import Mapping, Sequence
from datetime import date

import pytest

from parcel_intel.application.publish_relatos import PublishRelatosUseCase
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.relato import InvalidRelatoError, PublishedRelatosFile, Relato


class _Source:
    def load(self) -> tuple[Sequence[Relato], Mapping[str, TextValidation]]:
        return [Relato("vp-9900001", "t", ())], {}

    def location(self) -> str:
        return "x"


class _Ids:
    def trail_ids(self) -> frozenset[str]:
        return frozenset()


class _Sink:
    called = False

    def publish(
        self, relatos: Sequence[Relato], marks: Mapping[str, TextValidation], data_date: date
    ) -> PublishedRelatosFile:
        self.called = True
        return PublishedRelatosFile((), False, 0)


def test_un_error_no_llega_al_sink() -> None:
    sink = _Sink()
    with pytest.raises(InvalidRelatoError):
        PublishRelatosUseCase(_Source(), _Ids(), sink).execute()
    assert not sink.called
