"""Plantilla HTML del dossier de un tramo (historia #190, ADR 0061).

`render_dossier(dossier) -> str` es una función pura y determinista: mismo dossier, mismo
texto; la fecha entra en el `Dossier`, no hay reloj. El resultado es un único HTML5
autocontenido e imprimible: CSS en `<style>`, imágenes como data URI, sin JavaScript, sin
`<link>`, sin `@import`, sin `url(` y sin `xmlns`. El único enlace es el `<a href>` al
sitio de la cabecera; las URL de las fuentes se muestran como texto.

Todo valor interpolado pasa por `html.escape(..., quote=True)`. Las coordenadas de los SVG
se escriben siempre con un decimal (`12.0`), para que #191 no las confunda con números
de teléfono o referencias. Las palabras vetadas, referencias y nombres sobre el HTML
final los comprueba #191, que debe excluir el base64 de los `src` con
`DOSSIER_IMAGE_SRC_PREFIXES`.
"""

import base64
import html
from collections.abc import Iterable
from datetime import date

from parcel_intel.domain.dossier import (
    DOSSIER_MAX_BYTES,
    DOSSIER_SITE_NAME,
    DOSSIER_SITE_URL,
    DOSSIER_SUPPORT_LINE,
    GENERATED_ON_LABEL,
    IMAGE_SOURCE_LABEL,
    LABEL_ATTRIBUTION,
    LABEL_CONFIDENCE,
    LABEL_CRITERION,
    LABEL_DATA_YEAR,
    LABEL_INDICIO_TYPE,
    LABEL_LICENSE,
    LABEL_METHOD,
    LABEL_MUNICIPALITY,
    LABEL_PERIOD,
    LABEL_PUBLIC_ID,
    LABEL_RESOLUTION,
    LABEL_RETRIEVED,
    LABEL_SOURCE,
    LABEL_URL,
    MAP_CAPTION,
    MAP_SCALE_TEXT,
    NO_IMAGE_SERIES_TEXT,
    RESOLUTION_TEXT,
    SECTION_EVIDENCE,
    SECTION_IDENTIFICATION,
    SECTION_IMAGES,
    SECTION_NORMATIVE,
    SECTION_PROVENANCE,
    SECTION_WARNING,
    WINDOW_HEADING,
    Dossier,
    DossierImage,
    DossierImageSeries,
    DossierImageWindow,
    DossierMap,
    DossierNormativeBlock,
    DossierTooLargeError,
)
from parcel_intel.domain.dossier_frames import (
    FRAME_CAPTION,
    FRAME_FLIGHT_NONE,
    FRAME_NO_ORTHO,
    FRAME_SECTION_NONE,
    FRAME_WARNING,
    SECTION_HISTORIC_FRAMES,
    DossierHistoricFrame,
    DossierHistoricFrames,
)
from parcel_intel.domain.dossier_inventory import (
    AERIAL_TEXT,
    BLOCK_AERIAL,
    BLOCK_BASIC,
    BLOCK_ROUTE,
    BLOCK_SURROUNDINGS,
    BLOCK_TECHNICAL,
    CRS_TEXT,
    FIELD_CHECK_TEXT,
    INVENTORY_INTRO,
    LABEL_CONNECTIONS,
    LABEL_CRS,
    LABEL_DOCUMENTATION,
    LABEL_END,
    LABEL_FUNCTIONAL,
    LABEL_INVENTORY_CODE,
    LABEL_LENGTH,
    LABEL_LOCATION,
    LABEL_OBSERVATIONS,
    LABEL_OFFICIAL_WIDTH,
    LABEL_PARTS,
    LABEL_PASSABILITY,
    LABEL_PASSAGE_LIMITS,
    LABEL_PLACES,
    LABEL_REAL_WIDTH,
    LABEL_SIGNAGE,
    LABEL_SLOPES,
    LABEL_START,
    LABEL_SURFACE,
    LABEL_SURROUNDINGS,
    LABEL_WORKS,
    NO_DATA_TEXT,
    SECTION_INVENTORY,
    VISIT_TEXT,
    InventorySheet,
    InventoryWidth,
    InventoryWidthEntry,
    coordinates_text,
    length_text,
    parts_text,
    start_end_points,
)
from parcel_intel.domain.historic_frame import FRAME_FLIGHT_ORDER, FRAME_FLIGHTS
from parcel_intel.domain.inventory_official_width import (
    WIDTH_TRAIL,
    WIDTH_TRAIL_NO_TYPE,
    WIDTH_TRAIL_UNNAMED,
    WIDTH_TRAIL_UNNAMED_NO_TYPE,
)
from parcel_intel.domain.public_candidate_card import PublicCandidateCard
from parcel_intel.domain.public_card import UNKNOWN_YEAR, PublicSource

