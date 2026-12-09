"""Historia #735: `publicar-discrepancias` publica la marca de revisión y de campo de cada tramo
(contrato de #515, ADR 0129).

Los casos de uso corren con los dobles de `tests/application/test_publish_discrepancies.py`
(informe sintético de cuatro tramos) y el sink REAL sobre `tmp_path`: lo que se comprueba es el
fichero y el `.procedencia.json` que se escribirían. La marca de los textos se simula (lección
de #567): el fundador la da en la PR. La CLI se ejercita con ese mismo caso de uso inyectado.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import contextlib
import io
import json
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers import GeoJsonPublishedDiscrepancySink
from parcel_intel.cli import main
from parcel_intel.domain import indicio_public_review_texts as review_texts
from parcel_intel.domain.candidate_review import ReviewerRoster
from parcel_intel.domain.field_check import FieldCheckSet
from parcel_intel.domain.field_check_texts import FIELD_CHECK_TEXT_VALIDATION
from parcel_intel.domain.indicio_images import INDICIO_IMAGES_WARNING
from parcel_intel.domain.indicio_package import (
    REVIEW_OUTPUT_KEYS,
    build_indicio_package,
    indicio_fingerprint,
    indicio_package_problems,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES
from parcel_intel.domain.public_card import BANNED_WORDS, TextValidation, banned_words_in
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE
from parcel_intel.ports.errors import FieldCheckFileError, IndicioReviewFileError
from tests.application.test_publish_discrepancies import (  # noqa: F401  (fixtures y dobles)
    ID_B,
    ID_C,
    _approve,
    _checked,
    _Checks,
    _pair,
    _record,
    _Reviews,
    _Setup,
    approved_texts,
)
from tests.site.nodo import run_node_tests

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
INE = "28043"
REPO = "https://example.invalid/repo"
ID_D = "00000000000000d4"
PAIRS = [
    _pair(
        INE,
        _record(),
        _record(ID_B, offset=300.0),
        _record(ID_C, offset=600.0),
        _record(ID_D, offset=900.0),
    )
]
ALIAS_A, ALIAS_B = "revisora-uno", "revisora-dos"
SECRET_NOTE = "NOTA-DE-MOTIVO-QUE-NO-DEBE-SALIR"


class _Out:
    """Lo que escribe la publicación de un municipio, leído del disco."""

    def __init__(self, directory: Path, result: Any, setup: _Setup) -> None:
        self.directory = directory
        self.result = result
        self.setup = setup
        layer = directory / "discrepancias" / f"{INE}.geojson"
        self.text = layer.read_text(encoding="utf-8") if layer.is_file() else ""
        sidecar = directory / "discrepancias" / f"{INE}.geojson.procedencia.json"
        self.sidecar_text = sidecar.read_text(encoding="utf-8") if sidecar.is_file() else ""

    @property
    def features(self) -> list[dict[str, Any]]:
        features: list[dict[str, Any]] = json.loads(self.text)["features"]
        return features

    @property
    def sidecar(self) -> dict[str, Any]:
        document: dict[str, Any] = json.loads(self.sidecar_text)
        return document

    def by_id(self) -> dict[str, dict[str, Any]]:
        return {f["id"]: f for f in self.features}


def _publish(
    tmp_path: Path,
    name: str,
    reviews: Any = None,
    checks: Any = None,
) -> _Out:
    directory = tmp_path / name
    sink = GeoJsonPublishedDiscrepancySink(directory, REPO)
    setup = _Setup(PAIRS, reviews=reviews, field_checks=checks, sink=sink)
    result = setup.use_case.execute([INE])
    return _Out(directory, result, setup)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Publicación sin revisiones ni comprobaciones y sus tramos (id, indicio y huella)."""
    tmp = tmp_path_factory.mktemp("h735")
    out = _publish(tmp, "base")
    assert out.result.failures == ()
    file = PublishedIndicioFileReader(out.directory).read(INE)
    assert file is not None
    items = reviewable_indicios(file)
    assert len(items) == 4
    return {"out": out, "items": items, "ids": [i.tramo_id for i in items], "tmp": tmp}


