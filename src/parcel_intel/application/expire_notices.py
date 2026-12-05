"""Caducidad por lotes y borrado a petición de los avisos (historia #373; ADR 0058 y 0099).

Casos de uso de `avisos caducidad|borrar|verificar`, sobre el port del almacén de #370 y las
funciones de plazos de #367. Sin reloj (la fecha llega por parámetro), sin LLM y sin red propia.
Ninguna salida lleva fotos, correos, puntos marcados, claves de objeto ni credenciales.

Qué se conserva: solo `decisiones/<código>.json` (sin datos personales) y, si el aviso se retira,
`retiradas/<código>.json`. Todo lo demás tiene plazo. El registro de retirada se escribe al final y
solo si se borró todo lo del aviso: repetir el comando completa lo que falló.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from typing import Final

from parcel_intel.domain.notice import (
    CONTACT_DAYS_AFTER_DECISION,
    CONTACT_MAX_DAYS_FROM_RECEIPT,
    NOTICE_CODE_RE,
    InvalidTransitionError,
    Notice,
    NoticeStatus,
    retention_deadlines,
    unmoderated_expiry,
    withdraw,
)
from parcel_intel.domain.notice_moderation import (
    CONTACT_PREFIX,
    DECISION_PREFIX,
    PENDING_PREFIX,
    NoticeDecisionDocument,
    NoticeDocumentError,
    NoticeRecordError,
    PendingNoticeDocument,
    contact_received_on,
    parse_decision,
    parse_pending_notice,
    to_notice,
)
from parcel_intel.domain.notice_withdrawal import (
    WITHDRAWAL_PREFIX,
    WithdrawalDocument,
    WithdrawalError,
    WithdrawalReason,
    parse_withdrawal,
    serialize_withdrawal,
    withdrawal_key,
)
from parcel_intel.ports.notice_store import (
    NoticeBucket,
    NoticeObjectExists,
    NoticeObjectMissing,
    NoticeStore,
    NoticeStoreError,
)
from parcel_intel.ports.published_trail_ids import PublishedTrailIds, PublishedTrailsError

_CODE: Final = f"({NOTICE_CODE_RE.pattern})"
_PENDING_OBJECT_RE: Final = re.compile(
    rf"{re.escape(PENDING_PREFIX)}{_CODE}/(?:aviso\.json|foto-[12]\.jpg)"
)
_CONTACT_RE: Final = re.compile(rf"{re.escape(CONTACT_PREFIX)}{_CODE}\.json")
_DECISION_RE: Final = re.compile(rf"{re.escape(DECISION_PREFIX)}{_CODE}\.json")
_WITHDRAWAL_RE: Final = re.compile(rf"{re.escape(WITHDRAWAL_PREFIX)}{_CODE}\.json")
_AVISO_SUFFIX: Final = "/aviso.json"

REASON_UNMODERATED: Final = "sin moderar: pasados 3 meses desde la recepción"
REASON_REJECTED_PHOTO: Final = "rechazada: pasados 7 días desde la decisión"
REASON_ORIGINAL_APPROVED: Final = "original de un aviso aprobado: ya no se conserva"
REASON_POINT_DECIDED: Final = "aviso decidido: el punto marcado ya no se conserva"
REASON_CONTACT: Final = "pasados 30 días desde la decisión o 120 desde la recepción"
REASON_WITHDRAWN: Final = "aviso retirado: ya no se conserva"
REASON_TRAIL_GONE: Final = "el tramo ya no figura entre los publicados"


class ItemKind(StrEnum):
    DEADLINE = "plazo"  # supera su plazo máximo: `verificar` falla
    WITHDRAWAL = "retirada"  # retirada pendiente porque el tramo ya no se publica


@dataclass(frozen=True)
class ExpiryItem:
    code: str
    bucket: NoticeBucket
    key: str
    what: str  # «foto», «punto marcado», «contacto», «foto publicada»
    reason: str
    kind: ItemKind = ItemKind.DEADLINE

    def line(self) -> str:
        return f"{self.code}: {self.what} — {self.reason}"


@dataclass(frozen=True)
class CodePlan:
    code: str
    items: tuple[ExpiryItem, ...]
    withdrawal: WithdrawalReason | None = None


@dataclass(frozen=True)
class ExpiryPlan:
    plans: tuple[CodePlan, ...]
    errors: tuple[str, ...] = ()

    @property
    def items(self) -> tuple[ExpiryItem, ...]:
        return tuple(item for plan in self.plans for item in plan.items)


@dataclass(frozen=True)
class ExpiryResult:
    ok: bool
    lines: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


@dataclass
class _CodeObjects:
    pending: list[str] = field(default_factory=list)
    contact: bool = False
    decision: bool = False
    withdrawal: bool = False


class _Failure(Exception):
    """Fallo con un mensaje apto para imprimir."""


def _contact_deadline(received_on: date) -> date:
    return min(
        unmoderated_expiry(received_on) + timedelta(days=CONTACT_DAYS_AFTER_DECISION),
        received_on + timedelta(days=CONTACT_MAX_DAYS_FROM_RECEIPT),
    )


class ExpireNoticesUseCase:
    def __init__(self, store: NoticeStore, trails: PublishedTrailIds) -> None:
        self._store = store
        self._trails = trails

    # --- API pública ----------------------------------------------------------------------

    def preview(self, today: date) -> ExpiryResult:
        """`avisos caducidad` sin `--aplicar`: lista lo que se borraría y no toca nada."""
        return self._guarded(lambda: self._preview(today))

    def apply(self, today: date) -> ExpiryResult:
        """`avisos caducidad --aplicar`."""
        return self._guarded(lambda: self._apply(today))

    def delete_on_request(self, code: str, today: date) -> ExpiryResult:
        """`avisos borrar <código>`."""
        return self._guarded(lambda: self._delete_on_request(code, today))

    def verify(self, today: date) -> ExpiryResult:
        """`avisos verificar`: sale con 1 si algo supera su plazo máximo."""
        return self._guarded(lambda: self._verify(today))

    # --- Plumbing ---------------------------------------------------------------------------

    @staticmethod
    def _guarded(action: Callable[[], ExpiryResult]) -> ExpiryResult:
        try:
            return action()
        except _Failure as failure:
            return ExpiryResult(False, errors=(str(failure),))
        except NoticeStoreError as error:
            return ExpiryResult(False, errors=(f"almacén: {error}",))

    # --- Plan ---------------------------------------------------------------------------------

    def _plan(self, today: date) -> ExpiryPlan:
        pending_objects = self._store.list(NoticeBucket.PENDIENTES, "")
        published = {o.key for o in self._store.list(NoticeBucket.PUBLICADAS, "")}
        by_code: dict[str, _CodeObjects] = {}
        for obj in pending_objects:
            for regex, setter in (
                (_PENDING_OBJECT_RE, lambda c, k: c.pending.append(k)),
                (_CONTACT_RE, lambda c, k: setattr(c, "contact", True)),
                (_DECISION_RE, lambda c, k: setattr(c, "decision", True)),
                (_WITHDRAWAL_RE, lambda c, k: setattr(c, "withdrawal", True)),
            ):
                match = regex.fullmatch(obj.key)
                if match is not None:
                    setter(by_code.setdefault(match.group(1), _CodeObjects()), obj.key)
                    break
        plans: list[CodePlan] = []
        errors: list[str] = []
        trail_cache: dict[tuple[str, str], frozenset[str] | None] = {}
        for code in sorted(by_code):
            try:
                plan = self._plan_code(code, by_code[code], published, today, trail_cache)
            except _Failure as failure:
                errors.append(str(failure))
                continue
            if plan.items or plan.withdrawal is not None:
                plans.append(plan)
        return ExpiryPlan(tuple(plans), tuple(errors))

    def _read_decision(self, code: str) -> NoticeDecisionDocument:
        try:
            decision = parse_decision(self._store.read(NoticeBucket.PENDIENTES, _decision(code)))
        except (NoticeRecordError, NoticeObjectMissing):
            raise _Failure(f"{code}: la decisión guardada no es válida") from None
        if decision.code != code:
            raise _Failure(f"{code}: la decisión guardada es de otro aviso")
        return decision

    def _read_pending(self, code: str) -> PendingNoticeDocument:
        try:
            doc = parse_pending_notice(
                self._store.read(NoticeBucket.PENDIENTES, f"{PENDING_PREFIX}{code}{_AVISO_SUFFIX}")
            )
        except (NoticeDocumentError, NoticeObjectMissing):
            raise _Failure(f"{code}: aviso no válido") from None
        if doc.code != code:
            raise _Failure(f"{code}: aviso no válido")
        return doc

    def _plan_code(
        self,
        code: str,
        found: _CodeObjects,
        published: set[str],
        today: date,
        trail_cache: dict[tuple[str, str], frozenset[str] | None],
    ) -> CodePlan:
        pending_items = [
            (key, "punto marcado" if key.endswith(_AVISO_SUFFIX) else "foto")
            for key in sorted(found.pending)
        ]
        contact_key = f"{CONTACT_PREFIX}{code}.json"
        items: list[ExpiryItem] = []

        def add(
            bucket: NoticeBucket,
            key: str,
            what: str,
            reason: str,
            kind: ItemKind = ItemKind.DEADLINE,
        ) -> None:
            items.append(ExpiryItem(code, bucket, key, what, reason, kind))

        if found.withdrawal:
            try:
                withdrawn = parse_withdrawal(
                    self._store.read(NoticeBucket.PENDIENTES, withdrawal_key(code))
                )
            except (WithdrawalError, NoticeObjectMissing):
                raise _Failure(f"{code}: el registro de retirada no es válido") from None
            if withdrawn.code != code:
                raise _Failure(f"{code}: el registro de retirada es de otro aviso")
            for key, what in pending_items:
                add(NoticeBucket.PENDIENTES, key, what, REASON_WITHDRAWN)
            if found.contact:
                add(NoticeBucket.PENDIENTES, contact_key, "contacto", REASON_WITHDRAWN)
            if found.decision:
                for photo in self._read_decision(code).published_photos:
                    if photo.key in published:
                        add(NoticeBucket.PUBLICADAS, photo.key, "foto publicada", REASON_WITHDRAWN)
            return CodePlan(code, tuple(items))

        if found.decision:
            decision = self._read_decision(code)
            notice = _decided_notice(code, decision)
            deadlines = retention_deadlines(notice)
            approved = decision.status is NoticeStatus.APROBADO
            for key, what in pending_items:
                if what == "punto marcado":
                    if deadlines.point_delete_on <= today:
                        add(NoticeBucket.PENDIENTES, key, what, REASON_POINT_DECIDED)
                elif approved:
                    add(NoticeBucket.PENDIENTES, key, what, REASON_ORIGINAL_APPROVED)
                elif deadlines.photo_delete_on is not None and deadlines.photo_delete_on <= today:
                    add(NoticeBucket.PENDIENTES, key, what, REASON_REJECTED_PHOTO)
            if found.contact and deadlines.contact_delete_on <= today:
                add(NoticeBucket.PENDIENTES, contact_key, "contacto", REASON_CONTACT)
            if approved and self._trail_gone(decision, trail_cache):
                for photo in decision.published_photos:
                    if photo.key in published:
                        add(
                            NoticeBucket.PUBLICADAS,
                            photo.key,
                            "foto publicada",
                            REASON_TRAIL_GONE,
                            ItemKind.WITHDRAWAL,
                        )
                return CodePlan(code, tuple(items), WithdrawalReason.TRAMO_NO_PUBLICADO)
            return CodePlan(code, tuple(items))

        if found.pending:
            doc = self._read_pending(code)
            deadlines = retention_deadlines(to_notice(doc))
            for key, what in pending_items:
                if deadlines.point_delete_on <= today:
                    add(NoticeBucket.PENDIENTES, key, what, REASON_UNMODERATED)
            if found.contact and deadlines.contact_delete_on <= today:
                add(NoticeBucket.PENDIENTES, contact_key, "contacto", REASON_CONTACT)
            return CodePlan(code, tuple(items))

        if found.contact:  # el aviso ya se borró por plazo; el contacto tiene el suyo
            try:
                received = contact_received_on(
                    self._store.read(NoticeBucket.PENDIENTES, contact_key)
                )
            except (NoticeDocumentError, NoticeObjectMissing):
                raise _Failure(f"{code}: el contacto guardado no es válido") from None
            if _contact_deadline(received) <= today:
                add(NoticeBucket.PENDIENTES, contact_key, "contacto", REASON_CONTACT)
        return CodePlan(code, tuple(items))

    def _trail_gone(
        self,
        decision: NoticeDecisionDocument,
        cache: dict[tuple[str, str], frozenset[str] | None],
    ) -> bool:
        key = (decision.layer, decision.municipality)
        if key not in cache:
            try:
                cache[key] = self._trails.ids(*key)
            except PublishedTrailsError:
                raise _Failure(
                    f"{decision.code}: no se pudo leer la capa publicada en site/datos"
                ) from None
        ids = cache[key]
        return ids is None or decision.trail_public_id not in ids

    # --- caducidad ----------------------------------------------------------------------------

    @staticmethod
    def _summary(plan: ExpiryPlan) -> str:
        codes = sum(1 for p in plan.plans if p.items or p.withdrawal)
        return f"resumen: {len(plan.items)} objetos de {codes} avisos"

    def _preview(self, today: date) -> ExpiryResult:
        plan = self._plan(today)
        lines = [item.line() for item in plan.items]
        if not plan.items:
            lines.append("nada que borrar")
        lines.append(self._summary(plan))
        lines.append("simulación: no se ha tocado nada; añade --aplicar para borrar")
        return ExpiryResult(not plan.errors, tuple(lines), plan.errors)

    def _apply(self, today: date) -> ExpiryResult:
        plan = self._plan(today)
        lines: list[str] = []
        errors = list(plan.errors)
        for code_plan in plan.plans:
            failed = False
            for item in code_plan.items:
                try:
                    self._store.delete(item.bucket, item.key)
                except NoticeStoreError:
                    failed = True
                    errors.append(f"FALLO {code_plan.code}: no se pudo borrar {item.what}")
                    continue
                lines.append(f"borrado {item.line()}")
            if code_plan.withdrawal is not None and not failed:
                failed = not self._record_withdrawal(code_plan, today, errors)
                if not failed:
                    lines.append(f"{code_plan.code}: aviso retirado")
        lines.append(self._summary(plan))
        return ExpiryResult(not errors, tuple(lines), tuple(errors))

    def _record_withdrawal(self, code_plan: CodePlan, today: date, errors: list[str]) -> bool:
        assert code_plan.withdrawal is not None
        document = WithdrawalDocument(code_plan.code, today, code_plan.withdrawal)
        try:
            self._store.create(
                NoticeBucket.PENDIENTES,
                withdrawal_key(code_plan.code),
                serialize_withdrawal(document),
                "application/json",
            )
        except NoticeObjectExists:
            return True
        except NoticeStoreError:
            errors.append(f"FALLO {code_plan.code}: no se pudo registrar la retirada")
            return False
        return True

    # --- verificar ----------------------------------------------------------------------------

    def _verify(self, today: date) -> ExpiryResult:
        plan = self._plan(today)
        overdue = [item for item in plan.items if item.kind is ItemKind.DEADLINE]
        pending_withdrawals = [item for item in plan.items if item.kind is ItemKind.WITHDRAWAL]
        lines = [f"por retirar (tramo no publicado): {item.line()}" for item in pending_withdrawals]
        errors = [f"INCUMPLE {item.line()}" for item in overdue]
        errors.extend(plan.errors)
        if not errors:
            lines.append("verificado: nada supera su plazo máximo")
        else:
            lines.append(f"resumen: {len(overdue)} objetos superan su plazo")
        return ExpiryResult(not errors, tuple(lines), tuple(errors))

    # --- borrar a petición --------------------------------------------------------------------

    def _delete_on_request(self, code_arg: str, today: date) -> ExpiryResult:
        code = code_arg.strip().upper()
        if not NOTICE_CODE_RE.fullmatch(code):
            raise _Failure("el código de aviso no tiene el formato XXXX-XXXX-XXXX")
        objects = [
            o.key for o in self._store.list(NoticeBucket.PENDIENTES, "") if _belongs(o.key, code)
        ]
        if not objects:
            raise _Failure(f"{code}: no hay ningún dato con ese código")
        decision = self._read_decision(code) if _decision(code) in objects else None
        published = {o.key for o in self._store.list(NoticeBucket.PUBLICADAS, "")}
        to_delete: list[tuple[NoticeBucket, str, str]] = []
        for key in objects:
            if key.startswith(PENDING_PREFIX):
                what = "punto marcado" if key.endswith(_AVISO_SUFFIX) else "foto"
                to_delete.append((NoticeBucket.PENDIENTES, key, what))
            elif key.startswith(CONTACT_PREFIX):
                to_delete.append((NoticeBucket.PENDIENTES, key, "contacto"))
        if decision is not None:
            to_delete.extend(
                (NoticeBucket.PUBLICADAS, p.key, "foto publicada")
                for p in decision.published_photos
                if p.key in published
            )
        errors: list[str] = []
        lines: list[str] = []
        for bucket, key, what in to_delete:
            try:
                self._store.delete(bucket, key)
            except NoticeStoreError:
                errors.append(f"FALLO {code}: no se pudo borrar {what}")
                continue
            lines.append(f"{code}: borrado {what}")
        if errors:
            errors.append(f"{code}: borrado incompleto; repite el mismo comando")
            return ExpiryResult(False, tuple(lines), tuple(errors))
        withdrawn = withdrawal_key(code) in objects
        lines.extend(self._finish_deletion(code, decision, withdrawn, today, errors))
        return ExpiryResult(not errors, tuple(lines), tuple(errors))

    def _finish_deletion(
        self,
        code: str,
        decision: NoticeDecisionDocument | None,
        already_withdrawn: bool,
        today: date,
        errors: list[str],
    ) -> list[str]:
        if already_withdrawn:
            return [f"{code}: ya estaba retirado"]
        if decision is not None and decision.status is NoticeStatus.RECHAZADO:
            return [
                f"{code}: aviso rechazado; se borra lo que quedaba y se conserva solo la decisión "
                "sin datos personales"
            ]
        if decision is not None:  # un aviso pendiente (sin decisión) siempre se puede retirar
            try:
                withdraw(_decided_notice(code, decision), today)
            except InvalidTransitionError:
                errors.append(f"{code}: el estado del aviso no admite la retirada")
                return []
        plan = CodePlan(code, (), WithdrawalReason.A_PETICION)
        if not self._record_withdrawal(plan, today, errors):
            return []
        lines = [f"{code}: aviso retirado; solo se conserva el registro de retirada sin datos"]
        if decision is not None and decision.status is NoticeStatus.APROBADO:
            lines.append(
                f"la copia publicada sale del sitio en la siguiente publicación: retira "
                f"curated/avisos/{decision.municipality}/{decision.public_id}.json en una PR"
            )
        return lines


def _decision(code: str) -> str:
    return f"{DECISION_PREFIX}{code}.json"


def _belongs(key: str, code: str) -> bool:
    return (
        key.startswith(f"{PENDING_PREFIX}{code}/")
        and _PENDING_OBJECT_RE.fullmatch(key) is not None
        or key in (f"{CONTACT_PREFIX}{code}.json", _decision(code), withdrawal_key(code))
    )


def _decided_notice(code: str, decision: NoticeDecisionDocument) -> Notice:
    return Notice(
        notice_code=code,
        trail_public_id=decision.trail_public_id,
        stance=decision.stance,
        visit_month=decision.visit_month,
        received_on=decision.received_on,
        status=decision.status,
        decided_on=decision.decided_on,
        reviewed_by=decision.moderated_by,
        reason=decision.reason,
    )
