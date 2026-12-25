"""Historia #1043 — comando `trasladar-tanda` y mapa `traslados_tanda@1` (hija A de #1037,
ADR 0171).

La tabla del ámbito se sustituye con `monkeypatch.setattr` sobre `SCOPE_BATCHES` y
`SCOPE_MUNICIPALITIES`. Datos SINTÉTICOS en `tmp_path` (`tests/fixtures/traslados_tanda`).
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import argparse
import json
import os
import re
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.cli import main as cli
from parcel_intel.domain import cadastre_codes, scope
from parcel_intel.domain.indicio_package import (
    build_indicio_index,
    build_indicio_package,
    reviewable_indicios,
)
from parcel_intel.domain.review_transfer import match_elements
from parcel_intel.domain.review_transfer_elements import indicio_element
from parcel_intel.domain.scope import ScopeBatch, ScopeMunicipality, ScopeStage
from parcel_intel.domain.tanda_transfer import (
    TANDA_TRANSFER_FILE_NAME,
    package_transfer_elements,
    tanda_transfer_index_problems,
    tanda_transfer_problems,
)
from tests.domain.test_tanda_transfer import FORMAT_CASES, INDEX, INDEX_CASES, _mutated
from tests.fixtures import traslados_tanda as fx
from tests.fixtures.backoffice_indicios.generar import (
    ID_B,
    discrepancias_document,
    write_published,
)
from tests.fixtures.backoffice_indicios.generar import INE as INE_CAPAS

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
OTHER_BATCH = "lote-otro"
OTHER_INE = "28901"
MAP_PATH = TANDA_TRANSFER_FILE_NAME


def _entry(ine: str) -> scope.CadastreMunicipality:
    return scope.CadastreMunicipality(
        ine_code=ine,
        cadastre_code=ine,
        name="Sintético",
        cadastre_name="SINTETICO",
        status=scope.CadastreCodeStatus.VERIFIED,
        evidence="prueba",
    )


def _table(monkeypatch: pytest.MonkeyPatch, stage: ScopeStage = ScopeStage.REVIEW) -> None:
    batches = [
        *(b for b in scope.SCOPE_BATCHES if b.batch_id != "lote-1"),
        ScopeBatch(fx.BATCH, stage, date(2026, 12, 25), "prueba"),
        ScopeBatch(OTHER_BATCH, ScopeStage.PUBLISHED, date(2026, 12, 25), "prueba"),
    ]
    entries = [
        *(e for e in scope.SCOPE_MUNICIPALITIES if e.batch_id != "lote-1"),
        ScopeMunicipality(fx.BATCH, _entry(fx.INE)),
        ScopeMunicipality(OTHER_BATCH, _entry(OTHER_INE)),
    ]
    monkeypatch.setattr(scope, "SCOPE_BATCHES", tuple(batches))
    monkeypatch.setattr(scope, "SCOPE_MUNICIPALITIES", tuple(entries))
    monkeypatch.setattr(cadastre_codes, "PREPARATION_CADASTRE_MUNICIPALITIES", ())


def _parse(*argv: str) -> argparse.Namespace:
    return cli._build_parser().parse_args(list(argv))


def _tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _write_sides(tmp_path: Path) -> tuple[Path, Path]:
    old, new = tmp_path / "desplegados", tmp_path / "nuevos"
    fx.write(old, fx.old_tramos(), fx.OLD_CRITERION)
    fx.write(new, fx.new_tramos(), fx.NEW_CRITERION)
    return old, new


def _run(
    old: Path, new: Path, *extra: str, tanda: str = fx.BATCH, tmp_path: Path | None = None
) -> int:
    nowhere = (tmp_path or new.parent) / "sin-cruces"
    args = _parse(
        "trasladar-tanda",
        "--tanda",
        tanda,
        "--anterior",
        str(old),
        "--paquetes",
        str(new),
        "--cruces",
        str(nowhere),
        *extra,
    )
    return int(args.func(args))


def _map(new: Path) -> dict[str, object]:
    return json.loads((new / fx.INE / MAP_PATH).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def test_ca1_pares_y_sin_traslado_con_motivo_cerrado(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dados unos paquetes anteriores (`discrepancia_trazados@4`) y otros nuevos (`@5`) del mismo municipio de una tanda en `revision`, con: un tramo con id y huella nuevos y predecesor en `ids_anteriores`; un tramo con el mismo id y otra huella; un tramo sin cambios; un 1→n; un n→1; un `sin_pareja`, un `solape_insuficiente`, un `tipo_distinto` y un `via_distinta`, cuando se ejecuta `trasladar-tanda`, entonces el mapa trae un par por cada uno de los dos primeros (el segundo con origen = destino y huellas distintas), nada del tramo sin cambios, y los demás en `sin_traslado` con su motivo cerrado (el n→1, `ambiguo_varios_origenes` para los dos orígenes)."""
    _table(monkeypatch)
    old, new = _write_sides(tmp_path)
    capsys.readouterr()
    assert _run(old, new, tmp_path=tmp_path) == 0
    document = _map(new)
    pairs = {p["destino"]["tramo_id"]: p for p in document["pares"]}  # type: ignore[attr-defined,index]
    assert set(pairs) == set(fx.EXPECTED_PAIRS)
    for target, origin in fx.EXPECTED_PAIRS.items():
        assert [o["tramo_id"] for o in pairs[target]["origenes"]] == [origin]
    same = pairs[fx.tramo_id("B")]
    assert same["origenes"][0]["tramo_id"] == same["destino"]["tramo_id"]
    assert same["origenes"][0]["tramo_sha256"] != same["destino"]["tramo_sha256"]
    listed = {n["tramo_id"]: n["motivo"] for n in document["sin_traslado"]}  # type: ignore[attr-defined,index]
    assert listed == fx.EXPECTED_NOT_TRANSFERRED
    assert fx.tramo_id("A") not in json.dumps(document)
    assert (document["esquema"], document["tanda"], document["municipio"]) == (
        "traslados_tanda@1",
        fx.BATCH,
        fx.INE,
    )
    out, err = capsys.readouterr()
    assert out.startswith(f"{fx.INE}: 2 pares, 7 sin traslado (") and "AVISO" in err
    assert re.search(r"[0-9a-f]{16}", out) is None  # sin ids


