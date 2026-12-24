"""Historia #954: señal interna de NDVI de Sentinel-2 por tramo de indicio (hija B de #949,
ADR 0165). Todo sintético y sin red: caché de escenas y de Catastro con dobles; la huella usa el
adapter real de shapely."""

import ast
import json
import re
from pathlib import Path

import pytest

from parcel_intel.adapters.indicio_stretch_files.json_writer import JsonIndicioStretchWriter
from parcel_intel.adapters.sentinel_ndvi_files import (
    JsonSentinelNdviSignalReader,
    JsonSentinelNdviSignalWriter,
)
from parcel_intel.adapters.shapely_geometry.stretch_footprint import ShapelyStretchFootprint
from parcel_intel.application.sentinel_ndvi_signal import ComputeSentinelNdviSignalUseCase
from parcel_intel.cli import main as cli
from parcel_intel.domain.discrepancy_criterion import CRITERION
from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport
from parcel_intel.domain.sentinel_ndvi_signal import (
    SENTINEL_NDVI_METHOD,
    SENTINEL_NDVI_SIGNAL_ACTIVE,
    Campaign,
    NdviSceneRef,
    StretchFootprint,
    pixels_in_bbox,
    scene_reading,
)
from parcel_intel.ports.sentinel_ndvi import SentinelNdviUnavailableError
from tests.cut_signal_support import parcel, rect
from tests.sentinel_ndvi_support import (
    CAMPAIGN,
    INE,
    NEIGHBOUR_CURVE,
    OTHER_ROUTE,
    OTHER_TRAIL_CODE,
    ROAD,
    ROUTE,
    STRETCH_A,
    STRETCH_B,
    TRAIL_CODE,
    FakeScenes,
    Layers,
    Parcels,
    StretchFile,
    campaign_index,
    indicio,
    ordinary_parcel,
    scene_ref,
    stretch,
    strip_layer,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).parents[2]
SRC = ROOT / "src" / "parcel_intel"


def _run(
    tmp_path: Path,
    stretches: StretchFile,
    layers: Layers,
    parcels: Parcels,
    scenes: FakeScenes,
) -> Path:
    use_case = ComputeSentinelNdviSignalUseCase(
        stretches=stretches,
        layers=layers,
        parcels_for=lambda _code: parcels,
        scenes=scenes,
        footprints=ShapelyStretchFootprint(),
        sink=JsonSentinelNdviSignalWriter(tmp_path),
        tile_side_m=5000.0,
    )
    use_case.execute(INE, CAMPAIGN)
    return tmp_path / f"{INE}.json"


def _default_world() -> tuple[StretchFile, Layers, Parcels]:
    return (
        StretchFile(indicio("i-1", ROUTE, stretch(STRETCH_A))),
        Layers(strip_layer(TRAIL_CODE)),
        Parcels([ordinary_parcel()]),
    )


def test_ca1_fichero_interno_por_tramo_con_la_serie_por_escena(tmp_path: Path) -> None:
    """CA1. Dado un tramo de indicio sobre una vía pecuaria con una franja de ≥ 14,2 m de
    anchura media y una caché grabada de escenas, cuando se calcula la señal de un municipio y
    una campaña (por defecto la campaña agrícola 2026: del 2025-10-01 al 2026-09-30), entonces el
    fichero interno `data/derived/sentinel_ndvi/interno/<ine>.json` (`sentinel_ndvi@1`) trae por
    tramo: `tramo`, `indicios`, `via`, estado, motivo, anchura media, nº de píxeles puros de la
    franja y de las colindantes, nº de parcelas colindantes, y la serie por escena válida con
    `scene_id`, fecha, mediana NDVI de la franja, de las colindantes, nº de píxeles válidos de
    cada grupo y la diferencia. Sin geometría, sin referencias catastrales ni nombres."""
    stretches, layers, parcels = _default_world()
    path = _run(tmp_path, stretches, layers, parcels, FakeScenes(campaign_index()))
    text = path.read_text(encoding="utf-8")
    document = json.loads(text)
    assert document["formato"] == document["metodo"] == SENTINEL_NDVI_METHOD == "sentinel_ndvi@1"
    assert (document["campana"], document["municipio"]) == (2026, INE)
    assert (Campaign(2026).start.isoformat(), Campaign(2026).end.isoformat()) == (
        "2025-10-01",
        "2026-09-30",
    )
    assert document["umbrales"]["umbral_validado"] is False
    [item] = document["tramos"]
    assert list(item) == [
        "tramo", "indicios", "via", "estado", "motivo", "anchura_media_m", "pixeles_franja",
        "pixeles_colindantes", "parcelas_colindantes", "amplitud", "mediana_abs_diferencia",
        "correlacion", "serie",
    ]  # fmt: skip
    assert (item["tramo"], item["indicios"], item["via"]) == (STRETCH_A, ["i-1"], ROUTE)
    assert (item["estado"], item["motivo"]) == ("firma_como_colindantes", None)
    assert item["anchura_media_m"] == 20.0
    assert (item["pixeles_franja"], item["pixeles_colindantes"], item["parcelas_colindantes"]) == (
        100, 450, 1
    )  # fmt: skip
    assert item["amplitud"] == 0.495 and len(item["serie"]) == 12
    first = item["serie"][0]
    assert list(first) == [
        "scene_id", "fecha", "mediana_franja", "mediana_colindantes", "validos_franja",
        "validos_colindantes", "diferencia",
    ]  # fmt: skip
    assert first == {
        "scene_id": "S2_SINTETICA_00",
        "fecha": scene_ref(0).scene_date.isoformat(),
        "mediana_franja": 0.22,
        "mediana_colindantes": 0.2,
        "validos_franja": 100,
        "validos_colindantes": 450,
        "diferencia": 0.02,
    }
    assert "coordinates" not in text and "geometry" not in text and "28043A" not in text
    assert JsonSentinelNdviSignalReader(tmp_path).get_report(INE) is not None


