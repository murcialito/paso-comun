"""Historia #385: qué garantiza el sha256 de las imágenes de comparación (ADR 0042, enmienda
del 2026-11-29).

CA1 y CA2 son de documento (`REGISTRY.md` y los ADR); la medición real se hizo una vez y su
resultado está en `REGISTRY.md`. CA3 ejercita sin red el contrato por servidor de CA7 de #122
con un doble de `requests.get`. CA4 prueba sin red que una respuesta distinta del servidor no
invalida la caché.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import requests

from parcel_intel.adapters.comparison_files import JsonComparisonManifestReader, read_stretches
from parcel_intel.adapters.comparison_files.image_reader import CachedComparisonImageReader
from parcel_intel.adapters.evidence.png import decode_png, encode_png_rgb
from parcel_intel.cli import main
from parcel_intel.domain.comparison_image import IDEM_COMPARISON_SOURCE, IGN_COMPARISON_SOURCE
from tests.acceptance import test_historia_122 as h122
from tests.adapters.pnoa.helpers import FIXTURES_DIR

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).parents[2]
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
ADR_DIR = ROOT / "docs" / "adr"
CONCLUSIONS = ("solo_codificacion", "remuestreo", "contenido")


def _adr(number: str) -> str:
    (path,) = ADR_DIR.glob(f"{number}-*.md")
    return path.read_text(encoding="utf-8")


def _normalized(text: str) -> str:
    return " ".join(text.split())


def _stability_section() -> str:
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index("**Estabilidad de bytes por servidor (historia #385)**")
    end = text.index("- **Sin fuentes nuevas ni licencias nuevas**", start)
    return text[start:end]


def test_ca1_registry_anota_la_medicion_y_la_conclusion_de_cada_servidor() -> None:
    """CA1. [integración] Dados los dos servidores de la serie (`pnoa-historico` del IGN y
    `visorcartografia2` de la IDEM) y la ventana de CA7 de #122 (`469928,4439888,470152,4440112`,
    448 px), cuando se pide cada franja N veces (N ≥ 10, con 6 s o más entre peticiones; en el
    IGN, además, N ≥ 10 con un parámetro extra distinto por petición para saltar CloudFront y
    llegar al origen), con las cabeceras guardadas (`server`, `etag`, `last-modified`, `age`,
    `via`, `x-cache`, `cache-control`, tamaño), entonces `REGISTRY.md` anota por servidor y capa
    cuántos sha256 distintos salieron, qué cabeceras cambian entre ellos y, **para la IDEM**,
    decodificando los PNG con `adapters/evidence/png.py::decode_png`: dimensiones, número de
    píxeles distintos entre variantes y diferencia absoluta máxima y media por canal. Conclusión
    cerrada, una de tres: `solo_codificacion` (píxeles idénticos), `remuestreo` (diferencias
    pequeñas y dispersas, con sus cotas) o `contenido` (mosaico o fuente distinta). Si algo no se
    reproduce, se anota tal cual con las pruebas hechas."""
    section = _stability_section()
    assert "469928,4439888,470152,4440112" in section and "448 × 448" in section
    assert "12 + 12 al origen" in section and "6,5 s" in section
    for header in ("server", "etag", "last-modified", "age", "via", "x-cache", "cache-control"):
        assert f"`{header}" in section, header
    for layer in (
        "AMS_1956-1957",
        "SIGPAC",
        "PNOA2009",
        "PNOA2017",
        "PNOA2023",
        "orto-1975-ed50",
        "orto-1991-ed50",
    ):
        assert re.search(rf"^  \| [^\n]*{re.escape(layer)}[^\n]*\| \d+", section, re.M), layer
    assert "Cabeceras que cambian" in section and "sha256 distintos" in section
    # IDEM: decodificación, dimensiones, píxeles distintos y diferencia máxima y media.
    assert "decode_png" in section
    assert "0 píxeles distintos de 200.704" in section
    assert "diferencia absoluta máxima 0 y media 0" in section
    # Conclusión cerrada por servidor: el IGN por bytes, la IDEM una de las tres.
    assert "**Conclusión: `bytes_identicos`**" in section
    idem = re.findall(r"\*\*Conclusión: `([a-z_]+)`\*\*", section)
    assert idem == ["bytes_identicos", "solo_codificacion"]
    assert idem[1] in CONCLUSIONS
    assert h122.LIVE_CHECK[IDEM_COMPARISON_SOURCE] == idem[1]


def test_ca2_adr_0042_enmendado_y_0049_0052_remiten() -> None:
    """CA2. Dado el resultado de CA1, cuando se redacta, entonces el ADR 0042 lleva la enmienda
    del 2026-11-29 (borrador en «Diseño») y ya no contiene las frases «La misma URL devuelve los
    mismos bytes» ni «la misma URL da los mismos bytes que se comprobaron»; el ADR 0049 §2 y el
    ADR 0052 llevan la nota que remite a la enmienda; y `REGISTRY.md` matiza la medida de #208
    («idénticos en dos peticiones»). La ficha pública, el `.procedencia.json` y el visor no
    prometen que la imagen en vivo sea idéntica a la comprobada (comprobado hoy por el
    arquitecto: ningún texto lo promete; el test lo vigila). Si algún texto público cambiara, va
    marcado para el fundador en la PR."""
    adr_0042 = _normalized(_adr("0042"))
    assert "La misma URL devuelve los mismos bytes" not in adr_0042
    assert "la misma URL da los mismos bytes que se comprobaron" not in adr_0042
    assert (
        "## Enmienda del 2026-11-29 (historia #385): qué garantiza el sha256 de una imagen"
        in adr_0042
    )
    assert "`solo_codificacion`" in adr_0042
    assert "la URL fija el encuadre comprobado, no los bytes" in adr_0042
    assert "en la IDEM pasa también sin reprocesado" in adr_0042

    adr_0049 = _normalized(_adr("0049"))
    section_2 = adr_0049[adr_0049.index("2. **URL = la comprobada.**") : adr_0049.index("3. **")]
    assert "ADR 0042, enmienda del 2026-11-29" in section_2
    adr_0052 = _normalized(_adr("0052"))
    consequences = adr_0052[adr_0052.index("## Consecuencias") :]
    assert "enmienda del 2026-11-29 del ADR 0042 (#385)" in consequences

    registry = _normalized(REGISTRY.read_text(encoding="utf-8"))
    assert "idénticos en esas dos peticiones; con más peticiones la misma URL da" in registry
    assert "1.488.555 bytes, idénticos en dos peticiones" not in registry

    # Ningún texto público promete identidad de bytes con lo comprobado.
    public_sources = [
        ROOT / "src" / "parcel_intel" / "domain" / "published_comparison.py",
        *sorted((ROOT / "src" / "parcel_intel" / "adapters" / "published_layers").glob("*.py")),
        *sorted((ROOT / "site").glob("*.js")),
        *sorted((ROOT / "site" / "js").glob("*.js")),
    ]
    promise = re.compile(r"mismos bytes|misma imagen que se comprob|idéntica a la comprobada", re.I)
    for path in public_sources:
        assert not promise.search(path.read_text(encoding="utf-8")), path


class _Response:
    def __init__(self, content: bytes, content_type: str) -> None:
        self.content = content
        self.status_code = 200
        self.headers = {"content-type": content_type}


def _image(fuente: str, url: str, content: bytes) -> dict[str, Any]:
    return {
        "franja": "1991",
        "sha256": hashlib.sha256(content).hexdigest(),
        "procedencia": {"fuente": fuente, "url": url},
    }


def _cache_body(cache: Path, url: str, content: bytes) -> None:
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    (cache / key[:2]).mkdir(parents=True, exist_ok=True)
    (cache / key[:2] / f"{key}.body").write_bytes(content)


def _serve(monkeypatch: pytest.MonkeyPatch, content: bytes, content_type: str) -> None:
    monkeypatch.setattr(requests, "get", lambda *_a, **_k: _Response(content, content_type))


def test_ca3_contrato_de_verificacion_en_vivo_por_servidor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3. Dado el contrato por servidor de la enmienda, cuando se actualiza CA7 de
    `test_historia_122.py`, entonces el test, para cada imagen del manifiesto, comprueba 200, el
    tipo y la firma de su servidor (`image/jpeg` y `FF D8 FF` en el IGN; `image/png` y la firma
    PNG en la IDEM) y además: en `pnoa-historico`, el mismo sha256 que el manifiesto (si cambia,
    el mensaje dice «el IGN devuelve otros bytes para la franja <f>: posible reprocesado de la
    capa (ADR 0042, enmienda de #385)»); en la IDEM, decodifica la respuesta y el cuerpo de la
    caché y exige la misma forma y lo que diga CA1 (`solo_codificacion`: píxeles idénticos;
    `remuestreo`: diferencia máxima y media por debajo de las cotas anotadas en `REGISTRY.md`;
    `contenido`: misma forma y no en blanco según `is_blank`, y el mensaje lo declara). Nunca
    compara el sha256 de la IDEM con la red."""
    assert set(h122.LIVE_CHECK) == {IGN_COMPARISON_SOURCE, IDEM_COMPARISON_SOURCE}
    assert h122.LIVE_CHECK[IGN_COMPARISON_SOURCE] == "bytes_identicos"
    cache = tmp_path / "raw"

    # IGN: mismos bytes pasan; otros bytes fallan con el mensaje del criterio.
    jpeg = (FIXTURES_DIR / "window_224_pnoa2023.jpg").read_bytes()
    ign = _image(IGN_COMPARISON_SOURCE, "https://www.ign.es/wms/pnoa-historico?x=1", jpeg)
    _serve(monkeypatch, jpeg, "image/jpeg")
    h122._check_live_image(ign, cache)
    _serve(monkeypatch, jpeg + b"\x00", "image/jpeg")
    with pytest.raises(AssertionError) as error:
        h122._check_live_image(ign, cache)
    assert (
        "el IGN devuelve otros bytes para la franja 1991: posible reprocesado de la capa "
        "(ADR 0042, enmienda de #385)"
    ) in str(error.value)
    _serve(monkeypatch, b"<ServiceException/>", "image/jpeg")
    with pytest.raises(AssertionError, match="firma"):
        h122._check_live_image(ign, cache)

    # IDEM: otra codificación de los mismos píxeles pasa (el sha256 no se compara).
    png = h122.IDEM_FIXTURE.read_bytes()
    url = "https://idem.comunidad.madrid/srvimagenes2/ogc/wms/visorcartografia2?x=1"
    _cache_body(cache, url, png)
    idem = _image(IDEM_COMPARISON_SOURCE, url, png)
    recoded = encode_png_rgb(decode_png(png))
    assert recoded != png
    _serve(monkeypatch, recoded, "image/png")
    h122._check_live_image(idem, cache)
    # Un píxel distinto falla y el mensaje lo dice.
    pixels = decode_png(png).copy()
    pixels[0, 0, 0] ^= 1
    _serve(monkeypatch, encode_png_rgb(pixels), "image/png")
    with pytest.raises(AssertionError, match="la IDEM devuelve otros píxeles para la franja 1991"):
        h122._check_live_image(idem, cache)
    # Un JPEG donde se espera PNG falla por tipo o firma.
    _serve(monkeypatch, jpeg, "image/jpeg")
    with pytest.raises(AssertionError):
        h122._check_live_image(idem, cache)

    # Una fuente sin contrato hace fallar el test antes de pedir nada.
    def _no_network(*_a: object, **_k: object) -> _Response:
        raise AssertionError("no debe pedir nada")

    monkeypatch.setattr(requests, "get", _no_network)
    with pytest.raises(AssertionError, match="fuente sin contrato de verificación en vivo"):
        h122._check_live_image(_image("otro-servidor", url, png), cache)

    # El código de CA7 nunca compara el sha256 de la IDEM con la red.
    source = Path(h122.__file__).read_text(encoding="utf-8")
    body = source[source.index("def _check_live_image") :]
    idem_branch = body[body.index("# IDEM:") :]
    assert "sha256" not in idem_branch.split("\n", 1)[1]


