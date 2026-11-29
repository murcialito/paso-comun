"""Historia #241: señal de recinto SIGPAC agrícola dentro de la franja de la vía pecuaria.

Todo sintético y sin red: las vías pecuarias son las fixtures reales de #36 (IDEM) y el SIGPAC,
una rejilla inventada (`tests/fixtures/ocupacion/`), porque el SIGPAC real no puede ir al repo
público. El CA9 en local con datos reales (`data/raw`) está aparte, `fuera_de_ci`.
"""

import json
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.shapely_geometry import ShapelyEnclosureCover
from parcel_intel.adapters.strip_occupation_files import (
    GeoJsonStripOccupationWriter,
    parse_occupation_file,
)
from parcel_intel.application.detect_strip_occupation import DetectStripOccupationUseCase
from parcel_intel.cli import main
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.livestock_trail import livestock_trail_role
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    MunicipalLivestockTrailLayer,
)
from parcel_intel.domain.published_layers import (
    INDEXED_LAYER_IDS,
    PUBLISHABLE_LAYER_IDS,
    PUBLISHED_LAYERS,
)
from parcel_intel.domain.sigpac_enclosure import SigpacEnclosure
from parcel_intel.domain.strip_occupation import (
    NOTICE,
    OCCUPATION_TEXT,
    MunicipalOccupationReport,
)
from tests.fixtures.ocupacion.sigpac_sintetico import (
    ZIP_PATH,
    build_zip_sintetico,
    synthetic_records,
    to_enclosures,
)
from tests.fixtures.sigpac.generar_zip_sintetico import DECOY_FIELD, DECOY_VALUE
from tests.fixtures.sigpac.servidor import FakeIdem, refuse_network, resources
from tests.municipal_layer_fixtures import prepare_cache
from tests.strip_occupation_support import (
    FakeSigpac,
    OccupationSink,
    enclosure,
    part,
    sigpac_of,
    square,
)
from tests.width_signal_support import Layers, layer_of, piece

pytestmark = pytest.mark.acceptance

TODAY_CACHE = date(2026, 11, 29)
BUILD = main.build_strip_occupation_use_case  # el original, antes de cualquier monkeypatch
STRIP = square(0, 0, 1000, 10)  # la franja de `piece()`
FORBIDDEN_WORDS = ("ilegal", "invasión", "invasion", "usurpación", "usurpacion")

# Oráculo de CA8: valores LITERALES de `tests/fixtures/ocupacion/oraculo_shapely.py` (S = 700 m),
# copiados también en el ADR 0071. Este test no ejecuta el oráculo.
# pieza: (área m², agrícola, no agrícola, sin clasificar, sin recinto, resultado, confianza)
ORACLE: dict[str, tuple[float, float, float, float, float, str, str | None]] = {
    "2801301": (2568.7612, 1.000000, 0.000000, 0.000000, 0.000000, "indicio", "alta"),
    "2801308": (8020.9604, 0.727221, 0.272779, 0.000000, 0.000000, "indicio", "media"),
    "2801309": (2712.4259, 0.587274, 0.412726, 0.000000, 0.000000, "indicio", "baja"),
    "2804301": (122147.9747, 0.609103, 0.149451, 0.184086, 0.057360, "indicio", "baja"),
    "2804302": (387976.7260, 0.594088, 0.262758, 0.057855, 0.085299, "indicio", "baja"),
    "2804303": (212401.1188, 0.412867, 0.398546, 0.080521, 0.108065, "sin_indicio", None),
    "2804304": (365059.2146, 0.349178, 0.398049, 0.000000, 0.252772, "sin_indicio", None),
    "2804305": (136292.1299, 0.533553, 0.452441, 0.014006, 0.000000, "indicio", "baja"),
    "2804306": (178746.8531, 0.720761, 0.000000, 0.000000, 0.279239, "indicio", "media"),
    "2804307": (171197.6820, 0.432970, 0.511480, 0.000000, 0.055550, "sin_indicio", None),
    "2804308": (21817.3348, 0.000000, 0.000000, 0.927878, 0.072122, "sin_indicio", None),
    "2804309": (58969.9060, 0.821574, 0.178426, 0.000000, 0.000000, "indicio", "alta"),
    "2804310": (294094.5262, 0.341320, 0.464334, 0.194345, 0.000000, "sin_indicio", None),
}
ORACLE_NOT_EVALUABLE = {"2817001": 0.7282}


