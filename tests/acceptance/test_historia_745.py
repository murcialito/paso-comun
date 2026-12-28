"""Historia #745: `publicar-discrepancias` deja los cruces con infraestructura en un fichero
interno (ADR 0131).

Las pasadas por la CLI reutilizan el escenario de #459 y las señales de #706 (cruce de 40 m en
el trozo de SOLAPE con más km y en el trozo 0 de SIN_EJE). Los casos de dominio, con las
fixtures sintéticas de #416 y #706.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import contextlib
import dataclasses
import filecmp
import io
import json
import math
import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.infrastructure_crossing_files import (
    JsonInfrastructureCrossingReader,
    JsonInfrastructureCrossingSink,
)
from parcel_intel.adapters.published_indicios.reader import PublishedIndicioFileReader
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.cli import main as cli_main
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.indicio_package import reviewable_indicios
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import point_along
from parcel_intel.domain.infrastructure_crossing import (
    INFRASTRUCTURE_CROSSINGS_FORMAT,
    InfrastructureCrossingRecord,
    MunicipalInfrastructureCrossings,
    crossing_records,
    municipal_crossings,
    publication_fingerprint,
)
from parcel_intel.domain.piece_withdrawal import (
    WITHDRAWAL_METHOD,
    IndicioWithdrawal,
    InfrastructureCrossing,
    PieceWithdrawal,
    indicio_kept,
    resolve_crossings,
)
from parcel_intel.ports.errors import (
    InfrastructureCrossingFileError,
    InfrastructureCrossingWriteError,
)
from tests.acceptance.test_historia_416 import (
    SIN_EJE,
    SOLAPE,
    _entry,
    _publish,
    _synthetic_entry,
)
from tests.acceptance.test_historia_459 import (  # noqa: F401  (fixtures de módulo)
    INE,
    _load,
    _publish_argv,
    _run,
    pipeline,
    published,
)
from tests.acceptance.test_historia_706 import (
    _best_piece,
    _infra_signals,
    _middle,
    _piece_lengths,
)
from tests.km_support import k0, pairs

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

FILE_KEYS = {
    "formato",
    "municipio",
    "metodo_retirada",
    "huella_publicacion",
    "sin_proyeccion",
    "red_ign_parciales",
    "aviso",
    "cruces",
}
CROSSING_KEYS = {"indicio", "origen", "ids_anteriores", "via", "km", "metros", "punto"}
REFERENCIA_CATASTRAL = re.compile(r"\b[0-9]{7}[A-Z]{2}[0-9]{4}[A-Z][0-9]{4}[A-Z]{2}\b")


def _w(
    *pieces: PieceWithdrawal,
    crossings: tuple[InfrastructureCrossing, ...] = (),
    unmapped: int = 0,
    record_id: str = "a" * 16,
) -> IndicioWithdrawal:
    return IndicioWithdrawal(record_id, tuple(pieces), crossings, unmapped)


def _piece(k: int, length: float, along: tuple[tuple[float, float], ...] = ()) -> PieceWithdrawal:
    return PieceWithdrawal(k, length, None, False, False, along)


def _distance_to_line(point: Sequence[float], line: Sequence[Sequence[float]]) -> float:
    best = math.inf
    for a, b in zip(line, line[1:], strict=False):
        dx, dy = b[0] - a[0], b[1] - a[1]
        span = dx * dx + dy * dy
        t = (
            0.0
            if span == 0
            else max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / span))
        )
        best = min(best, math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy))
    return best


def _no_op_sink(directory: Path) -> Any:
    class _Nothing:
        def write(self, crossings: Sequence[MunicipalInfrastructureCrossings]) -> int:
            return 0

    return _Nothing()


@pytest.fixture(scope="module")
def run(pipeline: dict[str, Path], tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:  # noqa: F811
    """Publicación con un cruce de 40 m en el centro del trozo de SOLAPE con más km (con eje) y
    otro de 40 m en el trozo 0 de SIN_EJE (sin eje), y su fichero interno."""
    base = tmp_path_factory.mktemp("h745")
    k, length = _best_piece(pipeline, SOLAPE)
    sin_eje = _piece_lengths(pipeline, SIN_EJE)
    crossings = {(SOLAPE, k): _middle(length, 40.0), (SIN_EJE, 0): _middle(sin_eje[0], 40.0)}
    signals = _infra_signals(pipeline, base / "senales", crossings)
    code, out, err = _publish(pipeline, base / "site", signals, cruces=base / "cruces")
    assert code == 0, err
    return {
        "base": base,
        "site": base / "site",
        "cruces": base / "cruces",
        "signals": signals,
        "out": out,
    }


def _document(run: dict[str, Any]) -> dict[str, Any]:
    document: dict[str, Any] = _load(run["cruces"] / f"{INE}.json")
    return document


# --- Criterios ------------------------------------------------------------------------------


def test_ca1_fichero_interno_con_un_elemento_por_cruce(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    run: dict[str, Any],
) -> None:
    """CA1. Dado un municipio publicado con un cruce que se recorta, cuando se ejecuta `publicar-discrepancias`, entonces se escribe `data/derived/cruces_infraestructura/interno/<ine>.json` (`formato: cruces_infraestructura@2`) con un elemento por cruce aplicado: `indicio` (id público del indicio, ADR 0044), `via` (`vp-…` o `null`), `km` (intervalos en metros sobre el eje, 2 decimales; `[]` sin eje), `metros` (la `length_m` del cruce) y `punto` (EPSG:25830, 2 decimales). Orden: el del informe, luego trozo y luego inicio del cruce."""
    document = _document(run)
    assert set(document) == FILE_KEYS
    assert document["formato"] == INFRASTRUCTURE_CROSSINGS_FORMAT == "cruces_infraestructura@2"
    assert document["municipio"] == INE and document["metodo_retirada"] == WITHDRAWAL_METHOD
    assert document["sin_proyeccion"] == 0
    found = document["cruces"]
    assert len(found) == 2 and all(set(c) == CROSSING_KEYS for c in found)
    ids = list(published["ids"].values())  # orden del informe
    assert [ids.index(c["indicio"]) for c in found] == sorted(
        ids.index(c["indicio"]) for c in found
    )
    by_id = {c["indicio"]: c for c in found}
    with_axis = by_id[published["ids"][_entry(pipeline, SOLAPE).record_id]]
    without_axis = by_id[published["ids"][_entry(pipeline, SIN_EJE).record_id]]
    assert re.fullmatch(r"vp-.+", with_axis["via"]) and with_axis["km"]
    assert without_axis["via"] is None and without_axis["km"] == []
    for item in found:
        assert item["metros"] == 40.0
        assert all(len(str(v).split(".")[-1]) <= 2 for v in item["punto"])
    # Con eje, el punto cae sobre la línea de un tramo del indicio y dentro de los km del cruce.
    entry = _entry(pipeline, SOLAPE)
    assert any(_distance_to_line(with_axis["punto"], s.line) < 0.05 for s in entry.stretches)
    [start, end] = max(with_axis["km"], key=lambda i: i[1] - i[0])
    assert 0 <= start < end


def test_ca1_valor_por_defecto_de_la_ruta() -> None:
    """CA1 (ruta). El fichero va a `data/derived/cruces_infraestructura/interno/<ine>.json`."""
    source = Path(cli_main.__file__).read_text(encoding="utf-8")
    assert 'Path("data/derived/cruces_infraestructura/interno")' in source


def test_ca2_indicio_retirado_entero_con_su_id_publico() -> None:
    """CA2. Dado un indicio retirado entero por sus cruces, entonces sus cruces también están en el fichero, con su id público."""
    entry = _synthetic_entry()
    every = _w(
        *(_piece(k, 400.0) for k in range(3)),
        crossings=tuple(
            InfrastructureCrossing(k, ((0.0, 1.0),), 400.0, p.km_intervals)
            for k, p in enumerate(entry.pieces)
        ),
    )
    assert not indicio_kept(entry, every)
    zone = MultiLineGeometry((((0.0, 0.0), (400.0, 0.0)),) * 3, 25830)
    records = crossing_records(
        [("a" * 16, "0123456789abcdef-2")], {"a" * 16: entry}, {"a" * 16: every}, {"a" * 16: zone}
    )
    assert [r.indicio_id for r in records] == ["0123456789abcdef-2"] * 3
    assert [r.km for r in records] == [pairs(p.km_intervals) for p in entry.pieces]


def test_ca3_ningun_valor_es_un_id_interno_ni_una_referencia(
    pipeline: dict[str, Path],  # noqa: F811
    run: dict[str, Any],
) -> None:
    """CA3. Ningún valor del fichero es un `record_id`, un id `ti-…`, una referencia catastral ni geometría de un polígono de planeamiento; un test lo comprueba sobre el fichero escrito con la fixture de #706."""
    text = (run["cruces"] / f"{INE}.json").read_text(encoding="utf-8")
    internal = GeoJsonDiscrepancyReportReader(pipeline["interno"]).get_report(INE)
    for record in internal.records:
        assert record.record_id not in text
    stretches = [
        s.stretch_id
        for i in [_entry(pipeline, SOLAPE), _entry(pipeline, SIN_EJE)]
        for s in i.stretches
    ]
    assert stretches and all(stretch_id not in text for stretch_id in stretches)
    assert "ti-" not in text and REFERENCIA_CATASTRAL.search(text) is None
    document = json.loads(text)
    # Lista cerrada de claves a todos los niveles: ninguna geometría ni polígono de planeamiento.
    assert set(document) == FILE_KEYS
    for item in document["cruces"]:
        assert set(item) == CROSSING_KEYS
        assert len(item["punto"]) == 2 and all(isinstance(v, float) for v in item["punto"])
        assert all(len(interval) == 2 for interval in item["km"])
    assert "coordinates" not in text and "poligono" not in text.lower()
    # El escritor rechaza un id interno aunque se lo pasen.
    bad = InfrastructureCrossingRecord("ti-" + "0" * 16, None, (), 30.0, (1.0, 2.0))
    sink = JsonInfrastructureCrossingSink(run["base"] / "rechazo")
    with pytest.raises(InfrastructureCrossingWriteError):
        sink.write([MunicipalInfrastructureCrossings(INE, WITHDRAWAL_METHOD, "0" * 64, 0, (bad,))])
    assert not (run["base"] / "rechazo").exists()


