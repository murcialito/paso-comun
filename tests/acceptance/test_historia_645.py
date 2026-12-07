"""Historia #645: medir la señal `barrera_osm` y usarla en `revision-candidatos`, apagada por
defecto (hija B2 de #622, ADR 0121 §10 y §11). Todo sintético y sin red."""

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.barrier_signal_files import JsonBarrierSignalWriter
from parcel_intel.cli import main
from parcel_intel.domain.barrier_signal import (
    BARRIER_SIGNAL_ACTIVE,
    BARRIER_SIGNAL_METHOD,
    BarrierReading,
    MunicipalBarrierReport,
    NearBarrier,
)
from parcel_intel.domain.network_priority import review_queue_key
from tests import barrier_signal_support as s
from tests.fixtures.backoffice import ayudantes as backoffice
from tests.fixtures.candidatos_revision import generar
from tests.medir_candidatos_support import escribir_candidatos, escribir_casos
from tests.medir_candidatos_support import medir as medir_candidatos

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "candidatos_revision"
INE = generar.INE
HIT_ID = "0123456789abcdef"  # el de la fixture de #111 (la `muestra` de sample_report)


@pytest.fixture(autouse=True)
def _fuera_de_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """Si un comando tuviera guarda de `CI`/`GITHUB_ACTIONS`, los tests no dependen de ella."""
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)


# ---------------------------------------------------------------- medir-barreras-osm


def _reading(
    candidate_id: str,
    status: str,
    confidence: float = 0.5,
    review: float | None = None,
    barriers: tuple[NearBarrier, ...] = (),
    reason: str | None = None,
) -> BarrierReading:
    return BarrierReading(
        candidate_id=candidate_id,
        status=status,  # type: ignore[arg-type]
        reason=reason,
        confidence=confidence,
        base_confidence=0.9,
        review_confidence=confidence if review is None else review,
        weight=0.3 if status == "con_barrera" else 0.0,
        barriers=barriers,
    )


def _write_signal(directory: Path, code: str, *readings: BarrierReading) -> None:
    JsonBarrierSignalWriter(directory).write(
        MunicipalBarrierReport(
            municipality_code=code,
            method=BARRIER_SIGNAL_METHOD,
            readings=tuple(readings),
            provenance=tuple(s.provenance(k) for k in ("gate", "fence")),
        )
    )


def _candidate_ids(entrada: Path, code: str = "28043") -> list[str]:
    from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateReader

    report = GeoJsonCutCandidateReader(entrada).get_report(code)
    assert report is not None
    return [c.candidate_id for c in report.candidates]


def _measure(
    tmp_path: Path, casos: Path, entrada: Path, barreras: Path, salida: Path | None = None
) -> tuple[int, Path]:
    salida = salida or tmp_path / "salida" / "barreras_osm.json"
    args = main._build_parser().parse_args(
        [
            "medir-barreras-osm",
            "--casos",
            str(casos),
            "--geometrias",
            str(tmp_path / "sin-geometrias"),
            "--entrada",
            str(entrada),
            "--barreras",
            str(barreras),
            "--salida",
            str(salida),
            "--sin-red",
        ]
    )
    code: int = args.func(args)
    return code, salida


def _prepare(tmp_path: Path, hit_with_barrier: bool = True) -> tuple[Path, Path, Path]:
    casos = escribir_casos(tmp_path / "validacion")
    entrada = tmp_path / "candidatos"
    escribir_candidatos(entrada)
    hit, miss = sorted(_candidate_ids(entrada), key=lambda i: i != HIT_ID)
    barreras = tmp_path / "barreras"
    near = (NearBarrier("gate", 4.0),)
    _write_signal(
        barreras,
        "28043",
        _reading(hit, "con_barrera" if hit_with_barrier else "sin_barrera", barriers=near),
        _reading(miss, "sin_barrera" if hit_with_barrier else "con_barrera"),
    )
    return casos, entrada, barreras


