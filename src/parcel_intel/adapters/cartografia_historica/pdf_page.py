"""Imagen de una página de un PDF multipágina, solo con la stdlib (historia #537, ADR 0110).

Generaliza `catastro_historico.pdf.extract_jpeg` (#307, que no cambia) a un PDF con varias
páginas: recorre el árbol de páginas desde el catálogo, elige la página N (base 1) y admite
exactamente una imagen `DCTDecode` en sus recursos, con las mismas garantías (bytes tal cual,
sin `/Decode`, sin filtros encadenados, sin cifrar). Admite flujos de objetos (`/ObjStm`) solo
si son `/Filter /FlateDecode` sin `/DecodeParms` (sin predictor ni filtros encadenados): se
descomprimen con zlib (con tope de tamaño) y sus objetos, sin flujo, se suman al mapa. Si un
número está suelto y dentro de un ObjStm manda el suelto: sin tabla `xref` (que no se lee) no hay
forma segura de saber cuál es más reciente, y el suelto es el que un escritor incremental deja
visible en el cuerpo. Una imagen nunca está dentro de un ObjStm. Cualquier otra variante o un
árbol ilegible se rechaza con motivo: no se adivina. Un XObject de formulario se ignora solo si
no puede contener ninguna imagen: sin `/XObject` en sus recursos y con un contenido (sin filtro
o `/FlateDecode` sin parámetros) sin ningún operador `Do`; cualquier otro formulario se rechaza.
Los mensajes nunca vuelcan bytes, rutas ni valores.
"""

import re
import zlib
from dataclasses import dataclass

from parcel_intel.adapters.catastro_historico.pdf import (
    ExtractedJpeg,
    _declared_length,
    _stream_end,
    image_stream_bytes,
)
from parcel_intel.ports.errors import SheetPdfFormatError

_OBJ_RE = re.compile(rb"(?<![0-9])(\d+)[ \t\r\n]+(\d+)[ \t\r\n]+obj\b")
_STREAM_RE = re.compile(rb"stream(\r\n|\n|\r)")
_ENCRYPT_RE = re.compile(rb"/Encrypt(?![A-Za-z0-9])")
_OBJSTM_RE = re.compile(rb"/Type[ \t\r\n]*/ObjStm(?![A-Za-z0-9])")
_CATALOG_RE = re.compile(rb"/Type[ \t\r\n]*/Catalog(?![A-Za-z0-9])")
_PAGES_REF_RE = re.compile(rb"/Pages[ \t\r\n]+(\d+)[ \t\r\n]+\d+[ \t\r\n]+R")
_KIDS_RE = re.compile(rb"/Kids[ \t\r\n]*\[([^\]]*)\]")
_REF_RE = re.compile(rb"(\d+)[ \t\r\n]+\d+[ \t\r\n]+R")
_PARENT_RE = re.compile(rb"/Parent[ \t\r\n]+(\d+)[ \t\r\n]+\d+[ \t\r\n]+R")
_ROTATE_RE = re.compile(rb"/Rotate[ \t\r\n]+(-?\d+)")
_IMAGE_RE = re.compile(rb"/Subtype[ \t\r\n]*/Image(?![A-Za-z0-9])")
_FORM_RE = re.compile(rb"/Subtype[ \t\r\n]*/Form(?![A-Za-z0-9])")
_FLATE_RE = re.compile(rb"/Filter[ \t\r\n]*/FlateDecode(?![A-Za-z0-9])")
_FILTER_RE = re.compile(rb"/Filter(?![A-Za-z0-9])")
_DECODEPARMS_RE = re.compile(rb"/(?:DecodeParms|DP)(?![A-Za-z0-9])")
_N_RE = re.compile(rb"/N[ \t\r\n]+(\d+)(?![0-9.])")
_FIRST_RE = re.compile(rb"/First[ \t\r\n]+(\d+)(?![0-9.])")
_PAIR_RE = re.compile(rb"[ \t\r\n]*(\d+)[ \t\r\n]+(\d+)")
_DO_RE = re.compile(rb"(?<![A-Za-z0-9_.*'\"])Do(?![A-Za-z0-9_.*'\"])")
_XOBJECT_KEY_RE = re.compile(rb"/XObject(?![A-Za-z0-9])")
_MAX_DEPTH = 32
_MAX_OBJSTM_BYTES = 64 * 1024 * 1024
_MAX_OBJSTM_OBJECTS = 1_000_000


@dataclass(frozen=True)
class _PdfObject:
    dictionary: bytes
    stream_start: int | None
    stream_length: int | None


