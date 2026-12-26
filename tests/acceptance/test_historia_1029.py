"""Historia #1029: señal interna `vial_osm@1` por tramo publicado y medición (hija H2 de #1019,
ADR 0171). Todo sintético y sin red: tramos de `tests/fixtures/backoffice_indicios/generar.py`,
viales inventados servidos como respuestas de Overpass (`tests/osm_road_overlap_support.py`).
Los docstrings copian los criterios."""

import copy
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.osm_road import OSM_ROAD_CLASSES
from parcel_intel.domain.osm_road_overlap import (
    MIN_NEAR_FRACTION,
    MIN_NEAR_M,
    ROAD_DISTANCE_M,
    THRESHOLDS_VALIDATED,
    classify_stretch,
    is_road_overlap,
)
from parcel_intel.domain.street_directory_citation import LineProximity
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    ID_D,
    INE,
    discrepancias_document,
    write_published,
)
from tests.osm_road_overlap_support import (
    TRAMO_A,
    LonLat,
    crossing,
    parallel,
    populate_cache,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "parcel_intel"
H = "a" * 64
TOP_KEYS = {
    "formato", "metodo", "municipio", "calculado_en", "umbrales", "osm", "huella_indicios",
    "recuento", "tramos",
}  # fmt: skip
TRAMO_KEYS = {
    "tramo_id", "huella", "estado", "motivo", "longitud_m", "metros_cerca", "fraccion", "clase",
}  # fmt: skip


def _pub_doc() -> dict[str, Any]:
    document: dict[str, Any] = discrepancias_document()
    return document


def _line(document: dict[str, Any], index: int) -> list[LonLat]:
    features = document["features"]
    return [(p[0], p[1]) for p in features[index]["geometry"]["coordinates"]]


def _ways(document: dict[str, Any] | None = None) -> dict[str, list[list[LonLat]]]:
    """Un `track` pegado al tramo A, un `secondary` que cruza B a 90° y un `service` que cruza
    D a 45°."""
    doc = document or _pub_doc()
    return {
        "track": [parallel(TRAMO_A, 5.0)],
        "secondary": [crossing(_line(doc, 1), 90.0)],
        "service": [crossing(_line(doc, 3), 45.0)],
    }


def _world(
    tmp_path: Path,
    document: dict[str, Any] | None = None,
    ways: dict[str, list[list[LonLat]]] | None = None,
) -> tuple[Path, Path, Path]:
    published, cache, out = tmp_path / "pub", tmp_path / "cache", tmp_path / "out"
    write_published(published, document)
    if ways is not None:
        populate_cache(cache, ways)
    return published, cache, out


def _run(published: Path, cache: Path, out: Path, *extra: str) -> int:
    argv = ["viales-osm", "--municipio", INE, "--publicado", str(published)]
    argv += ["--revisables", str(published / "sin-revisables"), "--cache", str(cache)]
    argv += ["--salida", str(out), *extra]
    args = cli._build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


def _doc(out: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((out / f"{INE}.json").read_text(encoding="utf-8"))
    return document


def _by_id(out: Path) -> dict[str, dict[str, Any]]:
    return {t["tramo_id"]: t for t in _doc(out)["tramos"]}


def test_ca1_vial_con_umbral_doble_fraccion_metros_y_clase(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un tramo y los viales del municipio, cuando lo que el eje lleva a ≤ 10 m de la
    unión de los viales es al menos 0,5 de su longitud y al menos 30 m (validados el
    2026-12-26; antes 10 m y 50 m), entonces el estado es
    `vial`, con `fraccion`, `metros_cerca`, `longitud_m` y la `clase` dominante (más metros;
    empate, la primera de `OSM_ROAD_CLASSES`). Si no, `no`, con fracción y metros. Bordes: 0,5
    exacto y 30 m exactos marcan; 0,49 o 29,9 m no."""
    published, cache, out = _world(tmp_path, ways=_ways())
    assert _run(published, cache, out) == 0
    found = _by_id(out)
    assert found[ID_A]["estado"] == "vial" and found[ID_A]["clase"] == "track"
    assert found[ID_A]["fraccion"] == pytest.approx(1.0, abs=0.01)
    assert found[ID_A]["metros_cerca"] == pytest.approx(found[ID_A]["longitud_m"], abs=0.5)
    assert found[ID_B]["estado"] == "no" and found[ID_B]["clase"] is None
    assert found[ID_B]["fraccion"] is not None and found[ID_B]["metros_cerca"] is not None
    out_text = capsys.readouterr().out
    assert "vial=1 (alta=0) no=3 sin_datos=0; por clase: track=1" in out_text

    # `alta` cuenta los tramos `vial` cuya confianza publicada es alta.
    document = _pub_doc()
    document["features"][0]["properties"]["confianza"] = "alta"
    published, cache, out = _world(tmp_path / "alta", document, _ways())
    assert _run(published, cache, out) == 0
    assert _doc(out)["recuento"]["vial_alta"] == 1
    assert "(alta=1)" in capsys.readouterr().out

    # Empate de metros entre dos clases: la primera de OSM_ROAD_CLASSES.
    published, cache, out = _world(
        tmp_path / "empate",
        ways={"service": [parallel(TRAMO_A, 5.0)], "trunk": [parallel(TRAMO_A, -5.0)]},
    )
    assert _run(published, cache, out) == 0
    assert _by_id(out)[ID_A]["clase"] in {"trunk", "service"}  # medidas casi iguales
    tie = classify_stretch("t", H, 100.0, LineProximity((30.0, 30.0), 60.0), ["service", "trunk"])
    assert tie.dominant_class == "trunk"
    assert OSM_ROAD_CLASSES.index("trunk") < OSM_ROAD_CLASSES.index("service")

    # Bordes.
    assert (ROAD_DISTANCE_M, MIN_NEAR_FRACTION, MIN_NEAR_M) == (15.0, 0.5, 30.0)
    assert is_road_overlap(0.5, 30.0)
    assert not is_road_overlap(0.49, 500.0)
    assert not is_road_overlap(0.9, 29.9)
    near = LineProximity((30.0,), 30.0)
    assert classify_stretch("t", H, 60.0, near, ["track"]).status == "vial"
    assert classify_stretch("t", H, 60.0, LineProximity((29.9,), 29.9), ["track"]).status == "no"
    assert (
        classify_stretch("t", H, 1000.0, LineProximity((490.0,), 490.0), ["track"]).status == "no"
    )


def test_ca2_cruces_no_marcan_y_el_multiparte_cuenta_solo_su_parte(tmp_path: Path) -> None:
    """CA2. Dado un tramo de 200 m que cruza un vial en perpendicular y otro que lo cruza a 45°,
    entonces los dos son `no`. Dado un tramo multiparte en que el vial va a lo largo de una
    parte concreta, entonces cuenta solo esa parte."""
    published, cache, out = _world(tmp_path, ways=_ways())
    assert _run(published, cache, out) == 0
    found = _by_id(out)
    for tramo in (ID_B, ID_D):
        assert found[tramo]["estado"] == "no"
        assert 15.0 < found[tramo]["metros_cerca"] < 49.9

    document = copy.deepcopy(_pub_doc())
    long_part = _line(document, 0)
    other_part = [(-3.3700, 40.1000), (-3.3660, 40.1020)]  # 406 m, el doble que la otra
    document["features"][0]["geometry"] = {
        "type": "MultiLineString",
        "coordinates": [long_part, other_part],
    }
    published, cache, out = _world(
        tmp_path / "multi", document, {"track": [parallel(other_part, 3.0)]}
    )
    assert _run(published, cache, out) == 0
    multi = _by_id(out)[ID_A]
    assert multi["estado"] == "vial"
    assert multi["fraccion"] == pytest.approx(2 / 3, abs=0.02)  # solo la parte con el vial
    assert multi["metros_cerca"] == pytest.approx(406.0, rel=0.02)


def test_ca3_sin_datos_con_motivo_cerrado(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. `sin_datos` con motivo cerrado: `sin_cache` si falta cualquiera de las 9 descargas
    del municipio (nunca `no` con datos parciales; el comando imprime `AVISO` y sale con 0),
    `sin_limite` si no hay límite del IGN en caché, `sin_linea` si la feature no tiene líneas
    medibles y `fuera_de_caja` si la caja del tramo ampliada 10 m no cabe en la descargada (CA9
    de la madre)."""
    # sin_cache: falta una de las nueve descargas.
    published, cache, out = _world(tmp_path / "cache", ways=_ways())
    for sidecar in (cache / "osm_viales").rglob("*.json"):
        if '\\"track\\"' in sidecar.read_text(encoding="utf-8"):
            sidecar.unlink()
            sidecar.with_suffix(".body").unlink()
    assert _run(published, cache, out) == 0
    captured = capsys.readouterr()
    assert {(t["estado"], t["motivo"]) for t in _by_id(out).values()} == {
        ("sin_datos", "sin_cache")
    }
    assert "AVISO" in captured.err and "sin_datos=4" in captured.out
    assert _doc(out)["osm"] is None

    # sin_limite: ni límite del IGN ni nada en la caché.
    published, cache, out = _world(tmp_path / "limite")
    assert _run(published, cache, out) == 0
    assert {t["motivo"] for t in _by_id(out).values()} == {"sin_limite"}
    assert "AVISO" in capsys.readouterr().err

    # sin_linea: una feature sin líneas medibles.
    document = _pub_doc()
    document["features"][1]["geometry"]["coordinates"] = [[-3.37, 40.1], [-3.37, 40.1]]
    published, cache, out = _world(tmp_path / "linea", document, _ways())
    assert _run(published, cache, out) == 0
    stretch = _by_id(out)[ID_B]
    assert (stretch["estado"], stretch["motivo"], stretch["longitud_m"]) == (
        "sin_datos", "sin_linea", 0.0,
    )  # fmt: skip
    assert _by_id(out)[ID_A]["estado"] == "vial"

    # fuera_de_caja: un tramo lejos del término (la caja descargada no lo cubre).
    document = _pub_doc()
    document["features"][3]["geometry"]["coordinates"] = [[-3.20, 40.20], [-3.198, 40.201]]
    published, cache, out = _world(tmp_path / "caja", document, _ways())
    assert _run(published, cache, out) == 0
    assert (_by_id(out)[ID_D]["estado"], _by_id(out)[ID_D]["motivo"]) == (
        "sin_datos", "fuera_de_caja",
    )  # fmt: skip
    assert _by_id(out)[ID_A]["estado"] == "vial"


def test_ca4_fichero_interno_con_lista_cerrada_de_claves(tmp_path: Path) -> None:
    """CA4. Dado el comando `viales-osm`, cuando termina bien, entonces escribe
    `data/derived/viales_osm/interno/<ine>.json` (`viales_osm_interno@1`, método `vial_osm@1`)
    con la lista cerrada de claves de la madre (§4 «Datos»): umbrales con `validados: true` y la
    nota «umbrales validados por el fundador el 2026-12-26», `osm` con base, licencia, atribución,
    `solo_uso_interno` y las descargas (clase, sha256, URL, fecha), `huella_indicios`
    (`publication_fingerprint`), `calculado_en` (reloj inyectado), `recuento` (vial, vial_alta,
    no, sin_datos, por_clase, por_motivo) y un registro por tramo con su `huella`
    (`huella_indicio@1`). Sin geometría, ids de OSM, ids `ti-…`, datos de parcela ni nombres:
    test con lista blanca."""
    published, cache, out = _world(tmp_path, ways=_ways())
    assert _run(published, cache, out) == 0
    document = _doc(out)
    assert set(document) == TOP_KEYS
    assert document["formato"] == "viales_osm_interno@1" and document["metodo"] == "vial_osm@1"
    assert document["umbrales"] == {
        "distancia_m": 15.0,
        "fraccion_minima": 0.5,
        "metros_minimos": 30.0,
        "validados": THRESHOLDS_VALIDATED,
        "nota": "umbrales validados por el fundador el 2026-12-26",
    }
    osm = document["osm"]
    assert set(osm) == {
        "base_osm", "licencia", "atribucion", "solo_uso_interno", "descargas",
    }  # fmt: skip
    assert osm["solo_uso_interno"] is True and osm["licencia"] == "ODbL 1.0"
    downloads = osm["descargas"]
    assert [d["clase"] for d in downloads] == list(OSM_ROAD_CLASSES)
    for download in downloads:
        assert set(download) == {"clase", "sha256", "url", "fecha_descarga"}
        assert re.fullmatch(r"[0-9a-f]{64}", download["sha256"])
    assert re.fullmatch(r"[0-9a-f]{64}", document["huella_indicios"])
    recuento = document["recuento"]
    assert set(recuento) == {
        "vial", "vial_alta", "no", "sin_datos", "por_clase", "por_motivo",
    }  # fmt: skip
    assert set(recuento["por_clase"]) == set(OSM_ROAD_CLASSES)
    assert len(document["tramos"]) == 4
    for tramo in document["tramos"]:
        assert set(tramo) == TRAMO_KEYS and re.fullmatch(r"[0-9a-f]{64}", tramo["huella"])
    text = (out / f"{INE}.json").read_text(encoding="utf-8")
    for forbidden in ("coordinates", "geometry", '"id"', "ti-", "nombre", "referencia", "9000"):
        assert forbidden not in text


def test_ca5_determinista_sin_red_y_sin_publicar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Determinista y sin red: dos ejecuciones con la misma entrada y fecha dan los mismos
    bytes; el adapter de OSM se compone con `offline=True`; ningún test llama a red ni a un LLM.
    Una `--salida` bajo `site/` o `curated/` sale con 1 sin escribir. Test estático: ningún
    módulo de publicación (`publicar-*`, kit, QField, `paquete-evidencia`, `dossier`) ni
    `site/`/`curated/` nombra `vial_osm`, `viales_osm` ni `osm_road` (CA5 de la madre, como el
    de #644)."""
    published, cache, out = _world(tmp_path, ways=_ways())

    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("sin red")

    monkeypatch.setattr("requests.sessions.Session.request", no_network)
    assert _run(published, cache, out) == 0
    first = (out / f"{INE}.json").read_bytes()
    assert _run(published, cache, out) == 0
    assert (out / f"{INE}.json").read_bytes() == first

    monkeypatch.chdir(tmp_path)
    for forbidden in ("site/datos/viales", "curated/viales"):
        assert _run(published, cache, Path(forbidden)) == 1
        assert not Path(forbidden).exists()

    _assert_nothing_public_names_the_signal()


_TERMS = re.compile(r"vial_osm|viales_osm|osm_road|OsmRoad|osm_viales")
_PUBLISHING = re.compile(r"publish|publicar|kit_campo|qfield|paquete|dossier|evidence_package")
_PUBLISHING_NAME = re.compile(r"publicar|kit|qfield|paquete|dossier|publish|evidence")


def _assert_nothing_public_names_the_signal() -> None:
    offenders = [
        path.relative_to(SRC).as_posix()
        for path in sorted(SRC.rglob("*.py"))
        if _PUBLISHING.search(path.relative_to(SRC).as_posix())
        and _TERMS.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []

    import ast

    source = (SRC / "cli" / "main.py").read_text(encoding="utf-8")
    leaking = [
        node.name
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef | ast.ClassDef)
        and _PUBLISHING_NAME.search(node.name)
        and _TERMS.search(ast.get_source_segment(source, node) or "")
    ]
    assert leaking == []

    for folder in ("site", "curated"):
        base = ROOT / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file() and path.stat().st_size < 5_000_000:
                try:
                    content = path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                assert not _TERMS.search(content), path


@pytest.mark.integration
def test_ca6_medicion_con_la_cache_real_y_documentada() -> None:
    """CA6. [integración] Con la caché real (piloto sobre `site/datos`; lote 1 sobre
    `data/derived/revision/datos` o su emulación fuera del repo), el resumen por municipio
    (`vial`, `alta`, `no`, `sin_datos`, por clase) y una tabla de sensibilidad (distancia 10, 15 y
    25 m × fracción 0,5 y 0,7, con 50 m) se anotan en #1019 sin ids ni coordenadas, con la
    recomendación de umbrales para el fundador. La tabla se saca con un script fuera del repo
    sobre el caso de uso; el comando solo usa las constantes.

    Lo medido queda anotado en `REGISTRY.md`; si la caché real está en el equipo, además se
    comprueba que el comando corre sobre el piloto con todos los municipios sin fallo."""
    registry = (SRC / "sources" / "REGISTRY.md").read_text(encoding="utf-8")
    assert "vial_osm@1" in registry and "sensibilidad" in registry
    data = Path(os.environ.get("PASO_COMUN_DATA", ROOT / "data"))
    real_cache = data / "raw" / "osm_viales"
    published = ROOT / "site" / "datos"
    if not real_cache.exists() or not published.exists():
        pytest.skip("sin la caché real de viales de OSM en este equipo")
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        args = cli._build_parser().parse_args(
            [
                "viales-osm",
                "--ambito",
                "--cache",
                str(data / "raw"),
                "--salida",
                tmp,
                "--revisables",
                str(data / "derived" / "discrepancias" / "revisables"),
            ]
        )
        assert args.func(args) == 0


def test_ca7_documentacion_registro_y_leccion() -> None:
    """CA7. `docs/comandos.md` (bloque de `viales-osm`), REGISTRY.md (resultado de la pasada y
    medición) y una lección."""
    comandos = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "viales-osm" in comandos and "viales_osm_interno@1" in comandos
    registry = (SRC / "sources" / "REGISTRY.md").read_text(encoding="utf-8")
    assert "vial_osm@1" in registry
    lessons = (ROOT / "docs" / "lessons" / "LESSONS.md").read_text(encoding="utf-8")
    assert "#1029" in lessons
