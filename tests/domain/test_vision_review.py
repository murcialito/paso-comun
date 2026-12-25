import pytest

from parcel_intel.domain.vision_review import (
    QUESTIONS,
    VisionAnswer,
    VisionImage,
    VisionReviewerIdentity,
    VisionReviewRequest,
    outgoing_text_problem,
    request_sha256,
)


def _request(jpeg: bytes = b"a") -> VisionReviewRequest:
    return VisionReviewRequest(
        (VisionImage("1", "2023", 2023, jpeg),), (("t", "v"),), {"t": ("v",)}
    )


def test_las_ocho_preguntas_y_sus_valores() -> None:
    assert len(QUESTIONS) == 8
    assert all("no_se_puede_saber" in q.values for q in QUESTIONS)


def test_la_huella_depende_de_la_imagen_y_del_modelo() -> None:
    a = VisionReviewerIdentity("m", "p@1")
    assert request_sha256(a, _request()) == request_sha256(a, _request())
    assert request_sha256(a, _request()) != request_sha256(a, _request(b"b"))
    assert request_sha256(a, _request()) != request_sha256(
        VisionReviewerIdentity("n", "p@1"), _request()
    )


def test_la_barrera_de_texto_deja_pasar_texto_normal() -> None:
    assert outgoing_text_problem("camino sendero 1956-1957 ventana 2") is None


def test_respuesta_fuera_del_catalogo() -> None:
    with pytest.raises(ValueError):
        VisionAnswer("se_ve_camino", "quizas", "x")
    with pytest.raises(ValueError):
        VisionAnswer("se_ve_camino", "si", "")
