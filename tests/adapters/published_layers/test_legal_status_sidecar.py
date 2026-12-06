"""Bloque `estado_juridico` del `.procedencia.json` con disposiciones del inventario
(historia #618, ADR 0113): serialización y lista blanca de los sinks."""

from datetime import date

import pytest

from parcel_intel.adapters.published_layers.legal_status import (
    SIDECAR_DISPOSITION_KEYS,
    SIDECAR_INVENTORY_DISPOSITION_KEYS,
    SIDECAR_KEYS,
    check_legal_status_sidecar_block,
    legal_status_sidecar,
)
from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain.legal_status import (
    INVENTORY_LICENSE,
    INVENTORY_SOURCE,
    INVENTORY_URL_PREFIX,
    ActScope,
    LegalAct,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_legal_status import (
    LegalStatusUnit,
    legal_status_notes,
    publish_legal_statuses,
)

URL = INVENTORY_URL_PREFIX + "inventario_vp_mayo_2026.xlsx"
KEYS = frozenset(SIDECAR_KEYS)


def _inventory_act() -> LegalAct:
    return LegalAct(
        kind="deslinde_aprobado",
        act_date=date(1944, 10, 5),
        date_precision="dia",
        scope=ActScope("via_completa"),
        identifier="INVENTARIO-VP-CM-2026-05",
        bulletin=None,
        url=URL,
        published_on=None,
        page=None,
        section_description=None,
        provenance=Provenance(INVENTORY_SOURCE, URL, date(2026, 12, 5), INVENTORY_LICENSE),
        origin="inventario_comunidad",
    )


def _boe_act() -> LegalAct:
    url = "https://www.boe.es/buscar/doc.php?id=BOE-A-1974-44784"
    return LegalAct(
        kind="clasificacion",
        act_date=date(1974, 5, 20),
        date_precision="dia",
        scope=ActScope("via_completa"),
        identifier="BOE-A-1974-44784",
        bulletin="BOE",
        url=url,
        published_on=None,
        page=None,
        section_description=None,
        provenance=Provenance("BOE", url, date(2026, 11, 27), "licencia del BOE"),
    )


def _block(*acts: LegalAct, state: str = "deslindada") -> dict[str, object]:
    unit = LegalStatusUnit("Vereda de Mora", state, acts)  # type: ignore[arg-type]
    notes = legal_status_notes([publish_legal_statuses([unit])])
    assert notes is not None
    return legal_status_sidecar(notes)


def test_bloque_con_inventario(monkeypatch: pytest.MonkeyPatch) -> None:
    marca = TextValidation(
        date(2026, 12, 5), "https://example.invalid", pls.compute_legal_status_inventory_text_hash()
    )
    monkeypatch.setattr(pls, "LEGAL_STATUS_INVENTORY_TEXT_VALIDATION", marca)
    block = _block(_boe_act(), _inventory_act(), state="deslindada")
    assert set(block) == KEYS | {"textos_inventario"}
    assert block["textos_inventario"] == {
        "validado_por_fundador": "2026-12-05",
        "url": "https://example.invalid",
        "huella": marca.text_hash,
    }
    dispositions = block["disposiciones"]
    assert isinstance(dispositions, list)
    boe, inventory = dispositions
    assert list(boe) == list(SIDECAR_DISPOSITION_KEYS)
    assert list(inventory) == list(SIDECAR_INVENTORY_DISPOSITION_KEYS)
    assert inventory["origen"] == "inventario_comunidad"
    assert inventory["fecha_extraccion"] == "2026-12-05"
    check_legal_status_sidecar_block(block, KEYS)
    # Lista blanca: una clave de más o de menos, o el bloque sin `textos_inventario`.
    for broken in (
        {**block, "otra": 1},
        {k: v for k, v in block.items() if k != "textos_inventario"},
        {**block, "disposiciones": [boe, {**inventory, "boletin": "BOE"}]},
        {**block, "disposiciones": [{**boe, "mencion": "x"}, inventory]},
    ):
        with pytest.raises(ValueError, match="lista blanca"):
            check_legal_status_sidecar_block(broken, KEYS)


def test_bloque_sin_inventario_como_antes() -> None:
    block = _block(_boe_act(), state="clasificada_sin_deslinde_localizado")
    assert list(block) == list(SIDECAR_KEYS)
    check_legal_status_sidecar_block(block, KEYS)
    with pytest.raises(ValueError):
        check_legal_status_sidecar_block({**block, "textos_inventario": {}}, KEYS)
