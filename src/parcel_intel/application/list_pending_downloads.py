"""Lista de descargas manuales pendientes por municipio (historia #962). Cálculo puro."""

from collections.abc import Mapping, Sequence
from datetime import date

from parcel_intel.domain.manual_download import (
    DOCUMENT_LIST_LINES,
    MANUAL_SOURCES,
    DownloadState,
    ManualDownloadStatus,
    ManualSource,
    Municipality,
    Scope,
)

# present[(id de fuente, clave)] = (fecha de modificación más reciente, nº de ficheros);
# la clave es el INE en ámbito municipio y "" en los demás.
Present = Mapping[tuple[str, str], tuple[date, int]]


def _state(source: ManualSource, found: bool) -> DownloadState:
    if found:
        return DownloadState.PRESENT
    return DownloadState.MISSING if source.blocking else DownloadState.OPTIONAL_MISSING


def list_pending_downloads(
    municipalities: Sequence[Municipality], present: Present
) -> list[ManualDownloadStatus]:
    """Estados ordenados por INE (líneas por municipio) y luego por id de fuente."""
    ordered = sorted(municipalities, key=lambda m: m.ine_code)
    result: list[ManualDownloadStatus] = []
    for source in MANUAL_SOURCES:
        if source.scope is Scope.MUNICIPALITY:
            for municipality in ordered:
                hit = present.get((source.id, municipality.ine_code))
                result.append(
                    ManualDownloadStatus(
                        source=source,
                        state=_state(source, hit is not None),
                        municipalities=(municipality,),
                        modified=hit[0] if hit else None,
                        sheets=hit[1] if hit else 0,
                    )
                )
        else:
            hit = present.get((source.id, ""))
            result.append(
                ManualDownloadStatus(
                    source=source,
                    state=_state(source, hit is not None),
                    municipalities=tuple(ordered),
                    modified=hit[0] if hit else None,
                    sheets=hit[1] if hit and source.scope is Scope.SHEET else 0,
                )
            )
    for line in DOCUMENT_LIST_LINES:
        result.append(
            ManualDownloadStatus(
                source=line,
                state=DownloadState.UNCHECKED,
                municipalities=tuple(ordered),
                modified=None,
                sheets=0,
            )
        )
    return sorted(
        result,
        key=lambda s: (
            s.source.scope is not Scope.MUNICIPALITY,
            s.municipalities[0].ine_code if s.source.scope is Scope.MUNICIPALITY else "",
            s.source.id,
        ),
    )


def render_markdown(statuses: Sequence[ManualDownloadStatus]) -> str:
    lines = [
        "# Descargas manuales pendientes",
        "",
        "Generado por `descargas-pendientes` mirando `data/raw/`. Uso interno: no se publica.",
        "",
    ]
    for status in statuses:
        source = status.source
        who = ", ".join(f"{m.ine_code} {m.name}" for m in status.municipalities)
        copy = f"copia del {status.modified.isoformat()}" if status.modified else "sin copia local"
        if status.sheets:
            copy += f", {status.sheets} ficheros"
        lines.append(f"## {source.name}")
        lines.append(f"- Estado: `{status.state.value}` ({copy})")
        lines.append(f"- Sirve a: {who}")
        lines.append(f"- Descarga: {source.url}")
        lines.append(f"- Destino: `data/raw/{source.relative_path}`")
        lines.append(f"- Bloquea: {source.blocks}")
        lines.append("")
    return "\n".join(lines)
