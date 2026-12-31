"""Comprobaciones de «Las vías» (historia #1132, ADR 0182). Solo stdlib y el código del proyecto.

`site/vias/` es salida de `publicar-pagina-vias`: el test de sincronía la regenera en memoria desde
`site/datos/` y exige los mismos ficheros y los mismos bytes.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from parcel_intel.adapters.published_layers.trail_listing_source import (
    PublishedTrailListingFiles,
)
from parcel_intel.application.publish_trail_listing import (
    PublishTrailListingUseCase,
    RenderedTrailListing,
)

RAIZ: Final = Path(__file__).resolve().parents[2]
SITE: Final = RAIZ / "site"
FIXTURES: Final = RAIZ / "tests" / "fixtures" / "trail_listing"
COMANDO: Final = "uv run python -m parcel_intel.cli.main publicar-pagina-vias"


class _SinEscritura:
    def replace_all(self, pages: Mapping[str, str]) -> None:  # pragma: no cover - no se llama
        raise AssertionError("render() no escribe")


def generar(datos: Path) -> RenderedTrailListing:
    """Lo que publicaría el comando con los datos de `datos`, sin escribir nada."""
    return PublishTrailListingUseCase(PublishedTrailListingFiles(datos), _SinEscritura()).render()


def ficheros(salida: Path) -> dict[str, bytes]:
    if not salida.is_dir():
        return {}
    return {
        p.relative_to(salida).as_posix(): p.read_bytes()
        for p in sorted(salida.rglob("*"))
        if p.is_file()
    }


def problemas_sincronia(datos: Path, salida: Path) -> list[str]:
    """CA1: `salida` es exactamente lo que generaría el comando con `datos`."""
    esperado = {k: v.encode("utf-8") for k, v in generar(datos).pages.items()}
    actual = ficheros(salida)
    if actual == esperado:
        return []
    distintos = sorted(k for k in set(esperado) | set(actual) if esperado.get(k) != actual.get(k))
    return [
        f"site/vias/ no es lo que genera publicar-pagina-vias con site/datos/ "
        f"({len(distintos)} ficheros distintos, faltan o sobran: {', '.join(distintos[:5])}). "
        f"Regenera con `{COMANDO}`"
    ]


def bloque(html: str, etiqueta: str) -> str:
    """`<header …>…</header>` o `<footer …>…</footer>` de una página."""
    encontrado = re.search(rf"<{etiqueta}\b.*?</{etiqueta}>", html, re.DOTALL)
    assert encontrado is not None, etiqueta
    return encontrado.group(0)


def hrefs(html: str) -> list[str]:
    return [h.replace("&amp;", "&") for h in re.findall(r'<a\b[^>]*\bhref="([^"]*)"', html)]
