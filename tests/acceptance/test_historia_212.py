"""Historia #212: prioridad de red de un candidato a corte (conectividad).

Todo sintético y sin red: escenarios E1–E9 del Diseño §6 (`tests/network_priority_support.py`).
Los oráculos del Diseño se confirmaron en el Bloque 0 ejecutando el código de producción
(`build_network_graph` + `network_priority`); todos cuadran sin diferencias.
"""

import ast
import dataclasses
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.network_priority_files import (
    JsonNetworkPriorityReader,
    JsonNetworkPriorityWriter,
    report_to_json_text,
)
from parcel_intel.application.prioritize_candidates import PrioritizeCandidatesUseCase
from parcel_intel.cli import main
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.cut_candidate import CutCandidate
from parcel_intel.domain.network_priority import (
    MunicipalNetworkPriorityReport,
    NetworkPriority,
    NetworkTrailRef,
    build_network_graph,
    describe_priority,
    network_priority,
)
from parcel_intel.domain.trail import Trail
from parcel_intel.ports.errors import NetworkPriorityFileError
from tests import network_priority_support as s

pytestmark = pytest.mark.acceptance

SRC = Path(__file__).resolve().parents[2] / "src" / "parcel_intel"
REPO = SRC.parents[1]


def _compute(trails: list[Trail], candidate: CutCandidate) -> NetworkPriority:
    return network_priority(build_network_graph(trails, s.boundary()), candidate)


def _no_network(url: str, params: dict[str, str]) -> bytes:
    raise AssertionError("prioridad-red no debe llamar a la red")


def _use_case(tmp_path: Path, boundaries: Any | None = None) -> PrioritizeCandidatesUseCase:
    return main.build_network_priority_use_case(
        tmp_path / "candidatos",
        tmp_path / "derived",
        tmp_path / "salida",
        tmp_path / "raw",
        offline=True,
        ign_http_get=_no_network,
        boundaries=boundaries if boundaries is not None else s.Boundaries(),
    )


def _run(*argv: str) -> int:
    return int(main._prioridad_red(main._build_parser().parse_args(["prioridad-red", *argv])))


def _refs(priority: NetworkPriority) -> list[list[tuple[str, str]]]:
    return [[(t.source, t.trail_id) for t in part.trails] for part in priority.isolated_parts]


def test_ca1_union_unica_entre_dos_partes() -> None:
    """CA1. Dado un grafo de trazados donde el tramo del candidato es la única unión entre
    dos partes de la red pública, cuando se calcula su prioridad de red, entonces la
    puntuación es mayor que 0 y la evidencia lista los nodos y los tramos conectados que
    quedarían aislados."""
    priority = _compute(s.e1_trails(), s.candidate(s.vp1_stretch()))
    assert priority.outcome == "une_partes"
    assert priority.score == 2 and priority.score > 0
    assert [(w.key, w.weight, w.count) for w in priority.weights] == [("une_partes", 2, 1)]
    assert priority.main_part_length_m == 1560.0
    [part] = priority.isolated_parts
    assert part.length_m == 960.0
    assert part.has_exit and not part.dead_end
    assert _refs(priority) == [[("ign_red_transporte", "W"), ("via_pecuaria_oficial", "VP-1")]]
    assert part.nodes == ((-52.5, -0.91),)  # W no toca la frontera: solo el nodo de VP-1
    assert priority.discarded_parts == 0
    evidence = {m.name: m.value for m in priority.evidence}
    assert evidence == {
        "distancia_bloqueo_m": 11.18,
        "pieza_m": 5.0,
        "parte_minima_m": 25.0,
        "longitud_tramo_m": 160.0,
        "longitud_aislada_m": 960.0,
    }


