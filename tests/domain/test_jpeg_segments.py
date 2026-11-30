"""Lista blanca de segmentos JPEG del dominio (historia #427) frente a `jpeg.js` del Worker."""

import pytest

from parcel_intel.domain.jpeg_segments import JPEG_MAX_BYTES, inspect_jpeg
from tests.infra.nodo_worker import jpeg_samples

_SAMPLES = jpeg_samples()

_REASONS = {
    "exif": "segmento_no_permitido",
    "xmp": "segmento_no_permitido",
    "icc": "segmento_no_permitido",
    "iptc": "segmento_no_permitido",
    "adobe_app14": "segmento_no_permitido",
    "comentario": "segmento_no_permitido",
    "jfif_con_miniatura": "miniatura",
    "jfxx": "segmento_no_permitido",
    "exif_entre_barridos": "segmento_no_permitido",
    "datos_tras_eoi": "datos_tras_eoi",
    "sin_eoi": "truncado",
    "dos_soi": "segmento_no_permitido",
    "sof3": "segmento_no_permitido",
    "lado_1601": "dimensiones",
    "ancho_cero": "dimensiones",
    "png": "no_es_jpeg",
    "diminuto": "no_es_jpeg",
}


@pytest.mark.parametrize("name", sorted(_SAMPLES))
def test_inspect_jpeg_acepta_y_rechaza_lo_mismo_que_el_worker(name: str) -> None:
    sample = _SAMPLES[name]
    result = inspect_jpeg(bytes.fromhex(sample["hex"]))
    assert result.ok is sample["ok"]
    if result.ok:
        assert (result.width, result.height) == (sample["ancho"], sample["alto"])
        assert result.reason is None
    else:
        assert (result.width, result.height) == (0, 0)


@pytest.mark.parametrize(("name", "reason"), sorted(_REASONS.items()))
def test_el_motivo_es_un_codigo_cerrado(name: str, reason: str) -> None:
    assert inspect_jpeg(bytes.fromhex(_SAMPLES[name]["hex"])).reason == reason


def test_los_validos_cubren_progresivo_rst_y_relleno() -> None:
    for name in (
        "valido",
        "valido_progresivo",
        "valido_con_rst",
        "valido_con_relleno",
        "lado_1600",
    ):
        assert inspect_jpeg(bytes.fromhex(_SAMPLES[name]["hex"])).ok, name


def test_un_jpeg_cortado_en_cada_posicion_nunca_se_acepta_ni_falla() -> None:
    valid = bytes.fromhex(_SAMPLES["valido_progresivo"]["hex"])
    for cut in range(len(valid)):
        assert not inspect_jpeg(valid[:cut]).ok, cut


def test_mas_de_un_millon_de_bytes_no_es_jpeg() -> None:
    big = bytes.fromhex(_SAMPLES["valido"]["hex"]) + b"\x00" * JPEG_MAX_BYTES
    assert inspect_jpeg(big).reason == "no_es_jpeg"


def test_datos_densos_en_ff00_no_son_cuadraticos() -> None:
    valid = bytes.fromhex(_SAMPLES["valido"]["hex"])
    # Sustituye la entropía por 400 kB de `FF 00`: debe acabar al instante y aceptar.
    sos = valid.index(b"\xff\xda")
    length = (valid[sos + 2] << 8) | valid[sos + 3]
    head = valid[: sos + 2 + length]
    dense = head + b"\xff\x00" * 200_000 + b"\xff\xd9"
    assert inspect_jpeg(dense).ok


def test_el_resultado_no_lleva_bytes() -> None:
    result = inspect_jpeg(b"\xff\xd8\xff\xe1\x00\x08Exif\x00\x00\xff\xd9")
    assert result.reason == "segmento_no_permitido"
    assert "Exif" not in repr(result)
