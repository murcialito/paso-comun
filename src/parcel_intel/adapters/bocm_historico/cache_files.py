"""Caché del BOCM histórico sobre la disposición que ya existe, sin migrarla (ADR 0141 §5).

- `texto/<año>/<parte>.txt` (páginas unidas con `PAGE_SEPARATOR`) y `<parte>.procedencia.json`
  (`fuente`, `url`, `fecha_descarga`, `sha256_pdf`, `paginas`, `licencia`, `redistribucion`;
  `extractor` solo en lo nuevo; otra clave se ignora);
- `pdf/<año>/<parte>.pdf` (lo nuevo; puede faltar en lo heredado);
- `recorrido/hechos.txt` (se añaden líneas) y `recorrido/fallos*.txt` (se leen todos; solo se
  escribe `fallos.txt`, TSV `parte \\t url \\t motivo`). `coincidencias.jsonl` no se toca.

Escritura atómica, la procedencia la última; nunca se sobrescribe un fichero.
"""

import json
from datetime import date
from pathlib import Path
from typing import Any

from parcel_intel.adapters.bocm_historico._atomic import write_new
from parcel_intel.domain.bocm_historic import (
    HISTORIC_SOURCE,
    INTERNAL_REDISTRIBUTION,
    PAGE_SEPARATOR,
    BulletinPartId,
    BulletinTextRecord,
    CacheProblem,
    parse_bulletin_slug,
)

DEFAULT_CACHE_ROOT = Path("data/raw/bocm_historico")
PROVENANCE_SUFFIX = ".procedencia.json"
REQUIRED_KEYS = (
    "fuente",
    "url",
    "fecha_descarga",
    "sha256_pdf",
    "paginas",
    "licencia",
    "redistribucion",
)
_SEPARATOR = PAGE_SEPARATOR.encode("utf-8")


