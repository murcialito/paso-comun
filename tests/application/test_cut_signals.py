"""Tests unitarios de `CadastralParcelSignalProvider` (historia #127) y de
`CadastralZoningSignalProvider` (historia #218, ADR 0062)."""

from datetime import date

import pytest

from parcel_intel.application.cut_signals import (
    ZONING_PAD_M,
    ZONING_SIGNAL_SOURCES,
    CadastralParcelSignalProvider,
    CadastralZoningSignalProvider,
    footprint_kind,
    to_footprint,
)
from parcel_intel.domain.cadastral_zoning import CadastralZone
from parcel_intel.domain.discrepancy import TrailRef, trail_samples
from parcel_intel.domain.discrepancy_criterion import pair_tolerance_m
from parcel_intel.domain.geometry import BBox, Geometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import CadastralServiceError
from tests.cut_signal_support import (
    INFRASTRUCTURE_HG,
    INFRASTRUCTURE_VT,
    ORDINARY,
    UNREADABLE,
    URBAN,
    Boundaries,
    ParcelsPort,
    line,
    parcel,
    rect,
    source,
)

SUBJECT = TrailRef("VP-1", source("via_pecuaria_oficial"))


def _provider(
    port: ParcelsPort, bbox: tuple[float, float, float, float]
) -> CadastralParcelSignalProvider:
    return CadastralParcelSignalProvider(lambda _code: port, Boundaries(bbox), 900.0)


@pytest.mark.parametrize(
    ("reference", "kind"),
    [
        (ORDINARY, "ordinaria"),
        (INFRASTRUCTURE_VT, "infraestructura"),
        (INFRASTRUCTURE_HG, "infraestructura"),
        (URBAN, "otra"),
        (UNREADABLE, "otra"),
    ],
)
def test_clasificacion_de_la_huella(reference: str, kind: str) -> None:
    assert footprint_kind(parcel(reference, rect(0, 0, 1, 1))) == kind
    assert to_footprint(parcel(reference, rect(0, 0, 1, 1))).kind == kind


def test_aplica_a_vias_planimetrias_y_mtn50_pero_no_a_catastro() -> None:
    provider = _provider(ParcelsPort([]), (0, 0, 10, 10))
    assert not provider.applies_to("catastro_vt")
    for kind in ("via_pecuaria_oficial", "planimetria_historica", "mtn50_historico"):
        assert provider.applies_to(kind)


def test_pide_las_teselas_de_la_zona_una_sola_vez() -> None:
    port = ParcelsPort([])
    provider = _provider(port, (0, 0, 2700, 900))
    zone = line((100.0, 100.0), (1000.0, 100.0))  # cruza dos teselas
    provider.prepare("28043", [zone, zone])
    assert port.requests == [(0.0, 0.0, 900.0, 900.0), (900.0, 0.0, 1800.0, 900.0)]


def test_sin_zonas_no_pide_nada() -> None:
    port = ParcelsPort([])
    provider = _provider(port, (0, 0, 900, 900))
    provider.prepare("28043", [])
    assert port.requests == []
    assert provider.run_summary().status == "ejecutada"


def test_tesela_fallida_deja_sin_dato_solo_sus_muestras() -> None:
    port = ParcelsPort(
        [parcel(ORDINARY, rect(-100, -50, 2000, 50))],
        fail=lambda tile: CadastralServiceError("x") if tile[0] == 900.0 else None,
    )
    provider = _provider(port, (0, -100, 1800, 100))
    zone = line((0.0, 0.0), (1800.0, 0.0))
    provider.prepare("28043", [zone])
    samples = trail_samples(zone)
    reading = provider.read("28043", SUBJECT, samples)
    assert reading.verdicts[0] == "apoya"
    assert reading.verdicts[-1] == "sin_dato"
    summary = provider.run_summary()
    assert summary.status == "ejecutada" and summary.reason is None


