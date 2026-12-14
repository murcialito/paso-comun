"""Datos SINTÉTICOS de la precisión con casos de campo (historia #548). Nada es real: ids,
huellas y coordenadas están inventados; sin red."""

import dataclasses
import json
from collections.abc import Sequence
from pathlib import Path

from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateReader
from parcel_intel.adapters.validation_cases.casos_campo_json import render_casos_campo
from parcel_intel.cli import main
from parcel_intel.domain.candidate_evaluation import EvaluableCandidate
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.field_case import (
    DISCARD_REASONS,
    EXCLUSION_REASONS,
    CollectionSummary,
    FieldCase,
    FieldCaseFile,
    FieldLabel,
    metric_case_geometry,
)
from parcel_intel.domain.field_check import FIELD_COLLECTIONS, FieldCollection
from parcel_intel.domain.geometry import MultiLineGeometry
from tests.fixtures.backoffice_indicios.generar import INE as INE_INDICIOS
from tests.fixtures.backoffice_indicios.generar import discrepancias_document
from tests.fixtures.indicios_revision import ID_A, fingerprint_of

INE = "28043"
SHA_OK = "a" * 64
SHA_OLD = "b" * 64


def linea(k: int, x0: float = 460000.0, largo: float = 100.0) -> MultiLineGeometry:
    """Línea horizontal de `largo` m en su propia fila (`k` * 1000 m al norte)."""
    y = 4436000.0 + 1000.0 * k
    return MultiLineGeometry((((x0, y), (x0 + largo, y)),), 25830)


def element_id(k: int) -> str:
    return f"{k:016x}"


def caso(
    k: int,
    etiqueta: FieldLabel = "positivo",
    coleccion: FieldCollection = "indicios",
    huella: str = SHA_OK,
    geometria: MultiLineGeometry | None = None,
) -> FieldCase:
    return FieldCase(
        collection=coleccion,
        element_id=element_id(k),
        geometry=geometria if geometria is not None else linea(k),
        label=etiqueta,
        month="2026-11",
        role="revisora",
        fingerprint=huella,
    )


def _resumen(
    casos: Sequence[FieldCase], coleccion: str, fuera: dict[str, int]
) -> CollectionSummary:
    etiquetas = [c.label for c in casos if c.collection == coleccion]
    return CollectionSummary(
        etiquetas.count("positivo"),
        etiquetas.count("negativo"),
        tuple((r, fuera.get(r, 0)) for r in EXCLUSION_REASONS),
        tuple((r, 0) for r in DISCARD_REASONS),
    )


def fichero(
    casos: Sequence[FieldCase], ine: str = INE, fuera: dict[str, int] | None = None
) -> FieldCaseFile:
    ordenados = tuple(
        sorted(casos, key=lambda c: (FIELD_COLLECTIONS.index(c.collection), c.element_id))
    )
    return FieldCaseFile(
        ine,
        ordenados,
        tuple((col, _resumen(ordenados, col, fuera or {})) for col in FIELD_COLLECTIONS),  # type: ignore[misc]
    )


def referencia(casos: Sequence[FieldCase]) -> dict[tuple[str, str], str]:
    """Huellas vigentes de la referencia: las de los casos con `SHA_OK`."""
    return {c.key: SHA_OK for c in casos}


def medido(k: int, ine: str = INE, desplazamiento_m: float = 5.0) -> EvaluableCandidate:
    """Un elemento del método medido que cubre la línea `k` (a `desplazamiento_m`)."""
    base = linea(k)
    ((a, b),) = base.lines
    shape = MultiLineGeometry(
        (((a[0], a[1] + desplazamiento_m), (b[0], b[1] + desplazamiento_m)),), 25830
    )
    return EvaluableCandidate(f"{k + 500:016x}", ine, shape)


