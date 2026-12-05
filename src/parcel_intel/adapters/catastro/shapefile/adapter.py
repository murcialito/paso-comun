"""`CatastroShapefileAdapter`: descarga Shapefile de Catastro (historia #299, ADR 0075).

Implementa `CadastralShapefileInventoryPort` y `CadastralShapefileRecordsPort`. Sin red: no
importa `requests` ni la caché cruda. Solo lee la entrada; nada se extrae a disco.

- **Unidad**: la carpeta que contiene el `.shp`; si se llama como la capa
  (`…/PARCELA/PARCELA.SHP`), su carpeta madre.
- **Municipio**: `DELEGACIO` (2) + `MUNICIPIO` (3) del primer registro no borrado de `PARCELA`,
  `MASA`, `SUBPARCE`, `CONSTRU` o `MAPA`; si discrepan, problema y sin código; sin ninguna, el
  primer grupo de 5 dígitos de la ruta. Es el código de Catastro; su INE lo da la tabla
  `CADASTRE_MUNICIPALITIES` de `domain/cadastre_codes.py` (historia #511).
- **Tipo**: `MAPA.TIPO`, o `_RA_`/`_UA_` en la ruta.
- **Codificación** (solo `ROTULO`): `.cpg`, o byte de idioma del `.dbf`, o `cp1252` asumido.
"""

import codecs
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from parcel_intel.adapters.catastro.shapefile.dbf import (
    DbfHeader,
    iter_dbf_fields,
    read_dbf_header,
)
from parcel_intel.adapters.catastro.shapefile.files import (
    SourceFile,
    last_component,
    parent_folder,
    walk_input,
)
from parcel_intel.adapters.catastro.shapefile.layers import (
    LABEL_FIELDS,
    LINE_FIELDS,
    MAP_FIELDS,
    MODEL_FIELDS,
    MUNICIPALITY_CODE_LAYERS,
    MUNICIPALITY_FIELDS,
    PARCEL_FIELDS,
)
from parcel_intel.adapters.catastro.shapefile.prj import read_prj
from parcel_intel.adapters.catastro.shapefile.shp import (
    LINE_TYPES,
    POLYGON_TYPES,
    count_shp_records,
    read_shapes,
    read_shp_header,
)
from parcel_intel.domain.cadastral_shapefile import (
    LayerCrs,
    MunicipalityShapefileRecords,
    ShapefileInventory,
    ShapefileLabelRecord,
    ShapefileLayerSummary,
    ShapefileLineRecord,
    ShapefileParcelRecord,
    ShapefileUnitSummary,
    is_current,
)
from parcel_intel.domain.geometry import Geometry, Ring, ring_signed_area
from parcel_intel.ports.errors import (
    ShapefileAmbiguousMunicipalityError,
    ShapefileFormatError,
    ShapefileInputError,
    ShapefileMunicipalityNotFoundError,
)

RURAL = "rústica"
URBAN = "urbana"
_KIND_ORDER = {RURAL: 0, URBAN: 1}
_COMPANIONS = (".dbf", ".shx", ".prj", ".cpg")
_KIND_RE = re.compile(r"_(RA|UA)_", re.IGNORECASE)
_GENERATION_RE = re.compile(r"(\d{2})_(UA|RA)_(\d{8})_SHP", re.IGNORECASE)
_CODE_RE = re.compile(r"(?<!\d)\d{5}(?!\d)")
_CPG_CODECS = {
    "UTF-8": "utf-8",
    "UTF8": "utf-8",
    "1252": "cp1252",
    "CP1252": "cp1252",
    "WINDOWS-1252": "cp1252",
    "ANSI 1252": "cp1252",
    "ISO-8859-1": "latin-1",
    "ISO88591": "latin-1",
    "88591": "latin-1",
    "LATIN1": "latin-1",
    "850": "cp850",
    "CP850": "cp850",
    "437": "cp437",
    "CP437": "cp437",
}
_LANGUAGE_DRIVER_CODECS = {0x57: "cp1252", 0x03: "cp1252", 0x02: "cp850", 0x01: "cp437"}


