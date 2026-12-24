"""Caso de uso de la importación de decisiones de indicios (historia #566)."""

from collections.abc import Sequence
from datetime import UTC, datetime

from parcel_intel.application.import_indicio_decisions import (
    FailedEntry,
    FailedMunicipality,
    ImportCounts,
    ImportIndicioDecisionsUseCase,
)
from parcel_intel.domain.candidate_review import ReviewerRoster
from parcel_intel.domain.indicio_backoffice_export import (
    INDICIO_NOT_EXPORTED_REASONS,
    ExportedIndicioDecision,
    IndicioBackofficeExport,
    IndicioExportSummary,
    IndicioReviewerFile,
    InvalidIndicioExportError,
)
from parcel_intel.domain.indicio_package import PublishedIndicioFile
from parcel_intel.domain.indicio_review import IndicioReview, IndicioReviewSet
from parcel_intel.domain.review_transfer import ReviewTransfer
from parcel_intel.ports.errors import (
    IndicioExportFileError,
    IndicioReviewFileError,
    IndicioReviewSinkError,
    PublishedIndicioFileError,
)
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    INDICIO_AB,
    INE,
    fingerprint_of,
    published_file,
)

A, B = "revisora-sintetica-a", "revisora-sintetica-b"
T9 = datetime(2026, 12, 1, 9, tzinfo=UTC)
T10 = datetime(2026, 12, 1, 10, tzinfo=UTC)
T11 = datetime(2026, 12, 1, 11, tzinfo=UTC)
EXPORTED = datetime(2026, 12, 1, 12, tzinfo=UTC)
NO_EXPORTED = tuple((r, 0) for r in INDICIO_NOT_EXPORTED_REASONS)


def _decision(
    tramo: str,
    who: str,
    at: datetime,
    value: str = "aprobado",
    sha: str | None = None,
    mode: str = "doble",
) -> ExportedIndicioDecision:
    return ExportedIndicioDecision(
        tramo,
        sha or fingerprint_of(tramo),
        value,  # type: ignore[arg-type]
        who,
        at,
        "d00000000000000" + str(len(who) % 10),
        mode,  # type: ignore[arg-type]
    )


def _export(
    *decisions: ExportedIndicioDecision, code: str = INE, regime: str = "doble"
) -> IndicioBackofficeExport:
    tramos = len({d.tramo_id for d in decisions})
    return IndicioBackofficeExport(
        code,
        EXPORTED,
        regime,  # type: ignore[arg-type]
        decisions,
        IndicioExportSummary(tramos, tramos, len(decisions), NO_EXPORTED),
    )


DOUBLE = _export(_decision(ID_A, A, T9), _decision(ID_A, B, T10))


class _Exports:
    def __init__(self, by_entry: dict[str, IndicioBackofficeExport | Exception]) -> None:
        self.by_entry = by_entry

    def read(self, entry: str) -> IndicioBackofficeExport:
        value = self.by_entry[entry]
        if isinstance(value, Exception):
            raise value
        return value


class _Published:
    def __init__(self, value: PublishedIndicioFile | None | Exception) -> None:
        self.value = value

    def read(self, municipality_code: str) -> PublishedIndicioFile | None:
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class _Reviews:
    def __init__(self, value: IndicioReviewSet | Exception | None = None) -> None:
        self.value = value or IndicioReviewSet(roster=ReviewerRoster((A, B)))

    def reviews(self, municipality_code: str) -> IndicioReviewSet:
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


class _Sink:
    def __init__(self, error: Exception | None = None) -> None:
        self.written: list[tuple[str, tuple[IndicioReviewerFile, ...]]] = []
        self.error = error

    def write_reviewer_files(
        self, municipality_code: str, files: Sequence[IndicioReviewerFile]
    ) -> None:
        if self.error is not None:
            raise self.error
        self.written.append((municipality_code, tuple(files)))


def _use_case(
    exports: _Exports,
    published: _Published | None = None,
    reviews: _Reviews | None = None,
    sink: _Sink | None = None,
) -> tuple[ImportIndicioDecisionsUseCase, _Sink]:
    sink = sink or _Sink()
    return (
        ImportIndicioDecisionsUseCase(
            exports, published or _Published(published_file()), reviews or _Reviews(), sink
        ),
        sink,
    )


def _prior(who: str, at: datetime, status: str = "approved", tramo: str = ID_A) -> IndicioReview:
    return IndicioReview(
        tramo,
        INDICIO_AB,
        status,  # type: ignore[arg-type]
        who,
        at,
        fingerprint_of(tramo) if status == "approved" else None,
        None if status == "approved" else "Motivo en el registro privado del backoffice.",
    )


