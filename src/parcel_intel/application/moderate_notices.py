"""Moderación local de avisos ciudadanos (historia #428, hija C de #370; ADR 0058 y 0099).

Casos de uso de `avisos listar|revisar|tapar|aprobar|rechazar`. Nada llama a un LLM ni a un
detector de caras o matrículas: las zonas las marca una persona. Ninguna salida lleva bytes de
foto, correo, punto marcado ni credenciales. Sin reloj: la fecha de hoy llega por parámetro.

Estado de una decisión (CA10): `decisiones/<código>.json` se escribe con «crear solo si no
existe». Quien llega segunda sale con 1 sin dejar copias publicadas huérfanas. Un fallo posterior
a la decisión se arregla repitiendo el mismo comando, que solo completa lo pendiente.
"""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final

from parcel_intel.domain.human_review import github_user_key
from parcel_intel.domain.jpeg_segments import inspect_jpeg
from parcel_intel.domain.notice import (
    NOTICE_CODE_RE,
    REJECTED_PHOTO_DAYS,
    InvalidTransitionError,
    NoticeStatus,
    RejectionReason,
    approve,
    reject,
)
from parcel_intel.domain.notice_moderation import (
    DECISION_PREFIX,
    FREE_TIER_BYTES,
    MODERATION_CHECKLIST,
    OPAQUE_MAX_CHANNEL,
    PENDING_PREFIX,
    ChecklistError,
    NoticeDecisionDocument,
    NoticeDocumentError,
    NoticeRecordError,
    PendingNoticeDocument,
    PublishedPhoto,
    RedactionZone,
    RosterError,
    StoredPhoto,
    ZoneError,
    checklist_template,
    contact_key,
    contact_message,
    days_to_expiry,
    decision_key,
    is_moderator,
    output_size,
    parse_checklist,
    parse_contact,
    parse_decision,
    parse_pending_notice,
    parse_zones,
    pending_notice_key,
    pending_photo_key,
    published_photo_key,
    registry_record_from,
    serialize_decision,
    serialize_registry_record,
    storage_warning,
    to_notice,
    verification_box,
)
from parcel_intel.ports.moderation_workspace import ModerationWorkspace, WorkspaceMissing
from parcel_intel.ports.moderator_roster import ModeratorRosterSource
from parcel_intel.ports.notice_store import (
    NoticeBucket,
    NoticeObjectExists,
    NoticeObjectMissing,
    NoticeStore,
    NoticeStoreError,
)
from parcel_intel.ports.photo_redaction import PhotoRedactionError, PhotoRedactor
from parcel_intel.ports.published_trail_ids import PublishedTrailIds, PublishedTrailsError

MANIFEST_CONTRACT: Final = "tapado@1"
PUBLISHED_CACHE_CONTROL: Final = "public, max-age=31536000, immutable"
# Un registro rechazado no lleva fotos, así que esta base no llega a ningún campo; solo evita
# exigir `PASO_COMUN_AVISOS_URL_PUBLICA` para rechazar.
_PLACEHOLDER_BASE_URL: Final = "https://sin-url.invalid"
_CODE_IN_KEY: Final = NOTICE_CODE_RE.pattern
_NOTICE_KEY_RE: Final = re.compile(rf"{re.escape(PENDING_PREFIX)}({_CODE_IN_KEY})/aviso\.json")
_DECISION_KEY_RE: Final = re.compile(rf"{re.escape(DECISION_PREFIX)}({_CODE_IN_KEY})\.json")
_PHOTO_FILE_RE: Final = re.compile(r"foto-([12])\.jpg")
_MANIFEST_ENTRY_KEYS: Final = frozenset(
    {"entrada_sha256", "zonas_sha256", "zonas", "salida_sha256", "ancho", "alto", "max_canal"}
)


@dataclass(frozen=True)
class ModerationResult:
    """Lo que el comando imprime: `lines` a stdout y `errors` a stderr; `ok` = salida 0."""

    ok: bool
    lines: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


