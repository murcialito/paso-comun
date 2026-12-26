"""Ayudantes SINTÉTICOS para el minado de reglas candidatas (historia #1048).

Documentos publicados de N tramos con ids inventados, cuyas señales se fijan con una función, y
las revisiones que los deciden. Nada es real. Los ids no son los de ningún tramo publicado.
"""

import copy
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from parcel_intel.domain.indicio_package import indicio_fingerprint, reviewable_indicios
from parcel_intel.domain.rule_mining import StretchRecord
from tests.fixtures.backoffice_indicios import generar
from tests.fixtures.indicios_revision import published_file, review_entry, write_reviews

INE = generar.INE
Tweak = Callable[[int, dict[str, object]], None]


def tramo_id(index: int) -> str:
    return f"{index + 1:016x}"


def indicio_id(index: int) -> str:
    return f"{index + 4096:016x}"


def document(count: int, tweak: Tweak | None = None) -> dict[str, object]:
    """`count` tramos con eje, distintos entre sí solo por id y por lo que haga `tweak`
    (índice y propiedades de la feature)."""
    base = generar.discrepancias_document()
    features = base["features"]
    assert isinstance(features, list)
    template = features[0]
    out: list[dict[str, object]] = []
    for index in range(count):
        feature = copy.deepcopy(template)
        feature["id"] = tramo_id(index)
        properties = feature["properties"]
        properties["indicio"] = indicio_id(index)
        properties["ids_anteriores"] = []
        stretch = properties["tramo"]
        stretch["km_inicio"] = float(index)
        stretch["km_fin"] = float(index) + 1.2
        stretch["longitud_m"] = 1200
        stretch["rotulo"] = f"km {index}"
        if tweak is not None:
            tweak(index, properties)
        out.append(feature)
    base["features"] = out
    return base


def fingerprints(doc: dict[str, object]) -> dict[str, str]:
    return {i.tramo_id: indicio_fingerprint(i) for i in reviewable_indicios(published_file(doc))}


def write_pilot(
    root: Path,
    doc: dict[str, object],
    decisions: Mapping[int, str],
    reviewer: str = "ana",
    notes: Mapping[int, str] | None = None,
) -> tuple[Path, Path]:
    """Escribe `<root>/pub/discrepancias/<ine>.geojson` y las revisiones de `decisions`
    (índice -> `aprobado` o `rechazado`) en `<root>/curated`. Devuelve (publicado, curated)."""
    published = root / "pub"
    (published / "discrepancias").mkdir(parents=True)
    (published / "discrepancias" / f"{INE}.geojson").write_text(json.dumps(doc), encoding="utf-8")
    prints = fingerprints(doc)
    entries = []
    for index, verdict in sorted(decisions.items()):
        identifier = tramo_id(index)
        entries.append(
            review_entry(
                identifier,
                indicio_id(index),
                reviewer,
                review=verdict,
                sha=prints[identifier] if verdict == "aprobado" else None,
                note=(notes or {}).get(index, "Motivo en el registro privado del backoffice")
                if verdict == "rechazado"
                else None,
            )
        )
    curated = root / "curated"
    write_reviews(curated, reviewer, entries)
    return published, curated


def records(
    rows: Sequence[tuple[str, Mapping[str, str], Sequence[str]]],
) -> tuple[StretchRecord, ...]:
    """Tramos sintéticos: (estado, señales, calificativos)."""
    from parcel_intel.domain.review_signals import SIGNAL_NAMES

    base = dict.fromkeys(SIGNAL_NAMES, "sin_dato")
    return tuple(
        StretchRecord({**base, **signals}, status, tuple(qualifiers))  # type: ignore[arg-type]
        for status, signals, qualifiers in rows
    )
