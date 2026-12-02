"""Imágenes «antes y ahora» de un indicio (historia #456, ADR 0092). Datos sintéticos: las
comparaciones salen de `tests.convergence_support.comparison_for` (coherentes con el trazo)."""

import dataclasses
import hashlib
from types import MappingProxyType

import pytest

from parcel_intel.domain import indicio_images
from parcel_intel.domain.comparison_image import (
    COMPARISON_POLICY,
    COMPARISON_SLOTS,
    DECLARED_GAPS,
    ComparisonManifest,
    OmittedSlot,
    StretchComparison,
)
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.indicio_images import (
    IMAGES_WARNING_NOT_APPROVED,
    INDICIO_IMAGE_ALT_TEXT,
    INDICIO_IMAGE_SLOTS,
    INDICIO_IMAGES_TEXT_VALIDATION,
    INDICIO_IMAGES_WARNING,
    INVALID_IMAGES,
    SELECTION_TEXT,
    IndicioImages,
    build_indicio_images,
    compute_indicio_images_text_hash,
    indicio_images_notes,
    indicio_images_text_fingerprint,
    indicio_images_texts_approved,
    stretch_length_in_window,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.published_comparison import (
    NOT_AVAILABLE_TEXT,
    NOT_IN_MANIFEST,
    OMISSION_TEXT,
    SERVED_BY_TEXT,
    ComparisonNotPublishableError,
    PublishedOmission,
    check_comparison_manifest,
)
from tests.convergence_support import INE, comparison_for

X0, Y0 = 460000.0, 4438000.0


def _line(*parts: tuple[tuple[float, float], ...]) -> MultiLineGeometry:
    return MultiLineGeometry(tuple(parts), 25830)


LONG = _line(((X0, Y0), (X0 + 1000.0, Y0)))  # tres ventanas
SHORT = _line(((X0, Y0), (X0 + 200.0, Y0)))  # una ventana


def _window(min_x: int, min_y: int, max_x: int, max_y: int) -> OrthophotoWindow:
    return OrthophotoWindow(min_x, min_y, max_x, max_y, 25830, 100, 100)


def _without(comparison: StretchComparison, index: int, *slots: str) -> StretchComparison:
    """La ventana `index` pierde las imágenes de `slots` (pasan a `sin_cobertura`)."""
    target = comparison.windows[index]
    vintages = {slot.name: slot.vintages for slot in COMPARISON_SLOTS}
    window = dataclasses.replace(
        target,
        images=tuple(image for image in target.images if image.slot not in slots),
        omitted=(
            *target.omitted,
            *(OmittedSlot(slot, "sin_cobertura", vintages[slot], None) for slot in slots),
        ),
    )
    windows = list(comparison.windows)
    windows[index] = window
    return dataclasses.replace(comparison, windows=tuple(windows))


def _lengths(stretch: MultiLineGeometry, comparison: StretchComparison) -> list[float]:
    return [stretch_length_in_window(stretch, w.window) for w in comparison.windows]


# --- stretch_length_in_window ------------------------------------------------------------


@pytest.mark.parametrize(
    ("stretch", "expected"),
    [
        (_line(((10.0, 10.0), (20.0, 10.0))), 10.0),  # dentro
        (_line(((-50.0, 50.0), (150.0, 50.0))), 100.0),  # atraviesa
        (_line(((50.0, 50.0), (150.0, 50.0))), 50.0),  # sale por un lado
        (_line(((-10.0, -10.0), (110.0, 110.0))), round(100 * 2**0.5, 2)),  # diagonal
        (_line(((-10.0, 200.0), (110.0, 200.0))), 0.0),  # fuera, paralelo
        (_line(((200.0, 0.0), (300.0, 100.0))), 0.0),  # fuera, oblicuo
        (_line(((0.0, 0.0), (0.0, 100.0))), 100.0),  # sobre el borde (rectángulo cerrado)
        (_line(((10.0, 10.0),)), 0.0),  # parte de un solo punto
        (MultiLineGeometry((), 25830), 0.0),  # vacía
        (_line(((0.0, 50.0), (40.0, 50.0)), ((60.0, 50.0), (300.0, 50.0))), 80.0),  # dos partes
        (_line(((0.0, 50.0), (40.0, 50.0), (40.0, 150.0))), 90.0),  # quiebro que sale
        (_line(((0.0, 1.0), (0.004, 1.0))), 0.0),  # redondeo a 0,01 m
        (_line(((0.0, 1.0), (1.0 / 3.0, 1.0))), 0.33),
    ],
)
def test_longitud_recortada_a_la_ventana(stretch: MultiLineGeometry, expected: float) -> None:
    assert stretch_length_in_window(stretch, _window(0, 0, 100, 100)) == expected


# --- Huella del aviso ---------------------------------------------------------------------


def test_el_aviso_es_el_aprobado_y_su_huella_coincide() -> None:
    assert INDICIO_IMAGES_WARNING == (
        "Imágenes limitadas: este indicio no ha sido revisado por una persona. Cuando se "
        "revise, se mostrarán todas las ventanas y épocas disponibles. Las imágenes muestran "
        "el terreno; no prueban nada."
    )
    assert indicio_images_text_fingerprint() == f"INDICIO_IMAGES_WARNING|{INDICIO_IMAGES_WARNING}"
    assert (
        compute_indicio_images_text_hash()
        == hashlib.sha256(indicio_images_text_fingerprint().encode("utf-8")).hexdigest()
    )
    assert INDICIO_IMAGES_TEXT_VALIDATION.text_hash == compute_indicio_images_text_hash()
    assert indicio_images_texts_approved()
    assert "issues/447#issuecomment-" in INDICIO_IMAGES_TEXT_VALIDATION.validation_url


def test_aviso_cambiado_sin_visto_bueno_no_se_publica(monkeypatch: pytest.MonkeyPatch) -> None:
    comparison = comparison_for(SHORT)
    monkeypatch.setattr(
        indicio_images,
        "INDICIO_IMAGES_TEXTS",
        MappingProxyType({"INDICIO_IMAGES_WARNING": "Otro aviso."}),
    )
    assert not indicio_images_texts_approved()
    with pytest.raises(ComparisonNotPublishableError) as error:
        build_indicio_images(SHORT, comparison)
    assert error.value.reason == IMAGES_WARNING_NOT_APPROVED
    assert "Otro aviso" not in str(error.value)


# --- build_indicio_images -----------------------------------------------------------------


def test_una_ventana_con_las_dos_epocas() -> None:
    comparison = comparison_for(SHORT)
    images = build_indicio_images(SHORT, comparison)
    assert images.warning == INDICIO_IMAGES_WARNING
    assert images.not_available is None
    window = images.window
    assert window is not None
    source = comparison.windows[0]
    assert (window.width_px, window.height_px) == (source.window.width_px, source.window.height_px)
    assert window.stretch_px == source.stretch_px
    assert [i.slot for i in window.images] == list(INDICIO_IMAGE_SLOTS)
    assert [i.period for i in window.images] == ["1956-1957", "2023"]
    assert window.omitted == ()
    for image in window.images:
        assert image.alt_text == INDICIO_IMAGE_ALT_TEXT.format(periodo=image.period)
        assert "tramo a verificar" not in image.alt_text
    assert images.images() == window.images


def test_la_ventana_mas_larga_y_el_trazo_tal_cual() -> None:
    comparison = comparison_for(LONG)
    lengths = _lengths(LONG, comparison)
    assert len(lengths) == 3
    best = lengths.index(max(lengths))
    images = build_indicio_images(LONG, comparison)
    assert images.window is not None
    assert images.window.stretch_px == comparison.windows[best].stretch_px


def test_en_empate_la_primera_del_manifiesto() -> None:
    # Dos partes iguales y simétricas: dos ventanas con la misma longitud recortada.
    stretch = _line(((X0, Y0), (X0 + 80.0, Y0)), ((X0 + 3000.0, Y0), (X0 + 3080.0, Y0)))
    comparison = comparison_for(stretch)
    lengths = _lengths(stretch, comparison)
    assert len(lengths) >= 2 and lengths[0] == max(lengths) and lengths.count(lengths[0]) >= 2
    images = build_indicio_images(stretch, comparison)
    assert images.window is not None
    assert images.window.stretch_px == comparison.windows[0].stretch_px


def test_prefiere_la_mas_larga_entre_las_que_tienen_las_dos() -> None:
    comparison = comparison_for(LONG)
    lengths = _lengths(LONG, comparison)
    best = lengths.index(max(lengths))
    comparison = _without(comparison, best, "reciente")
    images = build_indicio_images(LONG, comparison)
    assert images.window is not None
    others = [i for i in range(len(lengths)) if i != best]
    second = max(others, key=lambda i: (lengths[i], -i))
    assert images.window.stretch_px == comparison.windows[second].stretch_px
    assert images.window.omitted == ()


def test_sin_ninguna_con_las_dos_la_mas_larga_con_la_omision_declarada() -> None:
    comparison = comparison_for(LONG)
    lengths = _lengths(LONG, comparison)
    best = lengths.index(max(lengths))
    for index in range(len(lengths)):
        comparison = _without(comparison, index, "1956-1957")
    comparison = _without(comparison, best, "reciente")  # la más larga, sin ninguna
    images = build_indicio_images(LONG, comparison)
    window = images.window
    assert window is not None
    assert window.stretch_px == comparison.windows[best].stretch_px
    assert window.images == ()
    assert window.omitted == tuple(
        PublishedOmission(slot, OMISSION_TEXT) for slot in INDICIO_IMAGE_SLOTS
    )


def test_tramo_demasiado_largo_sin_ventana() -> None:
    comparison = dataclasses.replace(
        comparison_for(SHORT), status="tramo_demasiado_largo", windows=()
    )
    images = build_indicio_images(SHORT, comparison)
    assert images.window is None
    assert images.not_available == NOT_AVAILABLE_TEXT
    assert images.images() == ()


def test_tramo_ausente_del_manifiesto() -> None:
    with pytest.raises(ComparisonNotPublishableError) as error:
        build_indicio_images(SHORT, None)
    assert error.value.reason == NOT_IN_MANIFEST


def test_un_fallo_en_una_ventana_no_elegida_hace_fallar() -> None:
    comparison = comparison_for(LONG)
    lengths = _lengths(LONG, comparison)
    worst = lengths.index(min(lengths))
    target = comparison.windows[worst]
    vintages = {slot.name: slot.vintages for slot in COMPARISON_SLOTS}
    failed = dataclasses.replace(
        target,
        images=tuple(i for i in target.images if i.slot != "1997-2003"),
        omitted=(
            *target.omitted,
            OmittedSlot("1997-2003", "fallo", vintages["1997-2003"], "TimeoutError"),
        ),
    )
    windows = list(comparison.windows)
    windows[worst] = failed
    with pytest.raises(ComparisonNotPublishableError) as error:
        build_indicio_images(LONG, dataclasses.replace(comparison, windows=tuple(windows)))
    assert "fallo de descarga" in error.value.reason


def test_trazo_incoherente_hace_fallar() -> None:
    moved = _line(((X0, Y0 + 1.0), (X0 + 200.0, Y0 + 1.0)))
    with pytest.raises(ComparisonNotPublishableError) as error:
        build_indicio_images(moved, comparison_for(SHORT))
    assert "no corresponde al tramo actual" in error.value.reason


def test_imagen_con_otra_atribucion_en_cualquier_ventana_hace_fallar() -> None:
    comparison = comparison_for(LONG)
    last = comparison.windows[-1]
    images = tuple(
        dataclasses.replace(i, attribution="x") if i.slot == "2006-2011" else i for i in last.images
    )
    windows = (*comparison.windows[:-1], dataclasses.replace(last, images=images))
    with pytest.raises(ComparisonNotPublishableError) as error:
        build_indicio_images(LONG, dataclasses.replace(comparison, windows=windows))
    assert "atribución" in error.value.reason


# --- Invariantes de IndicioImages ---------------------------------------------------------


def _published() -> IndicioImages:
    return build_indicio_images(SHORT, comparison_for(SHORT))


def test_invariantes_del_bloque() -> None:
    good = _published()
    window = good.window
    assert window is not None
    with pytest.raises(ComparisonNotPublishableError) as error:
        IndicioImages(window, "otro aviso", None)
    assert error.value.reason == IMAGES_WARNING_NOT_APPROVED
    for wrong in (
        (None, None),  # sin ventana ni «no disponible»
        (window, NOT_AVAILABLE_TEXT),  # con ventana y «no disponible»
        (dataclasses.replace(window, images=window.images[::-1]), None),  # otro orden
        (dataclasses.replace(window, images=window.images[:1]), None),  # falta una franja
        (
            dataclasses.replace(
                window,
                images=window.images[:1],
                omitted=(PublishedOmission("reciente", "otro texto"),),
            ),
            None,
        ),
        (
            dataclasses.replace(
                window, omitted=(PublishedOmission("1975", OMISSION_TEXT),)
            ),  # franja de más
            None,
        ),
    ):
        with pytest.raises(ComparisonNotPublishableError) as error:
            IndicioImages(wrong[0], INDICIO_IMAGES_WARNING, wrong[1])
        assert error.value.reason == INVALID_IMAGES


# --- Notas -------------------------------------------------------------------------------


def test_notas() -> None:
    manifest = ComparisonManifest(INE, COMPARISON_POLICY, DECLARED_GAPS, ())
    notes = indicio_images_notes(check_comparison_manifest(manifest, INE))
    assert notes.selection == "ventana_antes_ahora v2"  # v2 desde #459
    assert notes.criterion == SELECTION_TEXT
    assert notes.slots == INDICIO_IMAGE_SLOTS
    assert notes.periods == ("1956-1957", "2023")
    assert notes.policy == "imagenes_comparacion v2"
    assert notes.warning == INDICIO_IMAGES_WARNING
    assert notes.served_by == SERVED_BY_TEXT
    assert notes.not_available == NOT_AVAILABLE_TEXT
    assert [slot for slot in INDICIO_IMAGE_SLOTS] == [
        s.name for s in COMPARISON_SLOTS if s.name in INDICIO_IMAGE_SLOTS
    ]
