"""Historia #238: `InventoryStatusJsonSink` escribe `inventario.json` y su procedencia."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.adapters.published_layers.inventory_sink import InventoryStatusJsonSink
from parcel_intel.domain.inventory_status import (
    InventoryState,
    InventoryStatusCatalog,
    MunicipalInventoryStatus,
    PublishedInventory,
    build_published_inventory,
    compute_inventory_text_hash,
)
from parcel_intel.domain.public_card import TextValidation

MARCA = TextValidation(date(2026, 12, 15), "https://example.org/x", compute_inventory_text_hash())


def _inventory() -> PublishedInventory:
    catalog = InventoryStatusCatalog(
        (
            MunicipalInventoryStatus("28043", InventoryState.NOT_FOUND, date(2026, 11, 25)),
            MunicipalInventoryStatus(
                "28013", InventoryState.PUBLISHED, date(2020, 1, 2), "https://example.org/i"
            ),
            MunicipalInventoryStatus("28019", InventoryState.REQUESTED, date(2026, 12, 1)),
        )
    )
    return build_published_inventory(catalog, ["28043", "28013", "28019"], MARCA)


def test_escribe_fichero_y_procedencia_deterministas(tmp_path: Path) -> None:
    sink = InventoryStatusJsonSink(tmp_path)
    result = sink.publish(_inventory())
    first = (tmp_path / "inventario.json").read_bytes()
    sink.publish(_inventory())
    assert (tmp_path / "inventario.json").read_bytes() == first
    assert result.municipality_codes == ("28013", "28019", "28043")
    document = json.loads(first)
    assert document["formato"] == "inventario_caminos@1"
    entries = {m["ine"]: m for m in document["municipios"]}
    assert set(entries["28013"]) == {"ine", "nombre", "estado", "fecha", "enlace", "texto"}
    assert set(entries["28043"]) == {"ine", "nombre", "estado", "fecha", "texto"}
    sidecar = json.loads((tmp_path / "inventario.json.procedencia.json").read_text("utf-8"))
    assert {"fuente", "url", "fecha_descarga", "licencia", "metodo", "validacion_textos"} <= set(
        sidecar
    )
    assert sidecar["fecha_descarga"] == "2026-12-01"
    assert sidecar["redistribucion"] == "publicable"
    assert sidecar["validacion_textos"]["sha256"] == compute_inventory_text_hash()
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "inventario.json",
        "inventario.json.procedencia.json",
    ]


def test_un_texto_con_palabra_vetada_no_escribe_nada(tmp_path: Path) -> None:
    inventory = _inventory()
    bad = replace(inventory, notice="Aviso sobre el propietario")
    with pytest.raises(PublishedLayerError):
        InventoryStatusJsonSink(tmp_path).publish(bad)
    assert list(tmp_path.iterdir()) == []