def test_importa_y_cuenta() -> None:
    use_case, sink = _use_case(_Exports({"e": DOUBLE}))
    result = use_case.execute([INE], ["e"])
    assert result.ok()
    (item,) = result.imported
    assert (item.decisions, item.files_written, item.warnings) == (2, 2, ())
    assert item.counts == ImportCounts(new=2)
    ((code, files),) = sink.written
    assert code == INE and [f.reviewer for f in files] == [A, B]
    assert {r.indicio for f in files for r in f.reviews} == {INDICIO_AB}
    assert {r.indicio_sha256 for f in files for r in f.reviews} == {fingerprint_of(ID_A)}


def test_reimportar_lo_mismo_no_escribe() -> None:
    reviews = _Reviews(IndicioReviewSet((_prior(A, T9), _prior(B, T10)), ReviewerRoster((A, B))))
    use_case, sink = _use_case(_Exports({"e": DOUBLE}), reviews=reviews)
    result = use_case.execute([INE], ["e"])
    (item,) = result.imported
    assert item.counts == ImportCounts(unchanged=2) and item.files_written == 0
    assert sink.written == []


def test_actualizada_conservada_y_aviso() -> None:
    newer = _export(_decision(ID_A, A, T10), _decision(ID_A, B, T11))
    older_prior = _prior(A, T9, "rejected")
    use_case, sink = _use_case(
        _Exports({"e": newer}),
        reviews=_Reviews(IndicioReviewSet((older_prior,), ReviewerRoster((A, B)))),
    )
    (item,) = use_case.execute([INE], ["e"]).imported
    assert item.counts == ImportCounts(new=1, updated=1)

    later_prior = _prior(A, datetime(2026, 12, 1, 11, 30, tzinfo=UTC), "rejected")
    use_case, sink = _use_case(
        _Exports({"e": newer}),
        reviews=_Reviews(IndicioReviewSet((later_prior,), ReviewerRoster((A, B)))),
    )
    (item,) = use_case.execute([INE], ["e"]).imported
    assert item.counts == ImportCounts(new=1, kept=1)
    assert any("posterior a la exportada; se conserva" in w for w in item.warnings)


def test_mismo_instante_distinto_falla_sin_escribir() -> None:
    prior = _prior(A, T9, "rejected")
    use_case, sink = _use_case(
        _Exports({"e": DOUBLE}),
        reviews=_Reviews(IndicioReviewSet((prior,), ReviewerRoster((A, B)))),
    )
    result = use_case.execute([INE], ["e"])
    assert result.failed_municipalities == (
        FailedMunicipality(
            INE,
            f"{ID_A}: entrada de revisiones/ distinta con el mismo instante que la exportada",
        ),
    )
    assert sink.written == []


def test_huella_distinta_o_tramo_inexistente_nombra_los_tramos_sin_huellas() -> None:
    stale = _export(
        _decision(ID_B, A, T9, sha="f" * 64, mode="simple"),
        _decision(ID_A, A, T9, sha="e" * 64, mode="simple"),
        regime="transicion",
    )
    use_case, sink = _use_case(_Exports({"e": stale}))
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert failure.reason == (
        f"huella distinta de la del fichero publicado: {ID_A}, {ID_B}; "
        "vuelve a armar el backoffice, decidir y exportar"
    )
    assert "e" * 64 not in failure.reason and "f" * 64 not in failure.reason

    gone = _export(
        _decision("9999999999999999", A, T9, sha="f" * 64, mode="simple"), regime="transicion"
    )
    gone_case, _ = _use_case(_Exports({"e": gone}))
    (failure,) = gone_case.execute([INE], ["e"]).failed_municipalities
    assert failure.reason.startswith("tramos que ya no están publicados: 9999999999999999")
    assert sink.written == []


def test_sin_fichero_publicado_todos_los_tramos_estan_afectados() -> None:
    use_case, sink = _use_case(_Exports({"e": DOUBLE}), published=_Published(None))
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert failure.reason.startswith(f"tramos que ya no están publicados: {ID_A}; vuelve a armar")
    assert sink.written == []