class _ChangedServer:
    """Doble HTTP que cuenta las peticiones y devolvería otros bytes (los de otra fixture)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        self.calls.append((url, dict(params)))
        if params["format"] == "image/png":
            return encode_png_rgb(decode_png(h122.IDEM_FIXTURE.read_bytes()))
        return (FIXTURES_DIR / "window_224_ams.jpg").read_bytes()


def test_ca4_una_respuesta_distinta_no_invalida_la_cache(tmp_path: Path) -> None:
    """CA4. Dado un manifiesto y su caché cruda, cuando el servidor da después otros bytes para la
    misma URL, entonces nada se invalida solo: (a) volver a ejecutar `imagenes-comparacion` con
    red sobre la misma caché no hace ninguna petición nueva por esa URL y deja el mismo sha256 en
    el manifiesto; (b) `CachedComparisonImageReader.get_bytes` devuelve los bytes de la caché.
    Test sin red, con un doble HTTP que contaría las peticiones y devolvería otros bytes."""
    tramos = h122._write_stretches(
        tmp_path / "t.geojson", [h122._feature("a" * 16, h122.X0, h122.Y0, 80)]
    )
    cache = tmp_path / "raw"
    h122._populate(cache, tmp_path / "primero", tramos)
    first = (tmp_path / "primero" / f"{h122.INE}.json").read_bytes()

    changed = _ChangedServer()
    use_case = main.build_comparison_use_case(
        cache,
        tmp_path / "segundo",
        offline=False,
        http_get=changed,
        today=lambda: date(2026, 11, 30),
        sleep=lambda _s: None,
    )
    use_case.execute(h122.INE, read_stretches(tramos, h122.INE))
    # (a) ninguna petición nueva y el mismo manifiesto (mismos sha256).
    assert changed.calls == []
    assert (tmp_path / "segundo" / f"{h122.INE}.json").read_bytes() == first
    shas = [
        imagen["sha256"]
        for ventana in json.loads(first)["tramos"][0]["ventanas"]
        for imagen in ventana["imagenes"]
    ]
    assert len(shas) == 7

    # (b) el lector devuelve los bytes de la caché (JPEG del IGN), no los del servidor.
    manifest = JsonComparisonManifestReader(tmp_path / "segundo").get_manifest(h122.INE)
    assert manifest is not None
    reader = CachedComparisonImageReader(cache)
    jpegs = [
        image
        for window in manifest.stretches[0].windows
        for image in window.images
        if image.provenance.source == IGN_COMPARISON_SOURCE
    ]
    assert jpegs
    served = (FIXTURES_DIR / "window_224_ams.jpg").read_bytes()
    for image in jpegs:
        content = reader.get_bytes(image)
        assert hashlib.sha256(content).hexdigest() == image.sha256
        if image.vintage != "AMS_1956-1957":
            assert content != served
    assert changed.calls == []


def test_ca5_un_test_por_criterio_y_leccion() -> None:
    """CA5. Dado el cambio, entonces `ruff`, `mypy`, `lint-imports` y `pytest` siguen en verde,
    con un test de aceptación por criterio en `tests/acceptance/test_historia_385.py` (CA1 y CA2
    como documento: CA1 comprueba que la sección de `REGISTRY.md` existe con la conclusión cerrada
    de cada servidor; CA2, que las frases antiguas ya no están en el ADR 0042 —comparando con
    espacios normalizados, porque la segunda frase está partida en dos líneas— y que 0049 y 0052
    remiten a la enmienda)."""
    names = {name for name in globals() if name.startswith("test_ca")}
    for k in range(1, 6):
        assert any(name.startswith(f"test_ca{k}_") for name in names), k
    lessons = (ROOT / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")
    assert "Historia #385" in lessons
