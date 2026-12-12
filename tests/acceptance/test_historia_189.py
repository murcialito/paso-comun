"""Historia #189: bloque «Normativa aplicable» con texto fijo aprobado.

Un test por criterio. Fixtures sintéticas (`BOE-A-9999-…`, «Texto sintético de prueba…»).
"""

import ast
import hashlib
import inspect
import random
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain import applicable_regulation as module
from parcel_intel.domain.applicable_regulation import (
    ACCUSATORY_WORDS,
    APPLICABLE_REGULATION_TEXT,
    APPLICABLE_REGULATION_VALIDATION,
    InvalidApplicableRegulationError,
    build_applicable_regulation,
    render_applicable_regulation,
)
from parcel_intel.domain.normative_citation import (
    BOE_INFORMATIVE_NOTICE,
    BOE_REUSE_LICENSE,
    BOE_SOURCE_NOTICE,
    NormativeCatalog,
    NormativeCitation,
    build_catalog,
    text_fingerprint,
)
from parcel_intel.domain.public_card import BANNED_WORDS, banned_words_in
from parcel_intel.domain.trail import SourceKind

pytestmark = pytest.mark.acceptance

FOUNDER_URL = "https://github.com/murcialito/paso-comun/issues/189#issuecomment-7246137418"
LITERAL_CON_VETADA = "La persona titular conserva el paso."


def _citation(cid: str, kinds: tuple[Any, ...], text: str | None = None) -> NormativeCitation:
    body = text or f"Texto sintético de prueba ({cid})."
    return NormativeCitation(
        citation_id=cid,
        norm_title="Ley sintética 9/2090",
        identifier="BOE-A-9999-1",
        article=f"Artículo {cid[-2:]}",
        norm_date=date(2090, 3, 23),
        last_updated=date(2095, 12, 23),
        text=body,
        url="https://www.boe.es/buscar/act.php?id=BOE-A-9999-1#a1",
        retrieved_at=date(2099, 1, 1),
        license=BOE_REUSE_LICENSE,
        catalog_version=1,
        text_sha256=text_fingerprint(body),
        source_kinds=kinds,
    )


def _catalog() -> NormativeCatalog:
    return build_catalog(
        1,
        [
            _citation("sintetica-01", ("via_pecuaria_oficial",), LITERAL_CON_VETADA),
            _citation("sintetica-02", ("catastro_vt", "via_pecuaria_oficial")),
            _citation("sintetica-10", ("catastro_vt",)),
            _citation("sintetica-20", ("ign_red_transporte",)),
        ],
    )


def test_ca1_huella_del_texto_fijo_validada_por_el_fundador() -> None:
    """Dado el texto fijo cuando se calcula su huella sha256 entonces coincide con `text_hash`
    de una constante de validación que registra la fecha (2026-11-28) y la URL del comentario
    de aprobación del fundador; si el texto cambia sin actualizarla, el test falla."""
    digest = hashlib.sha256(APPLICABLE_REGULATION_TEXT.encode("utf-8")).hexdigest()
    assert digest == APPLICABLE_REGULATION_VALIDATION.text_hash
    assert APPLICABLE_REGULATION_VALIDATION.validated_by_founder == date(2026, 11, 28)
    assert APPLICABLE_REGULATION_VALIDATION.validation_url == FOUNDER_URL
    assert APPLICABLE_REGULATION_TEXT == (
        "Normas que regulan este tipo de bien. "
        "Su aplicación a este tramo corresponde a la administración."
    )


def test_ca2_solo_las_citas_del_tipo_ordenadas_y_con_atribucion() -> None:
    """Dado un catálogo con citas asociadas a `via_pecuaria_oficial` y a otro tipo cuando se
    pide el bloque para `{via_pecuaria_oficial}` entonces devuelve el texto fijo y solo las
    citas de ese tipo, ordenadas por `citation_id`, cada una con norma, artículo, texto
    literal, URL oficial, fecha de consulta y su atribución completa."""
    block = build_applicable_regulation(_catalog(), {"via_pecuaria_oficial"})
    assert block is not None
    assert block.fixed_text == APPLICABLE_REGULATION_TEXT
    assert [c.citation_id for c in block.citations] == ["sintetica-01", "sintetica-02"]
    first = block.citations[0]
    assert first.norm_title == "Ley sintética 9/2090"
    assert first.article == "Artículo 01"
    assert first.text == LITERAL_CON_VETADA
    assert first.url.startswith("https://www.boe.es/buscar/act.php?id=BOE-A-9999-1")
    assert first.retrieved_at == date(2099, 1, 1)
    assert first.attribution.source_notice == BOE_SOURCE_NOTICE
    assert first.attribution.last_updated == date(2095, 12, 23)
    assert first.attribution.informative_notice == BOE_INFORMATIVE_NOTICE


