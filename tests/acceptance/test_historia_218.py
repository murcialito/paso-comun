"""Historia #218: señal «límite de polígono catastral» como corroboración de los candidatos a
corte (ADR 0062).

Todo sintético y sin red. El oráculo es el ejemplo trabajado del ADR 0062 («Ejemplo
trabajado»), que amplía el del ADR 0039 §4: vía pecuaria de (0, 0) a (200, 0), parcela
ordinaria x ∈ [50, 150] y polígonos Z1 (x ∈ [−100, 50]) y Z2 (x ∈ [150, 300]), los dos con
y ∈ [3, 103]. CA4, CA5 y CA8 usan el mismo ejemplo trasladado a Colmenar (fixtures de
`tests/fixtures/catastro/wfsCP_corte_*.xml`, generadas con `generate_catastro.py`).
"""

import ast
import dataclasses
import hashlib
import json
import sys
from collections.abc import Callable, Iterator, Sequence
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

from parcel_intel.adapters.catastro.client import WFS_PARCEL_URL
from parcel_intel.adapters.cut_candidate_files import (
    GeoJsonCutCandidateReader,
    GeoJsonCutCandidateWriter,
    report_to_geojson_text,
)
from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyWriter
from parcel_intel.adapters.ign_admin_units import IgnAdministrativeUnitsAdapter
from parcel_intel.application.cut_signals import (
    CadastralParcelSignalProvider,
    CadastralZoningSignalProvider,
)
from parcel_intel.application.detect_cut_candidates import DetectCutCandidatesUseCase
from parcel_intel.cli import main
from parcel_intel.domain import cut_method
from parcel_intel.domain.cadastral_zoning import CadastralZone
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.cut_candidate import (
    CutCandidate,
    SignalReading,
    SignalRef,
    SignalSupport,
    SignalVerdict,
)
from parcel_intel.domain.cut_method import (
    CANDIDATE_ID_METHOD,
    CORROBORATION_CONTEXT_M,
    CUT_METHOD,
    SIGNAL_WEIGHTS,
    _candidate_id,
    build_cut_candidates,
    describe_candidate,
    stretch_key,
)
from parcel_intel.domain.cut_signal_parcel import (
    ParcelFootprint,
    index_footprints,
    read_parcel_signal,
)
from parcel_intel.domain.cut_signal_zoning import (
    ZONING_SIGNAL,
    boundary_segments,
    index_boundary_segments,
    read_zoning_signal,
)
from parcel_intel.domain.discrepancy import trail_samples
from parcel_intel.domain.discrepancy_criterion import SourceKind, pair_tolerance_m
from parcel_intel.domain.geometry import BBox, Geometry
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.public_candidate_card import (
    CANDIDATE_VALIDATION,
    MissingCatastroDateError,
    UncitedCatastroSignalError,
    build_candidate_card,
    compute_candidate_text_hash,
)
from parcel_intel.ports.errors import CadastralServiceError
from tests.cut_signal_support import (
    ORDINARY,
    Boundaries,
    ParcelsPort,
    ReportSource,
    Sink,
    base_record,
    line,
    parcel,
    rect,
    report_of,
)
from tests.fixtures import generate_catastro
from tests.fixtures.candidatos_publicar import generar as publicar
from tests.fixtures.candidatos_revision import generar as revision
from tests.medir_candidatos_support import escribir_casos, medir
from tests.municipal_layer_fixtures import IGN_FIXTURE

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "parcel_intel"
CATASTRO_FIXTURES = ROOT / "tests" / "fixtures" / "catastro"
INE = "28043"
KEY: tuple[SourceKind, str] = ("via_pecuaria_oficial", "VP-1")
TODAY = date(2026, 11, 28)
CENTINELA = "ZZ-CENTINELA-218"
CASOS_SHA256 = "f2f376dfa55135ca1fef16cac581eb0f13645b69adb6eea784f06d1db1fc22b0"
"""Huella de `docs/validacion/casos.json` congelada antes de #218 (CA5: no cambia)."""

VP = line((0.0, 0.0), (200.0, 0.0))
MARGIN = pair_tolerance_m("via_pecuaria_oficial", "catastro_vt")
Z1 = rect(-100.0, 3.0, 50.0, 103.0)
Z2 = rect(150.0, 3.0, 300.0, 103.0)
PARCEL = ParcelFootprint(rect(50.0, -50.0, 150.0, 50.0), "ordinaria")
PARCEL_PROVENANCE = Provenance(
    "catastro_wfs_cp",
    "https://example.invalid/catastro/parcelas",
    date(2026, 11, 27),
    "licencia INSPIRE (sintética)",
    Redistribution.INTERNAL_ONLY,
)
ZONING_PROVENANCE = Provenance(
    "catastro_wfs_cp_zoning",
    "https://example.invalid/catastro/poligonos",
    date(2026, 11, 27),
    "licencia INSPIRE (sintética)",
    Redistribution.INTERNAL_ONLY,
)
APOYAN = set(range(0, 12)) | set(range(28, 40))  # x = 2,5…57,5 y x = 142,5…197,5


