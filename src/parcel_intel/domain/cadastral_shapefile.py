"""Informe agregado de la cartografía catastral en Shapefile (historia #299, ADR 0075).

Hechos del «Modelo de datos de cartografía vectorial (formato Shapefile)», versión 2.0 (27-06-2014),
https://www.catastro.hacienda.gob.es/ayuda/manual_descriptivo_shapefile.pdf, leído el 2026-11-29:

- `PARCELA = '09000'` «no existen en realidad y son un artificio […] Deben ser ignoradas» (tabla
  de la sección 1, p. 5); `TIPO = 'X'` es «Dominio público y ajustes topográficos (parcela 09000)»
  (sección 3.13, p. 11).
- Historia (anexo III, pp. 22-23): `FECHAALTA`/`FECHABAJA` son números `AAAAMMDD`; un elemento
  vigente tiene `FECHABAJA = 99999999` (5.1, 5.2); una edición con expediente abierto «tiene sumados
  mil años a la fecha real» (5.5): `FECHAALTA = 3AAAMMDD`.
- Códigos `TTGGSS` del anexo II (pp. 16-21), transcritos tal cual en `LINE_CODE_DESCRIPTIONS` y
  `LABEL_CODE_DESCRIPTIONS` (las erratas del original, como «fluvíal», se conservan).

Los registros internos (`Shapefile*Record`) llevan la referencia y el rótulo, pero con
`repr=False` y nunca llegan al informe. Las entidades del informe (`*Summary`, `*Report`) solo
tienen recuentos, superficies, longitudes, códigos `TTGGSS` y rótulos ya filtrados: por
construcción no cabe en ellas ninguna referencia, número de parcela ni titularidad. Solo stdlib.
"""

import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

from parcel_intel.domain.geometry import BBox, Geometry

CURRENT_END_DATE = 99999999
"""`FECHABAJA` de un elemento vigente (anexo III, 5.1 y 5.2)."""

PENDING_START_DATE_MIN = 30000000
"""`FECHAALTA` desde la que la edición es de un expediente abierto (anexo III, 5.5)."""

ARTIFICE_PARCEL_NUMBER = 9000
"""`PARCELA = '09000'`: artificio de continuidad, se ignora (sección 1). La #37 usa
`domain.cadastral_road.ROAD_PARCEL_NUMBER_MIN` (`>= 9000`); aquí el 9000 es artificio por
definición del modelo y la serie es `> 9000`. Esa diferencia es lo que mide CA10."""

GEOMETRY_DIFFERENCE_THRESHOLD_M2 = 1.0
LABEL_EXAMPLE_LIMIT = 20

LABEL_PREFIXES: tuple[str, ...] = (
    "CAMINO",
    "CANADA",
    "VEREDA",
    "CORDEL",
    "COLADA",
    "SENDA",
    "SENDERO",
    "VIA",
    "DESCANSADERO",
    "ABREVADERO",
    "ARROYO",
    "BARRANCO",
    "RAMBLA",
    "RIO",
    "VADO",
    "PARAJE",
)
"""Primera palabra admitida de un rótulo de ejemplo, en mayúsculas y sin tildes (CA5)."""

NO_DESCRIPTION = "sin descripción en el anexo II (v2.0)"

LINE_CODE_DESCRIPTIONS: Mapping[str, str] = {
    "010101": "Límite municipio",
    "010102": "Límite anejo o municipio agregado",
    "010201": "Límite provincia",
    "010301": "Límite autonomía",
    "010401": "Límite nación",
    "030102": "Curso fluvíal",
    "030202": "Curso fluvíal (a trazos)",
    "030302": "Margen de acequia/canal",
    "032301": "Línea de costa",
    "033301": "Contorno de lago/laguna",
    "037101": "Pozo",
    "037102": "Fuente/Estanque/Balsa/Depósito",
    "037107": "Dique de embalse o presa",
    "060102": "Margen de autopista/autovía",
    "060104": "Eje de autopista/autovía",
    "060109": "Teleférico/funicular",
    "060202": "Margen de carretera",
    "060204": "Eje de carretera",
    "060402": "Margen de Camino, vía pecuaria",
    "060404": "Eje de Camino, vía pecuaria",
    "061104": "FF.CC.",
    "067121": "Perímetro de puente/alcantarilla",
    "111000": "Línea límite de Polígono de Valoración",
    "111101": "Lím. suelo naturaleza urbana (dig de urbana y de rústica).",
    "111200": "Línea límite de Estudio de Mercado",
    "111300": "Delimitación Urbanística genérica",
    "120100": "Límite de polígono rústico",
    "120180": "Límite de polígono rústico con diseminado",
    "120200": "Límite de parcela/descuento rústico",
    "120280": "Lím de parcela/descuento rústico con diseminado",
    "120500": "Límite de subparcela rústica",
    "120580": "Límite de subparcela rústica con diseminado",
    "130100": "Límite de manzana urbana o polígono rústico",
    "130200": "Límite de parcela rústica o urbana",
    "130500": "Límite de subparcela de cultivo o construcción",
    "140100": "Límite de manzana urbana",
    "140190": "Límite de manzana urbana bajo rasante",
    "140200": "Límite de parcela urbana",
    "140290": "Límite de parcela urbana bajo rasante",
    "140500": "Límite de subparcela urbana",
    "140590": "Límite de subparcela urbana bajo rasante",
    "160101": "Línea de acera",
    "160131": "Línea indeterminada (continua)",
    "160132": "Línea indeterminada (a trazos)",
    "160201": "Línea eléctrica",
    "160202": "Línea telefónica/telegráfica",
    "160300": "Línea de parcelario aparente",
    "161101": "Eje de red víaria",
    "167103": "Monumento",
    "167104": "Escalera",
    "167106": "Acceso a paso subterráneo",
    "167111": "Transformador de red eléctrica",
    "167167": "Cabina/kiosco indeterminado",
    "167201": "Línea/perímetro de zona verde, deportiva, industrial, militar, portuaria, etc.",
}
"""Tramos y perímetros del anexo II (pp. 16-20). Ayuda para cruzar a mano (CA4): nada decide
«camino» a partir de estas descripciones."""

