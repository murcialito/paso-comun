"""Plantilla HTML del informe por destinatario y de su índice (historia #571, ADR 0162).

`render_report(document)` y `render_report_index(...)` son puras y deterministas: la fecha
entra en el documento, no hay reloj. Cada HTML es autocontenido como el dossier (ADR 0061):
CSS en `<style>`, sin JavaScript, sin imágenes externas y con un único `href`, el del sitio.
Los anexos y el índice se citan como texto, sin enlace (CA9).

El cuerpo reutiliza las secciones del dossier (`dossier_render`) con un prefijo de id por
tramo. El aviso general (`WARNING`) y la línea fija salen una sola vez; el añadido de
Catastro de cada ficha va en su tramo. Todo valor interpolado pasa por `html.escape`.
"""

import html
from collections.abc import Iterable, Mapping
from datetime import date

from parcel_intel.domain.dossier import DOSSIER_SITE_NAME, SECTION_WARNING
from parcel_intel.domain.dossier_render import (
    DOSSIER_ALLOWED_ELEMENTS,
    DOSSIER_CSS,
    INVENTORY_CSS,
    card_source_item,
    evidence_section,
    header_section,
    identification_section,
    inventory_section,
)
from parcel_intel.domain.municipal_report import ReportIndex, ReportStretch, ReportSummary
from parcel_intel.domain.public_candidate_card import PublicCandidateCard
from parcel_intel.domain.public_card import WARNING, PublicSource
from parcel_intel.domain.report_document import (
    REPORT_MAX_BYTES,
    ReportDocument,
    catastro_addendum,
    report_text,
    stretch_count_text,
)

REPORT_ALLOWED_ELEMENTS: frozenset[str] = DOSSIER_ALLOWED_ELEMENTS | frozenset(
    {"table", "thead", "tbody", "tr", "th", "td"}
)
"""Elementos que pueden producir las plantillas del informe y del índice."""

REPORT_CSS = "\n".join(
    [
        "table { border-collapse: collapse; width: 100%; }",
        "th, td { border: 1px solid #8a8a8a; padding: 0.2rem 0.4rem; text-align: left;"
        " vertical-align: top; }",
        ".tramo { border-top: 2px solid #1a1a1a; margin-top: 2rem; }",
        ".firma { min-height: 4rem; border-bottom: 1px solid #8a8a8a; }",
        "@media print {",
        "  .tramo { break-before: page; }",
        "  tr { break-inside: avoid; }",
        "}",
    ]
)


class ReportTooLargeError(ValueError):
    """Un HTML del informe (cuerpo o índice) pasa de `REPORT_MAX_BYTES`."""

    def __init__(self, size_bytes: int, max_bytes: int) -> None:
        self.size_bytes = size_bytes
        self.max_bytes = max_bytes
        super().__init__(
            f"informe: el HTML ocupa {size_bytes} bytes y el tope es {max_bytes} bytes"
        )


def check_report_size(document: str) -> str:
    """Devuelve `document` si cabe en `REPORT_MAX_BYTES` (UTF-8, inclusivo); si no, lanza
    `ReportTooLargeError`. Vale para el cuerpo, cada anexo y el índice (CA5)."""
    size = len(document.encode("utf-8"))
    if size > REPORT_MAX_BYTES:
        raise ReportTooLargeError(size, REPORT_MAX_BYTES)
    return document


def _e(value: str) -> str:
    return html.escape(value, quote=True)


def _format_date(value: date) -> str:
    return f"{value.day:02d}/{value.month:02d}/{value.year}"


def _dl(rows: Iterable[tuple[str, str]]) -> list[str]:
    lines = ["<dl>"]
    lines.extend(f"<dt>{_e(term)}</dt><dd>{definition}</dd>" for term, definition in rows)
    lines.append("</dl>")
    return lines


