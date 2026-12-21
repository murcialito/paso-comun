"""Serialización compartida de las imágenes de comparación publicadas (historias #172 y
#456, ADR 0049 y 0092).

La usan el sink de tramos a verificar (todas las ventanas) y el de indicios (una ventana
«antes y ahora»). Cada ventana tiene la misma forma en los dos ficheros, así que el visor
reutiliza su dibujo. Mover estas funciones aquí no cambia ni un byte de lo que publican los
tramos a verificar (CA9 de #456).
"""

from collections.abc import Mapping, Sequence

from parcel_intel.adapters.comparison_windows.router import (
    COMPARISON_SERVERS,
    comparison_url_template,
    comparison_window_url,
    fill_url_template,
    frame_text,
)
from parcel_intel.adapters.published_layers.index import PublishedLayerError
from parcel_intel.domain.published_comparison import (
    COMPARISON_LICENSE,
    PublishedComparison,
    PublishedImage,
    PublishedWindow,
)
from parcel_intel.domain.published_series import (
    PublishedRecorrido,
    RecorridoFlight,
    RecorridoNotes,
)

WINDOW_KEYS = ("ancho_px", "alto_px", "trazo_px", "imagenes", "omitidas")
IMAGE_KEYS = ("url", "franja", "periodo", "resolucion_m", "atribucion", "texto_alternativo")
OPTIONAL_IMAGE_KEYS = ("aviso_fuente",)
OMISSION_KEYS = ("franja", "texto")

# Listas cerradas del bloque `recorrido` (ADR 0155 §7).
RECORRIDO_KEYS = ("politica", "vuelos")
RECORRIDO_FLIGHT_KEYS = (
    "periodo",
    "resolucion_m",
    "atribucion",
    "texto_alternativo",
    "plantilla_url",
)
OPTIONAL_RECORRIDO_FLIGHT_KEYS = ("aviso_fuente",)
RECORRIDO_WINDOW_KEYS = ("encuadre", "vuelos")
RECORRIDO_BANNED_KEYS = ("estado", "nota", "usuario", "fecha", "huella")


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


def _flight_document(flight: RecorridoFlight) -> dict[str, object]:
    document: dict[str, object] = {
        "periodo": flight.period,
        "resolucion_m": flight.resolution_m,
        "atribucion": flight.attribution,
        "texto_alternativo": flight.alt_text,
        "plantilla_url": comparison_url_template(flight.vintage),
    }
    if flight.notice is not None:
        document["aviso_fuente"] = flight.notice
    return document


def recorrido_table_document(notes: RecorridoNotes) -> dict[str, object]:
    """Bloque `recorrido` de la colección: la tabla de vuelos (ADR 0155 §1)."""
    return {"politica": notes.policy, "vuelos": [_flight_document(f) for f in notes.flights]}


def recorrido_document(recorrido: PublishedRecorrido) -> list[dict[str, object]]:
    """Bloque `recorrido` de un tramo: una ventana por cada una de `imagenes_comparacion`."""
    return [
        {
            "encuadre": frame_text(window.window),
            "vuelos": [image.flight_index for image in window.images],
        }
        for window in recorrido.windows
    ]


def recorrido_sidecar(notes: RecorridoNotes) -> dict[str, object]:
    """Bloque `recorrido` del `.procedencia.json` (ADR 0155 §5)."""
    return {
        "politica": notes.policy,
        "servidores": sorted(
            {server_of(comparison_url_template(flight.vintage)) for flight in notes.flights}
        ),
        "alojadas_en_el_sitio": False,
        "vuelos": [flight.period for flight in notes.flights],
        "excluidos": [
            {
                "periodo": item.period,
                "motivo": item.reason,
                "ventanas_probadas": item.windows_probed,
            }
            for item in notes.excluded
        ],
        "atribucion": sorted({flight.attribution for flight in notes.flights}),
    }


