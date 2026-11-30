"""Tapado de fotos con Pillow (historia #427, CA1 a CA3)."""

import io

import pytest
from PIL import Image, ImageCms

from parcel_intel.adapters.image_redaction import PillowPhotoRedactor
from parcel_intel.domain.jpeg_segments import inspect_jpeg
from parcel_intel.domain.notice_moderation import (
    OPAQUE_MAX_CHANNEL,
    RedactionZone,
    output_size,
    verification_box,
)
from parcel_intel.ports.photo_redaction import PhotoRedactionError, PhotoRedactor
from tests.adapters.image_redaction.photos import (
    jpeg_markers,
    noise_image,
    photo_with_noise_around,
    to_jpeg,
)

REDACTOR: PhotoRedactor = PillowPhotoRedactor()
BIG = (1600, 1200)
THREE_ZONES = (
    RedactionZone(0, 0, 120, 90),  # esquina superior izquierda: toca los dos bordes
    RedactionZone(700, 500, 800, 620),
    RedactionZone(1480, 1100, 1600, 1200),  # esquina inferior derecha
)


def _boxes(zones: tuple[RedactionZone, ...], src: tuple[int, int]) -> tuple[RedactionZone, ...]:
    out = output_size(*src)
    boxes = [verification_box(z, src, out) for z in zones]
    assert all(b is not None for b in boxes)
    return tuple(b for b in boxes if b is not None)


# --- Bloque 0 (CA1): valores iniciales de OPACITY_INSET_PX y OPAQUE_MAX_CHANNEL ----------------
@pytest.mark.parametrize("seed", range(6))
def test_bloque_0_el_oraculo_pasa_con_ruido_saturado_alrededor_de_40_x_40(seed: int) -> None:
    """Zona de 40 × 40 con ruido blanco saturado alrededor, 1600 × 1200 reducida a 1024."""
    x = 100 + 211 * seed
    y = 90 + 167 * seed
    zone = RedactionZone(x, y, x + 40, y + 40)
    source = to_jpeg(noise_image(BIG, seed), quality=95)
    out = REDACTOR.redact(source, (zone,), output_size(*BIG))
    (box,) = _boxes((zone,), BIG)
    assert min(box.x1 - box.x0, box.y1 - box.y0) >= 18  # 25,6 px reducidos, menos 2 × 3
    assert max(REDACTOR.max_channel(out, (box,))) <= OPAQUE_MAX_CHANNEL


# --- CA2 ------------------------------------------------------------------------------------------
def test_dos_fotos_una_con_tres_zonas_y_otra_sin_zonas() -> None:
    first = to_jpeg(photo_with_noise_around(BIG, THREE_ZONES, seed=1))
    small_size = (800, 600)
    second = to_jpeg(photo_with_noise_around(small_size, (), seed=2))

    out_first = REDACTOR.redact(first, THREE_ZONES, output_size(*BIG))
    out_second = REDACTOR.redact(second, (), output_size(*small_size))

    assert Image.open(io.BytesIO(out_first)).size == (1024, 768)
    assert Image.open(io.BytesIO(out_second)).size == (800, 600)  # no se amplía
    for out in (out_first, out_second):
        assert inspect_jpeg(out).ok
    boxes = _boxes(THREE_ZONES, BIG)
    channels = REDACTOR.max_channel(out_first, boxes)
    assert len(channels) == 3
    assert all(c <= OPAQUE_MAX_CHANNEL for c in channels)
    assert REDACTOR.max_channel(out_second, ()) == ()


def test_con_el_relleno_pintado_a_la_mitad_la_comprobacion_falla() -> None:
    zone = RedactionZone(700, 500, 800, 620)
    source = to_jpeg(photo_with_noise_around(BIG, (zone,), seed=3))
    half = RedactionZone(zone.x0, zone.y0, zone.x0 + 50, zone.y1)  # doble que pinta media zona
    out = REDACTOR.redact(source, (half,), output_size(*BIG))
    (box,) = _boxes((zone,), BIG)
    assert REDACTOR.max_channel(out, (box,))[0] > OPAQUE_MAX_CHANNEL


def test_sin_pintar_nada_la_zona_no_es_opaca() -> None:
    zone = RedactionZone(700, 500, 800, 620)
    source = to_jpeg(photo_with_noise_around(BIG, (zone,), seed=4))
    out = REDACTOR.redact(source, (), output_size(*BIG))
    (box,) = _boxes((zone,), BIG)
    assert REDACTOR.max_channel(out, (box,))[0] > OPAQUE_MAX_CHANNEL


