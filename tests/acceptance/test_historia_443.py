"""Historia #443: señal «parcela en la franja» de la vía pecuaria (ADR 0087).

Todo sintético y sin red salvo CA11, que usa una pieza real de las fixtures de #36 (IDEM) con
dos parcelas sintéticas. Los literales de CA1–CA4, CA9 y CA10 son la tabla «Oráculo» del ADR
0087 (`tests/parcel_strip_support.ORACLE`). CA8 se pasa en local (`pendiente-local`): Catastro
rechaza a los runners de Actions.
"""

import argparse
import ast
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from parcel_intel.adapters.parcel_strip_files import (
    GeoJsonParcelStripWriter,
    parse_parcel_strip_file,
)
from parcel_intel.adapters.raw_cache import RawCacheMissError
from parcel_intel.adapters.shapely_geometry import ShapelyParcelStripCover
from parcel_intel.application.detect_parcel_in_strip import DetectParcelInStripUseCase
from parcel_intel.cli import main
from parcel_intel.domain.geometry import BBox, Geometry
from parcel_intel.domain.kit_campo import KIT_LAYER_IDS
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.parcel import Parcel
from parcel_intel.domain.parcel_strip import (
    NOTICE,
    PARCEL_STRIP_TEXT,
    MunicipalParcelStripReport,
    ParcelStripAssessment,
)
from parcel_intel.domain.published_layers import (
    INDEXED_LAYER_IDS,
    PUBLISHABLE_LAYER_IDS,
    PUBLISHED_LAYERS,
)
from parcel_intel.ports.errors import CadastralServiceError
from tests.cut_signal_support import CADASTRE, ParcelsPort, parcel, rect
from tests.fixtures.parcela_franja.oraculo_shapely import (
    diagonal_parcels,
    oracle,
    real_piece,
)
from tests.parcel_strip_support import (
    CASE_SPACING_M,
    ORACLE,
    TILE_SIDE_M,
    Layers,
    ParcelStripSink,
    layer_of,
    oracle_parcels,
    ordinary_ref,
    road_ref,
    strip_piece,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

DEFAULT_OUT = Path("data/derived/parcela_franja/interno")
SRC = Path(__file__).resolve().parents[2] / "src" / "parcel_intel"
NEW_MODULES = (
    SRC / "domain" / "parcel_strip.py",
    SRC / "ports" / "parcel_strip.py",
    SRC / "application" / "detect_parcel_in_strip.py",
    SRC / "adapters" / "shapely_geometry" / "parcel_strip_cover.py",
    SRC / "adapters" / "parcel_strip_files" / "geojson_writer.py",
    SRC / "adapters" / "parcel_strip_files" / "models.py",
)
FORBIDDEN = ("invasión", "invasion", "ocupación ilegal", "usurpación", "usurpacion", "ilegal")
RUSTIC_REFERENCE = re.compile(r"\d{5}[A-Z]\d{8}")
TOL = 1e-9


def _use_case(
    layer: MunicipalLivestockTrailLayer,
    port: object,
    sink: object = None,
    tile_side_m: float = TILE_SIDE_M,
) -> DetectParcelInStripUseCase:
    return DetectParcelInStripUseCase(
        Layers(layer),
        lambda _code: port,  # type: ignore[arg-type,return-value]
        ShapelyParcelStripCover(),
        sink or ParcelStripSink(),  # type: ignore[arg-type]
        tile_side_m,
    )


def _case(case: str) -> ParcelStripAssessment:
    report = _use_case(layer_of(strip_piece()), ParcelsPort(oracle_parcels(case))).execute("28043")
    [result] = report.pieces
    return result.assessment


def _check_oracle(case: str, assessment: ParcelStripAssessment) -> None:
    road, non_road, other, unparcelled, core, patch, count, outcome, band = ORACLE[case]
    assert assessment.road_fraction == pytest.approx(road, abs=TOL), case
    assert assessment.non_road_fraction == pytest.approx(non_road, abs=TOL), case
    assert assessment.other_fraction == pytest.approx(other, abs=TOL), case
    assert assessment.unparcelled_fraction == pytest.approx(unparcelled, abs=TOL), case
    assert assessment.core_fraction == pytest.approx(core, abs=TOL), case
    assert assessment.largest_core_patch_m2 == pytest.approx(patch, abs=1e-6), case
    assert assessment.non_road_parcel_count == count, case
    assert assessment.outcome == outcome, case
    assert assessment.confidence == band, case


def _four(assessment: ParcelStripAssessment) -> float:
    parts = (
        assessment.road_fraction,
        assessment.non_road_fraction,
        assessment.other_fraction,
        assessment.unparcelled_fraction,
    )
    assert all(p is not None for p in parts)
    return sum(p for p in parts if p is not None)


def test_ca1_cuatro_fracciones_que_suman_1_con_prioridad_en_lo_solapado() -> None:
    """CA1. Dada una pieza de franja y parcelas de fixture, cuando se mide, entonces salen
    cuatro fracciones que suman 1, sin contar dos veces lo solapado: en parcela de camino, en
    parcela que no es camino, en parcela «otra» y sin parcela. Lo solapado se asigna por
    prioridad: camino, después no camino, después otra. Caso «solape» del oráculo: camino 0,60
    y no camino 0,40."""
    for case in ORACLE:
        assessment = _case(case)
        assert _four(assessment) == pytest.approx(1.0, abs=TOL), case
        _check_oracle(case, assessment)
    solape = _case("solape")
    assert solape.road_fraction == pytest.approx(0.60, abs=TOL)
    assert solape.non_road_fraction == pytest.approx(0.40, abs=TOL)

    # Prioridad no camino > otra: una urbana bajo una rústica no camino no cuenta dos veces.
    parcels = [
        parcel(ordinary_ref(1), rect(-100, -100, 600, 10)),
        parcel("1234567VK1234S", rect(-100, -100, 600, 20)),
    ]
    [result] = _use_case(layer_of(strip_piece()), ParcelsPort(parcels)).execute("28043").pieces
    assert result.assessment.non_road_fraction == pytest.approx(0.5, abs=TOL)
    assert result.assessment.other_fraction == pytest.approx(0.5, abs=TOL)
    assert _four(result.assessment) == pytest.approx(1.0, abs=TOL)


def test_ca2_indicio_por_nucleo_con_banda_evidencia_y_procedencia(tmp_path: Path) -> None:
    """CA2. Dada una franja cuya fracción de **núcleo** no camino (la parte de la región no
    camino que queda tras erosionarla `PARCEL_STRIP_TOLERANCE_M`) alcanza el umbral, entonces
    hay indicio con su banda de confianza, evidencia reproducible (las cuatro fracciones, el
    núcleo, `mayor_mancha_nucleo_m2` y `parcelas_no_camino`) y procedencia: Catastro con fecha
    de descarga y vías de #36. Casos «baja» (núcleo 0,25), «media» (0,35) y «alta» (1,0)."""
    for case, band in (("baja", "baja"), ("media", "media"), ("alta", "alta")):
        assessment = _case(case)
        assert assessment.outcome == "indicio"
        assert assessment.confidence == band
        _check_oracle(case, assessment)

    pieces = [strip_piece(f"VP-{c}", dx=k * CASE_SPACING_M) for k, c in enumerate(ORACLE)]
    parcels = [p for k, c in enumerate(ORACLE) for p in oracle_parcels(c, dx=k * CASE_SPACING_M)]
    report = _use_case(
        layer_of(*pieces), ParcelsPort(parcels), GeoJsonParcelStripWriter(tmp_path)
    ).execute("28043")
    data = json.loads((tmp_path / "28043.geojson").read_text(encoding="utf-8"))
    by_id = {f["id"]: f["properties"] for f in data["features"]}
    for case in ("baja", "media", "alta"):
        props = by_id[f"VP-{case}"]
        core, patch, count = ORACLE[case][4:7]
        assert props["resultado"] == "indicio" and props["confianza"] == ORACLE[case][8]
        assert props["fraccion_nucleo_no_camino"] == pytest.approx(core, abs=TOL)
        assert props["mayor_mancha_nucleo_m2"] == pytest.approx(patch, abs=TOL)
        assert props["parcelas_no_camino"] == count
        total = sum(
            props[k]
            for k in (
                "fraccion_camino",
                "fraccion_no_camino",
                "fraccion_parcela_otra",
                "fraccion_sin_parcela",
            )
        )
        assert total == pytest.approx(1.0, abs=1e-3)
        assert props["texto"] == PARCEL_STRIP_TEXT
    collection = data["properties"]
    [catastro] = collection["procedencia_catastro"]
    assert catastro["fuente"] == CADASTRE.source
    assert catastro["fecha_descarga"] == CADASTRE.retrieved_at.isoformat()
    assert catastro["redistribucion"] == "solo_uso_interno"
    [vias] = collection["procedencia_vias"]
    assert {"fuente", "url", "fecha_descarga", "licencia"} <= set(vias)
    assert report.cadastral_provenance == (CADASTRE,)
    # Reproducible: el mismo informe da los mismos bytes.
    first = (tmp_path / "28043.geojson").read_bytes()
    GeoJsonParcelStripWriter(tmp_path).write(report)
    assert (tmp_path / "28043.geojson").read_bytes() == first


def test_ca3_sin_indicio_en_camino_sin_parcela_o_por_debajo_de_la_banda() -> None:
    """CA3. Dada una franja casi toda en parcela de camino o sin parcela, entonces no hay
    indicio. Lo mismo si la parcela no camino solo entra en la franja menos que la banda de
    tolerancia: caso «borde», con no camino 0,10 y núcleo 0."""
    for case in ("borde", "vacia"):
        assessment = _case(case)
        assert assessment.outcome == "sin_indicio" and assessment.confidence is None
        _check_oracle(case, assessment)
    road = [parcel(road_ref(1), rect(-100, -100, 600, 120))]
    [result] = _use_case(layer_of(strip_piece()), ParcelsPort(road)).execute("28043").pieces
    assert result.assessment.outcome == "sin_indicio"
    assert result.assessment.road_fraction == pytest.approx(1.0, abs=TOL)
    borde = _case("borde")
    assert borde.non_road_fraction == pytest.approx(0.10, abs=TOL)
    assert borde.core_fraction == pytest.approx(0.0, abs=TOL)


def test_ca4_pieza_pequena_no_evaluable_sin_pedir_teselas() -> None:
    """CA4. Dada una pieza menor que `MIN_PIECE_AREA_M2`, entonces sale `no_evaluable` con
    motivo y **no se pide ninguna tesela**."""
    port = ParcelsPort([parcel(ordinary_ref(1), rect(-100, -100, 600, 120))])
    astilla = strip_piece(length_m=20.0, width_m=20.0)  # 400 m²
    report = _use_case(layer_of(astilla), port).execute("28043")
    [result] = report.pieces
    assert result.assessment.outcome == "no_evaluable"
    assert result.assessment.reason and "500" in result.assessment.reason
    assert result.assessment.core_fraction is None
    assert port.requests == []
    assert report.cadastral_provenance == ()


class _MissingFromCache:
    def get_parcels_in_bbox(self, bbox: BBox) -> list[Parcel]:
        raise RawCacheMissError("no cacheada")


def _run(*argv: str) -> int:
    parser = main._build_parser()
    return int(main._parcela_en_franja(parser.parse_args(["parcela-en-franja", *argv])))


def _patch(monkeypatch: pytest.MonkeyPatch, use_case: DetectParcelInStripUseCase) -> None:
    monkeypatch.setattr(main, "build_parcel_strip_use_case", lambda *a, **k: use_case)


def test_ca5_tesela_que_falta_o_falla_deja_sin_datos_y_el_comando_avisa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dada una tesela de Catastro que falta (con `--sin-red`) o que falla
    (`TILE_UNAVAILABLE`), y que toca la pieza ampliada con la tolerancia, entonces la pieza
    queda `sin_datos` con su motivo y nunca «sin indicio». El comando lo avisa por stderr y no
    sale con 1 solo por eso."""
    # Con --sin-red: la tesela no está en la caché.
    cached = main._CachedParcels(_MissingFromCache())  # type: ignore[arg-type]
    [result] = _use_case(layer_of(strip_piece()), cached).execute("28043").pieces
    assert result.assessment.outcome == "sin_datos"
    assert result.assessment.reason and "sin red" in result.assessment.reason

    # Rejilla de 100 m que arranca en y = -102: la fila y ∈ [-102, -2] no toca la pieza
    # (y ∈ [0, 20]) pero sí la pieza ampliada 3 m (y ∈ [-3, 23]).
    layer = layer_of(strip_piece(), bbox=(-102.0, -102.0, 698.0, 298.0))
    parcels = oracle_parcels("vacia")

    def below(tile: BBox) -> Exception | None:
        return CadastralServiceError("tesela sin datos") if tile[3] <= -2.0 else None

    def far(tile: BBox) -> Exception | None:
        return CadastralServiceError("tesela sin datos") if tile[1] >= 98.0 else None

    [touching] = (
        _use_case(layer, ParcelsPort(parcels, fail=below), tile_side_m=100.0)
        .execute("28043")
        .pieces
    )
    assert touching.assessment.outcome == "sin_datos"
    assert (
        touching.assessment.reason and "tesela de Catastro sin datos" in touching.assessment.reason
    )
    [untouched] = (
        _use_case(layer, ParcelsPort(parcels, fail=far), tile_side_m=100.0).execute("28043").pieces
    )
    assert untouched.assessment.outcome == "sin_indicio"

    out = tmp_path / "salida"
    _patch(
        monkeypatch,
        _use_case(layer, ParcelsPort(parcels, fail=below), GeoJsonParcelStripWriter(out), 100.0),
    )
    assert _run("--municipio", "28043", "--sin-red") == 0
    captured = capsys.readouterr()
    assert "AVISO 28043: 1 piezas sin datos de Catastro" in captured.err
    assert "sin_datos=1" in captured.out
    data = json.loads((out / "28043.geojson").read_text(encoding="utf-8"))
    [feature] = data["features"]
    assert feature["properties"]["resultado"] == "sin_datos"
    assert feature["properties"]["motivo"]


def _mixed_layer() -> tuple[MunicipalLivestockTrailLayer, list[Parcel]]:
    cases = ("baja", "borde", "otra")
    pieces = [strip_piece(f"VP-{c}", dx=k * CASE_SPACING_M) for k, c in enumerate(cases)]
    pieces.append(strip_piece("VP-astilla", dx=len(cases) * CASE_SPACING_M, length_m=20.0))
    parcels = [p for k, c in enumerate(cases) for p in oracle_parcels(c, dx=k * CASE_SPACING_M)]
    return layer_of(*pieces), parcels


def test_ca6_fichero_interno_lista_blanca_sin_catastro_y_nada_publicable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. El fichero interno `data/derived/parcela_franja/interno/<ine>.geojson`
    (EPSG:25830, `solo_uso_interno`, reproducible byte a byte) lleva una feature por pieza con
    cualquier resultado. No lleva referencia catastral, número ni polígono de parcela,
    titularidad ni ninguna geometría derivada de Catastro (ni parcelas, ni núcleo, ni manchas):
    solo la geometría de la pieza de la IDEM. Se comprueba con la lista blanca pydantic
    `extra="forbid"` y con un escáner del texto que busca el patrón de referencia rústica. Nada
    va a `site/`, y `parcela_franja` no está en `publicar-capas` ni en el kit."""
    layer, parcels = _mixed_layer()
    monkeypatch.chdir(tmp_path)
    _patch(
        monkeypatch, _use_case(layer, ParcelsPort(parcels), GeoJsonParcelStripWriter(DEFAULT_OUT))
    )
    assert _run("--municipio", "28043") == 0
    captured = capsys.readouterr()
    written = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file())
    assert written == [DEFAULT_OUT / "28043.geojson"]
    first = written[0].read_bytes()
    text = first.decode("utf-8")
    data = json.loads(text)
    assert data["crs"]["properties"]["name"].endswith("25830")
    assert data["properties"]["redistribucion"] == "solo_uso_interno"
    assert [f["properties"]["resultado"] for f in data["features"]] == [
        "indicio",
        "sin_indicio",
        "sin_indicio",
        "no_evaluable",
    ]
    for feature, piece in zip(data["features"], layer.trails, strict=True):
        [ring] = piece.geometry.rings
        assert feature["geometry"] == {
            "type": "Polygon",
            "coordinates": [[[round(x, 2), round(y, 2)] for x, y in ring]],
        }
    for item in parcels:
        assert item.cadastral_reference not in text + captured.out + captured.err
    assert not RUSTIC_REFERENCE.search(text + captured.out + captured.err)
    lowered = text.lower()
    for word in ("titular", "propietari", "referencia", "poligono", "polígono", "refcat"):
        assert word not in lowered
    parse_parcel_strip_file(text)  # extra="forbid": una propiedad ajena lo invalida
    tampered = json.loads(text)
    tampered["features"][0]["properties"]["referencia_catastral"] = "x"
    with pytest.raises(ValueError):
        parse_parcel_strip_file(json.dumps(tampered))

    assert _run("--municipio", "28043") == 0
    assert written[0].read_bytes() == first
    assert not (tmp_path / "site").exists()

    for layer_id in ("parcela_franja", "parcela_en_franja"):
        assert layer_id not in PUBLISHED_LAYERS
        assert layer_id not in INDEXED_LAYER_IDS
        assert layer_id not in PUBLISHABLE_LAYER_IDS
        assert layer_id not in KIT_LAYER_IDS
        with pytest.raises(SystemExit):
            main._build_parser().parse_args(
                ["publicar-capas", "--municipio", "28043", "--capa", layer_id]
            )