def _check_keys(
    document: Mapping[str, object], required: tuple[str, ...], optional: tuple[str, ...] = ()
) -> None:
    keys = set(document)
    if any(key in RECORRIDO_BANNED_KEYS for key in keys):
        raise PublishedLayerError("recorrido: clave no permitida; no se publica nada")
    if not set(required) <= keys or not keys <= set(required) | set(optional):
        raise PublishedLayerError("recorrido: claves fuera de la lista cerrada; no se publica nada")


def check_recorrido_table(table: Mapping[str, object], notes: RecorridoNotes) -> None:
    """Última barrera de la colección: claves cerradas y servidor de cada plantilla en la
    lista blanca. `PublishedLayerError` (un `ValueError`) con un motivo fijo."""
    _check_keys(table, RECORRIDO_KEYS)
    flights = table["vuelos"]
    if not isinstance(flights, list) or len(flights) != len(notes.flights):
        raise PublishedLayerError("recorrido: tabla de vuelos no válida; no se publica nada")
    for flight in flights:
        _check_keys(flight, RECORRIDO_FLIGHT_KEYS, OPTIONAL_RECORRIDO_FLIGHT_KEYS)
        if server_of(str(flight["plantilla_url"])) not in COMPARISON_SERVERS:
            raise PublishedLayerError(
                "recorrido: servidor fuera de la lista blanca; no se publica nada"
            )


def check_recorrido_feature(
    windows: object,
    recorrido: PublishedRecorrido,
    notes: RecorridoNotes,
    table: Sequence[Mapping[str, object]],
    comparison_windows: Sequence[Mapping[str, object]],
) -> None:
    """Última barrera de un tramo: claves cerradas, índices enteros, en rango y estrictamente
    crecientes, y, por cada vuelo de cada ventana, la plantilla rellena con el encuadre y el
    tamaño de la ventana alineada de `imagenes_comparacion` es exactamente
    `comparison_window_url` y su servidor está en la lista blanca (ADR 0155 §1 y §7)."""
    if (
        not isinstance(windows, list)
        or len(windows) != len(recorrido.windows)
        or len(windows) != len(comparison_windows)
    ):
        raise PublishedLayerError("recorrido: ventanas no alineadas; no se publica nada")
    for document, window, aligned in zip(
        windows, recorrido.windows, comparison_windows, strict=True
    ):
        _check_keys(document, RECORRIDO_WINDOW_KEYS)
        indexes = document["vuelos"]
        if (
            not isinstance(indexes, list)
            or any(type(i) is not int or not 0 <= i < len(notes.flights) for i in indexes)
            or any(b <= a for a, b in zip(indexes, indexes[1:], strict=False))
        ):
            raise PublishedLayerError("recorrido: índices de vuelo no válidos; no se publica nada")
        width, height = aligned["ancho_px"], aligned["alto_px"]
        if not isinstance(width, int) or not isinstance(height, int):
            raise PublishedLayerError("recorrido: ventanas no alineadas; no se publica nada")
        for index in indexes:
            url = fill_url_template(
                str(table[index]["plantilla_url"]), str(document["encuadre"]), width, height
            )
            if url != comparison_window_url(window.window, notes.flights[index].vintage):
                raise PublishedLayerError(
                    "recorrido: la URL no es la canónica de la ventana; no se publica nada"
                )
            if server_of(url) not in COMPARISON_SERVERS:
                raise PublishedLayerError(
                    "recorrido: servidor fuera de la lista blanca; no se publica nada"
                )


def recorrido_published_images(
    recorrido: PublishedRecorrido, notes: RecorridoNotes
) -> list[PublishedImage]:
    """Las imágenes del recorrido como `PublishedImage`, para la procedencia (`fuentes`, fecha
    de descarga y atribución)."""
    images: list[PublishedImage] = []
    for image in recorrido.images():
        flight = notes.flights[image.flight_index]
        images.append(
            PublishedImage(
                url=image.url,
                slot="serie",
                period=flight.period,
                resolution_m=flight.resolution_m,
                attribution=flight.attribution,
                alt_text=flight.alt_text,
                retrieved_at=image.retrieved_at,
                source=flight.source,
                notice=flight.notice,
            )
        )
    return images
