# ruff: noqa: E501
# Las docstrings copian literalmente los criterios de la issue y pasan de 100 columnas.
"""Historia #772: `publicar-franja` recorta cada pieza aprobada con los mismos trozos que #416
retiró (ADR 0136). La parte de `publicar-discrepancias` reutiliza el escenario de #416 y #459;
la de `publicar-franja`, el mundo sintético de #538 con geometría de rectángulos alineados (el
oráculo del recorte se calcula a mano, no con el port; lección de #443)."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.withdrawn_pieces_files import (
    JsonWithdrawnPiecesReader,
    JsonWithdrawnPiecesSink,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain.geometry import Geometry, polygon_area
from parcel_intel.domain.indicio_package import reviewable_indicios
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.infrastructure_crossing import publication_fingerprint
from parcel_intel.domain.piece_withdrawal import WITHDRAWAL_METHOD, WITHDRAWAL_SLIVER_M
from parcel_intel.domain.strip_withdrawal_cut import (
    STRIP_CUT_METHOD,
    STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M,
)
from parcel_intel.domain.withdrawn_pieces import (
    WITHDRAWN_PIECES_FORMAT,
    MunicipalWithdrawnPieces,
    WithdrawnPieceRecord,
)
from parcel_intel.ports.errors import WithdrawnPiecesWriteError
from tests.acceptance.test_historia_416 import (
    SIN_EJE,
    SOLAPE,
    UN_TROZO,
    _entry,
    _publish,
    _signals,
)
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE as PIPELINE_INE,
)
from tests.acceptance.test_historia_459 import (  # noqa: F401
    _publish_argv,
    _run,
    pipeline,
)
from tests.strip_publication_support import (
    ALL_WIDTH,
    INE,
    WIDTH,
    World,
    approve,
    make_publication_world,
    published_of,
    run,
    site_of,
    withdrawn_of,
    write_withdrawn,
)
from tests.strip_review_support import PIECES, current_fingerprints, layer_text

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
A = "revisora-a"
FILE_KEYS = {"formato", "municipio", "metodo", "huella_publicacion", "aviso", "trozos"}
PIECE_KEYS = {"via", "motivo", "longitud_m", "km", "linea"}
EAST, NORTH = 465000.0, 4440000.0


# --- Mundo sintético de la franja -----------------------------------------------------------


def _rect(x: float, y: float, w: float, h: float) -> dict[str, Any]:
    ring = [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]
    return {"type": "Polygon", "coordinates": [ring]}


def _world(tmp_path: Path, *, width: float, height: float, approve_all: bool = False) -> World:
    """La pieza `2804301` pasa a medir `width` × `height` metros; lo demás, como en #538."""
    world = make_publication_world(tmp_path, ALL_WIDTH if approve_all else None)
    code, name, kind, _ = PIECES["2804301"]
    custom = {**PIECES, "2804301": (code, name, kind, _rect(EAST, NORTH, width, height))}
    world.write_layer(_publication_layer(layer_text(custom)))
    approved = ["2804301", "2804302-1"] if approve_all else ["2804301"]
    world.write_reviews(A, [approve(world, A, WIDTH, piece) for piece in approved])
    return world


def _publication_layer(text: str) -> str:
    collection = json.loads(text)
    collection["properties"]["nombre_municipio"] = "Colmenar de Oreja"
    return json.dumps(collection)


def _trozo(x0: float, x1: float, y: float, reason: str = "zona_edificada") -> WithdrawnPieceRecord:
    return WithdrawnPieceRecord(
        via="vp-2804301",
        reason=reason,  # type: ignore[arg-type]
        length_m=x1 - x0,
        km=((0.0, x1 - x0),),
        line=((x0, y), (x1, y)),
    )


