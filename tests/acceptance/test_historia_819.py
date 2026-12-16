"""Historia #819: la ficha de un indicio SOLAPE dice qué fuente no muestra camino en el tramo.

Fichas con datos sintéticos; CA7 lee los ficheros publicados reales de `site/datos/discrepancias/`
y los compara con las huellas de antes del cambio (`tests/fixtures/historia_819/`)."""

import copy
import dataclasses
import json
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType

import pytest

from parcel_intel.domain import indicio_union_texts as union_texts
from parcel_intel.domain import public_card
from parcel_intel.domain.discrepancy import DiscrepancyKind
from parcel_intel.domain.indicio_package import (
    build_indicio_package,
    indicio_fingerprint,
    indicio_package_problems,
)
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet, reconcile_indicios
from parcel_intel.domain.indicio_union import merge_contrast_sources
from parcel_intel.domain.public_card import (
    BANNED_WORDS,
    KIND_LABEL,
    OMISSION_NOTICE,
    OMITTED_SOURCE_LABEL,
    TEMPLATES,
    VALIDATION,
    WARNING,
    banned_words_in,
    build_card,
    compute_text_hash,
)
from parcel_intel.domain.published_stretches import stretch_label
from tests.acceptance.test_historia_16 import _discrepancy
from tests.fixtures.backoffice_indicios.generar import discrepancias_document
from tests.fixtures.historia_819.huellas import PILOT, load, published_fingerprints
from tests.fixtures.indicios_revision import published_file, reviewables
from tests.union_support import fingerprints, publication, record

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
ETIQUETA = "Cobertura parcial entre fuentes"
FICHA = (
    "Indicio a verificar: {fuente_b} muestra el trazado de {fuente_a} en otra parte de la vía, "
    "pero no en el tramo marcado; conviene comprobarlo sobre el terreno."
)
UNION = (
    "Indicio a verificar: {fuentes_b} muestran el trazado de {fuente_a} en otra parte de la vía, "
    "pero ninguna lo muestra en el tramo marcado; conviene comprobarlo sobre el terreno."
)
APROBACION = "https://github.com/murcialito/paso-comun/issues/819#issuecomment-7783163821"


def test_ca1_ficha_de_solape_con_contraparte_publicable() -> None:
    """CA1. Dado un indicio `SOLAPE` con contraparte publicable, cuando se compone su ficha,
    entonces el texto es el literal aprobado (punto 2) con `{fuente_a}` y `{fuente_b}`
    sustituidos por sus rótulos públicos, y no contiene «coincide en parte»."""
    card = build_card(_discrepancy("SOLAPE", a="via_pecuaria_oficial", b="catastro_vt"))
    a = public_card.SOURCE_POLICY["via_pecuaria_oficial"].public_label
    b = public_card.SOURCE_POLICY["catastro_vt"].public_label
    assert card.text == FICHA.format(fuente_a=a, fuente_b=b)
    assert "coincide en parte" not in card.text