def _report(path: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def test_ca1_informe_agregado_con_todos_y_con_barrera(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1 (CA7 de #622). Dados un conjunto de casos fixture, ficheros de candidatos y ficheros
    de `barreras-osm-candidatos`, cuando se ejecuta `medir-barreras-osm`, entonces escribe
    `data/derived/validacion/barreras_osm.json` (por defecto) con: método `barrera_osm@1`,
    umbrales con `validados: false`, `congelado` y etiqueta como `medir-candidatos`, y dos
    bloques `todos` y `con_barrera`, cada uno con candidatos evaluables, aciertos y `precision`
    (cota inferior; `null` si no hay evaluables), más el recuento por `estado` y `mejora` =
    `con_barrera.evaluables ≥ 1` y `precision(con_barrera) > precision(todos)`. Solo agregados:
    ningún `candidate_id` ni id de caso. Imprime un resumen. Sin red."""
    parser = main._build_parser()
    default = parser.parse_args(["medir-barreras-osm"]).salida
    assert default == Path("data/derived/validacion/barreras_osm.json")

    casos, entrada, barreras = _prepare(tmp_path)
    code, salida = _measure(tmp_path, casos, entrada, barreras)
    out = capsys.readouterr().out
    assert code == 0
    report = _report(salida)
    assert report["metodo"] == "barrera_osm@1"
    assert report["umbrales"]["validados"] is False
    assert report["congelado"] is True
    assert report["etiqueta"] is not None
    assert report["todos"] == {"evaluables": 2, "aciertos": 1, "precision": 0.5, "cota": "inferior"}
    assert report["con_barrera"] == {
        "evaluables": 1,
        "aciertos": 1,
        "precision": 1.0,
        "cota": "inferior",
    }
    assert report["estados"] == {"con_barrera": 1, "sin_barrera": 1, "sin_datos": 0}
    assert report["mejora"] is True
    text = salida.read_text(encoding="utf-8")
    for identifier in _candidate_ids(entrada):
        assert identifier not in text
    assert "colmenar-con-candidato" not in text  # ningún id de caso
    assert "Mejora: sí" in out and str(salida) in out


def test_ca1_sin_barrera_evaluable_no_hay_mejora_y_precision_nula(tmp_path: Path) -> None:
    """CA1 (bordes). Sin candidatos `con_barrera` evaluables la precisión es `null` y `mejora`
    `false`; con la precisión del subconjunto igual o menor que la total, `mejora` es `false`."""
    casos, entrada, barreras = _prepare(tmp_path)
    ids = _candidate_ids(entrada)
    _write_signal(barreras, "28043", *(_reading(i, "sin_barrera") for i in ids))
    code, salida = _measure(tmp_path, casos, entrada, barreras)
    assert code == 0
    report = _report(salida)
    assert report["con_barrera"]["evaluables"] == 0
    assert report["con_barrera"]["precision"] is None
    assert report["mejora"] is False

    casos2, entrada2, barreras2 = _prepare(tmp_path / "otra", hit_with_barrier=False)
    code, salida2 = _measure(tmp_path / "otra", casos2, entrada2, barreras2)
    assert code == 0
    report2 = _report(salida2)
    assert report2["con_barrera"]["precision"] == 0.0
    assert report2["mejora"] is False


def test_ca1_no_toca_medicion_json(tmp_path: Path) -> None:
    """CA1 / fuera de alcance: `medicion.json` y `medir-candidatos` no cambian; la medición va a
    su propio fichero."""
    casos, entrada, barreras = _prepare(tmp_path)
    medicion = tmp_path / "salida" / "medicion.json"
    assert medir_candidatos(casos, entrada, medicion) == 0
    before = hashlib.sha256(medicion.read_bytes()).hexdigest()
    code, salida = _measure(tmp_path, casos, entrada, barreras, medicion.parent / "barreras.json")
    assert code == 0
    assert hashlib.sha256(medicion.read_bytes()).hexdigest() == before
    assert salida != medicion


def test_ca2_municipio_sin_fichero_cuenta_sin_datos_y_avisa(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Dado un municipio con candidatos y sin fichero de la señal, cuando se mide, entonces
    sus candidatos cuentan en `todos` y en `sin_datos`, nunca en `con_barrera`, y se avisa en
    stderr."""
    casos, entrada, _ = _prepare(tmp_path)
    code, salida = _measure(tmp_path, casos, entrada, tmp_path / "no-hay")
    captured = capsys.readouterr()
    assert code == 0
    report = _report(salida)
    assert report["todos"]["evaluables"] == 2
    assert report["con_barrera"]["evaluables"] == 0
    assert report["estados"] == {"con_barrera": 0, "sin_barrera": 0, "sin_datos": 2}
    assert report["mejora"] is False
    assert "AVISO 28043: sin fichero de la señal" in captured.err


def test_ca2_fichero_de_otro_conjunto_falla_sin_escribir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA2. Un fichero de la señal cuyo conjunto de `candidate_id` no es el del fichero de
    candidatos falla con «regenera con barreras-osm-candidatos» y sale con 1 sin escribir."""
    casos, entrada, barreras = _prepare(tmp_path)
    _write_signal(barreras, "28043", _reading("ffffffffffffffff", "con_barrera"))
    code, salida = _measure(tmp_path, casos, entrada, barreras)
    err = capsys.readouterr().err
    assert code == 1
    assert "regenera con barreras-osm-candidatos" in err
    assert not salida.exists()

    # Un fichero roto también falla sin escribir.
    (barreras / "28043.json").write_text("{roto", encoding="utf-8")
    code, salida = _measure(tmp_path, casos, entrada, barreras)
    assert code == 1
    assert not salida.exists()


# ---------------------------------------------------------------- revision-candidatos


class Dirs:
    def __init__(self, root: Path) -> None:
        self.curated = root / "curated"
        self.entrada = root / "candidatos"
        self.comparacion = root / "comparacion"
        self.barreras = root / "barreras"
        for name in ("curated", "candidatos", "comparacion"):
            shutil.copytree(FIXTURE / name, root / name)

    def write_signal(self, boosted: str | None = None) -> None:
        report = generar.report()
        readings = []
        for candidate in report.candidates:
            if candidate.candidate_id == boosted:
                readings.append(
                    _reading(
                        candidate.candidate_id,
                        "con_barrera",
                        confidence=candidate.confidence,
                        review=0.95,
                        barriers=(NearBarrier("gate", 4.0), NearBarrier("fence", 18.0)),
                    )
                )
            else:
                readings.append(
                    _reading(
                        candidate.candidate_id,
                        "sin_barrera",
                        confidence=candidate.confidence,
                    )
                )
        _write_signal(self.barreras, INE, *readings)


def _review(dirs: Dirs, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, str, str]:
    argv = [
        "revision-candidatos",
        "--municipio",
        INE,
        "--curated",
        str(dirs.curated),
        "--entrada",
        str(dirs.entrada),
        "--comparacion",
        str(dirs.comparacion),
        *extra,
    ]
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_ca3_apagada_misma_salida_y_no_lee_el_directorio(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado `BARRIER_SIGNAL_ACTIVE = False` (valor por defecto), cuando se ejecuta
    `revision-candidatos`, entonces su salida es idéntica byte a byte a la de antes de esta
    historia y no lee `data/derived/barreras_osm/` (test con el directorio sin crear y otro con
    un fichero roto: misma salida, sale con 0)."""
    assert BARRIER_SIGNAL_ACTIVE is False
    dirs = Dirs(tmp_path)
    shutil.rmtree(dirs.curated / INE)  # sin revisiones: ninguna caducada, el listado sale con 0
    reference = _review(dirs, capsys)  # sin la opción: lo de antes
    assert reference[0] == 0
    assert "barreras_osm" not in reference[1]

    sin_crear = _review(dirs, capsys, "--barreras", str(dirs.barreras))
    assert sin_crear == reference
    assert not dirs.barreras.exists()

    dirs.barreras.mkdir()
    (dirs.barreras / f"{INE}.json").write_text("{esto no es JSON", encoding="utf-8")
    roto = _review(dirs, capsys, "--barreras", str(dirs.barreras))
    assert roto == reference


def test_ca3_el_codigo_de_antes_no_tiene_lecturas_en_el_listado(tmp_path: Path) -> None:
    """CA3 (estructura). Sin la señal inyectada, el listado no trae lecturas ni motivos."""
    from parcel_intel.application.list_candidate_reviews import ListCandidateReviewsUseCase

    use_case = main.build_candidate_review_use_case(
        tmp_path / "curated", FIXTURE / "candidatos", FIXTURE / "comparacion"
    )
    assert isinstance(use_case, ListCandidateReviewsUseCase)
    (listing,) = use_case.execute([INE])
    assert listing.barrier_review == {} and listing.barrier_reasons == {}


def test_ca4_activada_linea_por_candidato_y_orden_por_confianza_de_revision(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Dado `BARRIER_SIGNAL_ACTIVE = True` (parcheado en el test), cuando se ejecuta
    `revision-candidatos --barreras data/derived/barreras_osm/interno`, entonces cada candidato
    añade una línea `  barreras_osm=<estado> confianza_revision=<x> barreras=<tipo>@<m>,…` (o
    `motivo=…`) y la cola se ordena con `review_queue_key(score, confianza_revision,
    candidate_id)`; sin fichero o con un candidato `sin_datos`, se usa `confidence`. Estados,
    huellas y caducidad no cambian. Un fichero roto falla el municipio (exit 1)."""
    dirs = Dirs(tmp_path)
    off = _review(dirs, capsys)
    boosted = generar.candidates()["propuesto"].candidate_id  # confianza 0.7: tercero sin la señal
    dirs.write_signal(boosted=boosted)
    monkeypatch.setattr(main, "BARRIER_SIGNAL_ACTIVE", True)

    code, out, _ = _review(dirs, capsys, "--barreras", str(dirs.barreras))
    assert code == off[0]
    lines = out.splitlines()
    ids = [line.split()[0] for line in lines if re.match(r"^[0-9a-f]{16} ", line)]
    assert ids[0] == boosted and ids != [
        line.split()[0] for line in off[1].splitlines() if re.match(r"^[0-9a-f]{16} ", line)
    ]
    expected = sorted(
        generar.candidates().values(),
        key=lambda c: review_queue_key(
            None, 0.95 if c.candidate_id == boosted else c.confidence, c.candidate_id
        ),
    )
    assert ids == [c.candidate_id for c in expected]
    index = lines.index(next(line for line in lines if line.startswith(boosted)))
    following = lines[index + 1 : index + 6]
    assert (
        "  barreras_osm=con_barrera confianza_revision=0.95 barreras=gate@4,fence@18" in following
    )
    assert sum(1 for line in lines if line.startswith("  barreras_osm=sin_barrera ")) == 4
    # Estados, huellas y resumen: igual que apagada.
    strip = re.compile(r"^  barreras_osm=.*\n", re.MULTILINE)
    assert strip.sub("", out + "\n").split() != []
    states = [line.split()[1:3] for line in lines if re.match(r"^[0-9a-f]{16} ", line)]
    states_off = [
        line.split()[1:3] for line in off[1].splitlines() if re.match(r"^[0-9a-f]{16} ", line)
    ]
    assert sorted(states) == sorted(states_off)

    # Sin fichero: motivo y se usa `confidence`.
    shutil.rmtree(dirs.barreras)
    code, out, _ = _review(dirs, capsys, "--barreras", str(dirs.barreras))
    assert code == off[0]
    assert out.count("  barreras_osm=sin_datos confianza_revision=") == 5
    assert out.count(" motivo=sin fichero de la señal") == 5
    ids_nofile = [line.split()[0] for line in out.splitlines() if re.match(r"^[0-9a-f]{16} ", line)]
    assert ids_nofile == [
        line.split()[0] for line in off[1].splitlines() if re.match(r"^[0-9a-f]{16} ", line)
    ]

    # Un fichero roto falla el municipio.
    dirs.barreras.mkdir()
    (dirs.barreras / f"{INE}.json").write_text("{roto", encoding="utf-8")
    code, _, err = _review(dirs, capsys, "--barreras", str(dirs.barreras))
    assert code == 1
    assert "no válido" in err


def test_ca5_paquete_evidencia_no_cambia_con_la_senal_encendida(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. `paquete-evidencia` y su índice no cambian en ningún caso (su orden sigue con
    `confidence`): test que compara bytes con `BARRIER_SIGNAL_ACTIVE` en `True` y en `False`."""
    outputs: dict[bool, dict[str, bytes]] = {}
    for active in (False, True):
        monkeypatch.setattr(main, "BARRIER_SIGNAL_ACTIVE", active)
        root = tmp_path / str(active)
        root.mkdir()
        code, _, err = backoffice.run(capsys, root)
        assert code == 0, err
        outputs[active] = {
            p.name: p.read_bytes() for p in sorted((root / "paquetes").rglob("*")) if p.is_file()
        }
    assert outputs[False], "el comando no escribió paquetes"
    assert outputs[False] == outputs[True]


def test_ca6_nota_medicion_en_el_adr() -> None:
    """CA6. El ADR de #622 recibe la nota «Medición»: resultado de la pasada local o
    `pendiente-local`; si `mejora` es `false`, consta que la señal queda desactivada. Activarla
    es una línea en una PR del fundador."""
    adr = next((ROOT / "docs" / "adr").glob("0121-*.md")).read_text(encoding="utf-8")
    section = adr.split("## Nota de #645", 1)[1]
    assert "Medición" in section
    # CA6: «resultado de la pasada local o `pendiente-local»; la pasada consta desde el 2026-12-07.
    assert "pendiente-local" in section or "pasada local del" in section
    assert "BARRIER_SIGNAL_ACTIVE" in section
    assert "desactivada" in section
    assert BARRIER_SIGNAL_ACTIVE is False  # la señal sigue apagada


def test_ca1_documentado_en_comandos() -> None:
    """Documentación: `medir-barreras-osm` y `--barreras` en docs/comandos.md."""
    text = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "medir-barreras-osm" in text
    assert re.search(r"revision-candidatos.*--barreras", text, re.DOTALL)


def test_la_medicion_no_toca_los_candidatos(tmp_path: Path) -> None:
    """Los candidatos no cambian al medir: el fichero de candidatos es el mismo byte a byte."""
    casos, entrada, barreras = _prepare(tmp_path)
    before = {p.name: p.read_bytes() for p in entrada.iterdir()}
    code, _ = _measure(tmp_path, casos, entrada, barreras)
    assert code == 0
    assert {p.name: p.read_bytes() for p in entrada.iterdir()} == before