# --- Utilidades -----------------------------------------------------------------------


def _samples() -> Any:
    return trail_samples(VP)


def _zoning_reading(zones: Sequence[Geometry] = (Z1, Z2)) -> SignalReading:
    samples = _samples()
    index = index_boundary_segments(boundary_segments(zones))
    return read_zoning_signal(samples, index, MARGIN, [False] * len(samples), (ZONING_PROVENANCE,))


def _parcel_reading(footprints: Sequence[ParcelFootprint] = (PARCEL,)) -> SignalReading:
    samples = _samples()
    return read_parcel_signal(
        samples,
        index_footprints(footprints),
        MARGIN,
        [False] * len(samples),
        (PARCEL_PROVENANCE,),
    )


def _report() -> Any:
    return report_of(base_record("r1", VP))


def _candidate(with_zoning: bool = True) -> CutCandidate:
    readings = [_parcel_reading()] + ([_zoning_reading()] if with_zoning else [])
    (candidate,) = build_cut_candidates(_report(), {KEY: readings})
    return candidate


def _evidence(candidate: CutCandidate) -> dict[str, float]:
    return {m.name: m.value for m in candidate.evidence}


def _verdicts(n: int, apoya: set[int]) -> tuple[SignalVerdict, ...]:
    return tuple("apoya" if i in apoya else "no_apoya" for i in range(n))


def _run(argv: list[str]) -> int:
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def _numbers(value: object) -> Iterator[float]:
    if isinstance(value, dict):
        for item in value.values():
            yield from _numbers(item)
    elif isinstance(value, list):
        for item in value:
            yield from _numbers(item)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield float(value)


class _ZonesPort:
    """`CadastralZoningPort` falso: los polígonos cuyo bbox toca la tesela, o el error que
    diga `fail`."""

    def __init__(
        self,
        zones: Sequence[CadastralZone],
        fail: Callable[[BBox], Exception | None] = lambda _: None,
    ) -> None:
        self._zones = list(zones)
        self._fail = fail
        self.requests: list[BBox] = []

    def get_zones_in_bbox(self, bbox: BBox) -> list[CadastralZone]:
        self.requests.append(bbox)
        error = self._fail(bbox)
        if error is not None:
            raise error
        found: list[CadastralZone] = []
        for zone in self._zones:
            xs = [x for ring in zone.geometry.rings for x, _ in ring]
            ys = [y for ring in zone.geometry.rings for _, y in ring]
            if (
                min(xs) <= bbox[2]
                and bbox[0] <= max(xs)
                and min(ys) <= bbox[3]
                and bbox[1] <= max(ys)
            ):
                found.append(zone)
        return found


def _zone(label: str, geometry: Geometry) -> CadastralZone:
    return CadastralZone(label, "2ndOrder", geometry, ZONING_PROVENANCE)


# --- Colmenar de fixture (CA4, CA5, CA8) -------------------------------------------------

X0, Y0 = generate_catastro.CORTE_ORIGIN_X, generate_catastro.CORTE_ORIGIN_Y
PARCELAS_XML = (CATASTRO_FIXTURES / "wfsCP_corte_parcelas.xml").read_bytes()
POLIGONOS_XML = (CATASTRO_FIXTURES / "wfsCP_corte_poligonos.xml").read_bytes()
_REAL_BUILD = main.build_cut_candidate_use_case


class _CatastroHttp:
    """`HttpGet` de Catastro: parcelas y polígonos de la fixture según `typenames`. Sin
    `zoning` (None), pedir polígonos es un error del test."""

    def __init__(self, zoning: bytes | None = POLIGONOS_XML) -> None:
        self._zoning = zoning
        self.calls: list[str] = []

    def __call__(self, url: str, params: dict[str, str]) -> bytes:
        assert url == WFS_PARCEL_URL, url
        self.calls.append(params["typenames"])
        if params["typenames"] == "cp:CadastralZoning":
            assert self._zoning is not None, "no se esperaban polígonos"
            return self._zoning
        assert params["typenames"] == "cp:CadastralParcel"
        return PARCELAS_XML


def _no_network(url: str, params: dict[str, str]) -> bytes:
    raise AssertionError(f"no debe llamarse a la red con --sin-red: {url}")


