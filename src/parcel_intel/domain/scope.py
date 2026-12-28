"""Ámbito del hito por tandas: una tabla en el dominio (historia #963, ADR 0166).

`SCOPE_BATCHES` declara las tandas (en `preparacion` solo tubería interna en `data/derived/`;
en `publicada` entran en lo publicado y en `curated/`) y `SCOPE_MUNICIPALITIES` los municipios
de cada una, con su código de Catastro. Añadir municipios es añadir entradas; las invariantes
se comprueban al importar. Las funciones leen las dos globales en cada llamada (un test las
puede sustituir con `monkeypatch.setattr`). Solo stdlib y sin imports de otros módulos de
`domain`.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import Enum

_FIVE_DIGITS = re.compile(r"\d{5}")


class CadastreCodeStatus(Enum):
    VERIFIED = "verificado"
    PENDING_LOCAL = "pendiente_local"
    UNKNOWN = "desconocido"


@dataclass(frozen=True)
class CadastreMunicipality:
    """Código de Catastro de un municipio del ámbito (historia #511; enmienda del ADR 0048 §7)."""

    ine_code: str  # 5 dígitos (INE)
    cadastre_code: str | None  # 5 dígitos de Catastro; None si desconocido
    name: str  # nombre del límite del IGN (el del índice del visor)
    cadastre_name: str | None  # nombre de Catastro (título del feed ATOM), para Consulta_DNPPP
    status: CadastreCodeStatus
    evidence: str  # procedencia corta; el detalle está en REGISTRY.md

    def __post_init__(self) -> None:
        if not _FIVE_DIGITS.fullmatch(self.ine_code):
            raise ValueError("código INE de 5 dígitos esperado")
        if self.cadastre_code is not None and not _FIVE_DIGITS.fullmatch(self.cadastre_code):
            raise ValueError(f"{self.ine_code}: código de Catastro de 5 dígitos esperado")
        unknown = self.status is CadastreCodeStatus.UNKNOWN
        if unknown != (self.cadastre_code is None):
            raise ValueError(
                f"{self.ine_code}: un código `desconocido` no lleva código de Catastro y "
                "uno con código no puede ser `desconocido`"
            )
        if not self.name.strip():
            raise ValueError(f"{self.ine_code}: falta el nombre del límite del IGN")


_EVIDENCE_LOCAL_CHECK = (
    "feed ATOM INSPIRE de Catastro (Madrid), consulta 2026-12-03; WFS y Consulta_DNPPP, "
    "CA6 de #511 en local 2026-12-05 y 2026-12-10"
)

_PILOT_CADASTRE: tuple[CadastreMunicipality, ...] = (
    CadastreMunicipality(
        ine_code="28043",
        cadastre_code="28043",
        name="Colmenar de Oreja",
        cadastre_name="COLMENAR DE OREJA",
        status=CadastreCodeStatus.VERIFIED,
        evidence="WFS y Consulta_DNPPP, historia #37, ADR 0028",
    ),
    CadastreMunicipality(
        ine_code="28013",
        cadastre_code="28013",
        name="Aranjuez",
        cadastre_name="ARANJUEZ",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_LOCAL_CHECK,
    ),
    CadastreMunicipality(
        ine_code="28052",
        cadastre_code="28052",
        name="Chinchón",
        cadastre_name="CHINCHON",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_LOCAL_CHECK,
    ),
    CadastreMunicipality(
        ine_code="28019",
        cadastre_code="28019",
        name="Belmonte de Tajo",
        cadastre_name="BELMONTE DE TAJO",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_LOCAL_CHECK,
    ),
    CadastreMunicipality(
        ine_code="28170",
        cadastre_code="28170",
        name="Villaconejos",
        cadastre_name="VILLACONEJOS",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_LOCAL_CHECK,
    ),
    CadastreMunicipality(
        ine_code="28180",
        cadastre_code="28180",
        name="Villarejo de Salvanés",
        cadastre_name="VILLAREJO DE SALVANES",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_LOCAL_CHECK,
    ),
    CadastreMunicipality(
        ine_code="28157",
        cadastre_code="28157",
        name="Valdelaguna",
        cadastre_name="VALDELAGUNA",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_LOCAL_CHECK,
    ),
)


_EVIDENCE_BATCH_1 = (
    "feed ATOM INSPIRE de Catastro (Madrid), consulta 2026-12-24; WFS y Consulta_DNPPP, "
    "comprobación local 2026-12-24 con el método de #511 (historia #965)"
)

_BATCH_1_CADASTRE: tuple[CadastreMunicipality, ...] = (
    CadastreMunicipality(
        ine_code="28040",
        cadastre_code="28040",
        name="Ciempozuelos",
        cadastre_name="CIEMPOZUELOS",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_BATCH_1,
    ),
    CadastreMunicipality(
        ine_code="28147",
        cadastre_code="28147",
        name="Titulcia",
        cadastre_name="TITULCIA",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_BATCH_1,
    ),
    CadastreMunicipality(
        ine_code="28091",
        cadastre_code="28091",
        name="Morata de Tajuña",
        cadastre_name="MORATA DE TAJUÑA",
        status=CadastreCodeStatus.VERIFIED,
        evidence=_EVIDENCE_BATCH_1,
    ),
)


class ScopeStage(Enum):
    PREPARATION = "preparacion"  # solo tubería interna en data/derived/
    REVIEW = "revision"  # además, indicios al backoffice (ADR 0168); nada a site/ ni curated/
    PUBLISHED = "publicada"  # entra en lo publicado y en curated/


_BATCH_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")


@dataclass(frozen=True)
class ScopeBatch:
    batch_id: str
    stage: ScopeStage
    decided_on: date  # fecha de la decisión del fundador
    decision: str  # dónde consta (historia, ADR, comentario)

    def __post_init__(self) -> None:
        if not _BATCH_ID.fullmatch(self.batch_id):
            raise ValueError(f"id de tanda inválido: {self.batch_id!r}")
        if not self.decision.strip():
            raise ValueError(f"{self.batch_id}: falta dónde consta la decisión")


@dataclass(frozen=True)
class ScopeMunicipality:
    batch_id: str
    cadastre: CadastreMunicipality

    @property
    def ine_code(self) -> str:
        return self.cadastre.ine_code


SCOPE_BATCHES: tuple[ScopeBatch, ...] = (
    ScopeBatch("piloto", ScopeStage.PUBLISHED, date(2026, 11, 25), "historia 0021, ADR 0021"),
    ScopeBatch(
        "lote-1",
        ScopeStage.PUBLISHED,
        date(2026, 12, 28),
        "decisión del fundador en #1077 (2026-12-26) y cierre de la tanda en la PR #1092, historia #1083",
    ),
)

SCOPE_MUNICIPALITIES: tuple[ScopeMunicipality, ...] = tuple(
    [
        *(ScopeMunicipality("piloto", entry) for entry in _PILOT_CADASTRE),
        *(ScopeMunicipality("lote-1", entry) for entry in _BATCH_1_CADASTRE),
    ]
)


class UnknownScopeBatchError(ValueError):
    """La tanda no existe en la tabla del ámbito."""

    def __init__(self, batch_id: str) -> None:
        self.batch_id = batch_id
        valid = ", ".join(batch.batch_id for batch in SCOPE_BATCHES)
        super().__init__(f"tanda {batch_id!r} desconocida; tandas válidas: {valid}")


class ScopeBatchNotInReviewError(ValueError):
    """La tanda existe pero no está en `revision` (ADR 0168)."""

    def __init__(self, batch_id: str, stage: ScopeStage) -> None:
        self.batch_id = batch_id
        self.stage = stage
        super().__init__(f"tanda {batch_id!r} en {stage.value}: no está en revisión")


def check_scope(batches: Sequence[ScopeBatch], entries: Sequence[ScopeMunicipality]) -> None:
    """`ValueError` si hay tandas repetidas, entradas en tandas no declaradas, tandas sin
    municipios, o un INE o un código de Catastro repetido entre tandas."""
    ids = [batch.batch_id for batch in batches]
    for batch_id in dict.fromkeys(ids):
        if ids.count(batch_id) > 1:
            raise ValueError(f"ámbito: tanda repetida {batch_id}")
    declared = set(ids)
    for entry in entries:
        if entry.batch_id not in declared:
            raise ValueError(f"ámbito: {entry.ine_code} en la tanda no declarada {entry.batch_id}")
    used = {entry.batch_id for entry in entries}
    for batch_id in ids:
        if batch_id not in used:
            raise ValueError(f"ámbito: la tanda {batch_id} no tiene municipios")
    ines = [entry.ine_code for entry in entries]
    for ine in dict.fromkeys(ines):
        if ines.count(ine) > 1:
            raise ValueError(f"ámbito: código INE repetido {ine}")
    codes = [e.cadastre.cadastre_code for e in entries if e.cadastre.cadastre_code is not None]
    for code in dict.fromkeys(codes):
        if codes.count(code) > 1:
            raise ValueError(f"ámbito: código de Catastro repetido {code}")


check_scope(SCOPE_BATCHES, SCOPE_MUNICIPALITIES)


def scope_batch(batch_id: str) -> ScopeBatch:
    for batch in SCOPE_BATCHES:
        if batch.batch_id == batch_id:
            return batch
    raise UnknownScopeBatchError(batch_id)


def batch_codes(batch_id: str) -> tuple[str, ...]:
    scope_batch(batch_id)
    return tuple(e.ine_code for e in SCOPE_MUNICIPALITIES if e.batch_id == batch_id)


def published_codes() -> tuple[str, ...]:
    published = {b.batch_id for b in SCOPE_BATCHES if b.stage is ScopeStage.PUBLISHED}
    return tuple(e.ine_code for e in SCOPE_MUNICIPALITIES if e.batch_id in published)


def all_scope_codes() -> tuple[str, ...]:
    return tuple(e.ine_code for e in SCOPE_MUNICIPALITIES)


def scope_municipality(ine_code: str) -> ScopeMunicipality | None:
    for entry in SCOPE_MUNICIPALITIES:
        if entry.ine_code == ine_code:
            return entry
    return None


def unpublished_codes(codes: Iterable[str]) -> tuple[tuple[str, str], ...]:
    """`(ine, tanda)` de los códigos que están en una tanda no publicada; orden de entrada."""
    preparation = {b.batch_id for b in SCOPE_BATCHES if b.stage is not ScopeStage.PUBLISHED}
    found: dict[str, str] = {}
    for code in codes:
        entry = scope_municipality(code)
        if entry is not None and entry.batch_id in preparation:
            found.setdefault(code, entry.batch_id)
    return tuple(found.items())


def review_batch_codes(batch_id: str) -> tuple[str, ...]:
    """INE de una tanda en `revision`; `UnknownScopeBatchError` o `ScopeBatchNotInReviewError`."""
    batch = scope_batch(batch_id)
    if batch.stage is not ScopeStage.REVIEW:
        raise ScopeBatchNotInReviewError(batch_id, batch.stage)
    return batch_codes(batch_id)


def review_batch_ids() -> tuple[str, ...]:
    """Tandas en `revision`, en el orden de `SCOPE_BATCHES`."""
    return tuple(b.batch_id for b in SCOPE_BATCHES if b.stage is ScopeStage.REVIEW)