def test_ca2_fondo_de_saco_suma_su_peso() -> None:
    """CA2. Dado un candidato cuyo tramo, de no poder usarse, deja un extremo de un trazado
    público sin salida (fondo de saco), cuando se calcula, entonces la evidencia recoge ese
    extremo y suma el peso de «fondo de saco»."""
    priority = _compute(s.e2_trails(), s.candidate(s.vp1_stretch()))
    assert priority.outcome == "une_partes"
    assert priority.score == 3
    assert [(w.key, w.weight, w.count) for w in priority.weights] == [
        ("une_partes", 2, 1),
        ("fondo_de_saco", 1, 1),
    ]
    assert priority.main_part_length_m == 960.0
    [part] = priority.isolated_parts
    assert part.length_m == 360.0
    assert part.dead_end and not part.has_exit
    assert part.nodes == ((52.5, -0.91),)  # el extremo que queda sin salida
    assert "1 sin otra salida (fondo de saco)" in describe_priority(priority)

    # Con E prolongado hasta el límite del término, el trozo tiene salida: sin fondo de saco.
    prolonged = _compute(s.e2_trails(prolonged=True), s.candidate(s.vp1_stretch()))
    assert prolonged.score == 2
    assert [w.key for w in prolonged.weights] == ["une_partes"]


def test_ca3_tramo_redundante_puntua_cero_con_alternativa() -> None:
    """CA3. Dado un candidato cuyo tramo es redundante (hay otro recorrido público
    alternativo entre sus extremos), cuando se calcula, entonces la puntuación es 0 y la
    evidencia dice que existe alternativa."""
    priority = _compute(s.e3_trails(), s.candidate(s.vp1_stretch()))
    assert priority.status == "calculada"
    assert priority.outcome == "alternativa"
    assert priority.score == 0
    assert priority.weights == () and priority.isolated_parts == ()
    assert "Hay otro recorrido público" in describe_priority(priority)


