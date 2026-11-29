"""Historia #215: ordenar la cola de revisión por prioridad de red.

Sintético y sin red: candidatos y revisiones de `tests/fixtures/candidatos_revision/`; los
informes de prioridad se escriben en `tmp_path` con el escritor de #212.
"""

import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.application.list_candidate_reviews import ListCandidateReviewsUseCase
from parcel_intel.cli import main
from tests import priority_queue_support as ps
from tests.fixtures.candidatos_revision import generar

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "candidatos_revision"
INE = generar.INE
CANDIDATES = generar.candidates()
IDS = {role: candidate.candidate_id for role, candidate in CANDIDATES.items()}

# confianza: sin_revision .55, aprobado .5, caducado .5, propuesto .45, rechazado .4
KINDS = {
    "sin_revision": "dead",  # 3
    "propuesto": "dead",  # 3
    "aprobado": "joins",  # 2
    "caducado": "joins",  # 2
    "rechazado": "alt",  # 0
}


BASE_EXIT = 1  # la fixture de #168 trae una aprobación caducada y una revisión huérfana


class Dirs:
    def __init__(self, root: Path) -> None:
        self.curated = root / "curated"
        self.entrada = root / "candidatos"
        self.comparacion = root / "comparacion"
        self.prioridad = root / "prioridad"
        for name in ("curated", "candidatos", "comparacion"):
            shutil.copytree(FIXTURE / name, root / name)

    def write_priorities(self, kinds: dict[str, str]) -> None:
        ps.write(self.prioridad, ps.report(INE, {IDS[role]: kind for role, kind in kinds.items()}))


def _run(
    capsys: pytest.CaptureFixture[str],
    dirs: Dirs,
    *codes: str,
    with_priority: bool = True,
) -> tuple[int, str, str]:
    argv = ["revision-candidatos"]
    for code in codes or (INE,):
        argv += ["--municipio", code]
    argv += [
        "--curated",
        str(dirs.curated),
        "--entrada",
        str(dirs.entrada),
        "--comparacion",
        str(dirs.comparacion),
        "--prioridad",
        str(dirs.prioridad if with_priority else dirs.prioridad.parent / "no_existe"),
    ]
    args = main._build_parser().parse_args(argv)
    exit_code: int = args.func(args)
    captured = capsys.readouterr()
    return exit_code, captured.out, captured.err


def _order(out: str) -> list[str]:
    """candidate_id de las líneas de candidato, en el orden impreso."""
    return re.findall(r"^([0-9a-f]{16}) (?:propuesto|aprobado|rechazado|caducado) ", out, re.M)


def _line_of(out: str, candidate_id: str) -> str:
    lines = [line for line in out.splitlines() if line.startswith(candidate_id + " ")]
    assert len(lines) == 1, out
    return lines[0]


