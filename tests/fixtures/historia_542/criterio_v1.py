"""Copia de REFERENCIA del criterio @1 (`compare_trail` de `main` antes de la historia #542),
para CA13: `compare_trail_versions(...).previous` debe coincidir campo a campo con esto. Texto
copiado tal cual de `git show main:src/parcel_intel/domain/discrepancy.py` (en f99d7af), salvo el nombre de la función y `criterion=ANCESTOR_CRITERIA[-1]` (antes
`CRITERION`, que valía @1; `PREVIOUS_CRITERION` hasta #703) y `legacy_trail_samples` (antes `trail_samples`, que desde #846
usa el pseudo-eje con holgura). No se usa fuera de los tests."""

# ruff: noqa: E501
import math
from collections.abc import Sequence

from parcel_intel.domain.discrepancy import (
    ComparableTrail,
    Discrepancy,
    DiscrepancyKind,
    Measurement,
    SourceRef,
    TrailRef,
    _bboxes_intersect,
    _check_crs,
    _expand,
    _rounded,
    _uncovered_zone,
    legacy_trail_samples,
)
from parcel_intel.domain.discrepancy_criterion import (
    ANCESTOR_CRITERIA,
    CONFIDENCE_SCALE_M,
    MIN_SIGNIFICANT_LENGTH_M,
    SAMPLE_STEP_M,
    pair_tolerance_m,
    search_radius_m,
)
from parcel_intel.domain.geometry import (
    TrailShape,
    distance_point_to_shape,
    shape_bbox,
    shape_segments,
)


def compare_trail_v1(
    subject: ComparableTrail,
    counterpart_source: SourceRef,
    counterpart_trails: Sequence[ComparableTrail],
) -> Discrepancy | None:
    """¿Está el trazado `subject` (fuente A) en la fuente B? Compara en UN
    sentido; recorrer los dos sentidos y todos los pares de fuentes es del
    caso de uso (#15). Devuelve `None` si no hay discrepancia o si el
    sujeto no tiene ningún trazado medible (geometría vacía).

    Determinista: el resultado no depende del orden de `counterpart_trails`
    (CA12). Lanza `NonMetricCrsError` si algún trazado no está en
    EPSG:25830 y `ValueError` si alguna contraparte no es de
    `counterpart_source`. Algoritmo en ADR 0025 y en la historia #14 (§1c).
    """
    # 1. CRS.
    _check_crs(subject.shape)
    for trail in counterpart_trails:
        _check_crs(trail.shape)
    for trail in counterpart_trails:
        if trail.ref.source != counterpart_source:
            raise ValueError(
                f"La contraparte {trail.ref.trail_id!r} no es de la fuente indicada "
                f"({counterpart_source.kind})."
            )

    # 2. Tolerancia y radio.
    tolerance = pair_tolerance_m(subject.ref.source.kind, counterpart_source.kind)
    radius = search_radius_m(tolerance)

    # 3. Muestreo del sujeto.
    samples = legacy_trail_samples(subject.shape)
    if not samples:
        return None

    # 4. Candidatos: con algún segmento medible y bbox dentro del radio. Orden
    # fijo por trail_id para que el desempate no dependa del orden de entrada.
    search_box = _expand(shape_bbox(subject.shape), radius)
    candidates = [
        trail
        for trail in sorted(counterpart_trails, key=lambda t: t.ref.trail_id)
        if shape_segments(trail.shape) and _bboxes_intersect(shape_bbox(trail.shape), search_box)
    ]

    # 5. Distancia por muestra y candidato más cercano (desempate: el primero).
    distances: list[float] = []
    nearest: list[int | None] = []
    for sample in samples:
        best = math.inf
        best_index: int | None = None
        for index, candidate in enumerate(candidates):
            distance = distance_point_to_shape(sample.point, candidate.shape)
            if distance < best:
                best, best_index = distance, index
        distances.append(best)
        nearest.append(best_index)

    # 6. Clasificación, contando muestras.
    covered = [d <= tolerance for d in distances]
    total_length = math.fsum(s.weight for s in samples)
    covered_length = math.fsum(s.weight for s, c in zip(samples, covered, strict=True) if c)
    uncovered_length = total_length - covered_length
    covered_count = sum(covered)

    if covered_count == len(samples):
        return None

    kind: DiscrepancyKind
    median = math.inf
    if covered_count > 0:
        if uncovered_length <= tolerance:
            return None
        kind = "SOLAPE"
    else:
        order = sorted(range(len(samples)), key=lambda i: (distances[i], i))
        accumulated = 0.0
        for i in order:
            accumulated += samples[i].weight
            if accumulated >= total_length / 2:
                median = distances[i]
                break
        kind = "DESPLAZAMIENTO" if median <= radius else "AUSENTE_EN_FUENTE"

    # 7. Zona (siempre del lado del sujeto).
    zone: TrailShape = _uncovered_zone(samples, covered) if kind == "SOLAPE" else subject.shape

    # 8. Trazados de B implicados.
    implicated: tuple[TrailRef, ...] = ()
    if kind != "AUSENTE_EN_FUENTE":
        refs = {
            candidates[index].ref
            for index, distance in zip(nearest, distances, strict=True)
            if index is not None and distance <= radius
        }
        implicated = tuple(sorted(refs, key=lambda ref: ref.trail_id))

    # 9. Evidencia.
    evidence = [
        Measurement("tolerancia_par_m", _rounded(tolerance), "m"),
        Measurement("radio_busqueda_m", _rounded(radius), "m"),
        Measurement("paso_muestreo_m", _rounded(SAMPLE_STEP_M), "m"),
        Measurement("longitud_sujeto_m", _rounded(total_length), "m"),
    ]
    if kind == "AUSENTE_EN_FUENTE":
        evidence.append(Measurement("longitud_sin_equivalente_m", _rounded(uncovered_length), "m"))
    elif kind == "DESPLAZAMIENTO":
        finite = [d for d in distances if math.isfinite(d)]
        evidence.extend(
            [
                Measurement("desplazamiento_mediano_m", _rounded(median), "m"),
                Measurement("desplazamiento_min_m", _rounded(min(finite)), "m"),
                Measurement("desplazamiento_max_m", _rounded(max(finite)), "m"),
            ]
        )
    else:
        evidence.extend(
            [
                Measurement(
                    "fraccion_solapada", _rounded(covered_length / total_length), "fraccion"
                ),
                Measurement("longitud_no_coincidente_m", _rounded(uncovered_length), "m"),
            ]
        )

    # 10. Confianza: baja estrictamente al crecer la tolerancia del par.
    precision_factor = CONFIDENCE_SCALE_M / (CONFIDENCE_SCALE_M + tolerance)
    if kind == "DESPLAZAMIENTO":
        strength = min(1.0, (median - tolerance) / tolerance)
    else:
        strength = min(1.0, uncovered_length / MIN_SIGNIFICANT_LENGTH_M)

    return Discrepancy(
        kind=kind,
        zone=zone,
        subject=subject.ref,
        counterpart_source=counterpart_source,
        counterpart_trails=implicated,
        confidence=_rounded(strength * precision_factor),
        evidence=tuple(evidence),
        criterion=ANCESTOR_CRITERIA[-1],
    )