def test_ca4_sin_capa_es_sin_datos_con_motivo_y_no_frena_el_lote(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado un municipio sin capa de camino actual o de vías pecuarias, cuando se
    calcula, entonces la prioridad queda «sin datos» con su motivo, nunca 0, y no falla el
    lote."""
    s.write_candidates(tmp_path / "candidatos", [s.candidate(s.vp1_stretch())])
    # E7: sin fichero de camino actual (ni de asfaltado: la capa del IGN no existe).
    s.write_network(tmp_path / "derived", s.e1_trails(), skip=("camino_actual", "camino_asfaltado"))
    result = _use_case(tmp_path).execute("28043")
    assert result is not None
    assert result.status == "sin_datos"
    assert result.reason is not None and result.reason.startswith("sin capa de camino actual")
    [priority] = result.priorities
    assert priority.status == "sin_datos"
    assert priority.score is None and priority.outcome is None  # nunca 0
    assert priority.reason == result.reason
    assert (tmp_path / "salida" / "28043.json").is_file()  # se escribe igual

    # Sin vías pecuarias, el motivo lo dice.
    other = tmp_path / "otro"
    s.write_candidates(other / "candidatos", [s.candidate(s.vp1_stretch())])
    s.write_network(other / "derived", s.e1_trails(), skip=("vias_pecuarias",))
    reason = _use_case(other).execute("28043")
    assert reason is not None and reason.reason is not None
    assert reason.reason.startswith("sin capa de vías pecuarias")

    # En el lote: el municipio sin capa no es fallo (sale con 0) y lo informa.
    code = _run(
        "--municipio",
        "28043",
        "--entrada",
        str(tmp_path / "candidatos"),
        "--capas",
        str(tmp_path / "derived"),
        "--salida",
        str(tmp_path / "salida"),
        "--cache",
        str(tmp_path / "raw"),
        "--sin-red",
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "28043: sin datos (sin capa de camino actual" in out
    assert "1 candidatos sin prioridad" in out


def test_ca5_determinista_y_sin_depender_del_orden(tmp_path: Path) -> None:
    """CA5. Dadas las mismas entradas, cuando se calcula dos veces (y con el orden de
    entrada permutado), entonces el resultado, la evidencia y los pesos aplicados son
    idénticos."""
    first = s.candidate(s.vp1_stretch(), candidate_id="0000000000000001")
    second = s.candidate(s.vp1_stretch(one_side=True), candidate_id="0000000000000002")

    def run(root: Path, trails: list[Trail], candidates: list[CutCandidate]) -> bytes:
        s.write_candidates(root / "candidatos", candidates)
        s.write_network(root / "derived", trails)
        result = _use_case(root).execute("28043")
        assert result is not None
        return (root / "salida" / "28043.json").read_bytes()

    a = run(tmp_path / "a", s.e1_trails(), [first, second])
    b = run(tmp_path / "b", s.e1_trails(), [first, second])
    c = run(tmp_path / "c", list(reversed(s.e1_trails())), [second, first])
    assert a == b == c
    reports = [
        JsonNetworkPriorityReader(tmp_path / x / "salida").get_report("28043") for x in "abc"
    ]
    assert reports[0] == reports[1] == reports[2]
    assert _compute(s.e1_trails(), first) == _compute(list(reversed(s.e1_trails())), first)


def test_ca6_no_cambia_confianza_id_ni_huella() -> None:
    """CA6. Dado cualquier candidato, cuando se calcula su prioridad, entonces `confidence`,
    `candidate_id` y la huella de revisión (`candidate_sha256`) no cambian."""
    for trails, candidate in (
        (s.e1_trails(), s.candidate(s.vp1_stretch())),
        (s.e3_trails(), s.candidate(s.vp1_stretch())),
        (s.e5_trails(), s.e5_candidate()),
    ):
        before = (candidate.confidence, candidate.candidate_id, candidate_fingerprint(candidate))
        copy = dataclasses.replace(candidate)
        priority = _compute(trails, candidate)
        assert priority.candidate_id == candidate.candidate_id
        after = (candidate.confidence, candidate.candidate_id, candidate_fingerprint(candidate))
        assert after == before
        assert candidate == copy
    # La entidad del candidato no lleva ningún campo de prioridad.
    names = {f.name for f in dataclasses.fields(CutCandidate)}
    assert not [n for n in names if "prior" in n or "red" in n]


def _keys(node: object) -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            found.add(str(key))
            found |= _keys(value)
    elif isinstance(node, list):
        for item in node:
            found |= _keys(item)
    return found


def test_ca7_sin_titularidad_ni_referencias_ni_site(tmp_path: Path) -> None:
    """CA7. Dado el fichero interno de candidatos y el informe de prioridad, cuando se
    inspeccionan ambos, entonces no contienen ningún dato de titularidad, ni referencia
    catastral de finca, ni se escribe nada en `site/`."""
    reference = "99999A00100001"  # referencia sintética con prefijo 99999 (lección #96)
    catastro = s.candidate(
        s.on_grid(s.line_shape((-20.0, 500.0), (20.0, 500.0))),
        subject_kind=s.CATASTRO,
        subject_id=reference,
        candidate_id="00000000000000ca",
    )
    via = s.candidate(s.vp1_stretch(), candidate_id="00000000000000cb")
    candidates_path = s.write_candidates(tmp_path / "candidatos", [catastro, via])
    s.write_network(tmp_path / "derived", [*s.e1_trails(), *s.e5_trails()])
    site_before = s.tree_snapshot(REPO / "site")
    result = _use_case(tmp_path).execute("28043")
    assert result is not None
    assert s.tree_snapshot(REPO / "site") == site_before

    by_id = {p.candidate_id: p for p in result.priorities}
    assert by_id["00000000000000ca"].outcome == "une_partes"  # R1–R2: el sujeto no sale
    text = (tmp_path / "salida" / "28043.json").read_text(encoding="utf-8")
    assert reference not in text
    forbidden = ("titular", "propietari", "owner", "referencia", "catastral", "parcela", "nombre")
    for path in (tmp_path / "salida" / "28043.json", candidates_path):
        keys = {k.lower() for k in _keys(json.loads(path.read_text(encoding="utf-8")))}
        assert not [k for k in keys if any(word in k for word in forbidden)], path
    sources = {
        t.source for p in result.priorities for part in p.isolated_parts for t in part.trails
    }
    assert sources <= {"ign_red_transporte", "via_pecuaria_oficial"}
    with pytest.raises(ValueError):
        NetworkTrailRef("catastro_vt", reference)


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def test_ca8_capas_hexagonales() -> None:
    """CA8. Dado el dominio de la prioridad, cuando se ejecuta `lint-imports`, entonces el
    dominio solo usa stdlib y la aplicación solo importa `ports` y `domain`."""
    stdlib = set(sys.stdlib_module_names)
    domain = _imports(SRC / "domain" / "network_priority.py")
    assert domain
    for module in domain:
        assert module.startswith("parcel_intel.domain") or module.split(".")[0] in stdlib, module
    application = _imports(SRC / "application" / "prioritize_candidates.py")
    for module in application:
        assert (
            module.startswith(("parcel_intel.domain", "parcel_intel.ports"))
            or module.split(".")[0] in stdlib
        ), module
    for name in ("network_priority_sink.py", "network_priority_source.py"):
        for module in _imports(SRC / "ports" / name):
            assert module.startswith("parcel_intel.domain") or module == "typing", module


def test_ca9_franja_cubierta_por_un_solo_lado() -> None:
    """CA9. Dada una vía pecuaria en franja (polígono) cuyo tramo de candidato cubre **un
    solo lado** del pseudo-eje, cuando se calcula, entonces el resultado es el mismo que con
    el tramo en los dos lados: el otro lado del pseudo-eje queda bloqueado y no cuenta como
    alternativa (escenario E4 del Diseño)."""
    both = _compute(s.e1_trails(), s.candidate(s.vp1_stretch()))
    one = _compute(s.e1_trails(), s.candidate(s.vp1_stretch(one_side=True)))
    assert one.outcome == "une_partes"
    for field in dataclasses.fields(NetworkPriority):
        if field.name != "evidence":
            assert getattr(one, field.name) == getattr(both, field.name), field.name
    lengths = {m.name: m.value for m in one.evidence}
    assert lengths["longitud_tramo_m"] == 80.0
    assert {m.name: m.value for m in both.evidence} == {**lengths, "longitud_tramo_m": 160.0}


def test_ca10_sujeto_fuera_de_la_red_que_une_dos_caminos() -> None:
    """CA10. Dado un candidato cuyo trazado sujeto no está en las capas de red (p. ej.
    `planimetria_historica`) y cuyo tramo es lo único que une dos caminos del IGN, cuando se
    calcula, entonces el resultado es `une_partes` y ningún tramo de la evidencia es de una
    fuente distinta de `via_pecuaria_oficial` o `ign_red_transporte` (escenario E5)."""
    priority = _compute(s.e5_trails(), s.e5_candidate())
    assert priority.outcome == "une_partes"
    assert priority.score == 2
    assert priority.main_part_length_m == 980.0  # empate 980/980: principal R1 (menor clave)
    assert _refs(priority) == [[("ign_red_transporte", "R2")]]
    [part] = priority.isolated_parts
    assert part.has_exit
    assert {m.name: m.value for m in priority.evidence}["distancia_bloqueo_m"] == 40.311
    for refs in _refs(priority):
        assert {source for source, _ in refs} <= {"via_pecuaria_oficial", "ign_red_transporte"}


def test_ca11_camino_que_cruza_el_tramo_no_se_bloquea() -> None:
    """CA11. Dado un camino que cruza el tramo del candidato, cuando se calcula, entonces
    ese camino no se bloquea; la evidencia lista las dos mitades del trazado sujeto como
    partes aisladas del camino que cruza (escenario E6)."""
    priority = _compute(s.e6_trails(), s.candidate(s.vp1_stretch()))
    assert priority.outcome == "une_partes"
    assert priority.score == 2
    assert priority.main_part_length_m == 2000.0  # X entero: no se bloquea
    assert [p.length_m for p in priority.isolated_parts] == [1560.0, 960.0]
    assert all(p.has_exit for p in priority.isolated_parts)
    assert _refs(priority) == [
        [("ign_red_transporte", "E"), ("via_pecuaria_oficial", "VP-1")],
        [("ign_red_transporte", "W"), ("via_pecuaria_oficial", "VP-1")],
    ]
    assert not [r for refs in _refs(priority) for r in refs if r[1] == "X"]


def test_ca12_ida_y_vuelta_del_informe(tmp_path: Path) -> None:
    """CA12. Dado el informe de prioridad, cuando se escribe y se vuelve a leer, entonces el
    informe leído es igual al escrito; escribir, leer y volver a escribir da los mismos
    bytes; sin fichero el lector devuelve `None` y con un fichero roto lanza
    `NetworkPriorityFileError`."""
    s.write_candidates(
        tmp_path / "candidatos",
        [
            s.candidate(s.vp1_stretch(), candidate_id="0000000000000001"),
            s.candidate(s.vp1_stretch(one_side=True), candidate_id="0000000000000002"),
        ],
    )
    s.write_network(tmp_path / "derived", s.e2_trails())
    written = _use_case(tmp_path).execute("28043")
    assert written is not None
    reader = JsonNetworkPriorityReader(tmp_path / "salida")
    read = reader.get_report("28043")
    assert read == written
    first = (tmp_path / "salida" / "28043.json").read_bytes()
    assert isinstance(read, MunicipalNetworkPriorityReport)
    JsonNetworkPriorityWriter(tmp_path / "otra").write(read)
    assert (tmp_path / "otra" / "28043.json").read_bytes() == first
    assert first == report_to_json_text(written).encode("utf-8")

    assert reader.get_report("28013") is None
    (tmp_path / "salida" / "28013.json").write_text("{roto", encoding="utf-8")
    with pytest.raises(NetworkPriorityFileError):
        reader.get_report("28013")


def test_ca13_lote_con_fallo_y_sin_candidatos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA13. Dado `prioridad-red --municipio A --municipio B` donde A falla (fichero de
    candidatos roto) y B no tiene fichero de candidatos, cuando se ejecuta, entonces B se
    informa «sin candidatos» sin escribir nada, A sale como FALLO, el lote sigue y el
    comando sale con 1; sin `--municipio` ni `--ambito` sale con 1."""
    (tmp_path / "candidatos").mkdir()
    (tmp_path / "candidatos" / "28013.geojson").write_text("{roto", encoding="utf-8")
    code = _run(
        "--municipio",
        "28013",
        "--municipio",
        "28052",
        "--entrada",
        str(tmp_path / "candidatos"),
        "--capas",
        str(tmp_path / "derived"),
        "--salida",
        str(tmp_path / "salida"),
        "--cache",
        str(tmp_path / "raw"),
        "--sin-red",
    )
    captured = capsys.readouterr()
    assert code == 1
    assert "FALLO 28013: CutCandidateFileError" in captured.err
    assert "28052: sin candidatos" in captured.out
    assert not (tmp_path / "salida").exists()

    assert _run() == 1
    assert "--municipio" in capsys.readouterr().err


def test_ca14_no_toca_el_fichero_de_candidatos_ni_fuera_de_salida(tmp_path: Path) -> None:
    """CA14. Dado el fichero interno de candidatos de un municipio, cuando se ejecuta
    `prioridad-red`, entonces sus bytes no cambian (sha256 antes y después) y no se crea ni
    modifica ningún fichero fuera de `--salida`."""
    path = s.write_candidates(tmp_path / "candidatos", [s.candidate(s.vp1_stretch())])
    s.write_network(tmp_path / "derived", s.e1_trails())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    before = s.tree_snapshot(tmp_path)
    code = _run(
        "--municipio",
        "28043",
        "--entrada",
        str(tmp_path / "candidatos"),
        "--capas",
        str(tmp_path / "derived"),
        "--salida",
        str(tmp_path / "salida"),
        "--cache",
        str(tmp_path / "raw"),
        "--sin-red",
    )
    assert code == 0
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    after = s.tree_snapshot(tmp_path)
    created = {k: v for k, v in after.items() if before.get(k) != v}
    assert set(created) == {"salida/28043.json"}
    assert {k: v for k, v in after.items() if not k.startswith("salida/")} == before


def test_ca15_capa_de_vias_pecuarias_vacia_no_es_sin_datos(tmp_path: Path) -> None:
    """CA15. Dado un municipio con capa de vías pecuarias **vacía** (0 trazados, como
    Belmonte de Tajo) y capa de camino actual, cuando se calcula, entonces la prioridad se
    calcula con el camino actual (no es «sin datos»)."""
    s.write_candidates(tmp_path / "candidatos", [s.e5_candidate()])
    s.write_network(tmp_path / "derived", s.e5_trails())  # vías pecuarias: 0 trazados
    assert (
        json.loads(
            (tmp_path / "derived" / "vias_pecuarias" / "28043.geojson").read_text(encoding="utf-8")
        )["features"]
        == []
    )
    result = _use_case(tmp_path).execute("28043")
    assert result is not None
    assert result.status == "calculada"
    assert [(layer.source, layer.trail_count) for layer in result.layers] == [
        ("ign_red_transporte", 2),
        ("via_pecuaria_oficial", 0),
    ]
    [priority] = result.priorities
    assert priority == _compute(s.e5_trails(), s.e5_candidate())