class _PerCode:
    def __init__(self, failing: set[str], empty: set[str]) -> None:
        self._failing, self._empty = failing, empty

    def get_layer(self, municipality_code: str) -> MunicipalLivestockTrailLayer:
        if municipality_code in self._failing:
            raise RuntimeError("fallo sintético")
        if municipality_code in self._empty:
            return layer_of()
        return layer_of(strip_piece())


def test_ca7_comando_lote_sin_vias_y_sin_municipio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Comando `parcela-en-franja --municipio … | --ambito [--sin-red] [--cache]
    [--salida]`: un municipio que falla no frena el lote y el comando sale con 1; sin
    `--municipio` ni `--ambito` sale con 1. Un municipio sin vías dice «sin vías pecuarias; no
    se escribe fichero» y no es fallo."""
    out = tmp_path / "salida"
    use_case = DetectParcelInStripUseCase(
        _PerCode(failing={"28013"}, empty={"28002"}),
        lambda _code: ParcelsPort(oracle_parcels("baja")),
        ShapelyParcelStripCover(),
        GeoJsonParcelStripWriter(out),
        TILE_SIDE_M,
    )
    _patch(monkeypatch, use_case)
    code = _run("--municipio", "28013", "--municipio", "28043", "--municipio", "28002")
    assert code == 1
    captured = capsys.readouterr()
    assert "FALLO 28013" in captured.err
    assert "28002: sin vías pecuarias; no se escribe fichero" in captured.out
    assert "28043: 1 piezas (indicio=1, sin_indicio=0, no_evaluable=0, sin_datos=0;" in (
        captured.out
    )
    assert "  histograma núcleo: [0,0.1)=0 [0.1,0.2)=0 [0.2,0.3)=1 " in captured.out
    assert sorted(p.name for p in out.iterdir()) == ["28043.geojson"]
    assert _run("--municipio", "28043", "--municipio", "28002") == 0
    capsys.readouterr()
    assert _run("--ambito") == 1  # 28013 (del ámbito) falla y los otros seis siguen
    captured = capsys.readouterr()
    assert captured.err.count("FALLO ") == 1
    assert captured.out.count(": 1 piezas (") == 6
    assert _run() == 1
    assert "--municipio" in capsys.readouterr().err
    args = main._build_parser().parse_args(
        ["parcela-en-franja", "--ambito", "--sin-red", "--cache", "c", "--salida", "s"]
    )
    assert args.sin_red and args.ambito and args.cache == Path("c") and args.salida == Path("s")
    assert main._build_parser().parse_args(["parcela-en-franja"]).salida == DEFAULT_OUT


@pytest.mark.integration
@pytest.mark.fuera_de_ci  # Catastro rechaza a los runners de Actions: se pasa en local
def test_ca8_colmenar_real_resumen_para_anotar_en_la_issue(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. [integración, `pendiente-local`] Sobre el Catastro real de Colmenar de Oreja (28043)
    se ejecuta `parcela-en-franja --municipio 28043` en local y se anota en la issue el resumen
    (recuento por resultado y por confianza, histograma del núcleo), además de cuántas piezas
    tienen `fraccion_camino` < 0,05, es decir, vía no dibujada como parcela (riesgo §5.1). El
    indicio `871f6390ff108be1` se mira como ejemplo, no como caso de validación."""
    if not Path("data/raw/catastro").is_dir():
        pytest.skip("falta la caché de Catastro en data/raw (ejecuta `catastro-caminos`)")
    # Sin red: la caché la llena antes `parcela-en-franja --municipio 28043` con red.
    code = _run("--municipio", "28043", "--sin-red", "--salida", str(tmp_path))
    out = capsys.readouterr().out
    assert code == 0
    text = (tmp_path / "28043.geojson").read_text(encoding="utf-8")
    model = parse_parcel_strip_file(text)
    assert not RUSTIC_REFERENCE.search(text)
    counts = Counter(f.properties.resultado for f in model.features)
    assert sum(counts.values()) == model.properties.resumen.piezas
    low_road = sum(
        1
        for f in model.features
        if f.properties.fraccion_camino is not None and f.properties.fraccion_camino < 0.05
    )
    with capsys.disabled():
        print(out)
        print(f"piezas con fraccion_camino < 0,05: {low_road}")
        print(f"histograma no camino: {model.properties.resumen.histograma_no_camino}")


