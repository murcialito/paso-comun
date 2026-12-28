"""Caso de uso `cerrar-tanda` (historia #1081, ADR 0179). Datos sintéticos; los escritores y
lectores de `curated/` son los reales sobre `tmp_path`, el resto son dobles en memoria."""

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from parcel_intel.adapters.curated_candidates.transfers import CuratedReviewTransferFiles
from parcel_intel.adapters.curated_field_checks import CuratedFieldCheckFiles
from parcel_intel.adapters.curated_field_checks.sink import CuratedFieldCheckFilesWriter
from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.adapters.curated_indicios.review_sink import CuratedIndicioReviewerFilesWriter
from parcel_intel.application.close_tanda import STALE_FINAL, CloseTandaResult, CloseTandaUseCase
from parcel_intel.domain.field_check_import import (
    ExportedFieldRecord,
    FieldCheckExport,
    FieldExportSummary,
)
from parcel_intel.domain.indicio_backoffice_export import (
    ExportedIndicioDecision,
    IndicioBackofficeExport,
    IndicioExportSummary,
    IndicioReviewerFile,
)
from parcel_intel.domain.indicio_review import IndicioReview, reconcile_indicios
from parcel_intel.domain.review_transfer import ReviewTransfer
from parcel_intel.domain.tanda_closure import index_reviewable
from parcel_intel.domain.tanda_transfer import build_tanda_transfer_document
from parcel_intel.ports.backoffice_deployment import (
    BackofficeDeploymentDirectory,
    MunicipalPackageFiles,
)
from parcel_intel.ports.errors import TandaPreviousIndexError

INE = "28043"
OTHER_INE = "28044"
BATCH = "lote-1"
DATE = "2027-01-20"
T1, T2 = "000000b000000001", "000000b000000002"
A1, A2, A3 = "000000a100000001", "000000a100000002", "000000a100000003"
S_T1, S_T2 = "d1" * 32, "d2" * 32
S_A1, S_A2, S_A3 = "a1" * 32, "a2" * 32, "a3" * 32
IND_T1, IND_T2 = "000000c000000001", "000000c000000002"
IND_A1, IND_A2, IND_A3 = "000000e100000001", "000000e100000002", "000000e100000003"
WHEN = datetime(2027, 1, 11, 10, 0, 0, tzinfo=UTC)
LATER = datetime(2027, 1, 12, 10, 0, 0, tzinfo=UTC)
EXPORTED = datetime(2027, 1, 15, 10, 0, 0, tzinfo=UTC)
NOT_EXPORTED = (
    "una_sola_decision",
    "disputa_sin_desempate",
    "huella_caducada",
    "fuera_del_indice",
    "inconsistente",
)


def decision(
    tramo: str,
    sha: str,
    who: str,
    what: str = "aprobado",
    mode: str = "simple",
    at: datetime = WHEN,
    n: int = 1,
) -> ExportedIndicioDecision:
    return ExportedIndicioDecision(
        tramo_id=tramo,
        tramo_sha256=sha,
        decision=what,  # type: ignore[arg-type]
        reviewer=who,
        decided_at=at,
        decision_id=f"{n:016x}",
        mode=mode,  # type: ignore[arg-type]
    )


def indicio_export(
    code: str,
    decisions: tuple[ExportedIndicioDecision, ...],
    not_exported: Mapping[str, int] | None = None,
    regime: str = "transicion",
) -> IndicioBackofficeExport:
    counts = not_exported or {}
    return IndicioBackofficeExport(
        municipality_code=code,
        exported_at=EXPORTED,
        regime=regime,  # type: ignore[arg-type]
        decisions=decisions,
        summary=IndicioExportSummary(
            tramos_with_decisions=len({d.tramo_id for d in decisions}) + sum(counts.values()),
            exported_tramos=len({d.tramo_id for d in decisions}),
            exported_decisions=len(decisions),
            not_exported=tuple((r, counts.get(r, 0)) for r in NOT_EXPORTED),
        ),
    )


def record(
    element: str, sha: str, who: str, indicio: str | None, n: int = 1
) -> ExportedFieldRecord:
    return ExportedFieldRecord(
        collection="indicios",
        element_id=element,
        fingerprint=sha,
        result="comprobado_en_campo",
        month="2027-01",
        reviewer=who,
        registered_at=WHEN,
        record_id=f"{n:016x}",
        indicio=indicio,
    )


def field_export(code: str, records: tuple[ExportedFieldRecord, ...]) -> FieldCheckExport:
    return FieldCheckExport(
        municipality_code=code,
        exported_at=EXPORTED,
        records=records,
        summary=FieldExportSummary(
            records_read=len(records),
            records_exported=len(records),
            not_exported=(("huella_caducada", 0), ("fuera_del_indice", 0)),
            with_photos=0,
        ),
    )