class BocmHistoricCacheFiles:
    def __init__(self, root: Path) -> None:
        self._root = root

    # --- Rutas ------------------------------------------------------------------------

    @property
    def _log_dir(self) -> Path:
        return self._root / "recorrido"

    def _text_dir(self, year: int) -> Path:
        return self._root / "texto" / f"{year:04d}"

    def _text_path(self, part_id: BulletinPartId) -> Path:
        return self._text_dir(parse_bulletin_slug(part_id).year) / f"{part_id}.txt"

    def _provenance_path(self, part_id: BulletinPartId) -> Path:
        return self._text_dir(parse_bulletin_slug(part_id).year) / f"{part_id}{PROVENANCE_SUFFIX}"

    # --- Lectura ----------------------------------------------------------------------

    def issues_done(self) -> frozenset[str]:
        path = self._log_dir / "hechos.txt"
        if not path.is_file():
            return frozenset()
        return frozenset(path.read_text(encoding="utf-8").split())

    def failure_log(self) -> tuple[tuple[str, str], ...]:
        entries: list[tuple[str, str]] = []
        for path in sorted(self._log_dir.glob("fallos*.txt")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                columns = line.split("\t")
                entries.append((columns[0].strip(), columns[2] if len(columns) > 2 else ""))
        return tuple(entries)

    def has_part(self, part_id: BulletinPartId) -> bool:
        try:
            return self._provenance_path(part_id).is_file()
        except ValueError:
            return False

    def record(self, part_id: BulletinPartId) -> BulletinTextRecord | None:
        try:
            path = self._provenance_path(part_id)
        except ValueError:
            return None
        if not path.is_file():
            return None
        record, _ = _read_record(path)
        return record

    def text_records(self, year: int) -> tuple[BulletinTextRecord, ...]:
        records: list[BulletinTextRecord] = []
        for path in sorted(self._text_dir(year).glob(f"*{PROVENANCE_SUFFIX}")):
            record, _ = _read_record(path)
            if record is not None:
                records.append(record)
        return tuple(records)

    def pages(self, part_id: BulletinPartId) -> tuple[str, ...]:
        data = self._text_path(part_id).read_bytes()
        if not data:
            record = self.record(part_id)
            if record is not None and record.pages == 0:
                return ()
        return tuple(data.decode("utf-8").split(PAGE_SEPARATOR))

    def problems(self, year: int) -> tuple[CacheProblem, ...]:
        folder = self._text_dir(year)
        if not folder.is_dir():
            return ()
        problems: list[CacheProblem] = []
        provenances = sorted(folder.glob(f"*{PROVENANCE_SUFFIX}"))
        stems = {p.name[: -len(PROVENANCE_SUFFIX)] for p in provenances}
        for path in provenances:
            relative = str(path.relative_to(self._root))
            record, reasons = _read_record(path)
            problems.extend(CacheProblem(relative, reason) for reason in reasons)
            text = path.with_name(path.name[: -len(PROVENANCE_SUFFIX)] + ".txt")
            if not text.is_file():
                problems.append(CacheProblem(relative, "procedencia sin texto"))
                continue
            if record is not None and not _pages_match(record.pages, text.read_bytes()):
                problems.append(
                    CacheProblem(relative, "paginas no coincide con las páginas del texto")
                )
        for text in sorted(folder.glob("*.txt")):
            if text.stem not in stems:
                problems.append(
                    CacheProblem(str(text.relative_to(self._root)), "texto sin procedencia")
                )
        return tuple(problems)

    # --- Escritura --------------------------------------------------------------------

    def save_part(self, record: BulletinTextRecord, pdf: bytes, pages: tuple[str, ...]) -> None:
        part_id = record.slug.part_id
        year = record.slug.year
        provenance = self._provenance_path(part_id)
        if provenance.exists():
            write_new(provenance, b"")  # levanta: nunca se sobrescribe
        write_new(self._root / "pdf" / f"{year:04d}" / f"{part_id}.pdf", pdf)
        write_new(self._text_path(part_id), PAGE_SEPARATOR.join(pages).encode("utf-8"))
        payload: dict[str, Any] = {
            "fuente": HISTORIC_SOURCE,
            "url": record.pdf_url,
            "fecha_descarga": record.retrieved_on.isoformat(),
            "sha256_pdf": record.sha256_pdf,
            "paginas": record.pages,
            "licencia": record.license,
            "redistribucion": INTERNAL_REDISTRIBUTION,
            "extractor": record.extractor,
        }
        text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
        write_new(provenance, text.encode("utf-8"))

    def mark_done(self, issue: str) -> None:
        self._append("hechos.txt", f"{issue}\n")

    def record_failure(self, part_id: BulletinPartId, url: str, reason: str) -> None:
        clean = reason.replace("\t", " ").replace("\n", " ")
        self._append("fallos.txt", f"{part_id}\t{url}\t{clean}\n")

    def _append(self, name: str, line: str) -> None:
        path = self._log_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        prefix = ""
        if path.is_file():
            existing = path.read_bytes()
            if existing and not existing.endswith(b"\n"):
                prefix = "\n"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(prefix + line)


def _pages_match(pages: int, data: bytes) -> bool:
    if pages == 0:
        return not data
    return data.count(_SEPARATOR) + 1 == pages


def _read_record(path: Path) -> tuple[BulletinTextRecord | None, tuple[str, ...]]:
    """Procedencia de una parte y sus problemas (motivos sin valores)."""
    part_id = path.name[: -len(PROVENANCE_SUFFIX)]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, ("procedencia que no es JSON",)
    if not isinstance(raw, dict):
        return None, ("procedencia que no es un objeto",)
    reasons = [f"falta la clave {key}" for key in REQUIRED_KEYS if key not in raw]
    if "redistribucion" in raw and raw["redistribucion"] != INTERNAL_REDISTRIBUTION:
        reasons.append("redistribucion distinta de interna")
    try:
        slug = parse_bulletin_slug(part_id)
    except ValueError:
        reasons.append("nombre de fichero que no es un slug de parte")
        return None, tuple(reasons)
    if reasons:
        return None, tuple(reasons)
    pages = raw["paginas"]
    if isinstance(pages, bool) or not isinstance(pages, int) or pages < 0:
        return None, ("paginas no es un entero >= 0",)
    try:
        retrieved = date.fromisoformat(str(raw["fecha_descarga"]))
    except ValueError:
        return None, ("fecha_descarga no es una fecha ISO",)
    extractor = raw.get("extractor")
    record = BulletinTextRecord(
        slug=slug,
        pdf_url=str(raw["url"]),
        retrieved_on=retrieved,
        sha256_pdf=str(raw["sha256_pdf"]),
        pages=pages,
        license=str(raw["licencia"]),
        extractor=extractor if isinstance(extractor, str) else None,
    )
    return record, ()
