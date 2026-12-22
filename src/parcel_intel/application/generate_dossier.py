"""Caso de uso: generar el dossier de uno o varios tramos a verificar aprobados
(historia #192, ADR 0061 y 0048).

Por tramo: `reconcile` → aprobado vigente → sin marca de revisión de prueba → ficha
(`build_candidate_card`) → `render_dossier` (#190) → `check_dossier` (#191) → sink. Todo o
nada por tramo; el lote continúa si uno falla. La fecha de generación llega inyectada: este
módulo no lee el reloj.

Ficha de inventario (#381, ADR 0070 §8, ADR 0076 §9): el dossier lleva la sección con el
trazado del candidato, su código (`reconcile_inventory`, #288), las conexiones (#292) y la
anchura oficial (#290). Un fallo de cualquiera de las fuentes es fallo del tramo; las capas
no publicadas y los nombres de vía retirados salen como avisos del resultado.

Los mensajes nombran el `candidate_id` (público en `revision.json`) y la regla; nunca el
`trail_id`, la `review_note` ni el texto que activó una comprobación.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from parcel_intel.application.compute_inventory_connections import (
    ComputeInventoryConnectionsUseCase,
)
from parcel_intel.application.compute_inventory_official_width import (
    ComputeInventoryOfficialWidthUseCase,
)
from parcel_intel.domain.candidate_inventory import InvalidInventoryCodeError, reconcile_inventory
from parcel_intel.domain.candidate_review import (
    CandidateReviewState,
    InvalidCandidateReviewError,
    ReviewedCandidate,
    candidate_fingerprint,
    is_candidate_id,
    is_provisional_review,
    reconcile,
)
from parcel_intel.domain.comparison_image import ComparisonManifest
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.dossier import (
    Dossier,
    DossierIdentification,
    DossierImageSeries,
    DossierTooLargeError,
    InvalidDossierError,
)
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.dossier_frames import (
    FRAMES_TEXTS_NOT_APPROVED,
    DossierHistoricFrames,
    historic_frames_texts_approved,
)
from parcel_intel.domain.dossier_images import build_dossier_images, build_dossier_map
from parcel_intel.domain.dossier_inventory import InventorySheet, Stretch
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.inventory_connections import ConnectionsError
from parcel_intel.domain.inventory_official_width import OfficialWidthError
from parcel_intel.domain.public_candidate_card import (
    MissingCatastroDateError,
    build_candidate_card,
)
from parcel_intel.domain.public_card import TextValidation
from parcel_intel.domain.published_candidate import (
    CANDIDATE_PUBLISHABLE_MUNICIPALITIES,
    public_candidate_ids,
)
from parcel_intel.domain.published_comparison import (
    ComparisonManifestNotUsableError,
    ComparisonNotPublishableError,
    build_published_comparison,
    check_comparison_manifest,
)
from parcel_intel.ports.candidate_inventory_source import CandidateInventorySource
from parcel_intel.ports.candidate_review_source import CandidateReviewSource
from parcel_intel.ports.comparison_image_bytes import ComparisonImageBytesSource
from parcel_intel.ports.comparison_manifest_source import ComparisonManifestSource
from parcel_intel.ports.cut_candidate_source import CutCandidateSource
from parcel_intel.ports.dossier_sink import DossierSink
from parcel_intel.ports.errors import (
    CandidateInventoryFileError,
    CandidateReviewFileError,
    ComparisonImageUnavailableError,
    ComparisonManifestFileError,
    CutCandidateFileError,
    DossierSinkError,
    HistoricFrameEvidenceError,
)
from parcel_intel.ports.historic_frames import HistoricFrameEvidenceSource
from parcel_intel.ports.published_trail_layers import PublishedLayerFileError

_INVALID_ID = "(identificador no válido)"

_STATUS_REASON = {
    "proposed": "no está aprobado (propuesto)",
    "rejected": "no está aprobado (rechazado)",
    "stale": "la aprobación está caducada: la huella del candidato ya no coincide",
    "en_disputa": "no está aprobado (en disputa entre revisoras)",
}


@dataclass(frozen=True)
class DossierOutcome:
    """Resultado de un tramo: `path` si se generó, `reason` si falló."""

    candidate_id: str
    path: str | None = None
    reason: str | None = None
    notes: tuple[str, ...] = ()
    """Avisos de un tramo generado (capas sin publicar, nombres retirados); sin nombres."""


@dataclass(frozen=True)
class PreparedDossier:
    """Un tramo preparado sin escribir (#571): `dossier` y `html` (ya renderizado y con
    `check_dossier` pasado) o `reason`, uno de los dos. `notes` como en `DossierOutcome`."""

    candidate_id: str
    dossier: Dossier | None = None
    html: str | None = None
    reason: str | None = None
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class DossierBatchResult:
    outcomes: tuple[DossierOutcome, ...]

    @property
    def generated(self) -> tuple[DossierOutcome, ...]:
        return tuple(o for o in self.outcomes if o.path is not None)

    @property
    def failed(self) -> tuple[DossierOutcome, ...]:
        return tuple(o for o in self.outcomes if o.path is None)


class _StateUnavailable(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class GenerateDossierUseCase:
    def __init__(
        self,
        candidates: CutCandidateSource,
        reviews: CandidateReviewSource,
        comparisons: ComparisonManifestSource,
        image_bytes: ComparisonImageBytesSource,
        sink: DossierSink,
        inventory: CandidateInventorySource,
        connections: ComputeInventoryConnectionsUseCase,
        official_width: ComputeInventoryOfficialWidthUseCase,
        frames: HistoricFrameEvidenceSource | None = None,
        frame_texts_validation: TextValidation | None = None,
    ) -> None:
        self._candidates = candidates
        self._reviews = reviews
        self._comparisons = comparisons
        self._image_bytes = image_bytes
        self._sink = sink
        self._inventory = inventory
        self._connections = connections
        self._official_width = official_width
        self._frames = frames
        self._frame_texts_validation = frame_texts_validation

    def execute(
        self, municipality_code: str, candidate_ids: Sequence[str], generated_on: date
    ) -> DossierBatchResult:
        prepared = self.prepare(municipality_code, candidate_ids, generated_on)
        return DossierBatchResult(tuple(self._write(municipality_code, p) for p in prepared))

    def prepare(
        self, municipality_code: str, candidate_ids: Sequence[str], generated_on: date
    ) -> tuple[PreparedDossier, ...]:
        """Lo mismo que `execute` sin escribir nada (#571): por tramo, el dossier y su HTML
        comprobado, o el motivo del fallo. Lo usa el informe por destinatario."""
        ids = list(dict.fromkeys(candidate_ids))
        name = CANDIDATE_PUBLISHABLE_MUNICIPALITIES.get(municipality_code)
        if name is None:
            reason = "solo hay dossier de municipios con código de Catastro verificado"
            return tuple(PreparedDossier(_shown(i), reason=reason) for i in ids)
        try:
            state = self._state(municipality_code)
        except _StateUnavailable as error:
            return tuple(PreparedDossier(_shown(i), reason=error.reason) for i in ids)
        public_ids = public_candidate_ids(state.approved())
        codes = self._codes(state)
        manifest: ComparisonManifest | str = self._manifest(municipality_code)
        return tuple(
            self._one(state, name, public_ids, manifest, codes, i, generated_on) for i in ids
        )

    def _write(self, municipality_code: str, prepared: PreparedDossier) -> DossierOutcome:
        if prepared.html is None:
            return DossierOutcome(prepared.candidate_id, reason=prepared.reason)
        try:
            path = self._sink.write(municipality_code, prepared.candidate_id, prepared.html)
        except DossierSinkError as error:
            return DossierOutcome(prepared.candidate_id, reason=str(error))
        return DossierOutcome(prepared.candidate_id, path=path, notes=prepared.notes)

    def _manifest(self, code: str) -> ComparisonManifest | str:
        """El manifiesto del municipio o el motivo (fijo) por el que no se puede usar."""
        try:
            manifest = self._comparisons.get_manifest(code)
        except ComparisonManifestFileError as error:
            return str(error)
        if manifest is None:
            return "sin manifiesto de imágenes de comparación; ejecuta imagenes-comparacion"
        return manifest

    def _codes(self, state: CandidateReviewState) -> dict[str, str] | str:
        """Código de inventario por `candidate_id` (solo aprobados vigentes) o el motivo."""
        try:
            listing = reconcile_inventory(state, self._inventory.codes(state.municipality_code))
        except (CandidateInventoryFileError, InvalidInventoryCodeError) as error:
            return f"inventario de candidatos no válido: {error}"
        return {item.candidate_id: item.code for item in listing.assigned}

    def _state(self, code: str) -> CandidateReviewState:
        try:
            report = self._candidates.get_report(code)
            if report is None:
                raise _StateUnavailable("sin fichero de candidatos; ejecuta candidatos-corte")
            if report.municipality_code != code:
                raise _StateUnavailable(
                    f"el fichero de candidatos es del municipio {report.municipality_code}"
                )
            return reconcile(report, self._reviews.reviews(code))
        except (CutCandidateFileError, CandidateReviewFileError) as error:
            raise _StateUnavailable(str(error)) from error
        except InvalidCandidateReviewError as error:
            raise _StateUnavailable(f"revisión no válida: {error}") from error

    def _one(
        self,
        state: CandidateReviewState,
        municipality_name: str,
        public_ids: dict[str, str],
        manifest: ComparisonManifest | str,
        codes: dict[str, str] | str,
        candidate_id: str,
        generated_on: date,
    ) -> PreparedDossier:
        if not is_candidate_id(candidate_id):
            return PreparedDossier(_INVALID_ID, reason="el identificador no es de 16 hexadecimales")
        reviewed = _find(state, candidate_id)
        if reviewed is None:
            if any(r.candidate_id == candidate_id for r in state.orphans):
                return _fail(candidate_id, "revisión huérfana: el candidato ya no existe")
            return _fail(candidate_id, "no existe en el municipio")
        if reviewed.status != "approved":
            return _fail(candidate_id, _STATUS_REASON[reviewed.status])
        # #237: con doble revisión o desempate, basta una nota de prueba entre las usadas.
        if any(is_provisional_review(review.review_note) for review in reviewed.used):
            return _fail(
                candidate_id,
                "la revisión es provisional (de prueba): rehaz la revisión antes de generar",
            )
        if isinstance(manifest, str):
            return _fail(candidate_id, manifest)
        if isinstance(codes, str):
            return _fail(candidate_id, codes)
        try:
            sheet, notes = self._sheet(reviewed.candidate, codes.get(candidate_id))
        except (ConnectionsError, OfficialWidthError, InvalidDossierError) as error:
            return _fail(candidate_id, f"ficha de inventario: {error}")
        except PublishedLayerFileError as error:
            return _fail(candidate_id, f"ficha de inventario: capa publicada no válida: {error}")
        try:
            historic, frame_notes = self._historic_frames(reviewed.candidate)
        except HistoricFrameEvidenceError as error:
            return _fail(candidate_id, str(error))
        notes = (*notes, *frame_notes)
        try:
            dossier = Dossier(
                identification=DossierIdentification(
                    municipality_code=state.municipality_code,
                    municipality_name=municipality_name,
                    public_id=public_ids[candidate_id],
                    map=build_dossier_map(reviewed.candidate.stretch),
                ),
                card=build_candidate_card(reviewed.candidate),
                generated_on=generated_on,
                images=self._series(reviewed.candidate, manifest),
                inventory=sheet,
                historic_frames=historic,
            )
            html = render_dossier(dossier)
        except MissingCatastroDateError as error:
            return _fail(candidate_id, f"no publicable: {error}")
        except ComparisonManifestNotUsableError as error:
            return _fail(candidate_id, f"manifiesto de imágenes no utilizable: {error.reason}")
        except ComparisonNotPublishableError as error:
            return _fail(candidate_id, f"imágenes no publicables: {error.reason}")
        except ComparisonImageUnavailableError as error:
            return _fail(candidate_id, str(error))
        except (InvalidDossierError, DossierTooLargeError) as error:
            return _fail(candidate_id, str(error))
        violations = check_dossier(html)
        if violations:
            rules = ", ".join(sorted({v.rule for v in violations}))
            return _fail(candidate_id, f"el dossier incumple las comprobaciones de texto: {rules}")
        return PreparedDossier(candidate_id, dossier=dossier, html=html, notes=notes)

    def _historic_frames(
        self, candidate: CutCandidate
    ) -> tuple[DossierHistoricFrames | None, tuple[str, ...]]:
        """Sección de fotogramas históricos (#628): sin fuente no hay sección ni aviso; sin
        textos con el visto bueno vigente se omite con un aviso; con ellos se leen los
        encajes (todo o nada: una incoherencia es un fallo del tramo)."""
        if self._frames is None:
            return None, ()
        if not historic_frames_texts_approved(self._frame_texts_validation):
            return None, (FRAMES_TEXTS_NOT_APPROVED,)
        found = self._frames.frames_for(
            candidate.municipality_code, candidate.candidate_id, candidate_fingerprint(candidate)
        )
        return found, ()

    def _sheet(
        self, candidate: CutCandidate, code: str | None
    ) -> tuple[InventorySheet, tuple[str, ...]]:
        """Ficha de inventario del tramo (#381) y los avisos de lo que faltó o se retiró."""
        stretch: Stretch = tuple(
            tuple((float(x), float(y)) for x, y in line)
            for line in candidate.stretch.lines
            if len(line) >= 2
        )
        found = self._connections.execute(candidate.municipality_code, stretch)
        width = self._official_width.execute(candidate.municipality_code, found.livestock_matches)
        notes: list[str] = []
        if found.missing_layers:
            notes.append(f"capas no publicadas: {', '.join(found.missing_layers)}")
        withheld = found.names_withheld + width.names_withheld
        if withheld:
            notes.append(f"nombres de vía retirados: {withheld}")
        sheet = InventorySheet(
            stretch_m=stretch,
            inventory_code=code,
            connections=found.connections,
            official_width=width.width,
        )
        return sheet, tuple(notes)

    def _series(self, candidate: CutCandidate, manifest: ComparisonManifest) -> DossierImageSeries:
        """Serie de imágenes del tramo: coherencia del manifiesto (#172), bytes de la caché
        (solo lectura, sha256 comprobado) y construcción pura (#193)."""
        notes = check_comparison_manifest(manifest, candidate.municipality_code)
        comparison = manifest.stretch(candidate.candidate_id)
        published = build_published_comparison(candidate.stretch, comparison)
        assert comparison is not None  # build_published_comparison lo garantiza
        content: dict[tuple[int, str], bytes] = {}
        for index, window in enumerate(comparison.windows):
            for image in window.images:
                content[(index, image.slot)] = self._image_bytes.get_bytes(image)
        return build_dossier_images(published, notes, lambda i, slot: content[(i, slot)])


def _find(state: CandidateReviewState, candidate_id: str) -> ReviewedCandidate | None:
    for item in state.candidates:
        if item.candidate.candidate_id == candidate_id:
            return item
    return None


def _shown(candidate_id: str) -> str:
    return candidate_id if is_candidate_id(candidate_id) else _INVALID_ID


def _fail(candidate_id: str, reason: str) -> PreparedDossier:
    return PreparedDossier(candidate_id, reason=reason)