DOSSIER_ALLOWED_ELEMENTS: frozenset[str] = frozenset(
    {
        "html",
        "head",
        "meta",
        "title",
        "style",
        "body",
        "header",
        "main",
        "section",
        "h1",
        "h2",
        "h3",
        "p",
        "a",
        "time",
        "dl",
        "dt",
        "dd",
        "ul",
        "li",
        "div",
        "figure",
        "figcaption",
        "img",
        "svg",
        "polyline",
        "line",
        "text",
        "blockquote",
        "code",
    }
)
"""Elementos que puede producir la plantilla. Uno nuevo se añade aquí en el mismo cambio."""

DOSSIER_IMAGE_SRC_PREFIXES: tuple[str, ...] = (
    "data:image/png;base64,",
    "data:image/jpeg;base64,",
)
"""Únicos comienzos admitidos de un `src`. #191 excluye su valor antes de buscar texto."""

TRACE_COLOR = "#d55e00"  # `--capa-candidato` del visor (#171, #178)

DOSSIER_CSS = "\n".join(
    [
        "@page { size: A4; margin: 15mm; }",
        "html { font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;"
        " color: #1a1a1a; background: #ffffff; line-height: 1.45; }",
        "body { max-width: 52rem; margin: 0 auto; padding: 1.5rem; }",
        ".cabecera { border-bottom: 2px solid #1a1a1a; margin-bottom: 1.5rem; }",
        ".cabecera h1 { margin: 0 0 0.25rem 0; font-size: 1.6rem; }",
        ".linea-fija { font-weight: bold; }",
        "h2 { font-size: 1.25rem; margin-top: 1.75rem; }",
        "h3 { font-size: 1.05rem; }",
        "dl { display: grid; grid-template-columns: max-content 1fr; gap: 0.2rem 1rem; }",
        "dt { font-weight: bold; }",
        "dd { margin: 0; overflow-wrap: anywhere; }",
        "code { font-family: ui-monospace, 'Courier New', monospace; overflow-wrap: anywhere; }",
        ".etiqueta { font-weight: bold; }",
        ".mapa svg { width: 100%; height: auto; border: 1px solid #8a8a8a; background: #f7f7f7; }",
        ".lienzo { position: relative; line-height: 0; }",
        ".lienzo img { width: 100%; height: auto; }",
        ".lienzo svg { position: absolute; top: 0; left: 0; width: 100%; height: 100%; }",
        f".trazo {{ fill: none; stroke: {TRACE_COLOR}; stroke-width: 3; stroke-linecap: round;"
        " stroke-linejoin: round; }",
        ".escala { stroke: #1a1a1a; stroke-width: 2; }",
        ".mapa text { font-size: 12px; fill: #1a1a1a; }",
        ".aviso { border: 3px solid #1a1a1a; padding: 0.75rem 1rem; margin-top: 1.75rem; }",
        ".cita-literal { white-space: pre-line; border-left: 3px solid #8a8a8a;"
        " margin: 0.5rem 0; padding-left: 1rem; }",
        ".fuentes > li { margin-bottom: 1rem; }",
        "@media print {",
        "  body { max-width: none; padding: 0; }",
        "  section { break-inside: auto; }",
        "  figure, .aviso { break-inside: avoid; }",
        "  img { max-width: 100%; }",
        "}",
    ]
)


