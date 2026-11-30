"""Manifiesto y caché cruda SINTÉTICOS de las imágenes de un tramo (historia #193).

Todo es inventado: las «imágenes» son una firma JPEG con relleno distinto por ventana y
franja (el dominio no las decodifica) y el manifiesto se construye con las funciones de
dominio de #122 sobre el tramo que se pasa, así que es coherente con él. Las URL son las
canónicas de `comparison_window_url`, que son las que busca el lector de la caché; las
respuestas nunca se piden: se escriben directamente en el formato de `CachedRawFetcher`.
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from parcel_intel.adapters.comparison_files import manifest_text
from parcel_intel.adapters.comparison_windows.router import comparison_window_url
from parcel_intel.domain.comparison_image import (
    COMPARISON_POLICY,
    COMPARISON_SLOTS,
    DECLARED_GAPS,
    FLIGHTS,
    ComparisonImage,
    ComparisonManifest,
    ComparisonWindow,
    OmittedSlot,
    StretchComparison,
    attribution_for,
    comparison_windows,
    stretch_pixels,
)
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.provenance import Provenance, Redistribution

RETRIEVED = date(2026, 11, 27)


def jpeg_bytes(tag: str) -> bytes:
    return b"\xff\xd8\xff\xe0" + tag.encode("ascii").ljust(60, b"\x00") + b"\xff\xd9"


def png_bytes(tag: str) -> bytes:
    """Cabecera PNG (la firma de 8 bytes) y relleno: como `jpeg_bytes`, el dominio solo mira
    la firma; nunca se decodifica."""
    return b"\x89PNG\r\n\x1a\n" + tag.encode("ascii").ljust(60, b"\x00") + b"IEND\xaeB`\x82"


def comparison_for(
    candidate: CutCandidate,
    *,
    omit: Sequence[str] = ("1975",),
    png: Sequence[str] = (),
) -> tuple[StretchComparison, dict[str, bytes]]:
    """Comparación del tramo (todas las franjas con imagen salvo `omit`, sin cobertura) y los
    bytes por URL canónica. Las franjas de `png` se sirven como PNG (historia #419)."""
    windows = comparison_windows(candidate.stretch)
    assert windows is not None
    contents: dict[str, bytes] = {}
    result: list[ComparisonWindow] = []
    for w_index, window in enumerate(windows):
        images: list[ComparisonImage] = []
        omitted: list[OmittedSlot] = []
        for slot in COMPARISON_SLOTS:
            vintage = slot.vintages[0]
            if slot.name in omit:
                omitted.append(OmittedSlot(slot.name, "sin_cobertura", slot.vintages, None))
                continue
            flight = FLIGHTS[vintage]
            url = comparison_window_url(window, vintage)
            make = png_bytes if slot.name in png else jpeg_bytes
            body = make(f"{w_index}-{slot.name}")
            contents[url] = body
            images.append(
                ComparisonImage(
                    slot=slot.name,
                    vintage=vintage,
                    period=flight.period,
                    resolution_m=flight.resolution_m,
                    attribution=attribution_for(vintage),
                    sha256=hashlib.sha256(body).hexdigest(),
                    byte_size=len(body),
                    provenance=Provenance(
                        flight.source, url, RETRIEVED, "CC BY 4.0", Redistribution.PUBLIC
                    ),
                )
            )
        result.append(
            ComparisonWindow(
                window=window,
                stretch_px=stretch_pixels(candidate.stretch, window),
                images=tuple(images),
                omitted=tuple(omitted),
            )
        )
    comparison = StretchComparison(
        stretch_id=candidate.candidate_id,
        municipality_code=candidate.municipality_code,
        policy=COMPARISON_POLICY,
        status="generada",
        windows=tuple(result),
        gaps=DECLARED_GAPS,
    )
    return comparison, contents


def manifest_of(code: str, comparisons: Sequence[StretchComparison]) -> ComparisonManifest:
    return ComparisonManifest(
        municipality_code=code,
        policy=COMPARISON_POLICY,
        gaps=DECLARED_GAPS,
        stretches=tuple(sorted(comparisons, key=lambda s: s.stretch_id)),
    )


def write_cache(cache_dir: Path, contents: dict[str, bytes]) -> None:
    """Escribe cada cuerpo con el formato de `CachedRawFetcher` (clave = sha256 de la URL)."""
    for url, body in contents.items():
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        directory = cache_dir / key[:2]
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{key}.body").write_bytes(body)
        sidecar = {
            "url": url,
            "params": {},
            "retrieved_at": RETRIEVED.isoformat(),
            "sha256": hashlib.sha256(body).hexdigest(),
        }
        (directory / f"{key}.json").write_text(json.dumps(sidecar, sort_keys=True), "utf-8")


def write_inputs(
    base: Path,
    candidate: CutCandidate,
    *,
    omit: Sequence[str] = ("1975",),
    png: Sequence[str] = (),
) -> tuple[Path, Path]:
    """Escribe `base/comparacion/<ine>.json` y la caché `base/raw`; devuelve ambos."""
    comparison, contents = comparison_for(candidate, omit=omit, png=png)
    comparison_dir = base / "comparacion"
    comparison_dir.mkdir(parents=True, exist_ok=True)
    text = manifest_text(candidate.municipality_code, [comparison])
    (comparison_dir / f"{candidate.municipality_code}.json").write_text(text, encoding="utf-8")
    cache = base / "raw"
    write_cache(cache, contents)
    return comparison_dir, cache