def _ul(items: Iterable[str]) -> str:
    return "".join(["<ul>", *(f"<li>{item}</li>" for item in items), "</ul>"])


def _document(title: str, css: str, body: list[str]) -> str:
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
        *body,
        "</body>",
        "</html>",
    ]
    return check_report_size("\n".join(lines) + "\n")


def _conditions(stretch: ReportStretch) -> str:
    return "; ".join(report_text(f"CONDITION_{c}") for c in stretch.conditions)


def _cover(document: ReportDocument) -> list[str]:
    report = document.report
    lines = ['<section id="portada">', f"<h2>{_e(report_text('TITLE'))}</h2>"]
    lines.extend(
        _dl(
            [
                (report_text("LABEL_RECIPIENT"), _e(report.recipient_name)),
                (
                    report_text("LABEL_MUNICIPALITY"),
                    f"{_e(document.municipality_name)} ({_e(report.municipality_code)})",
                ),
                (report_text("SUMMARY_STRETCHES"), _e(stretch_count_text(len(report.stretches)))),
            ]
        )
    )
    lines.append("</section>")
    return lines


def _letter(document: ReportDocument) -> list[str]:
    lines = ['<section id="carta">', f"<h2>{_e(report_text('SECTION_LETTER'))}</h2>"]
    lines.extend(f"<p>{_e(paragraph)}</p>" for paragraph in document.letter.paragraphs)
    lines.extend([f'<div class="firma">{_e(document.letter.signature)}</div>', "</section>"])
    return lines


def _index(document: ReportDocument) -> list[str]:
    lines = [
        '<section id="indice">',
        f"<h2>{_e(report_text('SECTION_INDEX'))}</h2>",
        "<table>",
        "<thead>",
        f"<tr><th>{_e(report_text('INDEX_COL_NUMBER'))}</th>"
        f"<th>{_e(report_text('INDEX_COL_PUBLIC_ID'))}</th>"
        f"<th>{_e(report_text('INDEX_COL_TYPE'))}</th></tr>",
        "</thead>",
        "<tbody>",
    ]
    for n, (stretch, dossier) in enumerate(
        zip(document.report.stretches, document.dossiers, strict=True), start=1
    ):
        lines.append(
            f"<tr><td>{n}</td><td><code>{_e(dossier.identification.public_id)}</code></td>"
            f"<td>{_e(_conditions(stretch))}</td></tr>"
        )
    lines.extend(["</tbody>", "</table>", "</section>"])
    return lines


def _summary(summary: ReportSummary) -> list[str]:
    by_type = _ul(
        f"{_e(report_text(f'CONDITION_{condition}'))}: {count}"
        for condition, count in summary.type_counts
    )
    by_state = _ul(
        f"{_e(report_text(f'LEGAL_{state}'))}: {count}"
        for state, count in summary.legal_state_counts
        if count
    )
    field = (
        report_text("FIELD_sin_comprobar")
        if summary.field_checked == 0
        else report_text(
            "SUMMARY_FIELD_CHECKED", n=summary.field_checked, total=summary.stretch_count
        )
    )
    lines = ['<section id="resumen">', f"<h2>{_e(report_text('SECTION_SUMMARY'))}</h2>"]
    lines.extend(
        _dl(
            [
                (report_text("SUMMARY_STRETCHES"), _e(stretch_count_text(summary.stretch_count))),
                (report_text("SUMMARY_BY_TYPE"), by_type),
                (report_text("SUMMARY_BY_LEGAL_STATE"), by_state),
                (report_text("SUMMARY_WITH_HISTORIC_MAP"), str(summary.with_historic_map)),
                (report_text("SUMMARY_FIELD_CHECK"), _e(field)),
                (report_text("SUMMARY_WITHOUT_PRIORITY"), str(summary.without_priority)),
            ]
        )
    )
    lines.extend([f"<p>{_e(summary.priority_note)}</p>", "</section>"])
    return lines