def _use_case(
    layer: MunicipalLivestockTrailLayer,
    sigpac: FakeSigpac,
    sink: Any = None,
) -> DetectStripOccupationUseCase:
    return DetectStripOccupationUseCase(
        Layers(layer), sigpac, ShapelyEnclosureCover(), sink or OccupationSink()
    )


def _evaluate(
    *enclosures: SigpacEnclosure, piece_: ClippedLivestockTrail | None = None
) -> MunicipalOccupationReport:
    layer = layer_of(piece_ or piece())
    return _use_case(layer, FakeSigpac(sigpac_of(*enclosures))).execute("28043")


def _fractions_sum(report: MunicipalOccupationReport) -> float:
    [result] = report.pieces
    a = result.assessment
    assert a.agricultural_fraction is not None and a.non_agricultural_fraction is not None
    assert a.unclassified_fraction is not None and a.uncovered_fraction is not None
    return (
        a.agricultural_fraction
        + a.non_agricultural_fraction
        + a.unclassified_fraction
        + a.uncovered_fraction
    )


def test_ca1_indicio_con_fraccion_usos_confianza_y_evidencia(tmp_path: Path) -> None:
    """CA1. Dado un tramo de vía pecuaria (polígono de franja) y recintos de uso agrícola cuya
    superficie cubre una fracción de la franja igual o superior al umbral, cuando se evalúa,
    entonces el tramo tiene un indicio `ocupacion_franja_sigpac` con la fracción cubierta, los
    códigos de uso implicados con su peso, una confianza (`alta`/`media`/`baja`) y la evidencia
    necesaria para reproducirlo (identificador del tramo de #36, versión y procedencia de la
    capa SIGPAC), sin identificador de recinto SIGPAC ni referencia catastral."""
    sink = GeoJsonStripOccupationWriter(tmp_path)
    layer = layer_of(piece())
    enclosures = (
        enclosure(7001, "TA", square(0, -5, 500, 20)),
        enclosure(7002, "OV", square(500, -5, 700, 20)),
        enclosure(7003, "PR", square(700, -5, 1000, 20)),
    )
    report = _use_case(layer, FakeSigpac(sigpac_of(*enclosures)), sink).execute("28043")
    [result] = report.pieces
    a = result.assessment
    assert a.outcome == "indicio"
    assert a.agricultural_fraction == pytest.approx(0.7, abs=1e-9)
    assert [(u.use_code, round(u.fraction, 9)) for u in a.agricultural_uses] == [
        ("TA", 0.5),
        ("OV", 0.2),
    ]
    assert a.confidence == "media"
    assert result.piece_id == "VP-1"
    assert report.sigpac is not None and report.sigpac.source_sha256 == "a" * 64

    data = json.loads((tmp_path / "28043.geojson").read_text(encoding="utf-8"))
    [feature] = data["features"]
    props = feature["properties"]
    assert feature["id"] == "VP-1" and props["codigo_via"] == "VP-1"
    assert props["senal"] == "ocupacion_franja_sigpac"
    assert props["fraccion_agricola"] == 0.7
    assert props["usos"] == [{"codigo": "TA", "fraccion": 0.5}, {"codigo": "OV", "fraccion": 0.2}]
    assert props["confianza"] == "media"
    sigpac = data["properties"]["procedencia_sigpac"]
    assert sigpac["version"] == "2025-12-15T15:00:00Z" and sigpac["sha256"] == "a" * 64
    assert {"fuente", "url", "fecha_descarga", "licencia"} <= set(sigpac)
    text = json.dumps(data)
    for number in ("7001", "7002", "7003"):
        assert number not in text
    assert "record" not in text and "referencia" not in text.lower()