INVENTORY_CSS = "\n".join(
    [
        ".casilla { border: 1px solid #8a8a8a; min-height: 2.5rem; padding: 0.2rem 0.4rem;"
        " font-style: italic; color: #4a4a4a; }",
        ".leyenda { font-style: italic; }",
        "@media print {",
        "  .casilla { break-inside: avoid; }",
        "}",
    ]
)
"""CSS de la ficha de inventario (#289). Se añade a `<style>` solo si el dossier la trae,
para que un dossier sin ella sea byte a byte el de #190 (ADR 0070). Las casillas dejan
hueco para escribir a mano sobre el papel."""


def _e(value: str) -> str:
    return html.escape(value, quote=True)


def _num(value: float) -> str:
    """Coordenada con un decimal exacto; nunca «-0.0»."""
    text = f"{value + 0.0:.1f}"
    return "0.0" if text == "-0.0" else text


def _format_date(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year}"


def _format_resolution(value: float) -> str:
    return RESOLUTION_TEXT.format(metros=format(value, "g").replace(".", ","))


def _points(part: Iterable[tuple[float, float]]) -> str:
    return " ".join(f"{_num(x)},{_num(y)}" for x, y in part)


def _view_box(width: int, height: int) -> str:
    return f"{_num(0)} {_num(0)} {_num(width)} {_num(height)}"


def _dl(rows: Iterable[tuple[str, str]]) -> list[str]:
    lines = ["<dl>"]
    for term, definition in rows:
        lines.append(f"<dt>{_e(term)}</dt><dd>{definition}</dd>")
    lines.append("</dl>")
    return lines


def _header(dossier: Dossier) -> list[str]:
    return header_section(dossier.generated_on)


def header_section(day: date) -> list[str]:
    """Cabecera validada (sitio, enlace, fecha y línea fija). Pública desde #571."""
    return [
        '<header class="cabecera">',
        f"<h1>{_e(DOSSIER_SITE_NAME)}</h1>",
        f'<p><a href="{_e(DOSSIER_SITE_URL)}">{_e(DOSSIER_SITE_URL)}</a></p>',
        f'<p>{_e(GENERATED_ON_LABEL)}: <time datetime="{day.isoformat()}">'
        f"{_format_date(day)}</time></p>",
        f'<p class="linea-fija">{_e(DOSSIER_SUPPORT_LINE)}</p>',
        "</header>",
    ]


def _map(item: DossierMap) -> list[str]:
    caption = _e(MAP_CAPTION)
    lines = [
        '<figure class="mapa">',
        f'<svg viewBox="{_view_box(item.width_px, item.height_px)}" role="img"'
        f' aria-label="{caption}">',
        f"<title>{caption}</title>",
    ]
    lines.extend(f'<polyline class="trazo" points="{_points(part)}"/>' for part in item.lines_px)
    y = item.height_px - 10.0
    lines.append(
        f'<line class="escala" x1="{_num(10.0)}" y1="{_num(y)}"'
        f' x2="{_num(10.0 + item.scale_bar_px)}" y2="{_num(y)}"/>'
    )
    lines.append(
        f'<text x="{_num(10.0)}" y="{_num(y - 6.0)}">'
        f"{_e(MAP_SCALE_TEXT.format(metros=item.scale_bar_m))}</text>"
    )
    lines.extend(["</svg>", f"<figcaption>{caption}</figcaption>", "</figure>"])
    return lines


def identification_section(dossier: Dossier, id_prefix: str = "", heading: str = "h2") -> list[str]:
    """Identificación del tramo con su mapa. Pública desde #571: el informe la reutiliza con
    un prefijo de id y otro nivel de título; con los valores por defecto es la del dossier."""
    ident = dossier.identification
    lines = [
        f'<section id="{id_prefix}identificacion">',
        f"<{heading}>{_e(SECTION_IDENTIFICATION)}</{heading}>",
    ]
    day = dossier.generated_on
    lines.extend(
        _dl(
            [
                (
                    LABEL_MUNICIPALITY,
                    f"{_e(ident.municipality_name)} ({_e(ident.municipality_code)})",
                ),
                (LABEL_INDICIO_TYPE, _e(dossier.card.label)),
                (LABEL_PUBLIC_ID, f"<code>{_e(ident.public_id)}</code>"),
                (
                    GENERATED_ON_LABEL,
                    f'<time datetime="{day.isoformat()}">{_format_date(day)}</time>',
                ),
            ]
        )
    )
    if ident.map is not None:
        lines.extend(_map(ident.map))
    lines.append("</section>")
    return lines


