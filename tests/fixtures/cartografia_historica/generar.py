"""PDF multipágina sintético con la stdlib (historia #537): una página por lista de imágenes,
con un JPEG diminuto distinto por página. Nada de los documentos reales."""

import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from tests.fixtures.catastro_historico_cuadricula.generar import ImageSpec


def tiny_jpeg(seed: int, width: int = 24, height: int = 16) -> bytes:
    image = Image.new("L", (width, height))
    image.putdata([(x * 7 + seed * 53 + y * 3) % 256 for y in range(height) for x in range(width)])
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


@dataclass(frozen=True)
class PageSpec:
    images: tuple[ImageSpec, ...]
    rotate: int = 0
    inherit_resources: bool = False  # recursos en el nodo `/Pages`, no en la página
    form_xobject: bool = False


def build_multipage_pdf(pages: list[PageSpec], *, encrypt: bool = False) -> bytes:
    """Catálogo (1), nodo de páginas (2) y, por página, su objeto, sus imágenes y su
    contenido. Sin `/ObjStm`: texto plano para la stdlib."""
    objects: list[tuple[int, bytes]] = []
    next_number = 3
    page_numbers: list[int] = []
    inherited_resources = b""
    for spec in pages:
        page_number = next_number
        next_number += 1
        xobjects: list[str] = []
        image_objects: list[tuple[int, bytes]] = []
        for k, image in enumerate(spec.images):
            number = next_number
            next_number += 1
            xobjects.append(f"/Im{k} {number} 0 R")
            dictionary = (
                f"<< /Type /XObject /Subtype /Image /Width {image.width} /Height {image.height} "
                f"/ColorSpace {image.color_space} /BitsPerComponent 8 /Filter {image.filter} "
                f"{image.extra} /Length {len(image.data)} >>"
            ).encode()
            image_objects.append((number, dictionary + b"\nstream\n" + image.data + b"\nendstream"))
        if spec.form_xobject:
            number = next_number
            next_number += 1
            xobjects.append(f"/Fm0 {number} 0 R")
            image_objects.append(
                (
                    number,
                    b"<< /Type /XObject /Subtype /Form /BBox [0 0 1 1] /Length 0 >>\n"
                    b"stream\n\nendstream",
                )
            )
        resources = f"/Resources << /XObject << {' '.join(xobjects)} >> >>"
        if spec.inherit_resources:
            inherited_resources = resources.encode()
            resources = ""
        page = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Rotate {spec.rotate} "
            f"{resources} >>"
        ).encode()
        objects.append((page_number, page))
        objects.extend(image_objects)
        page_numbers.append(page_number)
    kids = " ".join(f"{n} 0 R" for n in page_numbers)
    objects.append((1, b"<< /Type /Catalog /Pages 2 0 R >>"))
    objects.append(
        (
            2,
            f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} ".encode()
            + inherited_resources
            + b" >>",
        )
    )
    objects.sort(key=lambda item: item[0])
    head = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    parts = [head]
    offsets: list[int] = []
    for number, body in objects:
        offsets.append(sum(len(p) for p in parts))
        parts.append(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref_at = sum(len(p) for p in parts)
    xref = b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        xref += b"%010d 00000 n \n" % offset
    encrypt_entry = b" /Encrypt 99 0 R" if encrypt else b""
    trailer = b"trailer\n<< /Size %d /Root 1 0 R%s >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        encrypt_entry,
        xref_at,
    )
    return b"".join(parts) + xref + trailer


def three_page_pdf() -> tuple[bytes, list[bytes]]:
    """PDF de 3 páginas con un JPEG distinto cada una (de 24x16, 30x20 y 18x12 px)."""
    sizes = [(24, 16), (30, 20), (18, 12)]
    jpegs = [tiny_jpeg(k, w, h) for k, (w, h) in enumerate(sizes)]
    pages = [
        PageSpec((ImageSpec(jpeg, w, h),), rotate=90 * k)
        for k, (jpeg, (w, h)) in enumerate(zip(jpegs, sizes, strict=True))
    ]
    return build_multipage_pdf(pages), jpegs


def write_pdf_with_provenance(
    directory: Path, name: str, pdf_bytes: bytes, *, sha256: str | None = None
) -> Path:
    """`<name>` y `<name>.procedencia.json` (fuente, url, fecha_descarga, licencia, sha256)."""
    path = directory / name
    path.write_bytes(pdf_bytes)
    provenance = {
        "fuente": "documento sintético",
        "url": "https://example.invalid/documento",
        "fecha_descarga": "2026-12-01",
        "licencia": "sintética",
        "sha256": sha256 or hashlib.sha256(pdf_bytes).hexdigest(),
    }
    path.with_name(name + ".procedencia.json").write_text(
        json.dumps(provenance, sort_keys=True), encoding="utf-8"
    )
    return path
