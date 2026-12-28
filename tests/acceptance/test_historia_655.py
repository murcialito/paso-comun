"""Historia #655 — comprobaciones de campo en `curated/campo/` (ADR 0123): dominio, lector,
marca pública y listado `revision-campo`. Todo con fixtures SINTÉTICAS en `tmp_path`: nunca se
crea `curated/campo/` con datos reales."""

import argparse
import socket
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_field_checks import CuratedFieldCheckFiles
from parcel_intel.cli import main as cli
from parcel_intel.domain import field_check_texts
from parcel_intel.domain.field_check import (
    CheckedElement,
    FieldCheck,
    public_field_mark,
    reconcile_field_checks,
)
from parcel_intel.domain.field_check_texts import (
    UnapprovedFieldCheckTextError,
    compute_field_check_text_hash,
)
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.ports.errors import FieldCheckFileError
from tests.fixtures.backoffice_indicios.generar import discrepancias_document, write_published
from tests.fixtures.campo import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    INE,
    candidate_entry,
    candidate_ids,
    check_entry,
    fingerprint_of,
    write_checks,
)
from tests.fixtures.indicios_revision import review_entry, write_reviews
from tests.fixtures.indicios_revision import reviewables as indicio_items

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
CANDIDATES_DIR = ROOT / "tests/fixtures/candidatos_revision/candidatos"
APPROVED = TextValidation(
    validated_by_founder=date(2026, 12, 6),
    validation_url="https://example.invalid/sintetico",
    text_hash=compute_field_check_text_hash(),
)


