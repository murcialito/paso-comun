"""Escritor del fichero INTERNO de cruces con infraestructura (historia #745, ADR 0131).

`<directorio>/<ine>.json` (`cruces_infraestructura@2`): UTF-8, claves ordenadas, `indent=1`,
sin fecha de generación y con `\\n` final (escribir dos veces da los mismos bytes). Un elemento
por cruce aplicado con el id público del indicio, su origen (`planeamiento` o `red_ign`), sus
ids anteriores, la vía, los km sobre el eje, los metros y un punto en EPSG:25830 (2 decimales).
Ningún `record_id`, id `ti-…`, referencia catastral ni geometría de planeamiento: la lista de
claves es cerrada y los ids se validan antes de
escribir. Todo o nada: se serializan y validan todos los municipios en memoria, se escriben
todos a ficheros temporales y solo entonces se renombran. Se niega a escribir bajo `site/`.
"""

import json
import math
import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.adapters.evidence_packages.json_sink import is_under_site
from parcel_intel.domain.infrastructure_crossing import (
    INFRASTRUCTURE_CROSSINGS_FORMAT,
    InfrastructureCrossingRecord,
    MunicipalInfrastructureCrossings,
)
from parcel_intel.ports.errors import InfrastructureCrossingWriteError

WARNING = "Fichero interno de cruces con infraestructura: no se publica."
PUBLIC_ID_RE = re.compile(r"^[0-9a-f]{16}(-[1-9][0-9]*)?$")
ROUTE_ID_RE = re.compile(r"^vp-[A-Za-z0-9_.-]+(?:~[1-9][0-9]*)?$")
"""Clave de eje (`axis_key`, ADR 0160 §4): la vía o, en un eje secundario, `<vía>~<n>`."""
MUNICIPALITY_RE = re.compile(r"^[0-9]{5}$")
FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")
CROSSING_ORIGINS = ("planeamiento", "red_ign")

INVALID = "fichero interno de cruces: datos no válidos; no se ha escrito nada"
UNDER_SITE = "fichero interno de cruces: no se escribe bajo site/; no se ha escrito nada"
DISK = "fichero interno de cruces: no se ha podido escribir"


def _invalid() -> InfrastructureCrossingWriteError:
    return InfrastructureCrossingWriteError(INVALID)


def _number(value: float) -> float:
    if not math.isfinite(value):
        raise _invalid()
    return round(value, 2) + 0.0


def _crossing(record: InfrastructureCrossingRecord) -> dict[str, object]:
    if PUBLIC_ID_RE.fullmatch(record.indicio_id) is None:
        raise _invalid()
    if record.route_id is not None and ROUTE_ID_RE.fullmatch(record.route_id) is None:
        raise _invalid()
    km = [[_number(a), _number(b)] for a, b in record.km]
    if any(not 0 <= a < b for a, b in km):
        raise _invalid()
    if not record.length_m > 0:
        raise _invalid()
    if record.origin not in CROSSING_ORIGINS or any(
        PUBLIC_ID_RE.fullmatch(value) is None for value in record.previous_ids
    ):
        raise _invalid()
    return {
        "indicio": record.indicio_id,
        "origen": record.origin,
        "ids_anteriores": list(record.previous_ids),
        "via": record.route_id,
        "km": km,
        "metros": _number(record.length_m),
        "punto": [_number(record.point[0]), _number(record.point[1])],
    }


def crossings_to_json_text(crossings: MunicipalInfrastructureCrossings) -> str:
    if (
        MUNICIPALITY_RE.fullmatch(crossings.municipality_code) is None
        or FINGERPRINT_RE.fullmatch(crossings.publication_fingerprint) is None
        or crossings.unmapped < 0
        or crossings.road_partial < 0
    ):
        raise _invalid()
    document = {
        "formato": INFRASTRUCTURE_CROSSINGS_FORMAT,
        "municipio": crossings.municipality_code,
        "metodo_retirada": crossings.withdrawal_method,
        "huella_publicacion": crossings.publication_fingerprint,
        "sin_proyeccion": crossings.unmapped,
        "red_ign_parciales": crossings.road_partial,
        "aviso": WARNING,
        "cruces": [_crossing(record) for record in crossings.crossings],
    }
    return json.dumps(document, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


class JsonInfrastructureCrossingSink:
    """Implementa `InfrastructureCrossingSink`: `<directory>/<ine>.json`, todo o nada."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def write(self, crossings: Sequence[MunicipalInfrastructureCrossings]) -> int:
        if is_under_site(self._directory):
            raise InfrastructureCrossingWriteError(UNDER_SITE)
        rendered = [
            (item.municipality_code, crossings_to_json_text(item).encode("utf-8"))
            for item in crossings
        ]
        if len({code for code, _ in rendered}) != len(rendered):
            raise _invalid()
        if not rendered:
            return 0
        staged: list[tuple[str, Path]] = []
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            for code, data in rendered:
                fd, tmp_name = tempfile.mkstemp(dir=self._directory, suffix=".tmp")
                staged.append((tmp_name, self._directory / f"{code}.json"))
                with os.fdopen(fd, "wb") as tmp:
                    tmp.write(data)
            for tmp_name, path in staged:
                os.replace(tmp_name, path)
        except OSError:
            raise InfrastructureCrossingWriteError(DISK) from None
        finally:
            for tmp_name, _ in staged:
                Path(tmp_name).unlink(missing_ok=True)
        return len(rendered)