def _captured(world: World) -> tuple[Any, list[Any]]:
    """El caso de uso real con la salida interceptada: devuelve el resultado y las capas."""
    captured: list[Any] = []

    class _Capture:
        def publish(self, publications: Any, retire: Any) -> Any:
            captured.extend(publications)
            return (), ()

    use_case = cli.build_publish_strip_use_case(
        world.curated,
        world.roster,
        world.derived,
        world.width,
        world.occupation,
        world.parcel_strip,
        site_of(world),
        withdrawn_dir=withdrawn_of(world),
        published_dir=published_of(world),
    )
    use_case._sink = _Capture()
    return use_case.execute([INE]), captured


def _rings(geometry: Geometry) -> list[tuple[float, float, float, float]]:
    """Caja (xmin, ymin, xmax, ymax) de cada anillo, ordenadas."""
    return sorted(
        (
            min(x for x, _ in ring),
            min(y for _, y in ring),
            max(x for x, _ in ring),
            max(y for _, y in ring),
        )
        for ring in geometry.rings
    )


def _geojson(world: World) -> bytes:
    return (site_of(world) / "franjas" / f"{INE}.geojson").read_bytes()


def _sidecar(world: World) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(
        (site_of(world) / "franjas" / f"{INE}.geojson.procedencia.json").read_text("utf-8")
    )
    return document


# --- CA1: publicar-discrepancias deja el fichero interno ------------------------------------


@pytest.fixture(scope="module")
def withdrawn_run(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, Any]:
    """Tres trozos retirados (suelo urbano, zona edificada y parcelación catalogada)."""
    base = tmp_path_factory.mktemp("h772")
    signals = _signals(
        pipeline,
        base / "senales",
        [(SOLAPE, 1, "suelo_urbano"), (SIN_EJE, 0, "si"), (UN_TROZO, 0, "parcelacion_catalogada")],
    )
    code, out, err = _publish(pipeline, base / "site", signals, retirados=base / "retirados")
    assert code == 0, err
    return {"base": base, "site": base / "site", "retirados": base / "retirados", "out": out}


def test_ca1_fichero_interno_con_un_registro_por_trozo(
    pipeline: dict[str, Path],  # noqa: F811
    withdrawn_run: dict[str, Any],
) -> None:
    """CA1. Dado un municipio publicado con `publicar-discrepancias`, entonces existe `data/derived/retirada/interno/<ine>.json` en formato `trozos_retirados@1`, con un registro por trozo con motivo de #416: `via`, `motivo`, `longitud_m`, `km` y `linea` en EPSG:25830 a 0,01 m. Lleva también `metodo` y `huella_publicacion` (`publication_fingerprint` de la colección escrita). No lleva `record_id`, ids internos `ti-` ni cruces de infraestructura."""
    path = withdrawn_run["retirados"] / f"{PIPELINE_INE}.json"
    text = path.read_text(encoding="utf-8")
    document = json.loads(text)
    assert set(document) == FILE_KEYS
    assert document["formato"] == WITHDRAWN_PIECES_FORMAT == "trozos_retirados@1"
    assert document["municipio"] == PIPELINE_INE and document["metodo"] == WITHDRAWAL_METHOD
    pieces = document["trozos"]
    assert len(pieces) == 3 and all(set(p) == PIECE_KEYS for p in pieces)
    assert sorted(p["motivo"] for p in pieces) == [
        "parcelacion_catalogada",
        "suelo_urbano",
        "zona_edificada",
    ]
    # Con eje: vía y km; sin eje: ni una ni otros.
    by_reason = {p["motivo"]: p for p in pieces}
    assert (
        re.fullmatch(r"vp-.+", by_reason["suelo_urbano"]["via"]) and by_reason["suelo_urbano"]["km"]
    )
    assert by_reason["zona_edificada"]["via"] is None and by_reason["zona_edificada"]["km"] == []
    # La línea es la del trozo de `indicio_pieces`, a 0,01 m.
    internal = GeoJsonDiscrepancyReportReader(pipeline["interno"]).get_report(PIPELINE_INE)
    record = next(r for r in internal.records if r.record_id == _entry(pipeline, SOLAPE).record_id)
    expected = [[round(x, 2), round(y, 2)] for x, y in indicio_pieces(record.discrepancy.zone)[1]]
    assert by_reason["suelo_urbano"]["linea"] == expected
    assert by_reason["suelo_urbano"]["longitud_m"] > 0
    # Sin ids internos, sin cruces y sin referencias.
    for stored in internal.records:
        assert stored.record_id not in text
    assert "ti-" not in text and "cruce" not in text.lower() and "record" not in text.lower()
    # Huella de la colección escrita.
    published = PublishedIndicioFileReader(withdrawn_run["site"]).read(PIPELINE_INE)
    assert published is not None
    assert document["huella_publicacion"] == publication_fingerprint(reviewable_indicios(published))
    assert f"{PIPELINE_INE}: trozos retirados en el fichero interno: 3" in withdrawn_run["out"]


