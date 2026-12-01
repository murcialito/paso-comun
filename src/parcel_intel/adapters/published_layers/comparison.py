"""Serialización compartida de las imágenes de comparación publicadas (historias #172 y
#456, ADR 0049 y 0092).

La usan el sink de tramos a verificar (todas las ventanas) y el de indicios (una ventana
«antes y ahora»). Cada ventana tiene la misma forma en los dos ficheros, así que el visor
reutiliza su dibujo. Mover estas funciones aquí no cambia ni un byte de lo que publican los
tramos a verificar (CA9 de #456).
"""

from collections.abc import Sequence

from parcel_intel.domain.published_comparison import (
    COMPARISON_LICENSE,
    PublishedComparison,
    PublishedImage,
    PublishedWindow,
)

WINDOW_KEYS = ("ancho_px", "alto_px", "trazo_px", "imagenes", "omitidas")
IMAGE_KEYS = ("url", "franja", "periodo", "resolucion_m", "atribucion", "texto_alternativo")
OPTIONAL_IMAGE_KEYS = ("aviso_fuente",)
OMISSION_KEYS = ("franja", "texto")


def image_document(image: PublishedImage) -> dict[str, object]:
    document: dict[str, object] = {
        "url": image.url,
        "franja": image.slot,
        "periodo": image.period,
        "resolucion_m": image.resolution_m,
        "atribucion": image.attribution,
        "texto_alternativo": image.alt_text,
    }
    if image.notice is not None:
        document["aviso_fuente"] = image.notice
    return document


def window_document(window: PublishedWindow) -> dict[str, object]:
    return {
        "ancho_px": window.width_px,
        "alto_px": window.height_px,
        "trazo_px": [[[x, y] for x, y in part] for part in window.stretch_px],
        "imagenes": [image_document(image) for image in window.images],
        "omitidas": [{"franja": omitted.slot, "texto": omitted.text} for omitted in window.omitted],
    }


def images_document(comparison: PublishedComparison) -> list[dict[str, object]]:
    return [window_document(window) for window in comparison.windows]


def server_of(url: str) -> str:
    """El servidor de una URL de imagen: lo que va antes de `?`."""
    return url.split("?", 1)[0]


def image_sources(images: Sequence[PublishedImage]) -> list[dict[str, object]]:
    """Una fuente por vuelo publicado, `(origen, servidor, periodo)`, con su fecha de
    descarga más reciente. El periodo distingue 1975 y 1991, que comparten atribución
    (#208). Orden: servidor, periodo y atribución."""
    latest: dict[tuple[str, str, str], PublishedImage] = {}
    for image in images:
        key = (image.source, server_of(image.url), image.period)
        if key not in latest or image.retrieved_at > latest[key].retrieved_at:
            latest[key] = image
    ordered = sorted(latest.items(), key=lambda item: (item[0][1], item[0][2], item[1].attribution))
    return [
        {
            "origen": origin,
            "url": server,
            "periodo": period,
            "fecha_descarga": image.retrieved_at.isoformat(),
            "licencia": COMPARISON_LICENSE,
            "atribucion": image.attribution,
        }
        for (origin, server, period), image in ordered
    ]