def test_ca2_elementos_de_los_paquetes_iguales_a_los_del_revisable(tmp_path: Path) -> None:
    """CA2. `package_transfer_elements` sobre los paquetes construidos desde un fichero revisable da los mismos `TransferElement` que `indicio_element` sobre ese fichero (vía con eje secundario incluida, ADR 0160 §7). Un test lo comprueba sobre una fixture con eje secundario y un tramo sin eje."""
    document = discrepancias_document()
    document["features"][1]["properties"]["tramo"]["eje"] = {  # type: ignore[index]
        "n": 1,
        "tipo": "ramal",
        "sale_de": 0,
        "km_empalme_m": 12.0,
    }
    write_published(tmp_path, document)
    file = PublishedIndicioFileReader(tmp_path).read(INE_CAPAS)
    assert file is not None
    items = reviewable_indicios(file)
    index = build_indicio_index(file, items)
    packages = {f"{i.tramo_id}.json": build_indicio_package(file, i, {}) for i in items}
    elements = package_transfer_elements(index, packages)
    assert elements == tuple(indicio_element(i) for i in items)
    assert {e.element_id: e.route for e in elements}[ID_B].endswith("~1")  # type: ignore[union-attr]
    assert any(e.interval_km is None for e in elements)


def test_ca3_ensayo_no_escribe_y_cuenta_sin_ids(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. `--ensayo` no escribe nada (el directorio de paquetes nuevo queda byte a byte igual) y da los recuentos por motivo sin ids."""
    _table(monkeypatch)
    old, new = _write_sides(tmp_path)
    before = _tree(new)
    capsys.readouterr()
    assert _run(old, new, "--ensayo", tmp_path=tmp_path) == 0
    assert _tree(new) == before
    out = capsys.readouterr().out
    assert "2 pares, 7 sin traslado" in out and "ambiguo_varios_origenes 2" in out
    assert "ensayo" in out and re.search(r"[0-9a-f]{16}", out) is None


@pytest.mark.parametrize("stage", [ScopeStage.PREPARATION, ScopeStage.PUBLISHED])
def test_ca3_tanda_que_no_esta_en_revision_sale_con_2_sin_leer(
    stage: ScopeStage,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA3. Una tanda en `preparacion` o `publicada` sale con 2 sin leer nada (dobles que fallan si se les llama)."""
    _table(monkeypatch, stage)
    _no_reads(monkeypatch)
    capsys.readouterr()
    assert _run(tmp_path / "a", tmp_path / "b", tmp_path=tmp_path) == 2
    assert capsys.readouterr().err.strip() == cli.REVIEW_SCOPE_REFUSED.format(
        tanda=fx.BATCH, estado=stage.value
    )


def test_ca3_municipio_fuera_de_la_tanda_sale_con_2_sin_leer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Un `--municipio` fuera de la tanda sale con 2 sin leer nada (dobles que fallan si se les llama)."""
    _table(monkeypatch)
    _no_reads(monkeypatch)
    capsys.readouterr()
    for outside in (OTHER_INE, "28999"):
        assert _run(tmp_path / "a", tmp_path / "b", "--municipio", outside, tmp_path=tmp_path) == 2
    assert "fuera de la tanda" in capsys.readouterr().err


def test_ca3_municipio_de_la_tanda_pasa_la_guarda(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3 (guarda de #963). El `--municipio` de una tanda en `revision` no lo rechaza la guarda de `--municipio*`: la rechaza solo si es de una tanda en preparación."""
    _table(monkeypatch)
    old, new = _write_sides(tmp_path)
    assert _run(old, new, "--ensayo", "--municipio", fx.INE, tmp_path=tmp_path) == 0
    monkeypatch.setattr(
        scope,
        "SCOPE_BATCHES",
        tuple(
            ScopeBatch(b.batch_id, ScopeStage.PREPARATION, b.decided_on, b.decision)
            if b.batch_id == OTHER_BATCH
            else b
            for b in scope.SCOPE_BATCHES
        ),
    )
    capsys.readouterr()
    assert _run(old, new, "--ensayo", "--municipio", OTHER_INE, tmp_path=tmp_path) == 2
    assert capsys.readouterr().err.strip() == cli.UNPUBLISHED_SCOPE_REFUSED.format(
        ine=OTHER_INE, tanda=OTHER_BATCH
    )


def _no_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("no debe leerse nada")

    monkeypatch.setattr(cli, "build_transfer_tanda_use_case", forbidden)


def test_ca4_el_documento_escrito_pasa_las_dos_barreras(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA4. El documento escrito pasa `tanda_transfer_problems` y `tanda_transfer_index_problems` contra el índice nuevo."""
    _table(monkeypatch)
    old, new = _write_sides(tmp_path)
    assert _run(old, new, tmp_path=tmp_path) == 0
    document = _map(new)
    index = json.loads((new / fx.INE / "indice.json").read_text(encoding="utf-8"))
    assert tanda_transfer_problems(document) == ()
    assert tanda_transfer_index_problems(document, index) == ()


def test_ca4_una_prueba_por_regla_de_la_barrera() -> None:
    """CA4. Un test por regla de la barrera: clave de más, esquema distinto, id mal formado, huella mal formada, motivo `no_vigente` o desconocido, destino fuera del índice o con otra huella, destino repetido, origen repetido entre pares y `sin_traslado`, origen presente en el índice sin ser su propio destino, cadena de más de `TANDA_TRANSFER_MAX_CHAIN`, documento por encima del tope. Ningún mensaje repite un valor (el detalle, en `tests/domain/test_tanda_transfer.py`)."""
    names = {name for name, _ in FORMAT_CASES} | {name for name, _ in INDEX_CASES}
    assert {
        "clave_de_mas",
        "esquema_distinto",
        "id_mal_formado",
        "huella_mal_formada",
        "motivo_no_vigente",
        "motivo_desconocido",
        "destino_fuera_del_indice",
        "destino_con_otra_huella",
        "destino_repetido",
        "origen_repetido_entre_pares_y_sin_traslado",
        "origen_en_el_indice_sin_ser_su_destino",
        "cadena_de_mas",
        "documento_sobre_el_tope",
    } <= names
    for name, change in FORMAT_CASES:
        assert tanda_transfer_problems(_mutated(change)), name
    for name, change in INDEX_CASES:
        assert tanda_transfer_index_problems(_mutated(change), INDEX), name


def test_ca5_anterior_con_mapa_falla_ese_municipio_sin_escribir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Un anterior que ya lleva `traslados_tanda.json` hace fallar ese municipio con el mensaje fijo, sin escribir."""
    _table(monkeypatch)
    old, new = _write_sides(tmp_path)
    (old / fx.INE / MAP_PATH).write_text("{}", encoding="utf-8")
    before = _tree(new)
    capsys.readouterr()
    assert _run(old, new, tmp_path=tmp_path) == 1
    assert _tree(new) == before
    assert "el despliegue anterior ya lleva traslados de tanda; encadenar es la hija D" in (
        capsys.readouterr().err
    )


def test_ca5_municipio_sin_paquetes_anteriores_sale_sin_anterior(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Un municipio sin paquetes anteriores sale `sin_anterior` y no escribe."""
    _table(monkeypatch)
    _, new = _write_sides(tmp_path)
    before = _tree(new)
    capsys.readouterr()
    assert _run(tmp_path / "sin-desplegar", new, tmp_path=tmp_path) == 0
    assert _tree(new) == before
    assert "sin paquetes desplegados" in capsys.readouterr().out


@pytest.mark.parametrize("where", ["igual", "site", "curated", "infra"])
@pytest.mark.parametrize("option", ["anterior", "paquetes"])
def test_ca6_directorios_prohibidos_salen_con_1_sin_escribir(
    where: str,
    option: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA6. `--anterior` igual a `--paquetes`, o bajo `site/`, `curated/` o `infra/`, sale con 1 sin escribir."""
    _table(monkeypatch)
    monkeypatch.chdir(tmp_path)
    old, new = _write_sides(tmp_path)
    before = _tree(tmp_path)
    forbidden = Path(where) / "paquetes"
    if where == "igual":
        old = new
    elif option == "anterior":
        old = forbidden
    else:
        new = forbidden
    capsys.readouterr()
    assert _run(old, new, tmp_path=tmp_path) == 1
    assert _tree(tmp_path) == before
    assert not forbidden.exists()


def test_ca7_el_runbook_describe_los_pasos_en_orden() -> None:
    """CA7. El runbook («Tanda en revisión») describe, en este orden: (a) `datos-privados sincronizar` para tener los paquetes desplegados en local (sesión que pida el fundador), (b) `revision-tanda` con el criterio nuevo, (c) `trasladar-tanda --ensayo`, (d) si cuadra, `trasladar-tanda`, (e) `subir-paquetes-revision`, (f) despliegue horario, (g) comprobación en el backoffice con una revisora. Y avisa: no volver a regenerar la tanda sin pasar `trasladar-tanda` hasta que esté la hija D."""
    text = (ROOT / "docs" / "runbook-backoffice.md").read_text(encoding="utf-8")
    start = text.index("### Tanda en revisión (historia #989")
    end = text.index("\n### ", start + 10)
    section = text[start:end]
    heading = section.index("#### Regenerar una tanda en revisión con un criterio nuevo")
    steps = section[heading:]
    position = 0
    for fragment in (
        "datos-privados sincronizar",
        "revision-tanda --tanda <id>",
        "trasladar-tanda --tanda <id> --ensayo",
        "trasladar-tanda --tanda <id>`",
        "subir-paquetes-revision",
        "despliegue horario",
        "revisora",
    ):
        found = steps.find(fragment, position)
        assert found >= 0, fragment
        position = found + len(fragment)
    assert "no volver a regenerar" in steps.lower()
    assert "hija D" in steps and "sesión local que el fundador pida" in steps


def test_ca7_comandos_documenta_trasladar_tanda() -> None:
    """CA7 (documentación). `docs/comandos.md` documenta `trasladar-tanda` y la clase de comando."""
    text = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "main trasladar-tanda --tanda <id>" in text
    assert (
        "REVIEW_DEPLOYMENT_COMMANDS" in text
        and "trasladar-tanda" in text.split("Tercera clase")[1][:900]
    )
    assert "trasladar-tanda" in cli.REVIEW_DEPLOYMENT_COMMANDS


@pytest.mark.integration
@pytest.mark.skipif(
    not os.environ.get("PASO_COMUN_DATOS_REALES"),
    reason="PASO_COMUN_DATOS_REALES=1 con data/derived/ reales (lote 1) en el directorio actual",
)
def test_ca8_ensayo_con_el_lote_1_real_coincide_con_match_elements(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA8. [integración] Con el lote 1 real en local (paquetes desplegados sincronizados y paquetes nuevos de `revision-tanda`), `--ensayo` da los recuentos por motivo por municipio; los pares coinciden con los de `match_elements` sobre los revisables de los dos lados con el mismo `reviewed`. Se salta sin `PASO_COMUN_DATOS_REALES`."""
    derived = Path("data/derived")
    new_dir = derived / "revision" / "paquetes_indicios"
    published = derived / "revision" / "datos"
    old_dir = Path(
        os.environ.get(
            "PASO_COMUN_TANDA_ANTERIOR", derived / "backoffice" / "paquetes_indicios_revision"
        )
    )
    if not new_dir.is_dir() or not old_dir.is_dir():
        pytest.skip("faltan los paquetes desplegados o los nuevos del lote 1")
    capsys.readouterr()
    code = _real_call(old_dir, new_dir)
    out = capsys.readouterr().out
    assert code == 0, out
    reader = PublishedIndicioFileReader(published)
    for municipality in sorted(p.name for p in new_dir.iterdir() if p.is_dir()):
        new_file = reader.read(municipality)
        old_index = old_dir / municipality / "indice.json"
        if new_file is None or not old_index.is_file():
            continue
        assert re.search(rf"^{municipality}: ", out, re.MULTILINE), municipality
        new_elements = tuple(indicio_element(i) for i in reviewable_indicios(new_file))
        from_packages = _elements_of(new_dir / municipality)
        assert from_packages == new_elements  # los paquetes dan lo mismo que el revisable
        old_elements = _elements_of(old_dir / municipality)
        unchanged = {(e.element_id, e.fingerprint) for e in new_elements}
        reviewed = {
            e.element_id for e in old_elements if (e.element_id, e.fingerprint) not in unchanged
        }
        transfers, no_transfers = match_elements("indicios", old_elements, new_elements, reviewed)
        line = next(ln for ln in out.splitlines() if ln.startswith(f"{municipality}: "))
        if reviewed:
            assert f"{len(transfers)} pares" in line or "nada que trasladar" in line
            assert f"{len(no_transfers)} sin traslado" in line or not no_transfers


def _real_call(old_dir: Path, new_dir: Path) -> int:
    args = _parse(
        "trasladar-tanda",
        "--tanda",
        "lote-1",
        "--anterior",
        str(old_dir),
        "--paquetes",
        str(new_dir),
        "--ensayo",
    )
    return int(args.func(args))


def _elements_of(directory: Path) -> tuple[object, ...]:
    index = json.loads((directory / "indice.json").read_text(encoding="utf-8"))
    documents = {
        entry["fichero"]: json.loads((directory / entry["fichero"]).read_text(encoding="utf-8"))
        for entry in index["indicios"]
    }
    return package_transfer_elements(index, documents)


def test_ca9_adr_y_notas_de_enmienda() -> None:
    """CA9. ADR nuevo creado y notas de enmienda en 0164 y 0168. `uv run lint-imports`, `mypy` y `ruff` en verde (los pasa el desarrollador antes de abrir la PR)."""
    adrs = sorted(
        (ROOT / "docs" / "adr").glob("*traslado-de-decisiones-de-una-tanda-en-revision*.md")
    )
    assert len(adrs) == 1
    number = adrs[0].name[:4]
    text = adrs[0].read_text(encoding="utf-8")
    assert text.startswith(f"# {number}.") and "#1037" in text and "traslados_tanda@1" in text
    for old in ("0164", "0168"):
        note = next((ROOT / "docs" / "adr").glob(f"{old}-*.md")).read_text(encoding="utf-8")
        assert f"Nota de enmienda del ADR {number}" in note, old
