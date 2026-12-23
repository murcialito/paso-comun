"""Aceptación de la historia #847 (hija B de #838, ADR 0148): las revisiones y comprobaciones de
campo vigentes pasan solas al tramo o candidato nuevo equivalente tras un cambio de criterio.

Todo con fixtures sintéticas y `tmp_path`: `trasladar-revisiones` corre por su composition root
(`build_transfer_reviews_use_case`) sobre ficheros escritos en el temporal, y la publicación usa
los dobles de `tests/application/test_publish_discrepancies.py` (como #871). Nada toca el `data/`
real ni la red. CA8 mide los datos reales del piloto: es `integration` y `fuera_de_ci`."""

# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_candidates import CuratedCandidateReviewFiles
from parcel_intel.adapters.curated_field_checks.files import CuratedFieldCheckFiles
from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.adapters.cut_candidate_files.geojson_writer import report_to_geojson_text
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers import GeoJsonPublishedDiscrepancySink
from parcel_intel.adapters.published_layers.revisable_writer import GeoJsonRevisableIndicioWriter
from parcel_intel.application.transfer_reviews import MunicipalTransferResult
from parcel_intel.cli.main import build_transfer_reviews_use_case
from parcel_intel.domain import indicio_public_review_texts as review_texts
from parcel_intel.domain.candidate_review import (
    CandidateReview,
    StaleCandidateApprovalError,
    candidate_fingerprint,
    check_candidate_approvals_current,
    reconcile,
)
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.field_check import FieldCheck, reconcile_field_checks
from parcel_intel.domain.indicio_package import indicio_fingerprint, reviewable_indicios
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet, reconcile_indicios
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.republication import (
    IndicioWithdrawalCheck,
    PublishedChange,
    check_republication,
)
from parcel_intel.domain.review_transfer import (
    ORIGIN_WITHOUT_REVIEW,
    TARGET_NOT_PUBLISHED,
    TARGET_REPEATED,
    ReviewTransfer,
    transfer_problem,
)
from tests.application.test_publish_discrepancies import _pair, _record, _Reviews, _Setup
from tests.fixtures import traslados as tr
from tests.fixtures.candidatos_revision import generar as cand
from tests.fixtures.indicios_revision import published_file
from tests.fixtures.traslados import NEW_CRITERION, OLD_CRITERION, Spec

pytestmark = pytest.mark.acceptance

INE = tr.INE
REPO = "https://example.invalid/repo"
ALIAS = "revisora-uno"
DISC = f"discrepancias/{INE}.geojson"
SIDE = f"{DISC}.procedencia.json"

# Ids sintéticos: aNN = tramo viejo, bNN = tramo nuevo, iNN = indicio viejo, jNN = nuevo.
A1, A2, A3, A4, A5, A6, A7, A8, A9 = (f"a0000000000000{n:02d}" for n in range(1, 10))
B1, B2, B3, B4, B5, B6, B7, B9 = (f"b0000000000000{n:02d}" for n in (1, 2, 3, 4, 5, 6, 7, 9))
I1, I2, I3, I4, I5, I6, I7, I8, I9 = (f"c0000000000000{n:02d}" for n in range(1, 10))
J1, J2, J3, J5, J6, J7, J9 = (f"d0000000000000{n:02d}" for n in (1, 2, 3, 5, 6, 7, 9))
ORPHAN_BEFORE = "e000000000000001"


# --- Escritura de los ficheros de la pasada ------------------------------------------------


def _write_layer(root: Path, document: dict[str, Any], retired: int = 0) -> None:
    directory = root / "discrepancias"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{INE}.geojson").write_text(json.dumps(document), encoding="utf-8")
    sidecar = {"revision_indicios": {"recuento": {"retirados_por_revision": retired}}}
    (directory / f"{INE}.geojson.procedencia.json").write_text(
        json.dumps(sidecar), encoding="utf-8"
    )


def _indicio_entry(review: IndicioReview) -> dict[str, object]:
    entry: dict[str, object] = {
        "tramo": review.tramo_id,
        "indicio": review.indicio,
        "review": "aprobado" if review.status == "approved" else "rechazado",
        "reviewed_by": review.reviewed_by,
        "reviewed_at": review.reviewed_at.isoformat(),
    }
    if review.indicio_sha256 is not None:
        entry["huella_sha256"] = review.indicio_sha256
    if review.review_note is not None:
        entry["review_note"] = review.review_note
    if review.qualifiers:
        entry["calificativos"] = list(review.qualifiers)
    return entry


def _write_indicio_reviews(curated: Path, reviews: list[IndicioReview]) -> Path:
    directory = curated / "indicios" / INE / "revisiones"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{ALIAS}.json"
    path.write_text(
        json.dumps({"municipio": INE, "revisiones": [_indicio_entry(r) for r in reviews]}),
        encoding="utf-8",
    )
    return path