def test_ca2_contraparte_no_publicable(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA2. Dado un `SOLAPE` cuya contraparte no es publicable, cuando se compone la ficha,
    entonces `{fuente_b}` es el rótulo de omisión ya existente y el aviso de omisión se
    mantiene."""
    policy = dict(public_card.SOURCE_POLICY)
    policy["ign_red_transporte"] = dataclasses.replace(
        policy["ign_red_transporte"], redistribution_verified=False, attribution=""
    )
    monkeypatch.setattr(public_card, "SOURCE_POLICY", MappingProxyType(policy))
    card = build_card(_discrepancy("SOLAPE", a="via_pecuaria_oficial", b="ign_red_transporte"))
    a = public_card.SOURCE_POLICY["via_pecuaria_oficial"].public_label
    assert card.text == FICHA.format(fuente_a=a, fuente_b=OMITTED_SOURCE_LABEL)
    assert card.omission_notice == OMISSION_NOTICE


def _united(kind: DiscrepancyKind, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    pub = publication(record("ign_red_transporte", kind=kind), record("catastro_vt", kind=kind))
    result = merge_contrast_sources(pub, fingerprints(pub))
    assert result.warning is None
    return [i.card.text for i in result.publication.content.items]


def test_ca3_solape_unido_con_varias_contrapartes(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA3. Dado un `SOLAPE` unido por fuente de contraste con varias contrapartes, cuando se
    compone la ficha, entonces usa el texto del punto 3 con todas las fuentes y su año; los
    `AUSENTE_EN_FUENTE` unidos siguen con su texto actual."""
    (solape,) = _united("SOLAPE", monkeypatch)
    policy = public_card.SOURCE_POLICY
    assert solape.startswith("Indicio a verificar: ")
    assert " muestran el trazado de " in solape
    assert solape.endswith(
        "en otra parte de la vía, pero ninguna lo muestra en el tramo marcado; conviene "
        "comprobarlo sobre el terreno."
    )
    # Todas las fuentes con su año, unidas con la plantilla de la unión.
    for kind in ("ign_red_transporte", "catastro_vt"):
        assert policy[kind].public_label in solape
    assert union_texts.UNION_SOLAPE_CARD_TEMPLATE == UNION
    direct = union_texts.union_card_text(("A", "1998"), [("B", "2026"), ("C", "2025")], "SOLAPE")
    assert direct == UNION.format(fuente_a="A", fuentes_b="B (2026) ni en C (2025)")
    (ausente,) = _united("AUSENTE_EN_FUENTE", monkeypatch)
    assert "no aparece ni en" in ausente
    assert union_texts.UNION_CARD_TEMPLATE == (
        "Indicio a verificar: según {fuente_a} ({anio_a}), existe un trazado en este "
        "tramo que no aparece ni en {fuentes_b}."
    )


def test_ca4_etiqueta_en_ficha_rotulo_y_metodologia() -> None:
    """CA4. La etiqueta del tipo `SOLAPE` es la aprobada (punto 1) en la ficha, en el rótulo de
    los tramos y en la metodología, y la sección de la metodología usa el texto del punto 4.
    «Solape parcial» no queda en ningún texto público."""
    assert KIND_LABEL["SOLAPE"] == ETIQUETA
    assert build_card(_discrepancy("SOLAPE")).label == ETIQUETA
    assert stretch_label(3200, 3900, "SOLAPE", "Colmenar de Oreja") == (
        f"km 3,2–3,9 · {ETIQUETA} · Colmenar de Oreja"
    )
    html = (ROOT / "site" / "metodologia" / "index.html").read_text(encoding="utf-8")
    assert (
        f"<strong>{ETIQUETA}.</strong> Otra fuente muestra el trazado de la vía en una parte de "
        "su recorrido, pero no en el tramo marcado."
    ) in html
    for path in (ROOT / "site").rglob("*"):
        if path.is_file() and path.suffix in {".html", ".js", ".json", ".geojson", ".md"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert "Solape parcial" not in text, path
            assert "coincide en parte con otro elemento" not in text, path


def test_ca5_el_resto_de_textos_no_cambia() -> None:
    """CA5. Las etiquetas y plantillas de `AUSENTE_EN_FUENTE` y `DESPLAZAMIENTO` y el aviso
    quedan literalmente iguales (se prueba contra los literales actuales)."""
    assert KIND_LABEL["AUSENTE_EN_FUENTE"] == "Trazado en una fuente y no en otra"
    assert KIND_LABEL["DESPLAZAMIENTO"] == "Desplazamiento entre fuentes"
    assert TEMPLATES["AUSENTE_EN_FUENTE"] == (
        "Indicio a verificar: según {fuente_a}, {anio_a} existe un trazado en este "
        "tramo que no aparece en {fuente_b}, {anio_b}."
    )
    assert TEMPLATES["DESPLAZAMIENTO"] == (
        "Indicio a verificar: el trazado de {fuente_a} y el de {fuente_b} difieren "
        "unos {n} m en este tramo."
    )
    assert WARNING == (
        "Esto no es un dictamen ni afirma que haya ninguna irregularidad. Es un indicio "
        "automático, con la confianza indicada, que debe contrastarse con la administración "
        "competente."
    )
    assert TEMPLATES["SOLAPE"] == FICHA
    assert banned_words_in(FICHA) == () and banned_words_in(UNION) == ()
    assert banned_words_in(ETIQUETA) == () and BANNED_WORDS


def test_ca6_marca_de_aprobacion_y_huella(monkeypatch: pytest.MonkeyPatch) -> None:
    """CA6. Los textos nuevos solo se publican con la marca `TextValidation` de la aprobación
    del fundador (fecha, URL del comentario y huella de los textos); con la huella
    desajustada, la publicación se niega como hoy."""
    for mark in (VALIDATION, union_texts.UNION_TEXT_VALIDATION):
        assert mark is not None
        assert mark.validation_url == APROBACION
        assert mark.validated_by_founder.isoformat() == "2026-12-16"
    assert VALIDATION.text_hash == compute_text_hash()
    assert union_texts.union_texts_approved()
    # Con la huella de la unión desajustada, no se une ningún AUSENTE_EN_FUENTE ni SOLAPE.
    assert union_texts.UNION_TEXT_VALIDATION is not None
    monkeypatch.setattr(
        union_texts,
        "UNION_TEXT_VALIDATION",
        dataclasses.replace(union_texts.UNION_TEXT_VALIDATION, text_hash="0" * 64),
    )
    for kind in ("SOLAPE", "AUSENTE_EN_FUENTE"):
        pub = publication(
            record("ign_red_transporte", kind=kind),
            record("catastro_vt", kind=kind),
        )
        result = merge_contrast_sources(pub, fingerprints(pub))
        assert result.warning == union_texts.UNION_TEXTS_NOT_APPROVED
        assert len(result.publication.content.items) == 2


def test_ca7_regeneracion_conserva_ids_huellas_y_geometria() -> None:
    """CA7. Dado cualquier indicio publicado, cuando se regeneran las capas de los municipios
    del piloto, entonces la geometría, los ids de tramo e indicio, `ids_anteriores` y
    `huella_indicio@1` de cada indicio son idénticos a los publicados antes del cambio, y solo
    difieren los textos del `SOLAPE`."""
    antes = load(ROOT / "tests" / "fixtures" / "historia_819" / "huellas_antes.json")
    for municipality in PILOT:
        document = load(ROOT / "site" / "datos" / "discrepancias" / f"{municipality}.geojson")
        assert published_fingerprints(document, municipality) == antes[municipality]
        for feature in document["features"]:  # type: ignore[attr-defined]
            props = feature["properties"]
            assert "Solape parcial" not in json.dumps(props, ensure_ascii=False)
            if props["tipo"] == "SOLAPE":
                assert props["etiqueta"] == ETIQUETA
                assert "coincide en parte" not in props["texto"]
                assert props["texto"].startswith("Indicio a verificar: ")
                assert "en otra parte de la vía" in props["texto"]
                assert ETIQUETA in props["tramo"].get("rotulo", ETIQUETA)


def test_ca8_cambiar_el_texto_no_caduca_decisiones() -> None:
    """CA8. Dado que `huella_indicio@1` no incluye etiqueta, plantilla ni rótulo, cuando cambia
    el texto de un `SOLAPE`, entonces las decisiones de revisión ya importadas (con su
    `huella_sha256`) siguen sin caducar."""
    item = reviewables()[0]
    sha = indicio_fingerprint(item)
    reviews = IndicioReviewSet(
        (
            IndicioReview(
                item.tramo_id,
                item.indicio,
                "approved",
                "revisora",
                datetime(2026, 12, 3, tzinfo=UTC),
                sha,
            ),
        )
    )
    document = copy.deepcopy(discrepancias_document())
    for feature in document["features"]:  # type: ignore[attr-defined]
        props = feature["properties"]
        props["etiqueta"] = ETIQUETA
        props["texto"] = FICHA.format(fuente_a="A", fuente_b="B")
        if "rotulo" in props["tramo"]:
            props["tramo"]["rotulo"] = f"km 0,0–1,0 · {ETIQUETA} · Colmenar de Oreja"
    nuevo = reviewables(document)
    assert [indicio_fingerprint(i) for i in nuevo] == [
        indicio_fingerprint(i) for i in reviewables()
    ]
    state = reconcile_indicios("28043", nuevo, reviews)
    (reviewed,) = (i for i in state.indicios if i.tramo_id == item.tramo_id)
    assert reviewed.status == "approved"
    assert state.orphans == ()


def test_ca9_paquete_valida_con_los_textos_nuevos() -> None:
    """CA9. Los comandos que consumen la ficha o el rótulo (`paquete-indicios`, kit de campo,
    GPX, backoffice) siguen pasando sus validaciones con los textos nuevos; las fixtures y los
    tests que citan «Solape parcial» o «coincide en parte» se actualizan."""
    document = discrepancias_document()
    assert "Solape parcial" not in json.dumps(document, ensure_ascii=False)
    file = published_file(document)
    item = reviewables(document)[0]
    package = build_indicio_package(file, item, {})
    assert indicio_package_problems(package, "paquete") == ()
    for path in (ROOT / "tests" / "fixtures").rglob("*"):
        if path.is_file() and path.suffix in {".json", ".geojson", ".py"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            assert "Solape parcial" not in text, path


def test_ca10_documentacion_y_leccion() -> None:
    """CA10. `docs/comandos.md` y la lección correspondiente reflejan el cambio de texto y que
    no afecta a la huella."""
    comandos = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert ETIQUETA in comandos and "#819" in comandos
    lecciones = (ROOT / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")
    assert "#819" in lecciones and "huella_indicio@1" in lecciones