def _colmenar_boundaries() -> IgnAdministrativeUnitsAdapter:
    return IgnAdministrativeUnitsAdapter(
        main.AMBITO_HITO_BBOX_ETRS89, http_get=lambda url, params: IGN_FIXTURE.read_bytes()
    )


def _write_discrepancies(derived: Path) -> None:
    record = base_record("r1", line((X0, Y0), (X0 + 200.0, Y0)))
    GeoJsonDiscrepancyWriter(derived / "discrepancias" / "interno", publishable=False).write(
        report_of(record)
    )


def _warm_cache(tmp_path: Path, http: _CatastroHttp, with_zoning: bool = True) -> None:
    """Llena la caché cruda `tmp_path/raw/catastro` como lo haría una ejecución con red."""
    _REAL_BUILD(
        tmp_path / "derived",
        tmp_path / "calentar",
        tmp_path / "raw",
        False,
        catastro_http_get=http,
        boundaries=_colmenar_boundaries(),
        today=lambda: TODAY,
        sleep=lambda _s: None,
        with_zoning=with_zoning,
    ).execute(INE)


def _cli_sin_red(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, salida: Path, with_zoning: bool = True
) -> int:
    """`candidatos-corte --sin-red` sobre la caché de `tmp_path/raw`, con o sin el proveedor
    de polígonos; la red de Catastro falla si se llama."""

    def build(derived: Path, output: Path, cache: Path, offline: bool) -> Any:
        assert offline
        return _REAL_BUILD(
            derived,
            output,
            cache,
            offline,
            catastro_http_get=_no_network,
            boundaries=_colmenar_boundaries(),
            with_zoning=with_zoning,
        )

    monkeypatch.setattr(main, "build_cut_candidate_use_case", build)
    return _run(
        [
            "candidatos-corte",
            "--municipio",
            INE,
            "--sin-red",
            "--entrada",
            str(tmp_path / "derived"),
            "--cache",
            str(tmp_path / "raw"),
            "--salida",
            str(salida),
        ]
    )