def _write_candidate_reviews(curated: Path, reviews: list[CandidateReview]) -> Path:
    directory = curated / "candidatos" / INE / "revisiones"
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for r in reviews:
        entry: dict[str, object] = {
            "candidate_id": r.candidate_id,
            "review": "aprobado" if r.status == "approved" else "rechazado",
            "reviewed_by": r.reviewed_by,
            "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        }
        if r.candidate_sha256 is not None:
            entry["candidate_sha256"] = r.candidate_sha256
        if r.review_note is not None:
            entry["review_note"] = r.review_note
        entries.append(entry)
    path = directory / f"{ALIAS}.json"
    path.write_text(json.dumps({"municipio": INE, "revisiones": entries}), encoding="utf-8")
    return path


def _write_checks(curated: Path, checks: list[FieldCheck]) -> Path:
    directory = curated / "campo" / INE
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for c in checks:
        entry: dict[str, object] = {
            "coleccion": c.collection,
            "id": c.element_id,
            "resultado": c.result,
            "mes": c.month,
            "huella_sha256": c.fingerprint,
            "registrado_por": c.checked_by,
            "registrado_en": c.registered_at.isoformat(),
            "registro_id": c.record_id,
        }
        if c.indicio is not None:
            entry["indicio"] = c.indicio
        entries.append(entry)
    path = directory / f"{ALIAS}.json"
    path.write_text(
        json.dumps({"formato": "campo@1", "municipio": INE, "comprobaciones": entries}),
        encoding="utf-8",
    )
    return path


def _write_candidates(
    directory: Path, candidates: list[CutCandidate], criterion: str | None = None
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    report = replace(
        cand.report(), candidates=tuple(sorted(candidates, key=lambda c: c.candidate_id))
    )
    if criterion is not None:
        report = replace(report, discrepancy_criterion_id=criterion)
    (directory / f"{INE}.geojson").write_text(report_to_geojson_text(report), encoding="utf-8")


def _check(collection: str, element_id: str, indicio: str | None, sha: str) -> FieldCheck:
    return FieldCheck(
        collection,  # type: ignore[arg-type]
        element_id,
        "comprobado_en_campo",
        "2026-11",
        sha,
        ALIAS,
        datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
        "0123456789abcdef",
        indicio=indicio,
    )


class _Pass:
    """Una pasada de `trasladar-revisiones` sobre un temporal."""

    def __init__(
        self,
        tmp: Path,
        old: list[Spec],
        new: list[Spec],
        reviews: list[IndicioReview] | None = None,
        *,
        old_revisable: list[Spec] | None = None,
        old_candidates: list[CutCandidate] | None = None,
        new_candidates: list[CutCandidate] | None = None,
        candidate_reviews: list[CandidateReview] | None = None,
        checks: list[FieldCheck] | None = None,
        old_document: dict[str, Any] | None = None,
    ) -> None:
        self.curated = tmp / "curated"
        self.curated.mkdir(parents=True, exist_ok=True)
        self.old_items = tr.items(old_revisable or old, OLD_CRITERION)
        self.new_items = tr.items(new, NEW_CRITERION)
        _write_layer(
            tmp / "antes",
            old_document or tr.document(old, OLD_CRITERION),
            len(old_revisable) - len(old) if old_revisable else 0,
        )
        if old_revisable is not None:
            (tmp / "antes_rev").mkdir()
            (tmp / "antes_rev" / f"{INE}.geojson").write_text(
                json.dumps(tr.document(old_revisable, OLD_CRITERION)), encoding="utf-8"
            )
        _write_layer(tmp / "nuevo", tr.document(new, NEW_CRITERION))
        self.review_file = _write_indicio_reviews(self.curated, reviews or [])
        self.review_bytes = self.review_file.read_bytes()
        if candidate_reviews is not None:
            _write_candidate_reviews(self.curated, candidate_reviews)
        if checks is not None:
            _write_checks(self.curated, checks)
        if old_candidates is not None:
            _write_candidates(tmp / "cand_antes", old_candidates, OLD_CRITERION)
        if new_candidates is not None:
            _write_candidates(tmp / "cand_nuevo", new_candidates)
        use_case = build_transfer_reviews_use_case(
            curated_dir=self.curated,
            previous_published=tmp / "antes",
            previous_revisables=tmp / "antes_rev",
            new_published=tmp / "nuevo",
            new_revisables=tmp / "nuevo_rev",
            previous_candidates=tmp / "cand_antes" if old_candidates is not None else None,
            new_candidates=tmp / "cand_nuevo" if new_candidates is not None else None,
            date="2026-12-21",
            commit="0" * 40,
        )
        (self.result,) = use_case.execute([INE])
        assert self.result.outcome != "fallo", self.result.error

    @property
    def outcome(self) -> MunicipalTransferResult:
        return self.result

    def file(self, collection: str) -> dict[str, Any]:
        (path,) = (self.curated / collection / INE / "traslados").iterdir()
        document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return document

    def reasons(self, collection: str = "indicios") -> dict[str, tuple[str, list[str]]]:
        return {
            n["origen"]: (n["motivo"], n["relacionados"])
            for n in self.file(collection)["sin_traslado"]
        }

    def new_state(self) -> Any:
        reviews = CuratedIndicioReviewFiles(
            self.curated / "indicios", self.curated / "candidatos" / "revisoras.json"
        ).reviews(INE)
        return reconcile_indicios(INE, self.new_items, reviews)


def _by_id(state: Any) -> dict[str, Any]:
    return {i.tramo_id: i for i in state.indicios}


# --- Publicación (dobles de #871) ----------------------------------------------------------

PAIRS = [_pair(INE, _record(), _record("00000000000000b2", offset=300.0))]


def _publish(root: Path, reviews: Any = None) -> Any:
    sink = GeoJsonPublishedDiscrepancySink(root / "site", REPO)
    writer = GeoJsonRevisableIndicioWriter(root / "revisables")
    setup = _Setup(PAIRS, reviews=reviews, sink=sink, revisables=writer)
    result = setup.use_case.execute([INE])
    return result


def _published(root: Path) -> dict[str, dict[str, Any]]:
    document = json.loads((root / "site" / DISC).read_text(encoding="utf-8"))
    return {f["id"]: f for f in document["features"]}


@pytest.fixture
def approved_texts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        review_texts,
        "INDICIO_PUBLIC_REVIEW_TEXT_VALIDATION",
        TextValidation(
            datetime(2026, 12, 9).date(),
            "https://example.invalid/sintetico",
            review_texts.compute_indicio_public_review_text_hash(),
        ),
    )


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Publicación sin revisiones: sus tramos son los «nuevos» de la publicación."""
    root = tmp_path_factory.mktemp("h847") / "base"
    assert _publish(root).failures == ()
    file = PublishedIndicioFileReader(root / "site").read(INE)
    assert file is not None
    return {"root": root, "items": reviewable_indicios(file)}


def _transfer_to(item: Any, origin: str = A1, indicio: str = I1) -> ReviewTransfer:
    return ReviewTransfer(
        "indicios", origin, indicio, "1" * 64, item.tramo_id, item.indicio,
        indicio_fingerprint(item), 1.0,
    )  # fmt: skip


def _old_review(status: str = "approved", **changes: Any) -> IndicioReview:
    review = IndicioReview(
        tramo_id=A1,
        indicio=I1,
        status=status,  # type: ignore[arg-type]
        reviewed_by=ALIAS,
        reviewed_at=datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
        indicio_sha256="1" * 64 if status == "approved" else None,
        review_note="Motivo del rechazo." if status == "rejected" else None,
    )
    return replace(review, **changes) if changes else review


# --- CA1 -------------------------------------------------------------------------------------


def test_ca1_aprobacion_vigente_se_traslada_y_el_original_no_cambia(tmp_path: Path) -> None:
    """CA1. Dado un tramo publicado `@3` con una aprobación vigente (su huella es la del tramo publicado) y un único tramo `@4` con el indicio anterior en `ids_anteriores`, el mismo tipo, la misma vía y un solape ≥ 0,5, cuando se corre `trasladar-revisiones`, entonces se escribe una entrada en `curated/indicios/<ine>/traslados/`. Al publicar, el tramo nuevo sale aprobado, con la marca pública del ADR 0129 y los mismos calificativos. El fichero de revisiones original no cambia ni un byte."""
    old = [Spec(A1, I1, (0.0, 1.0))]
    new = [Spec(B1, J1, (0.1, 1.0), previous=(I1,))]
    (old_item,) = tr.items(old)
    approval = tr.review(old_item, qualifiers=("desplazado_transitable",))
    run = _Pass(tmp_path, old, new, [approval])
    document = run.file("indicios")
    assert document["metodo"] == "traslado_revision@1"
    assert (document["criterio_origen"], document["criterio_destino"]) == (
        OLD_CRITERION,
        NEW_CRITERION,
    )
    assert document["umbral_solape"] == 0.5
    assert document["procedencia"]["commit_site_datos"] == "0" * 40
    (entry,) = document["traslados"]
    (new_item,) = run.new_items
    assert entry == {
        "origen": A1,
        "origen_indicio": I1,
        "huella_origen": indicio_fingerprint(old_item),
        "destino": B1,
        "destino_indicio": J1,
        "huella_destino": indicio_fingerprint(new_item),
        "solape": 0.9,
    }
    assert document["sin_traslado"] == []
    # Al resolver, el tramo nuevo sale aprobado con los mismos calificativos y sin huérfanas.
    state = run.new_state()
    reviewed = _by_id(state)[B1]
    assert reviewed.status == "approved"
    assert reviewed.qualifiers == ("desplazado_transitable",)
    assert reviewed.transferred and state.orphans == ()
    # El fichero de revisiones no cambia ni un byte.
    assert run.review_file.read_bytes() == run.review_bytes


def test_ca1_al_publicar_sale_la_marca_del_adr_0129(
    base: dict[str, Any], tmp_path: Path, approved_texts: None
) -> None:
    """CA1 (publicación). El tramo de destino sale con la misma marca `revision` que si se hubiera aprobado directamente."""
    target = base["items"][0]
    transferred = IndicioReviewSet((_old_review(),), transfers=(_transfer_to(target),))
    assert _publish(tmp_path / "t", _Reviews(transferred)).failures == ()
    direct = IndicioReviewSet(
        (
            IndicioReview(
                target.tramo_id, target.indicio, "approved", ALIAS,
                datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
                indicio_sha256=indicio_fingerprint(target),
            ),
        )
    )  # fmt: skip
    assert _publish(tmp_path / "d", _Reviews(direct)).failures == ()
    by_transfer = _published(tmp_path / "t")[target.tramo_id]
    by_direct = _published(tmp_path / "d")[target.tramo_id]
    assert by_transfer["properties"]["revision"]["estado"] == "revisado"
    assert by_transfer == by_direct


def test_ca1_retirado_por_rechazo_se_traslada_y_no_vuelve_al_mapa(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA1 (nota de #868). Un tramo `@3` retirado por rechazo, con un único `@4` equivalente, se traslada y el `@4` no sale en `site/datos`. El lado anterior lee lo publicado más lo retirado (`RevisableIndicioFileReader`)."""
    old_revisable = [Spec(A1, I1, (0.0, 1.0)), Spec(A2, I2, (0.0, 1.0))]
    old_published = [Spec(A2, I2, (0.0, 1.0))]  # A1 retirado por su rechazo vigente
    new = [Spec(B1, J1, (0.0, 1.0), previous=(I1,)), Spec(B2, J2, (0.0, 1.0), previous=(I2,))]
    retired = tr.items(old_revisable)[0]
    rejection = tr.review(retired, status="rejected", note="Camino cortado comprobado.")
    run = _Pass(tmp_path / "pasada", old_published, new, [rejection], old_revisable=old_revisable)
    (entry,) = run.file("indicios")["traslados"]
    assert (entry["origen"], entry["destino"]) == (A1, B1)
    reviewed = _by_id(run.new_state())[B1]
    assert reviewed.status == "rejected"
    assert reviewed.used[0].review_note == "Camino cortado comprobado."
    # Publicación: el destino de un rechazo trasladado no sale en site/datos.
    target = base["items"][1]
    moved = IndicioReviewSet((_old_review("rejected"),), transfers=(_transfer_to(target),))
    result = _publish(tmp_path / "pub", _Reviews(moved))
    assert result.failures == ()
    assert target.tramo_id not in _published(tmp_path / "pub")


# --- CA2 -------------------------------------------------------------------------------------


def test_ca2_casos_que_no_se_trasladan_con_su_motivo(tmp_path: Path) -> None:
    """CA2. Casos que no se trasladan. Cada uno queda en `sin_traslado` con su motivo cerrado, y la revisión sigue huérfana como hoy:
    - 1→n (dos tramos nuevos casan con uno viejo): `ambiguo_varios_destinos`.
    - n→1 (dos tramos viejos revisados casan con uno nuevo): `ambiguo_varios_origenes`.
    - Ningún candidato: `sin_pareja`.
    - Solape < 0,5: `solape_insuficiente`.
    - Distinto tipo: `tipo_distinto`.
    - Distinta vía: `via_distinta`."""
    old = [
        Spec(A1, I1, (0.0, 1.0)),
        Spec(A2, I2, (0.0, 1.0)),
        Spec(A3, I2, (0.1, 1.0)),
        Spec(A4, I4, (0.0, 1.0)),
        Spec(A5, I5, (0.0, 1.0)),
        Spec(A6, I6, (0.0, 1.0)),
        Spec(A7, I7, (0.0, 1.0)),
    ]
    new = [
        Spec(B1, J1, (0.0, 1.0), previous=(I1,)),
        Spec(B2, J1, (0.2, 1.0), previous=(I1,)),
        Spec(B3, J2, (0.0, 1.0), previous=(I2,)),
        Spec(B5, J5, (0.8, 2.0), previous=(I5,)),
        Spec(B6, J6, (0.0, 1.0), kind="ausente_en_fuente", previous=(I6,)),
        Spec(B7, J7, (0.0, 1.0), via=tr.OTHER_VIA, previous=(I7,)),
    ]
    reviews = [tr.review(i) for i in tr.items(old)]
    run = _Pass(tmp_path, old, new, reviews)
    assert run.file("indicios")["traslados"] == []
    assert run.reasons() == {
        A1: ("ambiguo_varios_destinos", [B1, B2]),
        A2: ("ambiguo_varios_origenes", [B3]),
        A3: ("ambiguo_varios_origenes", [B3]),
        A4: ("sin_pareja", []),
        A5: ("solape_insuficiente", []),
        A6: ("tipo_distinto", []),
        A7: ("via_distinta", []),
    }
    # La revisión sigue huérfana como hoy.
    state = run.new_state()
    assert {o.review.tramo_id for o in state.orphans} == {A1, A2, A3, A4, A5, A6, A7}
    assert all(i.status == "proposed" for i in state.indicios)


# --- CA3 -------------------------------------------------------------------------------------


def test_ca3_caducada_o_huerfana_no_se_traslada_y_un_rechazo_vigente_si(tmp_path: Path) -> None:
    """CA3. Dada una revisión caducada (huella distinta de la del tramo publicado) o ya huérfana antes del cambio, entonces no se traslada (`no_vigente`). Un rechazo vigente se traslada con su nota."""
    old = [Spec(A8, I8, (0.0, 1.0)), Spec(A9, I9, (0.0, 1.0))]
    new = [Spec(B9, J9, (0.0, 1.0), previous=(I9,))]
    stale_item, rejected_item = tr.items(old)
    stale = tr.review(stale_item, sha="7" * 64)
    rejected = tr.review(rejected_item, status="rejected", note="Valla nueva sin paso.")
    orphan = replace(tr.review(stale_item), tramo_id=ORPHAN_BEFORE, indicio=ORPHAN_BEFORE)
    run = _Pass(tmp_path, old, new, [stale, rejected, orphan])
    (entry,) = run.file("indicios")["traslados"]
    assert (entry["origen"], entry["destino"]) == (A9, B9)
    assert run.reasons() == {A8: ("no_vigente", []), ORPHAN_BEFORE: ("no_vigente", [])}
    reviewed = _by_id(run.new_state())[B9]
    assert reviewed.status == "rejected"
    assert reviewed.used[0].review_note == "Valla nueva sin paso."


# --- CA4 -------------------------------------------------------------------------------------


def test_ca4_trasladada_caduca_si_el_destino_cambia_y_la_directa_posterior_prevalece() -> None:
    """CA4. Dado un tramo trasladado que vuelve a cambiar (huella distinta de `huella_destino`), entonces la revisión queda caducada, como cualquier otra. Una revisión directa posterior sobre el tramo nuevo prevalece por persona (la última fecha, `_latest_per_person`)."""
    (target,) = tr.items([Spec(B1, J1, (0.0, 1.0), previous=(I1,))], NEW_CRITERION)
    transfer = _transfer_to(target)
    assert (
        _by_id(
            reconcile_indicios(
                INE, (target,), IndicioReviewSet((_old_review(),), transfers=(transfer,))
            )
        )[B1].status
        == "approved"
    )
    # El destino vuelve a cambiar: la trasladada caduca.
    (changed,) = tr.items([Spec(B1, J1, (0.0, 1.1), previous=(I1,))], NEW_CRITERION)
    stale = _by_id(
        reconcile_indicios(
            INE, (changed,), IndicioReviewSet((_old_review(),), transfers=(transfer,))
        )
    )[B1]
    assert stale.status == "stale"
    # Una directa posterior de la misma persona prevalece; una anterior, no.
    later = tr.review(target, status="rejected", at="2026-12-10T10:00:00+01:00")
    earlier = tr.review(target, status="rejected", at="2026-12-01T10:00:00+01:00")
    for direct, expected in ((later, "rejected"), (earlier, "approved")):
        state = reconcile_indicios(
            INE, (target,), IndicioReviewSet((_old_review(), direct), transfers=(transfer,))
        )
        assert _by_id(state)[B1].status == expected
        assert state.orphans == ()


# --- CA5 -------------------------------------------------------------------------------------


def test_ca5_candidatos_y_comprobaciones_de_campo_viajan(tmp_path: Path) -> None:
    """CA5. Con la misma regla y el mismo fichero (colección `candidatos`):
    - Un candidato aprobado cuyo tramo cambia, con un único candidato nuevo del mismo trazado y un solape mutuo ≥ 0,5, se traslada.
    - Un candidato cuyo id no cambia no necesita traslado.
    - Las comprobaciones de campo (`curated/campo`, ADR 0123) de un tramo o de un candidato trasladado viajan con él (solo resultado y mes)."""
    moved_old = tr.candidate("VP-SINT-1", 0, 0, 200)
    moved_new = tr.candidate("VP-SINT-1", 0, 0.5, 190)
    same = tr.candidate("VP-SINT-2", 0, 500, 120)
    assert moved_old.candidate_id != moved_new.candidate_id
    approvals = [
        CandidateReview(
            c.candidate_id, "approved", reviewed_by=ALIAS,
            reviewed_at=datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
            candidate_sha256=candidate_fingerprint(c),
        )
        for c in (moved_old, same)
    ]  # fmt: skip
    old = [Spec(A1, I1, (0.0, 1.0))]
    new = [Spec(B1, J1, (0.0, 1.0), previous=(I1,))]
    (old_item,) = tr.items(old)
    checks = [
        _check("indicios", A1, I1, indicio_fingerprint(old_item)),
        _check("candidatos", moved_old.candidate_id, None, candidate_fingerprint(moved_old)),
    ]
    run = _Pass(
        tmp_path,
        old,
        new,
        [],
        old_candidates=[moved_old, same],
        new_candidates=[moved_new, same],
        candidate_reviews=approvals,
        checks=checks,
    )
    document = run.file("candidatos")
    (entry,) = document["traslados"]
    assert (entry["origen"], entry["destino"]) == (moved_old.candidate_id, moved_new.candidate_id)
    assert "origen_indicio" not in entry and entry["solape"] >= 0.5
    assert document["sin_traslado"] == []  # el que no cambia de id no aparece
    # El candidato nuevo sale aprobado y ninguna revisión queda huérfana.
    reviews = CuratedCandidateReviewFiles(run.curated / "candidatos").reviews(INE)
    report = replace(
        cand.report(), candidates=tuple(sorted((moved_new, same), key=lambda c: c.candidate_id))
    )
    state = reconcile(report, reviews)
    assert {c.candidate.candidate_id for c in state.candidates if c.status == "approved"} == {
        moved_new.candidate_id,
        same.candidate_id,
    }
    assert state.orphans == ()
    # Las comprobaciones de campo viajan con el tramo y con el candidato (resultado y mes).
    field = CuratedFieldCheckFiles(run.curated / "campo").checks(INE)
    field_state = reconcile_field_checks(INE, run.new_items, report.candidates, field)
    current = {(e.collection, e.element_id): e.current() for e in field_state.elements}
    for key in (("indicios", B1), ("candidatos", moved_new.candidate_id)):
        (moved,) = current[key]
        assert (moved.result, moved.month) == ("comprobado_en_campo", "2026-11")
    assert field_state.orphans == ()


# --- CA6 -------------------------------------------------------------------------------------


def _write_transfer_file(curated: Path, document: dict[str, Any]) -> None:
    directory = curated / INE / "traslados"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "2026-12-21-discrepancia_trazados-v4.json").write_text(
        json.dumps(document), encoding="utf-8"
    )