def test_ca2_pixel_puro_mezclado_y_colindantes() -> None:
    """CA2. Dado un píxel cuyo cuadrado de 10 m no cae entero en el polígono de la franja
    (mezclado), cuando se agrega, entonces no cuenta en la franja ni en las colindantes. Las
    colindantes son píxeles puros de las parcelas rústicas que no son camino y que tocan la
    franja (a ≤ 1 m), dentro de una banda de 110 m y fuera de la franja de cualquier vía
    pecuaria del municipio ampliada 10 m. Sin parcelas colindantes, `sin_parcelas_colindantes`;
    con una tesela de Catastro sin datos, `sin_catastro`."""
    from parcel_intel.domain.geometry import Geometry
    from parcel_intel.ports.errors import CadastralServiceError

    footprint = ShapelyStretchFootprint()
    notched = Geometry(
        rings=(
            (
                (0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (12.0, 20.0), (12.0, 13.0), (5.0, 20.0),
                (0.0, 20.0), (0.0, 0.0),
            ),
        ),
        srid=25830,
    )  # fmt: skip
    result = footprint.footprint(((0.0, 10.0), (40.0, 10.0)), [notched], [notched], [])
    assert (0, 1) not in result.strip_pixels  # tres esquinas dentro y una fuera: mezclado
    assert (0, 0) in result.strip_pixels  # centro a 5 m del borde (< 7,07 m), cuadrado entero
    second_via = rect(0, -60, 500, -40)
    strip = rect(0, 0, 500, 20)
    result = footprint.footprint(
        ((0.0, 10.0), (500.0, 10.0)), [strip], [strip, second_via], [rect(0, -100, 500, 0)]
    )
    assert result.neighbour_pixels == {(i, j) for i in range(50) for j in (*range(-10, -7), -3, -2)}

    stretches, layers, _ = _default_world()
    from tests.sentinel_ndvi_support import Sink

    def readings(parcels: Parcels) -> list[tuple[str, str | None]]:
        sink = Sink()
        ComputeSentinelNdviSignalUseCase(
            stretches, layers, lambda _c: parcels, FakeScenes(campaign_index()),
            ShapelyStretchFootprint(), sink, 5000.0,
        ).execute(INE, CAMPAIGN)  # fmt: skip
        return [(r.status, r.reason) for r in sink.written[0].readings]

    assert readings(Parcels([parcel(ROAD, rect(0, -100, 500, 0))])) == [
        ("sin_datos", "sin_parcelas_colindantes")
    ]
    assert readings(Parcels([], fail=CadastralServiceError("caída"))) == [
        ("sin_datos", "sin_catastro")
    ]


def test_ca3_franja_estrecha_y_pocos_pixeles_en_orden_de_prioridad() -> None:
    """CA3. Dado un tramo cuya franja no da píxeles puros suficientes (8 en la franja y 8 en las
    colindantes, y anchura media ≥ 14,2 m), cuando se calcula, entonces sale `sin_datos` con
    motivo `franja_estrecha`, `pocos_pixeles_puros` o `pocos_pixeles_colindantes`, en ese orden
    de prioridad. Nunca `sin_contraste` ni `no_concluyente` por falta de datos."""
    from parcel_intel.domain.sentinel_ndvi_signal import assess_stretch

    def reason(footprint: StretchFootprint) -> tuple[str, str | None]:
        result = assess_stretch("t", ("i",), "vp-1", 100.0, footprint, ())
        return result.status, result.reason

    pixels = frozenset((i, j) for i in range(4) for j in range(2))  # 8
    few = frozenset(sorted(pixels)[:7])
    assert reason(StretchFootprint(1419.0, few, few, 0)) == ("sin_datos", "franja_estrecha")
    assert reason(StretchFootprint(1420.0, few, few, 0)) == ("sin_datos", "pocos_pixeles_puros")
    assert reason(StretchFootprint(1420.0, pixels, few, 1)) == (
        "sin_datos",
        "pocos_pixeles_colindantes",
    )


def test_ca4_la_escena_con_menos_del_50_por_ciento_valido_no_cuenta() -> None:
    """CA4 (parte de B). Una escena con menos del 50 % de los píxeles puros válidos en alguno de
    los dos grupos no cuenta para ese tramo."""
    strip = frozenset((i, 0) for i in range(10))
    neighbour = frozenset((i, -3) for i in range(10))
    footprint = StretchFootprint(2000.0, strip, neighbour, 1)
    scene: NdviSceneRef = scene_ref(0)
    full = {p: 0.5 for p in strip | neighbour}
    assert scene_reading(scene, full, footprint) is not None
    half = {p: 0.5 for p in sorted(strip)[:5]} | {p: 0.5 for p in neighbour}
    assert scene_reading(scene, half, footprint) is not None  # exactamente el 50 %
    less = {p: 0.5 for p in sorted(strip)[:4]} | {p: 0.5 for p in neighbour}
    assert scene_reading(scene, less, footprint) is None
    assert pixels_in_bbox(strip, (0.0, 0.0, 100.0, 10.0)) == strip


def test_ca5_cuatro_estados_y_bordes_de_la_serie() -> None:
    """CA5. Dada una serie con al menos 6 escenas válidas y una amplitud estacional de las
    colindantes (p90 − p10) ≥ 0,25, cuando el NDVI de la franja acompaña al de las colindantes
    (mediana de |diferencia| ≤ 0,10 y correlación ≥ 0,7), entonces `firma_como_colindantes`; si
    no, `firma_distinta` (también si la correlación no está definida); si las colindantes no
    tienen amplitud suficiente, `no_concluyente`; con menos de 6 escenas, `sin_datos`
    (`pocas_escenas`)."""
    from datetime import date

    from parcel_intel.domain.sentinel_ndvi_signal import SceneReading, assess_stretch

    footprint = StretchFootprint(
        2000.0, frozenset((i, 0) for i in range(10)), frozenset((i, -3) for i in range(10)), 1
    )

    def run(neighbour: list[float], strip: list[float]) -> tuple[str, str | None]:
        series = [
            SceneReading(f"s{k}", date(2026, 1, 1 + k), s, n, 10, 10)
            for k, (n, s) in enumerate(zip(neighbour, strip, strict=True))
        ]
        result = assess_stretch("t", ("i",), "vp-1", 100.0, footprint, series)
        return result.status, result.reason

    curve = [0.0, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.5, 1.0]  # p10 .25, p90 .5 (a mano)
    ordered = sorted(curve)
    assert run(ordered, ordered)[0] == "firma_como_colindantes"
    assert run(ordered, [0.3] * 11)[0] == "firma_distinta"  # la franja no varía: sin correlación
    assert run(ordered, [1.0 - n for n in ordered])[0] == "firma_distinta"
    assert run([0.4 + k / 100 for k in range(11)], ordered)[0] == "no_concluyente"
    assert run(ordered[:5], ordered[:5]) == ("sin_datos", "pocas_escenas")
    assert run(ordered[:6], ordered[:6])[0] != "sin_datos"


def test_ca6_sin_datos_con_motivo_y_sin_fichero_de_tramos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado un municipio sin fichero de tramos, sin capa de vías, sin búsqueda o escenas en
    la caché de Sentinel-2, o sin una tesela que cubra su ventana, cuando se calcula, entonces
    sus tramos salen `sin_datos` con su motivo (o, sin fichero de tramos, no se escribe nada y se
    informa «sin tramos») y el resto de municipios no se ve afectado."""
    stretches, layers, parcels = _default_world()
    for error, reason in (
        (SentinelNdviUnavailableError("sin_cache_sentinel"), "sin_cache_sentinel"),
        (SentinelNdviUnavailableError("sin_tesela"), "sin_tesela"),
    ):
        path = _run(tmp_path, stretches, layers, parcels, FakeScenes(error))
        [item] = json.loads(path.read_text(encoding="utf-8"))["tramos"]
        assert (item["estado"], item["motivo"], item["serie"]) == ("sin_datos", reason, [])

    # Cableado real, sin ninguna caché: los tramos de un municipio salen `sin_capa_vias`, el
    # otro (sin fichero de tramos) informa «sin tramos» y no escribe nada.
    tramos, out, cache = tmp_path / "tramos", tmp_path / "salida", tmp_path / "cache"
    entry = indicio("i-1", ROUTE, stretch(STRETCH_A))
    JsonIndicioStretchWriter(tramos).write(
        MunicipalIndicioStretchReport(
            INE, f"{CRITERION.identifier}@{CRITERION.version}", (entry,), (), ()
        )
    )
    argv = ["sentinel-ndvi-indicios", "--municipio", INE, "--municipio", "28099"]
    argv += ["--tramos", str(tramos), "--cache", str(cache), "--salida", str(out)]
    args = cli._build_parser().parse_args(argv)
    assert args.func(args) == 0
    [item] = json.loads((out / f"{INE}.json").read_text(encoding="utf-8"))["tramos"]
    assert (item["estado"], item["motivo"]) == ("sin_datos", "sin_capa_vias")
    assert not (out / "28099.json").exists()
    printed = capsys.readouterr().out
    assert "28099: sin tramos" in printed


def test_ca8_nada_publico_lee_la_senal() -> None:
    """CA8. Dado el fichero de la señal, cuando se ejecutan `publicar-*`, el kit, QField,
    `paquete-evidencia`, `armar-backoffice`, `dossier` o se construye `site/`, entonces ninguno
    lo lee ni lo menciona (test estático: lista cerrada de ficheros de `src/` y recorrido del AST
    de `cli/main.py`)."""
    terms = re.compile(
        r"sentinel_ndvi|SentinelNdvi|sentinel-ndvi|ndvi_signal|StretchFootprint|stretch_footprint"
        r"|NdviSceneRef|NdviCampaignIndex|MunicipalNdviReport|StretchNdviReading",
        re.IGNORECASE,
    )
    allowed = {
        "domain/sentinel_ndvi_signal.py",
        "ports/sentinel_ndvi.py",
        "application/sentinel_ndvi_signal.py",
        # #965: `resumen-tanda` (interno) solo cuenta escenas de la caché de Sentinel-2
        # por municipio y campaña; no lee el fichero de la señal ni publica nada.
        "application/summarize_batch.py",
        "adapters/shapely_geometry/stretch_footprint.py",
        "cli/main.py",
        "sources/REGISTRY.md",
    }
    allowed_prefixes = ("adapters/sentinel_ndvi_files/", "adapters/sentinel2/")
    offenders = []
    for path in sorted(SRC.rglob("*")):
        if path.suffix not in {".py", ".md", ".json", ".yml"} or not path.is_file():
            continue
        relative = path.relative_to(SRC).as_posix()
        if relative in allowed or relative.startswith(allowed_prefixes):
            continue
        if terms.search(path.read_text(encoding="utf-8")):
            offenders.append(relative)
    assert offenders == []

    own = {
        "build_sentinel_ndvi_download",
        "_sentinel_ndvi_municipios",
        "SENTINEL_NDVI_REFUSAL",
        "build_sentinel_ndvi_signal_use_case",
        "_sentinel_ndvi_indicios",
        "_OfflineLivestockLayers",
        "_build_parser",
        # #965: composición de `resumen-tanda` (interno).
        "build_summarize_batch_use_case",
        # #963: listas de nombres de subcomando (interno o publica/cura), sin lógica.
        "INTERNAL_COMMANDS",
        "PUBLISHING_COMMANDS",
    }
    source = (SRC / "cli" / "main.py").read_text(encoding="utf-8")
    leaking = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.Import | ast.ImportFrom):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue  # cadena suelta (docstring de la constante anterior)
        name = getattr(node, "name", None)
        if name is None and isinstance(node, ast.Assign):
            name = getattr(node.targets[0], "id", None)
        if name is None and isinstance(node, ast.AnnAssign):
            name = getattr(node.target, "id", None)
        if name in own:
            continue
        segment = ast.get_source_segment(source, node) or ""
        if terms.search(segment):
            leaking.append(f"{type(node).__name__}:{name or node.lineno}")
    assert leaking == []

    for folder in ("site", "curated", "infra", "scripts"):
        base = ROOT / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if "node_modules" in path.parts or ".wrangler" in path.parts:
                continue
            if path.is_file() and path.stat().st_size < 5_000_000:
                try:
                    content = path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                assert not terms.search(content), path
    assert SENTINEL_NDVI_SIGNAL_ACTIVE is False


def test_ca_b1_una_llamada_por_escena_con_la_union_de_los_tramos(tmp_path: Path) -> None:
    """CA-B1. Dado un municipio con varios tramos y varias escenas, cuando se calcula, entonces
    el caso de uso pide `scene_values` una vez por escena (con la unión de los píxeles de todos
    los tramos dentro de la ventana) y nunca más de una escena a la vez (test con un falso que
    cuenta llamadas)."""
    stretches = StretchFile(
        indicio("i-1", ROUTE, stretch(STRETCH_A)),
        indicio("i-2", OTHER_ROUTE, stretch(STRETCH_B, dx=2000.0)),
    )
    layers = Layers(strip_layer(TRAIL_CODE, OTHER_TRAIL_CODE))
    parcels = Parcels([ordinary_parcel(), ordinary_parcel("28043A99100002", dx=2000.0)])
    scenes = FakeScenes(campaign_index())
    _run(tmp_path, stretches, layers, parcels, scenes)
    assert scenes.campaign_calls == 1
    assert len(scenes.calls) == 12 and len({scene_id for scene_id, _ in scenes.calls}) == 12
    union = {(i, j) for i in range(50) for j in (*range(-10, -1), 0, 1)}
    union |= {(i + 200, j) for i, j in union}
    assert {pixels for _, pixels in scenes.calls} == {frozenset(union)}
    assert NEIGHBOUR_CURVE  # la serie por escena la fija el falso (ver el soporte)


def test_ca_b2_tramo_en_dos_indicios_una_sola_vez_y_sin_via_no_aparece(tmp_path: Path) -> None:
    """CA-B2. Dado un tramo que aparece en dos indicios, cuando se escribe el fichero, entonces
    sale una sola vez con los dos indicios ordenados; dado un indicio sin `via`, sus tramos no
    aparecen."""
    stretches = StretchFile(
        indicio("i-2", ROUTE, stretch(STRETCH_A)),
        indicio("i-1", ROUTE, stretch(STRETCH_A)),
        indicio("i-3", None, stretch(STRETCH_B, dx=2000.0)),
    )
    path = _run(
        tmp_path,
        stretches,
        Layers(strip_layer(TRAIL_CODE)),
        Parcels([ordinary_parcel()]),
        FakeScenes(campaign_index()),
    )
    [item] = json.loads(path.read_text(encoding="utf-8"))["tramos"]
    assert (item["tramo"], item["indicios"]) == (STRETCH_A, ["i-1", "i-2"])


def test_ca_b3_comando_documentado_y_consola_solo_con_recuentos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA-B3. `docs/comandos.md` documenta `sentinel-ndvi-indicios`; la consola solo da
    recuentos por estado y motivo."""
    doc = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "sentinel-ndvi-indicios" in doc

    stretches, layers, parcels = _default_world()

    def build(
        stretches_dir: Path, output_dir: Path, cache_dir: Path
    ) -> ComputeSentinelNdviSignalUseCase:
        return ComputeSentinelNdviSignalUseCase(
            stretches=stretches,
            layers=layers,
            parcels_for=lambda _code: parcels,
            scenes=FakeScenes(campaign_index(failed=1)),
            footprints=ShapelyStretchFootprint(),
            sink=JsonSentinelNdviSignalWriter(output_dir),
            tile_side_m=5000.0,
        )

    monkeypatch.setattr(cli, "build_sentinel_ndvi_signal_use_case", build)
    args = cli._build_parser().parse_args(
        ["sentinel-ndvi-indicios", "--municipio", INE, "--salida", str(tmp_path)]
    )
    assert args.campana == 2026
    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert (
        f"{INE}: 1 tramos; firma_como_colindantes=1 firma_distinta=0 no_concluyente=0 "
        f"sin_datos=0; campaña 2026, 13 escenas buscadas, 1 fallidas -> {tmp_path}"
    ) in out
    assert STRETCH_A not in out and ROUTE not in out and "S2_SINTETICA" not in out
