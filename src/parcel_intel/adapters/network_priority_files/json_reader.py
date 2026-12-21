"""Lector del informe interno de prioridad de red (historia #212, ADR 0065).

Reconstruye exactamente el `MunicipalNetworkPriorityReport` que escribió
`JsonNetworkPriorityWriter`. Sin fichero: `None`. JSON ilegible, forma inválida, CRS
distinto de EPSG:25830, un método distinto de `NETWORK_PRIORITY_METHOD` (historia #846: un
informe `prioridad_red@1` no se mezcla con el pseudo-eje nuevo) o un informe incoherente:
`NetworkPriorityFileError`.
"""

import json
import re
from pathlib import Path

from pydantic import ValidationError

from parcel_intel.adapters.network_priority_files.json_writer import CRS
from parcel_intel.adapters.network_priority_files.models import (
    IsolatedPartModel,
    NetworkPriorityFileModel,
    PriorityModel,
    ProvenanceModel,
)
from parcel_intel.domain.discrepancy import Measurement
from parcel_intel.domain.discrepancy_criterion import CriterionRef
from parcel_intel.domain.network_priority import (
    NETWORK_PRIORITY_METHOD,
    NETWORK_PRIORITY_WEIGHTS,
    AppliedWeight,
    IsolatedPart,
    MunicipalNetworkPriorityReport,
    NetworkLayerSummary,
    NetworkPriority,
    NetworkTrailRef,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import NetworkPriorityFileError

_MUNICIPALITY_RE = re.compile(r"\d{5}")
OTHER_METHOD_MESSAGE = "informe de prioridad de otro método; regenera con `prioridad-red`"


def _provenance(model: ProvenanceModel) -> Provenance:
    return Provenance(
        source=model.fuente,
        url=model.url,
        retrieved_at=model.fecha_descarga,
        license=model.licencia,
        redistribution=Redistribution(model.redistribucion),
    )


def _method(text: str) -> CriterionRef:
    identifier, version = text.split("/")
    return CriterionRef(identifier=identifier, version=int(version))


def _part(model: IsolatedPartModel) -> IsolatedPart:
    return IsolatedPart(
        length_m=model.longitud_m,
        has_exit=model.tiene_salida,
        dead_end=model.fondo_de_saco,
        trails=tuple(NetworkTrailRef(t.fuente, t.id) for t in model.tramos),
        nodes=tuple((x, y) for x, y in model.nodos),
    )


def _priority(
    model: PriorityModel, municipality_code: str, method: CriterionRef
) -> NetworkPriority:
    return NetworkPriority(
        candidate_id=model.candidate_id,
        municipality_code=municipality_code,
        method=method,
        status=model.estado,
        outcome=model.resultado,
        score=model.puntuacion,
        weights=tuple(AppliedWeight(w.clave, w.peso, w.veces) for w in model.pesos_aplicados),
        main_part_length_m=model.parte_principal_m,
        isolated_parts=tuple(_part(p) for p in model.partes_aisladas),
        discarded_parts=model.partes_descartadas,
        evidence=tuple(Measurement(m.medida, m.valor, m.unidad) for m in model.evidencia),
        reason=model.motivo,
    )


def read_report(path: Path) -> MunicipalNetworkPriorityReport:
    where = str(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise NetworkPriorityFileError(where, f"JSON ilegible: {error}") from error
    try:
        model = NetworkPriorityFileModel.model_validate(raw)
    except ValidationError as error:
        first = error.errors()[0]
        location = ".".join(str(part) for part in first["loc"])
        raise NetworkPriorityFileError(where, f"{location}: {first['msg']}") from error
    if model.crs != CRS:
        raise NetworkPriorityFileError(where, f"CRS {model.crs!r}; solo se admite {CRS}")
    if model.pesos != dict(NETWORK_PRIORITY_WEIGHTS):
        raise NetworkPriorityFileError(where, "pesos distintos de los del método")
    method = _method(model.metodo)
    if method != NETWORK_PRIORITY_METHOD:
        raise NetworkPriorityFileError(where, OTHER_METHOD_MESSAGE)
    try:
        return MunicipalNetworkPriorityReport(
            municipality_code=model.municipio,
            method=method,
            candidates_method=_method(model.metodo_candidatos),
            status=model.estado,
            reason=model.motivo,
            layers=tuple(
                NetworkLayerSummary(layer.fuente, layer.trazados, _provenance(layer.procedencia))
                for layer in model.capas
            ),
            boundary_provenance=(
                _provenance(model.procedencia_limite)
                if model.procedencia_limite is not None
                else None
            ),
            priorities=tuple(_priority(p, model.municipio, method) for p in model.prioridades),
        )
    except ValueError as error:
        raise NetworkPriorityFileError(where, f"informe incoherente: {error}") from error


class JsonNetworkPriorityReader:
    """Implementa `NetworkPrioritySource` sobre `<directory>/<ine>.json`."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_report(self, municipality_code: str) -> MunicipalNetworkPriorityReport | None:
        if not _MUNICIPALITY_RE.fullmatch(municipality_code):
            raise ValueError(f"código INE de 5 dígitos esperado: {municipality_code!r}")
        path = self._directory / f"{municipality_code}.json"
        if not path.is_file():
            return None
        return read_report(path)