def _run(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    *extra: str,
    document: dict[str, object] | None = None,
) -> tuple[int, str, str]:
    write_published(tmp_path / "pub", discrepancias=document)
    argv = [
        "revision-campo",
        "--publicado",
        str(tmp_path / "pub"),
        "--curated",
        str(tmp_path / "campo"),
        "--entrada-candidatos",
        str(CANDIDATES_DIR),
        *extra,
    ]
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _snapshot(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_ca1_lee_cada_entrada_como_fieldcheck_sin_tocar_revisiones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. Dado `curated/campo/<ine>/<alias>.json` válido (formato `campo@1` del ADR de #514
    §3), cuando se lee, entonces cada entrada da una `FieldCheck` (colección, id, `indicio` solo
    en indicios, resultado cerrado, mes `AAAA-MM`, huella, alias = nombre del fichero,
    `registrado_en` con zona, `registro_id`), y ni `revisiones/` de indicios ni nada de
    `curated/candidatos/` se lee ni se toca."""
    campo = tmp_path / "campo"
    write_checks(
        campo, "ana", [check_entry(ID_A, INDICIO_AB, "ana"), candidate_entry("aprobado", "ana")]
    )
    write_reviews(tmp_path / "indicios", "ana", [review_entry(ID_A, INDICIO_AB, "ana")])
    (tmp_path / "candidatos" / INE).mkdir(parents=True)
    (tmp_path / "candidatos" / INE / "revision.json").write_text("{}", encoding="utf-8")
    before = _snapshot(tmp_path)
    read: list[Path] = []
    original = Path.read_bytes

    def spy(self: Path) -> bytes:
        read.append(self)
        return original(self)

    monkeypatch.setattr(Path, "read_bytes", spy)
    checks = CuratedFieldCheckFiles(campo).checks(INE).checks
    monkeypatch.undo()
    assert [p.relative_to(campo) for p in read] == [Path(INE) / "ana.json"]
    assert _snapshot(tmp_path) == before
    indicio, candidato = checks
    assert isinstance(indicio, FieldCheck) and indicio.collection == "indicios"
    assert (indicio.element_id, indicio.indicio) == (ID_A, INDICIO_AB)
    assert (indicio.result, indicio.month, indicio.checked_by) == (
        "comprobado_en_campo",
        "2026-12",
        "ana",
    )
    assert indicio.fingerprint == fingerprint_of(ID_A) and indicio.record_id == "0123456789abcdef"
    assert indicio.registered_at.utcoffset() is not None
    assert candidato.collection == "candidatos" and candidato.indicio is None
    assert candidato.element_id == candidate_ids()["aprobado"]


def test_ca2_barrera_antes_que_la_forma_y_fallo_del_municipio_entero(tmp_path: Path) -> None:
    """CA2. Dado un fichero con una clave de más (también `nota`, `notas`, `fotos` o
    `comprobado_en`), un valor fuera de lista, un mes sin forma, un instante sin zona, un alias
    distinto del nombre del fichero, dos entradas para el mismo (colección, id) o, en cualquier
    cadena salvo el valor de `formato`, una forma de referencia catastral, localizador,
    DNI/NIE/NIF, correo o sociedad, cuando se lee, entonces falla el municipio entero con campo
    y motivo, sin repetir el valor ni nombrar la clave desconocida (la barrera va antes que la
    forma de cada campo, lección de #623)."""
    campo = tmp_path / "campo"
    good = check_entry(ID_A, INDICIO_AB, "ana")
    write_checks(campo, "bea", [check_entry(ID_B, INDICIO_AB, "bea")])  # otro fichero, válido

    def failure(entries: list[dict[str, object]]) -> str:
        write_checks(campo, "ana", entries)
        with pytest.raises(FieldCheckFileError) as error:
            CuratedFieldCheckFiles(campo).checks(INE)  # falla el municipio entero
        return error.value.detail

    for key in ("nota", "notas", "fotos", "comprobado_en", "otra"):
        detail = failure([{**good, key: "texto-corriente"}])
        assert "1 claves desconocidas" in detail and key not in detail.replace("comprobación", "")
    for change, fragment in (
        ({"resultado": "dudoso"}, "resultado no reconocido"),
        ({"mes": "2026-13"}, "mes debe tener la forma"),
        ({"registrado_en": "2026-12-03T10:00:00"}, "registrado_en necesita zona"),
        ({"registrado_por": "bea"}, "registrado_por no coincide"),
    ):
        detail = failure([{**good, **change}])
        assert fragment in detail and detail.startswith(f"{INE}/ana.json: {ID_A}")
    assert "comprobación repetida" in failure([good, good])
    secrets = {
        "referencia": ("99999A00109101", "referencia catastral"),
        "localizador": ("https://x.example/?parcela=", "localizador"),
        "dni": ("12345678Z", "DNI"),
        "correo": ("persona@ejemplo.org", "correo"),
        "sociedad": ("Sintetica S.L.", "sociedad"),
    }
    for value, motivo in secrets.values():
        detail = failure([{**good, "mes": value}])  # antes que «mes debe tener la forma»
        assert motivo in detail and value not in detail and "debe tener" not in detail
    # El valor de `formato` (`campo@1`, con «@») no pasa por la barrera.
    write_checks(campo, "ana", [good])
    assert len(CuratedFieldCheckFiles(campo).checks(INE).checks) == 2


def test_ca3_caducada_y_huerfanas_con_motivo_cerrado_y_salida_1(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Dada una comprobación cuya huella no es la actual del elemento, cuando se lista,
    entonces sale `caducado`; dada una de un tramo o candidato que ya no está, sale huérfana con
    motivo cerrado (`id_anterior`, `tramo_sustituido`, `indicio_retirado` para indicios, con la
    misma prioridad que #565; `candidato_retirado` y `sin_fichero_de_candidatos` para
    candidatos). Ninguna se borra ni se traslada; el comando sale con 1."""
    campo = tmp_path / "campo"
    document = discrepancias_document()
    features = document["features"]
    assert isinstance(features, list)
    document["features"] = [f for f in features if f["id"] not in (ID_A, ID_C)]
    for feature in document["features"]:  # type: ignore[attr-defined]
        if feature["id"] == ID_D:
            feature["properties"]["ids_anteriores"] = [ID_C]
    stale = check_entry(ID_D, INDICIO_D, "ana", sha="e" * 64)
    replaced = check_entry(ID_A, INDICIO_AB, "ana", sha="a" * 64)  # su indicio sigue en B
    (item_c,) = (i for i in indicio_items() if i.tramo_id == ID_C)
    previous = check_entry(ID_C, item_c.indicio, "ana", sha="b" * 64)  # en ids_anteriores de D
    retired = check_entry("1" * 16, "2" * 16, "ana")
    ghost = {**candidate_entry("aprobado", "ana"), "id": "9" * 16}
    write_checks(campo, "ana", [stale, replaced, previous, retired, ghost])
    before = _snapshot(tmp_path / "campo")
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE, document=document)
    assert code == 1
    assert "    ana comprobado_en_campo 2026-12 caducado" in out
    assert f"huérfana indicios {ID_A} ana: tramo_sustituido -> {ID_B}" in out
    assert f"huérfana indicios {ID_C} ana: id_anterior -> {ID_D}" in out
    assert f"huérfana indicios {'1' * 16} ana: indicio_retirado" in out
    assert f"huérfana candidatos {'9' * 16} ana: candidato_retirado" in out
    assert "caducados=1 huerfanos=4" in out
    assert _snapshot(tmp_path / "campo") == before  # no se borra ni se traslada nada
    # Sin fichero de candidatos: otro motivo cerrado.
    empty = tmp_path / "sin-candidatos"
    empty.mkdir()
    args = cli._build_parser().parse_args(
        [
            "revision-campo",
            "--municipio",
            INE,
            "--publicado",
            str(tmp_path / "pub"),
            "--curated",
            str(campo),
            "--entrada-candidatos",
            str(empty),
        ]
    )
    assert int(args.func(args)) == 1
    assert (
        f"huérfana candidatos {'9' * 16} ana: sin_fichero_de_candidatos" in capsys.readouterr().out
    )


def test_ca4_marca_publica_solo_con_marca_del_fundador_y_solo_si_hay_que_dar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA4. Dada una comprobación vigente, cuando se calcula la marca pública
    (`public_field_mark`), entonces solo da `{valor: "comprobado_en_campo", mes, texto}` con el
    texto «Comprobado sobre el terreno, <mes> de <año>» (mes en letra) del **último mes** de las
    comprobaciones vigentes `comprobado_en_campo` del elemento; `no_comprobable`, caducadas y
    huérfanas no dan marca. Sin la marca `FIELD_CHECK_TEXT_VALIDATION` vigente lanza
    `UnapprovedFieldCheckTextError` **solo si hay una marca que dar**; sin nada que dar,
    devuelve `None` sin mirar la marca."""
    assert field_check_texts.field_check_texts_approved()  # marca del fundador (#655)
    monkeypatch.setattr(field_check_texts, "FIELD_CHECK_TEXT_VALIDATION", None)

    def element(*entries: dict[str, object]) -> CheckedElement:
        checks = tuple(
            FieldCheck(
                collection="indicios",
                element_id=ID_A,
                result=e["resultado"],  # type: ignore[arg-type]
                month=str(e["mes"]),
                fingerprint=str(e["huella_sha256"]),
                checked_by=str(e["registrado_por"]),
                registered_at=datetime(2026, 12, 3, tzinfo=UTC),
                record_id="0123456789abcdef",
                indicio=INDICIO_AB,
            )
            for e in entries
        )
        return CheckedElement("indicios", ID_A, fingerprint_of(ID_A), checks)

    nothing = element(
        check_entry(ID_A, INDICIO_AB, "ana", "no_comprobable"),
        check_entry(ID_A, INDICIO_AB, "bea", sha="c" * 64),  # caducada
    )
    assert public_field_mark(nothing) is None  # sin marca y sin nada que dar
    given = element(
        check_entry(ID_A, INDICIO_AB, "ana", month="2026-03"),
        check_entry(ID_A, INDICIO_AB, "bea", month="2026-11"),
        check_entry(ID_A, INDICIO_AB, "eva", "no_comprobable", month="2027-02"),
    )
    with pytest.raises(UnapprovedFieldCheckTextError):
        public_field_mark(given)
    mark = public_field_mark(given, APPROVED)
    assert mark is not None
    assert (mark.valor, mark.mes) == ("comprobado_en_campo", "2026-11")
    assert mark.texto == "Comprobado sobre el terreno, noviembre de 2026"
    monkeypatch.setattr(field_check_texts, "FIELD_CHECK_TEXT_VALIDATION", APPROVED)
    assert public_field_mark(given) == mark


def test_ca5_rechazado_en_disputa_o_sin_revision_listan_y_dan_marca_igual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dado un elemento rechazado, en disputa o sin revisión, cuando tiene comprobación,
    entonces se lista y da marca igual que uno aprobado (dato aparte; qué se publica es #515)."""
    reviews = tmp_path / "indicios"
    write_reviews(
        reviews,
        "ana",
        [
            review_entry(ID_A, INDICIO_AB, "ana"),
            review_entry(ID_B, INDICIO_AB, "ana", "rechazado", note="No se ve."),
        ],
    )
    write_reviews(reviews, "bea", [review_entry(ID_B, INDICIO_AB, "bea")])  # ID_B en disputa
    review_bytes = _snapshot(reviews)
    campo = tmp_path / "campo"
    write_checks(
        campo,
        "ana",
        [
            check_entry(t, i, "ana")
            for t, i in ((ID_A, INDICIO_AB), (ID_B, INDICIO_AB), (ID_D, INDICIO_D))
        ],
    )
    monkeypatch.setattr(field_check_texts, "FIELD_CHECK_TEXT_VALIDATION", APPROVED)
    state = reconcile_field_checks(
        INE, indicio_items(), None, CuratedFieldCheckFiles(campo).checks(INE)
    )
    marks = {e.element_id: public_field_mark(e) for e in state.elements}
    assert set(marks) == {ID_A, ID_B, ID_D}  # aprobado, en disputa y sin revisión
    assert len({m for m in marks.values()}) == 1 and None not in marks.values()
    assert _snapshot(reviews) == review_bytes  # no lee ni toca las revisiones


def test_ca6_revision_campo_no_escribe_sin_red_determinista_y_sin_frenar_el_lote(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Dado `revision-campo`, cuando se lanza, entonces no escribe nada, no usa red, LLM ni
    reloj y es determinista (mismas entradas, misma salida); sin `--municipio` ni `--ambito`
    sale con 1; un municipio que falla no frena el lote."""
    campo = tmp_path / "campo"
    write_checks(
        campo,
        "ana",
        [
            check_entry(ID_A, INDICIO_AB, "ana", "no_comprobable"),
            candidate_entry("aprobado", "ana", month="2026-11"),
        ],
    )
    write_published(tmp_path / "pub")
    before = _snapshot(tmp_path)

    def no_network(*_: object, **__: object) -> None:
        raise AssertionError("revision-campo no usa red")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    approved = _run(capsys, tmp_path, "--municipio", INE)  # con la marca del fundador (#655)
    assert approved[0] == 0
    assert approved[1].splitlines()[-1] == (
        f"resumen {INE}: comprobados=1 no_comprobables=1 caducados=0 huerfanos=0 marcas=1"
    )
    monkeypatch.setattr(field_check_texts, "FIELD_CHECK_TEXT_VALIDATION", None)
    first = _run(capsys, tmp_path, "--municipio", INE)
    second = _run(capsys, tmp_path, "--municipio", INE)
    assert first == second and first[0] == 0
    assert "marca=textos sin aprobar" in first[1]
    assert first[1].splitlines()[-1] == (
        f"resumen {INE}: comprobados=1 no_comprobables=1 caducados=0 huerfanos=0 marcas=0"
    )
    assert _snapshot(tmp_path) == before
    code, _, err = _run(capsys, tmp_path)
    assert code == 1 and "--municipio" in err
    # Un municipio con fichero roto no frena al otro.
    (campo / "28044").mkdir()
    (campo / "28044" / "ana.json").write_text("{roto", encoding="utf-8")
    code, out, err = _run(capsys, tmp_path, "--municipio", "28044", "--municipio", INE)
    assert code == 1 and "FALLO 28044:" in err and f"{INE}: comprobaciones de campo" in out
    assert "roto" not in err
    code, out, _ = _run(capsys, tmp_path, "--municipio", "28099")
    assert (code, out.strip()) == (0, "28099: sin comprobaciones de campo")
    sources = "".join(
        p.read_text("utf-8")
        for p in (
            ROOT / "src/parcel_intel/domain/field_check.py",
            ROOT / "src/parcel_intel/domain/field_check_texts.py",
            ROOT / "src/parcel_intel/adapters/curated_field_checks/files.py",
            ROOT / "src/parcel_intel/application/list_field_checks.py",
        )
    )
    for forbidden in (
        "requests",
        "urllib",
        "httpx",
        "socket",
        ".now(",
        "today()",
        "time.time",
        "deepseek",
    ):
        assert forbidden not in sources.lower()  # sin red, reloj ni LLM


def test_ca7_el_adr_recoge_las_decisiones() -> None:
    """CA7. Dado el ADR creado, cuando se lee, entonces consta: resultado de campo como dato
    aparte, notas y nombres de foto solo en R2, fotos en el repo privado o en el móvil, R2 para
    fotos descartado hasta un ADR con estimación de coste y el recordatorio con su criterio
    (§7)."""
    (path,) = sorted((ROOT / "docs/adr").glob("0123-*.md"))
    text = path.read_text("utf-8")
    assert text.startswith("# ADR 0123 —") and "Estado: propuesta" in text
    for fragment in (
        "dato aparte",
        "`comprobado_en_campo` | `no_comprobable`",
        "| Nota (≤ 1000) y nombres de foto (≤ 10) | sí | **nunca** | nunca |",
        "repo privado",
        "en el móvil",
        "**R2 (o cualquier almacenamiento) para fotos queda descartado**",
        "ADR propio con estimación de coste",
        "Recordatorio con criterio",
        "`con_fotos` ≥ 50",
        "Comprobado sobre el terreno, {mes} de {anio}",
    ):
        assert fragment in text, fragment
    assert "NNNN" not in text


def test_ca8_fixtures_sinteticas_y_curated_campo_sin_datos_prohibidos() -> None:
    """CA8. Los tests usan fixtures sintéticas en `tests/fixtures/campo/`; no se crea
    `curated/campo/` con datos reales."""
    assert (ROOT / "tests/fixtures/campo/__init__.py").is_file()
    assert (ROOT / "tests/fixtures/campo/LEEME.md").is_file()
    # Lo que haya en `curated/campo/` es entrada humana: la acepta el lector estricto, que
    # aplica la barrera de referencias, identificadores y correos.
    reader = CuratedFieldCheckFiles(ROOT / "curated" / "campo", ROOT / "curated")
    for directory in (ROOT / "curated" / "campo").glob("*"):
        reader.checks(directory.name)
    assert field_check_texts.field_check_texts_approved()
    assert "revision-campo" in (ROOT / "docs/comandos.md").read_text("utf-8")
