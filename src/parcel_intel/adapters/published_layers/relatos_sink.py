"""`site/datos/relatos.json` y su procedencia (historia #1111, ADR 0180).

Se serializa en memoria, se barre y se colocan los dos ficheros con `os.replace`: todo o nada.
Sin fecha de generación: dos pasadas con el mismo dato dan ficheros idénticos.
"""

import os
import tempfile
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

from parcel_intel.adapters.published_layers.geojson_sink import dump_compact, dump_provenance
from parcel_intel.adapters.published_layers.index import PROVENANCE_SUFFIX, PublishedLayerError
from parcel_intel.domain.inventory_status import forbidden_text_problems
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.relato import (
    NETWORK_KEY,
    RELATOS_FORMAT,
    PublishedRelatosFile,
    Relato,
    RelatoCitation,
    relato_citations,
    relato_fingerprint,
)

FILENAME = "relatos.json"
SOURCE = "Paso Común, relatos redactados a mano a partir de las fuentes citadas (curated/relatos/)"
SOURCE_URL = "https://github.com/murcialito/paso-comun/tree/main/curated/relatos"
LICENSE = "CC BY 4.0"
RELATOS_KEYS = frozenset({"formato", NETWORK_KEY, "vias"})
RELATO_KEYS = frozenset({"titulo", "fragmentos", "no_localizado"})
FRAGMENT_KEYS = frozenset({"tipo", "texto", "fuentes"})
SOURCE_KEYS = frozenset(
    {"tipo", "nombre", "url", "consultado", "licencia", "identificador", "fecha_documento"}
)


def _source(source: RelatoCitation) -> dict[str, object]:
    item: dict[str, object] = {
        "tipo": source.kind,
        "nombre": source.name,
        "url": source.url,
        "consultado": source.consulted.isoformat(),
        "licencia": source.license,
    }
    if source.identifier is not None:
        item["identificador"] = source.identifier
    if source.document_date is not None:
        item["fecha_documento"] = source.document_date.isoformat()
    return item


def _relato(relato: Relato) -> dict[str, object]:
    return {
        "titulo": relato.title,
        "fragmentos": [
            {"tipo": f.kind, "texto": f.text, "fuentes": [_source(s) for s in f.sources]}
            for f in relato.fragments
        ],
        "no_localizado": [
            {"que": n.what, "fuentes": [_source(s) for s in n.sources]} for n in relato.not_located
        ],
    }


def _cited(relatos: Sequence[Relato]) -> list[dict[str, str]]:
    cited = {
        (s.kind, s.name, s.url, s.consulted.isoformat(), s.license)
        for relato in relatos
        for s in relato_citations(relato)
    }
    keys = ("tipo", "nombre", "url", "consultado", "licencia")
    return [dict(zip(keys, row, strict=True)) for row in sorted(cited)]


def relatos_to_texts(
    relatos: Sequence[Relato], marks: Mapping[str, TextValidation], data_date: date
) -> tuple[str, str]:
    """(`relatos.json`, su procedencia) serializados, sin escribir."""
    document: dict[str, object] = {
        "formato": RELATOS_FORMAT,
        "vias": {r.key: _relato(r) for r in relatos if r.key != NETWORK_KEY},
    }
    for relato in relatos:
        if relato.key == NETWORK_KEY:
            document[NETWORK_KEY] = _relato(relato)
    sidecar = {
        "fuente": SOURCE,
        "url": SOURCE_URL,
        "fecha_descarga": data_date.isoformat(),
        "licencia": LICENSE,
        "redistribucion": "publicable",  # barrera de `scripts/construir_sitio.py`
        "metodo": RELATOS_FORMAT,
        "validaciones": {
            r.key: {
                "fecha": marks[r.key].validated_by_founder.isoformat(),
                "url": marks[r.key].validation_url,
                "sha256": relato_fingerprint(r),
            }
            for r in relatos
        },
        "fuentes_citadas": _cited(relatos),
    }
    text, sidecar_text = dump_compact(document), dump_provenance(sidecar)
    for content in (text, sidecar_text):
        if forbidden_text_problems(content):
            raise PublishedLayerError(f"{FILENAME}: una palabra o frase no admitida")
        if CADASTRAL_REFERENCE_RE.search(content) or PARCEL_LOCATOR_RE.search(content):
            raise PublishedLayerError(f"{FILENAME}: una referencia catastral")
    return text, sidecar_text


class RelatosJsonSink:
    """Implementa `RelatoSink` sobre `out_dir` (normalmente `site/datos`)."""

    def __init__(self, out_dir: Path) -> None:
        self._out_dir = out_dir

    def publish(
        self,
        relatos: Sequence[Relato],
        marks: Mapping[str, TextValidation],
        data_date: date,
    ) -> PublishedRelatosFile:
        text, sidecar = relatos_to_texts(relatos, marks, data_date)
        self._out_dir.mkdir(parents=True, exist_ok=True)
        names = (FILENAME, FILENAME + PROVENANCE_SUFFIX)
        temporaries: list[tuple[str, Path]] = []
        try:
            for content, name in zip((text, sidecar), names, strict=True):
                fd, tmp_name = tempfile.mkstemp(dir=self._out_dir, suffix=".tmp")
                temporaries.append((tmp_name, self._out_dir / name))
                with os.fdopen(fd, "wb") as tmp:
                    tmp.write(content.encode("utf-8"))
            for tmp_name, target in temporaries:
                os.replace(tmp_name, target)
        finally:
            for tmp_name, _ in temporaries:
                Path(tmp_name).unlink(missing_ok=True)
        return PublishedRelatosFile(
            paths=tuple(str(self._out_dir / name) for name in names),
            network=any(r.key == NETWORK_KEY for r in relatos),
            trail_count=sum(r.key != NETWORK_KEY for r in relatos),
        )