@dataclass(frozen=True)
class _Layer:
    name: str
    files: dict[str, SourceFile]  # extensión en minúsculas → fichero

    @property
    def path(self) -> str:
        return self.files[".shp"].path

    def part(self, extension: str) -> SourceFile | None:
        return self.files.get(extension)


@dataclass(frozen=True)
class _Unit:
    path: str
    layers: dict[str, _Layer]
    code: str | None
    kind: str | None
    generation_date: date | None


@dataclass(frozen=True)
class _Scan:
    root: str
    units: tuple[_Unit, ...]
    problems: tuple[str, ...]


def _display(folder: str) -> str:
    return folder or "."


def _unit_folder(folder: str, layer_name: str) -> str:
    if folder and last_component(folder).upper() == layer_name:
        return parent_folder(folder)
    return folder


def _text(raw: bytes) -> str:
    return raw.decode("ascii", errors="replace").strip()


def _int_field(values: dict[str, bytes], name: str, label: str, position: int) -> int:
    text = _text(values[name])
    if not text.isdigit():
        raise ShapefileFormatError(f"{label}: {name} no numérico en el registro {position}")
    return int(text)


def _float_field(values: dict[str, bytes], name: str, label: str, position: int) -> float | None:
    text = _text(values[name])
    if not text:
        return None
    try:
        return float(text)
    except ValueError as error:
        raise ShapefileFormatError(
            f"{label}: {name} no numérico en el registro {position}"
        ) from error


def _first_current(
    data: bytes, header: DbfHeader, fields: tuple[str, ...], label: str
) -> dict[str, bytes] | None:
    for deleted, values in iter_dbf_fields(data, header, fields, label):
        if not deleted:
            return values
    return None


def _encoding(layer: _Layer, header: DbfHeader | None) -> tuple[str, str]:
    """`(códec, descripción)` del texto de la capa."""
    cpg = layer.part(".cpg")
    if cpg is not None:
        value = cpg.read().decode("ascii", errors="replace").strip().upper()
        codec = _CPG_CODECS.get(value)
        if codec is None:
            try:
                codec = codecs.lookup(value).name
            except LookupError:
                return "cp1252", "cp1252 (asumido; .cpg no reconocido)"
        return codec, f"{codec} (.cpg)"
    if header is not None and header.language_driver in _LANGUAGE_DRIVER_CODECS:
        codec = _LANGUAGE_DRIVER_CODECS[header.language_driver]
        return codec, f"{codec} (byte de idioma 0x{header.language_driver:02X})"
    return "cp1252", "cp1252 (asumido)"