def extract_page_jpeg(pdf_bytes: bytes, page: int) -> ExtractedJpeg:
    """Flujo JPEG de la página `page` (base 1), tal cual. `SheetPdfFormatError` con el motivo
    si el PDF o la página no son admisibles."""
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise SheetPdfFormatError("la página debe ser un entero a partir de 1")
    if not pdf_bytes.startswith(b"%PDF-"):
        raise SheetPdfFormatError("el fichero no es un PDF")
    if _ENCRYPT_RE.search(pdf_bytes):
        raise SheetPdfFormatError("el PDF está cifrado")
    objects = _scan_objects(pdf_bytes)
    page_numbers = _page_object_numbers(objects)
    if page > len(page_numbers):
        raise SheetPdfFormatError(
            f"la página pedida está fuera del PDF, que tiene {len(page_numbers)}"
        )
    number = page_numbers[page - 1]
    page_dictionary = objects[number].dictionary
    image_numbers = _page_image_numbers(pdf_bytes, objects, number)
    if not image_numbers:
        raise SheetPdfFormatError("la página no trae ninguna imagen")
    if len(image_numbers) > 1:
        raise SheetPdfFormatError(
            f"la página trae {len(image_numbers)} imágenes y se admite una sola"
        )
    image = objects[image_numbers[0]]
    if image.stream_start is None or image.stream_length is None:
        raise SheetPdfFormatError("la imagen de la página no tiene flujo")
    data = image_stream_bytes(pdf_bytes, image.dictionary, image.stream_start, image.stream_length)
    rotate = _ROTATE_RE.search(page_dictionary)
    return ExtractedJpeg(data=data, page_rotate=int(rotate.group(1)) % 360 if rotate else 0)


def _scan_objects(pdf_bytes: bytes) -> dict[int, _PdfObject]:
    objects: dict[int, _PdfObject] = {}
    object_streams: list[tuple[bytes, int, int]] = []
    pos = 0
    while True:
        header = _OBJ_RE.search(pdf_bytes, pos)
        if header is None:
            break
        number = int(header.group(1))
        body_start = header.end()
        end_obj = pdf_bytes.find(b"endobj", body_start)
        stream = _STREAM_RE.search(pdf_bytes, body_start)
        if stream is not None and (end_obj == -1 or stream.start() < end_obj):
            dictionary = pdf_bytes[body_start : stream.start()]
            if _OBJSTM_RE.search(dictionary):
                is_object_stream = True
            else:
                is_object_stream = False
            data_start = stream.end()
            declared = _declared_length(pdf_bytes, dictionary)
            data_end = _stream_end(pdf_bytes, data_start, declared)
            if is_object_stream:
                object_streams.append((dictionary, data_start, data_end))
                pos = max(data_end, body_start)
                continue
            objects[number] = _PdfObject(dictionary, data_start, data_end - data_start)
            pos = max(data_end, body_start)
            continue
        if end_obj == -1:
            break
        objects[number] = _PdfObject(pdf_bytes[body_start:end_obj], None, None)
        pos = end_obj + len(b"endobj")
    for dictionary, start, end in object_streams:
        for number, body in _object_stream_members(dictionary, pdf_bytes[start:end]):
            objects.setdefault(number, _PdfObject(body, None, None))
    return objects


def _object_stream_members(dictionary: bytes, raw: bytes) -> list[tuple[int, bytes]]:
    """Objetos (número, cuerpo) de un `/ObjStm`. Solo `/FlateDecode` sin `/DecodeParms`."""
    if (
        _DECODEPARMS_RE.search(dictionary)
        or not _FLATE_RE.search(dictionary)
        or len(_FILTER_RE.findall(dictionary)) != 1
    ):
        raise SheetPdfFormatError(
            "un flujo de objetos del PDF usa un filtro no admitido "
            "(solo FlateDecode, sin parámetros)"
        )
    n_found = _N_RE.search(dictionary)
    first_found = _FIRST_RE.search(dictionary)
    if n_found is None or first_found is None:
        raise SheetPdfFormatError("un flujo de objetos del PDF no declara /N y /First")
    count, first = int(n_found.group(1)), int(first_found.group(1))
    if count > _MAX_OBJSTM_OBJECTS:
        raise SheetPdfFormatError("un flujo de objetos del PDF declara demasiados objetos")
    decompressor = zlib.decompressobj()
    try:
        data = decompressor.decompress(raw, _MAX_OBJSTM_BYTES + 1)
    except zlib.error:
        raise SheetPdfFormatError("un flujo de objetos del PDF está corrupto") from None
    if len(data) > _MAX_OBJSTM_BYTES:
        raise SheetPdfFormatError("un flujo de objetos del PDF descomprimido es demasiado grande")
    if not decompressor.eof:
        raise SheetPdfFormatError("un flujo de objetos del PDF está truncado")
    pairs: list[tuple[int, int]] = []
    pos = 0
    for _ in range(count):
        pair = _PAIR_RE.match(data, pos)
        if pair is None or pair.end() > first:
            raise SheetPdfFormatError("un flujo de objetos del PDF no cuadra con su /N")
        pairs.append((int(pair.group(1)), int(pair.group(2))))
        pos = pair.end()
    if first > len(data):
        raise SheetPdfFormatError("un flujo de objetos del PDF no cuadra con su /First")
    members: list[tuple[int, bytes]] = []
    for index, (number, offset) in enumerate(pairs):
        start = first + offset
        end = first + pairs[index + 1][1] if index + 1 < len(pairs) else len(data)
        if start > end or end > len(data):
            raise SheetPdfFormatError("un flujo de objetos del PDF tiene desplazamientos erróneos")
        members.append((number, data[start:end]))
    return members