class _Failure(Exception):
    """Fallo con un mensaje ya apto para imprimir (sin credenciales ni datos personales)."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _photo_number(name: str) -> int:
    match = _PHOTO_FILE_RE.fullmatch(name)
    if match is None:
        raise _Failure("nombre de foto no válido")
    return int(match.group(1))


def _percent(total: int) -> str:
    return f"{100 * total / FREE_TIER_BYTES:.1f}".replace(".", ",")


def _storage_lines(total_bytes: int) -> tuple[str, ...]:
    gigabytes = f"{total_bytes / 10**9:.2f}".replace(".", ",")
    lines = [f"almacenamiento: {gigabytes} GB de 10 GB ({_percent(total_bytes)} %)"]
    if storage_warning(total_bytes):
        lines.append("AVISO: más del 80 % de la capa gratuita de R2")
    return tuple(lines)


class ModerateNoticesUseCase:
    def __init__(
        self,
        store: NoticeStore,
        redactor: PhotoRedactor,
        workspace: ModerationWorkspace,
        roster: ModeratorRosterSource,
        trails: PublishedTrailIds,
        new_public_id: Callable[[], str],
        new_photo_name: Callable[[], str],
        public_base_url: str | None,
    ) -> None:
        self._store = store
        self._redactor = redactor
        self._workspace = workspace
        self._roster = roster
        self._trails = trails
        self._new_public_id = new_public_id
        self._new_photo_name = new_photo_name
        self._public_base_url = public_base_url

    # --- API pública ----------------------------------------------------------------------

    def list_pending(self, today: date) -> ModerationResult:
        try:
            return self._list_pending(today)
        except NoticeStoreError as error:
            return ModerationResult(False, errors=(f"almacén: {error}",))

    def review(self, code: str) -> ModerationResult:
        return self._guarded(lambda: self._review(code))

    def redact(self, code: str) -> ModerationResult:
        return self._guarded(lambda: self._redact(code))

    def approve(self, code: str, moderator: str, today: date) -> ModerationResult:
        return self._guarded(lambda: self._approve(code, moderator, today))

    def reject(
        self, code: str, moderator: str, reason: RejectionReason, today: date
    ) -> ModerationResult:
        return self._guarded(lambda: self._reject(code, moderator, reason, today))

    # --- Plumbing ---------------------------------------------------------------------------

    def _guarded(self, action: Callable[[], ModerationResult]) -> ModerationResult:
        try:
            return action()
        except _Failure as failure:
            return ModerationResult(False, errors=(str(failure),))
        except WorkspaceMissing:
            return ModerationResult(
                False,
                errors=("no hay copia local del aviso: ejecuta antes `avisos revisar <código>`",),
            )
        except NoticeStoreError as error:
            return ModerationResult(False, errors=(f"almacén: {error}",))
        except OSError:
            return ModerationResult(False, errors=("no se pudo leer o escribir data/avisos/",))

    @staticmethod
    def _code(code: str) -> str:
        normalized = code.strip().upper()
        if not NOTICE_CODE_RE.fullmatch(normalized):
            raise _Failure("el código de aviso no tiene el formato XXXX-XXXX-XXXX")
        return normalized

    def _read_decision(self, code: str) -> NoticeDecisionDocument | None:
        try:
            raw = self._store.read(NoticeBucket.PENDIENTES, decision_key(code))
        except NoticeObjectMissing:
            return None
        try:
            decision = parse_decision(raw)
        except NoticeRecordError:
            raise _Failure(f"{code}: la decisión guardada no es válida") from None
        if decision.code != code:
            raise _Failure(f"{code}: la decisión guardada es de otro aviso")
        return decision

    def _read_pending(self, code: str) -> tuple[PendingNoticeDocument, bytes]:
        try:
            raw = self._store.read(NoticeBucket.PENDIENTES, pending_notice_key(code))
        except NoticeObjectMissing:
            raise _Failure(f"{code}: aviso no encontrado") from None
        try:
            doc = parse_pending_notice(raw)
        except NoticeDocumentError:
            raise _Failure(f"{code}: aviso no válido") from None
        if doc.code != code:
            raise _Failure(f"{code}: aviso no válido")
        return doc, raw

    def _moderator(self, user: str) -> str:
        try:
            roster = self._roster.read()
        except RosterError:
            raise _Failure("la lista de moderadoras (moderadoras.json) no es válida") from None
        if not is_moderator(roster, user):
            raise _Failure("el usuario no está en la lista de moderadoras")
        key = github_user_key(user)
        return next(m for m in roster.moderators if github_user_key(m) == key)

    def _trail_status(self, doc: PendingNoticeDocument) -> str:
        try:
            ids = self._trails.ids(doc.layer, doc.municipality)
        except PublishedTrailsError:
            raise _Failure("no se pudo leer la capa publicada en site/datos") from None
        if ids is None:
            return "capa no publicada"
        return "sí" if doc.trail_public_id in ids else "no"

    def _total_storage(self) -> int:
        return sum(
            o.size
            for bucket in (NoticeBucket.PENDIENTES, NoticeBucket.PUBLICADAS)
            for o in self._store.list(bucket, "")
        )

    # --- listar -----------------------------------------------------------------------------

    def _list_pending(self, today: date) -> ModerationResult:
        pending_objects = self._store.list(NoticeBucket.PENDIENTES, "")
        published_objects = self._store.list(NoticeBucket.PUBLICADAS, "")
        decided = {
            m.group(1) for o in pending_objects if (m := _DECISION_KEY_RE.fullmatch(o.key))
        }
        rows: list[tuple[int, str, str]] = []
        invalid: list[str] = []
        for obj in pending_objects:
            match = _NOTICE_KEY_RE.fullmatch(obj.key)
            if match is None or match.group(1) in decided:
                continue
            code = match.group(1)
            try:
                doc = parse_pending_notice(self._store.read(NoticeBucket.PENDIENTES, obj.key))
                if doc.code != code:
                    raise NoticeDocumentError("código distinto")
            except (NoticeDocumentError, NoticeObjectMissing):
                invalid.append(f"{code}: aviso no válido")
                continue
            days = days_to_expiry(doc, today)
            expiry = f"caduca_en={days} días" if days > 0 else "caducado"
            rows.append(
                (
                    days,
                    code,
                    f"{code} municipio={doc.municipality} capa={doc.layer} "
                    f"tramo={doc.trail_public_id} sentido={doc.stance.value} "
                    f"mes={doc.visit_month} fotos={len(doc.photos)} "
                    f"contacto={'sí' if doc.has_contact else 'no'} {expiry}",
                )
            )
        rows.sort(key=lambda r: (r[0], r[1]))
        total = sum(o.size for o in pending_objects) + sum(o.size for o in published_objects)
        lines = [r[2] for r in rows] + sorted(invalid)
        lines.extend(_storage_lines(total))
        return ModerationResult(ok=not invalid, lines=tuple(lines))

    # --- revisar ----------------------------------------------------------------------------

    def _review(self, code_arg: str) -> ModerationResult:
        code = self._code(code_arg)
        if self._read_decision(code) is not None:
            raise _Failure(f"{code}: ya decidido")
        doc, raw = self._read_pending(code)
        photos: dict[str, bytes] = {}
        previews: dict[str, bytes] = {}
        for photo in doc.photos:
            try:
                data = self._store.read(
                    NoticeBucket.PENDIENTES, pending_photo_key(code, _photo_number(photo.name))
                )
            except NoticeObjectMissing:
                raise _Failure(f"{photo.name}: falta la foto en el bucket") from None
            self._check_received(photo, data)
            photos[photo.name] = data
            try:
                previews[f"{photo.name.removesuffix('.jpg')}.cuadricula.png"] = (
                    self._redactor.grid_preview(data)
                )
            except PhotoRedactionError:
                raise _Failure(f"{photo.name}: no se pudo preparar la cuadrícula") from None
        folder = self._workspace.save_received(code, raw, photos, previews)
        self._workspace.ensure_editable(code, checklist_template(), tuple(photos))
        trail = self._trail_status(doc)
        lines = [f"{code}: copia local en {folder}", "lista de comprobación (comprobacion.txt):"]
        lines.extend(f"  [ ] {item.id} — {item.text}" for item in MODERATION_CHECKLIST)
        lines.append(f"punto marcado: {'sí' if doc.point is not None else 'no'}")
        lines.append(f"tramo publicado: {trail}")
        lines.append(
            "siguiente: marca [x] en comprobacion.txt los puntos que se cumplan y escribe en "
            "cada foto-N.zonas.txt las zonas x0,y0,x1,y1 (usa foto-N.cuadricula.png); luego "
            f"`avisos tapar {code}` y `avisos aprobar {code} --moderador <usuario>`"
        )
        return ModerationResult(True, lines=tuple(lines))

    @staticmethod
    def _check_received(photo: StoredPhoto, data: bytes) -> None:
        if _sha256(data) != photo.sha256 or len(data) != photo.size:
            raise _Failure(f"{photo.name}: la foto no coincide con el sha256 de aviso.json")
        inspection = inspect_jpeg(data)
        if not inspection.ok:
            raise _Failure(f"{photo.name}: JPEG fuera de la lista blanca ({inspection.reason})")
        if (inspection.width, inspection.height) != (photo.width, photo.height):
            raise _Failure(f"{photo.name}: las dimensiones no coinciden con aviso.json")

    # --- tapar ------------------------------------------------------------------------------

    def _zones_for(self, code: str, photo: StoredPhoto) -> tuple[str, tuple[RedactionZone, ...]]:
        text = self._workspace.read_zones(code, photo.name)
        try:
            return text, parse_zones(text, photo.width, photo.height)
        except ZoneError as error:
            raise _Failure(f"{photo.name}: zonas no válidas ({error})") from None

    def _boxes(
        self, photo: StoredPhoto, zones: tuple[RedactionZone, ...]
    ) -> tuple[RedactionZone, ...]:
        out = output_size(photo.width, photo.height)
        boxes: list[RedactionZone] = []
        for number, zone in enumerate(zones, start=1):
            box = verification_box(zone, (photo.width, photo.height), out)
            if box is None:
                raise _Failure(f"zona {number} de {photo.name} demasiado pequeña")
            boxes.append(box)
        return tuple(boxes)

    def _check_output(
        self, photo: StoredPhoto, zones: tuple[RedactionZone, ...], output: bytes
    ) -> list[int]:
        out = output_size(photo.width, photo.height)
        inspection = inspect_jpeg(output)
        if not inspection.ok:
            raise _Failure(f"{photo.name}: la copia tapada lleva metadatos ({inspection.reason})")
        if (inspection.width, inspection.height) != out:
            raise _Failure(f"{photo.name}: la copia tapada no tiene el tamaño esperado")
        boxes = self._boxes(photo, zones)
        try:
            channels = self._redactor.max_channel(output, boxes)
        except PhotoRedactionError:
            raise _Failure(f"{photo.name}: no se pudo comprobar la opacidad") from None
        if len(channels) != len(boxes):
            raise _Failure(f"{photo.name}: la comprobación de opacidad no es coherente")
        for number, value in enumerate(channels, start=1):
            if value > OPAQUE_MAX_CHANNEL:
                raise _Failure(
                    f"zona {number} de {photo.name} no es opaca "
                    f"(máximo de canal {value} > {OPAQUE_MAX_CHANNEL})"
                )
        return list(channels)

    def _redact(self, code_arg: str) -> ModerationResult:
        code = self._code(code_arg)
        raw, received = self._workspace.read_received(code)
        doc = self._parse_local_notice(code, raw)
        outputs: dict[str, bytes] = {}
        entries: dict[str, dict[str, Any]] = {}
        lines: list[str] = []
        for photo in doc.photos:
            data = received.get(photo.name)
            if data is None or _sha256(data) != photo.sha256:
                raise _Failure(f"{photo.name}: la copia local no coincide con aviso.json")
            zones_text, zones = self._zones_for(code, photo)
            self._boxes(photo, zones)  # rechaza las zonas pequeñas antes de pintar
            try:
                output = self._redactor.redact(data, zones, output_size(photo.width, photo.height))
            except PhotoRedactionError:
                raise _Failure(f"{photo.name}: no se pudo tapar la foto") from None
            channels = self._check_output(photo, zones, output)
            width, height = output_size(photo.width, photo.height)
            outputs[photo.name] = output
            entries[photo.name] = {
                "entrada_sha256": photo.sha256,
                "zonas_sha256": _sha256(zones_text.encode("utf-8")),
                "zonas": [[z.x0, z.y0, z.x1, z.y1] for z in zones],
                "salida_sha256": _sha256(output),
                "ancho": width,
                "alto": height,
                "max_canal": channels,
            }
            lines.append(
                f"{photo.name}: {len(zones)} zonas, copia de {width}x{height} px, "
                f"{len(output)} bytes"
            )
        manifest = json.dumps(
            {"contrato": MANIFEST_CONTRACT, "fotos": entries},
            sort_keys=True,
            indent=2,
            ensure_ascii=False,
        )
        self._workspace.save_redacted(code, outputs, (manifest + "\n").encode("utf-8"))
        lines.append(f"{code}: copias tapadas y tapado.json escritos")
        return ModerationResult(True, lines=tuple(lines))

    @staticmethod
    def _parse_local_notice(code: str, raw: bytes) -> PendingNoticeDocument:
        try:
            doc = parse_pending_notice(raw)
        except NoticeDocumentError:
            raise _Failure(f"{code}: la copia local de aviso.json no es válida") from None
        if doc.code != code:
            raise _Failure(f"{code}: la copia local de aviso.json es de otro aviso")
        return doc

    # --- aprobar ----------------------------------------------------------------------------

    def _verify_redaction(
        self, code: str, doc: PendingNoticeDocument, received: dict[str, bytes]
    ) -> dict[str, bytes]:
        outputs, manifest_raw = self._workspace.read_redacted(code)
        try:
            manifest = json.loads(manifest_raw)
            photos_entry = manifest["fotos"]
            if (
                manifest["contrato"] != MANIFEST_CONTRACT
                or set(manifest) != {"contrato", "fotos"}
                or set(photos_entry) != {p.name for p in doc.photos}
            ):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise _Failure("tapado.json no es válido: vuelve a ejecutar `avisos tapar`") from None
        for photo in doc.photos:
            entry = photos_entry[photo.name]
            data = received.get(photo.name)
            output = outputs.get(photo.name)
            if data is None or _sha256(data) != photo.sha256:
                raise _Failure(f"{photo.name}: la copia local no coincide con aviso.json")
            if output is None:
                raise _Failure(f"{photo.name}: falta la copia tapada")
            zones_text, zones = self._zones_for(code, photo)
            width, height = output_size(photo.width, photo.height)
            expected_zones = [[z.x0, z.y0, z.x1, z.y1] for z in zones]
            if (
                not isinstance(entry, dict)
                or set(entry) != _MANIFEST_ENTRY_KEYS
                or entry["entrada_sha256"] != photo.sha256
                or entry["zonas_sha256"] != _sha256(zones_text.encode("utf-8"))
                or entry["zonas"] != expected_zones
                or entry["salida_sha256"] != _sha256(output)
                or (entry["ancho"], entry["alto"]) != (width, height)
            ):
                raise _Failure(
                    f"{photo.name}: tapado.json no casa con la foto, las zonas o la copia: "
                    "vuelve a ejecutar `avisos tapar`"
                )
            self._check_output(photo, zones, output)
        return outputs

    def _approve(self, code_arg: str, moderator_arg: str, today: date) -> ModerationResult:
        code = self._code(code_arg)
        moderator = self._moderator(moderator_arg)
        if self._public_base_url is None:
            raise _Failure("falta la URL pública base de las fotos publicadas")
        decision = self._read_decision(code)
        if decision is not None:
            if decision.status is not NoticeStatus.APROBADO:
                raise _Failure(f"{code}: ya está rechazado; no se puede aprobar")
            return self._complete(decision, resumed=True)
        doc, _ = self._read_pending(code)
        raw_local, received = self._workspace.read_received(code)
        local = self._parse_local_notice(code, raw_local)
        if local != doc:
            raise _Failure("la copia local no coincide con el aviso del bucket: vuelve a revisar")
        try:
            checked = parse_checklist(self._workspace.read_checklist(code))
        except ChecklistError as error:
            raise _Failure(f"comprobacion.txt no es válida ({error})") from None
        missing = [i.id for i in MODERATION_CHECKLIST if i.id not in checked]
        if missing:
            raise _Failure("faltan puntos de la lista de comprobación: " + ", ".join(missing))
        outputs = self._verify_redaction(code, doc, received)
        trail = self._trail_status(doc)
        if trail != "sí":
            raise _Failure(
                "el tramo no figura en site/datos"
                if trail == "no"
                else "la capa del tramo no está publicada en site/datos"
            )
        try:
            approve(to_notice(doc), moderator, today)
        except (InvalidTransitionError, ValueError):
            raise _Failure(f"{code}: no se puede aprobar") from None

        uploaded: list[str] = []
        published: list[PublishedPhoto] = []
        try:
            for photo in doc.photos:
                name = self._new_photo_name()
                key = published_photo_key(name)
                data = outputs[photo.name]
                self._store.create(
                    NoticeBucket.PUBLICADAS,
                    key,
                    data,
                    "image/jpeg",
                    cache_control=PUBLISHED_CACHE_CONTROL,
                )
                uploaded.append(key)
                width, height = output_size(photo.width, photo.height)
                published.append(PublishedPhoto(key, _sha256(data), len(data), width, height))
        except NoticeStoreError as error:
            self._discard(uploaded)
            raise _Failure(
                f"no se pudieron subir las copias ({error}); no se ha decidido nada"
            ) from None
        decision = NoticeDecisionDocument(
            code=code,
            public_id=self._new_public_id(),
            municipality=doc.municipality,
            layer=doc.layer,
            trail_public_id=doc.trail_public_id,
            stance=doc.stance,
            visit_month=doc.visit_month,
            received_on=doc.received_at.date(),
            status=NoticeStatus.APROBADO,
            reason=None,
            decided_on=today,
            moderated_by=moderator,
            published_photos=tuple(published),
        )
        self._write_decision(decision, uploaded)
        return self._complete(decision, resumed=False)

    def _discard(self, keys: list[str]) -> None:
        for key in keys:
            try:
                self._store.delete(NoticeBucket.PUBLICADAS, key)
            except NoticeStoreError:
                pass

    def _write_decision(self, decision: NoticeDecisionDocument, uploaded: list[str]) -> None:
        """Crea la decisión solo si no existe; si otra moderadora llegó antes, retira lo subido."""
        try:
            self._store.create(
                NoticeBucket.PENDIENTES,
                decision_key(decision.code),
                serialize_decision(decision),
                "application/json",
            )
        except NoticeObjectExists:
            self._discard(uploaded)
            raise _Failure(f"{decision.code}: otra moderadora ya lo decidió") from None
        except NoticeStoreError as error:
            try:
                self._store.read(NoticeBucket.PENDIENTES, decision_key(decision.code))
            except NoticeObjectMissing:
                self._discard(uploaded)
                raise _Failure(
                    f"no se pudo escribir la decisión ({error}); no se ha decidido nada"
                ) from None
            except NoticeStoreError:
                raise _Failure(
                    "no se sabe si la decisión se escribió; comprueba el bucket y repite el comando"
                ) from None

    def _complete(self, decision: NoticeDecisionDocument, resumed: bool) -> ModerationResult:
        """Pasos posteriores a la decisión (borrar originales, propuesta, mensaje, limpieza)."""
        code = decision.code
        approved = decision.status is NoticeStatus.APROBADO
        try:
            if approved:  # los originales; al rechazar las fotos se quedan hasta `decidido_en + 7`
                for obj in self._store.list(NoticeBucket.PENDIENTES, f"{PENDING_PREFIX}{code}/"):
                    if obj.key != pending_notice_key(code):
                        self._store.delete(NoticeBucket.PENDIENTES, obj.key)
            self._store.delete(NoticeBucket.PENDIENTES, pending_notice_key(code))  # el punto
            base = self._public_base_url or _PLACEHOLDER_BASE_URL
            try:
                record = registry_record_from(decision, base)
            except NoticeRecordError:
                raise _Failure("la URL pública base no es válida") from None
            proposal = self._workspace.write_proposal(
                decision.municipality, decision.public_id, serialize_registry_record(record)
            )
            message_path = self._write_contact_message(decision)
            self._workspace.clear(code)
            extra = self._storage_after() if approved else ()
        except (NoticeStoreError, OSError, NoticeDocumentError, _Failure) as error:
            detail = str(error) if isinstance(error, _Failure) else "fallo de almacén o de ficheros"
            raise _Failure(
                f"{code}: la decisión ya está escrita pero falta completar ({detail}); "
                f"repite el mismo comando"
            ) from None
        lines: list[str] = []
        if resumed:
            lines.append(f"{code}: reanudado")
        lines.append(
            f"{code}: {'aprobado' if approved else 'rechazado'} por {decision.moderated_by}"
        )
        lines.append(f"propuesta de registro: {proposal}")
        lines.append(
            f"llévala a curated/avisos/{decision.municipality}/ en una PR "
            "(ningún agente la escribe)"
        )
        if message_path is not None:
            lines.append(
                f"hay contacto: el mensaje está en {message_path}; envíalo a mano y borra el "
                "fichero después"
            )
        if not approved:
            lines.append(
                "las fotos se borran desde "
                f"{decision.decided_on + timedelta(days=REJECTED_PHOTO_DAYS)}"
            )
        lines.extend(extra)
        return ModerationResult(True, lines=tuple(lines))

    def _storage_after(self) -> tuple[str, ...]:
        try:
            return _storage_lines(self._total_storage())
        except NoticeStoreError:
            return ()

    def _write_contact_message(self, decision: NoticeDecisionDocument) -> str | None:
        try:
            raw = self._store.read(NoticeBucket.PENDIENTES, contact_key(decision.code))
        except NoticeObjectMissing:
            return None
        email = parse_contact(raw)
        text = (
            f"Para: {email}\n\n"
            f"{contact_message(decision.code, decision.status, decision.reason)}\n"
        )
        return str(self._workspace.write_message(decision.code, text))

    # --- rechazar ---------------------------------------------------------------------------

    def _reject(
        self, code_arg: str, moderator_arg: str, reason: RejectionReason, today: date
    ) -> ModerationResult:
        code = self._code(code_arg)
        moderator = self._moderator(moderator_arg)
        decision = self._read_decision(code)
        if decision is not None:
            if decision.status is not NoticeStatus.RECHAZADO:
                raise _Failure(f"{code}: ya está aprobado; no se puede rechazar")
            return self._complete(decision, resumed=True)
        doc, _ = self._read_pending(code)
        try:
            reject(to_notice(doc), moderator, today, reason)
        except (InvalidTransitionError, ValueError):
            raise _Failure(f"{code}: no se puede rechazar") from None
        decision = NoticeDecisionDocument(
            code=code,
            public_id=self._new_public_id(),
            municipality=doc.municipality,
            layer=doc.layer,
            trail_public_id=doc.trail_public_id,
            stance=doc.stance,
            visit_month=doc.visit_month,
            received_on=doc.received_at.date(),
            status=NoticeStatus.RECHAZADO,
            reason=reason,
            decided_on=today,
            moderated_by=moderator,
            published_photos=(),
        )
        self._write_decision(decision, [])
        return self._complete(decision, resumed=False)