def test_ca6_traslado_no_valido_falla_el_municipio_con_mensaje_fijo(
    base: dict[str, Any], tmp_path: Path
) -> None:
    """CA6. Dada una entrada de `traslados` que no valida (origen sin revisión, destino no publicado, huella mal formada, destino repetido, motivo desconocido), entonces publicar falla en ese municipio con un mensaje fijo, sin repetir valores."""
    a = base["items"][0]
    good = _transfer_to(a)
    unpublished = replace(good, target_id="f000000000000001")
    cases = {
        ORIGIN_WITHOUT_REVIEW: IndicioReviewSet((), transfers=(good,)),
        TARGET_NOT_PUBLISHED: IndicioReviewSet((_old_review(),), transfers=(unpublished,)),
        TARGET_REPEATED: IndicioReviewSet(
            (_old_review(), replace(_old_review(), tramo_id=A2)),
            transfers=(good, replace(good, origin_id=A2)),
        ),
    }
    for message, reviews in cases.items():
        result = _publish(tmp_path / str(len(message)), _Reviews(reviews))
        (failure,) = result.failures
        assert failure.reason.endswith(message)
        for value in (A1, a.tramo_id, "f000000000000001"):
            assert value not in failure.reason
    # Huella mal formada y motivo desconocido: los rechaza el lector, con un mensaje fijo.
    roster = tmp_path / "revisoras.json"
    valid = {
        "metodo": "traslado_revision@1", "municipio": INE, "coleccion": "indicios",
        "fecha": "2026-12-21", "criterio_origen": OLD_CRITERION, "criterio_destino": NEW_CRITERION,
        "umbral_solape": 0.5,
        "procedencia": {"commit_site_datos": None, "candidatos_anteriores": None},
        "traslados": [{
            "origen": A1, "origen_indicio": I1, "huella_origen": "1" * 64,
            "destino": a.tramo_id, "destino_indicio": a.indicio,
            "huella_destino": indicio_fingerprint(a), "solape": 1.0,
        }],
        "sin_traslado": [],
    }  # fmt: skip
    bad_hash = json.loads(json.dumps(valid))
    bad_hash["traslados"][0]["huella_destino"] = "SECRETO-NO-HEX"
    bad_reason = json.loads(json.dumps(valid))
    bad_reason["sin_traslado"] = [{"origen": A2, "motivo": "SECRETO-MOTIVO", "relacionados": []}]
    for name, document, expected in (
        ("hash", bad_hash, "huella está mal formada"),
        ("reason", bad_reason, "motivo de sin_traslado es desconocido"),
    ):
        curated = tmp_path / name / "indicios"
        _write_transfer_file(curated, document)
        result = _publish(tmp_path / f"pub-{name}", CuratedIndicioReviewFiles(curated, roster))
        (failure,) = result.failures
        assert expected in failure.reason
        assert "SECRETO" not in failure.reason