def test_todas_las_teselas_fallidas_es_sin_datos() -> None:
    port = ParcelsPort([], fail=lambda _t: CadastralServiceError("caído"))
    provider = _provider(port, (0, 0, 900, 900))
    zone = line((100.0, 100.0), (200.0, 100.0))
    provider.prepare("28043", [zone])
    summary = provider.run_summary()
    assert summary.status == "sin_datos" and summary.reason and "caído" in summary.reason
    assert set(provider.read("28043", SUBJECT, trail_samples(zone)).verdicts) == {"sin_dato"}


def test_otro_error_se_propaga() -> None:
    port = ParcelsPort([], fail=lambda _t: RuntimeError("bug"))
    provider = _provider(port, (0, 0, 900, 900))
    with pytest.raises(RuntimeError):
        provider.prepare("28043", [line((100.0, 100.0), (200.0, 100.0))])


def test_deduplica_parcelas_entre_teselas_y_recoge_procedencia() -> None:
    port = ParcelsPort([parcel(ORDINARY, rect(800, -50, 1000, 50))])
    provider = _provider(port, (0, -100, 1800, 100))
    zone = line((0.0, 0.0), (1800.0, 0.0))
    provider.prepare("28043", [zone])
    reading = provider.read("28043", SUBJECT, trail_samples(zone))
    assert len(reading.provenance) == 1
    assert reading.provenance == provider.run_summary().provenance


# --- `limite_poligono_catastral` (historia #218) ----------------------------------------


def _zoning_provenance(url: str) -> Provenance:
    return Provenance(
        "catastro_wfs_cp_zoning", url, date(2026, 11, 27), "INSPIRE", Redistribution.INTERNAL_ONLY
    )


class _ZonesPort:
    def __init__(
        self,
        zones: list[CadastralZone],
        fail: "type[Exception] | None" = None,
        fail_tile: "BBox | None" = None,
    ) -> None:
        self._zones = zones
        self._fail = fail
        self._fail_tile = fail_tile
        self.requests: list[BBox] = []

    def get_zones_in_bbox(self, bbox: BBox) -> list[CadastralZone]:
        self.requests.append(bbox)
        if self._fail is not None and (self._fail_tile is None or bbox == self._fail_tile):
            raise self._fail("caído")
        return list(self._zones)  # la misma zona en todas las teselas: hay que unirlas


def _zone(label: str, geometry: Geometry, url: str = "https://example.invalid/z") -> CadastralZone:
    return CadastralZone(label, "2ndOrder", geometry, _zoning_provenance(url))


def _zoning(port: _ZonesPort, bbox: BBox) -> CadastralZoningSignalProvider:
    return CadastralZoningSignalProvider(port, Boundaries(bbox), 900.0)


def test_zoning_aplica_a_las_mismas_fuentes_que_las_parcelas() -> None:
    provider = _zoning(_ZonesPort([]), (0, 0, 900, 900))
    assert ZONING_SIGNAL_SOURCES == {
        "via_pecuaria_oficial",
        "planimetria_historica",
        "mtn50_historico",
        "minuta_mtn50_historica",  # historia #221, ADR 0066
        "plano_real_sitio_historico",  # historia #536, ADR 0110
        "topografia_grabada_historica",  # historia #536, ADR 0110
    }
    assert not provider.applies_to("catastro_vt")
    assert provider.signal.condition == "existencia_previa"


def test_zoning_pide_tambien_las_teselas_del_entorno() -> None:
    # La zona está a 50 m del borde de la tesela vecina: con la ampliación de 100 m + margen
    # también se pide esa tesela; las parcelas no la piden.
    # El mayor margen de los pares es el de las planimetrías históricas.
    assert ZONING_PAD_M == 100.0 + max(
        pair_tolerance_m(kind, "catastro_vt") for kind in ZONING_SIGNAL_SOURCES
    )
    assert ZONING_PAD_M > 100.0 + pair_tolerance_m("via_pecuaria_oficial", "catastro_vt")
    port = _ZonesPort([])
    provider = _zoning(port, (0, 0, 2700, 900))
    provider.prepare("28043", [line((100.0, 100.0), (850.0, 100.0))])
    assert port.requests == [(0.0, 0.0, 900.0, 900.0), (900.0, 0.0, 1800.0, 900.0)]
    parcels = ParcelsPort([])
    _provider(parcels, (0, 0, 2700, 900)).prepare("28043", [line((100.0, 100.0), (850.0, 100.0))])
    assert parcels.requests == [(0.0, 0.0, 900.0, 900.0)]