def _page_object_numbers(objects: dict[int, _PdfObject]) -> list[int]:
    root: int | None = None
    for obj in objects.values():
        if _CATALOG_RE.search(obj.dictionary):
            found = _PAGES_REF_RE.search(obj.dictionary)
            if found is not None:
                root = int(found.group(1))
                break
    if root is None or root not in objects:
        raise SheetPdfFormatError("el PDF no tiene un árbol de páginas legible")
    pages: list[int] = []
    _walk(objects, root, pages, depth=0, seen=set())
    if not pages:
        raise SheetPdfFormatError("el PDF no tiene páginas")
    return pages


def _walk(
    objects: dict[int, _PdfObject], number: int, pages: list[int], depth: int, seen: set[int]
) -> None:
    if depth > _MAX_DEPTH or number in seen or number not in objects:
        raise SheetPdfFormatError("el árbol de páginas del PDF no es legible")
    seen.add(number)
    dictionary = objects[number].dictionary
    kids = _KIDS_RE.search(dictionary)
    if kids is None:
        pages.append(number)
        return
    for ref in _REF_RE.finditer(kids.group(1)):
        _walk(objects, int(ref.group(1)), pages, depth + 1, seen)


def _balanced(data: bytes, start: int) -> bytes | None:
    """El diccionario `<< ... >>` que empieza en `start` (equilibrado), o `None`."""
    if data[start : start + 2] != b"<<":
        return None
    level = 0
    i = start
    while i < len(data) - 1:
        pair = data[i : i + 2]
        if pair == b"<<":
            level += 1
            i += 2
        elif pair == b">>":
            level -= 1
            i += 2
            if level == 0:
                return data[start:i]
        else:
            i += 1
    return None


def _value(objects: dict[int, _PdfObject], dictionary: bytes, key: bytes) -> bytes | None:
    """Valor de `/key` (diccionario en línea o referencia indirecta) en `dictionary`."""
    found = re.search(rb"/" + key + rb"(?![A-Za-z0-9])[ \t\r\n]*", dictionary)
    if found is None:
        return None
    inline = _balanced(dictionary, found.end())
    if inline is not None:
        return inline
    ref = re.match(rb"(\d+)[ \t\r\n]+\d+[ \t\r\n]+R", dictionary[found.end() :])
    if ref is not None and int(ref.group(1)) in objects:
        return objects[int(ref.group(1))].dictionary
    return None


def _check_inert_form(pdf_bytes: bytes, objects: dict[int, _PdfObject], form: _PdfObject) -> None:
    """Admite (ignora) un formulario que no puede dibujar ninguna imagen; si no, falla."""
    refuse = SheetPdfFormatError("la página usa un XObject de formulario, no admitido")
    if form.stream_start is None:
        raise refuse
    resources = _value(objects, form.dictionary, b"Resources")
    if resources is not None and _XOBJECT_KEY_RE.search(resources):
        raise refuse
    raw = pdf_bytes[form.stream_start : form.stream_start + (form.stream_length or 0)]
    if _FILTER_RE.search(form.dictionary):
        if _DECODEPARMS_RE.search(form.dictionary) or not _FLATE_RE.search(form.dictionary):
            raise refuse
        if len(_FILTER_RE.findall(form.dictionary)) != 1:
            raise refuse
        decompressor = zlib.decompressobj()
        try:
            raw = decompressor.decompress(raw, _MAX_OBJSTM_BYTES + 1)
        except zlib.error:
            raise refuse from None
        if len(raw) > _MAX_OBJSTM_BYTES or not decompressor.eof:
            raise refuse
    if _DO_RE.search(raw):
        raise refuse


def _page_image_numbers(
    pdf_bytes: bytes, objects: dict[int, _PdfObject], page_number: int
) -> list[int]:
    """Objetos de imagen distintos de los recursos de la página (heredados del padre si hace
    falta). Un XObject de formulario se rechaza: podría esconder otra imagen."""
    number: int | None = page_number
    resources: bytes | None = None
    for _ in range(_MAX_DEPTH):
        if number is None or number not in objects:
            break
        dictionary = objects[number].dictionary
        resources = _value(objects, dictionary, b"Resources")
        if resources is not None:
            break
        parent = _PARENT_RE.search(dictionary)
        number = int(parent.group(1)) if parent else None
    if resources is None:
        return []
    xobjects = _value(objects, resources, b"XObject")
    if xobjects is None:
        return []
    images: list[int] = []
    for ref in _REF_RE.finditer(xobjects):
        target = int(ref.group(1))
        if target not in objects:
            raise SheetPdfFormatError("la página referencia un objeto que no está en el PDF")
        dictionary = objects[target].dictionary
        if _FORM_RE.search(dictionary):
            _check_inert_form(pdf_bytes, objects, objects[target])
            continue
        if _IMAGE_RE.search(dictionary) and target not in images:
            images.append(target)
    return images