def packages(code: str) -> MunicipalPackageFiles:
    """T1 ← A1, A2 (cadena de dos) y T2 ← A3."""
    entries = [
        {
            "tramo_id": tramo,
            "indicio": indicio,
            "tipo": "x",
            "tramo_sha256": sha,
            "fichero": f"{tramo}.json",
        }
        for tramo, indicio, sha in ((T1, IND_T1, S_T1), (T2, IND_T2, S_T2))
    ]
    index = {"esquema": "indice_paquetes_indicios@1", "municipio": code, "indicios": entries}
    documents: dict[str, Mapping[str, object] | None] = {
        f"{e['tramo_id']}.json": {
            "propiedades": {"tramo": {}, "criterio": "discrepancia_trazados@5"}
        }
        for e in entries
    }
    pairs: list[dict[str, object]] = [
        {
            "destino": {"tramo_id": T1, "tramo_sha256": S_T1},
            "origenes": [
                {"tramo_id": A1, "tramo_sha256": S_A1},
                {"tramo_id": A2, "tramo_sha256": S_A2},
            ],
            "solape": 0.9,
        },
        {
            "destino": {"tramo_id": T2, "tramo_sha256": S_T2},
            "origenes": [{"tramo_id": A3, "tramo_sha256": S_A3}],
            "solape": 0.8,
        },
    ]
    document = build_tanda_transfer_document(
        code, BATCH, "discrepancia_trazados@4", "discrepancia_trazados@5", pairs, []
    )
    return MunicipalPackageFiles(
        index=index,
        documents=documents,
        sizes={},
        tanda_transfers=document,
        tanda_transfers_state="legible",
    )


class _Directory:
    def __init__(self, by_code: Mapping[str, MunicipalPackageFiles | None]) -> None:
        self._by_code = by_code

    def read_review_indicio_packages(self, code: str) -> MunicipalPackageFiles | None:
        return self._by_code.get(code)


class _Previous:
    def __init__(self, by_code: Mapping[str, Mapping[tuple[str, str], str]]) -> None:
        self._by_code = by_code

    def indicios(self, code: str) -> Mapping[tuple[str, str], str]:
        if code not in self._by_code:
            raise TandaPreviousIndexError("un índice anterior no es legible")
        return self._by_code[code]


class _IndicioExports:
    def __init__(self, by_entry: Mapping[str, IndicioBackofficeExport]) -> None:
        self._by_entry = by_entry

    def read(self, entry: str) -> IndicioBackofficeExport:
        return self._by_entry[entry]


class _FieldExports:
    def __init__(self, by_entry: Mapping[str, FieldCheckExport]) -> None:
        self._by_entry = by_entry

    def read(self, entry: str) -> FieldCheckExport:
        return self._by_entry[entry]


PREVIOUS = {(A1, S_A1): IND_A1, (A2, S_A2): IND_A2, (A3, S_A3): IND_A3}


def build(
    tmp_path: Path,
    *,
    indicios: Mapping[str, IndicioBackofficeExport],
    fields: Mapping[str, FieldCheckExport] | None = None,
    previous: Mapping[str, Mapping[tuple[str, str], str]] | None = None,
    deployed: Mapping[str, MunicipalPackageFiles | None] | None = None,
) -> CloseTandaUseCase:
    codes = tuple(indicios)
    curated = tmp_path / "curated"
    roster = tmp_path / "revisoras.json"
    return CloseTandaUseCase(
        directory=cast(
            BackofficeDeploymentDirectory,
            _Directory(deployed or {code: packages(code) for code in codes}),
        ),
        previous=_Previous(previous or {code: PREVIOUS for code in codes}),
        indicio_exports=_IndicioExports({f"i{c}": e for c, e in indicios.items()}),
        field_exports=_FieldExports(
            {f"f{c}": (fields or {}).get(c) or field_export(c, ()) for c in codes}
        ),
        indicio_reviews=CuratedIndicioReviewFiles(curated / "indicios", roster),
        field_checks=CuratedFieldCheckFiles(curated / "campo"),
        indicio_sink=CuratedIndicioReviewerFilesWriter(curated / "indicios"),
        field_sink=CuratedFieldCheckFilesWriter(curated / "campo"),
        transfer_sink=CuratedReviewTransferFiles(curated),
    )


def run(
    use_case: CloseTandaUseCase, codes: tuple[str, ...], dry_run: bool = False
) -> CloseTandaResult:
    return use_case.execute(
        BATCH, codes, DATE, dry_run, {c: f"i{c}" for c in codes}, {c: f"f{c}" for c in codes}
    )


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