def test_formato_anterior_o_fichero_ilegible_piden_republicar() -> None:
    old = published_file()
    old = PublishedIndicioFile(
        municipality_code=old.municipality_code,
        municipality_name=old.municipality_name,
        format="otro@1",
        notice=old.notice,
        attribution=old.attribution,
        provenance=old.provenance,
        features=old.features,
    )
    use_case, _ = _use_case(_Exports({"e": DOUBLE}), published=_Published(old))
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "indicios_por_tramo@1" in failure.reason
    assert failure.reason.endswith("vuelve a publicar con publicar-discrepancias")
    use_case, _ = _use_case(
        _Exports({"e": DOUBLE}), published=_Published(PublishedIndicioFileError("no legible"))
    )
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert failure.reason == "no legible; vuelve a publicar con publicar-discrepancias"


def test_errores_de_entrada_y_municipio() -> None:
    exports = _Exports(
        {
            "mala": IndicioExportFileError("mala", "el fichero no existe"),
            "otra": InvalidIndicioExportError("resumen: raro"),
            "otro-municipio": _export(
                _decision(ID_A, A, T9, mode="simple"), code="28044", regime="transicion"
            ),
            "uno": DOUBLE,
            "dos": DOUBLE,
        }
    )
    use_case, sink = _use_case(exports)
    result = use_case.execute([INE], ["mala", "otra", "otro-municipio"])
    assert result.failed_entries == (
        FailedEntry(1, "el fichero no existe"),
        FailedEntry(2, "resumen: raro"),
        FailedEntry(3, "municipio no coincide con --municipio"),
    )
    assert result.failed_municipalities == (FailedMunicipality(INE, "sin exportación válida"),)
    twice = use_case.execute([INE], ["uno", "dos"])
    assert twice.failed_municipalities == (
        FailedMunicipality(INE, "más de una exportación del municipio"),
    )
    assert sink.written == []


def test_alias_que_solo_difiere_en_mayusculas() -> None:
    export = _export(
        _decision(ID_A, "Ana", T9, mode="simple"),
        _decision(ID_B, "ana", T10, mode="simple"),
        regime="transicion",
    )
    use_case, _ = _use_case(_Exports({"e": export}))
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "solo se distinguen por las mayúsculas" in failure.reason
    prior = _prior("ANA", T9)
    use_case, _ = _use_case(
        _Exports({"e": _export(_decision(ID_A, "ana", T10, mode="simple"), regime="transicion")}),
        reviews=_Reviews(IndicioReviewSet((prior,), ReviewerRoster((A, B)))),
    )
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "coincide sin distinguir mayúsculas" in failure.reason


def test_fallos_de_lectura_y_de_escritura() -> None:
    use_case, _ = _use_case(
        _Exports({"e": DOUBLE}),
        reviews=_Reviews(IndicioReviewFileError("p", "revisiones/ana.json: tramo repetido")),
    )
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert failure.reason == "fichero de revisión no válido: revisiones/ana.json: tramo repetido"
    use_case, _ = _use_case(
        _Exports({"e": DOUBLE}), sink=_Sink(IndicioReviewSinkError("no se pudo escribir"))
    )
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert failure.reason == "no se pudo escribir"


def test_avisos_de_regimen_y_de_estado() -> None:
    transition = ImportIndicioDecisionsUseCase(
        _Exports({"e": DOUBLE}), _Published(published_file()), _Reviews(IndicioReviewSet()), _Sink()
    )
    (item,) = transition.execute([INE], ["e"]).imported
    assert any(
        "régimen de la exportación doble, revisoras.json transicion" in w for w in item.warnings
    )


# --- Historia #759 (ADR 0133 §6, CA5, CA11): rechazos sobre los orígenes de un tramo unido ---


def _united_use_case(
    export: IndicioBackofficeExport, reviews: _Reviews | None = None
) -> tuple[ImportIndicioDecisionsUseCase, _Sink]:
    from tests.union_support import united_document

    sink = _Sink()
    use_case = ImportIndicioDecisionsUseCase(
        _Exports({"e": export}),
        _Published(published_file(united_document())),
        reviews or _Reviews(IndicioReviewSet()),
        sink,
    )
    return use_case, sink


