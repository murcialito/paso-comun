"""Red del BOCM histórico con un único limitador por instancia (ADR 0141 §2–§4).

- Antes de cada petición espera lo que falte para `CRAWL_DELAY_S` desde el fin de la anterior
  (la marca se pone también si la petición falla). Sin hilos ni procesos.
- Reintentos (3 intentos, `RETRY_PAUSE_S` entre ellos) salvo 404; pasan por el mismo limitador.
- User-Agent fijo e identificable (`USER_AGENT`), anotado en `REGISTRY.md`.
- Índice y páginas de boletín se guardan crudos e inmutables con su `.procedencia.json`;
  si ya están, no se piden. El PDF lo guarda la caché de texto (`cache_files.py`).
"""

import hashlib
import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from parcel_intel.adapters.bocm_historico._atomic import write_new
from parcel_intel.domain.bocm_historic import (
    HISTORIC_LICENSE,
    INTERNAL_REDISTRIBUTION,
    bulletin_page_url,
    index_page_url,
    parse_bulletin_slug,
)
from parcel_intel.ports.bocm_historic import BulletinSiteError, PdfNotFoundError

USER_AGENT = "paso-comun/0.1 (+https://pasocomun.org/)"
CRAWL_DELAY_S = 10.0
RETRY_PAUSE_S = 60.0
ATTEMPTS = 3
TIMEOUT_S = 120.0
HTML_SOURCE = "BOCM, índice y páginas de boletín (HTML)"


class HttpResponse(Protocol):
    @property
    def status_code(self) -> int: ...

    @property
    def content(self) -> bytes: ...


HttpGet = Callable[..., HttpResponse]
"""`requests.get` en el CLI: se llama con `url`, `headers=` y `timeout=`."""


class _NotFound(Exception):
    pass


class BocmHistoricSite:
    def __init__(
        self,
        http_get: HttpGet,
        cache_root: Path,
        monotonic: Callable[[], float],
        sleep: Callable[[float], None],
        today: Callable[[], date],
    ) -> None:
        self._http_get = http_get
        self._root = cache_root
        self._monotonic = monotonic
        self._sleep = sleep
        self._today = today
        self._last: float | None = None

    # --- Port ---------------------------------------------------------------------------

    def index_page(self, year: int, page: int) -> str:
        path = self._root / "indice" / f"{year:04d}" / f"{page}.html"
        return self._cached_html(path, index_page_url(year, page))

    def bulletin_page(self, issue: str) -> str:
        year = parse_bulletin_slug(issue).year
        path = self._root / "paginas" / f"{year:04d}" / f"{issue}.html"
        return self._cached_html(path, bulletin_page_url(issue))

    def pdf(self, url: str) -> bytes:
        try:
            return self._request(url)
        except _NotFound:
            raise PdfNotFoundError("404") from None

    # --- Interno ------------------------------------------------------------------------

    def _cached_html(self, path: Path, url: str) -> str:
        if not path.exists():
            try:
                data = self._request(url)
            except _NotFound:
                raise BulletinSiteError("404") from None
            write_new(path, data)
            provenance: dict[str, Any] = {
                "fuente": HTML_SOURCE,
                "url": url,
                "fecha_descarga": self._today().isoformat(),
                "sha256": hashlib.sha256(data).hexdigest(),
                "licencia": HISTORIC_LICENSE,
                "redistribucion": INTERNAL_REDISTRIBUTION,
            }
            text = json.dumps(provenance, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
            write_new(path.with_suffix(".procedencia.json"), text.encode("utf-8"))
        return path.read_bytes().decode("utf-8", "replace")

    def _wait_turn(self) -> None:
        if self._last is None:
            return
        wait = CRAWL_DELAY_S - (self._monotonic() - self._last)
        if wait > 0:
            self._sleep(wait)

    def _request(self, url: str) -> bytes:
        reason = ""
        for attempt in range(ATTEMPTS):
            if attempt:
                self._sleep(RETRY_PAUSE_S)
            self._wait_turn()
            try:
                response = self._http_get(
                    url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_S
                )
            except Exception as exc:  # red: cualquier fallo cuenta como intento
                reason = type(exc).__name__
                continue
            finally:
                self._last = self._monotonic()
            if response.status_code == 404:
                raise _NotFound
            if response.status_code == 200:
                return response.content
            reason = f"HTTP {response.status_code}"
        raise BulletinSiteError(f"{reason} tras {ATTEMPTS} intentos")