# --- CA7 -------------------------------------------------------------------------------------


def test_ca7_el_ensayo_solo_cambia_bloques_revision_y_pasa_la_lista_blanca(
    base: dict[str, Any], tmp_path: Path, approved_texts: None
) -> None:
    """CA7. Dado un municipio con traslados, cuando `republicar-decisiones` (ADR 0146) ensaya la publicación, entonces el diff solo cambia bloques `revision`/`campo` y pasa la lista blanca. Ningún workflow ni comando del repo privado escribe traslados."""
    a, b = base["items"]
    before = base["root"] / "site"
    reviews = IndicioReviewSet(
        (_old_review(), _old_review("rejected", tramo_id=A2, indicio=I2)),
        transfers=(_transfer_to(a), _transfer_to(b, A2, I2)),
    )
    assert _publish(tmp_path, _Reviews(reviews)).failures == ()
    after = tmp_path / "site"
    old_features = _published(base["root"])
    new_features = _published(tmp_path)
    # Solo cambia el bloque `revision` de `a` y `b` sale por su rechazo trasladado.
    assert set(new_features) == {a.tramo_id}
    changed = dict(new_features[a.tramo_id]["properties"])
    assert changed.pop("revision")["estado"] == "revisado"
    previous = dict(old_features[a.tramo_id]["properties"])
    # El aviso de imágenes de un tramo revisado (#871 CA4) va con la marca de revisión.
    images, old_images = changed.pop("imagenes_comparacion"), previous.pop("imagenes_comparacion")
    assert {k: v for k, v in images.items() if k != "aviso"} == {
        k: v for k, v in old_images.items() if k != "aviso"
    }
    assert changed == previous
    revisable = tuple((i.tramo_id, indicio_fingerprint(i)) for i in base["items"])
    check = IndicioWithdrawalCheck(revisable, frozenset({b.tramo_id}), 0, 1)
    changes = [
        PublishedChange(path, (before / path).read_bytes(), (after / path).read_bytes())
        for path in (DISC, SIDE)
    ]
    verdict = check_republication(INE, changes, False, check)
    assert (verdict.allowed, verdict.reason) == (True, None)
    # Solo el comando local escribe traslados: ningún workflow lo lanza.
    root = Path(__file__).resolve().parents[2]
    for workflow in (root / ".github" / "workflows").glob("*.y*ml"):
        assert "trasladar-revisiones" not in workflow.read_text(encoding="utf-8")
    assert re.search(
        r"CuratedReviewTransferFiles\(",
        (root / "src/parcel_intel/cli/main.py").read_text(encoding="utf-8"),
    )