def standard_indicios(code: str = INE) -> IndicioBackofficeExport:
    return indicio_export(
        code,
        (
            decision(T2, S_T2, "pc-1", mode="doble", n=1),
            decision(A3, S_A3, "pc-3", mode="doble", n=2),
            decision(A1, S_A1, "pc-2", mode="simple", n=3),
        ),
        regime="transicion",
    )


def standard_fields(code: str = INE) -> FieldCheckExport:
    return field_export(
        code,
        (record(T2, S_T2, "pc-1", IND_T2, 1), record(A1, S_A1, "pc-2", None, 2)),
    )


def test_ca3_escribe_directas_raices_y_traslado_y_reconcilia(tmp_path: Path) -> None:
    use_case = build(tmp_path, indicios={INE: standard_indicios()}, fields={INE: standard_fields()})
    result = run(use_case, (INE,))
    assert result.status == "cerrada"
    (item,) = result.municipalities
    assert (item.direct, item.roots, item.field_direct, item.field_roots) == (1, 2, 1, 1)
    assert item.steps == 2  # A1→T1 y A3→T2
    curated = tmp_path / "curated"
    files = snapshot(curated)
    assert any("/traslados/" in name for name in files)
    reviewed = CuratedIndicioReviewFiles(curated / "indicios", tmp_path / "x.json").reviews(INE)
    ids = {r.tramo_id for r in reviewed.reviews}
    assert ids == {T2, A3, A1}  # ninguna copia aparece como directa sobre T1
    by_id = {r.tramo_id: r for r in reviewed.reviews}
    assert by_id[A1].indicio == IND_A1 and by_id[A1].indicio_sha256 == S_A1
    assert by_id[T2].indicio == IND_T2
    fingerprints = {T1: S_T1, T2: S_T2}
    items = (
        index_reviewable(INE, T1, IND_T1, ()),
        index_reviewable(INE, T2, IND_T2, ()),
    )
    state = reconcile_indicios(INE, items, reviewed, fingerprints)
    assert state.stale_ids() == ()
    assert state.orphans == ()
    statuses = {i.tramo_id: i.status for i in state.indicios}
    assert statuses == {T1: "approved", T2: "approved"}
    assert reviewed.transfers[0].origin_id == A1
    campo = CuratedFieldCheckFiles(curated / "campo").checks(INE)
    assert {c.element_id for c in campo.checks} == {T2, A1}
    assert next(c for c in campo.checks if c.element_id == A1).indicio == IND_A1


def test_ca2_cola_abierta_no_escribe_nada_y_da_recuentos(tmp_path: Path) -> None:
    open_export = indicio_export(
        INE, (decision(T2, S_T2, "pc-1", mode="simple"),), {"una_sola_decision": 2}
    )
    use_case = build(tmp_path, indicios={INE: open_export})
    result = run(use_case, (INE,))
    assert result.status == "cola_abierta"
    assert result.queue == ((INE, (("una_sola_decision", 2),)),)
    assert not (tmp_path / "curated").exists()


def test_ca2_la_cola_abierta_de_un_municipio_frena_a_los_demas(tmp_path: Path) -> None:
    use_case = build(
        tmp_path,
        indicios={
            INE: standard_indicios(),
            OTHER_INE: indicio_export(OTHER_INE, (), {"inconsistente": 1}),
        },
    )
    result = run(use_case, (INE, OTHER_INE))
    assert result.status == "cola_abierta"
    assert [code for code, _ in result.queue] == [OTHER_INE]
    assert not (tmp_path / "curated").exists()


def test_ca6_idempotente_y_ensayo_no_escribe(tmp_path: Path) -> None:
    use_case = build(tmp_path, indicios={INE: standard_indicios()}, fields={INE: standard_fields()})
    dry = run(use_case, (INE,), dry_run=True)
    assert dry.status == "ensayo"
    assert not (tmp_path / "curated").exists()
    assert dry.municipalities[0].steps == 2
    first = run(use_case, (INE,))
    before = snapshot(tmp_path / "curated")
    second = run(use_case, (INE,))
    assert first.status == second.status == "cerrada"
    assert snapshot(tmp_path / "curated") == before
    again = second.municipalities[0]
    assert (again.indicio_files, again.field_files, again.transfer_written) == (0, 0, None)


def test_ca4_la_modalidad_se_comprueba_con_las_raices_que_llegan(tmp_path: Path) -> None:
    clash = indicio_export(
        INE,
        (
            decision(T2, S_T2, "pc-1", what="aprobado", mode="doble", n=1),
            decision(A3, S_A3, "pc-3", what="rechazado", mode="doble", n=2),
        ),
    )
    use_case = build(tmp_path, indicios={INE: clash})
    result = run(use_case, (INE,))
    assert result.status == "fallo"
    assert result.failures[0][0] == INE
    assert T2 not in result.failures[0][1] and A3 not in result.failures[0][1]
    assert not (tmp_path / "curated").exists()


