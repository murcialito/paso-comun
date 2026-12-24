"""Fuentes crudas de descarga manual y comprobación de un lote antes de copiarlo al repo
privado (historia #981, ADR 0167).

`RAW_SOURCES` es la tabla cerrada de fuentes admitidas. `lot_problems` aplica, sin E/S, las
reglas del ADR sobre una `LotInspection` que construye un adapter: ningún dato de titularidad
puede entrar en el repo privado, así que la comprobación es de lista blanca y todo o nada. Los
mensajes nombran rutas relativas al lote, capas y nombres de campo (esquema, nunca valores).
Solo stdlib.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

from parcel_intel.domain.catastro_shapefile_model import MODEL_FIELDS, UPLOAD_EXTRA_FIELDS
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE

FAT32_LIMIT_BYTES = 4 * 2**30
"""Ningún fichero puede llegar a 4 GiB en el disco TTT (FAT32), tampoco el tar entero."""

TAR_BLOCK = 512

LOT_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

TITULARITY_FIELD_PARTS: tuple[str, ...] = (
    "titular",
    "propiet",
    "duen",
    "owner",
    "nif",
    "dni",
    "nombre",
    "apellid",
    "razon",
    "domicil",
)
"""Raíces que no puede contener ningún nombre de campo de una tabla (ADR 0167 §2)."""

_PROVENANCE_KEY_PARTS = tuple(part for part in TITULARITY_FIELD_PARTS if part != "nombre")
"""En una procedencia `nombre` es legítimo (nombre de fichero); el resto no."""


class LotMode(Enum):
    SUBDIRECTORIES = "subdirectorios"
    WHOLE = "unico"


@dataclass(frozen=True)
class RawSource:
    id: str
    root: str  # relativa a `data/raw`
    lot_mode: LotMode
    allowed_extensions: frozenset[str]
    checks_fields: bool
    url_hint: str
    license_text: str
    use_restrictions: str
    product: str


_SPLIT_VOLUMES = tuple(f"z{n:02d}" for n in range(1, 100))

RAW_SOURCES: Mapping[str, RawSource] = {
    "catastro_shapefile": RawSource(
        id="catastro_shapefile",
        root="catastro_shapefile",
        lot_mode=LotMode.SUBDIRECTORIES,
        allowed_extensions=frozenset(
            ("zip", *_SPLIT_VOLUMES, "shp", "shx", "dbf", "prj", "cpg", "json")
        ),
        checks_fields=True,
        url_hint="https://www.sedecatastro.gob.es/",
        license_text="Resolución de la Dirección General del Catastro de 23-03-2011",
        use_restrictions="solo uso interno, sin difundir el original",
        product="Cartografía catastral en formato Shapefile, provincia de Madrid",
    ),
    "lidar_mdt02": RawSource(
        id="lidar_mdt02",
        root="lidar/originales",
        lot_mode=LotMode.WHOLE,
        allowed_extensions=frozenset(("tif", "json")),
        checks_fields=False,
        url_hint="https://centrodedescargas.cnig.es/",
        license_text=(
            "Orden FOM/2807/2015, compatible con CC BY 4.0; atribución "
            "«MDT02-cob2 2015-2021 CC-BY 4.0 scne.es»"
        ),
        use_restrictions="copia interna; el original no se publica",
        product="MDT02 del LiDAR del PNOA (CNIG)",
    ),
}


@dataclass(frozen=True)
class InspectedFile:
    path: str  # relativa al lote; dentro de un ZIP, `a.zip!/b/c`
    size: int
    nested: bool = False  # dentro de un ZIP: no es miembro del tar


@dataclass(frozen=True)
class DbfTable:
    path: str
    layer: str  # nombre del fichero sin extensión, en mayúsculas
    fields: tuple[str, ...]


@dataclass(frozen=True)
class SplitSet:
    path: str  # el `.zip` del juego (último volumen)
    covered: bool


@dataclass(frozen=True)
class LotProvenance:
    path: str
    items: tuple[tuple[str, str], ...]  # (clave, valor) de las hojas del JSON

    def value(self, key: str) -> str | None:
        for name, value in self.items:
            if name == key:
                return value
        return None


@dataclass(frozen=True)
class LotInspection:
    files: tuple[InspectedFile, ...]
    tables: tuple[DbfTable, ...]
    split_sets: tuple[SplitSet, ...]
    provenances: tuple[LotProvenance, ...]
    hidden: int
    unreadable: tuple[str, ...]
    symlinks: tuple[str, ...]


@dataclass(frozen=True)
class LotVerdict:
    source_id: str
    lot: str  # "" para una fuente de lote único
    problems: tuple[str, ...]
    files: int
    size_bytes: int
    tables: int
    covered_sets: int
    hidden: int

    @property
    def label(self) -> str:
        return f"{self.source_id}/{self.lot}" if self.lot else self.source_id

    @property
    def fit(self) -> bool:
        return not self.problems


def estimated_tar_bytes(sizes: Iterable[int]) -> int:
    """Tar sin comprimir: cabecera de 512 B y relleno al bloque por miembro, más el fin
    (dos bloques de ceros)."""
    total = 2 * TAR_BLOCK
    for size in sizes:
        total += TAR_BLOCK + -(-size // TAR_BLOCK) * TAR_BLOCK
    return total


def safe_path(path: str) -> str:
    """`<ruta>` si la ruta tiene forma de referencia catastral."""
    return "<ruta>" if CADASTRAL_REFERENCE_RE.search(path) else path


def _extension(name: str) -> str:
    return name.rsplit(".", 1)[1].lower() if "." in name else ""


def is_provenance_name(name: str) -> bool:
    lowered = name.lower()
    return lowered == "procedencia.json" or lowered.endswith(".procedencia.json")


def allowed_fields(layer: str) -> frozenset[str] | None:
    """Lista blanca de una capa, o `None` si la capa es desconocida."""
    base = MODEL_FIELDS.get(layer)
    extra = UPLOAD_EXTRA_FIELDS.get(layer)
    if base is None and extra is None:
        return None
    return (base or frozenset()) | (extra or frozenset())


def _is_iso_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        pass
    try:
        datetime.fromisoformat(value)
        return True
    except ValueError:
        return False


def _file_problems(source: RawSource, inspection: LotInspection) -> list[str]:
    problems: list[str] = []
    for item in inspection.files:
        name = item.path.rsplit("/", 1)[-1]
        extension = _extension(name)
        shown = safe_path(item.path)
        if extension not in source.allowed_extensions:
            problems.append(f"{shown}: extensión .{extension or '(ninguna)'} fuera de la lista")
        elif extension == "json" and not is_provenance_name(name):
            problems.append(f"{shown}: un .json solo se admite como procedencia")
    return problems


def _table_problems(inspection: LotInspection) -> list[str]:
    problems: list[str] = []
    for table in inspection.tables:
        shown = safe_path(table.path)
        allowed = allowed_fields(table.layer)
        if allowed is None:
            problems.append(f"{shown}: capa {table.layer} desconocida")
            continue
        for name in table.fields:
            if name not in allowed:
                problems.append(f"{shown}: campo {name} fuera de la lista de {table.layer}")
    return problems


def _provenance_problems(inspection: LotInspection) -> list[str]:
    if not inspection.provenances:
        return ["sin procedencia (procedencia.json o <fichero>.procedencia.json)"]
    problems: list[str] = []
    for provenance in inspection.provenances:
        shown = safe_path(provenance.path)
        if not provenance.value("url"):
            problems.append(f"{shown}: procedencia sin url")
        download = provenance.value("fecha_descarga")
        if not download or not _is_iso_date(download):
            problems.append(f"{shown}: procedencia sin fecha_descarga ISO")
        for key, value in provenance.items:
            shown_key = "<clave>" if CADASTRAL_REFERENCE_RE.search(key) else key
            if any(part in key.lower() for part in _PROVENANCE_KEY_PARTS):
                problems.append(f"{shown}: procedencia con la clave {shown_key} de titularidad")
            if CADASTRAL_REFERENCE_RE.search(value):
                problems.append(
                    f"{shown}: procedencia con un valor con forma de referencia catastral "
                    f"(clave {shown_key})"
                )
    return problems


def lot_problems(source: RawSource, inspection: LotInspection) -> tuple[str, ...]:
    """Motivos por los que el lote no es apto, en orden fijo; vacío si es apto."""
    problems: list[str] = []
    problems += [f"{safe_path(path)}: enlace simbólico" for path in inspection.symlinks]
    problems += [
        f"{safe_path(path)}: ilegible o juego de volúmenes que no se puede comprobar"
        for path in inspection.unreadable
    ]
    problems += _file_problems(source, inspection)
    if source.checks_fields:
        problems += _table_problems(inspection)
    problems += [
        f"{safe_path(item.path)}: juego de volúmenes no cubierto por un ZIP unido"
        for item in inspection.split_sets
        if not item.covered
    ]
    problems += _provenance_problems(inspection)
    tar = estimated_tar_bytes(item.size for item in inspection.files if not item.nested)
    if tar >= FAT32_LIMIT_BYTES:
        problems.append(f"el tar llegaría a {tar} bytes, tope de 4 GiB (FAT32)")
    return tuple(problems)


def build_verdict(source: RawSource, lot: str, inspection: LotInspection) -> LotVerdict:
    own = [item for item in inspection.files if not item.nested]
    return LotVerdict(
        source_id=source.id,
        lot=lot,
        problems=lot_problems(source, inspection),
        files=len(own),
        size_bytes=sum(item.size for item in own),
        tables=len(inspection.tables),
        covered_sets=sum(1 for item in inspection.split_sets if item.covered),
        hidden=inspection.hidden,
    )
