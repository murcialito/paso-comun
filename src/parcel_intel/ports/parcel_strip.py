from collections.abc import Sequence
from typing import Protocol

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.parcel_strip import MunicipalParcelStripReport, ParcelStripCover
from parcel_intel.domain.parcel_strip_calibration import CalibrationFile


class ParcelStripCoverPort(Protocol):
    """Capacidad: cuánto de una franja cae en cada clase de parcela y el núcleo no camino tras
    una banda de tolerancia (historia #443, ADR 0087). Es un port porque la erosión y la
    intersección exactas no se reimplementan en el dominio (lecciones 0001-0002, ADR 0032,
    ADR 0071 §2)."""

    def cover(
        self,
        strip: Geometry,
        road: Sequence[Geometry],
        non_road: Sequence[Geometry],
        other: Sequence[Geometry],
        tolerance_m: float,
    ) -> ParcelStripCover:
        """Todo en EPSG:25830 (otro srid -> `ValueError`). Cada anillo es un polígono sin
        huecos (como `Parcel.geometry`). Lo solapado se asigna por prioridad:
        road > non_road > other. Núcleo = strip ∩ (unión(non_road) − unión(road)) erosionado
        `tolerance_m`: se une ANTES de erosionar, así que un lindero entre dos parcelas no
        camino no resta. Solo cuentan partes de dimensión 2. `strip.rings == ()` -> todo 0.
        `tolerance_m` negativo o no finito -> `ValueError`."""
        ...


class ParcelStripSink(Protocol):
    """Capacidad: guardar el informe interno «parcela en la franja» de un municipio (#443)."""

    def write(self, report: MunicipalParcelStripReport) -> None: ...


class ParcelStripCalibrationSource(Protocol):
    """Capacidad: leer, de un municipio, las piezas del fichero interno de #443 con sus
    fracciones y la pieza de la IDEM, para calibrar y medir la señal (historia #444)."""

    def read(self, municipality_code: str) -> CalibrationFile:
        """Sin fichero: `StripSignalUnavailableError`; no válido, de otro municipio o de
        otro método: `StripSignalFileError`."""
        ...
