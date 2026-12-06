"""Historia #535: la anchura oficial del estrechamiento sale de `2 · NM_AREA / NM_LONG`
(`NM_LONG` es el perímetro de la IDEM). Todo sintético y sin red."""

from pathlib import Path

import pytest

from parcel_intel.adapters.width_signal_files import report_to_geojson_text
from parcel_intel.adapters.width_signal_files.geojson_reader import GeoJsonWidthSignalReader
from parcel_intel.domain.width_signal import (
    MAX_CONFIDENCE,
    NARROWING_RATIO_THRESHOLD,
    WIDTH_METHOD,
    WidthAssessment,
    assess_width,
    official_width_m,
)
from parcel_intel.ports.errors import StripSignalFileError
from tests.adapters.width_signal_files.test_files import _report

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]


def _assess(
    area: float, perimeter: float, piece_area: float = 10000.0, covered: float = 4000.0
) -> WidthAssessment:
    return assess_width("Vereda", area, perimeter, piece_area, covered, 1)


def test_ca1_anchura_oficial_es_dos_veces_area_entre_perimetro() -> None:
    """CA1. Dado un elemento de la IDEM con `NM_AREA` = 46.000 m² y `NM_LONG` = 4.000 m
    (franja de ~23 m) cuando se evalúa una pieza entonces `official_width_m` es 23,0 (±0,1)
    y no 11,5."""
    width = official_width_m(46000.0, 4000.0)
    assert width is not None and abs(width - 23.0) < 0.1
    result = _assess(46000.0, 4000.0, piece_area=46000.0, covered=1000.0)
    assert result.evidence is not None
    assert abs(result.evidence.official_width_m - 23.0) < 0.1


def test_ca2_umbral_de_3_m_sobre_la_anchura_real() -> None:
    """CA2. Dado un elemento con anchura real de 2 m (`2·area/long` < 3) cuando se evalúa
    entonces la pieza es `sin_datos` con el motivo de anchura por debajo del mínimo, y con 4 m
    (`2·area/long` ≥ 3) se evalúa."""
    narrow = _assess(2000.0, 2000.0)  # 2 · 2000 / 2000 = 2 m
    assert narrow.outcome == "sin_datos"
    assert narrow.reason is not None and "por debajo del mínimo" in narrow.reason
    assert _assess(4000.0, 2000.0).outcome != "sin_datos"  # 4 m
    assert _assess(1499.0, 1000.0).outcome == "sin_datos"  # 2,998 m
    assert _assess(1500.0, 1000.0).outcome != "sin_datos"  # 3 m


def test_ca3_umbral_de_50_m_sobre_la_longitud_real() -> None:
    """CA3. Dado una pieza cuya longitud real (`área_pieza / anchura`) es 40 m cuando se
    evalúa entonces `sin_datos` («demasiado corta»), y con 60 m se evalúa."""
    # anchura 10 m (área 10000, perímetro 2000)
    short = _assess(10000.0, 2000.0, piece_area=400.0, covered=100.0)
    assert short.outcome == "sin_datos"
    assert short.reason is not None and "demasiado corta" in short.reason
    assert _assess(10000.0, 2000.0, piece_area=600.0, covered=100.0).outcome != "sin_datos"


def test_ca4_ratio_resultado_y_confianza_no_cambian_solo_las_anchuras() -> None:
    """CA4. Dado cualquier pieza evaluable cuando se compara con el método anterior entonces
    `ratio`, `outcome` y `confidence` son idénticos y solo cambian `anchura_oficial_m` y
    `anchura_catastral_m` (×2) en las piezas que ya eran evaluables en ambos."""
    for covered in (0.0, 1000.0, 4000.0, 5000.0, 9000.0):
        area, length, piece_area = 30000.0, 3000.0, 20000.0  # `length` = NM_LONG
        new = assess_width("Vereda", area, length, piece_area, covered, 1 if covered else 0)
        old_width = area / length  # método anterior
        old_ratio = min(covered, piece_area) / piece_area
        assert new.outcome != "sin_datos"
        if new.ratio is not None:
            assert abs(new.ratio - old_ratio) < 1e-12
        if new.outcome == "indicio":
            expected = MAX_CONFIDENCE * (NARROWING_RATIO_THRESHOLD - old_ratio)
            assert new.confidence is not None
            assert abs(new.confidence - expected / NARROWING_RATIO_THRESHOLD) < 1e-12
            assert new.evidence is not None
            assert abs(new.evidence.official_width_m - 2 * old_width) < 1e-9
            old_cadastral = min(covered, piece_area) / (piece_area / old_width)
            assert abs(new.evidence.cadastral_width_m - 2 * old_cadastral) < 1e-9


def test_ca5_metodo_arroba_2_y_el_lector_rechaza_arroba_1(tmp_path: Path) -> None:
    """CA5. Dado el fichero interno de `estrechamiento-via-pecuaria` cuando se escribe
    entonces el método de la colección es `estrechamiento_via_pecuaria@2`; el lector rechaza
    `@1` con un mensaje que manda a regenerar (sin repetir el valor), y la salida sigue siendo
    reproducible byte a byte."""
    assert WIDTH_METHOD == "estrechamiento_via_pecuaria@2"
    text = report_to_geojson_text(_report())
    assert text == report_to_geojson_text(_report())
    assert '"metodo": "estrechamiento_via_pecuaria@2"' in text
    (tmp_path / "28043.geojson").write_text(text, encoding="utf-8")
    assert GeoJsonWidthSignalReader(tmp_path).read("28043").method == WIDTH_METHOD
    old = text.replace("estrechamiento_via_pecuaria@2", "estrechamiento_via_pecuaria@1")
    (tmp_path / "28043.geojson").write_text(old, encoding="utf-8")
    with pytest.raises(StripSignalFileError) as error:
        GeoJsonWidthSignalReader(tmp_path).read("28043")
    assert "@1" not in str(error.value)
    from parcel_intel.domain.strip_signals import STRIP_SIGNALS

    assert "regenera" in STRIP_SIGNALS["estrechamiento_via_pecuaria"].regenerate_hint


def test_ca6_documentacion_dice_perimetro() -> None:
    """CA6. Dado `NM_LONG` en las fixtures cuando se documentan las fuentes entonces
    `REGISTRY.md`, el comentario de `domain/width_signal.py` y de `livestock_trail.py` dicen
    «perímetro» y la anchura es `2·NM_AREA/NM_LONG`."""
    registry = (ROOT / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
    assert "**perímetro** del polígono" in registry
    assert "`2·NM_AREA / NM_LONG`" in registry
    for rel in ("domain/width_signal.py", "domain/livestock_trail.py"):
        assert "perímetro" in (ROOT / "src/parcel_intel" / rel).read_text(encoding="utf-8").lower()
    assert "2 · area_m2 / perímetro" in (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")


def test_ca7_leccion_registrada() -> None:
    """CA7. La lección queda en `docs/lessons/LESSONS.md` (el `ratio` es invariante a la
    escala; el método se versiona al cambiar umbrales)."""
    lessons = (ROOT / "docs/lessons/LESSONS.md").read_text(encoding="utf-8")
    assert "Historia #535" in lessons
    assert "invariante a la escala" in lessons
    assert "se versiona" in lessons