def test_ca2_sin_indicio_con_usos_no_agricolas_o_fraccion_bajo_el_umbral() -> None:
    """CA2. Dado un tramo cubierto solo por recintos de pastos, forestal, viales (`CA`) u otros
    no agrícolas, o con una fracción agrícola inferior al umbral, cuando se evalúa, entonces no
    hay indicio."""
    for use in ("PR", "PS", "PA", "FO", "CA", "IM", "ED", "ZU", "AG"):
        [result] = _evaluate(enclosure(1, use, square(-10, -10, 1010, 20))).pieces
        assert result.assessment.outcome == "sin_indicio", use
        assert result.assessment.confidence is None
        assert result.assessment.non_agricultural_fraction == pytest.approx(1.0)
    below = _evaluate(
        enclosure(1, "TA", square(0, -5, 499, 20)), enclosure(2, "PR", square(499, -5, 1000, 20))
    )
    [result] = below.pieces
    assert result.assessment.outcome == "sin_indicio"
    assert result.assessment.agricultural_fraction == pytest.approx(0.499)
    exact = _evaluate(enclosure(1, "TA", square(0, -5, 500, 20)))
    assert exact.pieces[0].assessment.outcome == "indicio"  # «igual o superior al umbral»


def test_ca3_franja_entera_sin_doble_cuenta_con_huecos_islas_y_multipoligonos() -> None:
    """CA3. Dado un tramo cuya franja cae solo en parte dentro del municipio con datos SIGPAC, o
    con recintos solapados, huecos o multipolígonos (franja y recintos de varias partes y con
    huecos), cuando se evalúa, entonces la fracción se calcula sobre la franja entera, no cuenta
    dos veces un área solapada y no supera 1."""
    # Franja de dos partes: [0,1000]x[0,10] y [2000,2500]x[0,10] (15 000 m²).
    two_rings = ClippedLivestockTrail(
        source=piece().source,
        geometry=Geometry(rings=(STRIP, square(2000, 0, 2500, 10)), srid=25830),
        area_m2=15000.0,
        share_of_source=1.0,
    )
    report = _evaluate(
        # recinto multiparte TA sobre [0,300] y [2000,2500]: 3000 + 5000 m²
        enclosure(1, "TA", square(0, -5, 300, 20), square(2000, -5, 2500, 20)),
        # duplicado TA solapado con el primero: no suma
        enclosure(2, "TA", square(0, -5, 300, 20)),
        # recinto OV con hueco [400,600] y una isla PR que lo llena
        enclosure(3, "OV", part(square(300, -5, 700, 20), square(400, -2, 600, 15, False))),
        enclosure(4, "PR", square(400, -2, 600, 15)),
        # lo demás ([700,1000], 3000 m²) queda sin recinto: parte fuera del SIGPAC del término
        piece_=two_rings,
    )
    [result] = report.pieces
    a = result.assessment
    # agrícola = TA 8000 + OV (400 - 200) * 10 = 2000 → 10 000 / 15 000
    assert a.agricultural_fraction == pytest.approx(10000 / 15000, abs=1e-9)
    assert a.non_agricultural_fraction == pytest.approx(2000 / 15000, abs=1e-9)
    assert a.uncovered_fraction == pytest.approx(3000 / 15000, abs=1e-9)
    assert a.agricultural_fraction is not None and a.agricultural_fraction <= 1.0
    assert _fractions_sum(report) == pytest.approx(1.0, abs=1e-9)

    # Muchos recintos TA superpuestos sobre la franja entera: la fracción no pasa de 1.
    stacked = _evaluate(*(enclosure(n, "TA", square(-50, -50, 1050, 60)) for n in range(1, 6)))
    assert stacked.pieces[0].assessment.agricultural_fraction == pytest.approx(1.0, abs=1e-12)
    assert _fractions_sum(stacked) == pytest.approx(1.0, abs=1e-9)