def evidence_section(dossier: Dossier, id_prefix: str = "", heading: str = "h2") -> list[str]:
    """Ficha de evidencia (sin el aviso, que va aparte). Pública desde #571."""
    card = dossier.card
    lines = [
        f'<section id="{id_prefix}ficha">',
        f"<{heading}>{_e(SECTION_EVIDENCE)}</{heading}>",
        f'<p class="etiqueta">{_e(card.label)}</p>',
        f"<p>{_e(card.text)}</p>",
    ]
    if isinstance(card, PublicCandidateCard):
        lines.extend(
            _dl([(LABEL_CONFIDENCE, _e(card.confidence_level)), (LABEL_METHOD, _e(card.method))])
        )
    else:
        lines.extend(
            _dl(
                [
                    (LABEL_CONFIDENCE, _e(card.confidence_level)),
                    (LABEL_CRITERION, _e(card.criterion)),
                ]
            )
        )
        lines.append(f"<p>{_e(card.criterion_description)}</p>")
    lines.append("</section>")
    return lines


def _dl_rows(rows: Iterable[tuple[str, str, str | None]]) -> list[str]:
    """Como `_dl`, con una clase opcional por `dd` (la `casilla`)."""
    lines = ["<dl>"]
    for term, definition, css_class in rows:
        opening = "<dd>" if css_class is None else f'<dd class="{_e(css_class)}">'
        lines.append(f"<dt>{_e(term)}</dt>{opening}{definition}</dd>")
    lines.append("</dl>")
    return lines


def _box(term: str, text: str) -> tuple[str, str, str | None]:
    return (term, _e(text), "casilla")


def _documentation(item: PublicSource) -> str:
    year = str(item.data_year) if item.data_year is not None else UNKNOWN_YEAR
    return (
        f"<li>{_e(item.label)}: {_e(item.source)}; {_e(LABEL_DATA_YEAR)}: {_e(year)}; "
        f"{_e(LABEL_RETRIEVED)}: {_format_date(item.retrieved_at)}</li>"
    )


def _width_trail(entry: InventoryWidthEntry) -> str:
    name, kind = entry.trail_name, entry.trail_type
    if name is not None and kind is not None:
        return WIDTH_TRAIL.format(nombre=name, tipo=kind)
    if name is not None:
        return WIDTH_TRAIL_NO_TYPE.format(nombre=name)
    if kind is not None:
        return WIDTH_TRAIL_UNNAMED.format(tipo=kind)
    return WIDTH_TRAIL_UNNAMED_NO_TYPE


def _official_width(width: InventoryWidth) -> str:
    """Anchura oficial citada (#290, ADR 0085): una entrada por vía, solo `ul`, `li` y
    `blockquote`, sin clases nuevas ni enlaces (las URL van en texto)."""
    parts = ["<ul>"]
    for entry in width.entries:
        parts.extend([f"<li>{_e(_width_trail(entry))}", "<ul>"])
        if entry.note is not None:
            parts.append(f"<li>{_e(entry.note)}</li>")
        if not entry.values:
            parts.append(f"<li>{_e(NO_DATA_TEXT)}</li>")
        for value in entry.values:
            parts.append(f"<li>{_e(value.text)}")
            if value.quote is not None:
                parts.append(f"<blockquote>{_e(value.quote)}</blockquote>")
            parts.extend(
                [
                    '<ul class="atribucion">',
                    *(f"<li>{_e(line)}</li>" for line in value.attribution),
                    "</ul></li>",
                ]
            )
        parts.append("</ul></li>")
    parts.append("</ul>")
    return "".join(parts)