def _historic_maps(stretch: ReportStretch) -> str:
    if not stretch.evidence.historic_maps:
        return _e(report_text("HISTORIC_MAPS_NONE"))
    items: list[str] = []
    for item in stretch.evidence.historic_maps:
        source = report_text(f"SOURCE_{item.source}")
        value = report_text(f"HISTORIC_{item.value}")
        if item.years is None:
            items.append(_e(report_text("HISTORIC_MAP_LINE", fuente=source, valor=value)))
        else:
            start, end = item.years.first, item.years.last
            years = str(start) if start == end else f"{start}–{end}"
            items.append(
                _e(report_text("HISTORIC_MAP_LINE_YEARS", fuente=source, valor=value, anios=years))
            )
    return _ul(items)


def _review_order(stretch: ReportStretch, note: str) -> str:
    if stretch.priority_score is not None:
        text = report_text("REVIEW_ORDER_SCORE", n=stretch.priority_score)
    else:
        text = report_text("REVIEW_ORDER_NONE", motivo=stretch.priority_reason or "")
    return f"{_e(text)}. {_e(note)}"


def _stretch(document: ReportDocument, n: int, total: int) -> list[str]:
    stretch = document.report.stretches[n - 1]
    dossier = document.dossiers[n - 1]
    annex = document.annexes[n - 1]
    prefix = f"t{n}-"
    lines = [
        f'<div class="tramo" id="t{n}">',
        f"<h2>{_e(report_text('STRETCH_HEADING', n=n, total=total))}</h2>",
    ]
    lines.extend(identification_section(dossier, prefix, "h3"))
    lines.extend(evidence_section(dossier, prefix, "h3"))
    card = dossier.card
    assert isinstance(card, PublicCandidateCard)  # lo garantiza `ReportDocument`
    addendum = catastro_addendum(card)
    if addendum is not None:
        lines.extend(
            [
                f'<section id="{prefix}catastro">',
                f"<h3>{_e(report_text('STRETCH_CATASTRO_NOTE'))}</h3>",
                f"<p>{_e(addendum)}</p>",
                "</section>",
            ]
        )
    lines.extend(
        [
            f'<section id="{prefix}evidencia">',
            f"<h3>{_e(report_text('SECTION_STRETCH_EVIDENCE'))}</h3>",
        ]
    )
    lines.extend(
        _dl(
            [
                (
                    report_text("LABEL_COMPETENCE"),
                    _e(report_text(f"AREA_{stretch.competence_area}")),
                ),
                (
                    report_text("LABEL_LEGAL_STATE"),
                    _e(report_text(f"LEGAL_{stretch.evidence.legal_state}")),
                ),
                (report_text("LABEL_HISTORIC_MAPS"), _historic_maps(stretch)),
                (
                    report_text("LABEL_REVIEW_ORDER"),
                    _review_order(stretch, document.report.summary.priority_note),
                ),
                (report_text("LABEL_FIELD_CHECK"), _e(report_text(f"FIELD_{stretch.field_check}"))),
            ]
        )
    )
    lines.append("</section>")
    if dossier.inventory is not None:
        lines.extend(
            inventory_section(
                dossier,
                dossier.inventory,
                prefix,
                "h3",
                aerial_text=report_text(
                    "INVENTORY_AERIAL_IN_ANNEX"
                    if dossier.images is not None
                    else "INVENTORY_NO_IMAGES"
                ),
            )
        )
    lines.extend(
        [
            f'<section id="{prefix}anexo">',
            f"<h3>{_e(report_text('LABEL_ANNEX'))}</h3>",
            f"<p>{_e(report_text('ANNEX_LINE', n=annex.number, fichero=annex.file_name))}</p>",
            f"<p>{_e(report_text('ANNEX_NOTE'))}</p>",
            "</section>",
            "</div>",
        ]
    )
    return lines