def escenario_ca9(
    con_positivo_extra: bool = False, coleccion: FieldCollection = "indicios"
) -> tuple[FieldCaseFile, dict[tuple[str, str], str], list[EvaluableCandidate]]:
    """CA9: 6 positivos señalados, 3 negativos señalados, 1 negativo y 1 positivo que el
    método ya no señala y 1 caso con huella cambiada (12 casos); con `con_positivo_extra`,
    un positivo señalado más (13)."""
    casos: list[FieldCase] = []
    medidos: list[EvaluableCandidate] = []
    k = 1
    for etiqueta, n in (("positivo", 6), ("negativo", 3)):
        for _ in range(n):
            casos.append(caso(k, etiqueta, coleccion))  # type: ignore[arg-type]
            medidos.append(medido(k))
            k += 1
    casos.append(caso(k, "negativo", coleccion))  # ya no señalado
    k += 1
    casos.append(caso(k, "positivo", coleccion))  # ya no señalado
    k += 1
    caducado = caso(k, "positivo", coleccion)
    medidos.append(medido(k))  # aunque siga señalado, cuenta como caducado
    casos.append(caducado)
    k += 1
    if con_positivo_extra:
        casos.append(caso(k, "positivo", coleccion))
        medidos.append(medido(k))
    actual = referencia(casos)
    actual[caducado.key] = SHA_OLD
    return fichero(casos), actual, medidos


# --- Comandos (medir-candidatos y calibrar-parcela-franja) ---------------------------------


def escribir_campo(carpeta: Path, file: FieldCaseFile) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{file.municipality_code}.json"
    ruta.write_bytes(render_casos_campo(file))
    return ruta


def escribir_publicado(raiz: Path) -> None:
    """`<raiz>/discrepancias/28043.geojson` con la fixture sintética de #563."""
    carpeta = raiz / "discrepancias"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / f"{INE_INDICIOS}.geojson").write_text(
        json.dumps(discrepancias_document(), ensure_ascii=False), encoding="utf-8"
    )


EJE_COLMENAR = MultiLineGeometry((((450000.0, 4435000.0), (450200.0, 4435000.0)),), 25830)
"""Sobre el candidato `acierto` de `medir_candidatos_support` y la pieza con indicio de
`calibrar_parcela_franja_support`."""
EJE_LEJANO = MultiLineGeometry((((455000.0, 4438000.0), (455200.0, 4438000.0)),), 25830)
"""Sobre el candidato `lejano`; lejos de cualquier pieza con indicio."""


def caso_indicio(geometria: MultiLineGeometry, etiqueta: FieldLabel = "positivo") -> FieldCase:
    """Caso de `indicios` vigente frente a lo publicado de `escribir_publicado` (ID_A)."""
    return dataclasses.replace(
        caso(1, etiqueta, "indicios", huella=fingerprint_of(ID_A), geometria=geometria),
        element_id=ID_A,
    )


def casos_candidatos(entrada: Path) -> list[FieldCase]:
    """Un caso por candidato del informe de `entrada` (Colmenar): `acierto` positivo y
    `lejano` negativo, vigentes frente a ese mismo informe."""
    report = GeoJsonCutCandidateReader(entrada).get_report(INE)
    assert report is not None
    casos: list[FieldCase] = []
    for candidate, etiqueta in zip(report.candidates, ("positivo", "negativo"), strict=True):
        geometria = metric_case_geometry(candidate.stretch.lines)
        assert geometria is not None
        casos.append(
            dataclasses.replace(
                caso(1, etiqueta, "candidatos", geometria=geometria),  # type: ignore[arg-type]
                element_id=candidate.candidate_id,
                fingerprint=candidate_fingerprint(candidate),
            )
        )
    return casos


def opciones_campo(campo: Path, publicado: Path, referencia: Path) -> list[str]:
    return [
        "--campo",
        str(campo),
        "--publicado",
        str(publicado),
        "--referencia-candidatos",
        str(referencia),
    ]


def medir_con_campo(casos: Path, entrada: Path, salida: Path, *extra: str) -> int:
    args = main._build_parser().parse_args(
        [
            "medir-candidatos",
            "--geometrias",
            str(casos.parent / "sin-geometrias"),
            "--casos",
            str(casos),
            "--entrada",
            str(entrada),
            "--salida",
            str(salida),
            *extra,
        ]
    )
    code: int = args.func(args)
    return code