# --- CA8 -------------------------------------------------------------------------------------


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca8_informe_por_municipio_y_coleccion_con_datos_locales(tmp_path: Path) -> None:
    """CA8. [integración, datos locales] Con las revisiones de `curated/` (exportadas del backoffice antes de regenerar) y la regeneración de la hija A (#846), el informe del desarrollador da por municipio y colección cuántas se trasladan y cuántas no, por motivo, sin identificadores.

    Necesita la pasada local del fundador: `site/datos` y la colección revisable de antes, la
    publicación `@4` en un temporal (`TRASLADO_NUEVO`, con `discrepancias/` y `revisables/`) y la
    copia de los candidatos anteriores (`TRASLADO_CANDIDATOS_ANTERIORES`). Escribe los traslados
    en un `curated/` copiado al temporal, nunca en el real."""
    import os
    import shutil

    root = Path(__file__).resolve().parents[2]
    new = os.environ.get("TRASLADO_NUEVO")
    previous_candidates = os.environ.get("TRASLADO_CANDIDATOS_ANTERIORES")
    if not new or not (root / "site" / "datos" / "discrepancias").is_dir():
        pytest.skip("pasada local: define TRASLADO_NUEVO (y TRASLADO_CANDIDATOS_ANTERIORES)")
    curated = tmp_path / "curated"
    shutil.copytree(root / "curated", curated)
    use_case = build_transfer_reviews_use_case(
        curated_dir=curated,
        previous_published=root / "site" / "datos",
        previous_revisables=root / "data" / "derived" / "discrepancias" / "revisables",
        new_published=Path(new),
        new_revisables=Path(new) / "revisables",
        previous_candidates=Path(previous_candidates) if previous_candidates else None,
        new_candidates=root / "data" / "derived" / "candidatos" / "interno",
        date="2026-12-21",
        commit=None,
    )
    from parcel_intel.cli.main import AMBITO_HITO_INE

    for result in use_case.execute(list(AMBITO_HITO_INE)):
        assert result.outcome != "fallo", result.error
        for summary in result.summaries():
            line = (
                f"{result.municipality_code} {summary.collection}: {summary.transferred} "
                f"trasladadas, {summary.not_transferred} no ({dict(summary.by_reason)})"
            )
            assert not re.search(r"[0-9a-f]{16}", line)
            print(line)