def test_ca1_municipio_sin_trozos_retirados_escribe_la_lista_vacia(
    pipeline: dict[str, Path],  # noqa: F811
    tmp_path: Path,
) -> None:
    """CA1 (vacío). Un municipio sin trozos retirados escribe `trozos: []`."""
    argv = _publish_argv(pipeline, tmp_path / "site", retirados=tmp_path / "retirados")
    assert _run(argv) == 0
    document = json.loads((tmp_path / "retirados" / f"{PIPELINE_INE}.json").read_text("utf-8"))
    assert document["trozos"] == [] and document["formato"] == WITHDRAWN_PIECES_FORMAT


def test_ca1_todo_o_nada_junto_a_la_publicacion(
    pipeline: dict[str, Path],  # noqa: F811
    withdrawn_run: dict[str, Any],
    tmp_path: Path,
) -> None:
    """CA1 (todo o nada). Se escribe todo o nada junto a la publicación."""
    # Un municipio que falla: no se escribe ningún fichero interno ni la publicación.
    signals = withdrawn_run["base"] / "senales"
    code, _, _ = _publish(
        pipeline,
        tmp_path / "site",
        signals,
        retirados=tmp_path / "retirados",
        entrada=tmp_path / "vacio",
    )
    assert code == 1
    assert not (tmp_path / "retirados").exists() and not (tmp_path / "site").exists()
    # La publicación se escribe y el fichero no: sale con 1 y un mensaje fijo, sin rutas.
    blocked = tmp_path / "bloqueado"
    blocked.write_text("no es un directorio", encoding="utf-8")
    code, _, err = _publish(pipeline, tmp_path / "site2", signals, retirados=blocked)
    assert code == 1
    assert (tmp_path / "site2" / "discrepancias" / f"{PIPELINE_INE}.geojson").is_file()
    assert "ERROR fichero interno de trozos retirados: no se ha podido escribir" in err
    assert str(blocked) not in err
    # Dos ficheros: si uno no es válido, el otro tampoco se escribe; nunca bajo site/.
    good = MunicipalWithdrawnPieces("28052", WITHDRAWAL_METHOD, "0" * 64, ())
    bad = MunicipalWithdrawnPieces("28043", WITHDRAWAL_METHOD, "no-hex", ())
    with pytest.raises(WithdrawnPiecesWriteError):
        JsonWithdrawnPiecesSink(tmp_path / "dos").write([good, bad])
    assert not (tmp_path / "dos").exists()
    with pytest.raises(WithdrawnPiecesWriteError):
        JsonWithdrawnPiecesSink(Path("site/datos/retirados")).write([good])


def test_ca1_valor_por_defecto_de_la_ruta() -> None:
    """CA1 (ruta). El fichero va a `data/derived/retirada/interno/<ine>.json`."""
    assert 'Path("data/derived/retirada/interno")' in Path(cli.__file__).read_text(encoding="utf-8")


# --- CA2: recorte ---------------------------------------------------------------------------


