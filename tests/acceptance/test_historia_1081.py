"""Historia #1081 — comando `cerrar-tanda` (hija 4 de #1077, ADR 0179).

Mundo SINTÉTICO en `tmp_path` sobre la tanda `lote-1` real (en `revision`): paquetes
desplegados, mapa, índices anteriores y exportaciones como ficheros; los escritores y lectores
de `curated/` son los reales. Nada llama a red, `gh` ni al repo privado.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_candidates.transfers import CuratedReviewTransferFiles
from parcel_intel.adapters.curated_field_checks import CuratedFieldCheckFiles
from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.cli import main as cli
from parcel_intel.domain import scope
from parcel_intel.domain.indicio_review import reconcile_indicios
from parcel_intel.domain.review_transfer import ReviewTransfer, ReviewTransferFile
from parcel_intel.domain.tanda_closure import index_reviewable
from tests.acceptance.test_historia_988 import _tree
from tests.application import test_close_tanda as w
from tests.fixtures import traslados_tanda as fx
from tests.fixtures.backoffice.subir import clear_env

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

BATCH = "lote-1"
CODES = scope.batch_codes(BATCH)
NOTHING = ("curated",)


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)


def _dump(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def _iso(value: object) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")  # type: ignore[attr-defined,no-any-return]


def _write_world(
    root: Path,
    *,
    open_queue: bool = False,
    clash: bool = False,
    skip_previous: str | None = None,
) -> None:
    """Paquetes desplegados, índices anteriores y exportaciones de los tres municipios."""
    for code in CODES:
        files = w.packages(code)
        folder = root / "paquetes" / code
        _dump(folder / "indice.json", files.index)
        for name, document in files.documents.items():
            _dump(folder / name, {"tramo_id": name.removesuffix(".json"), **(document or {})})
        _dump(folder / "traslados_tanda.json", files.tanda_transfers)
        if code != skip_previous:
            entries = [
                {
                    "tramo_id": tramo,
                    "indicio": indicio,
                    "tipo": "x",
                    "tramo_sha256": sha,
                    "fichero": f"{tramo}.json",
                }
                for (tramo, sha), indicio in w.PREVIOUS.items()
            ]
            _dump(
                root / "anteriores" / code / "entrada-1" / "indice.json",
                {"esquema": "indice_paquetes_indicios@1", "municipio": code, "indicios": entries},
            )
        decisions = list(w.standard_indicios(code).decisions)
        if clash:  # T2 doble con decisiones distintas
            decisions = [
                w.decision(w.T2, w.S_T2, "pc-1", mode="doble", n=1),
                w.decision(w.A3, w.S_A3, "pc-3", what="rechazado", mode="doble", n=2),
            ]
        not_exported = {"una_sola_decision": 1} if open_queue and code == CODES[0] else {}
        tramos = len({d.tramo_id for d in decisions})
        _dump(
            root / "exportaciones" / f"exportacion_indicios_{code}.json",
            {
                "esquema": "exportacion_indicios@1",
                "municipio": code,
                "exportado_en": _iso(w.EXPORTED),
                "regimen": "transicion",
                "decisiones": [
                    {
                        "tramo_id": d.tramo_id,
                        "tramo_sha256": d.tramo_sha256,
                        "decision": d.decision,
                        "revisora": d.reviewer,
                        "decidido_en": _iso(d.decided_at),
                        "decision_id": d.decision_id,
                        "modalidad": d.mode,
                    }
                    for d in decisions
                ],
                "resumen": {
                    "tramos_con_decisiones": tramos + sum(not_exported.values()),
                    "tramos_exportados": tramos,
                    "decisiones_exportadas": len(decisions),
                    "no_exportados": {r: not_exported.get(r, 0) for r in w.NOT_EXPORTED},
                },
            },
        )
        records = [
            {
                "coleccion": "indicios",
                "id": w.T2,
                "indicio": w.IND_T2,
                "huella": w.S_T2,
                "resultado": "comprobado_en_campo",
                "mes": "2027-01",
                "revisora": "pc-1",
                "registrado_en": _iso(w.WHEN),
                "registro_id": f"{1:016x}",
            },
            {  # raíz: sin `indicio`
                "coleccion": "indicios",
                "id": w.A1,
                "huella": w.S_A1,
                "resultado": "comprobado_en_campo",
                "mes": "2027-01",
                "revisora": "pc-2",
                "registrado_en": _iso(w.WHEN),
                "registro_id": f"{2:016x}",
            },
        ]
        _dump(
            root / "exportaciones" / f"exportacion_campo_{code}.json",
            {
                "esquema": "exportacion_campo@1",
                "municipio": code,
                "exportado_en": _iso(w.EXPORTED),
                "registros": records,
                "resumen": {
                    "registros_leidos": 2,
                    "registros_exportados": 2,
                    "no_exportados": {"huella_caducada": 0, "fuera_del_indice": 0},
                    "con_fotos": 0,
                },
            },
        )


def _args(root: Path, *extra: str, tanda: str = BATCH) -> list[str]:
    return [
        "cerrar-tanda",
        "--tanda",
        tanda,
        "--exportaciones",
        str(root / "exportaciones"),
        "--paquetes",
        str(root / "paquetes"),
        "--anteriores",
        str(root / "anteriores"),
        "--curated",
        str(root / "curated"),
        "--revisoras",
        str(root / "sin-revisoras.json"),
        *extra,
    ]


def _run(root: Path, *extra: str, tanda: str = BATCH) -> int:
    args = cli._build_parser().parse_args(_args(root, *extra, tanda=tanda))
    return int(args.func(args))


def test_ca1_una_tanda_que_no_esta_en_revision_sale_con_2_sin_leer_nada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. `cerrar-tanda --tanda <id> --exportaciones <dir> [--paquetes …] [--anteriores …] [--curated curated] [--ensayo]`: una tanda que no está en `revision` sale con 2 sin leer nada; no tiene `--municipio`."""
    _write_world(tmp_path)

    def _boom(*_: object, **__: object) -> None:
        raise AssertionError("no debe construir ni leer nada")

    monkeypatch.setattr(cli, "build_close_tanda_use_case", _boom)
    assert _run(tmp_path, tanda="piloto") == 2
    assert "piloto" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        cli._build_parser().parse_args([*_args(tmp_path), "--municipio", CODES[0]])
    assert not (tmp_path / "curated").exists()