def test_ca2_feature_unida_con_solo_rechazos_heredados_no_se_traslada(tmp_path: Path) -> None:
    """CA2 (limitación del ADR 0148, features unidas de #759). Un tramo viejo unido cuya única decisión vigente es un rechazo heredado de otro origen no genera traslado: queda en `sin_traslado` como `ambiguo_varios_origenes` y la publicación no falla por `origen sin revisión`."""
    old = [Spec(A1, I1, (0.0, 1.0))]
    new = [Spec(B1, J1, (0.0, 1.0), previous=(I1,))]
    document = tr.document(old, OLD_CRITERION)
    document["features"][0]["properties"]["union"] = {
        "origenes": [
            {"tramo": A1, "indicio": I1, "huella_sha256": "3" * 64},
            {"tramo": A2, "indicio": I2, "huella_sha256": "4" * 64},
        ]
    }
    (unioned,) = reviewable_indicios(published_file(document))
    inherited = replace(
        tr.review(unioned, status="rejected", note="Rechazo del otro origen."),
        tramo_id=A2,
        indicio=I2,
    )
    run = _Pass(tmp_path, old, new, [inherited], old_document=document)
    file = run.file("indicios")
    assert file["traslados"] == []
    assert run.reasons() == {A1: ("ambiguo_varios_origenes", [])}


