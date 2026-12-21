"""Lector del manifiesto interno v3 (serie completa de vuelos) de un municipio (historia
#860, ADR 0152).

Lee `<directorio>/<ine>.json`, el fichero que escribe `JsonComparisonSeriesWriter`, lo valida
con pydantic en el borde (`extra="forbid"`) y construye las entidades de
`domain/comparison_series.py`. Rechaza, con el campo que falla:

- una política distinta de `imagenes_comparacion` v3 (un manifiesto v2 no se lee aquí);
- un vuelo fuera de `SERIES_CANDIDATES` (p. ej. `CM_1956`), o a la vez en la serie y en los
  excluidos;
- una URL distinta de `comparison_window_url(ventana, vuelo)`, la canónica que pidió la caché
  cruda en el servidor de su vuelo;
- fuente, periodo, resolución o atribución distintos de los de `FLIGHTS`;
- entradas de una ventana que no coinciden en orden con `serie.vuelos`.
"""

import json
import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError

from parcel_intel.adapters.comparison_windows.router import comparison_window_url
from parcel_intel.domain.comparison_image import FLIGHTS, DeclaredGap, attribution_for
from parcel_intel.domain.comparison_series import (
    SERIES_CANDIDATES,
    SERIES_POLICY,
    ExcludedFlight,
    FlightSeries,
    SeriesFlight,
    SeriesImage,
    SeriesManifest,
    SeriesWindow,
    StretchSeries,
)
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.orthophoto import HistoricalVintage, OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import ComparisonManifestFileError

_MUNICIPALITY_RE = re.compile(r"[0-9]{5}")

_Vintage = StrictInt | StrictStr


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _PolicyModel(_Model):
    id: str = Field(min_length=1)
    version: StrictInt


class _ExcludedModel(_Model):
    vuelo: _Vintage
    motivo: Literal["sin_imagen_en_el_municipio", "sin_ventanas"]
    ventanas_probadas: StrictInt = Field(ge=0)


class _SeriesModel(_Model):
    vuelos: list[_Vintage]
    excluidos: list[_ExcludedModel]


class _GapModel(_Model):
    desde: StrictInt
    hasta: StrictInt
    motivo: str = Field(min_length=1)


class _ProvenanceModel(_Model):
    fuente: str = Field(min_length=1)
    url: str = Field(min_length=1)
    fecha_descarga: date
    licencia: str | None
    redistribucion: Literal["publicable", "solo_uso_interno"]


class _ImageModel(_Model):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: StrictInt = Field(gt=0)
    procedencia: _ProvenanceModel


class _FlightModel(_Model):
    vuelo: _Vintage
    periodo: str = Field(min_length=1)
    resolucion_m: float = Field(gt=0)
    atribucion: str = Field(min_length=1)
    estado: Literal["imagen", "sin_cobertura"]
    imagen: _ImageModel | None


class _WindowModel(_Model):
    bbox: tuple[StrictInt, StrictInt, StrictInt, StrictInt]
    srid: StrictInt
    ancho_px: StrictInt = Field(gt=0)
    alto_px: StrictInt = Field(gt=0)
    trazo_px: list[list[tuple[float, float]]]
    vuelos: list[_FlightModel]


class _StretchModel(_Model):
    id: str = Field(pattern=r"^[0-9a-f]{16}$")
    estado: Literal["generada", "tramo_demasiado_largo"]
    ventanas: list[_WindowModel]


class _ManifestModel(_Model):
    municipio: str = Field(pattern=r"^[0-9]{5}$")
    politica: _PolicyModel
    serie: _SeriesModel
    huecos: list[_GapModel]
    tramos: list[_StretchModel]


def _vintage(value: _Vintage, where: str) -> HistoricalVintage:
    for candidate in SERIES_CANDIDATES:
        if type(candidate) is type(value) and candidate == value:
            return candidate
    raise ValueError(f"{where}: el vuelo {value!r} no es de la serie (SERIES_CANDIDATES)")


def _window(model: _WindowModel, where: str) -> OrthophotoWindow:
    min_x, min_y, max_x, max_y = model.bbox
    try:
        return OrthophotoWindow(
            min_x, min_y, max_x, max_y, model.srid, model.ancho_px, model.alto_px
        )
    except ValueError as error:
        raise ValueError(f"{where}: {error}") from error


def _image(
    model: _ImageModel, window: OrthophotoWindow, vintage: HistoricalVintage, where: str
) -> SeriesImage:
    provenance = model.procedencia
    if provenance.url != comparison_window_url(window, vintage):
        raise ValueError(
            f"{where}.procedencia.url: no es la URL canónica de su ventana y su vuelo en el "
            "servidor de ese vuelo"
        )
    if provenance.fuente != FLIGHTS[vintage].source:
        raise ValueError(f"{where}.procedencia.fuente: no es la fuente de su vuelo")
    return SeriesImage(
        sha256=model.sha256,
        byte_size=model.bytes,
        provenance=Provenance(
            source=provenance.fuente,
            url=provenance.url,
            retrieved_at=provenance.fecha_descarga,
            license=provenance.licencia,
            redistribution=Redistribution(provenance.redistribucion),
        ),
    )