def test_ca2_pieza_de_75_por_1000_con_un_trozo_de_200_en_el_centro_sale_en_dos_partes(
    tmp_path: Path,
) -> None:
    """CA2. Dada una pieza aprobada que cruza un trozo retirado, cuando se ejecuta `publicar-franja`, entonces la geometría publicada no interseca el pasillo de 40 m a cada lado del trozo con extremos planos, y la parte de la pieza que queda fuera del pasillo sí se publica. **Caso no trivial obligatorio:** una pieza de 75 m de ancho y 1000 m de largo con un trozo retirado de 200 m en el centro, sobre su eje, sale en dos partes. Comprueba también que la pieza alejada a más de 40 m de cualquier trozo sale idéntica."""
    world = _world(tmp_path, width=1000.0, height=75.0, approve_all=True)
    axis = NORTH + 37.5
    write_withdrawn(world, (_trozo(EAST + 400.0, EAST + 600.0, axis),))
    result, captured = _captured(world)
    assert not result.failed
    [publication] = captured
    pieces = {item.piece_id: item for item in publication.items}
    # Dos partes: a cada lado del pasillo [400, 600] (los 40 m laterales cubren los 75 m).
    assert _rings(pieces["2804301"].geometry) == [
        (EAST, NORTH, EAST + 400.0, NORTH + 75.0),
        (EAST + 600.0, NORTH, EAST + 1000.0, NORTH + 75.0),
    ]
    # Ningún vértice cae dentro del pasillo.
    for ring in pieces["2804301"].geometry.rings:
        assert all(not EAST + 400.0 < x < EAST + 600.0 for x, _ in ring)
    # La pieza lejana (a más de 40 m) sale idéntica a la de la capa de vías pecuarias.
    original = json.loads(layer_text(PIECES))["features"]
    far = next(f for f in original if f["id"] == "2804302-1")["geometry"]["coordinates"][0]
    assert [list(p) for p in pieces["2804302-1"].geometry.rings[0]] == far
    notes = publication.cut_notes
    assert notes is not None and (notes.cut, notes.removed, notes.holed_parts) == (1, 0, 0)


def test_ca2_pieza_a_mas_de_40_m_del_trozo_no_se_toca(tmp_path: Path) -> None:
    """CA2 (frontera). Un trozo a 41 m del borde de la pieza no la recorta; a 39 m, sí."""
    world = _world(tmp_path, width=1000.0, height=75.0)
    far_y = NORTH + 75.0 + 41.0
    write_withdrawn(world, (_trozo(EAST + 400.0, EAST + 600.0, far_y),))
    _, captured = _captured(world)
    assert _rings(captured[0].items[0].geometry) == [(EAST, NORTH, EAST + 1000.0, NORTH + 75.0)]
    assert captured[0].cut_notes is not None and captured[0].cut_notes.cut == 0
    write_withdrawn(world, (_trozo(EAST + 400.0, EAST + 600.0, NORTH + 75.0 + 39.0),))
    _, captured = _captured(world)
    # El pasillo muerde 1 m del borde norte en x ∈ [400, 600]: una sola parte, 200 m² menos.
    shape = captured[0].items[0].geometry
    assert len(shape.rings) == 1
    assert polygon_area(shape) == pytest.approx(75000.0 - 200.0)


# --- CA3: restos ----------------------------------------------------------------------------