def inventory_section(
    dossier: Dossier,
    sheet: InventorySheet,
    id_prefix: str = "",
    heading: str = "h2",
    aerial_text: str | None = None,
) -> list[str]:
    """Ficha de inventario (#289). Pública desde #571; los bloques siguen en `h3`. El informe
    pasa `aerial_text` porque su serie de imágenes está en el anexo, no en el documento."""
    ident = dossier.identification
    code = (
        f"<code>{_e(sheet.inventory_code)}</code>"
        if sheet.inventory_code is not None
        else _e(NO_DATA_TEXT)
    )
    documentation = "".join(
        ["<ul>", *(_documentation(item) for item in dossier.card.sources), "</ul>"]
    )
    start, end = start_end_points(sheet.stretch_m)
    connections = (
        "".join(["<ul>", *(f"<li>{_e(c.description)}</li>" for c in sheet.connections), "</ul>"])
        if sheet.connections
        else _e(NO_DATA_TEXT)
    )
    width = sheet.official_width
    official_width = _official_width(width) if width is not None else _e(NO_DATA_TEXT)
    if aerial_text is not None:
        aerial = aerial_text
    elif dossier.images is not None:
        aerial = AERIAL_TEXT.format(seccion=SECTION_IMAGES)
    else:
        aerial = NO_IMAGE_SERIES_TEXT
    lines = [
        f'<section id="{id_prefix}inventario">',
        f"<{heading}>{_e(SECTION_INVENTORY)}</{heading}>",
        f"<p>{_e(INVENTORY_INTRO)}</p>",
        f"<h3>{_e(BLOCK_BASIC)}</h3>",
    ]
    lines.extend(
        _dl_rows(
            [
                (LABEL_INVENTORY_CODE, code, None),
                (
                    LABEL_LOCATION,
                    f"{_e(ident.municipality_name)} ({_e(ident.municipality_code)})",
                    None,
                ),
                (LABEL_DOCUMENTATION, documentation, None),
                (LABEL_PARTS, _e(parts_text(sheet.stretch_m)), None),
                _box(LABEL_SIGNAGE, FIELD_CHECK_TEXT),
                _box(LABEL_PASSAGE_LIMITS, FIELD_CHECK_TEXT),
                _box(LABEL_OBSERVATIONS, FIELD_CHECK_TEXT),
            ]
        )
    )
    lines.append(f"<h3>{_e(BLOCK_ROUTE)}</h3>")
    lines.extend(
        _dl_rows(
            [
                (LABEL_START, _e(coordinates_text(start)), None),
                (LABEL_END, _e(coordinates_text(end)), None),
                (LABEL_CRS, _e(CRS_TEXT), None),
                (LABEL_PLACES, _e(NO_DATA_TEXT), None),
                (LABEL_CONNECTIONS, connections, None),
            ]
        )
    )
    lines.append(f"<h3>{_e(BLOCK_TECHNICAL)}</h3>")
    lines.extend(
        _dl_rows(
            [
                (LABEL_LENGTH, _e(length_text(sheet.stretch_m)), None),
                (LABEL_OFFICIAL_WIDTH, official_width, None),
                _box(LABEL_REAL_WIDTH, VISIT_TEXT),
                _box(LABEL_SURFACE, VISIT_TEXT),
                _box(LABEL_SLOPES, VISIT_TEXT),
                _box(LABEL_WORKS, VISIT_TEXT),
                _box(LABEL_PASSABILITY, VISIT_TEXT),
            ]
        )
    )
    lines.extend([f"<h3>{_e(BLOCK_SURROUNDINGS)}</h3>", f'<p class="leyenda">{_e(VISIT_TEXT)}</p>'])
    lines.extend(
        _dl_rows([_box(LABEL_SURROUNDINGS, VISIT_TEXT), _box(LABEL_FUNCTIONAL, VISIT_TEXT)])
    )
    lines.extend([f"<h3>{_e(BLOCK_AERIAL)}</h3>", f"<p>{_e(aerial)}</p>", "</section>"])
    return lines


def _chronological(window: DossierImageWindow) -> list[DossierImage]:
    return sorted(window.images, key=lambda image: image.period_start)  # sorted es estable