def test_759_un_rechazo_sobre_un_origen_con_su_huella_de_origen_se_importa_sin_reescribir() -> None:
    from tests.fixtures.indicios_revision import ID_D, INDICIO_D
    from tests.union_support import (
        ABSORBED_INDICIO,
        ABSORBED_ORIGIN_SHA,
        ABSORBED_TRAMO,
        KEPT_ORIGIN_SHA,
    )

    for tramo, sha, indicio in (
        (ABSORBED_TRAMO, ABSORBED_ORIGIN_SHA, ABSORBED_INDICIO),
        (ID_D, KEPT_ORIGIN_SHA, INDICIO_D),
    ):
        export = _export(
            _decision(tramo, A, T9, "rechazado", sha=sha, mode="simple"), regime="transicion"
        )
        for policy in ("fallar", "informar"):
            use_case, sink = _united_use_case(export)
            result = use_case.execute([INE], ["e"], policy)
            assert result.failed_municipalities == (), policy
            (imported,) = result.imported
            assert imported.stale == () and imported.missing == ()
            (written,) = sink.written
            (reviewer_file,) = written[1]
            (review,) = reviewer_file.reviews
            assert (review.tramo_id, review.indicio, review.indicio_sha256) == (tramo, indicio, sha)
            assert review.status == "rejected"


def test_759_una_aprobacion_sobre_un_origen_sigue_fuera() -> None:
    from tests.union_support import ABSORBED_ORIGIN_SHA, ABSORBED_TRAMO

    export = _export(
        _decision(ABSORBED_TRAMO, A, T9, "aprobado", sha=ABSORBED_ORIGIN_SHA, mode="simple"),
        regime="transicion",
    )
    use_case, _ = _united_use_case(export)
    result = use_case.execute([INE], ["e"], "fallar")
    assert result.imported == ()
    (failure,) = result.failed_municipalities
    assert ABSORBED_TRAMO in failure.reason and "ya no están publicados" in failure.reason
    use_case, sink = _united_use_case(export)
    result = use_case.execute([INE], ["e"], "informar")
    (imported,) = result.imported
    assert imported.missing == (ABSORBED_TRAMO,) and sink.written == []


# --- Decisiones trasladadas (#944, ADR 0164) ------------------------------------------------------

ORIGIN = "a0000000000000c1"  # id viejo (otro criterio), ya no está publicado
SHA_OLD = "1" * 64


def _carried_set(
    who: str = A, status: str = "approved", sha: str | None = None
) -> IndicioReviewSet:
    """`who` aprobó (o rechazó) el tramo viejo; un traslado lo lleva a `ID_A`."""
    review = IndicioReview(
        ORIGIN,
        INDICIO_AB,
        status,  # type: ignore[arg-type]
        who,
        T9,
        SHA_OLD if status == "approved" else None,
        None if status == "approved" else "Motivo en el registro privado del backoffice.",
    )
    transfer = ReviewTransfer(
        "indicios", ORIGIN, INDICIO_AB, SHA_OLD, ID_A, INDICIO_AB, sha or fingerprint_of(ID_A), 0.9
    )
    return IndicioReviewSet((review,), ReviewerRoster((A, B)), transfers=(transfer,))


def test_traslado_completa_la_modalidad_doble_y_solo_se_escribe_la_exportada() -> None:
    use_case, sink = _use_case(
        _Exports({"e": _export(_decision(ID_A, B, T10))}), reviews=_Reviews(_carried_set())
    )
    result = use_case.execute([INE], ["e"])
    assert result.ok(), result.failed_municipalities
    (item,) = result.imported
    assert (item.decisions, item.files_written, item.warnings) == (1, 1, ())
    ((_, files),) = sink.written
    assert [f.reviewer for f in files] == [B]


def test_sin_copia_el_grupo_menor_se_rechaza_con_el_mensaje_de_hoy() -> None:
    use_case, sink = _use_case(_Exports({"e": _export(_decision(ID_A, B, T10))}))
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "doble sin exactamente dos decisiones" in failure.reason
    assert sink.written == []


def test_por_persona_gana_la_exportada_y_no_completa_el_grupo() -> None:
    use_case, sink = _use_case(
        _Exports({"e": _export(_decision(ID_A, A, T10))}), reviews=_Reviews(_carried_set(A))
    )
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "doble sin exactamente dos decisiones" in failure.reason
    assert sink.written == []


def test_copia_de_huella_caducada_no_completa_el_grupo() -> None:
    use_case, _ = _use_case(
        _Exports({"e": _export(_decision(ID_A, B, T10))}),
        reviews=_Reviews(_carried_set(sha="9" * 64)),
    )
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "doble sin exactamente dos decisiones" in failure.reason


def test_copia_que_contradice_la_modalidad_se_rechaza() -> None:
    use_case, _ = _use_case(
        _Exports({"e": _export(_decision(ID_A, B, T10))}),
        reviews=_Reviews(_carried_set(A, "rejected")),
    )
    (failure,) = use_case.execute([INE], ["e"]).failed_municipalities
    assert "doble con decisiones distintas" in failure.reason
