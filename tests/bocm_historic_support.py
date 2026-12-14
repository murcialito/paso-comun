"""Apoyo de los tests del BOCM histórico (historia #807): todo sintético.

PDF generado en el test (stdlib), HTML de índice y de página inventado, slugs inventados,
ninguna línea del BOCM. Red falsa con reloj falso para comprobar el limitador.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from parcel_intel.domain.bocm_historic import (
    PAGE_SEPARATOR,
    bulletin_page_url,
    index_page_url,
)

TODAY = date(2026, 12, 14)
PDF_ROOT = "https://www.bocm.es/boletin/CM_Boletin_BOCM"


def synthetic_pdf(pages: list[str]) -> bytes:
    """PDF mínimo con una línea de texto (Helvetica) por página."""
    objects: list[bytes] = []
    n = len(pages)
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(n))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>".encode())
    font_id = 3 + 2 * n
    for i, text in enumerate(pages):
        content_id = 4 + 2 * i
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>"
            ).encode()
        )
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
        objects.append(
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def index_html(issues: list[str]) -> str:
    rows = "".join(f'<li><a href="/boletin/{issue}">Boletín inventado</a></li>' for issue in issues)
    return f"<html><body><ul>{rows}</ul></body></html>"


def bulletin_html(pdf_urls: list[str]) -> str:
    links = "".join(f'<a href="{url}">PDF</a>' for url in pdf_urls)
    summary = f'<a href="{PDF_ROOT}/sumario.pdf">Sumario</a>'
    return f"<html><body>{summary}{links}</body></html>"


@dataclass
class FakeResponse:
    status_code: int
    content: bytes


@dataclass
class FakeClock:
    now: float = 1000.0
    sleeps: list[float] = field(default_factory=list)

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@dataclass
class FakeNetwork:
    """`http_get` falso: responde de un mapa URL -> respuesta y anota cada petición."""

    clock: FakeClock
    routes: dict[str, FakeResponse | list[FakeResponse] | Exception] = field(default_factory=dict)
    duration: float = 0.5
    calls: list[tuple[str, float, float, str]] = field(default_factory=list)
    in_flight: int = 0
    max_in_flight: int = 0

    def __call__(self, url: str, *, headers: Mapping[str, str], timeout: float) -> FakeResponse:
        start = self.clock.now
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        self.clock.now += self.duration
        self.in_flight -= 1
        self.calls.append((url, start, self.clock.now, headers.get("User-Agent", "")))
        route = self.routes.get(url)
        if isinstance(route, list):
            route = route.pop(0) if len(route) > 1 else route[0]
        if isinstance(route, Exception):
            raise route
        if route is None:
            return FakeResponse(404, b"")
        return route

    def urls(self) -> list[str]:
        return [call[0] for call in self.calls]


def pdf_url(year: int, month: int, day: int, name: str) -> str:
    return f"{PDF_ROOT}/{year:04d}/{month:02d}/{day:02d}/{name}"


def ok(body: str | bytes) -> FakeResponse:
    return FakeResponse(200, body.encode("utf-8") if isinstance(body, str) else body)


def route_year(
    network: FakeNetwork,
    year: int,
    bulletins: Mapping[str, list[tuple[str, bytes | None]]],
) -> None:
    """Índice de una página con `bulletins` y la página de cada uno con sus PDF
    (`None` = 404)."""
    network.routes[index_page_url(year, 0)] = ok(index_html(list(bulletins)))
    network.routes[index_page_url(year, 1)] = ok(index_html(list(bulletins)))
    for issue, parts in bulletins.items():
        network.routes[bulletin_page_url(issue)] = ok(bulletin_html([u for u, _ in parts]))
        for url, data in parts:
            if data is not None:
                network.routes[url] = ok(data)


def legacy_cache(root: Path, year: int, parts: Mapping[str, list[str]]) -> None:
    """Caché con la disposición heredada: texto + procedencia sin `extractor`, `pdf/` vacío."""
    folder = root / "texto" / str(year)
    folder.mkdir(parents=True, exist_ok=True)
    (root / "pdf" / str(year)).mkdir(parents=True, exist_ok=True)
    for part_id, pages in parts.items():
        (folder / f"{part_id}.txt").write_text(PAGE_SEPARATOR.join(pages), encoding="utf-8")
        provenance = {
            "fuente": "BOCM, boletín completo (capa de OCR del PDF)",
            "url": f"{PDF_ROOT}/{year}/01/01/{part_id}.pdf",
            "fecha_descarga": "2026-12-12",
            "sha256_pdf": "0" * 64,
            "paginas": len(pages),
            "licencia": "licencia heredada",
            "redistribucion": "interna",
        }
        (folder / f"{part_id}.procedencia.json").write_text(
            json.dumps(provenance, ensure_ascii=False, indent=1), encoding="utf-8"
        )


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


Runner = Callable[[list[str]], int]