def test_ca1_orden_por_score_descendente(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un municipio con candidatos de distinta prioridad calculada, cuando se
    ejecuta `revision-candidatos`, entonces se listan por `score` descendente."""
    dirs = Dirs(tmp_path)
    dirs.write_priorities(KINDS)
    _, out, _ = _run(capsys, dirs)
    scores = [int(re.search(r"prioridad=(\d+)", _line_of(out, c)).group(1)) for c in _order(out)]  # type: ignore[union-attr]
    assert scores == sorted(scores, reverse=True)
    assert scores == [3, 3, 2, 2, 0]


def test_ca2_desempate_por_confianza_y_por_candidate_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado dos candidatos con igual prioridad, cuando se listan, entonces se desempata
    por `confidence` descendente y después por `candidate_id` ascendente (orden
    determinista, idéntico en dos ejecuciones)."""
    dirs = Dirs(tmp_path)
    dirs.write_priorities(KINDS)
    _, first, _ = _run(capsys, dirs)
    _, second, _ = _run(capsys, dirs)
    assert first == second
    tie_ids = sorted([IDS["aprobado"], IDS["caducado"]])  # confianza igual (0,5)
    assert _order(first) == [
        IDS["sin_revision"],  # 3, confianza 0,55
        IDS["propuesto"],  # 3, confianza 0,45
        *tie_ids,  # 2, misma confianza: por id
        IDS["rechazado"],  # 0
    ]


def test_ca3_linea_con_prioridad_resultado_pesos_y_evidencia(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un candidato con prioridad calculada, cuando se imprime, entonces su línea
    muestra junto al estado `prioridad=<score>`, el resultado y los pesos aplicados, y debajo
    la descripción de `describe_priority` y las mediciones de evidencia. No se imprimen
    `trail_id`, nodos ni procedencias."""
    dirs = Dirs(tmp_path)
    dirs.write_priorities(KINDS)
    _, out, _ = _run(capsys, dirs)
    line = _line_of(out, IDS["sin_revision"])
    assert "propuesto" in line
    assert "prioridad=3 resultado=une_partes pesos=une_partes*2,fondo_de_saco*1" in line
    lines = out.splitlines()
    detail = lines[lines.index(line) + 1 :][:6]
    assert "Orden de revisión, no es gravedad ni dictamen." in detail[0]
    assert detail[0].startswith("  ")
    assert any("distancia_bloqueo_m=5 m" in d for d in detail)
    alt = _line_of(out, IDS["rechazado"])
    assert "prioridad=0 resultado=alternativa" in alt
    for forbidden in ("sintetica-", "example.invalid", "(1.0, 2.0)", "VP-SINT", "trail_id"):
        assert forbidden not in out


def test_ca4_sin_prioridad_va_al_final_con_su_motivo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado un candidato sin prioridad calculable, cuando se lista, entonces va después
    de todos los que sí la tienen, en orden de `confidence` desc y `candidate_id` asc, marcado
    `prioridad=sin prioridad` con su motivo, y el listado no falla. Un score 0 sí es
    prioridad calculada."""
    dirs = Dirs(tmp_path)
    # (b) prioridad del candidato sin_datos; (c) candidato ausente del informe
    items = {IDS[r]: k for r, k in KINDS.items() if r not in ("caducado", "propuesto")}
    items[IDS["caducado"]] = "nodata"
    ps.write(dirs.prioridad, ps.report(INE, items))
    code, out, _ = _run(capsys, dirs)
    assert code == BASE_EXIT  # el listado no falla por la prioridad
    assert _order(out) == [
        IDS["sin_revision"],
        IDS["aprobado"],
        IDS["rechazado"],  # score 0: calculada
        IDS["caducado"],  # sin prioridad, confianza 0,5
        IDS["propuesto"],  # sin prioridad, confianza 0,45
    ]
    assert f"prioridad=sin prioridad ({ps.NO_DATA_REASON})" in _line_of(out, IDS["caducado"])
    assert "prioridad=sin prioridad (no consta en el informe de prioridad)" in _line_of(
        out, IDS["propuesto"]
    )
    assert "prioridad=0 " in _line_of(out, IDS["rechazado"])


def test_ca4_sin_fichero_y_informe_sin_datos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4 (a)(b). Sin fichero de prioridad del municipio, o con el informe `sin_datos`,
    todos salen `sin prioridad` con su motivo, por confianza desc e id asc, sin fallar."""
    dirs = Dirs(tmp_path)
    code, out, _ = _run(capsys, dirs)  # sin fichero
    assert code == BASE_EXIT
    assert out.count("prioridad=sin prioridad (sin fichero de prioridad)") == 5
    expected = [
        IDS["sin_revision"],
        *sorted([IDS["aprobado"], IDS["caducado"]]),
        IDS["propuesto"],
        IDS["rechazado"],
    ]
    assert _order(out) == expected
    ps.write(dirs.prioridad, ps.report_without_data(INE, list(IDS.values())))
    code, out, _ = _run(capsys, dirs)
    assert code == BASE_EXIT
    assert out.count(f"prioridad=sin prioridad ({ps.NO_DATA_REASON})") == 5
    assert _order(out) == expected


def test_ca5_fichero_roto_falla_el_municipio_sin_frenar_a_los_demas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un fichero de prioridad ilegible o con otro formato, cuando se lista,
    entonces ese municipio sale como `fallo` con el motivo y el código de salida es 1, sin
    frenar a los demás municipios."""
    dirs = Dirs(tmp_path)
    dirs.prioridad.mkdir()
    (dirs.prioridad / f"{INE}.json").write_text("{no es json", encoding="utf-8")
    code, out, err = _run(capsys, dirs, INE, "28013")
    assert code == 1
    assert f"municipio {INE}: fallo:" in err
    assert "sin fichero de prioridad" not in out
    assert "municipio 28013: sin candidatos" in out


def test_ca6_estados_huellas_y_resumen_no_dependen_de_la_prioridad(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dada la misma entrada con y sin fichero de prioridad, cuando se reconcilia,
    entonces los estados, la caducidad, las huérfanas, el código de salida, el resumen y la
    `huella=` de cada candidato son idénticos, y `state.candidates` conserva su orden."""
    dirs = Dirs(tmp_path)
    code_without, without, _ = _run(capsys, dirs)
    dirs.write_priorities(KINDS)
    code_with, with_, _ = _run(capsys, dirs)
    assert code_with == code_without

    def facts(out: str) -> dict[str, str]:
        found = {}
        for candidate_id in _order(out):
            line = _line_of(out, candidate_id)
            found[candidate_id] = re.sub(r" prioridad=.*$", "", line)
        return found

    assert facts(with_) == facts(without)
    assert all("huella=" in line for line in facts(with_).values())

    def summary(out: str) -> list[str]:
        return [
            re.sub(r" sin_prioridad=\d+", "", line)
            for line in out.splitlines()
            if line.startswith(("resumen", "huérfana", "municipio", "aviso"))
        ]

    assert summary(with_) == summary(without)
    # Y en el caso de uso, `state` es idéntico y conserva su orden.
    use_cases = []
    for with_port in (False, True):
        use_cases.append(
            main.build_candidate_review_use_case(
                dirs.curated, dirs.entrada, dirs.comparacion, dirs.prioridad if with_port else None
            )
        )
    (plain,) = use_cases[0].execute([INE])
    (ranked,) = use_cases[1].execute([INE])
    assert plain.state == ranked.state
    assert plain.state is not None
    ids = [c.candidate.candidate_id for c in plain.state.candidates]
    assert ids == sorted(ids)


def test_ca7_no_escribe_ni_publica_nada(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA7. Dado el listado, entonces no se escribe nada ni se publica: `publicar-candidatos`,
    `site/` y el fichero de candidatos no cambian, y la prioridad no aparece en ningún
    fichero publicado."""
    dirs = Dirs(tmp_path)
    dirs.write_priorities(KINDS)

    def snapshot() -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in sorted(tmp_path.rglob("*")) if p.is_file()}

    before = snapshot()
    _run(capsys, dirs)
    assert snapshot() == before
    # Nada de lo que publica `publicar-candidatos` conoce la prioridad.
    published = ROOT / "src" / "parcel_intel"
    for path in (
        published / "application" / "publish_candidates.py",
        published / "domain" / "published_candidate.py",
    ):
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            assert "network_priority" not in text and "NetworkPriority" not in text
    site = ROOT / "site"
    if site.is_dir():
        assert not any(
            "prioridad_red" in p.read_text(encoding="utf-8", errors="ignore")
            for p in site.rglob("*.geojson")
        )


def test_ca8_la_confianza_no_se_modifica(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado que `confidence` no se modifica, cuando se ordena, entonces el `confidence`
    de cada candidato sale igual que antes y solo se usa para desempatar."""
    dirs = Dirs(tmp_path)
    dirs.write_priorities(KINDS)
    (plain,) = main.build_candidate_review_use_case(
        dirs.curated, dirs.entrada, dirs.comparacion
    ).execute([INE])
    (ranked,) = main.build_candidate_review_use_case(
        dirs.curated, dirs.entrada, dirs.comparacion, dirs.prioridad
    ).execute([INE])
    assert plain.state is not None
    before = {c.candidate.candidate_id: c.candidate.confidence for c in plain.state.candidates}
    assert {i: c.confidence for i, c in {IDS[r]: CANDIDATES[r] for r in IDS}.items()} == before
    assert ranked.state is not None
    assert {c.candidate.candidate_id: c.candidate.confidence for c in ranked.state.candidates} == (
        before
    )
    # La prioridad manda sobre la confianza: el de menor confianza con score 3 va antes
    # que uno de mayor confianza con score 0 o 2.
    order = [c.candidate.candidate_id for c in ranked.ranked_candidates]
    assert order.index(IDS["propuesto"]) < order.index(IDS["aprobado"])


def test_ca9_sin_port_de_prioridad_se_comporta_como_antes(tmp_path: Path) -> None:
    """CA9. Dado un `ListCandidateReviewsUseCase` construido sin port de prioridad (como en
    los tests de #168), cuando se lista, entonces el comportamiento y el orden son los de
    antes (el port es opcional en el caso de uso; el composition root siempre lo inyecta)."""
    dirs = Dirs(tmp_path)
    use_case = main.build_candidate_review_use_case(dirs.curated, dirs.entrada, dirs.comparacion)
    assert isinstance(use_case, ListCandidateReviewsUseCase)
    (listing,) = use_case.execute([INE])
    assert listing.outcome == "listado"
    assert listing.priorities == {}
    assert listing.state is not None
    ids = [c.candidate.candidate_id for c in listing.state.candidates]
    assert ids == sorted(ids)
    # El composition root de `revision-candidatos` siempre inyecta el lector.
    source = (ROOT / "src" / "parcel_intel" / "cli" / "main.py").read_text(encoding="utf-8")
    assert "args.curated, args.entrada, args.comparacion, args.prioridad" in source
