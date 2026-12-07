"""Lector del manifiesto interno y de las copias de trabajo de los fotogramas (historia #627;
ADR de #621 §3). Lo escribe `manifest_writer.py` (#626): `fotogramas_candidatos@2`.

Lector estricto: formato y claves de la lista blanca, sin repetir valores en los mensajes. La
huella (bbox) del fotograma no se guarda en el manifiesto: aquí se rellena con la de la
ventana, que la huella contiene, y nadie la usa (el encaje solo mira código, fecha, vuelo y
sha256 del recorte).
"""

import hashlib
import json
from datetime import date
from pathlib import Path

from parcel_intel.domain.historic_frame import (
    FRAME_FLIGHT_ORDER,
    FRAME_FLIGHTS,
    FRAME_METHOD,
    MAX_CROP_BYTES,
    MAX_MANIFEST_BYTES,
    CandidateFrames,
    FrameCropRecord,
    FrameFlightId,
    FrameFootprint,
    FrameResult,
    FrameSkipReason,
    HistoricFrameManifest,
    crop_key,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import HistoricFrameManifestError

MANIFEST_NAME = "manifiesto.json"
WORK_DIRECTORY = "trabajo"
_SKIP_REASONS: tuple[FrameSkipReason, ...] = (
    "sin_huella_que_contenga_el_tramo",
    "tramo_demasiado_largo",
    "fuera_del_fotograma",
    "servicio_no_sirve_el_fotograma",
)


def _fail(detail: str) -> HistoricFrameManifestError:
    return HistoricFrameManifestError(f"{MANIFEST_NAME}: {detail}")


def _object(value: object, where: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise _fail(f"{where} debe ser un objeto")
    return {str(k): v for k, v in value.items()}


def _list(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        raise _fail(f"{where} debe ser una lista")
    return value


def _text(data: dict[str, object], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise _fail(f"{key} debe ser texto no vacío")
    return value


def _integer(data: dict[str, object], key: str) -> int:
    value = data.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise _fail(f"{key} debe ser un entero")
    return value


def _window(value: object) -> OrthophotoWindow | None:
    if value is None:
        return None
    data = _object(value, "ventana")
    bbox = _list(data.get("bbox"), "bbox")
    if len(bbox) != 4 or not all(isinstance(v, int) and not isinstance(v, bool) for v in bbox):
        raise _fail("bbox debe tener cuatro enteros")
    min_x, min_y, max_x, max_y = (int(v) for v in bbox)  # type: ignore[call-overload]
    try:
        return OrthophotoWindow(
            min_x,
            min_y,
            max_x,
            max_y,
            _integer(data, "srid"),
            _integer(data, "ancho_px"),
            _integer(data, "alto_px"),
        )
    except ValueError as exc:
        raise _fail("ventana no válida") from exc


def _crop(
    flight_id: FrameFlightId, data: dict[str, object], window: OrthophotoWindow | None
) -> FrameCropRecord:
    if window is None:
        raise _fail("un recorte sin ventana")
    frame = _object(data.get("fotograma"), "fotograma")
    prov = _object(data.get("procedencia"), "procedencia")
    try:
        footprint = FrameFootprint(
            frame_code=_text(frame, "codigo"),
            flight_code=FRAME_FLIGHTS[flight_id].code,
            date_text=_text(frame, "fecha"),
            year=_integer(frame, "ano"),
            download_url=_text(frame, "descarga"),
            bbox_25830=(window.min_x, window.min_y, window.max_x, window.max_y),
        )
        provenance = Provenance(
            source=_text(prov, "fuente"),
            url=_text(prov, "url"),
            retrieved_at=date.fromisoformat(_text(prov, "fecha_descarga")),
            license=_text(prov, "licencia"),
            redistribution=Redistribution(_text(prov, "redistribucion")),
        )
        if provenance.redistribution is not Redistribution.INTERNAL_ONLY:
            raise _fail("redistribucion debe ser solo_uso_interno")
    except ValueError as exc:
        raise _fail("un recorte no es válido") from exc
    return FrameCropRecord(footprint, _text(data, "sha256"), _integer(data, "bytes"), provenance)


def _result(data: dict[str, object], window: OrthophotoWindow | None) -> FrameResult:
    flight = data.get("vuelo")
    flight_id = next((f for f in FRAME_FLIGHT_ORDER if f == flight), None)
    if flight_id is None:
        raise _fail("vuelo no es un valor admitido")
    state = data.get("estado")
    if state == "con_recorte":
        return FrameResult(flight_id, crop=_crop(flight_id, data, window))
    if state == "sin_fotograma":
        reason = next((r for r in _SKIP_REASONS if r == data.get("motivo")), None)
        if reason is None:
            raise _fail("motivo no es un valor admitido")
        return FrameResult(flight_id, skip_reason=reason)
    raise _fail("estado no es un valor admitido")


def parse_manifest(text: str, municipality_code: str) -> HistoricFrameManifest:
    try:
        document = json.loads(text)
    except ValueError as exc:
        raise _fail("no es JSON válido") from exc
    data = _object(document, "el documento")
    if data.get("formato") != FRAME_METHOD:
        raise _fail(f"formato debe ser {FRAME_METHOD}; regenera con fotogramas-candidatos preparar")
    if data.get("municipio") != municipality_code:
        raise _fail("municipio no es el pedido")
    candidates: list[CandidateFrames] = []
    for raw in _list(data.get("candidatos"), "candidatos"):
        item = _object(raw, "un candidato")
        window = _window(item.get("ventana"))
        results = tuple(
            _result(_object(r, "un vuelo"), window) for r in _list(item.get("vuelos"), "vuelos")
        )
        candidates.append(CandidateFrames(_text(item, "id"), window, results))
    return HistoricFrameManifest(municipality_code, tuple(candidates))


class HistoricFrameManifestFiles:
    """Implementa `HistoricFrameManifestSource` y `FrameCropBytesSource` sobre `directory`
    (= `data/derived/fotogramas/`)."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def get_manifest(self, municipality_code: str) -> HistoricFrameManifest | None:
        file = self._directory / municipality_code / MANIFEST_NAME
        if not file.is_file():
            return None
        raw = file.read_bytes()
        if len(raw) > MAX_MANIFEST_BYTES:
            raise _fail("pasa del tope de tamaño")
        try:
            return parse_manifest(raw.decode("utf-8"), municipality_code)
        except UnicodeDecodeError as exc:
            raise _fail("no es UTF-8") from exc

    def get_crop(
        self, municipality_code: str, candidate_id: str, flight_id: FrameFlightId
    ) -> bytes:
        manifest = self.get_manifest(municipality_code)
        if manifest is None:
            raise _fail("no existe")
        expected = None
        for candidate in manifest.candidates:
            if candidate.candidate_id != candidate_id:
                continue
            for result in candidate.results:
                if result.flight_id == flight_id and result.crop is not None:
                    expected = result.crop.sha256
        if expected is None:
            raise _fail("el manifiesto no tiene recorte de esa unidad")
        file = (
            self._directory
            / municipality_code
            / WORK_DIRECTORY
            / f"{crop_key(candidate_id, flight_id)}.png"
        )
        if not file.is_file():
            raise HistoricFrameManifestError("falta la copia de trabajo de un recorte")
        content = file.read_bytes()
        if len(content) > MAX_CROP_BYTES:
            raise HistoricFrameManifestError("una copia de trabajo pasa del tope de tamaño")
        if hashlib.sha256(content).hexdigest() != expected:
            raise HistoricFrameManifestError("una copia de trabajo no casa con su sha256")
        return content
