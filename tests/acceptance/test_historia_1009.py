"""Historia #1009: señal interna `cruce_cauce@1` por tramo publicado (hija A de #1006, ADR 0169).

Todo sintético y sin red: `tests/fixtures/backoffice_indicios/generar.py` y una capa de
servidumbre inventada (`tests/watercourse_crossing_support.py`). Los docstrings copian los
criterios.
"""

import copy
import hashlib
import json
import os
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.application.assess_watercourse_crossings import REGENERATE_HINT
from parcel_intel.cli import main as cli
from parcel_intel.domain.geometry import PolygonPart
from parcel_intel.domain.indicio_planning_context import LineAreaLengths
from parcel_intel.domain.watercourse_crossing import (
    WatercourseZone,
    WatercourseZones,
    classify_stretch,
    is_watercourse_crossing,
)
from tests.fixtures.backoffice_indicios.generar import (
    ID_A,
    ID_B,
    INE,
    discrepancias_document,
    write_published,
)
from tests.watercourse_crossing_support import (
    FIRST_HALF_A,
    FULL_A,
    layer_document,
    layer_feature,
    rect,
    standard_layer,
    write_layer,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "parcel_intel"
TRAMO_KEYS = {
    "tramo_id", "estado", "motivo", "longitud_m", "metros_dentro", "fraccion", "cauce", "tipo",
    "metros_banda",
}  # fmt: skip
TOP_KEYS = {
    "formato", "metodo", "municipio", "calculado_en", "umbrales", "capa", "huella_indicios",
    "recuento", "tramos",
}  # fmt: skip


def _run(published: Path, out: Path, *extra: str) -> int:
    argv = ["cruces-cauce", "--municipio", INE, "--publicado", str(published)]
    argv += ["--revisables", str(published / "sin-revisables"), "--salida", str(out), *extra]
    args = cli._build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


def _doc(out: Path) -> dict[str, object]:
    return json.loads((out / f"{INE}.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _by_id(out: Path) -> dict[str, dict[str, object]]:
    return {t["tramo_id"]: t for t in _doc(out)["tramos"]}  # type: ignore[attr-defined]


def _world(tmp_path: Path, layer: dict[str, object] | None = None) -> tuple[Path, Path]:
    published = tmp_path / "pub"
    write_published(published)
    if layer is not None:
        write_layer(published, layer)
    return published, tmp_path / "out"


def test_ca1_clasifica_con_umbral_doble_sin_capa_y_sin_linea(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un tramo y la capa del municipio, cuando lo que el eje lleva dentro de la unión
    de las zonas es al menos 0,5 de su longitud y al menos 50 m, entonces el estado es
    `cruce_cauce`, con `fraccion`, `metros_dentro`, `longitud_m` y el `cauce` dominante. Si no,
    es `no`, con fracción y metros. Si el municipio no tiene capa, todos sus tramos son
    `sin_datos` con motivo `sin_capa`, y el comando imprime un `AVISO` y sale con 0. Una feature
    sin líneas medibles es `sin_datos` con motivo `sin_linea`. Tests de dominio en los bordes:
    0,5 exacto y 50 m exactos marcan; 0,49 o 49,9 m no marcan."""
    published, out = _world(tmp_path, standard_layer())
    assert _run(published, out) == 0
    found = _by_id(out)
    assert found[ID_A]["estado"] == "cruce_cauce" and found[ID_A]["cauce"] == "Río Ejemplo"
    assert found[ID_A]["fraccion"] == pytest.approx(1.0)
    assert found[ID_A]["metros_dentro"] == found[ID_A]["longitud_m"]
    assert found[ID_B]["estado"] == "no" and found[ID_B]["fraccion"] == 0.0
    assert "cruces de cauce: 1 cruce_cauce, 3 no, 0 sin_datos" in capsys.readouterr().out

    # Sin capa: todo `sin_capa`, AVISO en stderr y exit 0.
    published, out = _world(tmp_path / "otra")
    assert _run(published, out) == 0
    assert {t["motivo"] for t in _by_id(out).values()} == {"sin_capa"}
    assert {t["estado"] for t in _by_id(out).values()} == {"sin_datos"}
    captured = capsys.readouterr()
    assert "AVISO" in captured.err and "cruces de cauce: 0 cruce_cauce, 0 no, 4 sin_datos" in (
        captured.out
    )

    # Sin línea medible.
    document = discrepancias_document()
    document["features"][1]["geometry"]["coordinates"] = [[-3.37, 40.1], [-3.37, 40.1]]  # type: ignore[index]
    published, out = tmp_path / "linea", tmp_path / "linea-out"
    write_published(published, document)
    write_layer(published, standard_layer())
    assert _run(published, out) == 0
    assert (_by_id(out)[ID_B]["estado"], _by_id(out)[ID_B]["motivo"]) == ("sin_datos", "sin_linea")

    # Bordes en el dominio.
    assert is_watercourse_crossing(0.5, 50.0)
    assert not is_watercourse_crossing(0.49, 500.0)
    assert not is_watercourse_crossing(0.9, 49.9)
    square = PolygonPart(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)))
    zones = WatercourseZones(
        INE, (WatercourseZone("Río", (square,)),), "a" * 64, "f", date(2026, 1, 1), "l"
    )
    assert (
        classify_stretch("t", 100.0, LineAreaLengths((50.0,), 50.0), zones).status == "cruce_cauce"
    )
    assert classify_stretch("t", 100.0, LineAreaLengths((49.9,), 49.9), zones).status == "no"
    assert classify_stretch("t", 1000.0, LineAreaLengths((490.0,), 490.0), zones).status == "no"


def test_ca2_solapes_una_vez_y_cauce_dominante(tmp_path: Path) -> None:
    """CA2. Dado un tramo que cruza dos franjas solapadas del mismo río (una confluencia o dos
    piezas que se pisan), cuando se mide, entonces `metros_dentro` cuenta lo solapado una sola
    vez. Si son dos cauces distintos, el dominante es el de más metros; con empate, el nombre
    menor, y el que no tiene nombre va después."""
    overlapping = layer_document(
        [
            layer_feature(1, FIRST_HALF_A, "Río Ejemplo"),
            layer_feature(2, rect(-3.3795, 40.0995, -3.3770, 40.1015), "Río Ejemplo"),
            layer_feature(3, FULL_A, "Río Ejemplo"),
        ]
    )
    published, out = _world(tmp_path / "solape", overlapping)
    assert _run(published, out) == 0
    stretch = _by_id(out)[ID_A]
    assert stretch["metros_dentro"] == pytest.approx(stretch["longitud_m"], abs=0.01)
    assert stretch["fraccion"] == 1.0

    two = layer_document(
        [
            layer_feature(1, rect(-3.3810, 40.0995, -3.3796, 40.1015), "Arroyo Corto"),
            layer_feature(2, rect(-3.3796, 40.0995, -3.3770, 40.1015), "Río Largo"),
        ]
    )
    published, out = _world(tmp_path / "dos", two)
    assert _run(published, out) == 0
    assert _by_id(out)[ID_A]["cauce"] == "Río Largo"

    square = PolygonPart(((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0), (0.0, 0.0)))
    tied = WatercourseZones(
        INE,
        (
            WatercourseZone("Arroyo B", (square,)),
            WatercourseZone("Río A", (square,)),
            WatercourseZone(None, (square,)),
        ),
        "a" * 64,
        "f",
        date(2026, 1, 1),
        "l",
    )
    result = classify_stretch("t", 100.0, LineAreaLengths((40.0, 40.0, 40.0), 80.0), tied)
    assert result.watercourse == "Arroyo B"
    result = classify_stretch("t", 100.0, LineAreaLengths((0.0, 0.0, 80.0), 80.0), tied)
    assert result.status == "cruce_cauce" and result.watercourse is None


def test_ca3_corto_dentro_y_margen_son_no(tmp_path: Path) -> None:
    """CA3. Dado un tramo de 30 m enteramente dentro de la franja (los `muy_corto` del piloto),
    cuando se mide, entonces es `no`. Dado otro que bordea el río por la margen de 5 m con
    fracción menor de 0,5, también es `no`."""
    document = discrepancias_document()
    document["features"][1]["geometry"]["coordinates"] = [[-3.3700, 40.1000], [-3.37035, 40.1000]]  # type: ignore[index]
    layer = layer_document(
        [
            layer_feature(1, rect(-3.372, 40.099, -3.369, 40.101), "Río"),
            # Margen: una franja estrecha que solo roza el primer tercio de A.
            layer_feature(2, rect(-3.3801, 40.0995, -3.3794, 40.1015), "Río"),
        ]
    )
    published, out = tmp_path / "pub", tmp_path / "out"
    write_published(published, document)
    write_layer(published, layer)
    assert _run(published, out) == 0
    short = _by_id(out)[ID_B]
    assert short["longitud_m"] < 50 and short["fraccion"] == pytest.approx(1.0)  # type: ignore[operator]
    assert short["estado"] == "no"
    margin = _by_id(out)[ID_A]
    assert 0.0 < margin["fraccion"] < 0.5  # type: ignore[operator]
    assert margin["estado"] == "no"


def test_ca4_escribe_el_fichero_interno_con_lista_blanca(tmp_path: Path) -> None:
    """CA4. Dado el comando `cruces-cauce`, cuando termina bien, entonces escribe
    `data/derived/cruces_cauce/interno/<ine>.json` (`cruce_cauce@1`) con la lista cerrada de
    claves del ADR 0169 §3: umbrales con `validados: true` (los validó el fundador el
    2026-12-25, #1011) y la nota «valores validados por el fundador el 2026-12-25», `capa` con
    sha256 de los bytes, fuente, `fecha_descarga` y licencia,
    `huella_indicios`, `calculado_en` (reloj inyectado) y `recuento`. No lleva geometría, ids
    `ti-…`, ids de franja, referencias catastrales ni ningún nombre que no sea el del cauce. Un
    test lo comprueba con una lista blanca."""
    published, out = _world(tmp_path, standard_layer())
    assert _run(published, out) == 0
    document = _doc(out)
    assert set(document) == TOP_KEYS
    assert document["formato"] == document["metodo"] == "cruce_cauce@2"
    assert document["umbrales"] == {
        "fraccion_minima": 0.5,
        "metros_minimos": 50.0,
        "banda_m": 150.0,
        "fraccion_banda_minima": 0.9,
        "longitud_minima_m": 100.0,
        "longitud_maxima_m": 1000.0,
        "validados": True,
        "nota": "valores validados por el fundador el 2026-12-25 (#1017)",
    }
    layer_bytes = (published / "servidumbre_cauces" / f"{INE}.geojson").read_bytes()
    capa = document["capa"]
    assert isinstance(capa, dict)
    assert capa["sha256"] == hashlib.sha256(layer_bytes).hexdigest()
    assert set(capa) == {"estado", "sha256", "fuente", "fecha_descarga", "licencia"}
    assert capa["fecha_descarga"] == "2026-11-29"
    assert len(document["huella_indicios"]) == 64  # type: ignore[arg-type]
    assert document["calculado_en"] == date.today().isoformat()
    assert document["recuento"] == {"cruce_cauce": 1, "no": 3, "sin_datos": 0}
    for stretch in document["tramos"]:  # type: ignore[attr-defined]
        assert set(stretch) <= TRAMO_KEYS
    text = (out / f"{INE}.json").read_text(encoding="utf-8")
    for forbidden in ("coordinates", "geometry", "ti-", f"{INE}-1", "Colmenar", "catastral"):
        assert forbidden not in text
    # El reloj se inyecta: el caso de uso de la CLI recibe `today`.
    use_case = cli.build_watercourse_crossings_use_case(
        published, None, out, lambda: date(2026, 12, 25)
    )
    use_case.execute([INE])
    assert _doc(out)["calculado_en"] == "2026-12-25"


def test_ca5_capa_que_no_vale_falla_todo_o_nada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. Dada una capa publicada que no vale (otra clave, otro municipio, un hueco, no
    redistribuible), cuando se ejecuta, entonces ese municipio falla con un motivo fijo y la
    pista `regenera la capa con servidumbre-cauces-municipios --sin-red y publícala con
    publicar-capas --capa servidumbre_cauces`, el comando sale con 1 y no escribe nada (todo o
    nada). Una `--salida` bajo `site/` sale con 1 sin escribir."""
    base = standard_layer()
    other_key = copy.deepcopy(base)
    other_key["features"][0]["properties"]["propietario"] = "x"  # type: ignore[index]
    other_municipality = copy.deepcopy(base)
    other_municipality["properties"]["municipio"] = "28001"  # type: ignore[index]
    gap = layer_document([layer_feature(1, FULL_A, "A"), layer_feature(3, FULL_A, "B")])
    hole = layer_document(
        [
            layer_feature(
                1, None, "A", geometry={"type": "Polygon", "coordinates": [FULL_A, FIRST_HALF_A]}
            )
        ]
    )
    private = layer_document([layer_feature(1, FULL_A, "A")], redistribucion="solo_uso_interno")
    for number, document in enumerate((other_key, other_municipality, gap, hole, private)):
        published, out = _world(tmp_path / f"c{number}", document)
        assert _run(published, out) == 1
        captured = capsys.readouterr()
        assert "FALLO" in captured.err and INE in captured.err
        assert REGENERATE_HINT in captured.err
        assert not out.exists()

    monkeypatch.chdir(tmp_path)
    (tmp_path / "site").mkdir()
    published, _ = _world(tmp_path / "ok", base)
    assert _run(published, Path("site/datos/cruces")) == 1
    assert not (tmp_path / "site" / "datos").exists()


def test_ca6_determinista_sin_red_y_site_no_cambia(tmp_path: Path) -> None:
    """CA6. Determinista y sin red: dos ejecuciones con la misma entrada y la misma fecha dan los
    mismos bytes. Ningún test llama a red ni a un LLM. `site/` no cambia byte a byte."""

    def snapshot() -> list[tuple[str, int, int]]:
        found = []
        for base, _, names in os.walk(ROOT / "site"):
            for name in sorted(names):
                stat = (Path(base) / name).stat()
                found.append((str(Path(base) / name), stat.st_size, stat.st_mtime_ns))
        return sorted(found)

    before = snapshot()
    published, out = _world(tmp_path, standard_layer())
    for _ in range(2):
        use_case = cli.build_watercourse_crossings_use_case(
            published, None, out, lambda: date(2026, 12, 25)
        )
        use_case.execute([INE])
        text = (out / f"{INE}.json").read_bytes()
        if _ == 0:
            first = text
    assert text == first
    assert snapshot() == before
    for module in (
        "domain/watercourse_crossing.py",
        "application/assess_watercourse_crossings.py",
        "adapters/published_layers/watercourse_zones.py",
        "adapters/watercourse_crossing_files/json_writer.py",
    ):
        source = (SRC / module).read_text(encoding="utf-8")
        for term in ("urllib", "requests", "http", "socket", "deepseek", "openai"):
            assert term not in source.lower().replace("https://", ""), (module, term)
    assert "cruces-cauce" in cli.INTERNAL_COMMANDS


@pytest.mark.integration
def test_ca7_lote_1_en_local(capsys: pytest.CaptureFixture[str]) -> None:
    """CA7. [integración opcional] Dado el lote 1 en local, cuando se ejecuta sobre
    `data/derived/revision/`, entonces el resumen da por municipio cuántos `cruce_cauce`, `no`
    y `sin_datos` hay. La PR anota las cifras (28040 ≈ 13 con la regla; puede variar porque los
    tramos publicados ya están recortados), sin ids."""
    revision = ROOT / "data" / "derived" / "revision" / "datos"
    if not (revision / "servidumbre_cauces").is_dir():
        pytest.skip("sin data/derived/revision/datos/servidumbre_cauces en esta máquina")
    argv = ["cruces-cauce", "--tanda", "lote-1", "--publicado", str(revision)]
    argv += ["--salida", str(ROOT / "data" / "derived" / "cruces_cauce" / "interno")]
    args = cli._build_parser().parse_args(argv)
    assert args.func(args) == 0
    assert "cruces de cauce:" in capsys.readouterr().out