def test_ca9_union_antes_de_erosionar_y_dilucion_en_pieza_larga() -> None:
    """CA9. (Unión antes de erosionar.) Dadas dos parcelas no camino contiguas que cubren entre
    las dos toda la franja, entonces el lindero común no resta núcleo: caso «alta», núcleo 1,0 y
    `parcelas_no_camino` = 2. Dada una finca que entra 15 m en 100 m de una pieza de 500 m,
    entonces sale `sin_indicio` con núcleo 0,1128, `mayor_mancha_nucleo_m2` = 1128 y no camino
    0,15. Es el caso «local», que documenta la dilución."""
    alta = _case("alta")
    assert alta.core_fraction == pytest.approx(1.0, abs=TOL)
    assert alta.non_road_parcel_count == 2
    assert alta.largest_core_patch_m2 == pytest.approx(10000.0, abs=1e-6)
    local = _case("local")
    assert local.outcome == "sin_indicio"
    assert local.core_fraction == pytest.approx(0.1128, abs=TOL)
    assert local.largest_core_patch_m2 == pytest.approx(1128.0, abs=1e-6)
    assert local.non_road_fraction == pytest.approx(0.15, abs=TOL)
    _check_oracle("alta", alta)
    _check_oracle("local", local)


def test_ca10_parcela_urbana_cuenta_como_otra_y_nunca_como_no_camino() -> None:
    """CA10. Dada una parcela de referencia no rústica (urbana) dentro de la franja, entonces
    cuenta en `fraccion_parcela_otra` y nunca en no camino ni en el núcleo. Caso «otra»: otra
    0,60, camino 0,40, `sin_indicio`."""
    otra = _case("otra")
    _check_oracle("otra", otra)
    assert otra.other_fraction == pytest.approx(0.60, abs=TOL)
    assert otra.road_fraction == pytest.approx(0.40, abs=TOL)
    assert otra.non_road_fraction == pytest.approx(0.0, abs=TOL)
    assert otra.core_fraction == pytest.approx(0.0, abs=TOL)
    assert otra.outcome == "sin_indicio"
    # Una referencia ilegible también es «otra».
    parcels = [parcel("no-es-una-referencia", rect(-100, -100, 600, 120))]
    [result] = _use_case(layer_of(strip_piece()), ParcelsPort(parcels)).execute("28043").pieces
    assert result.assessment.other_fraction == pytest.approx(1.0, abs=TOL)
    assert result.assessment.core_fraction == pytest.approx(0.0, abs=TOL)