def _flight(model: _FlightModel, window: OrthophotoWindow, where: str) -> SeriesFlight:
    vintage = _vintage(model.vuelo, f"{where}.vuelo")
    flight = FLIGHTS[vintage]
    if model.periodo != flight.period:
        raise ValueError(f"{where}.periodo: no es el periodo de su vuelo")
    if model.resolucion_m != flight.resolution_m:
        raise ValueError(f"{where}.resolucion_m: no es la resolución de su vuelo")
    if model.atribucion != attribution_for(vintage):
        raise ValueError(f"{where}.atribucion: no es la atribución de su vuelo")
    if (model.estado == "imagen") != (model.imagen is not None):
        raise ValueError(f"{where}.imagen: `imagen` solo con estado «imagen», y null si no")
    image = (
        None if model.imagen is None else _image(model.imagen, window, vintage, f"{where}.imagen")
    )
    return SeriesFlight(vintage, flight.period, flight.resolution_m, model.atribucion, image)


def _series_window(
    model: _WindowModel, flights: tuple[HistoricalVintage, ...], where: str
) -> SeriesWindow:
    window = _window(model, where)
    entries = tuple(
        _flight(flight, window, f"{where}.vuelos.{i}") for i, flight in enumerate(model.vuelos)
    )
    if tuple(entry.vintage for entry in entries) != flights:
        raise ValueError(f"{where}.vuelos: las entradas no coinciden en orden con serie.vuelos")
    return SeriesWindow(
        window=window,
        stretch_px=tuple(tuple((x, y) for x, y in part) for part in model.trazo_px),
        flights=entries,
    )


def _flight_series(model: _SeriesModel) -> FlightSeries:
    flights = tuple(_vintage(v, f"serie.vuelos.{i}") for i, v in enumerate(model.vuelos))
    excluded = tuple(
        ExcludedFlight(
            _vintage(e.vuelo, f"serie.excluidos.{i}.vuelo"), e.motivo, e.ventanas_probadas
        )
        for i, e in enumerate(model.excluidos)
    )
    both = set(flights) & {e.vintage for e in excluded}
    if both:
        names = ", ".join(str(v) for v in SERIES_CANDIDATES if v in both)
        raise ValueError(f"serie: el vuelo {names} está a la vez en la serie y en los excluidos")
    try:
        return FlightSeries(flights, excluded)
    except ValueError as error:
        raise ValueError(f"serie: {error}") from error


def parse_series(document: object, municipality_code: str) -> SeriesManifest:
    """Manifiesto v3 del municipio, o `ValueError` con el campo que falla."""
    if isinstance(document, dict) and isinstance(document.get("politica"), dict):
        politica = document["politica"]
        found = (politica.get("id"), politica.get("version"))
        if found != (SERIES_POLICY.identifier, SERIES_POLICY.version):
            raise ValueError(
                f"politica: el manifiesto es de {found[0]} v{found[1]}, no de "
                f"{SERIES_POLICY.identifier} v{SERIES_POLICY.version}"
            )
    try:
        model = _ManifestModel.model_validate(document)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"]) or "raíz"
        raise ValueError(f"{location}: {first['msg']}") from error
    if model.municipio != municipality_code:
        raise ValueError(f"municipio: el manifiesto es del municipio {model.municipio}")
    policy = CriterionRef(model.politica.id, model.politica.version)
    series = _flight_series(model.serie)
    gaps = tuple(DeclaredGap(g.desde, g.hasta, g.motivo) for g in model.huecos)
    seen: set[str] = set()
    stretches: list[StretchSeries] = []
    for index, stretch in enumerate(model.tramos):
        where = f"tramos.{index}"
        if stretch.id in seen:
            raise ValueError(f"{where}.id: id de tramo repetido")
        seen.add(stretch.id)
        stretches.append(
            StretchSeries(
                stretch_id=stretch.id,
                status=stretch.estado,
                windows=tuple(
                    _series_window(window, series.flights, f"{where}.ventanas.{i}")
                    for i, window in enumerate(stretch.ventanas)
                ),
            )
        )
    return SeriesManifest(
        municipality_code=model.municipio,
        policy=policy,
        series=series,
        gaps=gaps,
        stretches=tuple(sorted(stretches, key=lambda s: s.stretch_id)),
    )


class JsonComparisonSeriesReader:
    """Implementa `ComparisonSeriesSource` sobre `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_series(self, municipality_code: str) -> SeriesManifest | None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError("código INE de 5 dígitos esperado")
        path = self._directory / f"{municipality_code}.json"
        if not path.is_file():
            return None
        try:
            document = json.loads(path.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as error:
            raise ComparisonManifestFileError(str(path), "JSON ilegible") from error
        try:
            return parse_series(document, municipality_code)
        except ValueError as error:
            raise ComparisonManifestFileError(str(path), str(error)) from error
