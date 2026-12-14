"""Resumen de una pasada de importación de decisiones — historia #709 (hija A2 de #707).

Lo que un importador (`candidatos`, `indicios`, `campo`, `franjas`) cuenta por municipio:
recuentos, los ids de las decisiones saltadas por caducadas o ausentes y los municipios que
fallaron (solo el código, sin motivo). Es lo único que llega al cuerpo de la PR de decisiones,
así que no lleva huellas, notas, alias ni nada del fichero: solo ids con forma cerrada y números.

`summary_document` / `parse_summary` son el esquema `resumen_importacion@1`, con lista blanca
exacta. Ningún mensaje de error repite un valor. Solo stdlib.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, Literal, get_args

from parcel_intel.domain.candidate_review import CANDIDATE_ID_RE
from parcel_intel.domain.dossier import PUBLIC_ID_RE
from parcel_intel.domain.strip_package import STRIP_ITEM_ID_RE

SUMMARY_FORMAT: Final = "resumen_importacion@1"

Importer = Literal["candidatos", "indicios", "campo", "franjas"]
MunicipalStatus = Literal["importado", "fallo"]

_MUNICIPALITY_RE: Final = re.compile(r"[0-9]{5}")
_FIELD_ID_RE: Final = re.compile(
    rf"(?:candidatos/(?:{CANDIDATE_ID_RE.pattern})|indicios/(?:{PUBLIC_ID_RE.pattern}))"
)


class InvalidImportSummaryError(ValueError):
    """Un resumen no cumple su esquema (sin valores)."""


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _id_ok(importer: str, value: object) -> bool:
    if not isinstance(value, str):
        return False
    if importer == "candidatos":
        return CANDIDATE_ID_RE.fullmatch(value) is not None
    if importer == "indicios":
        return PUBLIC_ID_RE.fullmatch(value) is not None
    if importer == "franjas":
        return (
            value.startswith("franjas/")
            and STRIP_ITEM_ID_RE.fullmatch(value.removeprefix("franjas/")) is not None
        )
    return _FIELD_ID_RE.fullmatch(value) is not None


@dataclass(frozen=True)
class MunicipalSummary:
    code: str
    status: MunicipalStatus
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    kept: int = 0
    files: int = 0
    stale: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class ImportSummary:
    importer: Importer
    municipalities: tuple[MunicipalSummary, ...]

    def __post_init__(self) -> None:
        if self.importer not in get_args(Importer):
            raise InvalidImportSummaryError("importador no reconocido")
        seen: set[str] = set()
        for item in self.municipalities:
            if not isinstance(item.code, str) or not _MUNICIPALITY_RE.fullmatch(item.code):
                raise InvalidImportSummaryError("municipio no es un código INE de 5 dígitos")
            if item.code in seen:
                raise InvalidImportSummaryError("municipio repetido")
            seen.add(item.code)
            if item.status not in get_args(MunicipalStatus):
                raise InvalidImportSummaryError(f"{item.code}: estado no reconocido")
            counts = (item.new, item.updated, item.unchanged, item.kept, item.files)
            if not all(_is_count(n) for n in counts):
                raise InvalidImportSummaryError(f"{item.code}: recuento no válido")
            if item.status == "fallo" and (any(counts) or item.stale or item.missing):
                raise InvalidImportSummaryError(f"{item.code}: un fallo no lleva recuentos")
            for name, ids in (("caducadas", item.stale), ("ausentes", item.missing)):
                if not all(_id_ok(self.importer, i) for i in ids):
                    raise InvalidImportSummaryError(f"{item.code}: {name} con un id no válido")
                if list(ids) != sorted(set(ids)):
                    raise InvalidImportSummaryError(f"{item.code}: {name} sin ordenar o repetidas")


_ITEM_KEYS: Final = [
    "municipio",
    "estado",
    "nuevas",
    "actualizadas",
    "sin_cambios",
    "conservadas",
    "ficheros",
    "caducadas",
    "ausentes",
]


def summary_document(summary: ImportSummary) -> dict[str, Any]:
    """El documento `resumen_importacion@1`, en el orden del esquema."""
    return {
        "formato": SUMMARY_FORMAT,
        "importador": summary.importer,
        "municipios": [
            {
                "municipio": m.code,
                "estado": m.status,
                "nuevas": m.new,
                "actualizadas": m.updated,
                "sin_cambios": m.unchanged,
                "conservadas": m.kept,
                "ficheros": m.files,
                "caducadas": list(m.stale),
                "ausentes": list(m.missing),
            }
            for m in summary.municipalities
        ],
    }


def _is_list(value: object) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, str)


def _municipal(item: object) -> MunicipalSummary:
    if not isinstance(item, Mapping) or set(item) != set(_ITEM_KEYS):
        raise InvalidImportSummaryError("municipio con campos distintos de los del esquema")
    if not (_is_list(item["caducadas"]) and _is_list(item["ausentes"])):
        raise InvalidImportSummaryError("caducadas y ausentes deben ser listas")
    status = item["estado"]
    if status not in get_args(MunicipalStatus):
        raise InvalidImportSummaryError("estado no reconocido")
    return MunicipalSummary(
        code=item["municipio"],
        status=status,
        new=item["nuevas"],
        updated=item["actualizadas"],
        unchanged=item["sin_cambios"],
        kept=item["conservadas"],
        files=item["ficheros"],
        stale=tuple(item["caducadas"]),
        missing=tuple(item["ausentes"]),
    )


def parse_summary(document: object) -> ImportSummary:
    """Valida un `resumen_importacion@1` con lista blanca exacta y lo devuelve."""
    if not isinstance(document, Mapping) or set(document) != {
        "formato",
        "importador",
        "municipios",
    }:
        raise InvalidImportSummaryError("campos distintos de los del esquema")
    if document["formato"] != SUMMARY_FORMAT:
        raise InvalidImportSummaryError("formato no reconocido")
    items = document["municipios"]
    if not _is_list(items):
        raise InvalidImportSummaryError("municipios debe ser una lista")
    importer = document["importador"]
    if importer not in get_args(Importer):
        raise InvalidImportSummaryError("importador no reconocido")
    return ImportSummary(importer, tuple(_municipal(i) for i in items))
