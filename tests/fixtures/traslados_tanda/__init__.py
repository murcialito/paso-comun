"""Paquetes de indicios SINTÉTICOS para el mapa de traslados de una tanda (historia #1043,
ADR 0171): un lado anterior (`discrepancia_trazados@4`, lo desplegado) y uno nuevo (`@5`) del
mismo municipio, con un caso de cada motivo. Ni ids ni huellas son reales.

Cada tramo se describe con `Tramo`; `files` los pasa a `MunicipalPackageFiles` (índice más un
paquete por tramo) y `write` los escribe como los deja `revision-tanda`.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from parcel_intel.ports.backoffice_deployment import MunicipalPackageFiles

INE = "28900"
BATCH = "lote-prueba"
OLD_CRITERION = "discrepancia_trazados@4"
NEW_CRITERION = "discrepancia_trazados@5"
VIA = "vp-2890001"
OTHER_VIA = "vp-2890002"


def tramo_id(letter: str, suffix: int = 0) -> str:
    """16 hex derivados de una letra (determinista); con `suffix`, `-<n>`."""
    base = hashlib.sha256(letter.encode()).hexdigest()[:16]
    return base if suffix == 0 else f"{base}-{suffix}"


def sha(label: str) -> str:
    return hashlib.sha256(label.encode()).hexdigest()


@dataclass(frozen=True)
class Tramo:
    id: str
    indicio: str
    fingerprint: str
    kind: str = "solape_parcial"
    state: str = "con_eje"
    route: str | None = VIA
    km: tuple[float, float] | None = (0.0, 1.0)
    axis: int | None = None
    previous: tuple[str, ...] = field(default=())
    length_m: float | None = None


def _length(tramo: Tramo) -> float | None:
    if tramo.state != "con_eje" or tramo.km is None:
        return None
    return (
        tramo.length_m if tramo.length_m is not None else round((tramo.km[1] - tramo.km[0]) * 1000)
    )


def package(tramo: Tramo, criterion: str, code: str = INE) -> dict[str, object]:
    block: dict[str, object] = {"estado": tramo.state, "via": tramo.route}
    if tramo.state == "con_eje" and tramo.km is not None:
        block |= {"km_inicio": tramo.km[0], "km_fin": tramo.km[1]}
        if tramo.axis is not None:
            block["eje"] = {"n": tramo.axis, "tipo": "ramal", "sale_de": 0, "km_empalme_m": 10}
    return {
        "esquema": "paquete_indicio@1",
        "municipio": code,
        "tramo_id": tramo.id,
        "indicio": tramo.indicio,
        "tramo_sha256": tramo.fingerprint,
        "propiedades": {
            "criterio": criterion,
            "ids_anteriores": list(tramo.previous),
            "tramo": block,
        },
    }


def index(tramos: Sequence[Tramo], code: str = INE) -> dict[str, object]:
    entries: list[dict[str, object]] = []
    for tramo in tramos:
        km = tramo.km if tramo.state == "con_eje" else None
        entries.append(
            {
                "tramo_id": tramo.id,
                "indicio": tramo.indicio,
                "tramo_sha256": tramo.fingerprint,
                "fichero": f"{tramo.id}.json",
                "tipo": tramo.kind,
                "confianza": "media",
                "estado_tramo": tramo.state,
                "via": tramo.route,
                "km_inicio": km[0] if km else None,
                "km_fin": km[1] if km else None,
                "longitud_m": _length(tramo),
                "muy_corto": False,
                "rotulo": None,
            }
        )
    return {
        "esquema": "indice_paquetes_indicios@1",
        "municipio": code,
        "nombre_municipio": "Sintético",
        "indicios": entries,
    }


def files(
    tramos: Sequence[Tramo],
    criterion: str,
    *,
    code: str = INE,
    extra: dict[str, dict[str, object]] | None = None,
) -> MunicipalPackageFiles:
    documents: dict[str, dict[str, object] | None] = {
        f"{t.id}.json": package(t, criterion, code) for t in tramos
    }
    documents.update(extra or {})
    return MunicipalPackageFiles(
        index=index(tramos, code),
        documents=documents,
        sizes={name: 1 for name in documents},
    )


def write(root: Path, tramos: Sequence[Tramo], criterion: str, code: str = INE) -> Path:
    directory = root / code
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "indice.json").write_text(json.dumps(index(tramos, code)), encoding="utf-8")
    for tramo in tramos:
        (directory / f"{tramo.id}.json").write_text(
            json.dumps(package(tramo, criterion, code)), encoding="utf-8"
        )
    return directory


# --- Escenario de CA1 -------------------------------------------------------------------------
# Una letra por caso; los indicios (`i-<letra>`) son ids de 16 hex.


def indicio(letter: str) -> str:
    return tramo_id("indicio-" + letter)


def old_tramos() -> list[Tramo]:
    return [
        Tramo(tramo_id("A"), indicio("A"), sha("A")),  # sin cambios
        Tramo(tramo_id("B"), indicio("B"), sha("B-old")),  # mismo id, otra huella
        Tramo(tramo_id("C"), indicio("C"), sha("C-old")),  # id y huella nuevos
        Tramo(tramo_id("D"), indicio("D"), sha("D-old")),  # 1 -> n
        Tramo(tramo_id("E1"), indicio("E1"), sha("E1-old"), km=(0.0, 0.5)),  # n -> 1
        Tramo(tramo_id("E2"), indicio("E2"), sha("E2-old"), km=(0.5, 1.0)),
        Tramo(tramo_id("F"), indicio("F"), sha("F-old")),  # sin_pareja
        Tramo(tramo_id("G"), indicio("G"), sha("G-old")),  # solape_insuficiente
        Tramo(tramo_id("H"), indicio("H"), sha("H-old")),  # tipo_distinto
        Tramo(tramo_id("I"), indicio("I"), sha("I-old")),  # via_distinta
    ]


def new_tramos() -> list[Tramo]:
    return [
        Tramo(tramo_id("A"), indicio("A"), sha("A")),
        Tramo(tramo_id("B"), indicio("B"), sha("B-new")),
        Tramo(tramo_id("C2"), indicio("C2"), sha("C-new"), previous=(indicio("C"),)),
        Tramo(tramo_id("D1"), indicio("D1"), sha("D1"), km=(0.0, 0.5), previous=(indicio("D"),)),
        Tramo(tramo_id("D2"), indicio("D2"), sha("D2"), km=(0.5, 1.0), previous=(indicio("D"),)),
        Tramo(
            tramo_id("E"),
            indicio("E"),
            sha("E"),
            km=(0.0, 1.0),
            previous=(indicio("E1"), indicio("E2")),
        ),
        Tramo(tramo_id("G2"), indicio("G2"), sha("G-new"), km=(0.8, 1.8), previous=(indicio("G"),)),
        Tramo(
            tramo_id("H2"), indicio("H2"), sha("H-new"), kind="otro_tipo", previous=(indicio("H"),)
        ),
        Tramo(
            tramo_id("I2"), indicio("I2"), sha("I-new"), route=OTHER_VIA, previous=(indicio("I"),)
        ),
    ]


EXPECTED_PAIRS = {
    tramo_id("B"): tramo_id("B"),
    tramo_id("C2"): tramo_id("C"),
}
EXPECTED_NOT_TRANSFERRED = {
    tramo_id("D"): "ambiguo_varios_destinos",
    tramo_id("E1"): "ambiguo_varios_origenes",
    tramo_id("E2"): "ambiguo_varios_origenes",
    tramo_id("F"): "sin_pareja",
    tramo_id("G"): "solape_insuficiente",
    tramo_id("H"): "tipo_distinto",
    tramo_id("I"): "via_distinta",
}
