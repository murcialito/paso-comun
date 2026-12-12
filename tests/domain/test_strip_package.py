"""Paquete de franjas: cola, fracción afectada y última barrera (historia #771)."""

from datetime import date
from typing import Any

import pytest

from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.strip_package import (
    STRIP_ID_RE,
    affected_fraction,
    build_strip_index,
    build_strip_package,
    index_strip_package_problems,
    queue_signals,
    strip_package_problems,
    strip_queue,
)
from parcel_intel.domain.strip_review import (
    ReviewedStripIndicio,
    StripIndicio,
    StripReviewState,
    strip_fingerprint,
)
from parcel_intel.domain.strip_signals import STRIP_SIGNALS

RING = ((0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (0.0, 20.0), (0.0, 0.0))
PROV = Provenance("Fuente", "https://example.invalid/f", date(2026, 12, 1), "licencia")


def _indicio(signal: Any, piece: str, confidence: Any, fraction: float) -> StripIndicio:
    return StripIndicio(
        "28043", signal, STRIP_SIGNALS[signal].method, piece, piece[:7], "Vía", "Vereda",
        confidence, fraction, Geometry((RING,), 25830),
    )  # fmt: skip


def _state(*items: tuple[StripIndicio, str]) -> StripReviewState:
    return StripReviewState(
        "28043",
        tuple(
            ReviewedStripIndicio(i, strip_fingerprint(i), s, (), (), None)  # type: ignore[arg-type]
            for i, s in items
        ),
        (),
    )


def test_queue_signals_son_las_de_puerta_abierta() -> None:
    assert queue_signals() == ("estrechamiento_via_pecuaria", "parcela_en_franja")
    assert STRIP_ID_RE.fullmatch("parcela_en_franja/2804301,2-3")
    assert not STRIP_ID_RE.fullmatch("ocupacion_franja_sigpac/2804301")


def test_fraccion_afectada_por_senal() -> None:
    width = _indicio("estrechamiento_via_pecuaria", "2804301", "alta", 0.2)
    parcel = _indicio("parcela_en_franja", "2804301", "alta", 0.6)
    assert affected_fraction(width) == 0.8
    assert affected_fraction(parcel) == 0.6


def test_cola_filtra_y_ordena() -> None:
    width = "estrechamiento_via_pecuaria"
    items = [
        (_indicio(width, "2804301", "alta", 0.2), "proposed"),  # afectada 0,80
        (_indicio("parcela_en_franja", "2804301", "alta", 0.6), "stale"),  # 0,60
        (_indicio(width, "2804302", "media", 0.1), "en_disputa"),  # 0,90 pero media
        (_indicio("parcela_en_franja", "2804302", "media", 0.9), "proposed"),  # 0,90 media
        (_indicio(width, "2804303", "baja", 0.1), "proposed"),
        (_indicio(width, "2804304", "alta", 0.1), "approved"),
        (_indicio(width, "2804305", "alta", 0.1), "rejected"),
        (_indicio("ocupacion_franja_sigpac", "2804301", "alta", 0.9), "proposed"),
    ]
    queue = strip_queue(_state(*items))
    assert [(q.indicio.key, q.status) for q in queue] == [
        (f"{width}/2804301", "proposed"),
        ("parcela_en_franja/2804301", "stale"),
        (f"{width}/2804302", "en_disputa"),  # empate a 0,90: gana el franja_id menor
        ("parcela_en_franja/2804302", "proposed"),
    ]


def _package() -> Any:
    item = strip_queue(_state((_indicio("parcela_en_franja", "2804301", "alta", 0.6), "proposed")))[
        0
    ]
    return build_strip_package(item, "Evidencia.", [PROV], PROV)


def test_indice_conserva_el_orden_recibido() -> None:
    package = _package()
    index = build_strip_index("28043", [package])
    assert [e.franja_id for e in index.entries] == ["parcela_en_franja/2804301"]
    assert index.entries[0].file_name == "parcela_en_franja/2804301.json"


def _doc(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "esquema": "paquete_franja@1",
        "municipio": "28043",
        "franja_id": "parcela_en_franja/2804301",
        "confianza": "alta",
        "franja_sha256": "a" * 64,
        "evidencia": "Texto.",
        "geometria": {"type": "Polygon", "coordinates": [[[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]]},
    }
    document.update(changes)
    return document


def test_documento_valido_pasa() -> None:
    assert strip_package_problems(_doc(), "paquete") == ()


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("Ref 1234567VK1234A0001XX", "referencia catastral"),
        ("https://x.invalid/?parcela=3", "localizador de parcela"),
        ("DNI 12345678Z", "DNI"),
        ("a@b.es", "arroba"),
        ("Propietario de la finca", "titularidad"),
    ],
)
def test_barrera_nombra_la_ruta_y_nunca_el_valor(value: str, reason: str) -> None:
    problems = strip_package_problems(_doc(evidencia=value), "paquete")
    assert len(problems) == 1 and problems[0].startswith("evidencia: ") and reason in problems[0]
    assert value not in problems[0]


def test_barrera_rechaza_claves_ajenas_banda_baja_y_id_ajeno() -> None:
    problems = strip_package_problems(
        _doc(parcela="x", confianza="baja", franja_id="ocupacion_franja_sigpac/2804301"), "paquete"
    )
    assert "parcela: clave fuera de la lista blanca" in problems
    assert any(p.startswith("confianza:") for p in problems)
    assert any(p.startswith("franja_id:") for p in problems)


def test_indice_casa_con_los_paquetes() -> None:
    entry = {
        "franja_id": "parcela_en_franja/2804301",
        "franja_sha256": "a" * 64,
        "fichero": "parcela_en_franja/2804301.json",
    }
    index = {"municipio": "28043", "franjas": [entry]}
    assert index_strip_package_problems(index, {entry["fichero"]: _doc()}) == ()
    assert index_strip_package_problems(index, {}) != ()
    bad = _doc(franja_sha256="b" * 64)
    assert index_strip_package_problems(index, {entry["fichero"]: bad}) != ()
    assert (
        index_strip_package_problems(index, {entry["fichero"]: _doc(), "otro.json": _doc()}) != ()
    )