def _image(image: DossierImage, window: DossierImageWindow) -> list[str]:
    data = base64.b64encode(image.content).decode("ascii")
    lines = [
        '<figure class="imagen">',
        '<div class="lienzo">',
        f'<img src="data:{image.mime_type};base64,{data}" alt="{_e(image.alt_text)}"'
        f' width="{window.width_px}" height="{window.height_px}">',
        f'<svg viewBox="{_view_box(window.width_px, window.height_px)}"'
        ' preserveAspectRatio="none" aria-hidden="true">',
    ]
    lines.extend(
        f'<polyline class="trazo" points="{_points(part)}"/>' for part in window.stretch_px
    )
    lines.extend(
        [
            "</svg>",
            "</div>",
            f"<figcaption>{_e(image.period)} · {_e(image.attribution)}</figcaption>",
            "</figure>",
        ]
    )
    return lines


def _images(series: DossierImageSeries | None) -> list[str]:
    lines = ['<section id="imagenes">', f"<h2>{_e(SECTION_IMAGES)}</h2>"]
    if series is None:
        lines.append(f"<p>{_e(NO_IMAGE_SERIES_TEXT)}</p>")
    else:
        total = len(series.windows)
        for n, window in enumerate(series.windows, start=1):
            lines.append(f"<h3>{_e(WINDOW_HEADING.format(n=n, total=total))}</h3>")
            for image in _chronological(window):
                lines.extend(_image(image, window))
            if window.omissions:
                lines.append('<ul class="omisiones">')
                lines.extend(
                    f"<li>{_e(item.period)}: {_e(item.text)}</li>" for item in window.omissions
                )
                lines.append("</ul>")
        lines.extend(f'<p class="nota">{_e(note)}</p>' for note in series.notes)
    lines.append("</section>")
    return lines


def _historic_frame(frame: DossierHistoricFrame) -> list[str]:
    data = base64.b64encode(frame.content).decode("ascii")
    caption = FRAME_CAPTION.format(
        vuelo=frame.flight_label, fecha=frame.date_text, codigo=frame.frame_code
    )
    lines = [
        '<figure class="imagen">',
        '<div class="lienzo">',
        f'<img src="data:image/jpeg;base64,{data}" alt="{_e(frame.alt_text)}">',
        "</div>",
        f"<figcaption>{_e(caption)}</figcaption>",
        "</figure>",
        f'<p class="nota">{_e(FRAME_WARNING.format(metros=frame.margin_m))}</p>',
    ]
    lines.extend(
        _dl(
            [
                (LABEL_ATTRIBUTION, _e(frame.attribution)),
                (LABEL_LICENSE, _e(frame.provenance.license or "")),
                (LABEL_URL, f"<code>{_e(frame.download_url)}</code>"),
                (LABEL_RETRIEVED, _format_date(frame.provenance.retrieved_at)),
            ]
        )
    )
    return lines


def _historic_frames(block: DossierHistoricFrames) -> list[str]:
    lines = ['<section id="fotogramas">', f"<h2>{_e(SECTION_HISTORIC_FRAMES)}</h2>"]
    if not block.frames:
        lines.append(f"<p>{_e(FRAME_SECTION_NONE)}</p>")
    else:
        lines.append(f"<p>{_e(FRAME_NO_ORTHO)}</p>")
        shown = {frame.flight_label: frame for frame in block.frames}
        for flight_id in FRAME_FLIGHT_ORDER:
            label = FRAME_FLIGHTS[flight_id].label
            if label in shown:
                lines.extend(_historic_frame(shown[label]))
            else:
                lines.append(f'<p class="nota">{_e(FRAME_FLIGHT_NONE.format(vuelo=label))}</p>')
    lines.append("</section>")
    return lines


def _normative(block: DossierNormativeBlock) -> list[str]:
    lines = [
        '<section id="normativa">',
        f"<h2>{_e(SECTION_NORMATIVE)}</h2>",
        f"<p>{_e(block.intro)}</p>",
    ]
    for citation in block.citations:
        lines.extend(
            [
                '<div class="cita">',
                f"<h3>{_e(citation.heading)}</h3>",
                f'<blockquote class="cita-literal">{_e(citation.literal)}</blockquote>',
                '<ul class="atribucion">',
            ]
        )
        lines.extend(f"<li>{_e(line)}</li>" for line in citation.attribution)
        lines.extend(["</ul>", "</div>"])
    lines.append("</section>")
    return lines