def test_ca3_varias_fuentes_sin_repetir_y_orden_determinista() -> None:
    """Dado un indicio con varias fuentes (N ≥ 2) que comparten una cita cuando se pide el
    bloque entonces la cita sale una sola vez y el orden es determinista, independiente del
    orden de entrada."""
    kinds: list[SourceKind] = ["via_pecuaria_oficial", "catastro_vt", "ign_red_transporte"]
    expected = build_applicable_regulation(_catalog(), kinds)
    assert expected is not None
    ids = [c.citation_id for c in expected.citations]
    assert ids == ["sintetica-01", "sintetica-02", "sintetica-10", "sintetica-20"]
    rng = random.Random(189)
    for _ in range(10):
        shuffled = kinds * 2
        rng.shuffle(shuffled)
        assert build_applicable_regulation(_catalog(), shuffled) == expected


def test_ca4_sin_citas_no_hay_bloque() -> None:
    """Dado un tipo de fuente sin citas, o un catálogo vacío (el real hoy), cuando se pide el
    bloque entonces devuelve «sin bloque» (`None`); nunca un bloque con solo el texto fijo ni
    un fallo."""
    assert build_applicable_regulation(_catalog(), {"mtn50_historico"}) is None
    assert build_applicable_regulation(_catalog(), []) is None
    assert build_applicable_regulation(build_catalog(1, []), {"via_pecuaria_oficial"}) is None


def test_ca5_texto_propio_sin_palabras_vetadas_pero_literal_si() -> None:
    """Dado cualquier bloque generado cuando se comprueba el texto público (texto fijo, norma,
    artículo, atribución, nota) entonces no contiene ninguna palabra de `BANNED_WORDS` ni
    «incumple», «infringe», «vulnera», «contraviene»; las palabras vetadas dentro del literal
    citado se admiten."""
    block = build_applicable_regulation(_catalog(), {"via_pecuaria_oficial"})
    assert block is not None
    own = [block.fixed_text]
    for cited in block.citations:
        a = cited.attribution
        own += [cited.norm_title, cited.article, a.source_notice, a.informative_notice]
    for piece in own:
        assert banned_words_in(piece) == ()
        assert not any(word in piece.lower() for word in ACCUSATORY_WORDS)
    assert "titular" in BANNED_WORDS
    assert banned_words_in(block.citations[0].text) == ("titular",)


def test_ca6_serializacion_sin_lugares_y_determinista() -> None:
    """Dado el bloque cuando se serializa a texto o a campos para el dossier entonces no
    incluye finca, tramo, municipio, referencia catastral ni nombre de persona, y el
    resultado es idéntico byte a byte entre ejecuciones."""
    block = build_applicable_regulation(_catalog(), {"via_pecuaria_oficial"})
    other = build_applicable_regulation(_catalog(), ["via_pecuaria_oficial"])
    assert block is not None and other is not None
    first = render_applicable_regulation(block)
    assert first.encode("utf-8") == render_applicable_regulation(other).encode("utf-8")
    assert first.startswith(APPLICABLE_REGULATION_TEXT)
    assert "Ley sintética 9/2090" in first
    assert "2099-01-01" in first
    fields = {f for cited in block.citations for f in vars(cited)}
    assert fields == {
        "citation_id",
        "norm_title",
        "article",
        "text",
        "url",
        "retrieved_at",
        "attribution",
    }
    assert set(vars(block)) == {"fixed_text", "citations"}
    assert "municipio" not in first.lower()
    assert "finca" not in first.lower()


@pytest.mark.parametrize("bad", ["valor-secreto-rechazado", 42, None, ""])
def test_ca7_valor_que_no_es_source_kind_falla_sin_repetirlo(bad: Any) -> None:
    """Dado un valor que no es un `SourceKind` cuando se pide el bloque entonces falla con un
    error claro que no repite el valor."""
    with pytest.raises(InvalidApplicableRegulationError) as info:
        build_applicable_regulation(_catalog(), [bad])
    message = str(info.value)
    assert "tipo de fuente" in message
    assert "valor-secreto-rechazado" not in message
    with pytest.raises(InvalidApplicableRegulationError):
        build_applicable_regulation(_catalog(), "via_pecuaria_oficial")  # type: ignore[arg-type]


def test_ca8_vive_en_domain_solo_con_stdlib_y_domain() -> None:
    """Dado el módulo cuando se ejecuta `lint-imports` entonces el bloque vive en `domain/`
    (solo stdlib y `domain`), sin LLM, sin red ni lectura de ficheros; no hay comando nuevo."""
    path = Path(inspect.getfile(module))
    assert path.parent.name == "domain"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
            if node.module.startswith("parcel_intel"):
                assert node.module.startswith("parcel_intel.domain")
    assert roots <= {"hashlib", "collections", "dataclasses", "datetime", "typing", "parcel_intel"}
