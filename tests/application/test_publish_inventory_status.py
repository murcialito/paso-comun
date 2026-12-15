"""Historia #238: caso de uso `PublishInventoryStatusUseCase`."""

from __future__ import annotations

from datetime import date

import pytest

from parcel_intel.application.publish_inventory_status import PublishInventoryStatusUseCase
from parcel_intel.domain.inventory_status import (
    InvalidInventoryStatusError,
    InventoryState,
    InventoryStatusCatalog,
    InventoryTextsNotApprovedError,
    MunicipalInventoryStatus,
    PublishedInventory,
    PublishedInventoryFile,
    compute_inventory_text_hash,
)
from parcel_intel.domain.public_card import TextValidation

MARCA = TextValidation(date(2026, 12, 15), "https://example.org/x", compute_inventory_text_hash())


class _Source:
    def __init__(self, codes: list[str]) -> None:
        self._catalog = InventoryStatusCatalog(
            tuple(
                MunicipalInventoryStatus(c, InventoryState.NOT_FOUND, date(2026, 11, 25))
                for c in codes
            )
        )

    def load(self) -> InventoryStatusCatalog:
        return self._catalog

    def location(self) -> str:
        return "memoria"


class _Sink:
    def __init__(self) -> None:
        self.published: list[PublishedInventory] = []

    def publish(self, inventory: PublishedInventory) -> PublishedInventoryFile:
        self.published.append(inventory)
        return PublishedInventoryFile(
            "inventario.json", 1, tuple(e.ine_code for e in inventory.entries)
        )


def test_publica_con_marca_y_ambito_completo() -> None:
    sink = _Sink()
    use_case = PublishInventoryStatusUseCase(_Source(["28043", "28013"]), sink, lambda: MARCA)
    result = use_case.execute(["28043", "28013"])
    assert result.municipality_codes == ("28013", "28043")
    assert len(sink.published) == 1


def test_sin_marca_no_llama_al_sink() -> None:
    sink = _Sink()
    use_case = PublishInventoryStatusUseCase(_Source(["28043"]), sink, lambda: None)
    with pytest.raises(InventoryTextsNotApprovedError):
        use_case.execute(["28043"])
    assert sink.published == []


def test_ambito_incompleto_no_llama_al_sink() -> None:
    sink = _Sink()
    use_case = PublishInventoryStatusUseCase(_Source(["28043"]), sink, lambda: MARCA)
    with pytest.raises(InvalidInventoryStatusError, match="faltan"):
        use_case.execute(["28043", "28013"])
    assert sink.published == []


def test_sin_municipios() -> None:
    use_case = PublishInventoryStatusUseCase(_Source(["28043"]), _Sink(), lambda: MARCA)
    with pytest.raises(ValueError, match="sin municipios"):
        use_case.execute([])