LABEL_CODE_DESCRIPTIONS: Mapping[str, str] = {
    "189100": "Otros textos de DIVISIONES ADMINISTRATIVAS",
    "189102": "Texto de nación, comunidad autónoma, provincia y término municipal",
    "189104": "Texto de Distrito",
    "189105": "Texto de Barrio",
    "189201": "Texto de urbanizaciones",
    "189203": "Texto de parajes y comarcas",
    "189300": "Otros textos de INFORMACIÓN URBANA o RÚSTICA",
    "189301": "Texto de vías públicas",
    "189401": "Texto de número de policía parcela",
    "189600": "Otros textos de HIDROGRAFÍA",
    "189601": "Texto de mar",
    "189602": "Texto de río",
    "189604": "Texto de embalse, lago, pantano",
    "189605": "Texto de canal",
    "189700": "Otros textos de VEGETACIÓN Y ACCIDENTES GEOGRÁFICOS",
    "189701": "Texto de Accidente Geográfico",
    "189703": "Texto de cota de curva de nivel",
    "189704": "Texto de vegetación/cultivo",
    "189800": "Otros textos de VÍAS DE COMUNICACIÓN",
    "189801": "Texto de autopista, autovía",
    "189802": "Texto de carretera",
    "189803": "Texto de camino",
    "189804": "Texto de ferrocarril",
}
"""Textos y rotulación del anexo II (tema 18, pp. 20-21)."""


def is_current(end_date: int) -> bool:
    """Vigente: `FECHABAJA = 99999999` (anexo III, 5.2)."""
    return end_date == CURRENT_END_DATE


def is_pending(start_date: int) -> bool:
    """Edición con expediente abierto: `FECHAALTA` con mil años sumados (anexo III, 5.5)."""
    return start_date >= PENDING_START_DATE_MIN


