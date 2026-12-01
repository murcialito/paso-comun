"""Dobles y fábricas sintéticas de la lectura de señales de franja (historia #467).

Todo sintético: ninguna geometría, referencia ni uso SIGPAC es real.
"""

from collections.abc import Iterable
from datetime import date

from parcel_intel.domain.discrepancy import (
    Discrepancy,
    SourceRef,
    TrailRef,
)
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.geometry import MultiLineGeometry
from parcel_intel.domain.parcel_strip import PARCEL_STRIP_METHOD
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_legal_status import LivestockTrailPiece
from parcel_intel.domain.strip_occupation import OCCUPATION_METHOD
from parcel_intel.domain.strip_parcel_sources import (
    Confidence,
    PieceSignal,
    SignalOutcome,
    StripSignalFile,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError

CATASTRO_PROVENANCE = Provenance(
    "Catastro (sintético)",
    "https://example.invalid/catastro",
    date(2026, 11, 30),
    "INSPIRE v1.0",
    Redistribution.INTERNAL_ONLY,
)
OLDER_CATASTRO_PROVENANCE = Provenance(
    "Catastro (sintético)",
    "https://example.invalid/catastro-2",
    date(2026, 3, 4),
    "INSPIRE v1.0",
    Redistribution.INTERNAL_ONLY,
)
SIGPAC_PROVENANCE = Provenance(
    "SIGPAC (sintético)",
    "https://example.invalid/sigpac",
    date(2026, 11, 29),
    "asumido",
    Redistribution.INTERNAL_ONLY,
)


def piece(
    piece_id: str,
    code: str | None = None,
    name: str | None = None,
    trail_type: str = "Vereda",
    municipality: str = "28043",
) -> LivestockTrailPiece:
    return LivestockTrailPiece(
        piece_id,
        code or piece_id.split("-")[0],
        name or f"Vía {piece_id}",
        trail_type,
        municipality,
    )


def signal(
    piece_id: str,
    outcome: SignalOutcome = "indicio",
    confidence: Confidence | None = "media",
    fraction: float | None = 0.4,
    code: str | None = None,
    name: str | None = None,
) -> PieceSignal:
    if outcome != "indicio":
        confidence = None
    if outcome in ("no_evaluable", "sin_datos"):
        fraction = None
    return PieceSignal(
        piece_id,
        code or piece_id.split("-")[0],
        name or f"Vía {piece_id}",
        outcome,
        confidence,
        fraction,
    )


def catastro_file(
    *pieces: PieceSignal,
    provenance: Iterable[Provenance] = (CATASTRO_PROVENANCE,),
    municipality: str = "28043",
) -> StripSignalFile:
    return StripSignalFile(
        "parcela_en_franja",
        municipality,
        PARCEL_STRIP_METHOD,
        True,
        tuple(pieces),
        tuple(provenance),
    )


def sigpac_file(*pieces: PieceSignal, municipality: str = "28043") -> StripSignalFile:
    return StripSignalFile(
        "ocupacion_franja_sigpac",
        municipality,
        OCCUPATION_METHOD,
        False,
        tuple(pieces),
        (SIGPAC_PROVENANCE,),
    )


class FakeSignals:
    """`StripSignalSource`: un fichero, «sin fichero» (None) o un error; cuenta lecturas."""

    def __init__(self, file: StripSignalFile | None, error: Exception | None = None) -> None:
        self._file = file
        self._error = error
        self.calls: list[str] = []

    def read(self, municipality_code: str) -> StripSignalFile:
        self.calls.append(municipality_code)
        if self._error is not None:
            raise self._error
        if self._file is None:
            raise StripSignalUnavailableError
        return self._file


def invalid_signals() -> FakeSignals:
    return FakeSignals(None, StripSignalFileError())


LINE = MultiLineGeometry(lines=(((465000.0, 4440000.0), (465200.0, 4440000.0)),), srid=25830)


def discrepancy(
    subject_kind: SourceKind,
    subject_id: str,
    counterpart_kind: SourceKind,
    counterpart_ids: tuple[str, ...] = (),
) -> Discrepancy:
    def source(kind: SourceKind) -> SourceRef:
        return SourceRef(kind, CATASTRO_PROVENANCE, None)

    return Discrepancy(
        kind="AUSENTE_EN_FUENTE",
        zone=LINE,
        subject=TrailRef(subject_id, source(subject_kind)),
        counterpart_source=source(counterpart_kind),
        counterpart_trails=tuple(TrailRef(i, source(counterpart_kind)) for i in counterpart_ids),
        confidence=0.5,
        evidence=(),
        criterion=CRITERION,
    )
