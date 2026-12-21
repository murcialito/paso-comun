"""Despacho de ventanas de comparación por vuelo (historia #208, ADR 0052).

Los vuelos `CM_*` de la Comunidad de Madrid van al adapter de la IDEM (#207); el resto, al
WMS histórico del IGN (#124). La misma tabla da la URL canónica que pide la caché cruda y
que el lector del manifiesto exige: vive aquí, y no en `cli/`, para que los dos la
compartan. El enrutado no filtra por la serie: quien la cierra es el dominio
(`COMPARISON_SLOTS`/`FLIGHTS`) y el lector del manifiesto."""

from parcel_intel.adapters.idem_vuelos import window as idem_window
from parcel_intel.adapters.pnoa import window as pnoa_window
from parcel_intel.adapters.pnoa.client import WMS_HISTORICO_URL
from parcel_intel.adapters.raw_cache.cache import canonical_url
from parcel_intel.domain.orthophoto import HistoricalVintage, Orthophoto, OrthophotoWindow
from parcel_intel.ports.orthophoto import OrthophotoWindowPort


def is_idem_vintage(vintage: HistoricalVintage) -> bool:
    return isinstance(vintage, str) and vintage in idem_window.LAYERS


def comparison_window_url(window: OrthophotoWindow, vintage: HistoricalVintage) -> str:
    """URL canónica de la ventana en el servidor de su vuelo: la que pide la caché y la
    única que se publica (ADR 0049 §2, ampliado)."""
    if is_idem_vintage(vintage):
        return idem_window.window_url(window, vintage)
    return pnoa_window.window_url(window, vintage)


COMPARISON_SERVERS: tuple[str, ...] = tuple(sorted({WMS_HISTORICO_URL, idem_window.WMS_URL}))
"""Los dos servidores que pueden servir una imagen de comparación publicada (lista blanca
del ADR 0155 §7): el WMS histórico del IGN y la IDEM."""

_FRAME = "{encuadre}"
_WIDTH = "{ancho}"
_HEIGHT = "{alto}"
_PLACEHOLDER_WINDOW = OrthophotoWindow(0, 0, 1, 1, 25830, 1, 1)


def comparison_url_template(vintage: HistoricalVintage) -> str:
    """Plantilla de la URL de un vuelo (ADR 0155 §1): la URL canónica con `{encuadre}`,
    `{ancho}` y `{alto}` donde van el `bbox`, el ancho y el alto de la ventana."""
    base = idem_window.WMS_URL if is_idem_vintage(vintage) else WMS_HISTORICO_URL
    params = dict(
        idem_window.window_params(_PLACEHOLDER_WINDOW, vintage)
        if is_idem_vintage(vintage)
        else pnoa_window.window_params(_PLACEHOLDER_WINDOW, vintage)
    )
    params["bbox"] = _FRAME
    params["width"] = _WIDTH
    params["height"] = _HEIGHT
    url = canonical_url(base, params)
    for placeholder in (_FRAME, _WIDTH, _HEIGHT):
        url = url.replace(placeholder.replace("{", "%7B").replace("}", "%7D"), placeholder)
    return url


def frame_text(window: OrthophotoWindow) -> str:
    """El `bbox` de la ventana tal como va en la URL (metros enteros, EPSG:25830, con `,`
    codificada), sin los demás parámetros."""
    return f"{window.min_x}%2C{window.min_y}%2C{window.max_x}%2C{window.max_y}"


def fill_url_template(template: str, frame: str, width: int, height: int) -> str:
    """Rellena la plantilla de `comparison_url_template`."""
    return template.replace(_FRAME, frame).replace(_WIDTH, str(width)).replace(_HEIGHT, str(height))


class FlightRoutedWindowAdapter:
    """Implementa `OrthophotoWindowPort`: `CM_*` a la IDEM, el resto al IGN. Un vuelo
    desconocido llega al adapter del IGN, que lanza `InvalidHistoricalVintageError`."""

    def __init__(self, ign: OrthophotoWindowPort, idem: OrthophotoWindowPort) -> None:
        self._ign = ign
        self._idem = idem

    def get_orthophoto_window(
        self, window: OrthophotoWindow, vintage: HistoricalVintage
    ) -> Orthophoto:
        if is_idem_vintage(vintage):
            return self._idem.get_orthophoto_window(window, vintage)
        return self._ign.get_orthophoto_window(window, vintage)