def test_ca2_cola_abierta_no_escribe_nada_y_da_recuentos_sin_ids(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Cola abierta en algún municipio (#1080 CA4): no escribe nada en ninguno, sale con 1 e imprime los recuentos por municipio y motivo, sin ids."""
    _write_world(tmp_path, open_queue=True)
    assert _run(tmp_path) == 1
    err = capsys.readouterr().err
    assert f"COLA ABIERTA {CODES[0]}: una_sola_decision 1" in err
    assert w.T1 not in err and w.A1 not in err and w.S_A1 not in err
    assert not (tmp_path / "curated").exists()


def _reconciled(curated: Path, code: str) -> tuple[object, object]:
    reviews = CuratedIndicioReviewFiles(curated / "indicios", curated / "sin-revisoras.json")
    reviewed = reviews.reviews(code)
    items = (
        index_reviewable(code, w.T1, w.IND_T1, ()),
        index_reviewable(code, w.T2, w.IND_T2, ()),
    )
    return reviewed, reconcile_indicios(code, items, reviewed, {w.T1: w.S_T1, w.T2: w.S_T2})


def test_ca3_con_la_cola_cerrada_escribe_por_municipio_y_reconcilia(tmp_path: Path) -> None:
    """CA3. Con la cola cerrada, por municipio escribe `curated/indicios/<ine>/traslados/<AAAA-MM-DD>-<criterio_destino>.json`, `curated/indicios/<ine>/revisiones/<alias>.json` y `curated/campo/<ine>/<alias>.json`. Las directas quedan con id y huella vigentes; las raíces, con su id, su huella y su `indicio` de origen; ninguna copia aparece como directa. Después, `reconcile_indicios` sobre los tramos del índice desplegado no da caducadas ni huérfanas bloqueantes."""
    _write_world(tmp_path)
    assert _run(tmp_path) == 0
    curated = tmp_path / "curated"
    for code in CODES:
        folder = curated / "indicios" / code
        (transfer,) = sorted((folder / "traslados").glob("*-discrepancia_trazados-5.json"))
        assert transfer.name.endswith("-discrepancia_trazados-5.json")
        assert sorted(p.name for p in (folder / "revisiones").iterdir()) == [
            "pc-1.json",
            "pc-2.json",
            "pc-3.json",
        ]
        assert sorted(p.name for p in (curated / "campo" / code).iterdir()) == [
            "pc-1.json",
            "pc-2.json",
        ]
        reviewed, state = _reconciled(curated, code)
        by_id = {r.tramo_id: r for r in reviewed.reviews}  # type: ignore[attr-defined]
        assert set(by_id) == {w.T2, w.A3, w.A1}  # ninguna copia directa sobre T1
        assert (by_id[w.T2].indicio, by_id[w.T2].indicio_sha256) == (w.IND_T2, w.S_T2)
        assert (by_id[w.A1].indicio, by_id[w.A1].indicio_sha256) == (w.IND_A1, w.S_A1)
        assert state.stale_ids() == () and state.orphans == ()  # type: ignore[attr-defined]
        campo = CuratedFieldCheckFiles(curated / "campo").checks(code)
        assert {(c.element_id, c.indicio) for c in campo.checks} == {
            (w.T2, w.IND_T2),
            (w.A1, w.IND_A1),
        }


def test_ca4_la_modalidad_se_comprueba_por_destino_con_las_raices(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. La modalidad se comprueba por destino con las raíces que le llegan (`check_export_mode(..., carried=…)`). Un fallo es de la tanda entera, con mensaje fijo."""
    _write_world(tmp_path, clash=True)
    assert _run(tmp_path) == 1
    err = capsys.readouterr().err
    assert "la modalidad de un destino no cuadra con las decisiones que le llegan" in err
    assert w.T2 not in err and w.A3 not in err
    assert not (tmp_path / "curated").exists()


def test_ca5_todo_o_nada_por_tanda(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA5. Todo o nada por tanda: si un municipio falla (mapa no válido, índice anterior que falta, modalidad, fichero de traslado que ya existe), no se escribe nada. Sale con 1."""
    _write_world(tmp_path, skip_previous=CODES[-1])
    assert _run(tmp_path) == 1
    assert f"FALLO {CODES[-1]}" in capsys.readouterr().err
    assert not (tmp_path / "curated").exists()


def test_ca5_un_fichero_de_traslado_que_ya_existe_hace_fallar_la_tanda(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5 (fichero de traslado que ya existe). Nunca se edita un fichero de traslado existente: la tanda entera falla y no cambia nada."""
    monkeypatch.setattr(cli, "_today", lambda: date.fromisoformat(w.DATE))
    _write_world(tmp_path)
    existing = ReviewTransferFile(
        collection="indicios",
        municipality_code=CODES[-1],
        date=w.DATE,
        origin_criterion="discrepancia_trazados@4",
        target_criterion="discrepancia_trazados@5",
        threshold=0.5,
        commit=None,
        previous_candidates=None,
        transfers=(
            ReviewTransfer("indicios", w.A2, w.IND_A2, w.S_A2, w.T1, w.IND_T1, w.S_T1, 0.9),
        ),
        no_transfers=(),
    )
    CuratedReviewTransferFiles(tmp_path / "curated").write(existing)
    before = _tree(tmp_path / "curated")
    assert _run(tmp_path) == 1
    assert f"FALLO {CODES[-1]}" in capsys.readouterr().err
    assert _tree(tmp_path / "curated") == before


def test_ca6_idempotente_y_ensayo_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Idempotente: una segunda pasada con las mismas entradas no cambia ningún fichero. `--ensayo` no escribe y da los recuentos (directas, raíces, pasos y sin traslado del mapa por motivo, `fuera_del_indice` y `huella_caducada`), sin ids."""
    _write_world(tmp_path)
    assert _run(tmp_path, "--ensayo") == 0
    out = capsys.readouterr().out
    assert not (tmp_path / "curated").exists()
    assert "1 directas, 2 raíces" in out and "2 pasos de traslado" in out
    assert "fuera_del_indice 0" in out and "huella_caducada 0" in out
    assert "ensayo: nada escrito" in out
    assert w.T1 not in out and w.A1 not in out
    assert _run(tmp_path) == 0
    first = _tree(tmp_path / "curated")
    assert _run(tmp_path) == 0
    assert _tree(tmp_path / "curated") == first


def test_ca7_guarda_de_los_importadores_y_clase_de_comando(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA7. Guarda de los importadores (ADR 0127): en un workflow, solo con `GITHUB_REPOSITORY` exactamente `murcialito/paso-comun-datos`. Clase nueva `REVIEW_CLOSURE_COMMANDS` en `cli/main.py`, y el test que clasifica todos los subcomandos la conoce."""
    _write_world(tmp_path)
    assert cli.REVIEW_CLOSURE_COMMANDS == {"cerrar-tanda"}
    leaves = {name for name, _ in cli._leaf_parsers(cli._build_parser())}
    assert "cerrar-tanda" in leaves
    assert (
        "cerrar-tanda"
        not in cli.INTERNAL_COMMANDS | cli.PUBLISHING_COMMANDS | cli.REVIEW_DEPLOYMENT_COMMANDS
    )
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "murcialito/paso-comun")
    assert _run(tmp_path) == 1
    assert cli.CLOSE_TANDA_REFUSAL in capsys.readouterr().err
    assert not (tmp_path / "curated").exists()
    monkeypatch.setenv("GITHUB_REPOSITORY", "murcialito/paso-comun-datos-otro")
    assert _run(tmp_path) == 1
    assert cli.CLOSE_TANDA_REFUSAL in capsys.readouterr().err
    monkeypatch.setenv("GITHUB_REPOSITORY", "murcialito/paso-comun-datos")
    assert _run(tmp_path) == 0
    assert (tmp_path / "curated").is_dir()


def test_ca8_la_tanda_sigue_en_revision_tras_el_cierre(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA8. Después del cierre, con la tanda aún en `revision`: el armado del backoffice no cambia (no calcula `traslados_backoffice@1` para los INE en revisión) y `revision-indicios --municipio <ine del lote>` sigue saliendo con 2."""
    _write_world(tmp_path)
    assert _run(tmp_path) == 0
    capsys.readouterr()
    assert scope.scope_batch(BATCH).stage is scope.ScopeStage.REVIEW
    for code in CODES:
        args = cli._build_parser().parse_args(["revision-indicios", "--municipio", code])
        assert args.func(args) == 2
    # Armado: con y sin los ficheros de curated/ de un INE en revisión, el mismo despliegue.
    from tests.acceptance import test_historia_1044 as h

    (tmp_path / "armado").mkdir(exist_ok=True)
    review = h._ready(tmp_path / "armado", monkeypatch)
    armed, _ = h._arm(tmp_path / "armado", review, "--tanda", fx.BATCH, name="a")
    assert armed == 0
    before = _tree(tmp_path / "armado" / "desplieguea")
    curated = tmp_path / "armado" / "curated"
    CuratedReviewTransferFiles(curated).write(
        ReviewTransferFile(
            collection="indicios",
            municipality_code=fx.INE,
            date=w.DATE,
            origin_criterion="a@4",
            target_criterion="a@5",
            threshold=0.5,
            commit=None,
            previous_candidates=None,
            transfers=(
                ReviewTransfer("indicios", w.A1, w.IND_A1, w.S_A1, w.T1, w.IND_T1, w.S_T1, 0.9),
            ),
            no_transfers=(),
        )
    )
    armed, _ = h._arm(
        tmp_path / "armado", review, "--tanda", fx.BATCH, "--curated", str(curated), name="b"
    )
    assert armed == 0
    assert _tree(tmp_path / "armado" / "despliegueb") == before
    assert not (tmp_path / "armado" / "despliegueb" / "public" / "traslados" / "indicios").exists()