class CatastroShapefileAdapter:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._scan: _Scan | None = None

    # --- Recorrido ---------------------------------------------------------------------------

    def _scanned(self) -> _Scan:
        if self._scan is None:
            self._scan = self._build_scan()
        return self._scan

    def _build_scan(self) -> _Scan:
        walk = walk_input(self._root)
        problems = list(walk.problems)
        groups: dict[tuple[str, str], dict[str, SourceFile]] = {}
        for item in walk.files:
            stem, dot, extension = item.name.rpartition(".")
            if not dot:
                continue
            groups.setdefault((item.folder, stem.lower()), {})[f".{extension.lower()}"] = item
        by_unit: dict[str, dict[str, _Layer]] = {}
        for (folder, _stem), files in sorted(groups.items()):
            if ".shp" not in files:
                continue
            name = files[".shp"].name.rpartition(".")[0].upper()
            unit_folder = _unit_folder(folder, name)
            layers = by_unit.setdefault(unit_folder, {})
            if name in layers:
                problems.append(
                    f"capa {name} repetida en {_display(unit_folder)}: {files['.shp'].path}"
                )
                continue
            layers[name] = _Layer(name, files)
        if not by_unit:
            detail = f"no hay ningún .shp en {self._root}"
            if problems:
                detail += "; " + "; ".join(problems)
            raise ShapefileInputError(detail)
        units = [self._unit(folder, layers, problems) for folder, layers in by_unit.items()]
        units.sort(key=lambda u: (u.code or "", _KIND_ORDER.get(u.kind or "", 2), u.path))
        seen: dict[tuple[str, str | None], list[str]] = {}
        for unit in units:
            if unit.code is not None:
                seen.setdefault((unit.code, unit.kind), []).append(unit.path)
        for (code, kind), paths in seen.items():
            if len(paths) > 1:
                problems.append(
                    f"dos descargas del municipio {code} ({kind or 'tipo desconocido'}): "
                    + ", ".join(paths)
                )
        return _Scan(str(self._root), tuple(units), tuple(problems))

    def _unit(self, folder: str, layers: dict[str, _Layer], problems: list[str]) -> _Unit:
        path = _display(folder)
        codes: set[str] = set()
        kind: str | None = None
        for name in MUNICIPALITY_CODE_LAYERS:
            layer = layers.get(name)
            dbf = layer.part(".dbf") if layer is not None else None
            if layer is None or dbf is None:
                continue
            fields = MAP_FIELDS if name == "MAPA" else MUNICIPALITY_FIELDS
            try:
                data = dbf.read()
                header = read_dbf_header(data, layer.path)
                values = _first_current(data, header, fields, layer.path)
            except ShapefileFormatError as error:
                problems.append(error.detail)
                continue
            if values is None:
                continue
            delegation, municipality = _text(values["DELEGACIO"]), _text(values["MUNICIPIO"])
            if delegation.isdigit() and municipality.isdigit():
                codes.add(f"{int(delegation):02d}{int(municipality):03d}")
            else:
                problems.append(
                    f"{layer.path}: DELEGACIO o MUNICIPIO no numéricos en el registro 1"
                )
            if name == "MAPA":
                tipo = _text(values["TIPO"]).upper()
                kind = {"R": RURAL, "U": URBAN}.get(tipo, kind)
        code: str | None
        if len(codes) > 1:
            problems.append(f"códigos de municipio en conflicto en {path}")
            code = None
        elif codes:
            code = codes.pop()
        else:
            code = next(
                (m.group(0) for part in folder.split("/") for m in [_CODE_RE.search(part)] if m),
                None,
            )
        if kind is None:
            match = _KIND_RE.search(folder)
            if match:
                kind = RURAL if match.group(1).upper() == "RA" else URBAN
        return _Unit(path, layers, code, kind, _generation_date(folder))

    # --- Inventario --------------------------------------------------------------------------

    def inventory(self) -> ShapefileInventory:
        scan = self._scanned()
        problems = list(scan.problems)
        units = tuple(
            ShapefileUnitSummary(
                path=unit.path,
                municipality_code=unit.code,
                kind=unit.kind,
                generation_date=unit.generation_date,
                layers=tuple(
                    self._layer_summary(unit.layers[name], problems) for name in sorted(unit.layers)
                ),
            )
            for unit in scan.units
        )
        return ShapefileInventory(root=scan.root, units=units, problems=tuple(problems))

    def _layer_summary(self, layer: _Layer, problems: list[str]) -> ShapefileLayerSummary:
        shp = layer.files[".shp"]
        shape_type, bbox = "ilegible", None
        try:
            header = read_shp_header(shp.read(), layer.path)
            shape_type, bbox = header.shape_name, header.bbox
        except ShapefileFormatError as error:
            problems.append(error.detail)
        dbf_file = layer.part(".dbf")
        dbf: DbfHeader | None = None
        if dbf_file is None:
            problems.append(f"capa sin .dbf: {layer.path}")
        else:
            try:
                dbf = read_dbf_header(dbf_file.read(), layer.path)
            except ShapefileFormatError as error:
                problems.append(error.detail)
        prj = layer.part(".prj")
        crs = read_prj(prj.read()) if prj is not None else LayerCrs(None, None, False)
        if prj is not None and crs.name is None:
            problems.append(f"{layer.path}: .prj ilegible")
        model = MODEL_FIELDS.get(layer.name, frozenset())
        names = set(dbf.field_names) if dbf is not None else set()
        dates = [f.modified for f in (shp, dbf_file) if f is not None and f.modified is not None]
        return ShapefileLayerSummary(
            name=layer.name,
            records=dbf.records if dbf is not None else None,
            shape_type=shape_type,
            crs_name=crs.name,
            epsg=crs.epsg,
            bbox=bbox,
            file_date=max(dates) if dates else None,
            encoding=_encoding(layer, dbf)[1],
            model_fields_present=len(names & model),
            model_fields_expected=len(model),
            extra_fields=len(names - model),
            missing_parts=tuple(ext for ext in _COMPANIONS if ext not in layer.files),
        )

    # --- Registros ---------------------------------------------------------------------------

    def read_municipality(self, municipality_code: str) -> MunicipalityShapefileRecords:
        units = [u for u in self._scanned().units if u.code == municipality_code]
        if not units:
            raise ShapefileMunicipalityNotFoundError(municipality_code)
        by_kind: dict[str | None, list[str]] = {}
        for unit in units:
            by_kind.setdefault(unit.kind, []).append(unit.path)
        for kind, paths in by_kind.items():
            if len(paths) > 1:
                raise ShapefileAmbiguousMunicipalityError(
                    municipality_code, kind or "tipo desconocido", tuple(paths)
                )
        parcels: list[ShapefileParcelRecord] | None = None
        lines: list[ShapefileLineRecord] | None = None
        labels: list[ShapefileLabelRecord] | None = None
        parcels_crs: tuple[LayerCrs, str] | None = None
        lines_crs: tuple[LayerCrs, str] | None = None
        undecodable = 0
        for unit in units:
            if "PARCELA" in unit.layers:
                layer = unit.layers["PARCELA"]
                crs = self._crs(layer)
                parcels_crs = _same_crs(parcels_crs, crs, layer)
                parcels = (parcels or []) + list(self._parcels(layer, crs))
            if "ELEMLIN" in unit.layers:
                layer = unit.layers["ELEMLIN"]
                crs = self._crs(layer)
                lines_crs = _same_crs(lines_crs, crs, layer)
                lines = (lines or []) + list(self._lines(layer))
            if "ELEMTEX" in unit.layers:
                found, bad = self._labels(unit.layers["ELEMTEX"])
                labels = (labels or []) + found
                undecodable += bad
        return MunicipalityShapefileRecords(
            municipality_code=municipality_code,
            parcels=tuple(parcels) if parcels is not None else None,
            parcels_crs=parcels_crs[0] if parcels_crs is not None else None,
            lines=tuple(lines) if lines is not None else None,
            lines_crs=lines_crs[0] if lines_crs is not None else None,
            labels=tuple(labels) if labels is not None else None,
            undecodable_labels=undecodable,
        )

    @staticmethod
    def _crs(layer: _Layer) -> LayerCrs:
        prj = layer.part(".prj")
        return read_prj(prj.read()) if prj is not None else LayerCrs(None, None, False)

    @staticmethod
    def _dbf(layer: _Layer) -> tuple[bytes, DbfHeader]:
        dbf = layer.part(".dbf")
        if dbf is None:
            raise ShapefileFormatError(f"capa sin .dbf: {layer.path}")
        data = dbf.read()
        return data, read_dbf_header(data, layer.path)

    @staticmethod
    def _check_counts(layer: _Layer, shapes: int, header: DbfHeader) -> None:
        if shapes != header.records:
            raise ShapefileFormatError(
                f"{layer.path}: el .shp tiene {shapes} registros y el .dbf {header.records}"
            )

    def _parcels(self, layer: _Layer, crs: LayerCrs) -> Iterator[ShapefileParcelRecord]:
        shapes = read_shapes(layer.files[".shp"].read(), layer.path, POLYGON_TYPES)
        data, header = self._dbf(layer)
        self._check_counts(layer, len(shapes), header)
        rows = iter_dbf_fields(data, header, PARCEL_FIELDS, layer.path)
        for position, (shape, (deleted, values)) in enumerate(
            zip(shapes, rows, strict=True), start=1
        ):
            if deleted:
                continue
            number_text = _text(values["PARCELA"])
            exteriors: list[Ring] = []
            holes = 0
            area = 0.0
            for ring in shape or ():
                signed = ring_signed_area(ring)
                if signed < 0:  # horario: exterior (especificación ESRI)
                    exteriors.append(ring)
                    area -= signed
                elif signed > 0:  # antihorario: hueco
                    holes += 1
                    area -= signed
            yield ShapefileParcelRecord(
                reference=_text(values["REFCAT"]),
                parcel_number=int(number_text) if number_text.isdigit() else None,
                kind=_text(values["TIPO"]).upper(),
                declared_area_m2=_float_field(values, "AREA", layer.path, position),
                exterior=Geometry(rings=tuple(exteriors), srid=crs.epsg or 0),
                geometry_area_m2=area,
                hole_count=holes,
                part_count=len(exteriors),
                start_date=_int_field(values, "FECHAALTA", layer.path, position),
                end_date=_int_field(values, "FECHABAJA", layer.path, position),
            )

    def _lines(self, layer: _Layer) -> Iterator[ShapefileLineRecord]:
        shapes = read_shapes(layer.files[".shp"].read(), layer.path, LINE_TYPES)
        data, header = self._dbf(layer)
        self._check_counts(layer, len(shapes), header)
        rows = iter_dbf_fields(data, header, LINE_FIELDS, layer.path)
        for position, (shape, (deleted, values)) in enumerate(
            zip(shapes, rows, strict=True), start=1
        ):
            if deleted:
                continue
            length = sum(
                math.hypot(x2 - x1, y2 - y1)
                for part in shape or ()
                for (x1, y1), (x2, y2) in zip(part, part[1:], strict=False)
            )
            yield ShapefileLineRecord(
                code=_text(values["TTGGSS"]),
                length_m=length,
                end_date=_int_field(values, "FECHABAJA", layer.path, position),
            )

    def _labels(self, layer: _Layer) -> tuple[list[ShapefileLabelRecord], int]:
        shapes = count_shp_records(layer.files[".shp"].read(), layer.path)
        data, header = self._dbf(layer)
        self._check_counts(layer, shapes, header)
        codec, _ = _encoding(layer, header)
        found: list[ShapefileLabelRecord] = []
        undecodable = 0
        rows = iter_dbf_fields(data, header, LABEL_FIELDS, layer.path)
        for position, (deleted, values) in enumerate(rows, start=1):
            if deleted:
                continue
            end_date = _int_field(values, "FECHABAJA", layer.path, position)
            raw = values["ROTULO"]
            try:
                text = raw.decode(codec).strip()
            except UnicodeDecodeError:
                text = raw.decode(codec, errors="replace").strip()
                undecodable += 1 if is_current(end_date) else 0
            found.append(ShapefileLabelRecord(_text(values["TTGGSS"]), text, end_date))
        return found, undecodable


def _same_crs(
    current: tuple[LayerCrs, str] | None, crs: LayerCrs, layer: _Layer
) -> tuple[LayerCrs, str]:
    if current is not None and (current[0].epsg, current[0].metric) != (crs.epsg, crs.metric):
        raise ShapefileFormatError(f"{layer.name}: CRS distinto en {current[1]} y {layer.path}")
    return current if current is not None else (crs, layer.path)


def _generation_date(folder: str) -> date | None:
    match = _GENERATION_RE.search(folder)
    if match is None:
        return None
    digits = match.group(3)
    try:
        return date(int(digits[4:]), int(digits[2:4]), int(digits[:2]))
    except ValueError:
        return None
