"""Caso de uso: publicar los indicios de discrepancia de uno o varios municipios
(historias #94 y #316, ADR 0044 y 0057).

Lee el informe **publicable** que escribió `discrepancias` (#32), deja solo los
indicios publicables con su ficha y su tabla de convergencia de fuentes
(`build_discrepancy_layer`) y se los pasa al sink. Todo o nada: si un municipio falla, no
se llama al sink y no se escribe nada. Un fichero corrupto (cualquier otro error del
adapter) se propaga.

Orden por municipio (CA12 de #316): primero las reglas de #94 sobre el publicable, con
sus mensajes de siempre y sin lecturas caras; un municipio sin indicios publicables sale
«vacío» sin leer nada más. Solo entonces se lee el informe **interno** (casado con el
publicable), el manifiesto de imágenes de los indicios (#314), las capas derivadas y
`curated/historico/` para la tabla. Después, solo si algún indicio toca vías pecuarias, la
capa de piezas de vías pecuarias y el dato curado de su estado jurídico (#399, ADR 0088).
Las imágenes «antes y ahora» de cada indicio (#456, ADR 0092) salen del MISMO manifiesto,
leído otra vez tras la tabla para no cambiar sus mensajes.
Los tramos de cada indicio sobre el eje de su vía (#459, ADR 0097) salen del fichero INTERNO
de `tramos-indicio` (#458), que se lee y se casa con el informe interno justo después de él.
La cita «consta en el callejero oficial» de cada feature (#625, ADR 0117) sale de la capa
interna de caminos del callejero (#624), leída después del estado jurídico.
El contexto de planeamiento de cada feature (#403, ADR 0124) sale de la capa derivada de
planeamiento (#398/#494), leída después del callejero y solo con la marca de sus textos.
La retirada de trozos en zona edificada, urbana o urbanizable (#416, ADR 0128) se decide justo
después de los tramos, con los ficheros INTERNOS de `zona-edificada` y `planeamiento-trozos`;
la tabla, las imágenes, el estado jurídico, el callejero y el planeamiento se calculan solo
sobre lo que queda publicado.
La marca de revisión y de campo de cada tramo (#735, ADR 0129) se añade al final: pide al sink
la colección que escribiría (`render`), calcula la huella `huella_indicio@1` de cada tramo
sobre ella y cruza las revisiones (`curated/indicios/`) y las comprobaciones de campo
(`curated/campo/`, solo la colección `indicios`). Un fichero no válido hace fallar el
municipio; las aprobaciones caducadas y las revisiones o comprobaciones huérfanas no: ese tramo
sale sin marca y la CLI lo avisa.
Los cruces con suelo de infraestructuras que recortan algo (#706, ADR 0130) se guardan al final
en un fichero INTERNO por municipio (`crossings`, #745, ADR 0131) con la huella de la colección
que se escribe (`render`, calculada tras la marca): solo si no falla ningún municipio y después
de publicar; si publicar funciona y el fichero interno no, el resultado lo dice
(`crossings_failure`).
Con `withdrawn`, y en el mismo momento, los trozos retirados por #416 (ADR 0128) se guardan en
otro fichero INTERNO (`trozos_retirados@1`, #772, ADR 0136) con la misma huella, para que
`publicar-franja` recorte con ellos (`withdrawn_pieces_failure`).
Antes de la marca, los tramos que solo difieren en la fuente de contraste se unen en una feature
(#759, ADR 0133) con la huella de cada origen calculada sobre la colección sin unir (`render`).
Orden de los fallos: #94 → interno → tramos → zona edificada → planeamiento por trozo →
tabla → imágenes → estado jurídico → callejero → planeamiento → revisión → campo.

Ningún mensaje lleva un `record_id`: solo el `public_id`, que ya es público.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from parcel_intel.application.build_convergence_tables import (
    NO_MANIFEST,
    BuildConvergenceTablesUseCase,
)
from parcel_intel.application.build_indicio_legal_statuses import (
    BuildIndicioLegalStatusesUseCase,
    IndicioLegalStatusError,
)
from parcel_intel.application.build_indicio_planning_contexts import (
    BuildIndicioPlanningContextsUseCase,
    IndicioPlanningContexts,
    PlanningContextError,
)
from parcel_intel.application.build_street_citations import (
    BuildStreetCitationsUseCase,
    StreetCitationError,
    StreetCitations,
)
from parcel_intel.application.decide_piece_withdrawals import (
    DecidePieceWithdrawalsUseCase,
    WithdrawalError,
)
from parcel_intel.domain.built_zone import line_length
from parcel_intel.domain.comparison_image import StretchComparison
from parcel_intel.domain.convergence import (
    ConvergenceNotComputableError,
    ConvergenceTable,
    InvalidConvergenceRowError,
    InvalidConvergenceStretchError,
    InvalidConvergenceTableError,
    image_axis,
)
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.field_check import (
    FieldCheckSet,
    InvalidFieldCheckError,
    reconcile_field_checks,
)
from parcel_intel.domain.field_check_texts import UnapprovedFieldCheckTextError
from parcel_intel.domain.geometry import MultiLineGeometry, TrailShape
from parcel_intel.domain.indicio_images import (
    INDICIO_IMAGE_ALT_TEXT,
    IndicioImages,
    IndicioImagesNotes,
    build_indicio_images,
    indicio_images_notes,
    indicio_window_choice,
)
from parcel_intel.domain.indicio_informative_texts import (
    UnapprovedIndicioInformativeTextError,
)
from parcel_intel.domain.indicio_package import (
    InvalidIndicioError,
    ReviewableIndicio,
    indicio_fingerprint,
    reviewable_indicios,
)
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_public_review import indicio_public_marks
from parcel_intel.domain.indicio_public_review_texts import (
    UnapprovedIndicioPublicReviewTextError,
)
from parcel_intel.domain.indicio_review import (
    IndicioReviewSet,
    InvalidIndicioReviewError,
    reconcile_indicios,
)
from parcel_intel.domain.indicio_revisable import REVISABLES_NOT_WRITTEN
from parcel_intel.domain.indicio_stretches import (
    STRETCH_FILE_INVALID,
    STRETCH_FILE_MISSING,
    IndicioStretches,
    StretchFileMismatchError,
    check_stretch_file,
    stretches_unpublished,
)
from parcel_intel.domain.indicio_union import (
    ContrastGroup,
    contrast_groups,
    merge_contrast_sources,
    planned_rests,
)
from parcel_intel.domain.indicio_union_rest import RestContext, RestKey
from parcel_intel.domain.infrastructure_crossing import (
    MunicipalInfrastructureCrossings,
    municipal_crossings,
)
from parcel_intel.domain.piece_withdrawal import (
    IndicioWithdrawal,
    WithdrawalNotes,
    indicio_kept,
    measured_selection,
    remaining_shape,
    remaining_stretches,
    resolve_crossings,
    withdrawal_notes,
)
from parcel_intel.domain.publication import NotRedistributableError
from parcel_intel.domain.published_comparison import (
    NOT_IN_MANIFEST,
    ComparisonManifestNotUsableError,
    ComparisonNotPublishableError,
    check_comparison_manifest,
)
from parcel_intel.domain.published_convergence import ConvergenceNotPublishableError
from parcel_intel.domain.published_discrepancy import (
    INTERNAL_MISSING,
    DiscrepancyLayerBuild,
    DiscrepancyLayerPublication,
    DiscrepancyPublicationFailure,
    DiscrepancyPublicationResult,
    NotPublishableReportError,
    OmittedByLicense,
    build_discrepancy_layer,
    check_internal_report,
    indicio_livestock_trail_ids,
    indicio_previous_ids,
    indicio_stretches,
    published_indicio_ids,
    with_review_marks,
)
from parcel_intel.domain.published_legal_status import LegalStatusNotPublishableError
from parcel_intel.domain.published_series import (
    PublishedRecorrido,
    RecorridoNotes,
    build_recorrido,
    check_series_manifest,
    select_recorrido,
)
from parcel_intel.domain.published_stretches import StretchNotPublishableError
from parcel_intel.domain.review_transfer import transfer_problem
from parcel_intel.domain.street_directory_citation import (
    StreetCitationNotPublishableError,
    publish_street_citation,
)
from parcel_intel.domain.withdrawn_pieces import (
    MunicipalWithdrawnPieces,
    municipal_withdrawn_pieces,
)
from parcel_intel.ports.comparison_manifest_source import ComparisonManifestSource
from parcel_intel.ports.comparison_series import ComparisonSeriesSource
from parcel_intel.ports.discrepancy_report_source import DiscrepancyReportSource
from parcel_intel.ports.errors import (
    ComparisonManifestFileError,
    DiscrepancyReportUnavailableError,
    FieldCheckFileError,
    HistoricCoverageError,
    IndicioReviewFileError,
    IndicioStretchFileUnreadableError,
    InfrastructureCrossingWriteError,
    RevisableIndicioWriteError,
    TrailLayerFileError,
    WithdrawnPiecesWriteError,
)
from parcel_intel.ports.field_check_source import FieldCheckSource
from parcel_intel.ports.indicio_review_source import IndicioReviewSource
from parcel_intel.ports.indicio_stretch_source import IndicioStretchSource
from parcel_intel.ports.infrastructure_crossing_store import InfrastructureCrossingSink
from parcel_intel.ports.published_discrepancy_sink import PublishedDiscrepancySink
from parcel_intel.ports.revisable_indicio_sink import RevisableIndicioSink
from parcel_intel.ports.withdrawn_pieces_store import WithdrawnPiecesSink

INDICIO_COMPARISON_COMMAND = "imagenes-comparacion-indicios"
INDICIO_NO_MANIFEST = (
    f"sin manifiesto de imágenes de comparación; ejecuta {INDICIO_COMPARISON_COMMAND}"
)
INDICIO_SERIES_COMMAND = "imagenes-serie-indicios"
INDICIO_NO_SERIES = f"sin manifiesto de la serie de vuelos; ejecuta {INDICIO_SERIES_COMMAND}"
_TABLE = "tabla de convergencia"
_IMAGES = "imágenes de comparación"
_LEGAL_STATUS = "estado jurídico"
_STRETCHES = "tramos de indicio"
_STREET = "callejero oficial"
_PLANNING = "planeamiento"
_WITHDRAWAL = "retirada de trozos"
_REVIEW = "revisión de indicios"
_FIELD = "comprobaciones de campo"
NOT_REVIEWABLE = f"{_REVIEW}: el fichero que se publicaría no es revisable"
_INVALID_ROW = "fila no válida"
_RERUN_SUFFIXES = (
    "ejecuta imagenes-comparacion",
    "ejecutar imagenes-comparacion",
    "ejecuta imagenes-serie",
    "ejecutar imagenes-serie",
)


def _for_indicios(reason: str) -> str:
    """Los motivos heredados de #172/#240 que mandan a `imagenes-comparacion` se reescriben
    a `imagenes-comparacion-indicios`; los demás, tal cual."""
    if reason.endswith(_RERUN_SUFFIXES):
        return f"{reason}-indicios"
    return reason


_NO_REVIEWS = IndicioReviewSet()


CROSSINGS_NOT_WRITTEN = (
    "fichero interno de cruces con infraestructura: no se ha podido escribir; "
    "la publicación sí se ha escrito"
)


WITHDRAWN_PIECES_NOT_WRITTEN = (
    "fichero interno de trozos retirados: no se ha podido escribir; la publicación sí se ha escrito"
)


@dataclass(frozen=True)
class _CrossingInputs:
    """Lo que hace falta para guardar los cruces (#745) y los trozos retirados (#772) de un
    municipio."""

    ids: tuple[tuple[str, str], ...]
    stretches: Mapping[str, IndicioStretches]
    withdrawals: Mapping[str, IndicioWithdrawal]
    zones: Mapping[str, TrailShape]
    previous: Mapping[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class _ImageInput:
    """Lo que calculó las imágenes y el recorrido de un indicio: con ello se calculan los de un
    resto de unión sobre su propia línea (#930, ADR 0163 §2)."""

    axis: MultiLineGeometry
    comparison: StretchComparison
    recorrido: PublishedRecorrido


@dataclass(frozen=True)
class _RestInputs:
    """Lo que necesita el contexto de los restos de unión de un municipio (#930)."""

    ids: tuple[tuple[str, str], ...]  # (record_id, id público del indicio)
    images: Mapping[str, _ImageInput]
    livestock: tuple[tuple[str, str, tuple[str, ...]], ...]


@dataclass(frozen=True)
class _Built:
    build: DiscrepancyLayerBuild
    crossings: _CrossingInputs | None = None
    union_warning: str | None = None
    unmarked: DiscrepancyLayerPublication | None = None  # la unida y sin marcar (#870)


class _MunicipalityFailed(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PublishDiscrepanciesUseCase:
    def __init__(
        self,
        reports: DiscrepancyReportSource,
        sink: PublishedDiscrepancySink,
        internal_reports: DiscrepancyReportSource,
        convergence: BuildConvergenceTablesUseCase,
        legal_statuses: BuildIndicioLegalStatusesUseCase,
        comparisons: ComparisonManifestSource,
        stretches: IndicioStretchSource,
        street_citations: BuildStreetCitationsUseCase,
        series: ComparisonSeriesSource,
        planning_contexts: BuildIndicioPlanningContextsUseCase | None = None,
        withdrawals: DecidePieceWithdrawalsUseCase | None = None,
        reviews: IndicioReviewSource | None = None,
        field_checks: FieldCheckSource | None = None,
        crossings: InfrastructureCrossingSink | None = None,
        withdrawn: WithdrawnPiecesSink | None = None,
        revisables: RevisableIndicioSink | None = None,
    ) -> None:
        """`planning_contexts` None: sin contexto de planeamiento ni su bloque (solo tests
        anteriores a #403; la CLI lo inyecta siempre). `withdrawals` None: no se retira ningún
        trozo ni sale el bloque `retirada` (solo tests anteriores a #416; la CLI lo inyecta
        siempre). `reviews` y `field_checks` None: ni lee ni marca (solo tests anteriores a #735;
        la CLI los inyecta siempre). `crossings` None: no se escribe el fichero interno de cruces
        (#745; la CLI lo inyecta siempre). `withdrawn` None: no se escribe el fichero interno de
        trozos retirados (#772; la CLI lo inyecta siempre)."""
        self._reports = reports
        self._sink = sink
        self._internal_reports = internal_reports
        self._convergence = convergence
        self._legal_statuses = legal_statuses
        self._comparisons = comparisons
        self._series = series
        self._stretches = stretches
        self._street_citations = street_citations
        self._planning_contexts = planning_contexts
        self._withdrawals = withdrawals
        self._reviews = reviews
        self._field_checks = field_checks
        self._crossings = crossings
        self._withdrawn = withdrawn
        self._revisables = revisables

    def execute(self, municipality_codes: Sequence[str]) -> DiscrepancyPublicationResult:
        publications: list[DiscrepancyLayerPublication] = []
        empty: list[str] = []
        omitted: list[tuple[str, OmittedByLicense]] = []
        failures: list[DiscrepancyPublicationFailure] = []
        stored: list[MunicipalInfrastructureCrossings] = []
        stored_withdrawn: list[MunicipalWithdrawnPieces] = []
        revisable_texts: list[tuple[str, str]] = []
        union_warning: str | None = None
        for code in municipality_codes:
            try:
                built = self._build(code)
                build = built.build
                union_warning = union_warning or built.union_warning
                if (
                    self._revisables is not None
                    and build.publication is not None
                    and built.unmarked is not None
                ):
                    revisable_texts.append((code, self._sink.layer_text(built.unmarked)))
                if built.crossings is not None and build.publication is not None:
                    items = self._published_items(build.publication)
                    if self._crossings is not None:
                        stored.append(self._crossing_file(code, items, built.crossings))
                    if self._withdrawn is not None:
                        stored_withdrawn.append(self._withdrawn_file(code, items, built.crossings))
            except _MunicipalityFailed as error:
                failures.append(DiscrepancyPublicationFailure(code, error.reason))
                continue
            omitted.append((code, build.omitted))
            if build.publication is None:
                empty.append(code)
            else:
                publications.append(build.publication)
        if failures:
            return DiscrepancyPublicationResult(
                published=(), empty=tuple(empty), omitted=tuple(omitted), failures=tuple(failures)
            )
        published = self._sink.publish(publications) if publications else ()
        crossings_failure = self._write_crossings(stored)
        withdrawn_failure = self._write_withdrawn(stored_withdrawn)
        revisables_failure = self._write_revisables(revisable_texts, empty)
        return DiscrepancyPublicationResult(
            published=published,
            empty=tuple(empty),
            omitted=tuple(omitted),
            failures=(),
            kinds=tuple(
                (
                    p.municipality_code,
                    tuple({item.indicio_id: item.card.kind for item in p.content.items}.values()),
                )
                for p in publications
            ),
            image_counts=tuple(
                (
                    p.municipality_code,
                    sum(1 for item in p.content.items if item.images.window is not None),
                    sum(1 for item in p.content.items if item.images.window is None),
                )
                for p in publications
            ),
            stretch_counts=tuple(
                (
                    p.municipality_code,
                    p.stretch_notes.indicios_with_stretches,
                    p.stretch_notes.stretches,
                    p.stretch_notes.too_short,
                    p.stretch_notes.indicios_without_stretches,
                    p.stretch_notes.outside_municipality,
                    p.stretch_notes.not_significant,
                )
                for p in publications
            ),
            street_citation_counts=tuple(
                (
                    p.municipality_code,
                    p.street_citation_notes.with_citation,
                    p.street_citation_notes.without_citation,
                )
                for p in publications
                if p.street_citation_notes is not None
            ),
            planning_counts=tuple(
                (p.municipality_code, p.planning_notes)
                for p in publications
                if p.planning_notes is not None
            ),
            withdrawal_counts=tuple(
                (p.municipality_code, p.withdrawal_notes)
                for p in publications
                if p.withdrawal_notes is not None
            ),
            review_counts=tuple(
                (p.municipality_code, p.review_notes)
                for p in publications
                if p.review_notes is not None
            ),
            crossing_counts=tuple(
                (item.municipality_code, len(item.crossings), item.unmapped) for item in stored
            ),
            crossings_failure=crossings_failure,
            withdrawn_piece_counts=tuple(
                (item.municipality_code, len(item.pieces)) for item in stored_withdrawn
            ),
            withdrawn_pieces_failure=withdrawn_failure,
            revisables_failure=revisables_failure,
            union_counts=tuple(
                (p.municipality_code, p.union_notes)
                for p in publications
                if p.union_notes is not None
            ),
            union_warning=union_warning,
            withdrawn_context_counts=tuple(
                (p.municipality_code, p.withdrawn_context_notes)
                for p in publications
                if p.withdrawn_context_notes is not None
            ),
        )

    def _published_items(
        self, publication: DiscrepancyLayerPublication
    ) -> tuple[ReviewableIndicio, ...]:
        """Los indicios de la colección que se escribiría (tras la marca de #735): de ella sale
        la huella con la que casan los ficheros internos."""
        try:
            return reviewable_indicios(self._sink.render(publication))
        except InvalidIndicioError as error:
            raise _MunicipalityFailed(NOT_REVIEWABLE) from error

    def _crossing_file(
        self,
        code: str,
        items: Sequence[ReviewableIndicio],
        inputs: _CrossingInputs,
    ) -> MunicipalInfrastructureCrossings:
        """Los cruces del municipio con la huella de la colección que se escribiría."""
        return municipal_crossings(
            code,
            inputs.ids,
            inputs.stretches,
            inputs.withdrawals,
            inputs.zones,
            items,
            inputs.previous,
        )

    def _withdrawn_file(
        self,
        code: str,
        items: Sequence[ReviewableIndicio],
        inputs: _CrossingInputs,
    ) -> MunicipalWithdrawnPieces:
        """Los trozos retirados por #416 con la misma huella (#772)."""
        return municipal_withdrawn_pieces(
            code, inputs.stretches, inputs.withdrawals, inputs.zones, items
        )

    def _write_revisables(
        self, texts: Sequence[tuple[str, str]], empty: Sequence[str]
    ) -> str | None:
        """La colección revisable de cada municipio publicado; la de un municipio que no publica
        se borra (#870, ADR 0153). Texto fijo si falla."""
        if self._revisables is None:
            return None
        try:
            for code, text in texts:
                self._revisables.write(code, text)
            for code in empty:
                self._revisables.remove(code)
        except RevisableIndicioWriteError:
            return REVISABLES_NOT_WRITTEN
        return None

    def _write_withdrawn(self, stored: Sequence[MunicipalWithdrawnPieces]) -> str | None:
        if self._withdrawn is None or not stored:
            return None
        try:
            self._withdrawn.write(stored)
        except WithdrawnPiecesWriteError:
            return WITHDRAWN_PIECES_NOT_WRITTEN
        return None

    def _write_crossings(self, stored: Sequence[MunicipalInfrastructureCrossings]) -> str | None:
        if self._crossings is None or not stored:
            return None
        try:
            self._crossings.write(stored)
        except InfrastructureCrossingWriteError:
            return CROSSINGS_NOT_WRITTEN
        return None

    def _build(self, code: str) -> _Built:
        try:
            report = self._reports.get_report(code)
        except DiscrepancyReportUnavailableError as error:
            raise _MunicipalityFailed(f"sin fichero: {error.reason}") from error
        if report.municipality_code != code:
            raise _MunicipalityFailed(f"el fichero es del municipio {report.municipality_code}")
        try:
            # Reglas de #94 primero, sin leer el interno, el manifiesto ni las capas (CA12).
            ids = published_indicio_ids(report)
            if not ids:
                return _Built(build_discrepancy_layer(report, {}))
        except NotPublishableReportError as error:
            raise _MunicipalityFailed(f"no publicable: {error.reason}") from error
        except NotRedistributableError as error:
            raise _MunicipalityFailed(_not_redistributable(error)) from error
        try:
            internal = self._internal_reports.get_report(code)
        except DiscrepancyReportUnavailableError as error:
            raise _MunicipalityFailed(INTERNAL_MISSING) from error
        try:
            check_internal_report(report, internal)
        except NotPublishableReportError as error:
            raise _MunicipalityFailed(error.reason) from error  # sin «no publicable:»
        stretches = self._indicio_stretches(code, report, internal, ids)
        # Sin tramos en su municipio (#793) o sin tramos significativos (#843): no se publica, y
        # tampoco cuenta como retirado por #416.
        in_municipality = tuple(
            (record_id, public_id)
            for record_id, public_id in ids
            if not stretches_unpublished(stretches[record_id])
        )
        decided = self._decide_withdrawals(code, report, internal, in_municipality, stretches)
        by_record: Mapping[str, IndicioWithdrawal] = decided[0] if decided is not None else {}
        kept = tuple(
            (record_id, public_id)
            for record_id, public_id in ids
            if indicio_kept(stretches[record_id], by_record.get(record_id))
        )
        tables = self._tables(code, report, internal, kept, by_record)
        images, images_notes, recorridos, recorrido_notes, image_inputs = self._images(
            code, report, internal, ids, stretches, by_record
        )
        kept_ids = {record_id for record_id, _ in kept}
        livestock = tuple(
            entry for entry in indicio_livestock_trail_ids(report, internal) if entry[0] in kept_ids
        )
        try:
            statuses = self._legal_statuses.execute(code, livestock)
        except IndicioLegalStatusError as error:
            raise _MunicipalityFailed(f"{_LEGAL_STATUS}: {error.reason}") from error
        lines = feature_lines(report, internal, ids, stretches, by_record)
        citations = self._citations(code, lines)
        planning = self._planning(code, lines, livestock)
        try:
            build = build_discrepancy_layer(
                report,
                tables,
                statuses,
                images=images,
                images_notes=images_notes,
                recorridos=recorridos,
                recorrido_notes=recorrido_notes,
                stretches=stretches,
                street_citations=citations.matches,
                street_citation_snapshot=citations.snapshot,
                planning_contexts=planning.contexts if planning is not None else None,
                planning_notes=planning.notes if planning is not None else None,
                withdrawals=by_record if decided is not None else None,
                withdrawal_notes=decided[1] if decided is not None else None,
            )
        except StreetCitationNotPublishableError as error:
            raise _MunicipalityFailed(f"{_STREET}: {error.reason}") from error
        except StretchNotPublishableError as error:
            raise _MunicipalityFailed(f"{_STRETCHES}: {error.reason}") from error
        except NotPublishableReportError as error:
            raise _MunicipalityFailed(f"no publicable: {error.reason}") from error
        except NotRedistributableError as error:
            raise _MunicipalityFailed(_not_redistributable(error)) from error
        except ConvergenceNotPublishableError as error:
            raise _MunicipalityFailed(f"{_TABLE}: {error.reason}") from error
        except LegalStatusNotPublishableError as error:
            raise _MunicipalityFailed(f"{_LEGAL_STATUS}: {error.reason}") from error
        inputs = None
        if (self._crossings is not None or self._withdrawn is not None) and decided is not None:
            internal_by_id = {record.record_id: record for record in internal.records}
            inputs = _CrossingInputs(
                ids=in_municipality,
                stretches=stretches,
                withdrawals=by_record,
                zones={rid: internal_by_id[rid].discrepancy.zone for rid, _ in in_municipality},
                previous=indicio_previous_ids(report, stretches),
            )
        merged, warning = self._merge(code, build, _RestInputs(ids, image_inputs, livestock))
        return _Built(self._mark(code, merged), inputs, warning, merged.publication)

    def _merge(
        self, code: str, build: DiscrepancyLayerBuild, rest_inputs: _RestInputs
    ) -> tuple[DiscrepancyLayerBuild, str | None]:
        """Une los tramos que solo difieren en la fuente de contraste (#759, ADR 0133), antes de
        las marcas. La huella de cada origen se calcula sobre la colección sin unir que se
        escribiría (`render`). Los grupos, también los de casi igualdad (#804, ADR 0140), se
        calculan una sola vez y después de todo lo que quita features (#792, #793)."""
        publication = build.publication
        groups = contrast_groups(publication) if publication is not None else ()
        if publication is None or not groups:
            return build, None
        try:
            items = reviewable_indicios(self._sink.render(publication))
        except InvalidIndicioError as error:
            raise _MunicipalityFailed(NOT_REVIEWABLE) from error
        fingerprints = {item.tramo_id: indicio_fingerprint(item) for item in items}
        contexts, planning_counts = self._rest_contexts(code, groups, rest_inputs)
        result = merge_contrast_sources(publication, fingerprints, groups, contexts)
        if result.publication is publication:
            return build, result.warning
        merged = result.publication
        notes = merged.planning_notes
        if notes is not None and planning_counts != (0, 0, 0):
            merged = replace(
                merged,
                planning_notes=replace(
                    notes,
                    with_block=notes.with_block + planning_counts[0],
                    below_threshold=notes.below_threshold + planning_counts[1],
                    without_livestock_trail=notes.without_livestock_trail + planning_counts[2],
                ),
            )
        return replace(build, publication=merged), result.warning

    def _rest_contexts(
        self, code: str, groups: Sequence[ContrastGroup], inputs: _RestInputs
    ) -> tuple[dict[RestKey, RestContext], tuple[int, int, int]]:
        """Contexto de cada resto de unión que se publica (#930, ADR 0163 §2), calculado sobre su
        línea: imágenes y recorrido en la ventana que mejor la cubre, cita del callejero y
        planeamiento. Y los recuentos de planeamiento de los restos (con bloque, bajo el umbral,
        sin vía pecuaria). Sin restos, ni una llamada más."""
        rests = planned_rests(groups)
        if not rests:
            return {}, (0, 0, 0)
        record_of = {public_id: record_id for record_id, public_id in inputs.ids}
        by_record: dict[str, list[MultiLineGeometry]] = {}
        for rest in rests:
            by_record.setdefault(record_of[rest.origin.indicio_id], []).append(rest.line)
        lines = {record_id: tuple(found) for record_id, found in by_record.items()}
        citations = self._citations(code, lines)
        planning = self._planning(code, lines, inputs.livestock)
        row = None
        if any(m is not None for found in citations.matches.values() for m in found):
            try:
                row = publish_street_citation(citations.snapshot)
            except StreetCitationNotPublishableError as error:
                raise _MunicipalityFailed(f"{_STREET}: {error.reason}") from error
        contexts: dict[RestKey, RestContext] = {}
        position: dict[str, int] = {}
        for rest in rests:
            record_id = record_of[rest.origin.indicio_id]
            index = position.get(record_id, 0)
            position[record_id] = index + 1
            image_input = inputs.images[record_id]
            try:
                images = build_indicio_images(image_input.axis, image_input.comparison, rest.line)
                window = indicio_window_choice(image_input.axis, image_input.comparison, rest.line)
            except ComparisonNotPublishableError as error:
                raise _MunicipalityFailed(
                    f"indicio {rest.origin.indicio_id}: {_IMAGES}: {_for_indicios(error.reason)}"
                ) from error
            match = citations.matches[record_id][index]
            contexts[rest.key] = RestContext(
                images=images,
                recorrido=select_recorrido(image_input.recorrido, window),
                street_citation=row if match is not None else None,
                planning_context=(
                    planning.contexts[record_id][index] if planning is not None else None
                ),
            )
        counts = (0, 0, 0)
        if planning is not None:
            counts = (
                planning.notes.with_block,
                planning.notes.below_threshold,
                planning.notes.without_livestock_trail,
            )
        return contexts, counts

    def _mark(self, code: str, build: DiscrepancyLayerBuild) -> DiscrepancyLayerBuild:
        """Marca de revisión y de campo de cada tramo (#735, ADR 0129) y retirada de los que
        tienen un rechazo vigente (#871, ADR 0153). Sin lectores, o sin colección que marcar
        (#416), la publicación sale tal cual; igual sin revisiones ni comprobaciones (nada
        cambia)."""
        publication = build.publication
        if publication is None or (self._reviews is None and self._field_checks is None):
            return build
        try:
            items = reviewable_indicios(self._sink.render(publication))
        except InvalidIndicioError as error:
            raise _MunicipalityFailed(NOT_REVIEWABLE) from error
        try:
            review_set = self._reviews.reviews(code) if self._reviews is not None else None
            review_state = reconcile_indicios(
                code, items, review_set if review_set is not None else _NO_REVIEWS
            )
        except IndicioReviewFileError as error:
            raise _MunicipalityFailed(f"{_REVIEW}: {error.detail}") from error  # sin la ruta
        except InvalidIndicioReviewError as error:
            raise _MunicipalityFailed(f"{_REVIEW}: {error}") from error
        try:
            checks = self._field_checks.checks(code) if self._field_checks is not None else None
            own = FieldCheckSet(
                tuple(c for c in checks.checks if c.collection == "indicios")
                if checks is not None
                else (),
                tuple(t for t in checks.transfers if t.collection == "indicios")
                if checks is not None
                else (),
            )
            self._check_transfers(items, review_set, own)
            field_state = reconcile_field_checks(code, items, None, own)
        except FieldCheckFileError as error:
            raise _MunicipalityFailed(f"{_FIELD}: {error.detail}") from error  # sin la ruta
        except InvalidFieldCheckError as error:
            raise _MunicipalityFailed(f"{_FIELD}: {error}") from error
        try:
            marking = indicio_public_marks(review_state, field_state)
        except (
            UnapprovedIndicioPublicReviewTextError,
            UnapprovedFieldCheckTextError,
            UnapprovedIndicioInformativeTextError,
        ) as error:
            raise _MunicipalityFailed(str(error)) from error
        if marking.notes is None:
            return build
        return replace(build, publication=with_review_marks(publication, marking))

    @staticmethod
    def _check_transfers(
        items: Sequence[ReviewableIndicio],
        review_set: IndicioReviewSet | None,
        checks: FieldCheckSet,
    ) -> None:
        """Traslados de indicios válidos ante lo que se va a publicar, antes de retirar (#847,
        ADR 0148, CA6). Los de revisiones y los de campo salen de los mismos ficheros."""
        found = review_set.transfers if review_set is not None else ()
        transfers = tuple(t for t in found or checks.transfers if t.collection == "indicios")
        if not transfers:
            return
        origins = {c.element_id for c in checks.checks}
        if review_set is not None:
            origins |= {r.tramo_id for r in review_set.reviews}
        present: dict[str, str | None] = {item.tramo_id: item.indicio for item in items}
        found_listed = review_set.no_transfers if review_set is not None else ()
        listed = {
            n.origin_id for n in (*found_listed, *checks.no_transfers) if n.collection == "indicios"
        }
        problem = transfer_problem(transfers, present, origins, listed)
        if problem is not None:
            raise _MunicipalityFailed(f"{_REVIEW}: {problem}")

    def _indicio_stretches(
        self,
        code: str,
        report: MunicipalDiscrepancyReport,
        internal: MunicipalDiscrepancyReport,
        ids: tuple[tuple[str, str], ...],
    ) -> dict[str, IndicioStretches]:
        """Tramos de cada indicio publicado, por `record_id`, del fichero de `tramos-indicio`
        casado con el informe interno (#459), con los de los ejes secundarios (#905, ADR 0160 §6).
        Precondición: `check_internal_report` ya pasó."""
        try:
            file = self._stretches.get_stretches(code)
        except IndicioStretchFileUnreadableError as error:
            raise _MunicipalityFailed(f"{_STRETCHES}: {STRETCH_FILE_INVALID}") from error
        if file is None:
            raise _MunicipalityFailed(f"{_STRETCHES}: {STRETCH_FILE_MISSING}")
        internal_by_id = {record.record_id: record for record in internal.records}
        expected = []
        for record_id, _ in ids:
            discrepancy = internal_by_id[record_id].discrepancy
            expected.append(
                (
                    record_id,
                    discrepancy.kind,
                    discrepancy.counterpart_source.kind,
                    len(indicio_pieces(discrepancy.zone)),
                )
            )
        try:
            check_stretch_file(file, code, report.criterion_id, expected)
        except StretchFileMismatchError as error:
            raise _MunicipalityFailed(f"{_STRETCHES}: {error.reason}") from error
        return {entry.record_id: entry for entry in file.indicios}

    def _decide_withdrawals(
        self,
        code: str,
        report: MunicipalDiscrepancyReport,
        internal: MunicipalDiscrepancyReport,
        ids: tuple[tuple[str, str], ...],
        stretches: dict[str, IndicioStretches],
    ) -> tuple[Mapping[str, IndicioWithdrawal], WithdrawalNotes] | None:
        """Decisión de cada trozo de cada indicio publicado (#416) y sus notas, o None sin
        caso de uso. Precondición: `_indicio_stretches` ya pasó."""
        if self._withdrawals is None:
            return None
        internal_by_id = {record.record_id: record for record in internal.records}
        published = [
            (
                record_id,
                tuple(
                    line_length(piece)
                    for piece in indicio_pieces(internal_by_id[record_id].discrepancy.zone)
                ),
            )
            for record_id, _ in ids
        ]
        try:
            decided = self._withdrawals.execute(code, report.criterion_id, published)
        except WithdrawalError as error:
            raise _MunicipalityFailed(f"{_WITHDRAWAL}: {error.reason}") from error
        # Cruces con suelo de infraestructuras (#706, ADR 0130): recorte propio sobre #416.
        by_record = {
            record_id: resolve_crossings(
                withdrawal, stretches[record_id], internal_by_id[record_id].discrepancy.zone
            )
            for record_id, withdrawal in decided.by_record.items()
        }
        return by_record, withdrawal_notes(by_record, stretches, decided.sources)

    def _tables(
        self,
        code: str,
        report: MunicipalDiscrepancyReport,
        internal: MunicipalDiscrepancyReport,
        kept: tuple[tuple[str, str], ...],
        by_record: Mapping[str, IndicioWithdrawal],
    ) -> dict[str, ConvergenceTable]:
        """Tabla de cada indicio que queda publicado; la de uno recortado mide lo que queda
        (#416, CA2)."""
        public = dict(kept)
        if not public:
            return {}
        measured = []
        for stretch in indicio_stretches(report, internal):
            if stretch.stretch_id not in public:
                continue
            selection = measured_selection(stretch.shape, by_record.get(stretch.stretch_id))
            measured.append(stretch if selection is None else replace(stretch, selection=selection))
        try:
            result = self._convergence.execute(code, measured)
        except InvalidConvergenceStretchError as error:
            raise _MunicipalityFailed(f"{_TABLE}: tramo no válido") from error
        except TrailLayerFileError as error:
            # Motivo fijo: ni la ruta ni el mensaje de pydantic (como en #315).
            raise _MunicipalityFailed(
                f"{_TABLE}: capa {error.source} no válida; regenera las capas derivadas"
            ) from error
        except HistoricCoverageError as error:
            raise _MunicipalityFailed(
                f"{_TABLE}: cobertura histórica: la unidad {error.unit_id} no es utilizable: "
                f"{error.reason}"
            ) from error
        except ComparisonManifestFileError as error:
            raise _MunicipalityFailed(str(error)) from error  # la ruta, sin ids
        except ConvergenceNotComputableError as error:
            raise _MunicipalityFailed(f"{_TABLE}: {_for_indicios(error.reason)}") from error
        except (InvalidConvergenceRowError, InvalidConvergenceTableError) as error:
            raise _MunicipalityFailed(f"{_TABLE}: {_INVALID_ROW}") from error
        failed = {r.stretch_id: r.failure for r in result.results if r.failure is not None}
        for record_id, public_id in public.items():  # orden de `ids`: determinista
            failure = failed.get(record_id)
            if failure is None:
                continue
            if failure == NO_MANIFEST:
                raise _MunicipalityFailed(INDICIO_NO_MANIFEST)
            raise _MunicipalityFailed(f"indicio {public_id}: {_TABLE}: {_for_indicios(failure)}")
        return {r.stretch_id: r.table for r in result.results if r.table is not None}

    def _citations(
        self, code: str, lines: dict[str, tuple[MultiLineGeometry, ...]]
    ) -> StreetCitations:
        """Cita del callejero de cada feature (#625): la misma geometría que miden las imágenes
        (la línea de cada tramo o, sin eje, el pseudo-eje del indicio)."""
        try:
            return self._street_citations.execute(code, lines)
        except StreetCitationError as error:
            raise _MunicipalityFailed(f"{_STREET}: {error.reason}") from error

    def _planning(
        self,
        code: str,
        lines: dict[str, tuple[MultiLineGeometry, ...]],
        livestock: tuple[tuple[str, str, tuple[str, ...]], ...],
    ) -> IndicioPlanningContexts | None:
        """Contexto de planeamiento de cada feature (#403): las mismas líneas que el callejero,
        solo en los indicios de vía pecuaria (#399)."""
        if self._planning_contexts is None:
            return None
        try:
            return self._planning_contexts.execute(
                code, lines, frozenset(record_id for record_id, _, _ in livestock)
            )
        except PlanningContextError as error:
            raise _MunicipalityFailed(f"{_PLANNING}: {error.reason}") from error

    def _images(
        self,
        code: str,
        report: MunicipalDiscrepancyReport,
        internal: MunicipalDiscrepancyReport,
        ids: tuple[tuple[str, str], ...],
        stretches: dict[str, IndicioStretches],
        by_record: Mapping[str, IndicioWithdrawal],
    ) -> tuple[
        dict[str, tuple[IndicioImages, ...]],
        IndicioImagesNotes,
        dict[str, tuple[PublishedRecorrido, ...]],
        RecorridoNotes,
        dict[str, _ImageInput],
    ]:
        """Imágenes «antes y ahora» de cada indicio, por `record_id`: una por tramo (la
        ventana que mejor cubre ese tramo, #459) o una sola si no tiene eje; y sus notas
        (#456). Con ellas, el recorrido de cada feature (#880, ADR 0155 §3): la serie
        completa de vuelos en esa misma ventana. Precondición: `check_internal_report` ya
        pasó."""
        try:
            manifest = self._comparisons.get_manifest(code)
        except ComparisonManifestFileError as error:
            raise _MunicipalityFailed(str(error)) from error  # la ruta, sin ids
        if manifest is None:
            raise _MunicipalityFailed(INDICIO_NO_MANIFEST)
        try:
            notes = check_comparison_manifest(manifest, code)
        except ComparisonManifestNotUsableError as error:
            raise _MunicipalityFailed(f"{_IMAGES}: {_for_indicios(error.reason)}") from error
        try:
            series = self._series.get_series(code)
        except ComparisonManifestFileError as error:
            raise _MunicipalityFailed(f"{error}; ejecuta {INDICIO_SERIES_COMMAND}") from error
        if series is None:
            raise _MunicipalityFailed(INDICIO_NO_SERIES)
        try:
            recorrido_notes = check_series_manifest(series, code, INDICIO_IMAGE_ALT_TEXT)
        except ComparisonManifestNotUsableError as error:
            raise _MunicipalityFailed(f"{_IMAGES}: {_for_indicios(error.reason)}") from error
        convergence = indicio_stretches(report, internal)
        images: dict[str, tuple[IndicioImages, ...]] = {}
        recorridos: dict[str, tuple[PublishedRecorrido, ...]] = {}
        inputs: dict[str, _ImageInput] = {}
        for (record_id, public_id), stretch in zip(ids, convergence, strict=True):
            entry = stretches[record_id]
            withdrawal = by_record.get(record_id)
            if not indicio_kept(entry, withdrawal):
                continue  # retirado entero (#416, CA3)
            axis = image_axis(stretch.shape)
            comparison = manifest.stretch(record_id)
            selections = (
                tuple(
                    MultiLineGeometry((s.stretch.line,), axis.srid)
                    for s in remaining_stretches(entry, withdrawal)
                )
                if entry.stretches
                else (measured_selection(stretch.shape, withdrawal),)
            )
            try:
                images[record_id] = tuple(
                    build_indicio_images(axis, comparison, selection) for selection in selections
                )
                if comparison is None:  # ya lo habría dicho `build_indicio_images`
                    raise ComparisonNotPublishableError(NOT_IN_MANIFEST)
                full = build_recorrido(comparison, series.stretch(record_id), recorrido_notes)
                inputs[record_id] = _ImageInput(axis, comparison, full)
                recorridos[record_id] = tuple(
                    select_recorrido(full, indicio_window_choice(axis, comparison, selection))
                    for selection in selections
                )
            except ComparisonNotPublishableError as error:
                raise _MunicipalityFailed(
                    f"indicio {public_id}: {_IMAGES}: {_for_indicios(error.reason)}"
                ) from error
        return images, indicio_images_notes(notes), recorridos, recorrido_notes, inputs


def feature_lines(
    report: MunicipalDiscrepancyReport,
    internal: MunicipalDiscrepancyReport,
    ids: tuple[tuple[str, str], ...],
    stretches: dict[str, IndicioStretches],
    withdrawals: Mapping[str, IndicioWithdrawal] | None = None,
) -> dict[str, tuple[MultiLineGeometry, ...]]:
    """Por `record_id`, la línea de cada feature publicada del indicio: la de cada tramo
    (#459) o, sin eje, `image_axis` de su zona. Con `withdrawals` (#416), solo lo que queda
    publicado: los tramos recortados y, sin eje, los trozos que quedan; un indicio retirado
    entero no está. Precondición: `check_internal_report` pasó."""
    by_record = withdrawals or {}
    found: dict[str, tuple[MultiLineGeometry, ...]] = {}
    for (record_id, _), stretch in zip(ids, indicio_stretches(report, internal), strict=True):
        entry = stretches[record_id]
        withdrawal = by_record.get(record_id)
        if not indicio_kept(entry, withdrawal):
            continue
        axis = image_axis(stretch.shape)
        if entry.stretches:
            found[record_id] = tuple(
                MultiLineGeometry((s.stretch.line,), axis.srid)
                for s in remaining_stretches(entry, withdrawal)
            )
        else:
            shape = remaining_shape(stretch.shape, withdrawal)
            found[record_id] = (image_axis(shape) if shape is not None else axis,)
    return found


def _not_redistributable(error: NotRedistributableError) -> str:
    provenance = error.provenance
    return (
        f"no redistribuible: procedencia '{provenance.source}' marcada "
        f"'{provenance.redistribution.value}'; regenera con `discrepancias`"
    )