def _warning(dossier: Dossier) -> list[str]:
    return [
        '<section id="aviso" class="aviso">',
        f"<h2>{_e(SECTION_WARNING)}</h2>",
        f"<p>{_e(dossier.card.warning)}</p>",
        "</section>",
    ]


def card_source_item(item: PublicSource) -> list[str]:
    """Una fuente de la ficha en la lista de procedencia. Pública desde #571."""
    year = str(item.data_year) if item.data_year is not None else UNKNOWN_YEAR
    lines = ["<li>", f"<p>{_e(item.label)}</p>"]
    lines.extend(
        _dl(
            [
                (LABEL_SOURCE, _e(item.source)),
                (LABEL_DATA_YEAR, _e(year)),
                (LABEL_URL, f"<code>{_e(item.url)}</code>"),
                (LABEL_RETRIEVED, _format_date(item.retrieved_at)),
                (LABEL_LICENSE, _e(item.license)),
                (LABEL_ATTRIBUTION, _e(item.attribution)),
            ]
        )
    )
    lines.append("</li>")
    return lines


def _image_source(image: DossierImage) -> list[str]:
    provenance = image.provenance
    lines = ["<li>", f"<p>{_e(IMAGE_SOURCE_LABEL.format(periodo=image.period))}</p>"]
    lines.extend(
        _dl(
            [
                (LABEL_SOURCE, _e(provenance.source)),
                (LABEL_PERIOD, _e(image.period)),
                (LABEL_RESOLUTION, _e(_format_resolution(image.resolution_m))),
                (LABEL_URL, f"<code>{_e(provenance.url)}</code>"),
                (LABEL_RETRIEVED, _format_date(provenance.retrieved_at)),
                (LABEL_LICENSE, _e(provenance.license or "")),
                (LABEL_ATTRIBUTION, _e(image.attribution)),
            ]
        )
    )
    lines.append("</li>")
    return lines


def _provenance(dossier: Dossier) -> list[str]:
    lines = [
        '<section id="procedencia">',
        f"<h2>{_e(SECTION_PROVENANCE)}</h2>",
        '<ul class="fuentes">',
    ]
    for item in dossier.card.sources:
        lines.extend(card_source_item(item))
    if dossier.images is not None:
        for window in dossier.images.windows:
            for image in _chronological(window):
                lines.extend(_image_source(image))
    lines.append("</ul>")
    if dossier.card.omission_notice is not None:
        lines.append(f"<p>{_e(dossier.card.omission_notice)}</p>")
    lines.append("</section>")
    return lines


def render_dossier(dossier: Dossier) -> str:
    """HTML completo y determinista del dossier.

    Lanza `DossierTooLargeError` si el HTML pasa de `DOSSIER_MAX_BYTES` bytes en UTF-8
    (el tope es inclusivo: igual al tope, vale)."""
    title = f"{DOSSIER_SITE_NAME} · {dossier.card.label} · {dossier.identification.public_id}"
    css = DOSSIER_CSS if dossier.inventory is None else f"{DOSSIER_CSS}\n{INVENTORY_CSS}"
    lines = [
        "<!doctype html>",
        '<html lang="es">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_e(title)}</title>",
        f"<style>\n{css}\n</style>",
        "</head>",
        "<body>",
    ]
    lines.extend(_header(dossier))
    lines.append("<main>")
    lines.extend(identification_section(dossier))
    lines.extend(evidence_section(dossier))
    if dossier.inventory is not None:  # sin contenido, no hay sección (lección de #189)
        lines.extend(inventory_section(dossier, dossier.inventory))
    lines.extend(_images(dossier.images))
    if dossier.historic_frames is not None:  # sin marca de textos, la sección se omite (#628)
        lines.extend(_historic_frames(dossier.historic_frames))
    if dossier.normative is not None:
        lines.extend(_normative(dossier.normative))
    lines.extend(_warning(dossier))
    lines.extend(_provenance(dossier))
    lines.extend(["</main>", "</body>", "</html>"])
    document = "\n".join(lines) + "\n"
    size = len(document.encode("utf-8"))
    if size > DOSSIER_MAX_BYTES:
        raise DossierTooLargeError(size, DOSSIER_MAX_BYTES)
    return document