@pytest.fixture
def texts_ok(monkeypatch: pytest.MonkeyPatch) -> TextValidation:
    validation = TextValidation(
        date(2026, 12, 9),
        "https://example.invalid/sintetico",
        review_texts.compute_indicio_public_review_text_hash(),
    )
    monkeypatch.setattr(review_texts, "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION", validation)
    return validation


def _reject(item: Any, sha: str | None, reviewer: str = ALIAS_A) -> IndicioReview:
    return replace(
        _approve(item, sha=sha or "0" * 64, reviewer=reviewer),
        status="rejected",
        indicio_sha256=sha,
        review_note=SECRET_NOTE,
    )


# --- CA1 ---------------------------------------------------------------------------------


def test_ca1_aprobado_vigente_lleva_revision_revisado(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA1. Dado un tramo con revisión resuelta `aprobado` y huella vigente cuando se publica entonces su feature lleva `revision = {"estado": "revisado", "texto": REVIEWED_MARK_TEXT}`, y `confianza` y `convergencia` no cambian."""
    first = base["items"][0]
    out = _publish(tmp_path, "m", reviews=_Reviews(IndicioReviewSet((_approve(first),))))
    assert out.result.failures == ()
    marked = out.by_id()[first.tramo_id]
    assert marked["properties"]["revision"] == {
        "estado": "revisado",
        "texto": review_texts.REVIEWED_MARK_TEXT,
    }
    before = base["out"].by_id()
    for tramo_id, feature in out.by_id().items():
        for key in ("confianza", "convergencia"):
            assert feature["properties"][key] == before[tramo_id]["properties"][key]


# --- CA2 ---------------------------------------------------------------------------------


def test_ca2_sin_revision_resuelta_la_feature_es_la_de_hoy(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA2. Dado un tramo sin revisión resuelta (sin revisiones, un voto con doble revisión obligatoria, en disputa, aprobación caducada) cuando se publica entonces su feature no lleva la clave `revision` y es byte a byte la de hoy."""
    a, b, c, d = base["items"]
    roster = ReviewerRoster((ALIAS_A, ALIAS_B))
    reviews = IndicioReviewSet(
        (
            _approve(b, reviewer=ALIAS_A),  # un voto con doble revisión obligatoria
            _approve(c, reviewer=ALIAS_A),  # en disputa
            _reject(c, indicio_sha_of(c), reviewer=ALIAS_B),
            _approve(d, sha="9" * 64, reviewer=ALIAS_A),  # caducada
            _approve(d, sha="9" * 64, reviewer=ALIAS_B),
        ),
        roster,
    )
    out = _publish(tmp_path, "m", reviews=_Reviews(reviews))
    assert out.result.failures == ()
    before = base["out"].by_id()
    for tramo_id in (a.tramo_id, b.tramo_id, c.tramo_id, d.tramo_id):
        feature = out.by_id()[tramo_id]
        assert "revision" not in feature["properties"]
        assert json.dumps(feature, sort_keys=True) == json.dumps(before[tramo_id], sort_keys=True)


def indicio_sha_of(item: Any) -> str:
    sha: str = indicio_fingerprint(item)
    return sha


# --- CA3 ---------------------------------------------------------------------------------


def test_ca3_rechazado_sigue_publicado_como_sin_confirmar_sin_motivo(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA3. Dado un tramo resuelto `rechazado` y todas las decisiones que lo fijan con huella igual a la actual cuando se publica entonces sigue publicado, con `revision = {"estado": "sin_confirmar", "texto": UNCONFIRMED_MARK_TEXT}`; ni el motivo, ni la nota, ni el revisor, ni la modalidad salen al fichero. Un rechazo con alguna decisión sin huella o con huella distinta no da marca (CA2)."""
    a, b, c, _ = base["items"]
    reviews = IndicioReviewSet(
        (
            _reject(a, indicio_sha_of(a)),
            _reject(b, None),  # sin huella: no da marca
            _reject(c, "7" * 64),  # sobre otra versión: no da marca
        )
    )
    out = _publish(tmp_path, "m", reviews=_Reviews(reviews))
    by_id = out.by_id()
    assert by_id[a.tramo_id]["properties"]["revision"] == {
        "estado": "sin_confirmar",
        "texto": review_texts.UNCONFIRMED_MARK_TEXT,
    }
    assert "revision" not in by_id[b.tramo_id]["properties"]
    assert "revision" not in by_id[c.tramo_id]["properties"]
    assert len(by_id) == 4  # nunca se oculta
    for secret in (SECRET_NOTE, ALIAS_A, "simple", "doble", "desempate"):
        assert secret not in out.text and secret not in out.sidecar_text


# --- CA4 ---------------------------------------------------------------------------------


def test_ca4_marca_de_campo_solo_vigente_y_comprobado(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA4. Dado un tramo con una comprobación vigente `comprobado_en_campo` cuando se publica entonces lleva `campo = {"valor": "comprobado_en_campo", "mes": "AAAA-MM", "texto": "Comprobado sobre el terreno, <mes> de <año>"}` (`public_field_mark`, ADR 0123 §8), sin día, notas, fotos ni alias. `no_comprobable`, caducadas y huérfanas no dan marca. En un tramo `sin_confirmar` la marca de campo solo sale si `FIELD_MARK_ON_UNCONFIRMED` es `True` (por defecto `False`)."""
    a, b, c, d = base["items"]
    assert FIELD_CHECK_TEXT_VALIDATION is not None
    assert review_texts.FIELD_MARK_ON_UNCONFIRMED is False
    checks = FieldCheckSet(
        (
            _checked(a),
            _checked(b, result="no_comprobable"),
            _checked(c, sha="5" * 64),  # caducada
            _checked(d),  # tramo sin confirmar: no sale
        )
    )
    reviews = IndicioReviewSet((_reject(d, indicio_sha_of(d)),))
    out = _publish(tmp_path, "m", reviews=_Reviews(reviews), checks=_Checks(checks))
    by_id = out.by_id()
    assert by_id[a.tramo_id]["properties"]["campo"] == {
        "valor": "comprobado_en_campo",
        "mes": "2026-12",
        "texto": "Comprobado sobre el terreno, diciembre de 2026",
    }
    for other in (b, c, d):
        assert "campo" not in by_id[other.tramo_id]["properties"]
    assert "campista-uno" not in out.text and "0123456789abcdef" not in out.text
    # Con la constante a True (y su huella recalculada) sale también junto a «sin confirmar».
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(review_texts, "FIELD_MARK_ON_UNCONFIRMED", True)
        patch.setattr(
            review_texts,
            "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION",
            TextValidation(
                date(2026, 12, 9),
                "https://example.invalid/sintetico",
                review_texts.compute_indicio_public_review_text_hash(),
            ),
        )
        flagged = _publish(tmp_path, "flag", reviews=_Reviews(reviews), checks=_Checks(checks))
    assert "campo" in flagged.by_id()[d.tramo_id]["properties"]


# --- CA5 ---------------------------------------------------------------------------------


def test_ca5_la_huella_la_confianza_y_los_textos_no_cambian(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA5. Dado cualquier estado cuando se publica entonces `indicio_fingerprint` de cada feature es igual con y sin los bloques `revision` y `campo` y con el aviso de imágenes de revisado; `confianza` y `convergencia` son idénticas; ningún texto nuevo contiene palabras vetadas, forma de referencia catastral ni nombres."""
    a, b, *_ = base["items"]
    reviews = IndicioReviewSet((_approve(a), _reject(b, indicio_sha_of(b))))
    out = _publish(
        tmp_path, "m", reviews=_Reviews(reviews), checks=_Checks(FieldCheckSet((_checked(a),)))
    )
    file = PublishedIndicioFileReader(out.directory).read(INE)
    assert file is not None
    marked_items = reviewable_indicios(file)
    assert [indicio_fingerprint(i) for i in marked_items] == [
        indicio_fingerprint(i) for i in base["items"]
    ]
    assert any("revision" in i.feature.properties for i in marked_items)
    new_texts = (
        review_texts.REVIEWED_MARK_TEXT,
        review_texts.UNCONFIRMED_MARK_TEXT,
        review_texts.INDICIO_IMAGES_WARNING_REVIEWED,
    )
    for text in new_texts:
        assert banned_words_in(text) == ()
        assert CADASTRAL_REFERENCE_RE.search(text) is None
    assert banned_words_in(out.sidecar_text) == ()
    assert len(BANNED_WORDS) > 0


# --- CA6 ---------------------------------------------------------------------------------


def test_ca6_sin_marca_de_los_textos_falla_con_1_sin_escribir_y_sin_marcas_no_la_mira(
    base: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA6. Dado un municipio con al menos una marca de revisión que dar y `INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION` sin la huella vigente cuando se ejecuta `publicar-discrepancias` entonces falla con 1 sin escribir nada (todo o nada), con el motivo fijo de los textos sin aprobar. Sin marcas que dar no mira la marca (patrón de `public_field_mark`). Lo mismo con la marca de campo y `FIELD_CHECK_TEXT_VALIDATION`."""
    a = base["items"][0]
    monkeypatch.setattr(review_texts, "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION", None)
    directory = tmp_path / "site"
    setup = _Setup(
        PAIRS,
        reviews=_Reviews(IndicioReviewSet((_approve(a),))),
        sink=GeoJsonPublishedDiscrepancySink(directory, REPO),
    )
    code, _, err = _run_cli(monkeypatch, capsys, setup, directory)
    assert code == 1
    assert review_texts.INDICIO_PUBLIC_REVIEW_TEXTS_NOT_APPROVED in err
    assert not directory.exists() or list(directory.rglob("*")) == []
    # Sin marca que dar (aprobación caducada) no mira la marca de los textos.
    stale = _Setup(
        PAIRS,
        reviews=_Reviews(IndicioReviewSet((_approve(a, sha="9" * 64),))),
        sink=GeoJsonPublishedDiscrepancySink(tmp_path / "site2", REPO),
    )
    code, _, _ = _run_cli(monkeypatch, capsys, stale, tmp_path / "site2")
    assert code == 0
    # La marca de campo, con su propia marca.
    monkeypatch.setattr("parcel_intel.domain.field_check_texts.FIELD_CHECK_TEXT_VALIDATION", None)
    campo = _Setup(
        PAIRS,
        field_checks=_Checks(FieldCheckSet((_checked(a),))),
        sink=GeoJsonPublishedDiscrepancySink(tmp_path / "site3", REPO),
    )
    code, _, err = _run_cli(monkeypatch, capsys, campo, tmp_path / "site3")
    assert code == 1 and "marca de comprobación de campo" in err
    assert not (tmp_path / "site3").exists()


def _run_cli(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    setup: _Setup,
    salida: Path,
    *extra: str,
) -> tuple[int, str, str]:
    """`publicar-discrepancias` con el caso de uso de los dobles inyectado en la CLI."""
    seen: dict[str, Any] = {}

    def builder(*args: Any, **kwargs: Any) -> Any:
        seen.update(kwargs)
        return setup.use_case

    monkeypatch.setattr(main, "build_publish_discrepancies_use_case", builder)
    args: argparse.Namespace = main._build_parser().parse_args(
        ["publicar-discrepancias", "--municipio", INE, "--salida", str(salida), *extra]
    )
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


# --- CA7 ---------------------------------------------------------------------------------


def test_ca7_fichero_no_valido_falla_sin_valores_y_no_vigente_avisa_con_salida_0(
    base: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    texts_ok: TextValidation,
) -> None:
    """CA7. Dado un fichero de revisiones o de campo no válido (JSON roto, clave desconocida, revisión repetida, `indicio` que no casa con el tramo, desempate mal formado) cuando se publica entonces falla el municipio con motivo sin repetir valores y no se escribe nada. Dadas aprobaciones caducadas o revisiones y comprobaciones huérfanas (incluidas las de un `tramo_id` que ahora está en `ids_anteriores`) cuando se publica entonces **no falla**: esos tramos salen sin marca y la CLI imprime por municipio `revisión no vigente: caducadas=C huérfanas=H; campo no vigente: caducadas=C2 huérfanas=H2; ejecuta revision-indicios y revision-campo`, con salida 0. Un municipio sin revisiones ni comprobaciones no cambia nada (ni el `.geojson` ni el `.procedencia.json`)."""
    a, b, c, _ = base["items"]
    # Fichero no válido, del adapter real, y revisión de un indicio que no casa: fallan.
    broken = _Reviews(
        IndicioReviewFileError(
            "curated/indicios/28043/revisiones/x.json", "revisiones[1]: clave desconocida"
        )
    )
    failed = _publish(tmp_path, "f1", reviews=broken)
    assert [f.reason for f in failed.result.failures] == [
        "revisión de indicios: revisiones[1]: clave desconocida"
    ]
    assert failed.text == ""
    failed_field = _publish(
        tmp_path,
        "f2",
        checks=_Checks(FieldCheckFileError("curated/campo/28043/x.json", "JSON roto")),
    )
    assert [f.reason for f in failed_field.result.failures] == [
        "comprobaciones de campo: JSON roto"
    ]
    wrong = replace(_approve(a), indicio="ffffffffffffffff")
    mismatch = _publish(tmp_path, "f3", reviews=_Reviews(IndicioReviewSet((wrong,))))
    assert mismatch.result.failures and mismatch.text == ""
    # Caducadas y huérfanas: no falla, sin marca, y la CLI lo cuenta.
    orphan = replace(_approve(b), tramo_id="e5f6071829304152")
    reviews = IndicioReviewSet((_approve(a, sha="9" * 64), orphan))
    checks = FieldCheckSet(
        (_checked(c, sha="8" * 64), replace(_checked(c), element_id="e5f6071829304153"))
    )
    setup = _Setup(
        PAIRS,
        reviews=_Reviews(reviews),
        field_checks=_Checks(checks),
        sink=GeoJsonPublishedDiscrepancySink(tmp_path / "site", REPO),
    )
    code, out, _ = _run_cli(monkeypatch, capsys, setup, tmp_path / "site")
    assert code == 0
    assert (
        f"{INE}: revisión no vigente: caducadas=1 huérfanas=1; campo no vigente: caducadas=1 "
        "huérfanas=1; ejecuta revision-indicios y revision-campo"
    ) in out
    layer = json.loads((tmp_path / "site" / "discrepancias" / f"{INE}.geojson").read_text())
    assert all("revision" not in f["properties"] for f in layer["features"])
    # Sin revisiones ni comprobaciones: ni un byte de diferencia.
    empty = _publish(
        tmp_path, "empty", reviews=_Reviews(IndicioReviewSet()), checks=_Checks(FieldCheckSet())
    )
    assert empty.text == base["out"].text
    assert empty.sidecar_text == base["out"].sidecar_text
    assert "revision_indicios" not in empty.sidecar


# --- CA8 ---------------------------------------------------------------------------------


def _cli(*argv: str) -> int:
    args: argparse.Namespace = main._build_parser().parse_args(list(argv))
    return int(args.func(args))


def test_ca8_kit_qfield_y_gpx_admiten_sin_exportar_y_el_paquete_no_los_lleva(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA8. Dado un fichero publicado con bloques `revision` y `campo` cuando se arma el kit de campo, QField, el GPX del visor (`site/gpx.js`) o `paquete-indicios` entonces el kit, QField y el GPX los admiten sin exportarlos, y el paquete del backoffice **no los lleva** (revisión ciega): `build_indicio_package` los quita y `indicio_package_problems` rechaza `propiedades.revision` y `propiedades.campo`."""
    assert {"revision", "campo"} <= set(ALLOWED_PROPERTIES["discrepancias"])
    blocks = {
        "revision": {"estado": "revisado", "texto": review_texts.REVIEWED_MARK_TEXT},
        "campo": {
            "valor": "comprobado_en_campo",
            "mes": "2026-12",
            "texto": "Comprobado sobre el terreno, diciembre de 2026",
        },
    }
    fixtures = ROOT / "tests" / "fixtures" / "kit_campo" / "datos"

    def kit(name: str, with_blocks: bool) -> dict[str, bytes]:
        entrada = tmp_path / name / "entrada"
        shutil.copytree(fixtures, entrada)
        path = entrada / "discrepancias" / f"{INE}.geojson"
        document = json.loads(path.read_text(encoding="utf-8"))
        if with_blocks:
            for feature in document["features"]:
                feature["properties"].update(blocks)
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
        salida = tmp_path / name / "salida"
        common = ["--municipio", INE, "--entrada", str(entrada), "--salida", str(salida)]
        with contextlib.redirect_stdout(io.StringIO()):
            assert _cli("publicar-kit-campo", *common) == 0
            assert _cli("publicar-kit-campo-qfield", *common) == 0
        return {
            str(p.relative_to(salida)): p.read_bytes()
            for p in sorted(salida.rglob("*"))
            if p.is_file()
        }

    with_blocks, without = kit("k1", True), kit("k2", False)
    assert with_blocks == without and with_blocks
    # El paquete del backoffice: quita y veta.
    file = PublishedIndicioFileReader(base["out"].directory).read(INE)
    assert file is not None
    marked = replace(
        file,
        features=tuple(replace(f, properties={**f.properties, **blocks}) for f in file.features),
    )
    item = reviewable_indicios(marked)[0]
    block = {"estado": "sin_datos", "motivo": "capa sin publicar"}
    package = build_indicio_package(marked, item, {"vias_pecuarias": block, "camino_actual": block})
    properties: Any = package["propiedades"]
    assert not REVIEW_OUTPUT_KEYS & set(properties)
    assert indicio_package_problems(package, "paquete") == ()
    package["propiedades"] = {**properties, **blocks}
    problems = indicio_package_problems(package, "paquete")
    assert "propiedades.revision: resultado de la revisión fuera del paquete" in problems
    assert "propiedades.campo: resultado de la revisión fuera del paquete" in problems
    # site/gpx.js: test de Node «H735 CA8».
    result = run_node_tests("H735 CA8", tmp_path / "node")
    assert result.returncode == 0 and result.passed == 1, result.output


# --- CA9 ---------------------------------------------------------------------------------


def test_ca9_el_sidecar_lleva_el_bloque_revision_indicios_sin_ids_ni_alias(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA9. Dado un municipio con revisiones o comprobaciones cuando se publica entonces su `.procedencia.json` gana el bloque `revision_indicios` = `{metodo, criterio, textos, recuento: {revisados, sin_confirmar, sin_marca, comprobados_en_campo}}`, sin ids, alias ni fechas de decisión; `textos` lleva fecha, URL y huella de la marca de los textos."""
    a, b, c, d = base["items"]
    reviews = IndicioReviewSet((_approve(a), _reject(b, indicio_sha_of(b))))
    out = _publish(
        tmp_path, "m", reviews=_Reviews(reviews), checks=_Checks(FieldCheckSet((_checked(c),)))
    )
    block = out.sidecar["revision_indicios"]
    assert set(block) == {"metodo", "criterio", "textos", "recuento"}
    assert block["metodo"] == "marca_revision_indicio@1"
    assert block["recuento"] == {
        "revisados": 1,
        "sin_confirmar": 1,
        "sin_marca": 2,
        "comprobados_en_campo": 1,
    }
    assert block["textos"] == {
        "validado_por_fundador": texts_ok.validated_by_founder.isoformat(),
        "url": texts_ok.validation_url,
        "huella": texts_ok.text_hash,
    }
    serialized = json.dumps(block)
    for secret in (a.tramo_id, b.tramo_id, c.tramo_id, ALIAS_A, "campista-uno", "T10:00"):
        assert secret not in serialized
    assert out.result.review_counts[0][1].reviewed == 1


# --- CA10 --------------------------------------------------------------------------------


def test_ca10_un_tramo_con_marca_de_revision_lleva_el_aviso_de_revisado(
    base: dict[str, Any], tmp_path: Path, texts_ok: TextValidation
) -> None:
    """CA10. Dado un tramo con marca de revisión (`revisado` o `sin_confirmar`) cuando se publica entonces su `imagenes_comparacion.aviso` es `INDICIO_IMAGES_WARNING_REVIEWED` y no el aviso que dice «no ha sido revisado por una persona»; los demás tramos siguen con `INDICIO_IMAGES_WARNING`."""
    a, b, c, d = base["items"]
    reviews = IndicioReviewSet((_approve(a), _reject(b, indicio_sha_of(b))))
    out = _publish(tmp_path, "m", reviews=_Reviews(reviews))
    by_id = out.by_id()
    for marked in (a, b):
        notice = by_id[marked.tramo_id]["properties"]["imagenes_comparacion"]["aviso"]
        assert notice == review_texts.INDICIO_IMAGES_WARNING_REVIEWED
        assert "no ha sido revisado" not in notice
    for plain in (c, d):
        notice = by_id[plain.tramo_id]["properties"]["imagenes_comparacion"]["aviso"]
        assert notice == INDICIO_IMAGES_WARNING