# --- Enmienda del 2026-12-23 (ADR 0148 §1 y §4): mismo id, otra huella ------------------------


def _same_id_pass(tmp_path: Path, *, same_evidence: bool) -> tuple[Any, CutCandidate, CutCandidate]:
    old = tr.candidate("VP-SINT-3", 0, 0, 200)
    new = old if same_evidence else replace(old, confidence=0.7)
    assert new.candidate_id == old.candidate_id
    assert (candidate_fingerprint(new) == candidate_fingerprint(old)) is same_evidence
    approval = CandidateReview(
        old.candidate_id, "approved", reviewed_by=ALIAS,
        reviewed_at=datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
        candidate_sha256=candidate_fingerprint(old),
    )  # fmt: skip
    run = _Pass(
        tmp_path,
        [Spec(A1, I1, (0.0, 1.0))],
        [Spec(A1, I1, (0.0, 1.0))],
        [],
        old_candidates=[old],
        new_candidates=[new],
        candidate_reviews=[approval],
    )
    return run, old, new


def test_ca5_candidato_que_conserva_el_id_con_otra_huella_se_traslada_y_publica_vigente(
    tmp_path: Path,
) -> None:
    """CA5 (enmienda 2026-12-23). Un candidato que conserva el id con evidencia algo distinta y una aprobación vigente sobre la huella anterior (`@3`) se traslada 1→1 con las huellas de origen y destino; tras el traslado la aprobación está vigente y la publicación no encuentra caducadas."""
    run, old, new = _same_id_pass(tmp_path, same_evidence=False)
    (entry,) = run.file("candidatos")["traslados"]
    assert entry["origen"] == entry["destino"] == old.candidate_id
    assert entry["huella_origen"] == candidate_fingerprint(old)
    assert entry["huella_destino"] == candidate_fingerprint(new)
    reviews = CuratedCandidateReviewFiles(run.curated / "candidatos").reviews(INE)
    report = replace(cand.report(), candidates=(new,))
    state = reconcile(report, reviews)
    assert [c.status for c in state.candidates] == ["approved"]
    assert not state.stale_ids() and state.orphans == ()
    assert (
        transfer_problem(tuple(reviews.transfers), {new.candidate_id: None}, {old.candidate_id})
        is None
    )