def _warning() -> list[str]:
    return [
        '<section id="aviso" class="aviso">',
        f"<h2>{_e(SECTION_WARNING)}</h2>",
        f"<p>{_e(WARNING)}</p>",
        "</section>",
    ]


def _provenance(document: ReportDocument) -> list[str]:
    lines = [
        '<section id="procedencia">',
        f"<h2>{_e(report_text('SECTION_PROVENANCE'))}</h2>",
        '<ul class="fuentes">',
    ]
    seen: list[PublicSource] = []
    for dossier in document.dossiers:
        for item in dossier.card.sources:
            if item not in seen:
                seen.append(item)
    for item in seen:
        lines.extend(card_source_item(item))
    lines.append("</ul>")
    notices = [d.card.omission_notice for d in document.dossiers if d.card.omission_notice]
    if notices:
        lines.append(f"<p>{_e(notices[0])}</p>")
    lines.append("</section>")
    return lines


def render_report(document: ReportDocument) -> str:
    """HTML completo y determinista del cuerpo de un informe (sin la serie de imágenes, que
    va en los anexos). Lanza `ReportTooLargeError` si pasa de `REPORT_MAX_BYTES`."""
    report = document.report
    title = (
        f"{DOSSIER_SITE_NAME} · {report_text('TITLE')} · "
        f"{document.municipality_name} ({report.municipality_code})"
    )
    with_inventory = any(d.inventory is not None for d in document.dossiers)
    css = "\n".join([DOSSIER_CSS, *([INVENTORY_CSS] if with_inventory else []), REPORT_CSS])
    body = header_section(document.generated_on)
    body.append("<main>")
    body.extend(_cover(document))
    body.extend(_letter(document))
    body.extend(_index(document))
    body.extend(_summary(report.summary))
    total = len(report.stretches)
    for n in range(1, total + 1):
        body.extend(_stretch(document, n, total))
    body.extend(_warning())
    body.extend(_provenance(document))
    body.append("</main>")
    return _document(title, css, body)


def render_report_index(
    index: ReportIndex,
    generated_on: date,
    names: Mapping[str, str],
    file_names: Mapping[str, str],
) -> str:
    """HTML del índice de un destinatario: una fila por municipio (código, nombre, tramos y
    fichero como texto, sin enlace). `names` y `file_names` van por código INE."""
    title = report_text("INDEX_TITLE", destinatario=index.recipient_name)
    body = header_section(generated_on)
    body.extend(
        [
            "<main>",
            '<section id="indice">',
            f"<h2>{_e(title)}</h2>",
            f"<p>{_e(report_text('INDEX_SECTION'))}: "
            f"{_e(stretch_count_text(index.total_stretches))}</p>",
            "<table>",
            "<thead>",
            f"<tr><th>{_e(report_text('INDEX_COL_CODE'))}</th>"
            f"<th>{_e(report_text('INDEX_COL_NAME'))}</th>"
            f"<th>{_e(report_text('INDEX_COL_STRETCHES'))}</th>"
            f"<th>{_e(report_text('INDEX_COL_FILE'))}</th></tr>",
            "</thead>",
            "<tbody>",
        ]
    )
    for entry in index.entries:
        code = entry.municipality_code
        body.append(
            f"<tr><td>{_e(code)}</td><td>{_e(names[code])}</td>"
            f"<td>{entry.stretch_count}</td><td><code>{_e(file_names[code])}</code></td></tr>"
        )
    body.extend(["</tbody>", "</table>", "</section>"])
    body.extend(_warning())
    body.append("</main>")
    return _document(f"{DOSSIER_SITE_NAME} · {title}", f"{DOSSIER_CSS}\n{REPORT_CSS}", body)


__all__ = [
    "REPORT_ALLOWED_ELEMENTS",
    "REPORT_CSS",
    "REPORT_MAX_BYTES",
    "ReportTooLargeError",
    "check_report_size",
    "render_report",
    "render_report_index",
]