def test_zoning_une_poligonos_repetidos_y_descarta_la_etiqueta() -> None:
    zone = _zone("ETIQUETA-SECRETA", rect(-100.0, 3.0, 50.0, 103.0))
    port = _ZonesPort([zone, zone])
    provider = _zoning(port, (0, -100, 1800, 100))
    trail = line((0.0, 0.0), (1000.0, 0.0))
    provider.prepare("28043", [trail])
    assert len(port.requests) == 2
    reading = provider.read("28043", SUBJECT, trail_samples(trail))
    assert reading.verdicts[0] == "apoya"
    assert reading.provenance == (zone.provenance,)
    assert "ETIQUETA-SECRETA" not in repr(reading)
    assert "ETIQUETA-SECRETA" not in repr(provider.run_summary())


def test_zoning_procedencia_ordenada_de_los_poligonos_usados() -> None:
    first = _zone("1", rect(0.0, 3.0, 10.0, 10.0), "https://example.invalid/b")
    second = _zone("2", rect(20.0, 3.0, 30.0, 10.0), "https://example.invalid/a")
    provider = _zoning(_ZonesPort([first, second]), (0, -100, 900, 100))
    trail = line((0.0, 0.0), (100.0, 0.0))
    provider.prepare("28043", [trail])
    summary = provider.run_summary()
    assert [p.url for p in summary.provenance] == [
        "https://example.invalid/a",
        "https://example.invalid/b",
    ]


def test_zoning_todas_las_teselas_fallidas_es_sin_datos() -> None:
    provider = _zoning(_ZonesPort([], fail=CadastralServiceError), (0, 0, 900, 900))
    trail = line((100.0, 100.0), (200.0, 100.0))
    provider.prepare("28043", [trail])
    summary = provider.run_summary()
    assert summary.status == "sin_datos" and summary.reason and "caído" in summary.reason
    assert summary.provenance == ()
    assert set(provider.read("28043", SUBJECT, trail_samples(trail)).verdicts) == {"sin_dato"}


def test_zoning_otro_error_se_propaga_y_sin_zonas_no_pide_nada() -> None:
    with pytest.raises(RuntimeError):
        _zoning(_ZonesPort([], fail=RuntimeError), (0, 0, 900, 900)).prepare(
            "28043", [line((100.0, 100.0), (200.0, 100.0))]
        )
    port = _ZonesPort([])
    provider = _zoning(port, (0, 0, 900, 900))
    provider.prepare("28043", [])
    assert port.requests == []
    assert provider.run_summary().status == "ejecutada"


def test_zoning_muestra_junto_a_una_tesela_no_pedida_es_sin_dato() -> None:
    # Una muestra a menos del margen de una tesela que no se pidió (fuera de la ampliación)
    # no puede afirmar `no_apoya`: no se sabe qué bordes hay allí.
    port = _ZonesPort([])
    provider = _zoning(port, (0, 0, 2700, 900))
    zone = line((100.0, 100.0), (200.0, 100.0))
    provider.prepare("28043", [zone])
    assert port.requests == [(0.0, 0.0, 900.0, 900.0)]
    far = line((893.0, 100.0), (898.0, 100.0))  # a 2–7 m de la tesela (900, 0, 1800, 900)
    assert provider.read("28043", SUBJECT, trail_samples(far)).verdicts == ("sin_dato",)
    assert provider.read("28043", SUBJECT, trail_samples(zone)).verdicts[0] == "no_apoya"