def test_ca5_candidato_con_el_mismo_id_y_la_misma_huella_no_se_traslada(tmp_path: Path) -> None:
    """CA5 (enmienda 2026-12-23). Mismo id y misma huella: no hay traslado y la aprobación sigue vigente."""
    run, _, _ = _same_id_pass(tmp_path, same_evidence=True)
    assert run.outcome.outcome == "sin_cambios"


def test_ca6_huerfana_listada_en_sin_traslado_no_bloquea_y_la_no_listada_si(
    tmp_path: Path,
) -> None:
    """CA6 (enmienda 2026-12-23). Una revisión huérfana de candidato cuyo id figura en el `sin_traslado` de un traslado de candidatos no bloquea la publicación (con su motivo cerrado); una huérfana que no está en ningún `sin_traslado` sigue bloqueando."""
    gone = tr.candidate("VP-SINT-4", 0, 0, 200)
    same = tr.candidate("VP-SINT-5", 0, 500, 120)
    unlisted = tr.candidate("VP-SINT-6", 0, 900, 120)
    approvals = [
        CandidateReview(
            c.candidate_id, "approved", reviewed_by=ALIAS,
            reviewed_at=datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
            candidate_sha256=candidate_fingerprint(c),
        )
        for c in (gone, unlisted)
    ]  # fmt: skip
    run = _Pass(
        tmp_path,
        [Spec(A1, I1, (0.0, 1.0))],
        [Spec(A1, I1, (0.0, 1.0))],
        [],
        old_candidates=[gone, same],
        new_candidates=[same],
        candidate_reviews=approvals[:1],
    )
    assert run.reasons("candidatos") == {gone.candidate_id: ("sin_pareja", [])}
    report = replace(cand.report(), candidates=(same,))
    reviews = CuratedCandidateReviewFiles(run.curated / "candidatos").reviews(INE)
    state = reconcile(report, reviews)
    assert [r.candidate_id for r, _ in state.listed_orphans()] == [gone.candidate_id]
    assert state.listed_orphans()[0][1] == "sin_pareja"
    check_candidate_approvals_current(state)  # no lanza
    # La misma situación con una huérfana que ningún traslado lista.
    extra = replace(reviews, reviews=reviews.reviews + (approvals[1],))
    with pytest.raises(StaleCandidateApprovalError) as raised:
        check_candidate_approvals_current(reconcile(report, extra))
    assert raised.value.orphan_ids == (unlisted.candidate_id,)
