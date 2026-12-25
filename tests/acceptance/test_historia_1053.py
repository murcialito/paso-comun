"""Tests de aceptación de la historia #1053: capa de IA con visión enchufable y apagable."""

import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image

from parcel_intel.adapters.ai_settings.json_reader import JsonAiSettingsSource
from parcel_intel.adapters.deepseek.client import CHAT_COMPLETIONS_URL
from parcel_intel.adapters.deepseek.vision import (
    MAX_TOKENS,
    PROMPT_VERSION,
    DeepSeekVisionAdapter,
)
from parcel_intel.adapters.llm_usage.jsonl_log import JsonlLlmUsageLog
from parcel_intel.adapters.llm_usage.response_cache import JsonVisionReviewCache
from parcel_intel.adapters.vision_images.pillow_composer import PillowReviewImageComposer
from parcel_intel.application.guarded_vision_review import GuardedIndicioVisionReviewer
from parcel_intel.domain.ai_settings import AiOff, AiSettings, parse_ai_settings
from parcel_intel.domain.comparison_image import FLIGHTS, IGN_COMPARISON_SOURCE
from parcel_intel.domain.llm_budget import TokenEstimate, TokenPrice
from parcel_intel.domain.rule import LlmUsage
from parcel_intel.domain.vision_review import (
    QUESTIONS,
    VISION_REVIEW_VINTAGES,
    InvalidVisionReviewRequestError,
    VisionAnswer,
    VisionImage,
    VisionReviewerIdentity,
    VisionReviewOutcome,
    VisionReviewRequest,
    request_sha256,
)
from parcel_intel.ports.errors import (
    AiSpendingCapReachedError,
    AiSwitchedOffError,
    InvalidLlmVisionReviewError,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "deepseek" / "vision_ok.json"
NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
ALLOWED = {"tipo": ("camino", "sendero"), "otro": ("ti-abc", "x")}
SETTINGS = {
    "formato": "ajustes_ia@1",
    "activa": True,
    "proveedor": "deepseek",
    "modelo": "deepseek-flash",
    "tope_usd_pasada": 2.0,
    "tope_usd_total": 10.0,
}


def _jpeg(size: tuple[int, int] = (64, 48)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 200, 200)).save(out, format="JPEG")
    return out.getvalue()


def _request(n: int = 2, jpeg: bytes | None = None) -> VisionReviewRequest:
    base = jpeg or _jpeg()
    images = tuple(VisionImage(str(i + 1), "2023", 2023, base + bytes([i])) for i in range(n))
    return VisionReviewRequest(images, (("tipo", "camino"),), ALLOWED)


class FakePoster:
    def __init__(self, response: dict[str, object]) -> None:
        self.response = response
        self.calls: list[dict[str, object]] = []
        self.urls: list[str] = []

    def __call__(
        self, url: str, headers: dict[str, str], json_body: dict[str, object]
    ) -> dict[str, object]:
        self.urls.append(url)
        self.calls.append(json_body)
        return self.response


def _fixture() -> dict[str, object]:
    data: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def _with_content(content: dict[str, object]) -> dict[str, object]:
    response = _fixture()
    response["choices"] = [{"message": {"content": json.dumps(content)}}]
    return response


class FakeInner:
    def __init__(self, cost: float = 0.01, max_cost_tokens: int = 1000) -> None:
        self.calls = 0
        self.cost = cost
        self.max_cost_tokens = max_cost_tokens
        self.fail = False

    def identity(self) -> VisionReviewerIdentity:
        return VisionReviewerIdentity("m", "p@1")

    def estimate(self, request: VisionReviewRequest) -> TokenEstimate:
        return TokenEstimate(self.max_cost_tokens, 0, TokenPrice(1.0, 1.0))

    def review(self, request: VisionReviewRequest) -> VisionReviewOutcome:
        self.calls += 1
        usage = LlmUsage("m", 10, 5, self.cost)
        if self.fail:
            raise InvalidLlmVisionReviewError(usage)
        identity = self.identity()
        return VisionReviewOutcome(
            tuple(VisionAnswer(q.key, q.values[0], "ok") for q in QUESTIONS),
            "no_concluyente",
            "x",
            usage,
            identity,
            request_sha256(identity, request),
            False,
        )