def normalize_label(text: str) -> str:
    """NFKD sin marcas diacríticas, mayúsculas y espacios colapsados."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(plain.upper().split())


def label_example_allowed(text: str) -> bool:
    """Un rótulo se puede imprimir como ejemplo si su primera palabra está en `LABEL_PREFIXES`,
    no lleva ningún dígito (un número de parcela o de policía, CA14) y se decodificó sin bytes
    reemplazados."""
    if "�" in text or any(ch.isdigit() for ch in text):
        return False
    words = normalize_label(text).split()
    return bool(words) and words[0].strip(".,;:-") in LABEL_PREFIXES


def select_label_examples(texts: Iterable[str]) -> tuple[tuple[str, ...], int]:
    """Hasta `LABEL_EXAMPLE_LIMIT` rótulos admitidos y distintos, ordenados por
    `normalize_label` y luego por el texto (orden estable), y cuántos admitidos quedan sin
    imprimir (los que pasan del límite y las repeticiones)."""
    allowed = [text.strip() for text in texts if label_example_allowed(text)]
    unique = sorted(set(allowed), key=lambda text: (normalize_label(text), text))
    examples = tuple(unique[:LABEL_EXAMPLE_LIMIT])
    return examples, len(allowed) - len(examples)


# --- Registros internos: los produce el adapter y nunca se imprimen -----------------------


@dataclass(frozen=True)
class LayerCrs:
    """CRS de una capa leído de su `.prj`. `metric`: proyectado con ejes en metros; si no, las
    áreas y longitudes no se calculan (diseño §4)."""

    name: str | None
    epsg: int | None
    metric: bool


@dataclass(frozen=True)
class ShapefileParcelRecord:
    reference: str = field(repr=False)  # REFCAT (14). Solo para casar con INSPIRE.
    parcel_number: int | None = field(repr=False)  # PARCELA; None si no es numérico
    kind: str  # TIPO: "R", "U", "D", "X" u otro
    declared_area_m2: float | None  # AREA
    exterior: Geometry = field(repr=False)  # solo anillos exteriores (como #37, ADR 0028 §8)
    geometry_area_m2: float  # exteriores menos huecos, por áreas con signo
    hole_count: int
    part_count: int  # anillos exteriores
    start_date: int  # FECHAALTA
    end_date: int  # FECHABAJA


@dataclass(frozen=True)
class ShapefileLineRecord:
    code: str  # TTGGSS
    length_m: float
    end_date: int


@dataclass(frozen=True)
class ShapefileLabelRecord:
    code: str
    text: str = field(repr=False)  # ROTULO decodificado
    end_date: int


@dataclass(frozen=True)
class MunicipalityShapefileRecords:
    municipality_code: str
    parcels: tuple[ShapefileParcelRecord, ...] | None  # None: no hay capa PARCELA
    parcels_crs: LayerCrs | None
    lines: tuple[ShapefileLineRecord, ...] | None
    lines_crs: LayerCrs | None
    labels: tuple[ShapefileLabelRecord, ...] | None
    undecodable_labels: int  # rótulos con bytes no decodificables (reemplazados)

    @property
    def parcels_epsg(self) -> int | None:
        return None if self.parcels_crs is None else self.parcels_crs.epsg


# --- Informe: lo único que se formatea ----------------------------------------------------


@dataclass(frozen=True)
class ShapefileLayerSummary:
    """CA1: solo cabeceras, sin leer registros."""

    name: str  # "PARCELA", "ELEMLIN"… (nombre base en mayúsculas)
    records: int | None  # cabecera del .dbf; None: sin .dbf
    shape_type: str  # "polígono", "línea", "punto", "multipunto", "nulo", "tipo <n>"
    crs_name: str | None  # PROJCS/GEOGCS del .prj; None: sin .prj o ilegible
    epsg: int | None
    bbox: BBox | None  # cabecera del .shp
    file_date: date | None  # modificación más reciente de .shp/.dbf
    encoding: str  # p. ej. "cp1252 (.cpg)"
    model_fields_present: int
    model_fields_expected: int
    extra_fields: int  # campos fuera del modelo: se cuentan, nunca se nombran
    missing_parts: tuple[str, ...]  # (".shx", ".prj", ".cpg"…)


@dataclass(frozen=True)
class ShapefileUnitSummary:
    path: str  # relativa a --entrada (dentro de ZIP: "a.zip!/b/c")
    municipality_code: str | None
    kind: str | None  # "rústica" / "urbana"
    generation_date: date | None  # del nombre <prov>_(UA|RA)_<DDMMAAAA>_SHP
    layers: tuple[ShapefileLayerSummary, ...]


@dataclass(frozen=True)
class ShapefileInventory:
    root: str
    units: tuple[ShapefileUnitSummary, ...]  # orden: código, tipo, ruta
    problems: tuple[str, ...]


@dataclass(frozen=True)
class ParcelSeriesSummary:
    """CA2 y CA9."""

    records: int
    not_current: int  # FECHABAJA != 99999999 (fuera de todo lo demás)
    current_by_kind: tuple[tuple[str, int], ...]
    pending: int  # vigentes con FECHAALTA de expediente abierto
    artifice_9000: int  # vigentes con número 9000 (excluidas)
    series_9000: int  # vigentes, TIPO R, número > 9000
    series_9000_declared_area_m2: float
    series_9000_geometry_area_m2: float
    series_9000_with_holes: int
    series_9000_multipart: int
    latest_start_date: int | None  # máxima FECHAALTA real (< 30000000) de las vigentes


@dataclass(frozen=True)
class LineCodeSummary:
    """CA4."""

    code: str
    description: str | None
    count: int
    length_m: float


@dataclass(frozen=True)
class LabelSummary:
    """CA5 y CA14."""

    total: int
    by_code: tuple[tuple[str, str | None, int], ...]
    examples: tuple[str, ...]  # <= 20, ya filtrados por label_example_allowed
    allowed_not_printed: int  # admitidos por encima de 20 (y repetidos)
    not_printed: int  # no admitidos (prefijo o dígitos)
    undecodable: int


@dataclass(frozen=True)
class SeriesComparison:
    """CA3 y CA10."""

    tiles: int
    inspire_series_9000: int  # INSPIRE del municipio con número > 9000
    inspire_artifice_9000: int  # con número exactamente 9000 (pregunta 5 de #298)
    shapefile_series_9000: int
    matched: int
    only_shapefile: int
    only_inspire: int
    geometry_differences: int  # emparejadas con diferencia simétrica > 1 m²
    symmetric_difference_total_m2: float
    symmetric_difference_max_m2: float
    shapefile_area_m2: float  # geometría exterior, emparejadas y no
    inspire_area_m2: float
    # Historia #511: INE del límite del IGN y estado del código en la tabla del ámbito. Son
    # anotaciones del contexto, no del resultado: no cuentan en la igualdad.
    ine_code: str | None = field(default=None, compare=False)
    code_status: str | None = field(default=None, compare=False)


@dataclass(frozen=True)
class ComparisonUnavailable:
    """CA11: sin cifras parciales; el motivo nunca lleva un valor de registro."""

    reason: str
    # Historia #511: INE y estado del código en la tabla del ámbito (None si fuera de ella).
    # No cuentan en la igualdad.
    ine_code: str | None = field(default=None, compare=False)
    code_status: str | None = field(default=None, compare=False)


@dataclass(frozen=True)
class MunicipalityShapefileReport:
    municipality_code: str
    parcels: ParcelSeriesSummary | None
    parcels_crs: LayerCrs | None
    lines: tuple[LineCodeSummary, ...] | None
    lines_crs: LayerCrs | None
    labels: LabelSummary | None
    comparison: SeriesComparison | ComparisonUnavailable | None  # None: no se pidió
    problems: tuple[str, ...]


@dataclass(frozen=True)
class CadastralShapefileReport:
    inventory: ShapefileInventory
    municipalities: tuple[MunicipalityShapefileReport, ...]

    @property
    def has_problems(self) -> bool:
        """Problemas del inventario o de algún municipio, o una comparación no disponible."""
        if self.inventory.problems:
            return True
        return any(
            item.problems or isinstance(item.comparison, ComparisonUnavailable)
            for item in self.municipalities
        )


# --- Agregados -----------------------------------------------------------------------------


def is_series_9000(record: ShapefileParcelRecord) -> bool:
    """Serie 9000: vigente, `TIPO R` y número > 9000."""
    return (
        is_current(record.end_date)
        and record.kind == "R"
        and record.parcel_number is not None
        and record.parcel_number > ARTIFICE_PARCEL_NUMBER
    )


def summarize_parcels(records: Iterable[ShapefileParcelRecord]) -> ParcelSeriesSummary:
    items = tuple(records)
    current = [r for r in items if is_current(r.end_date)]
    series = [r for r in current if is_series_9000(r)]
    real_starts = [r.start_date for r in current if not is_pending(r.start_date)]
    kinds = Counter(r.kind for r in current)
    return ParcelSeriesSummary(
        records=len(items),
        not_current=len(items) - len(current),
        current_by_kind=tuple(sorted(kinds.items())),
        pending=sum(1 for r in current if is_pending(r.start_date)),
        artifice_9000=sum(1 for r in current if r.parcel_number == ARTIFICE_PARCEL_NUMBER),
        series_9000=len(series),
        series_9000_declared_area_m2=sum(r.declared_area_m2 or 0.0 for r in series),
        series_9000_geometry_area_m2=sum(r.geometry_area_m2 for r in series),
        series_9000_with_holes=sum(1 for r in series if r.hole_count > 0),
        series_9000_multipart=sum(1 for r in series if r.part_count > 1),
        latest_start_date=max(real_starts) if real_starts else None,
    )


def summarize_lines(records: Iterable[ShapefileLineRecord]) -> tuple[LineCodeSummary, ...]:
    """Solo vigentes, por código `TTGGSS` en orden."""
    counts: Counter[str] = Counter()
    lengths: dict[str, float] = {}
    for record in records:
        if not is_current(record.end_date):
            continue
        counts[record.code] += 1
        lengths[record.code] = lengths.get(record.code, 0.0) + record.length_m
    return tuple(
        LineCodeSummary(code, LINE_CODE_DESCRIPTIONS.get(code), counts[code], lengths[code])
        for code in sorted(counts)
    )


def summarize_labels(records: Iterable[ShapefileLabelRecord], undecodable: int) -> LabelSummary:
    """Solo vigentes. Los rótulos no admitidos se cuentan y nunca salen."""
    current = [r for r in records if is_current(r.end_date)]
    codes = Counter(r.code for r in current)
    allowed = [r.text for r in current if label_example_allowed(r.text)]
    examples, allowed_not_printed = select_label_examples(allowed)
    return LabelSummary(
        total=len(current),
        by_code=tuple(
            (code, LABEL_CODE_DESCRIPTIONS.get(code), codes[code]) for code in sorted(codes)
        ),
        examples=examples,
        allowed_not_printed=allowed_not_printed,
        not_printed=len(current) - len(allowed),
        undecodable=undecodable,
    )
