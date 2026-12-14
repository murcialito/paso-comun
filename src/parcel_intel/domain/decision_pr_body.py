"""Cuerpo de la PR de decisiones del backoffice — historia #709 (hija A2 de #707).

Texto fijo en castellano más lo que cuentan los resúmenes de importación: recuentos, ids de las
decisiones saltadas (máx. 200 por lista, «y N más») y el código de los municipios que fallaron.
Nada que venga de un fichero libre: ni notas, ni alias, ni fotos, ni huellas.

Barrera final `pr_body_problems`: ningún `@`, ninguna forma de referencia catastral ni de
localizador de parcela, a lo sumo 60.000 caracteres y solo caracteres de una lista blanca. Si el
cuerpo no la pasa, `decision_pr_body` lanza sin repetir ningún valor. Solo stdlib.
"""

import re
from collections.abc import Sequence
from typing import Final

from parcel_intel.domain.import_summary import ImportSummary, MunicipalSummary
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE
from parcel_intel.domain.strip_package import STRIP_ID_RE, WITHDRAWN_STRIP_ID_RE

MAX_IDS_PER_LIST: Final = 200
MAX_BODY_CHARS: Final = 60_000

_COMMIT_RE: Final = re.compile(r"[0-9a-f]{40}")
_ALLOWED_RE: Final = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 \n.,:;()/\-«»#*]*")
_STRIP_ID_TOKEN_RE: Final = re.compile(
    r"franjas/(?:" + STRIP_ID_RE.pattern.removeprefix("^").removesuffix("$") + ")"
)
"""Un id de franja del resumen (`franjas/<señal>/<pieza>`, historia #775): lleva «_» en la señal,
que la lista blanca no admite en ningún otro sitio (#709: nombres de fichero)."""
_WITHDRAWN_PREFIX: Final = "franjas/retirado/"
INTERNAL_RECORD_LABEL: Final = "trozos retirados (registro interno, no publica nada)"
"""Cómo presenta la PR las listas de ids de trozos retirados (#785, ADR 0138 §6)."""
_CAPS: Final = (MAX_IDS_PER_LIST, 100, 50, 20, 10, 0)

_TITLES: Final = {
    "candidatos": "Candidatos a corte",
    "indicios": "Indicios de tramos",
    "campo": "Comprobaciones de campo",
    "franjas": "Indicios de franja",
}


class InvalidDecisionPrBodyError(ValueError):
    """El cuerpo no se puede componer o no pasa la barrera final (sin valores)."""


def pr_body_problems(text: str) -> tuple[str, ...]:
    """Motivos (sin valores) por los que `text` no puede ser el cuerpo de la PR."""
    problems: list[str] = []
    if "@" in text:
        problems.append("lleva una arroba")
    if CADASTRAL_REFERENCE_RE.search(text):
        problems.append("lleva algo con forma de referencia catastral")
    if PARCEL_LOCATOR_RE.search(text):
        problems.append("lleva algo con forma de localizador de parcela")
    if len(text) > MAX_BODY_CHARS:
        problems.append("pasa del máximo de caracteres")
    if _ALLOWED_RE.fullmatch(_STRIP_ID_TOKEN_RE.sub("", text)) is None:
        problems.append("lleva un carácter fuera de la lista blanca")
    return tuple(problems)


def _is_withdrawn(item_id: str) -> bool:
    return item_id.startswith(_WITHDRAWN_PREFIX) and (
        WITHDRAWN_STRIP_ID_RE.fullmatch(item_id.removeprefix("franjas/")) is not None
    )


def _id_list(label: str, ids: tuple[str, ...], cap: int) -> list[str]:
    if not ids:
        return []
    shown = ids[:cap]
    lines = [f"- {label} ({len(ids)}):"]
    lines.extend(f"  - {item}" for item in shown)
    if len(ids) > len(shown):
        lines.append(f"  - y {len(ids) - len(shown)} más")
    return lines


def _municipal_lines(item: MunicipalSummary, cap: int) -> list[str]:
    if item.status == "fallo":
        return [f"### Municipio {item.code}", "", "- Falló: no se escribió nada."]
    lines = [
        f"### Municipio {item.code}",
        "",
        f"- Nuevas {item.new}, actualizadas {item.updated}, sin cambios {item.unchanged}, "
        f"conservadas {item.kept}; ficheros escritos {item.files}.",
    ]
    for label, ids in (("Caducadas, saltadas", item.stale), ("Ausentes, saltadas", item.missing)):
        lines += _id_list(label, tuple(i for i in ids if not _is_withdrawn(i)), cap)
        lines += _id_list(
            f"{label}, {INTERNAL_RECORD_LABEL}",
            tuple(i for i in ids if _is_withdrawn(i)),
            cap,
        )
    return lines


def _compose(summaries: Sequence[ImportSummary], commit: str, cap: int) -> str:
    lines = [
        "# Decisiones del backoffice",
        "",
        "Esta PR importa a curated/ las decisiones exportadas del backoffice. "
        "La fusiona solo el fundador. Se regenera en cada pasada del importador.",
        "",
        "Las decisiones caducadas o ausentes se saltan y se listan aquí: hay que volver a "
        "decidirlas sobre el elemento actual. Solo hay recuentos e ids.",
    ]
    for summary in summaries:
        lines += ["", f"## {_TITLES[summary.importer]}"]
        if not summary.municipalities:
            lines += ["", "Sin municipios."]
        for item in summary.municipalities:
            lines += [""] + _municipal_lines(item, cap)
    lines += ["", f"Commit de main usado: {commit}", ""]
    return "\n".join(lines)


def decision_pr_body(summaries: Sequence[ImportSummary], commit: str) -> str:
    """El cuerpo de la PR. Recorta las listas de ids hasta que cabe en el máximo."""
    if not _COMMIT_RE.fullmatch(commit):
        raise InvalidDecisionPrBodyError("el commit debe tener 40 caracteres hexadecimales")
    text = ""
    for cap in _CAPS:
        text = _compose(summaries, commit, cap)
        if len(text) <= MAX_BODY_CHARS:
            break
    if problems := pr_body_problems(text):
        raise InvalidDecisionPrBodyError("el cuerpo no pasa la barrera: " + "; ".join(problems))
    return text