def test_ca3_pieza_cubierta_entera_no_se_publica_y_su_aprobacion_sigue_vigente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Una pieza cuyo resto queda vacío, o con solo partes con hueco o residuos menores que `WITHDRAWAL_SLIVER_M × anchura media`, no se publica. Su aprobación no cuenta como huérfana ni caducada, y el recuento sale en la salida y en la procedencia."""
    world = _world(tmp_path, width=200.0, height=20.0, approve_all=True)  # 2804301 y 2804302-1
    write_withdrawn(world, (_trozo(EAST - 10.0, EAST + 210.0, NORTH + 10.0),))
    code, out, err = run(world, capsys, withdrawn=False)
    assert code == 0, err
    assert f"{INE}: 1 piezas" in out
    assert f"{INE}: recorte por trozos retirados: 0 piezas recortadas, 1 sin resto" in out
    sidecar = _sidecar(world)
    assert sidecar["retirada"]["piezas_retiradas"] == 1
    features = json.loads(_geojson(world))["features"]
    assert len(features) == 1  # solo la lejana
    # La aprobación sigue vigente: ni caducada ni huérfana (el comando termina bien).
    assert current_fingerprints(world)[(WIDTH, "2804301")]


def test_ca3_pieza_sin_resto_en_un_municipio_sin_otra_pieza_retira_el_fichero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3 (todas retiradas). Si ninguna pieza queda, el municipio sale sin capa, sin fallo y con el recuento."""
    world = _world(tmp_path, width=200.0, height=20.0)
    write_withdrawn(world, (_trozo(EAST - 10.0, EAST + 210.0, NORTH + 10.0),))
    code, out, err = run(world, capsys, withdrawn=False)
    assert code == 0, err
    assert (
        f"{INE}: sin piezas que publicar: las 1 piezas aprobadas quedan dentro de trozos retirados"
        in out
    )
    assert not (site_of(world) / "franjas" / f"{INE}.geojson").exists()


def test_ca3_residuo_menor_que_el_minimo_no_sale_y_el_grande_si(tmp_path: Path) -> None:
    """CA3 (residuo). Una parte de menos de `WITHDRAWAL_SLIVER_M × anchura media` se descarta; la grande se publica."""
    world = _world(tmp_path, width=1000.0, height=75.0)
    # A la izquierda quedan 10 m × 75 m = 750 m² < 25 × (2·75000/2150 ≈ 69,8) ≈ 1744 m².
    assert 10.0 * 75.0 < WITHDRAWAL_SLIVER_M * (2 * 75000 / 2150)
    write_withdrawn(world, (_trozo(EAST + 10.0, EAST + 600.0, NORTH + 37.5),))
    _, captured = _captured(world)
    assert _rings(captured[0].items[0].geometry) == [
        (EAST + 600.0, NORTH, EAST + 1000.0, NORTH + 75.0)
    ]


def test_ca3_parte_con_hueco_no_sale(tmp_path: Path) -> None:
    """CA3 (hueco). Una parte con hueco no se publica: el pasillo queda dentro y su contorno rodearía las casas."""
    world = _world(tmp_path, width=1000.0, height=300.0)
    write_withdrawn(world, (_trozo(EAST + 400.0, EAST + 600.0, NORTH + 150.0),))
    result, captured = _captured(world)
    assert not result.failed and captured == []
    notes = result.municipalities[0].cut_notes
    assert notes is not None and (notes.removed, notes.holed_parts) == (1, 1)


# --- CA4: sin trozos retirados --------------------------------------------------------------