def test_ca5_todo_o_nada_por_tanda(tmp_path: Path) -> None:
    use_case = build(
        tmp_path,
        indicios={INE: standard_indicios(), OTHER_INE: standard_indicios(OTHER_INE)},
        previous={INE: PREVIOUS},  # al otro municipio le falta el índice anterior
    )
    result = run(use_case, (INE, OTHER_INE))
    assert result.status == "fallo"
    assert [code for code, _ in result.failures] == [OTHER_INE]
    assert not (tmp_path / "curated").exists()


def test_ca5_una_raiz_sin_indicio_de_origen_falla(tmp_path: Path) -> None:
    use_case = build(
        tmp_path,
        indicios={INE: standard_indicios()},
        previous={INE: {(A3, S_A3): IND_A3}},  # falta A1
    )
    result = run(use_case, (INE,))
    assert result.status == "fallo"
    assert not (tmp_path / "curated").exists()


def test_ca5_un_fichero_de_traslado_existente_con_otro_contenido_falla(tmp_path: Path) -> None:
    use_case = build(tmp_path, indicios={INE: standard_indicios()})
    sink = CuratedReviewTransferFiles(tmp_path / "curated")
    from parcel_intel.domain.review_transfer import ReviewTransferFile

    other = ReviewTransferFile(
        collection="indicios",
        municipality_code=INE,
        date=DATE,
        origin_criterion="discrepancia_trazados@4",
        target_criterion="discrepancia_trazados@5",
        threshold=0.5,
        commit=None,
        previous_candidates=None,
        transfers=(ReviewTransfer("indicios", A2, IND_A2, S_A2, T1, IND_T1, S_T1, 0.9),),
        no_transfers=(),
    )
    sink.write(other)
    before = snapshot(tmp_path / "curated")
    result = run(use_case, (INE,))
    assert result.status == "fallo"
    assert snapshot(tmp_path / "curated") == before


@pytest.mark.parametrize("missing", ["paquetes", "mapa"])
def test_un_municipio_sin_paquetes_o_con_mapa_roto_falla(tmp_path: Path, missing: str) -> None:
    files = packages(INE)
    if missing == "paquetes":
        deployed: dict[str, MunicipalPackageFiles | None] = {INE: None}
    else:
        deployed = {
            INE: MunicipalPackageFiles(
                index=files.index,
                documents=files.documents,
                sizes={},
                tanda_transfers={"esquema": "otro"},
                tanda_transfers_state="legible",
            )
        }
    use_case = build(tmp_path, indicios={INE: standard_indicios()}, deployed=deployed)
    result = run(use_case, (INE,))
    assert result.status == "fallo"
    assert not (tmp_path / "curated").exists()


def test_los_pasos_de_una_cadena_de_tres_caben_con_la_raiz_mas_profunda(tmp_path: Path) -> None:
    """T1 ← A1, A2: la raíz está en A2 (el más antiguo), así que se escriben A2→A1 y A1→T1."""
    export = indicio_export(INE, (decision(A2, S_A2, "pc-2", mode="simple", n=7),))
    use_case = build(tmp_path, indicios={INE: export})
    result = run(use_case, (INE,))
    assert result.status == "cerrada"
    reviewed = CuratedIndicioReviewFiles(tmp_path / "curated" / "indicios", tmp_path / "x").reviews(
        INE
    )
    assert [(t.origin_id, t.target_id) for t in reviewed.transfers] == [(A2, A1), (A1, T1)]


def test_una_aprobacion_ya_en_curated_con_otra_huella_hace_fallar_la_tanda(tmp_path: Path) -> None:
    """Ruta `STALE_FINAL` (revisor de #1087): una aprobación que ya está en `curated/` con una
    huella distinta de la desplegada deja un tramo caducado tras cerrar; la tanda falla y no
    escribe nada nuevo."""
    curated = tmp_path / "curated"
    stale = IndicioReview(
        tramo_id=T1,
        indicio=IND_T1,
        status="approved",
        reviewed_by="pc-9",
        reviewed_at=WHEN,
        indicio_sha256="ee" * 32,  # no es S_T1, la huella desplegada
    )
    CuratedIndicioReviewerFilesWriter(curated / "indicios").write_reviewer_files(
        INE, [IndicioReviewerFile(reviewer="pc-9", reviews=(stale,))]
    )
    before = snapshot(curated)
    use_case = build(tmp_path, indicios={INE: standard_indicios()}, fields={INE: standard_fields()})
    result = run(use_case, (INE,))
    assert result.status == "fallo"
    assert [(code, message) for code, message in result.failures] == [(INE, STALE_FINAL)]
    assert snapshot(curated) == before