def _guard(
    tmp_path: Path, inner: FakeInner, settings: dict[str, object] | None = SETTINGS
) -> tuple[GuardedIndicioVisionReviewer, Path]:
    path = tmp_path / "ia.json"
    if settings is not None:
        path.write_text(json.dumps(settings), encoding="utf-8")
    guard = GuardedIndicioVisionReviewer(
        inner,
        JsonAiSettingsSource(path),
        JsonlLlmUsageLog(tmp_path / "consumo.jsonl"),
        JsonVisionReviewCache(tmp_path / "respuestas"),
        lambda: NOW,
        "prueba",
    )
    return guard, tmp_path / "consumo.jsonl"


@pytest.mark.parametrize(
    ("settings", "reason"),
    [
        ({**SETTINGS, "activa": False}, "apagada"),
        (None, "sin_fichero"),
        ({**SETTINGS, "extra": 1}, "fichero_invalido"),
        ({**SETTINGS, "tope_usd_total": -1}, "fichero_invalido"),
    ],
)
def test_ca1_ia_apagada_falla_cerrado_sin_llamar_ni_escribir(
    tmp_path: Path, settings: dict[str, object] | None, reason: str
) -> None:
    """CA1. Dado `config/ia.json` con `"activa": false`, o ausente, o con una clave fuera de la
    lista cerrada o un valor inválido, cuando se construye `GuardedIndicioVisionReviewer` y se
    le pide una revisión, entonces lanza `AiSwitchedOffError` (motivo fijo) sin llamar al
    adapter, sin leer `DEEPSEEK_API_KEY` y sin escribir en el registro."""
    inner = FakeInner()
    guard, log = _guard(tmp_path, inner, settings)
    with pytest.raises(AiSwitchedOffError) as error:
        guard.review(_request())
    assert error.value.reason == reason
    assert inner.calls == 0
    assert not log.exists()