def _file(directory: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((directory / f"{INE}.geojson").read_text("utf-8"))
    return data


def _tramos(data: dict[str, Any]) -> list[tuple[str, Any]]:
    return [(f["properties"]["candidate_id"], f["geometry"]) for f in data["features"]]


# --- Criterios ---------------------------------------------------------------------------


def test_ca1_veredictos_por_muestra_con_margen_multiparte_y_sin_dato() -> None:
    """CA1. Dado un trazado y unos polígonos catastrales, cuando se lee la señal
    `limite_poligono_catastral`, entonces cada muestra de `trail_samples` es `apoya` si dista
    como mucho el margen `hypot(tol(A), tol(catastro_vt))` (11,180 m para una vía pecuaria) de
    algún borde de polígono (anillo tratado como polilínea cerrada), `no_apoya` si no, y
    `sin_dato` si alguna tesela de la rejilla que toca el cuadrado de lado 2·margen centrado en
    la muestra no se pudo obtener. Con el ejemplo trabajado: apoyan las 12 muestras de
    x = 2,5…57,5 y las 12 de x = 142,5…197,5, y no apoyan las 16 de x = 62,5…137,5. Un
    polígono de **dos anillos** (multiparte) cuenta los dos (lección 0001), y un borde que solo
    está en el segundo anillo da `apoya`."""
    assert round(MARGIN, 3) == 11.180
    samples = _samples()
    assert len(samples) == 40
    reading = _zoning_reading()
    assert reading.signal == ZONING_SIGNAL
    assert reading.signal.condition == "existencia_previa"
    assert {i for i, v in enumerate(reading.verdicts) if v == "apoya"} == APOYAN
    assert [samples[i].point[0] for i in sorted(APOYAN)][:2] == pytest.approx([2.5, 7.5])
    assert samples[11].point[0] == pytest.approx(57.5)
    assert samples[28].point[0] == pytest.approx(142.5)
    assert {i for i, v in enumerate(reading.verdicts) if v == "no_apoya"} == set(range(12, 28))

    # Un solo polígono de dos anillos (Z1 y Z2) da los mismos veredictos.
    two_rings = Geometry(rings=(Z1.rings[0], Z2.rings[0]), srid=25830)
    assert _zoning_reading([two_rings]).verdicts == reading.verdicts
    # Un borde que solo está en el segundo anillo da `apoya`.
    far = rect(5000.0, 5000.0, 5100.0, 5100.0).rings[0]
    second_only = _zoning_reading([Geometry(rings=(far, Z2.rings[0]), srid=25830)])
    assert second_only.verdicts[39] == "apoya"
    assert second_only.verdicts[0] == "no_apoya"

    # `sin_dato`: rejilla de 100 m y la tesela (100, 0, 200, 100) sin datos. Las muestras cuyo
    # cuadrado del margen la toca (x + 11,18 >= 100, es decir, x >= 92,5) quedan `sin_dato`,
    # aunque su propia tesela, (100, -100, 200, 0) o (0, -100, 100, 0), sí se obtuvo.
    failed: BBox = (100.0, 0.0, 200.0, 100.0)
    port = _ZonesPort(
        [_zone("Z1", Z1), _zone("Z2", Z2)],
        fail=lambda tile: CadastralServiceError("tesela sin datos") if tile == failed else None,
    )
    provider = CadastralZoningSignalProvider(
        port, Boundaries((-500.0, -500.0, 500.0, 500.0)), 100.0
    )
    provider.prepare(INE, [VP])
    assert failed in port.requests
    gridded = provider.read(INE, base_record("r1", VP).discrepancy.subject, samples)
    no_data = {i for i, v in enumerate(gridded.verdicts) if v == "sin_dato"}
    assert no_data == set(range(18, 40))
    assert samples[18].point[0] == pytest.approx(92.5)
    assert gridded.verdicts[:18] == reading.verdicts[:18]
    assert provider.run_summary().status == "ejecutada"  # solo falló una tesela


def test_ca2_ejemplo_trabajado_y_la_confianza_nunca_baja_ni_supera_la_base(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA2. Dado el ejemplo trabajado (parcela ordinaria x ∈ [50, 150] más los polígonos Z1 y
    Z2), cuando se construyen los candidatos, entonces hay un candidato de (60, 0) a (140, 0),
    con `conditions == ("dentro_de_cierre",)`, dos señales (`limite_poligono_catastral` con
    `support_fraction == 0.6` y `parcela_no_camino` con 1.0), `longitud_entorno_m == 200.0` en
    la evidencia y confianza **0,464**; sin el proveedor de polígonos, la confianza es
    **0,415** y la evidencia no lleva `longitud_entorno_m`. Para cualquier candidato, la
    confianza con la corroboración es ≥ que sin ella y ≤ `confianza_base` (test con varios
    valores de `f` y de pesos, incluido `f_c = 0`, que deja la confianza igual)."""
    assert SIGNAL_WEIGHTS["limite_poligono_catastral"] == 0.3
    assert CORROBORATION_CONTEXT_M == 100.0
    candidate = _candidate()
    (part,) = candidate.stretch.lines
    assert part[0] == pytest.approx((60.0, 0.0))
    assert part[-1] == pytest.approx((140.0, 0.0))
    assert candidate.conditions == ("dentro_de_cierre",)
    assert [(s.signal.identifier, s.support_fraction) for s in candidate.signals] == [
        ("limite_poligono_catastral", 0.6),
        ("parcela_no_camino", 1.0),
    ]
    assert _evidence(candidate)["longitud_entorno_m"] == 200.0
    assert [m.name for m in candidate.evidence][-1] == "longitud_entorno_m"
    assert candidate.confidence == 0.464
    assert candidate.method == CUT_METHOD

    without = _candidate(with_zoning=False)
    assert without.confidence == 0.415
    assert "longitud_entorno_m" not in _evidence(without)
    assert [s.signal.identifier for s in without.signals] == ["parcela_no_camino"]

    # Propiedad: varios f_c (incluido 0) y varios pesos.
    n = len(_samples())
    parcel_reading = _parcel_reading()
    supports = [set(), {0}, set(range(4)), set(range(14, 26)), APOYAN, set(range(n))]
    for weights in ((0.6, 0.3), (0.6, 0.0), (0.6, 1.0), (0.2, 0.9), (1.0, 0.5)):
        monkeypatch.setattr(
            cut_method,
            "SIGNAL_WEIGHTS",
            MappingProxyType(
                {"parcela_no_camino": weights[0], "limite_poligono_catastral": weights[1]}
            ),
        )
        (base,) = build_cut_candidates(_report(), {KEY: [parcel_reading]})
        for apoya in supports:
            zoning = SignalReading(ZONING_SIGNAL, _verdicts(n, apoya), (), (ZONING_PROVENANCE,))
            (with_c,) = build_cut_candidates(_report(), {KEY: [parcel_reading, zoning]})
            assert with_c.stretch == base.stretch
            assert base.confidence <= with_c.confidence <= _evidence(with_c)["confianza_base"]
            if not apoya:  # f_c = 0: no entra y la confianza queda igual
                assert with_c.confidence == base.confidence
                assert with_c.signals == base.signals
                assert with_c.evidence == base.evidence


def test_ca3_la_corroboracion_nunca_crea_un_candidato() -> None:
    """CA3. Dado el mismo trazado y los mismos polígonos **sin ninguna parcela**, cuando se
    detectan candidatos, entonces no se crea ninguno (la señal de corroboración nunca entra en
    las rachas); y un `CutCandidate` cuya única señal es de corroboración, o que lista
    `"existencia_previa"` entre sus `conditions`, se rechaza en `__post_init__`."""
    assert build_cut_candidates(_report(), {KEY: [_zoning_reading()]}) == ()
    assert build_cut_candidates(_report(), {KEY: [_parcel_reading(()), _zoning_reading()]}) == ()
    # Aunque la corroboración apoye en todas las muestras.
    n = len(_samples())
    everywhere = SignalReading(ZONING_SIGNAL, _verdicts(n, set(range(n))), (), ())
    assert build_cut_candidates(_report(), {KEY: [everywhere]}) == ()

    # El mismo resultado por el caso de uso, con los dos proveedores reales.
    boundaries = Boundaries((-500.0, -500.0, 500.0, 500.0))
    use_case = DetectCutCandidatesUseCase(
        ReportSource(_report()),
        [
            CadastralParcelSignalProvider(lambda _code: ParcelsPort([]), boundaries, 900.0),
            CadastralZoningSignalProvider(
                _ZonesPort([_zone("Z1", Z1), _zone("Z2", Z2)]), boundaries, 900.0
            ),
        ],
        Sink(),
    )
    assert use_case.execute(INE).candidates == ()

    candidate = _candidate()
    zoning_support = next(s for s in candidate.signals if s.signal == ZONING_SIGNAL)
    with pytest.raises(ValueError, match="señal de condición"):
        dataclasses.replace(candidate, signals=(zoning_support,))
    bad_conditions: Any = ("dentro_de_cierre", "existencia_previa")
    with pytest.raises(ValueError, match="existencia_previa"):
        dataclasses.replace(candidate, conditions=bad_conditions)
    only_corroboration: Any = ("existencia_previa",)
    with pytest.raises(ValueError):
        dataclasses.replace(candidate, conditions=only_corroboration, signals=(zoning_support,))


def test_ca4_fichero_interno_sin_geometria_ni_etiqueta_y_con_ida_y_vuelta(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado el fichero interno de candidatos escrito con la señal nueva, entonces: la
    señal aparece con `condicion: "existencia_previa"`, su evidencia y la del candidato son
    solo longitudes (`m`) y fracciones (`fraccion`), no hay geometría de polígono ni la
    etiqueta del polígono (un fake de `CadastralZoningPort` con la etiqueta centinela
    `ZZ-CENTINELA-218` no deja ese texto en el fichero ni en stdout), toda procedencia de la
    señal tiene `redistribucion: "solo_uso_interno"` y fuente `catastro_wfs_cp_zoning`, y el
    lector reconstruye el mismo informe (ida y vuelta, lección de #128)."""
    boundaries = Boundaries((-500.0, -500.0, 500.0, 500.0))
    salida = tmp_path / "salida"
    use_case = DetectCutCandidatesUseCase(
        ReportSource(_report()),
        [
            CadastralParcelSignalProvider(
                lambda _code: ParcelsPort([parcel(ORDINARY, rect(50.0, -50.0, 150.0, 50.0))]),
                boundaries,
                900.0,
            ),
            CadastralZoningSignalProvider(
                _ZonesPort(
                    [_zone(CENTINELA, Geometry(rings=(Z1.rings[0], Z2.rings[0]), srid=25830))]
                ),
                boundaries,
                900.0,
            ),
        ],
        GeoJsonCutCandidateWriter(salida),
    )
    result = use_case.execute(INE)
    (candidate,) = result.candidates
    assert candidate.confidence == 0.464
    text = (salida / f"{INE}.geojson").read_text(encoding="utf-8")
    data = json.loads(text)
    _check_internal_file(data, text)

    # Ida y vuelta: el lector reconstruye el informe y volver a escribirlo da los mismos bytes.
    reread = GeoJsonCutCandidateReader(salida).get_report(INE)
    assert reread is not None
    assert report_to_geojson_text(reread) == text
    assert [c.candidate_id for c in reread.candidates] == [candidate.candidate_id]
    assert reread.candidates[0].signals == candidate.signals
    assert reread.candidates[0].confidence == candidate.confidence
    assert reread.signals == result.signals

    # Por la CLI, con la etiqueta centinela en la respuesta del WFS: nada en el fichero ni en
    # stdout.
    zones = tuple(
        dataclasses.replace(zone, label=CENTINELA) for zone in generate_catastro.corte_zones()
    )
    http = _CatastroHttp(zoning=generate_catastro.wfs_cz_collection(zones))
    _write_discrepancies(tmp_path / "derived")
    _warm_cache(tmp_path, http)
    assert "cp:CadastralZoning" in http.calls
    capsys.readouterr()
    cli_salida = tmp_path / "cli"
    assert _cli_sin_red(monkeypatch, tmp_path, cli_salida) == 0
    out = capsys.readouterr()
    assert CENTINELA not in out.out and CENTINELA not in out.err
    cli_text = (cli_salida / f"{INE}.geojson").read_text(encoding="utf-8")
    assert CENTINELA in generate_catastro.wfs_cz_collection(zones).decode("latin-1")
    _check_internal_file(json.loads(cli_text), cli_text)


def _check_internal_file(data: dict[str, Any], text: str) -> None:
    assert CENTINELA not in text
    (feature,) = data["features"]
    props = feature["properties"]
    by_id = {s["senal"]["identificador"]: s for s in props["senales"]}
    zoning = by_id["limite_poligono_catastral"]
    assert zoning["senal"] == {
        "identificador": "limite_poligono_catastral",
        "version": 1,
        "condicion": "existencia_previa",
    }
    assert set(zoning) == {"senal", "fraccion_apoyo", "fraccion_sin_dato", "procedencia"}
    assert zoning["fraccion_apoyo"] == 0.6
    assert props["condiciones"] == ["dentro_de_cierre"]
    assert {m["unidad"] for m in props["evidencia"]} <= {"m", "fraccion"}
    assert "longitud_entorno_m" in {m["medida"] for m in props["evidencia"]}
    summaries = {s["senal"]["identificador"]: s for s in data["properties"]["senales"]}
    provenances = zoning["procedencia"] + summaries["limite_poligono_catastral"]["procedencia"]
    assert provenances
    for item in provenances:
        assert item["fuente"] == "catastro_wfs_cp_zoning"
        assert item["redistribucion"] == "solo_uso_interno"
    # Sin geometría de polígono: la única geometría es la del tramo, y ninguna coordenada de
    # los polígonos (y = 3 o 103, x = −100 o 300, relativas al origen) aparece en el fichero.
    assert text.count('"coordinates"') == 1
    origin = feature["geometry"]["coordinates"][0][0]
    x0, y0 = origin[0] - 60.0, origin[1]
    polygon_values = {y0 + 3.0, y0 + 103.0, x0 - 100.0, x0 + 300.0}
    assert not polygon_values & set(_numbers(data))


def test_ca5_misma_medicion_con_y_sin_la_corroboracion(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """CA5. Dado un municipio de fixture con caché de parcelas y de polígonos, cuando se
    ejecuta `candidatos-corte --sin-red` con y sin el proveedor de polígonos y se mide cada
    salida con `medir-candidatos` (mismo `casos.json` de fixture), entonces los dos conjuntos
    de candidatos tienen los mismos `candidate_id` y tramos, los dos informes de medición
    tienen los mismos recuentos de cobertura y precisión, y el informe registra
    `metodo_candidatos == ["candidato_corte@2"]`. `docs/validacion/casos.json` no cambia (test
    con su sha256 congelado)."""
    _write_discrepancies(tmp_path / "derived")
    _warm_cache(tmp_path, _CatastroHttp())
    con, sin = tmp_path / "con_poligonos", tmp_path / "sin_poligonos"
    assert _cli_sin_red(monkeypatch, tmp_path, con) == 0
    assert _cli_sin_red(monkeypatch, tmp_path, sin, with_zoning=False) == 0
    with_zoning, without_zoning = _file(con), _file(sin)
    assert _tramos(with_zoning) == _tramos(without_zoning)
    assert len(_tramos(with_zoning)) == 1
    # La corroboración sí actúa: sube la confianza (0,415 -> 0,464, el ejemplo trabajado).
    assert with_zoning["features"][0]["properties"]["confianza"] == 0.464
    assert without_zoning["features"][0]["properties"]["confianza"] == 0.415

    casos = escribir_casos(tmp_path / "validacion")
    informes = []
    for entrada in (con, sin):
        salida = tmp_path / f"medicion_{entrada.name}.json"
        assert medir(casos, entrada, salida) == 0
        informes.append(json.loads(salida.read_text(encoding="utf-8")))
    for key in ("cobertura", "precision", "no_evaluables"):
        assert informes[0][key] == informes[1][key], key
    for informe in informes:
        assert informe["metodo_candidatos"] == ["candidato_corte@2"]

    casos_reales = ROOT / "docs" / "validacion" / "casos.json"
    assert hashlib.sha256(casos_reales.read_bytes()).hexdigest() == CASOS_SHA256


def test_ca6_textos_iguales_y_catastro_sin_citar_no_se_publica(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado `describe_candidate` y `build_candidate_card` de un candidato con la
    corroboración, entonces sus textos son los mismos que sin ella (solo cambia la confianza
    en palabras si cruza un umbral), `CANDIDATE_VALIDATION.text_hash` no cambia y ninguna
    cadena nueva menciona «polígono» ni «1942». Un candidato con la corroboración y **sin**
    `parcela_no_camino` hace que `build_candidate_card` lance `UncitedCatastroSignalError`
    (subclase de `MissingCatastroDateError`), así que `publicar-candidatos` falla para ese
    municipio y no escribe nada."""
    with_c, without = _candidate(), _candidate(with_zoning=False)
    assert describe_candidate(with_c) == describe_candidate(without)
    card_with = build_candidate_card(with_c, for_publication=False)
    card_without = build_candidate_card(without, for_publication=False)
    assert dataclasses.replace(card_with, confidence_level=card_without.confidence_level) == (
        card_without
    )
    assert CANDIDATE_VALIDATION.text_hash == compute_candidate_text_hash()
    assert CANDIDATE_VALIDATION.text_hash == (
        "ef7bd590524e8bd54912161cccc1bb3a80af445bb635b7f87c0206e4d09f2244"
    )
    for visible in (describe_candidate(with_c), card_with.as_text()):
        lowered = visible.lower()
        assert "polígono" not in lowered and "poligono" not in lowered and "1942" not in lowered
    for path in SRC.rglob("*.py"):
        assert "1942" not in path.read_text(encoding="utf-8"), path

    # Corroboración de Catastro sin `parcela_no_camino`: no hay ficha.
    assert issubclass(UncitedCatastroSignalError, MissingCatastroDateError)
    aprobado = revision.candidates()["aprobado"]
    visibility = SignalRef("visibilidad_ortofoto", 1, "no_se_distingue")
    uncited = dataclasses.replace(
        aprobado,
        conditions=("no_se_distingue",),
        signals=(
            SignalSupport(ZONING_SIGNAL, 0.6, 0.0, (ZONING_PROVENANCE,)),
            SignalSupport(visibility, 1.0, 0.0, (revision.VIA_PROVENANCE,)),
        ),
    )
    with pytest.raises(UncitedCatastroSignalError):
        build_candidate_card(uncited)

    # `publicar-candidatos` falla para el municipio y no escribe nada.
    entrada = tmp_path / "candidatos"
    report = dataclasses.replace(revision.report(), candidates=(uncited,))
    GeoJsonCutCandidateWriter(entrada).write(report)
    comparacion = tmp_path / "comparacion"
    comparacion.mkdir()
    (comparacion / f"{INE}.json").write_text(
        publicar.manifest_text_for(entrada / f"{INE}.geojson"), encoding="utf-8"
    )
    reread = GeoJsonCutCandidateReader(entrada).get_report(INE)
    assert reread is not None
    curated = tmp_path / "curated"
    (curated / INE).mkdir(parents=True)
    review = {
        "candidate_id": uncited.candidate_id,
        "review": "aprobado",
        "reviewed_by": revision.REVIEWER,
        "reviewed_at": revision.REVIEWED_AT,
        "candidate_sha256": candidate_fingerprint(reread.candidates[0]),
    }
    (curated / INE / "revision.json").write_text(
        json.dumps({"municipio": INE, "revisiones": [review]}), encoding="utf-8"
    )
    site = tmp_path / "site" / "datos"
    measurement = ROOT / "tests" / "fixtures" / "candidatos_publicar" / "medicion.json"
    code = _run(
        [
            "publicar-candidatos",
            "--municipio",
            INE,
            "--medicion",
            str(measurement),
            "--entrada",
            str(entrada),
            "--curated",
            str(curated),
            "--comparacion",
            str(comparacion),
            "--salida",
            str(site),
            "--capas",
            str(ROOT / "tests" / "fixtures" / "candidatos_publicar" / "capas"),
            "--curated-historico",
            str(tmp_path / "sin_curated_historico"),
            "--cache-historico",
            str(tmp_path / "sin_cache_historico"),
        ]
    )
    assert code == 1
    err = capsys.readouterr().err
    assert f"ERROR {INE}: no publicable" in err
    assert "parcela_no_camino" in err
    assert not site.exists() or not any(site.rglob("*"))


def test_ca7_mismo_candidate_id_y_huella_distinta() -> None:
    """CA7. Dado `candidate_id` de un candidato v2 con el mismo sujeto y tramo que uno v1,
    entonces es el mismo (el identificador usa `CANDIDATE_ID_METHOD = candidato_corte@1`,
    congelado); su huella de revisión (ADR 0047) sí cambia, porque cubre el método y la
    confianza. Un test fija un `candidate_id` de la fixture de #168
    (`tests/fixtures/candidatos_revision/`)."""
    assert CANDIDATE_ID_METHOD.identifier == "candidato_corte"
    assert CANDIDATE_ID_METHOD.version == 1
    assert CUT_METHOD.version == 2
    candidate = _candidate()
    # El id que daba la fórmula de v1 (ADR 0039 §5), escrita aquí a mano.
    payload = {
        "metodo": ["candidato_corte", 1],
        "municipio": INE,
        "fuente": "via_pecuaria_oficial",
        "trazado": "VP-1",
        "tramo": stretch_key(candidate.stretch),
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert candidate.candidate_id == hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    without = _candidate(with_zoning=False)
    assert without.candidate_id == candidate.candidate_id

    v1 = dataclasses.replace(without, method=CANDIDATE_ID_METHOD)
    assert candidate_fingerprint(v1) != candidate_fingerprint(without)  # solo el método
    assert candidate_fingerprint(without) != candidate_fingerprint(candidate)  # y la confianza

    fixture = ROOT / "tests" / "fixtures" / "candidatos_revision" / "candidatos"
    report = GeoJsonCutCandidateReader(fixture).get_report(INE)
    assert report is not None
    assert report.method.version == 1  # fichero de un método anterior que el lector acepta
    ids = []
    for item in report.candidates:
        kind = item.subject.source.kind
        assert _candidate_id(INE, kind, item.subject.trail_id, item.stretch) == item.candidate_id
        ids.append(item.candidate_id)
    assert "12b804770c6c38bd" in ids


def test_ca8_sin_poligonos_en_la_cache_la_senal_sale_sin_datos(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado `candidatos-corte --sin-red` sobre una caché sin respuestas de
    `CadastralZoning`, entonces la señal `limite_poligono_catastral` sale `sin_datos` con su
    motivo en el informe y en la línea «señales sin_datos», los candidatos son los mismos que
    solo con parcelas (confianza sin corroboración) y el comando no falla por eso."""
    _write_discrepancies(tmp_path / "derived")
    http = _CatastroHttp(zoning=None)
    _warm_cache(tmp_path, http, with_zoning=False)  # solo parcelas en la caché
    assert set(http.calls) == {"cp:CadastralParcel"}
    capsys.readouterr()

    con, solo_parcelas = tmp_path / "con", tmp_path / "solo_parcelas"
    assert _cli_sin_red(monkeypatch, tmp_path, con) == 0
    out = capsys.readouterr().out
    assert f"{INE}: 1 candidatos; señales sin_datos: limite_poligono_catastral ->" in out
    data = _file(con)
    summaries = {s["senal"]["identificador"]: s for s in data["properties"]["senales"]}
    zoning = summaries["limite_poligono_catastral"]
    assert zoning["estado"] == "sin_datos"
    assert zoning["motivo"] and "sin red" in zoning["motivo"]
    assert summaries["parcela_no_camino"]["estado"] == "ejecutada"

    assert _cli_sin_red(monkeypatch, tmp_path, solo_parcelas, with_zoning=False) == 0
    reference = _file(solo_parcelas)
    assert _tramos(data) == _tramos(reference)
    assert data["features"] == reference["features"]
    assert data["features"][0]["properties"]["confianza"] == 0.415


def test_ca9_capas_respetadas() -> None:
    """CA9. Dado `lint-imports`, `mypy` y `ruff`, entonces pasan: `domain/cut_signal_zoning.py`
    solo importa stdlib y dominio, `application/cut_signals.py` solo importa ports y dominio,
    y `CatastroZoningAdapter` solo se instancia en `cli/`."""
    stdlib = set(sys.stdlib_module_names)
    for module in _imports(SRC / "domain" / "cut_signal_zoning.py"):
        assert module.split(".")[0] in stdlib or module.startswith("parcel_intel.domain"), module
    for module in _imports(SRC / "application" / "cut_signals.py"):
        assert module.split(".")[0] in stdlib or module.startswith(
            ("parcel_intel.domain", "parcel_intel.ports")
        ), module
    instantiated = [
        path.relative_to(SRC).parts[0]
        for path in SRC.rglob("*.py")
        if "CatastroZoningAdapter(" in path.read_text(encoding="utf-8")
        and path.name != "zoning_adapter.py"
    ]
    assert instantiated and set(instantiated) == {"cli"}