def _seed_cache(cache: Path, zip_bytes: bytes | None = None) -> None:
    """Caché cruda con las vías pecuarias e IGN de #36 y, si se da, el SIGPAC sintético."""
    prepare_cache(cache, TODAY_CACHE)
    if zip_bytes is not None:
        batch = main.build_municipal_sigpac_layers(
            cache,
            False,
            ["28043"],
            http_get=FakeIdem(resources(zip_bytes)),
            today=lambda: TODAY_CACHE,
            sleep=lambda _: None,
        )
        assert not batch.failures


def _run(*argv: str) -> int:
    parser = main._build_parser()
    return int(main._ocupacion_franja(parser.parse_args(["ocupacion-franja", *argv])))


def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def build(*args: Any, **kwargs: Any) -> DetectStripOccupationUseCase:
        kwargs.update(
            ign_http_get=refuse_network,
            idem_http_get=refuse_network,
            sigpac_http_get=refuse_network,
            sleep=lambda _: None,
        )
        return BUILD(*args, **kwargs)

    monkeypatch.setattr(main, "build_strip_occupation_use_case", build)


def test_ca4_sin_sigpac_en_cache_queda_sin_datos_y_no_escribe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado un municipio sin capa SIGPAC en caché, cuando se ejecuta la señal, entonces el
    resultado del municipio queda `sin_datos` con su motivo, el comando sale con 1 solo si se
    pidió ese municipio explícitamente y no se escribe fichero parcial; no lanza excepción no
    controlada."""
    cache, out = tmp_path / "raw", tmp_path / "salida"
    _seed_cache(cache)  # vías y límites, sin SIGPAC
    _no_network(monkeypatch)
    common = ("--sin-red", "--cache", str(cache), "--salida", str(out))

    assert _run("--municipio", "28043", *common) == 1
    captured = capsys.readouterr()
    assert "28043: sin datos SIGPAC: " in captured.out
    assert "falta en la caché el feed de servicio" in captured.out
    assert "Traceback" not in captured.err and "FALLO" not in captured.err
    assert not out.exists()

    # Un fichero anterior no se toca ni se borra.
    out.mkdir()
    (out / "28043.geojson").write_text("anterior", encoding="utf-8")
    assert _run("--municipio", "28043", *common) == 1
    assert (out / "28043.geojson").read_text(encoding="utf-8") == "anterior"
    capsys.readouterr()

    # Por el ámbito (capas sintéticas para los 7: las fixtures de IDEM de 28013 y 28052 traen un
    # DS_TIPO que la tabla cerrada de #36 aún no tiene y fallan antes de llegar a SIGPAC).
    sink = OccupationSink()
    use_case = _use_case(layer_of(piece()), FakeSigpac(None), sink)
    monkeypatch.setattr(main, "build_strip_occupation_use_case", lambda *a, **k: use_case)
    assert _run("--ambito", *common) == 0  # llega solo por el ámbito: no es fallo
    captured = capsys.readouterr()
    assert captured.out.count(": sin datos SIGPAC: ") == 7
    assert _run("--ambito", "--municipio", "28043", *common) == 1  # pedido explícitamente
    assert not sink.written
    assert (out / "28043.geojson").read_text(encoding="utf-8") == "anterior"


def test_ca5_fichero_interno_por_cli_reproducible_byte_a_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un municipio con datos, cuando se ejecuta `ocupacion-franja --municipio 28043
    --sin-red`, entonces escribe `data/derived/ocupacion/interno/28043.geojson` (EPSG:25830) con
    una feature por tramo con indicio, procedencia (fuente, URL, fecha, licencia) y marca
    `redistribucion: no`, y repetirlo da el mismo fichero byte a byte."""
    cache = tmp_path / "raw"
    _seed_cache(cache, ZIP_PATH.read_bytes())
    monkeypatch.chdir(tmp_path)
    _no_network(monkeypatch)
    assert _run("--municipio", "28043", "--sin-red", "--cache", str(cache)) == 0
    out = capsys.readouterr().out
    assert (
        "28043: 14 piezas (indicio=8, sin_indicio=5, no_evaluable=1; alta=2, media=2, baja=4)"
        in out
    )
    assert "histograma: [0,0.1)=1 " in out
    path = tmp_path / "data/derived/ocupacion/interno/28043.geojson"
    first = path.read_bytes()
    data = json.loads(first)
    assert data["crs"]["properties"]["name"].endswith("25830")
    indicios = {k for k, v in ORACLE.items() if v[5] == "indicio"}
    assert {f["id"] for f in data["features"]} == indicios
    for feature in data["features"]:
        expected = ORACLE[feature["id"]]
        props = feature["properties"]
        assert abs(props["fraccion_agricola"] - expected[1]) < 1e-4
        assert props["confianza"] == expected[6]
    props = data["properties"]
    assert props["redistribucion"] == "solo_uso_interno"
    for entry in (*props["procedencia_vias"], props["procedencia_sigpac"]):
        assert {"fuente", "url", "fecha_descarga", "licencia"} <= set(entry)
        assert entry["licencia"]
    assert props["procedencia_sigpac"]["redistribucion"] == "solo_uso_interno"
    assert props["resumen"]["piezas"] == 14 and props["resumen"]["no_evaluable"] == 1
    parse_occupation_file(first.decode("utf-8"))

    assert _run("--municipio", "28043", "--sin-red", "--cache", str(cache)) == 0
    assert path.read_bytes() == first


