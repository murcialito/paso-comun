"""Soporte de los tests de la moderación de avisos (historia #428). Nombre sin `test_`.

Todo sintético: fotos generadas con Pillow, un correo y un punto conocidos y reloj fijo.
"""

import io
import json
from dataclasses import dataclass, field
from datetime import date
from itertools import count
from pathlib import Path

from PIL import Image

from parcel_intel.adapters.image_redaction import PillowPhotoRedactor
from parcel_intel.adapters.notice_files import LocalModerationWorkspace
from parcel_intel.application.moderate_notices import ModerateNoticesUseCase
from parcel_intel.domain.notice_moderation import (
    ModeratorRoster,
    RedactionZone,
    RosterError,
    contact_key,
    pending_notice_key,
    pending_photo_key,
)
from parcel_intel.ports.notice_store import NoticeBucket
from tests.adapters.image_redaction.photos import photo_with_noise_around, to_jpeg
from tests.application.notice_store_memory import InMemoryNoticeStore

CODE = "ABCD-EFGH-JKMN"
OTHER_CODE = "2345-6789-ABCD"
EMAIL = "persona.sintetica@example.org"
POINT = (123456.789, 4437000.321)
POINT_TEXT = ("123456.789", "4437000.321")
# Tramo real de site/datos/discrepancias/28043.geojson. Era «1b96a80b1b59278f» hasta la pasada @4
# (PR #924), que dejó de publicar ese indicio (sin pareja en el traslado de revisiones, #847).
TRAIL = "f2c6c7dde6d63e9c"
MUNICIPALITY = "28043"
LAYER = "discrepancias"
PUBLIC_URL = "https://fotos.example.org"
MODERATOR = "murcialito"
TODAY = date(2026, 12, 2)
RECEIVED = "2026-11-20T10:00:00Z"
SMALL = (800, 600)
BIG = (1600, 1200)


class FakeRoster:
    def __init__(self, users: tuple[str, ...] = (MODERATOR, "otra-moderadora")) -> None:
        self._users = users

    def read(self) -> ModeratorRoster:
        if not self._users:
            raise RosterError("moderadoras.json: la lista no puede estar vacía.")
        return ModeratorRoster(self._users)


class FakeTrails:
    def __init__(self, published: dict[tuple[str, str], frozenset[str]] | None = None) -> None:
        self._published = (
            {(LAYER, MUNICIPALITY): frozenset({TRAIL})} if published is None else published
        )

    def ids(self, layer: str, municipality: str) -> frozenset[str] | None:
        return self._published.get((layer, municipality))


def synthetic_photo(size: tuple[int, int] = SMALL, seed: int = 1) -> bytes:
    """Degradado con un parche de ruido que cambia con `seed`: cada semilla da otros bytes."""
    patch = RedactionZone(20 * seed, 20, 20 * seed + 60, 80)
    return to_jpeg(photo_with_noise_around(size, (patch,), seed=seed))


def jpeg_with_exif(size: tuple[int, int] = SMALL) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "marca sintetica"
    out = io.BytesIO()
    Image.new("RGB", size, (90, 120, 150)).save(out, format="JPEG", exif=exif)
    return out.getvalue()


def put_notice(
    store: InMemoryNoticeStore,
    code: str = CODE,
    received: str = RECEIVED,
    photos: tuple[bytes, ...] | None = None,
    has_contact: bool = True,
    point: tuple[float, float] | None = POINT,
    municipality: str = MUNICIPALITY,
    layer: str = LAYER,
    trail: str = TRAIL,
) -> tuple[bytes, ...]:
    import hashlib

    blobs = photos if photos is not None else (synthetic_photo(seed=1), synthetic_photo(seed=2))
    document = {
        "contrato": "aviso@1",
        "codigo": code,
        "recibido": received,
        "municipio": municipality,
        "capa": layer,
        "trail_public_id": trail,
        "sentido": "confirma",
        "mes_visita": "2026-10",
        "mayor_14": True,
        "punto": None if point is None else [point[0], point[1]],
        "fotos": [
            {
                "nombre": f"foto-{n}.jpg",
                "sha256": hashlib.sha256(blob).hexdigest(),
                "bytes": len(blob),
                "ancho": Image.open(io.BytesIO(blob)).width,
                "alto": Image.open(io.BytesIO(blob)).height,
            }
            for n, blob in enumerate(blobs, start=1)
        ],
        "tiene_contacto": has_contact,
    }
    store.objects[(NoticeBucket.PENDIENTES, pending_notice_key(code))] = json.dumps(
        document
    ).encode()
    for n, blob in enumerate(blobs, start=1):
        store.objects[(NoticeBucket.PENDIENTES, pending_photo_key(code, n))] = blob
    if has_contact:
        store.objects[(NoticeBucket.PENDIENTES, contact_key(code))] = json.dumps(
            {"codigo": code, "correo": EMAIL, "recibido": received}
        ).encode()
    return blobs


@dataclass
class Case:
    use_case: ModerateNoticesUseCase
    store: InMemoryNoticeStore
    workspace: LocalModerationWorkspace
    root: Path
    public_ids: list[str] = field(default_factory=list)

    @property
    def folder(self) -> Path:
        return self.root / CODE


def make_case(
    tmp_path: Path,
    store: InMemoryNoticeStore | None = None,
    roster: FakeRoster | None = None,
    trails: FakeTrails | None = None,
    public_url: str | None = PUBLIC_URL,
) -> Case:
    store = store if store is not None else InMemoryNoticeStore()
    root = tmp_path / "avisos"
    workspace = LocalModerationWorkspace(root)
    ids = (f"av-{n:016x}" for n in count(1))
    names = (f"{n:032x}" for n in count(1))
    use_case = ModerateNoticesUseCase(
        store=store,
        redactor=PillowPhotoRedactor(),
        workspace=workspace,
        roster=roster or FakeRoster(),
        trails=trails or FakeTrails(),
        new_public_id=lambda: next(ids),
        new_photo_name=lambda: next(names),
        public_base_url=public_url,
    )
    return Case(use_case=use_case, store=store, workspace=workspace, root=root)


def mark_all(case: Case, code: str = CODE) -> None:
    path = case.root / code / "comprobacion.txt"
    text = path.read_text(encoding="utf-8").replace("[ ] ", "[x] ")
    path.write_text(text, encoding="utf-8")


def write_zones(case: Case, photo: str, text: str, code: str = CODE) -> None:
    (case.root / code / f"{photo.removesuffix('.jpg')}.zonas.txt").write_text(
        text, encoding="utf-8"
    )


def prepare_ready(case: Case, zones: dict[str, str] | None = None) -> None:
    """revisar → lista completa → zonas → tapar; todo debe salir bien."""
    assert case.use_case.review(CODE).ok
    mark_all(case)
    for photo, text in (zones or {}).items():
        write_zones(case, photo, text)
    result = case.use_case.redact(CODE)
    assert result.ok, result.errors


def all_output(*results: object) -> str:
    """Todo lo que imprimiría el comando (para buscar fugas)."""
    parts: list[str] = []
    for result in results:
        lines = getattr(result, "lines", ())
        errors = getattr(result, "errors", ())
        parts.extend(lines)
        parts.extend(errors)
    return "\n".join(parts)