def test_sin_zonas_la_foto_sigue_siendo_la_foto() -> None:
    source = to_jpeg(photo_with_noise_around((800, 600), (), seed=5))
    out = REDACTOR.redact(source, (), (800, 600))
    original = Image.open(io.BytesIO(source)).convert("RGB")
    redone = Image.open(io.BytesIO(out)).convert("RGB")
    diffs = [abs(a - b) for a, b in zip(original.tobytes(), redone.tobytes(), strict=True)]
    assert sum(diffs) / len(diffs) < 6  # recodificada, no sustituida


def test_la_salida_es_baseline_420_y_reproducible() -> None:
    source = to_jpeg(photo_with_noise_around((800, 600), (), seed=6))
    first = REDACTOR.redact(source, (), (640, 480))
    second = REDACTOR.redact(source, (), (640, 480))
    assert first == second
    markers = jpeg_markers(first)
    assert 0xC0 in markers and 0xC2 not in markers  # baseline, no progresivo
    sof = first.index(b"\xff\xc0")
    assert first[sof + 11] == 0x22  # componente Y con muestreo 2 × 2 (4:2:0)


# --- CA3 ---
def _dirty_jpeg() -> bytes:
    image = photo_with_noise_around((800, 600), (), seed=7)
    exif = Image.Exif()
    exif[0x010F] = "Fabricante"
    exif[0x0110] = "Modelo"
    gps = exif.get_ifd(0x8825)
    gps[1] = "N"
    gps[2] = (40.0, 8.0, 31.0)
    gps[3] = "W"
    gps[4] = (3.0, 24.0, 44.0)
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    return to_jpeg(image, exif=exif.tobytes(), icc_profile=icc, comment=b"comentario secreto")


def test_una_entrada_con_icc_exif_y_comentario_sale_sin_metadatos() -> None:
    dirty = _dirty_jpeg()
    assert {0xE1, 0xE2, 0xFE} <= set(jpeg_markers(dirty))  # la entrada sí los lleva
    assert not inspect_jpeg(dirty).ok

    out = REDACTOR.redact(dirty, (RedactionZone(10, 10, 100, 100),), (640, 480))

    markers = set(jpeg_markers(out))
    assert not markers & {0xE1, 0xE2, 0xED, 0xFE}
    assert inspect_jpeg(out).ok
    assert b"Exif" not in out and b"ICC_PROFILE" not in out and b"secreto" not in out
    info = Image.open(io.BytesIO(out)).info
    assert not {"icc_profile", "exif", "comment"} & set(info)


# --- Errores y vista con cuadrícula ------------------------------------------------------------
def test_una_zona_fuera_de_la_foto_o_una_salida_mayor_se_rechazan() -> None:
    source = to_jpeg(photo_with_noise_around((800, 600), (), seed=8))
    with pytest.raises(PhotoRedactionError, match="zona 1"):
        REDACTOR.redact(source, (RedactionZone(790, 0, 810, 10),), (800, 600))
    with pytest.raises(PhotoRedactionError, match="mayor"):
        REDACTOR.redact(source, (), (900, 600))
    with pytest.raises(PhotoRedactionError):
        REDACTOR.max_channel(source, (RedactionZone(790, 0, 810, 10),))


def test_lo_que_no_es_un_jpeg_o_pasa_de_1600_px_se_rechaza_sin_volcar_bytes() -> None:
    png = io.BytesIO()
    Image.new("RGB", (10, 10)).save(png, format="PNG")
    for data in (b"basura secreta", png.getvalue(), to_jpeg(Image.new("RGB", (1700, 100)))):
        with pytest.raises(PhotoRedactionError) as error:
            REDACTOR.redact(data, (), (10, 10))
        assert "secreta" not in str(error.value)


def test_la_vista_con_cuadricula_es_un_png_del_mismo_tamano_con_lineas_cada_100_px() -> None:
    source = to_jpeg(Image.new("RGB", (800, 600), (0, 0, 255)))
    png = REDACTOR.grid_preview(source)
    image = Image.open(io.BytesIO(png))
    assert image.format == "PNG" and image.size == (800, 600)
    raw = image.convert("RGB").tobytes()

    def pixel(x: int, y: int) -> bytes:
        start = (y * 800 + x) * 3
        return raw[start : start + 3]

    assert pixel(300, 350) != pixel(250, 350)  # línea roja en x = 300
    assert pixel(300, 350)[0] > 200
    assert pixel(250, 250) == pixel(251, 251)  # sin línea entre medias
    with pytest.raises(PhotoRedactionError):
        REDACTOR.grid_preview(source, step_px=1)
