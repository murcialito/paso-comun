"""Criterio de discrepancia entre trazados: el ÚNICO sitio con sus números
(historia #14, CA4; ADR 0025).

Todas las tolerancias y constantes están **razonadas, no calibradas**: son
umbrales de producto a revisar con el fundador y a calibrar contra el
conjunto de validación antes de publicar nada (#16). Cambiar una fila existente
de esta tabla, una constante o el algoritmo de `domain/discrepancy.py` sube
`CRITERION.version` en la misma PR; añadir la fila de una fuente nueva, no,
porque no cambia el resultado de ningún par existente (ADR 0066, decisión 5).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

# Vocabulario único de fuentes: se define en `trail.py` (historia #22, ADR 0029).
from parcel_intel.domain.trail import SourceKind as SourceKind


@dataclass(frozen=True)
class SourcePrecision:
    positional_tolerance_m: float  # error posicional típico de un eje de camino en esa fuente
    rationale: str  # de dónde sale, citando REGISTRY.md


SOURCE_PRECISION: Mapping[SourceKind, SourcePrecision] = MappingProxyType(
    {
        "catastro_vt": SourcePrecision(
            5.0,
            "Cartografía catastral rústica vectorial, digitalizada sobre ortofoto; "
            "error de pocos metros (REGISTRY.md, historia 0021).",
        ),
        "ign_red_transporte": SourcePrecision(
            5.0,
            "Red vectorial del IGN, capturada sobre PNOA/BTN25, fecha_alta 2017-2026 "
            "(REGISTRY.md, historia 0021).",
        ),
        "via_pecuaria_oficial": SourcePrecision(
            10.0,
            "Cartografía informativa de 2014, no deslinde; franja ya cartografiada cuyo "
            "borde es menos preciso que un eje vectorial (REGISTRY.md, historia 0021).",
        ),
        "planimetria_historica": SourcePrecision(
            40.0,
            "Minutas manuscritas 1870-1880, georreferenciadas a posteriori sobre puntos "
            "de control (REGISTRY.md, historias 0021 y #17).",
        ),
        "mtn50_historico": SourcePrecision(
            50.0,
            "Escala 1:50.000 (error gráfico 0,2 mm = 10 m) más la georreferenciación de "
            "una hoja de 1881 (REGISTRY.md, historias 0021 y #17).",
        ),
        "minuta_mtn50_historica": SourcePrecision(
            30.0,
            "Escala 1:25.000 (error gráfico 0,2 mm = 5 m), levantamiento de 1943-1964 y "
            "georreferenciación aceptada con RMSE LOO <= 15 m, es decir 2 x LOO <= 30 m "
            "(ADR 0043); render del WMS de 1 a 2 m/px (REGISTRY.md, historia #211).",
        ),
        "plano_real_sitio_historico": SourcePrecision(
            45.0,
            "Manuscrito de 1810 (Loup) con escala indeterminada, georreferenciado con el "
            "umbral absoluto RMSE LOO <= 20 m (2 x LOO <= 40 m) más unos 5 m de dibujo "
            "(ADR 0110; REGISTRY.md, historia #536).",
        ),
        "topografia_grabada_historica": SourcePrecision(
            45.0,
            "Grabado de 1775 (Aguirre), ca. 1:4.100, georreferenciado con el umbral absoluto "
            "RMSE LOO <= 20 m (2 x LOO <= 40 m) más unos 5 m de dibujo "
            "(ADR 0110; REGISTRY.md, historia #536).",
        ),
    }
)

SOURCE_LABEL: Mapping[SourceKind, str] = MappingProxyType(
    {
        "via_pecuaria_oficial": "vías pecuarias (IDEM)",
        "catastro_vt": "Catastro, vías de dominio público",
        "ign_red_transporte": "red de transporte del IGN",
        "planimetria_historica": "planimetría del IGN",
        "mtn50_historico": "MTN50 histórico del IGN",
        "minuta_mtn50_historica": "minuta del MTN50 del IGN",
        "plano_real_sitio_historico": "plano del Real Sitio de Aranjuez (Loup)",
        "topografia_grabada_historica": "topografía del Real Sitio de Aranjuez (Aguirre)",
    }
)

METRIC_SRID = 25830  # ETRS89 / UTM 30N: el criterio solo mide aquí, nunca reproyecta
SAMPLE_STEP_M = 5.0  # paso de muestreo a lo largo del trazado
SEARCH_RADIUS_FACTOR = 3.0  # radio de búsqueda = 3 × tolerancia del par
CONFIDENCE_SCALE_M = 25.0  # escala de penalización por tolerancia en la confianza
# Longitud a partir de la cual una ausencia o una no coincidencia pesa entera.
MIN_SIGNIFICANT_LENGTH_M = 100.0
DECIMALS = 3  # redondeo de confianza y evidencia (determinismo, CA12)


@dataclass(frozen=True)
class CriterionRef:
    identifier: str
    version: int


CRITERION = CriterionRef(identifier="discrepancia_trazados", version=5)
"""@5 (historia #1033, ADR 0176): el @4 con el paso 11 (`significant_displacement`): un
DESPLAZAMIENTO cuyo sujeto mide menos de `DISPLACEMENT_MIN_LENGTH_M` no es indicio y el resto
multiplica su confianza por `min(1, L / MIN_SIGNIFICANT_LENGTH_M)`; en los sujetos de
`COVER_ANGLE_SUBJECTS` (historia #1039), una muestra solo cubre si el segmento más cercano forma
como mucho `COVER_MAX_ANGLE_DEG` con su eje (con una contraparte poligonal, su dirección de paso:
historia #1074, ADR 0178); todo lo demás es el @4 con otra etiqueta. @4
(historia #846, ADR 0147): el @3 con el pseudo-eje de franja con holgura al borde opuesto
(`strip_pseudo_axis.py`), más la cobertura de un tercero de la historia #845 (ADR 0151): en los
pares de `THIRD_PARTY_COVER_PAIRS`, una carretera asfaltada del IGN que recorre la franja por
dentro la cubre. @3 (historia #703, ADR 0126): en las vías pecuarias, también un camino sin
asfaltar del IGN que recorre la franja por dentro la cubre. @2 (historia #542, ADR 0102): una
carretera asfaltada que recorre la franja por dentro la cubre. @1: solo la distancia al pseudo-eje
(ADR 0025)."""

PREVIOUS_CRITERION = CriterionRef(identifier="discrepancia_trazados", version=4)
"""Solo para calcular el predecesor de cada indicio y el bloque `cambio_criterio` (ADR 0102,
ADR 0126, ADR 0176 §6). Se calcula exactamente como el @4 publicado: pseudo-eje con holgura."""

ANCESTOR_CRITERIA: tuple[CriterionRef, ...] = (
    CriterionRef(identifier="discrepancia_trazados", version=3),
    CriterionRef(identifier="discrepancia_trazados", version=2),
    CriterionRef(identifier="discrepancia_trazados", version=1),
)
"""Criterios anteriores al anterior cuyos ids públicos pueden seguir enlazados fuera (la capa
publicada seguía en @1 al pasar a @3). Solo se usan para `predecesores_anteriores`, nunca en
`cambio_criterio` (ADR 0126 §5). En este orden y con el pseudo-eje anterior
(`legacy_trail_samples`, ADR 0147 §4)."""

# Longitud mínima del sujeto de un DESPLAZAMIENTO para ser indicio (paso 11 del @5; decisión del
# fundador, 2026-12-25, #1020; historia #1033, ADR 0176). Inclusiva: 50 m se conserva. Razonada
# con la medición del piloto y el lote 1, no calibrada.
DISPLACEMENT_MIN_LENGTH_M = 50.0

# Ángulo máximo entre el eje de un sujeto de `COVER_ANGLE_SUBJECTS` y el segmento de la
# contraparte que lo cubre (paso 6 del @5; decisión del fundador, 2026-12-25, #1039; ADR 0177).
# Como línea: va de 0° (paralelo) a 90° (perpendicular). Más de 60° no cubre: el segmento cruza
# el eje, no lo recorre. Razonado con la medición del piloto y el lote 1 (75° apenas toca nada
# más que los cruces claros; 45° trata como no cubiertos caminos que siguen la vía en una curva).
COVER_MAX_ANGLE_DEG = 60.0
# Una pieza de franja es una cabecera (su borde cruza el eje, así que no da su dirección) si la
# sección transversal por su punto medio supera este múltiplo de la anchura estimada `2·h`: en
# un lado, la sección es la anchura; en una cabecera, el largo de la franja. Razonado, no calibrado.
COVER_HEAD_SECTION_FACTOR = 2.5
# Radio de la ventana con que se mide la dirección de paso de un polígono en la regla del ángulo
# (historia #1074, ADR 0178): más que la anchura de un camino de Catastro (5-10 m) y que la de una
# vereda (20 m), para que dominen los dos lados largos; local en caminos curvos de varios km.
# Razonado, no calibrado.
COVER_POLYGON_DIRECTION_RADIUS_M = 25.0
# Coherencia mínima (|resultante| / longitud) del tensor de orientación. Por debajo, el polígono no
# tiene dirección junto a la muestra (cruce en X o en T, esquina en L, plaza) y no se descarta nada.
# Razonada, no calibrada.
COVER_POLYGON_DIRECTION_MIN_COHERENCE = 0.5
COVER_ANGLE_SUBJECTS: frozenset[SourceKind] = frozenset({"via_pecuaria_oficial"})
"""Sujetos cuya muestra solo cuenta como cubierta si el segmento más cercano de la contraparte
forma como mucho `COVER_MAX_ANGLE_DEG` con su eje (historia #1039, ADR 0177; con una contraparte
poligonal, su dirección de paso, historia #1074, ADR 0178). Solo el criterio
actual; el anterior y los antecesores no lo aplican. La cobertura por franja ya exige su ángulo."""

# --- Cubrimiento por franja (historia #542, ADR 0102; #703, ADR 0126). Razonados, no calibrados.
STRIP_COVER_COUNTERPARTS: frozenset[SourceKind] = frozenset({"ign_red_transporte"})
"""Fuentes B cuya contraparte puede cubrir una franja por dentro. Decisión del fundador
(2026-12-02, comentario en #542): con carácter general solo las **carreteras asfaltadas** de la
red del IGN (`ComparableTrail.paved_road`, ADR 0050); un camino de tierra dentro de la franja no
la cubre (puede ser justo un camino estrechado por una ocupación). Decisión del fundador
(2026-12-08, comentario en #703): en los sujetos de `STRIP_COVER_UNPAVED_SUBJECTS` (vías
pecuarias) cubren también los caminos sin asfaltar, sin umbral de anchura; la ocupación la miden
`parcelas_franja` y el estrechamiento, que no leen el informe. Catastro `VT` no entra."""
STRIP_COVER_UNPAVED_SUBJECTS: frozenset[SourceKind] = frozenset({"via_pecuaria_oficial"})
"""Sujetos en los que también cubren por franja las contrapartes **no** `paved_road` de
`STRIP_COVER_COUNTERPARTS` (historia #703, ADR 0126 §1)."""
STRIP_SECTION_MAX_M = 150.0  # sección transversal más larga: más que la cañada (75 m)
STRIP_COVER_MAX_ANGLE_DEG = 30.0  # ángulo máximo entre la contraparte y el borde (alineada)
STRIP_COVER_MIN_ALIGNED_M = 25.0  # longitud mínima alineada de una racha (ruido)
# Holgura mínima del pseudo-eje al borde opuesto (historia #846, ADR 0147). Razonada, no
# calibrada: el mismo metro de margen con el que se mide que un tramo va dentro de la vía.
STRIP_AXIS_CLEARANCE_M = 1.0


def strip_border_margin_m(counterpart: SourceKind) -> float:
    """Margen de borde: solo el error posicional de la contraparte (ADR 0102 §2)."""
    return SOURCE_PRECISION[counterpart].positional_tolerance_m


# --- Cobertura de un tercero (historia #845, ADR 0151). Razonada, no calibrada.
THIRD_PARTY_COVER_PAIRS: frozenset[tuple[SourceKind, SourceKind]] = frozenset(
    {("via_pecuaria_oficial", "catastro_vt")}
)
"""Pares (A, B) en los que una carretera asfaltada de `THIRD_PARTY_COVER_SOURCE` que recorre la
franja A por dentro la cubre aunque no sea de B (historia #845, ADR 0151). Misma regla que el
ADR 0102: la carretera existe sobre el terreno aunque Catastro no la recoja como camino. Solo
asfaltadas (`paved_road`): los caminos sin asfaltar del IGN no cubren frente a Catastro."""
THIRD_PARTY_COVER_SOURCE: SourceKind = "ign_red_transporte"


def third_party_cover_margin_m() -> float:
    """Margen de borde de la cobertura de un tercero: el error posicional de la fuente que
    CUBRE (el IGN, 5 m), no el de B (ADR 0102 §2, ADR 0151 §2)."""
    return strip_border_margin_m(THIRD_PARTY_COVER_SOURCE)


def pair_tolerance_m(a: SourceKind, b: SourceKind) -> float:
    """Tolerancia del par de fuentes: suma cuadrática de sus tolerancias
    posicionales (errores independientes), `math.hypot(t_a, t_b)`."""
    return math.hypot(
        SOURCE_PRECISION[a].positional_tolerance_m,
        SOURCE_PRECISION[b].positional_tolerance_m,
    )


def search_radius_m(tolerance_m: float) -> float:
    return SEARCH_RADIUS_FACTOR * tolerance_m


def correspondence_radius_m(a: SourceKind, b: SourceKind) -> float:
    """Distancia máxima a la que el criterio todavía mira un trazado de la
    fuente `b` al evaluar uno de la fuente `a`. `compare_trail` ya descarta
    las contrapartes cuyo bbox no corta el bbox del sujeto ampliado este
    radio; un prefiltro espacial externo (#15) que conserve al menos esas
    contrapartes da exactamente el mismo resultado que la fuerza bruta."""
    return search_radius_m(pair_tolerance_m(a, b))
