import hashlib
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.deepseek.adapter import MissingDeepSeekApiKeyError
from parcel_intel.adapters.deepseek.vision import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    DeepSeekVisionAdapter,
    _questions_text,
)
from parcel_intel.domain.vision_review import (
    VisionImage,
    VisionReviewRequest,
    outgoing_text_problem,
)

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "deepseek" / "vision_ok.json"


def test_cambiar_el_prompt_o_las_preguntas_obliga_a_subir_la_version() -> None:
    huella = hashlib.sha256((SYSTEM_PROMPT + "\n" + _questions_text()).encode()).hexdigest()
    assert PROMPT_VERSION == "prompt_revision_ia@1"
    assert huella == "d76a40d96500c12e9d0a722af384d4b4cc4c0b71a65d333f7d3d7d41321aaecb"


def test_el_prompt_y_las_preguntas_pasan_la_barrera_de_texto() -> None:
    assert outgoing_text_problem(SYSTEM_PROMPT) is None
    assert outgoing_text_problem(_questions_text()) is None


def test_solo_sale_la_lista_blanca() -> None:
    """El cuerpo enviado no lleva nada fuera de: prompt, señales, preguntas, rótulos de
    ventana e imágenes."""
    enviados: list[dict[str, object]] = []

    def poster(
        url: str, headers: dict[str, str], json_body: dict[str, object]
    ) -> dict[str, object]:
        enviados.append(json_body)
        data: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
        return data

    request = VisionReviewRequest(
        (VisionImage("1", "1956-1957", "AMS_1956-1957", b"jpeg"),),
        (("tipo", "camino"),),
        {"tipo": ("camino",)},
    )
    DeepSeekVisionAdapter(http_post=poster, api_key="k").review(request)
    texto = json.dumps(enviados[0], ensure_ascii=False)
    assert set(enviados[0]) == {
        "model", "messages", "response_format", "temperature", "max_tokens"
    }  # fmt: skip
    assert "Ventana 1, vuelo 1956-1957" in texto
    assert "tipo: camino" in texto


def test_sin_clave_falla_antes_de_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(MissingDeepSeekApiKeyError):
        DeepSeekVisionAdapter()