def test_ca6_lista_blanca_sin_titularidad_y_nada_publicable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado cualquier fichero que la señal escribe, entonces no contiene ningún campo de
    titularidad ni de declarante ni referencias catastrales, solo las propiedades de una lista
    blanca, y ningún fichero se escribe en `site/` ni lo acepta `publicar-*`."""
    cache = tmp_path / "raw"
    _seed_cache(cache, ZIP_PATH.read_bytes())
    work = tmp_path / "trabajo"
    work.mkdir()
    monkeypatch.chdir(work)
    _no_network(monkeypatch)
    assert _run("--municipio", "28043", "--sin-red", "--cache", str(cache)) == 0
    captured = capsys.readouterr()
    written = sorted(p.relative_to(work) for p in work.rglob("*") if p.is_file())
    assert written == [Path("data/derived/ocupacion/interno/28043.geojson")]
    text = written[0].read_text(encoding="utf-8")
    for leaked in (DECOY_FIELD, DECOY_VALUE, "DN_PK", "POLIGONO", "PARCELA", "record_number"):
        assert leaked not in text and leaked not in captured.out + captured.err
    lowered = text.lower()
    for word in ("titular", "declarante", "propietari", "referencia", "catastr"):
        assert word not in lowered
    parse_occupation_file(text)  # extra="forbid": una propiedad fuera de la lista blanca falla
    assert not (work / "site").exists()

    assert "ocupacion" not in PUBLISHED_LAYERS
    assert "ocupacion" not in INDEXED_LAYER_IDS
    assert "ocupacion" not in PUBLISHABLE_LAYER_IDS
    with pytest.raises(SystemExit):
        main._build_parser().parse_args(
            ["publicar-capas", "--municipio", "28043", "--capa", "ocupacion"]
        )


def test_ca7_texto_de_indicio_a_verificar_sin_palabras_vetadas(tmp_path: Path) -> None:
    """CA7. Dado el texto de la señal, cuando se redacta, entonces es siempre «indicio a
    verificar» (p. ej. «una parte de la franja de la vía pecuaria coincide con un recinto de uso
    agrícola en SIGPAC; el uso de SIGPAC es orientativo»), sin las palabras «ilegal»,
    «invasión», «usurpación» ni nombre de propietario."""
    assert "indicio a verificar" in OCCUPATION_TEXT
    assert "orientativo" in OCCUPATION_TEXT and "SIGPAC" in OCCUPATION_TEXT
    assert "Indicio automático a verificar" in NOTICE
    sink = GeoJsonStripOccupationWriter(tmp_path)
    layer = layer_of(piece())
    _use_case(layer, FakeSigpac(sigpac_of(enclosure(1, "TA", STRIP))), sink).execute("28043")
    data = json.loads((tmp_path / "28043.geojson").read_text(encoding="utf-8"))
    [feature] = data["features"]
    assert feature["properties"]["texto"] == OCCUPATION_TEXT
    for text in (OCCUPATION_TEXT, NOTICE, json.dumps(data, ensure_ascii=False)):
        lowered = text.lower()
        for word in (*FORBIDDEN_WORDS, "propietario", "titular"):
            assert word not in lowered


def _colmenar_report() -> MunicipalOccupationReport:
    with tempfile.TemporaryDirectory() as directory:
        layers = prepare_cache(Path(directory), TODAY_CACHE)
    [layer] = [lay for lay in layers if lay.municipality.ine_code == "28043"]
    pieces = [
        p.geometry
        for p in layer.trails
        if livestock_trail_role(p.source.trail_type, p.source.trail_code) == "via"
    ]
    enclosures = to_enclosures(synthetic_records(pieces))
    return _use_case(layer, FakeSigpac(sigpac_of(*enclosures))).execute("28043")


def test_ca8_colmenar_coincide_con_el_oraculo_shapely() -> None:
    """CA8. Dados los 15 tramos de Colmenar de Oreja de la fixture de #36 y un SIGPAC sintético
    o recortado en `tests/fixtures/`, cuando se evalúan, entonces el número de tramos con
    indicio y su fracción coinciden con los valores calculados de antemano en el ADR con
    `shapely` de control (lección de las historias 0017 y 0018)."""
    report = _colmenar_report()
    # El diseño hablaba de 15 tramos; la fixture de #36 da 14 piezas `via` en 28043 (ADR 0071).
    assert len(report.pieces) == len(ORACLE) + len(ORACLE_NOT_EVALUABLE) == 14
    for result in report.pieces:
        a = result.assessment
        if result.piece_id in ORACLE_NOT_EVALUABLE:
            assert a.outcome == "no_evaluable"
            continue
        area, agri, non_agri, unclassified, uncovered, outcome, band = ORACLE[result.piece_id]
        assert a.outcome == outcome, result.piece_id
        assert a.confidence == band, result.piece_id
        for got, want in (
            (a.agricultural_fraction, agri),
            (a.non_agricultural_fraction, non_agri),
            (a.unclassified_fraction, unclassified),
            (a.uncovered_fraction, uncovered),
        ):
            assert got is not None and abs(got - want) < 1e-6, result.piece_id
        assert area > 500
    assert report.count("indicio") == 8
    assert (report.count_confidence("alta"), report.count_confidence("media")) == (2, 2)
    assert report.count_confidence("baja") == 4


def test_ca8_el_zip_versionado_se_regenera_byte_a_byte() -> None:
    """CA8 (fixture). El ZIP sintético versionado es el que da la función de la fixture."""
    assert build_zip_sintetico() == ZIP_PATH.read_bytes()


@pytest.mark.integration
def test_ca9_con_sigpac_y_vias_ya_cacheados_no_hace_red_y_reproduce_el_ca5(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9. [integración] Dado 28043 con SIGPAC (#239) y vías pecuarias (#36) ya cacheados,
    cuando se ejecuta la señal sin `--sin-red`, entonces no hace red y reproduce el CA5."""
    cache = tmp_path / "raw"
    _seed_cache(cache, ZIP_PATH.read_bytes())
    before = {p: p.read_bytes() for p in cache.rglob("*") if p.is_file()}
    _no_network(monkeypatch)  # cualquier llamada a red falla el test
    offline, online = tmp_path / "con_sin_red", tmp_path / "sin_sin_red"
    assert (
        _run("--municipio", "28043", "--sin-red", "--cache", str(cache), "--salida", str(offline))
        == 0
    )
    assert _run("--municipio", "28043", "--cache", str(cache), "--salida", str(online)) == 0
    capsys.readouterr()
    assert (online / "28043.geojson").read_bytes() == (offline / "28043.geojson").read_bytes()
    assert {p: p.read_bytes() for p in cache.rglob("*") if p.is_file()} == before