def test_ca4_sin_cruces_fichero_vacio_y_publicado_igual(
    pipeline: dict[str, Path],  # noqa: F811
    published: Any,  # noqa: F811
    run: dict[str, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA4. Sin cruces, el fichero se escribe con `cruces: []` y los ficheros de `site/datos/discrepancias/` salen byte a byte iguales que en `main` (oráculo con `git worktree` de `main` y `filecmp.dircmp`, como dice la lección «para el oráculo "igual que antes, byte a byte"» de LESSONS)."""
    # Sin cruces: el escenario base de #459 (sin señales de infraestructura).
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        assert _run(_publish_argv(pipeline, tmp_path / "site", cruces=tmp_path / "cruces")) == 0
    empty: dict[str, Any] = _load(tmp_path / "cruces" / f"{INE}.json")
    assert (
        empty["cruces"] == [] and empty["sin_proyeccion"] == 0 and empty["formato"].endswith("@2")
    )
    # El fichero no cambia lo publicado: igual que con un sink que no escribe nada (el caso de
    # uso sin sink es el de `main`), también con cruces que se recortan.
    monkeypatch.setattr(cli_main, "JsonInfrastructureCrossingSink", _no_op_sink)
    code, _, error = _publish(
        pipeline, tmp_path / "site_sin", run["signals"], cruces=tmp_path / "no"
    )
    assert code == 0, error
    assert not (tmp_path / "no").exists()
    monkeypatch.undo()
    comparison = filecmp.dircmp(run["site"], tmp_path / "site_sin")
    assert not comparison.diff_files and not comparison.left_only and not comparison.right_only
    sub = comparison.subdirs["discrepancias"]
    assert sub.common_files and not sub.diff_files
    assert (
        filecmp.cmpfiles(
            run["site"] / "discrepancias",
            tmp_path / "site_sin" / "discrepancias",
            sub.common_files,
            shallow=False,
        )[0]
        == sub.common_files
    )


def test_ca5_cruce_sin_proyeccion_solo_cuenta() -> None:
    """CA5. Los cruces «sin proyección» (CA13 de #706) no entran como cruces: solo su número, en `sin_proyeccion`."""
    entry = _synthetic_entry()
    off_axis = replace(
        entry,
        pieces=(
            replace(entry.pieces[0], km_intervals=(), reason="fuera_del_eje", stretch_id=None),
            replace(
                entry.pieces[1],
                km_intervals=k0(
                    (2000.0, 2100.0),
                ),
            ),  # no proyecta
            entry.pieces[2],
        ),
    )
    zone = MultiLineGeometry(
        (((0.0, 0.0), (400.0, 0.0)), ((400.0, 0.0), (600.0, 0.0)), ((600.0, 0.0), (1000.0, 0.0))),
        25830,
    )
    withdrawal = resolve_crossings(
        _w(
            _piece(0, 400.0, ((100.0, 150.0),)),
            _piece(1, 200.0, ((50.0, 100.0),)),
            _piece(2, 400.0),
        ),
        off_axis,
        zone,
    )
    ids = [("a" * 16, "0123456789abcdef")]
    result = municipal_crossings(
        INE, ids, {"a" * 16: off_axis}, {"a" * 16: withdrawal}, {"a" * 16: zone}, ()
    )
    assert result.crossings == () and result.unmapped == 2


def test_ca6_cruce_por_el_arranque_del_anillo_es_uno_con_el_punto_del_tramo_mas_largo() -> None:
    """CA6. Un cruce de un anillo que pasa por el arranque (dos intervalos `along`) es un solo elemento; su `punto` es el punto medio del intervalo más largo."""
    ring = ((0.0, 0.0), (100.0, 0.0), (100.0, 10.0), (0.0, 10.0), (0.0, 0.0))
    strip = Geometry(rings=(ring,), srid=25830)
    no_axis = replace(_synthetic_entry(), stretches=(), pieces=())
    along = ((0.0, 12.0), (200.0, 220.0))
    withdrawal = resolve_crossings(_w(_piece(0, 220.0, along)), no_axis, strip)
    [record] = crossing_records(
        [("a" * 16, "0123456789abcdef")],
        {"a" * 16: no_axis},
        {"a" * 16: withdrawal},
        {"a" * 16: strip},
    )
    assert record.length_m == 32.0 and record.km == () and record.route_id is None
    expected = point_along(indicio_pieces(strip)[0], 210.0)  # medio de (200, 220)
    assert record.point == (round(expected[0], 2) + 0.0, round(expected[1], 2) + 0.0)


def test_ca7_huella_de_la_publicacion(
    published: Any,  # noqa: F811
    run: dict[str, Any],
) -> None:
    """CA7. `huella_publicacion` es el sha256 de la lista canónica `[[tramo_id, huella_indicio@1], …]` (orden por `tramo_id`) de la colección que se escribe (`render`), calculada tras la marca de #735; un test comprueba que una marca de revisión o un retoque de texto no la cambian y que un cambio de km sí."""
    file = PublishedIndicioFileReader(run["site"]).read(INE)
    assert file is not None
    items = reviewable_indicios(file)
    assert _document(run)["huella_publicacion"] == publication_fingerprint(items)
    assert re.fullmatch(r"[0-9a-f]{64}", publication_fingerprint(items))
    assert publication_fingerprint(tuple(reversed(items))) == publication_fingerprint(items)
    # Una marca de revisión y un retoque de texto no entran en la huella.
    changed = []
    for feature in file.features:
        properties = dict(feature.properties)
        properties["revision"] = {"estado": "revisado"}
        for key, value in list(properties.items()):
            if isinstance(value, str) and key in {"titulo", "rotulo", "nombre"}:
                properties[key] = value + " (retocado)"
        changed.append(dataclasses.replace(feature, properties=properties))
    retouched = reviewable_indicios(dataclasses.replace(file, features=tuple(changed)))
    assert publication_fingerprint(retouched) == publication_fingerprint(items)
    # Un cambio de km sí.
    first = items[0]
    assert first.stretch.get("km_fin") is not None
    moved = dataclasses.replace(
        first,
        stretch={**first.stretch, "km_fin": float(first.stretch["km_fin"]) + 0.01},  # type: ignore[arg-type]
    )
    assert publication_fingerprint((moved, *items[1:])) != publication_fingerprint(items)


def test_ca8_todo_o_nada_y_fallo_del_fichero_interno(
    pipeline: dict[str, Path],  # noqa: F811
    run: dict[str, Any],
    tmp_path: Path,
) -> None:
    """CA8. Si falla un municipio, no se escribe ningún fichero interno (todo o nada, como la publicación). Si la publicación se escribe y el fichero interno no, el comando sale con 1 y un mensaje fijo sin rutas de `data/` ni valores."""
    # Un municipio que falla (sin fichero publicable) junto a uno bueno: no se escribe nada.
    code, _, err = _publish(
        pipeline,
        tmp_path / "site",
        run["signals"],
        cruces=tmp_path / "cruces",
        entrada=tmp_path / "vacio",
    )
    assert code == 1
    assert not (tmp_path / "cruces").exists() and not (tmp_path / "site").exists()
    # La publicación se escribe y el fichero interno no (el destino es un fichero).
    blocked = tmp_path / "bloqueado"
    blocked.write_text("no es un directorio", encoding="utf-8")
    code, out, err = _publish(pipeline, tmp_path / "site2", run["signals"], cruces=blocked)
    assert code == 1
    assert (tmp_path / "site2" / "discrepancias" / f"{INE}.geojson").is_file()
    assert "ERROR fichero interno de cruces con infraestructura: no se ha podido escribir" in err
    assert str(blocked) not in err and "data/" not in err and INE not in err.split("ERROR", 1)[-1]
    # Escritura en dos ficheros: si uno no es válido, el otro tampoco se escribe.
    good = MunicipalInfrastructureCrossings("28052", WITHDRAWAL_METHOD, "0" * 64, 0, ())
    bad = MunicipalInfrastructureCrossings("28043", WITHDRAWAL_METHOD, "no-hex", 0, ())
    sink = JsonInfrastructureCrossingSink(tmp_path / "dos")
    with pytest.raises(InfrastructureCrossingWriteError):
        sink.write([good, bad])
    assert not (tmp_path / "dos").exists()
    # Nunca bajo site/.
    with pytest.raises(InfrastructureCrossingWriteError):
        JsonInfrastructureCrossingSink(Path("site/datos/cruces")).write([good])


def test_ca9_el_lector_relee_lo_escrito_y_rechaza_lo_demas(
    published: Any,  # noqa: F811
    run: dict[str, Any],
    tmp_path: Path,
) -> None:
    """CA9. El lector (`InfrastructureCrossingSource`) relee lo escrito (ida y vuelta) y devuelve el `punto` en EPSG:4326 con 6 decimales; un fichero de otro formato o mal formado da un motivo fijo que nunca repite un valor."""
    document = _document(run)
    stored = JsonInfrastructureCrossingReader(run["cruces"]).read(INE)
    assert stored is not None
    assert stored.municipality_code == INE and stored.unmapped == 0
    assert stored.publication_fingerprint == document["huella_publicacion"]
    assert [c.indicio_id for c in stored.crossings] == [c["indicio"] for c in document["cruces"]]
    for item, raw in zip(stored.crossings, document["cruces"], strict=True):
        [expected] = to_lonlat(((raw["punto"][0], raw["punto"][1]),))
        assert item.lonlat == (expected[0], expected[1])
        assert -10 < item.lonlat[0] < 5 and 35 < item.lonlat[1] < 44.5
        assert all(len(str(v).split(".")[-1]) <= 6 for v in item.lonlat)
        assert item.km == tuple(tuple(i) for i in raw["km"]) and item.length_m == raw["metros"]
    assert JsonInfrastructureCrossingReader(run["cruces"]).read("28999") is None
    secret = "SECRETO-123"
    cases = {
        "otro_formato": {**document, "formato": f"cruces_infraestructura@9{secret}"},
        "otro_municipio": {**document, "municipio": "28999"},
        "sobra_clave": {**document, secret: 1},
        "tipo": {**document, "cruces": [{**document["cruces"][0], "metros": secret}]},
        "id_interno": {
            **document,
            "cruces": [{**document["cruces"][0], "indicio": "ti-" + secret}],
        },
    }
    for name, content in cases.items():
        folder = tmp_path / name
        folder.mkdir()
        (folder / f"{INE}.json").write_text(json.dumps(content), encoding="utf-8")
        with pytest.raises(InfrastructureCrossingFileError) as error:
            JsonInfrastructureCrossingReader(folder).read(INE)
        assert secret not in str(error.value) and INE not in str(error.value), name
        assert str(folder) not in str(error.value), name
    broken = tmp_path / "roto"
    broken.mkdir()
    (broken / f"{INE}.json").write_text("{" + secret, encoding="utf-8")
    with pytest.raises(InfrastructureCrossingFileError) as broken_error:
        JsonInfrastructureCrossingReader(broken).read(INE)
    assert secret not in str(broken_error.value)