def test_ca4_sin_trozos_retirados_el_geojson_sale_byte_a_byte_igual(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Un municipio sin trozos retirados publica `franjas/<ine>.geojson` byte a byte igual que antes de esta historia."""
    world = _world(tmp_path, width=1000.0, height=75.0, approve_all=True)
    # Antes de la historia: el caso de uso sin recorte, con el mismo sink real.
    legacy = cli.build_publish_strip_use_case(
        world.curated,
        world.roster,
        world.derived,
        world.width,
        world.occupation,
        world.parcel_strip,
        tmp_path / "antes",
    )
    assert not legacy.execute([INE]).failed
    before = (tmp_path / "antes" / "franjas" / f"{INE}.geojson").read_bytes()
    code, _, err = run(world, capsys)  # fichero vacío y coherente
    assert code == 0, err
    assert _geojson(world) == before
    # Un trozo retirado lejos de toda pieza tampoco cambia ni un byte.
    write_withdrawn(world, (_trozo(EAST, EAST + 200.0, NORTH + 5000.0),))
    code, _, err = run(world, capsys, withdrawn=False)
    assert code == 0, err
    assert _geojson(world) == before


# --- CA5: coherencia con lo publicado -------------------------------------------------------


@pytest.mark.parametrize("caso", ["sin_fichero", "otro_metodo", "otra_huella", "sin_publicado"])
def test_ca5_fichero_ausente_de_otro_metodo_o_de_otra_publicacion_falla(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], caso: str
) -> None:
    """CA5. Sin fichero `trozos_retirados@1`, con otro método o con una `huella_publicacion` distinta de la de `site/datos/discrepancias/<ine>.geojson`, `publicar-franja` falla ese municipio con un motivo fijo que pide volver a ejecutar `publicar-discrepancias`, y no escribe nada (todo o nada, como hoy)."""
    world = _world(tmp_path, width=200.0, height=20.0)
    if caso == "otro_metodo":
        write_withdrawn(world, method="retirada_trozos@1")
    elif caso == "otra_huella":
        write_withdrawn(world, fingerprint="a" * 64)
    elif caso == "sin_publicado":
        write_withdrawn(world)
        (published_of(world) / "discrepancias" / f"{INE}.geojson").unlink()
    code, _, err = run(world, capsys, withdrawn=False)
    assert code == 1
    assert f"FALLO {INE}: " in err and "publicar-discrepancias" in err
    assert not site_of(world).exists()
    assert str(withdrawn_of(world)) not in err.split("No se ha escrito")[0]


# --- CA6: procedencia -----------------------------------------------------------------------


def test_ca6_procedencia_con_el_bloque_retirada_y_huella_de_revision_intacta(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. El `.procedencia.json` de `franjas` lleva el bloque `retirada`: método `recorte_franja@1`, semiancho, residuo, método y huella del fichero, y recuentos. No lleva km, ids, coordenadas ni geometrías. La huella de revisión (`strip_fingerprint`) no cambia por el recorte."""
    world = _world(tmp_path, width=1000.0, height=75.0, approve_all=True)
    before = current_fingerprints(world)
    write_withdrawn(world, (_trozo(EAST + 400.0, EAST + 600.0, NORTH + 37.5),))
    code, out, err = run(world, capsys, withdrawn=False)
    assert code == 0, err
    assert STRIP_CUT_METHOD == "recorte_franja@1"
    sidecar = _sidecar(world)
    stored = JsonWithdrawnPiecesReader(withdrawn_of(world)).read(INE)
    assert stored is not None
    assert sidecar["retirada"] == {
        "metodo": "recorte_franja@1",
        "semiancho_pasillo_m": STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M,
        "residuo_m": WITHDRAWAL_SLIVER_M,
        "metodo_trozos": WITHDRAWAL_METHOD,
        "huella_trozos": stored.publication_fingerprint,
        "trozos_retirados": 1,
        "piezas_recortadas": 1,
        "piezas_retiradas": 0,
        "partes_con_hueco_descartadas": 0,
    }
    text = json.dumps(sidecar["retirada"])
    assert "km" not in text and "coordinates" not in text and "ti-" not in text
    assert f"{INE}: recorte por trozos retirados: 1 piezas recortadas, 0 sin resto" in out
    assert current_fingerprints(world) == before  # la aprobación no caduca


# --- CA7: documentación ---------------------------------------------------------------------


def test_ca7_adr_y_comandos_documentados() -> None:
    """CA7. El ADR B de #769 queda en `docs/adr/`, y `publicar-discrepancias --retirados` y `publicar-franja --retirados --publicado` en `docs/comandos.md`."""
    adrs = list((ROOT / "docs" / "adr").glob("*recorte-de-los-indicios-de-franja*"))
    assert len(adrs) == 1
    adr = adrs[0].read_text(encoding="utf-8")
    assert "trozos_retirados@1" in adr and "STRIP_WITHDRAWAL_CORRIDOR_HALF_WIDTH_M" in adr
    commands = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "[--retirados data/derived/retirada/interno] [--umbral-aparece 0.5]" in commands
    assert "[--retirados data/derived/retirada/interno] [--publicado site/datos]" in commands
