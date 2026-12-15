"""`site/datos/inventario.json` y su procedencia — historia #238, ADR 0144.

Fichero global sin geometría que el visor localiza por `CONFIG.inventario.ruta`; no entra en
`indice.json`. Se serializa en memoria, se barre (palabras vetadas, frases prohibidas,
referencias catastrales) y se colocan los dos ficheros con `os.replace`: todo o nada. Sin fecha
de generación: dos pasadas con el mismo dato dan un fichero idéntico.
"""

import os
import tempfile
from pathlib import Path

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact, dump_provenance
from parcel_intel.adapters.published_layers.index import PROVENANCE_SUFFIX, PublishedLayerError
from parcel_intel.domain.inventory_status import (
    INVENTORY_FORMAT,
    InventoryState,
    PublishedInventory,
    PublishedInventoryEntry,
    PublishedInventoryFile,
    forbidden_text_problems,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE

FILENAME = "inventario.json"
SOURCE = "Paso Común, estado del inventario de caminos por municipio (dato curado a mano)"
SOURCE_URL = "https://github.com/murcialito/paso-comun/blob/main/curated/inventario/estado.json"
LICENSE = "CC BY 4.0"


def _entry(entry: PublishedInventoryEntry) -> dict[str, object]:
    item: dict[str, object] = {
        "ine": entry.ine_code,
        "nombre": entry.name,
        "estado": entry.state.value,
        "fecha": entry.status_date.isoformat(),
        "texto": entry.text,
    }
    if entry.state is InventoryState.PUBLISHED:
        item["enlace"] = entry.link
    return item


def inventory_to_texts(inventory: PublishedInventory) -> tuple[str, str]:
    """(`inventario.json`, `inventario.json.procedencia.json`) serializados, sin escribir."""
    document = {
        "formato": INVENTORY_FORMAT,
        "titulo": inventory.title,
        "aviso": inventory.notice,
        "rotulo_enlace": inventory.link_label,
        "municipios": [_entry(entry) for entry in inventory.entries],
    }
    sidecar = {
        "fuente": SOURCE,
        "url": SOURCE_URL,
        "fecha_descarga": inventory.data_date.isoformat(),
        "licencia": LICENSE,
        "redistribucion": "publicable",  # dato propio (barrera de `scripts/construir_sitio.py`)
        "metodo": INVENTORY_FORMAT,
        "validacion_textos": {
            "fecha": inventory.validation.validated_by_founder.isoformat(),
            "url": inventory.validation.validation_url,
            "sha256": inventory.validation.text_hash,
        },
    }
    text, sidecar_text = dump_compact(document), dump_provenance(sidecar)
    for content in (text, sidecar_text):
        if forbidden_text_problems(content):
            raise PublishedLayerError(f"{FILENAME}: una palabra o frase no admitida")
        if CADASTRAL_REFERENCE_RE.search(content) or PARCEL_LOCATOR_RE.search(content):
            raise PublishedLayerError(f"{FILENAME}: una referencia catastral")
    return text, sidecar_text


class InventoryStatusJsonSink:
    """Implementa `InventoryStatusSink` sobre `out_dir` (normalmente `site/datos`)."""

    def __init__(self, out_dir: Path) -> None:
        self._out_dir = out_dir

    def publish(self, inventory: PublishedInventory) -> PublishedInventoryFile:
        text, sidecar = inventory_to_texts(inventory)
        self._out_dir.mkdir(parents=True, exist_ok=True)
        temporaries: list[tuple[str, Path]] = []
        try:
            for content, name in ((text, FILENAME), (sidecar, FILENAME + PROVENANCE_SUFFIX)):
                fd, tmp_name = tempfile.mkstemp(dir=self._out_dir, suffix=".tmp")
                temporaries.append((tmp_name, self._out_dir / name))
                with os.fdopen(fd, "wb") as tmp:
                    tmp.write(content.encode("utf-8"))
            for tmp_name, target in temporaries:
                os.replace(tmp_name, target)
        finally:
            for tmp_name, _ in temporaries:
                Path(tmp_name).unlink(missing_ok=True)
        return PublishedInventoryFile(
            path=FILENAME,
            size_bytes=len(text.encode("utf-8")),
            municipality_codes=tuple(entry.ine_code for entry in inventory.entries),
        )