@pytest.mark.integration
@pytest.mark.fuera_de_ci  # depende de data/raw local con el SIGPAC real (no va al repo)
def test_ca9_colmenar_real_desde_la_cache_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9 en local con los datos reales: misma comprobación que el anterior sobre `data/raw`
    (sin red, dos ejecuciones idénticas, el fichero valida el esquema)."""
    cache = Path("data/raw").resolve()
    if not cache.is_dir() or not any(cache.rglob("*.json")):
        pytest.skip("falta el SIGPAC de 28043 en data/raw (ejecuta `sigpac-municipios`)")
    _no_network(monkeypatch)
    first, second = tmp_path / "a", tmp_path / "b"
    assert _run("--municipio", "28043", "--cache", str(cache), "--salida", str(first)) == 0
    assert (
        _run("--municipio", "28043", "--sin-red", "--cache", str(cache), "--salida", str(second))
        == 0
    )
    print(capsys.readouterr().out)
    text = (first / "28043.geojson").read_text(encoding="utf-8")
    assert text == (second / "28043.geojson").read_text(encoding="utf-8")
    parse_occupation_file(text)


def test_ca10_astilla_no_evaluable_aunque_la_cubra_un_recinto_ta(tmp_path: Path) -> None:
    """CA10 (añadido por el arquitecto). Dada una pieza de franja con área menor que el área
    mínima evaluable (astilla del recorte con el término), aunque la cubra entera un recinto
    `TA`, cuando se evalúa, entonces el resultado es `no_evaluable` con su motivo, nunca
    indicio, y cuenta en el resumen."""
    sliver = piece(code="VP-2", length_m=40.0)  # 40 x 10 = 400 m² < 500 m²
    sink = GeoJsonStripOccupationWriter(tmp_path)
    layer = layer_of(piece(), sliver)
    covering = enclosure(1, "TA", square(-10, -10, 1010, 20))
    report = _use_case(layer, FakeSigpac(sigpac_of(covering)), sink).execute("28043")
    by_id = {r.piece_id: r.assessment for r in report.pieces}
    assert by_id["VP-2"].outcome == "no_evaluable"
    assert by_id["VP-2"].reason and "área mínima" in by_id["VP-2"].reason
    assert by_id["VP-2"].agricultural_fraction is None
    assert by_id["VP-1"].outcome == "indicio"
    data = json.loads((tmp_path / "28043.geojson").read_text(encoding="utf-8"))
    assert [f["id"] for f in data["features"]] == ["VP-1"]
    summary = data["properties"]["resumen"]
    assert summary["no_evaluable"] == 1 and summary["piezas"] == 2
    assert sum(summary["histograma"]) == 1  # la astilla no entra en el histograma


def test_ca11_usos_vacios_o_desconocidos_van_a_sin_clasificar_y_todo_suma_1() -> None:
    """CA11 (añadido por el arquitecto). Dado un recinto con uso vacío o fuera de la tabla de
    #216 (p. ej. `FF`, visto en Valdelaguna según ADR 0069), cuando cubre parte de la franja,
    entonces esa superficie nunca cuenta como agrícola: va a `fraccion_sin_clasificar`, y la
    suma `fraccion_agricola + fraccion_no_agricola + fraccion_sin_clasificar +
    fraccion_sin_recinto` es 1 (± 1e-9)."""
    report = _evaluate(
        enclosure(1, "FF", square(0, -5, 600, 20)),
        enclosure(2, "", square(600, -5, 900, 20)),
        enclosure(3, "TA", square(900, -5, 950, 20)),
    )
    [result] = report.pieces
    a = result.assessment
    assert a.outcome == "sin_indicio"
    assert a.unclassified_fraction == pytest.approx(0.9, abs=1e-9)
    assert a.agricultural_fraction == pytest.approx(0.05, abs=1e-9)
    assert [u.use_code for u in a.agricultural_uses] == ["TA"]
    assert abs(_fractions_sum(report) - 1.0) <= 1e-9
    for record in _colmenar_report().pieces:
        if record.assessment.outcome != "no_evaluable":
            assert abs(_fractions_sum_of(record.assessment) - 1.0) <= 1e-9


def _fractions_sum_of(a: Any) -> float:
    return float(
        a.agricultural_fraction
        + a.non_agricultural_fraction
        + a.unclassified_fraction
        + a.uncovered_fraction
    )