def test_ca1_review_propose_sale_con_1_y_ningun_otro_comando_lee_el_fichero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1 (cont.). Con la IA apagada, `review propose` (ADR 0019, comando `author`) sale con 1
    y un mensaje fijo. Ningún otro comando lee `config/ia.json` (test: búsqueda en `src/`)."""
    from parcel_intel.cli import main as cli

    apagado = tmp_path / "ia.json"
    apagado.write_text(json.dumps({**SETTINGS, "activa": False}), encoding="utf-8")
    monkeypatch.setattr(cli, "AI_SETTINGS_PATH", apagado)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    texto = tmp_path / "articulo.txt"
    texto.write_text("texto", encoding="utf-8")
    args = cli._build_parser().parse_args(["author", "--layer", "dph_cauce", "--text", str(texto)])
    assert args.func(args) == 1
    assert cli.AI_OFF_MESSAGE in capsys.readouterr().err

    lectores = {
        str(p.relative_to(ROOT))
        for p in (ROOT / "src").rglob("*.py")
        if re.search(r"JsonAiSettingsSource|(?<![\w/])config/ia\.json", p.read_text("utf-8"))
        and p.name not in {"json_reader.py", "ai_settings.py", "errors.py"}
    }
    assert lectores == {"src/parcel_intel/cli/main.py"}


def test_ca1_el_fichero_versionado_esta_encendido_con_los_topes_aprobados() -> None:
    """CA1 (cont.). El `config/ia.json` versionado es válido, con los topes aprobados por el
    fundador el 2026-12-25 (2 USD por pasada y 10 en total)."""
    raw = json.loads((ROOT / "config" / "ia.json").read_text(encoding="utf-8"))
    settings = parse_ai_settings(raw)
    assert isinstance(settings, AiSettings)
    assert (settings.cap_per_run_usd, settings.cap_total_usd) == (2.0, 10.0)
    assert not isinstance(parse_ai_settings({**raw, "activa": False}), AiSettings)
    assert parse_ai_settings({**raw, "activa": False}) == AiOff("apagada")


def test_ca2_tope_de_gasto_antes_de_llamar_y_registro_sin_contenido(tmp_path: Path) -> None:
    """CA2. Dado un registro de consumo con gasto acumulado y una petición cuya estimación
    máxima haría superar `tope_usd_pasada` o `tope_usd_total`, cuando se pide la revisión,
    entonces no se llama al adapter, se añade `evento: "tope_alcanzado"` con el tope y se lanza
    `AiSpendingCapReachedError`. Por debajo del tope se llama y queda una línea `llamada` con
    uso, modelo, versión de prompt, `request_sha256`, tokens, coste y fecha UTC, y nunca
    imágenes, textos ni respuestas."""
    inner = FakeInner(cost=0.01)
    guard, log = _guard(tmp_path, inner)
    guard.review(_request(n=1))
    assert inner.calls == 1
    linea = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert linea["evento"] == "llamada"
    assert linea["uso"] == "prueba"
    assert linea["modelo"] == "m"
    assert linea["version_prompt"] == "p@1"
    assert re.fullmatch(r"[0-9a-f]{64}", linea["request_sha256"])
    assert (linea["tokens_entrada"], linea["tokens_salida"]) == (10, 5)
    assert linea["coste_usd"] == 0.01
    assert linea["fecha"] == NOW.isoformat()
    assert set(linea) == {
        "evento", "uso", "modelo", "version_prompt", "request_sha256",
        "tokens_entrada", "tokens_salida", "coste_usd", "fecha",
    }  # fmt: skip

    # tope de la pasada: estimación máxima de 3 USD > 2
    caro = FakeInner(max_cost_tokens=3_000_000)
    (tmp_path / "otro").mkdir()
    guard2, log2 = _guard(tmp_path / "otro", caro)
    with pytest.raises(AiSpendingCapReachedError) as error:
        guard2.review(_request())
    assert error.value.cap == "pasada"
    assert caro.calls == 0
    assert json.loads(log2.read_text(encoding="utf-8"))["evento"] == "tope_alcanzado"

    # tope total: gasto acumulado previo en el registro
    previo = tmp_path / "total"
    previo.mkdir()
    inner3 = FakeInner(max_cost_tokens=1_500_000)
    guard3, log3 = _guard(
        previo, inner3, {**SETTINGS, "tope_usd_pasada": 5.0, "tope_usd_total": 3.0}
    )
    log3.write_text(json.dumps({"evento": "llamada", "coste_usd": 2.0}) + "\n", encoding="utf-8")
    with pytest.raises(AiSpendingCapReachedError) as error3:
        guard3.review(_request())
    assert error3.value.cap == "total"
    assert inner3.calls == 0
    ultima = json.loads(log3.read_text(encoding="utf-8").splitlines()[-1])
    assert (ultima["evento"], ultima["tope"]) == ("tope_alcanzado", "total")


def test_ca3_adapter_parsea_la_fixture_y_envia_el_cuerpo_esperado() -> None:
    """CA3. Dado una respuesta grabada (`vision_ok.json`) servida por un `LlmHttpPoster` falso,
    cuando `DeepSeekVisionAdapter.review` la recibe, entonces devuelve un `VisionReviewOutcome`
    con una respuesta por pregunta, la sugerencia y `LlmUsage` a precio de hora punta. El cuerpo
    lleva `model: "deepseek-flash"`, las imágenes como `image_url` con `data:image/jpeg;base64,`,
    `max_tokens` fijo y `temperature: 0`."""
    poster = FakePoster(_fixture())
    adapter = DeepSeekVisionAdapter(http_post=poster, api_key="clave-de-prueba")
    outcome = adapter.review(_request())
    assert [a.key for a in outcome.answers] == [q.key for q in QUESTIONS]
    assert outcome.suggestion == "parece_aprobable"
    assert outcome.usage.model == "deepseek-flash"
    assert outcome.usage.cost_usd == pytest.approx((2500 * 0.30 + 400 * 1.20) / 1_000_000)
    assert outcome.identity.prompt_version == PROMPT_VERSION
    assert poster.urls == [CHAT_COMPLETIONS_URL]
    body = poster.calls[0]
    assert body["model"] == "deepseek-flash"
    assert body["temperature"] == 0
    assert body["max_tokens"] == MAX_TOKENS
    assert body["response_format"] == {"type": "json_object"}
    user = body["messages"][1]["content"]  # type: ignore[index]
    urls = [p["image_url"]["url"] for p in user if p["type"] == "image_url"]
    assert len(urls) == 2
    assert all(u.startswith("data:image/jpeg;base64,") for u in urls)


@pytest.mark.parametrize("defecto", ["extra", "falta", "valor", "larga"])
def test_ca4_respuesta_invalida_lleva_el_uso_y_se_registra(tmp_path: Path, defecto: str) -> None:
    """CA4. Dado una respuesta con una clave de más, una pregunta que falta, un valor fuera de
    su lista o una justificación de más de 300 caracteres, cuando se parsea, entonces se lanza
    `InvalidLlmVisionReviewError`, que lleva el `LlmUsage`, y el envoltorio registra el coste
    igualmente (se pagó)."""
    content = json.loads(_fixture()["choices"][0]["message"]["content"])  # type: ignore[index]
    if defecto == "extra":
        content["respuestas"]["otra"] = {"valor": "si", "justificacion": "x"}
    elif defecto == "falta":
        del content["respuestas"]["se_ve_camino"]
    elif defecto == "valor":
        content["respuestas"]["se_ve_camino"]["valor"] = "quizas"
    else:
        content["respuestas"]["se_ve_camino"]["justificacion"] = "x" * 301
    adapter = DeepSeekVisionAdapter(http_post=FakePoster(_with_content(content)), api_key="k")
    with pytest.raises(InvalidLlmVisionReviewError) as error:
        adapter.review(_request())
    assert error.value.usage.prompt_tokens == 2500
    assert "se_ve_camino" not in str(error.value)

    inner = FakeInner(cost=0.02)
    inner.fail = True
    guard, log = _guard(tmp_path, inner)
    with pytest.raises(InvalidLlmVisionReviewError):
        guard.review(_request())
    linea = json.loads(log.read_text(encoding="utf-8"))
    assert (linea["evento"], linea["coste_usd"]) == ("respuesta_invalida", 0.02)


def test_ca5_misma_peticion_sale_de_la_cache_con_coste_cero(tmp_path: Path) -> None:
    """CA5. Dado dos peticiones con el mismo `request_sha256`, cuando se piden seguidas,
    entonces el poster se llama una sola vez. La segunda sale de la caché con `evento: "cache"`
    y coste 0 en el registro."""
    poster = FakePoster(_fixture())
    inner = DeepSeekVisionAdapter(http_post=poster, api_key="k")
    path = tmp_path / "ia.json"
    path.write_text(json.dumps(SETTINGS), encoding="utf-8")
    guard = GuardedIndicioVisionReviewer(
        inner,
        JsonAiSettingsSource(path),
        JsonlLlmUsageLog(tmp_path / "consumo.jsonl"),
        JsonVisionReviewCache(tmp_path / "ia" / "respuestas"),
        lambda: NOW,
        "prueba",
    )
    primera = guard.review(_request())
    segunda = guard.review(_request())
    assert len(poster.calls) == 1
    assert not primera.from_cache
    assert segunda.from_cache
    assert segunda.usage.cost_usd == 0.0
    assert segunda.answers == primera.answers
    eventos = [
        json.loads(x) for x in (tmp_path / "consumo.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [e["evento"] for e in eventos] == ["llamada", "cache"]
    assert eventos[1]["coste_usd"] == 0.0


def test_ca6_lista_blanca_y_barrera_de_texto() -> None:
    """CA6. Dado un `VisionReviewRequest` con una imagen de un vuelo fuera de
    `VISION_REVIEW_VINTAGES`, un par señal/valor fuera del catálogo, más de 8 imágenes o un
    texto con forma de referencia catastral, de `tramo_id`, de `ti-` o de coordenadas, cuando
    se construye, entonces lanza `InvalidVisionReviewRequestError`. Cada vuelo de la lista
    blanca tiene `source == IGN_COMPARISON_SOURCE` y atribución `CC-BY 4.0`."""
    for vintage in VISION_REVIEW_VINTAGES:
        assert FLIGHTS[vintage].source == IGN_COMPARISON_SOURCE
        assert "CC-BY 4.0" in FLIGHTS[vintage].attribution
    with pytest.raises(InvalidVisionReviewRequestError):
        VisionImage("1", "1975", "CM_1975", _jpeg())
    with pytest.raises(InvalidVisionReviewRequestError):
        VisionReviewRequest(_request().images, (("tipo", "autovia"),), ALLOWED)
    with pytest.raises(InvalidVisionReviewRequestError):
        _request(n=9)
    peligrosos = [
        "28001A00100001",  # forma de referencia catastral (sintética)
        "0123456789abcdef",  # forma de tramo_id
        "ti-1234",
        "40.41234",
        "4456789",
    ]
    for texto in peligrosos:
        permitido = {"otro": (texto,)}
        with pytest.raises(InvalidVisionReviewRequestError) as error:
            VisionReviewRequest(_request().images, (("otro", texto),), permitido)
        assert texto not in str(error.value)


def test_ca7_composer_dibuja_el_trazo_en_rojo_sin_metadatos() -> None:
    """CA7. Dado un JPEG sintético y un trazo en píxeles, cuando
    `PillowReviewImageComposer.compose` lo dibuja, entonces devuelve un JPEG del mismo tamaño,
    sin EXIF ni otros metadatos, con los píxeles del trazo en rojo."""
    origen = Image.new("RGB", (80, 60), (200, 200, 200))
    exif = Image.Exif()
    exif[0x010F] = "marca"
    buffer = io.BytesIO()
    origen.save(buffer, format="JPEG", exif=exif)
    assert Image.open(io.BytesIO(buffer.getvalue())).info.get("exif")

    resultado = PillowReviewImageComposer().compose(
        buffer.getvalue(), [[(5.0, 30.0), (75.0, 30.0)]]
    )
    imagen = Image.open(io.BytesIO(resultado))
    assert imagen.format == "JPEG"
    assert imagen.size == (80, 60)
    assert "exif" not in imagen.info
    assert not imagen.getexif()
    r, g, b = imagen.convert("RGB").getpixel((40, 30))  # type: ignore[misc]
    assert r > 200 and g < 60 and b < 60


@pytest.mark.integration
@pytest.mark.red
@pytest.mark.fuera_de_ci
def test_ca8_contrato_real_de_deepseek_con_imagen() -> None:
    """CA8. [integración, `fuera_de_ci`, local con `DEEPSEEK_API_KEY`] Una llamada real con una
    ventana de PNOA de fixture confirma el contrato: `json_object` con imagen, nombres de
    `usage` y precio y nombre de modelo vigentes. Sin clave, el test se salta."""
    import os

    if not os.environ.get("DEEPSEEK_API_KEY"):
        pytest.skip("sin DEEPSEEK_API_KEY")
    adapter = DeepSeekVisionAdapter()
    outcome = adapter.review(_request(n=1))
    assert outcome.usage.prompt_tokens > 0