def test_ca11_adapter_sobre_pieza_real_coincide_con_oraculo_independiente() -> None:
    """CA11. El adapter `ShapelyParcelStripCover` sobre una pieza real de las fixtures de #36 en
    28043 (con varios anillos o curva, filtrada por `livestock_trail_role == "via"`), con dos
    parcelas sintéticas que la cortan en diagonal, da las mismas áreas que un oráculo
    independiente `tests/fixtures/parcela_franja/oraculo_shapely.py` con una tolerancia de 1e-6
    m². El oráculo no importa ni el dominio ni el adapter nuevos."""
    rings = real_piece()
    assert len(rings) >= 2  # 2804303: dos anillos con curvas
    non_road, road = diagonal_parcels(rings)
    expected = oracle(rings, non_road, road)
    got = ShapelyParcelStripCover().cover(
        Geometry(rings, 25830), [Geometry((road,), 25830)], [Geometry((non_road,), 25830)], [], 3.0
    )
    for key, value in expected.items():
        assert getattr(got, key) == pytest.approx(value, abs=1e-6), key
    assert got.road_m2 > 0 and got.non_road_m2 > got.core_m2 > got.largest_core_patch_m2 > 0

    source = Path("tests/fixtures/parcela_franja/oraculo_shapely.py").read_text(encoding="utf-8")
    imported = {
        node.module
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.ImportFrom) and node.module
    } | {
        alias.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    for module in imported:
        assert "parcel_strip" not in module, module
        assert module != "parcel_intel.adapters.shapely_geometry", module


def _strings_and_comments(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    strings = [
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    comments = [line.split("#", 1)[1] for line in source.splitlines() if "#" in line]
    return strings + comments


def test_ca12_textos_de_indicio_a_verificar_sin_palabras_vetadas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA12. Ningún texto de la señal (`PARCEL_STRIP_TEXT`, `NOTICE` ni las líneas del comando)
    contiene «invasión», «ocupación ilegal», «usurpación», «ilegal» ni «propietario». La señal se
    llama siempre «parcela en la franja» y su texto dice «indicio a verificar»."""
    assert "indicio a verificar" in PARCEL_STRIP_TEXT
    assert "Indicio automático a verificar" in NOTICE
    layer, parcels = _mixed_layer()
    out = tmp_path / "salida"
    _patch(monkeypatch, _use_case(layer, ParcelsPort(parcels), GeoJsonParcelStripWriter(out)))
    assert _run("--municipio", "28043") == 0
    captured = capsys.readouterr()
    file_text = (out / "28043.geojson").read_text(encoding="utf-8")
    [subparsers] = [
        a for a in main._build_parser()._actions if isinstance(a, argparse._SubParsersAction)
    ]
    [command_help] = [
        a.help or "" for a in subparsers._choices_actions if a.dest == "parcela-en-franja"
    ]
    assert "«parcela en la franja»" in command_help
    command_parser = subparsers.choices["parcela-en-franja"]
    option_help = [a.help or "" for a in command_parser._actions]
    texts = [PARCEL_STRIP_TEXT, NOTICE, captured.out, captured.err, file_text, command_help]
    texts.extend(option_help)
    for path in NEW_MODULES:
        texts.extend(_strings_and_comments(path))
    for text in texts:
        lowered = text.lower()
        for word in (*FORBIDDEN, "propietario"):
            assert word not in lowered, (word, text[:80])
    data = json.loads(file_text)
    assert {f["properties"]["senal"] for f in data["features"]} == {"parcela_en_franja"}
    assert data["properties"]["metodo"] == "parcela_en_franja@1"
    assert data["features"][0]["properties"]["texto"] == PARCEL_STRIP_TEXT


def test_el_caso_de_uso_no_escribe_un_municipio_sin_vias() -> None:
    sink = ParcelStripSink()
    port = ParcelsPort([])
    report = _use_case(layer_of(), port, sink).execute("28043")
    assert isinstance(report, MunicipalParcelStripReport)
    assert report.outcome == "sin_vias" and not sink.written and port.requests == []
