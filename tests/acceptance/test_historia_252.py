"""Historia #252: observaciones por vuelo y cálculo del intervalo de desaparición
(dominio, lector y listado). ADR 0063.

Entradas SINTÉTICAS: `tests/fixtures/candidatos_publicar/` (candidatos, revisión y manifiesto
de #172) y `tests/fixtures/candidatos_observaciones/` (observaciones, ver su LEEME.md).
El candidato `cb30d538bb5ea601` (`aprobado`) tiene la serie OLISTAT, 2006, 2017, 2023.
"""

import dataclasses
import json
import shutil
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.comparison_files import JsonComparisonManifestReader
from parcel_intel.adapters.curated_candidates import CuratedYearObservationFiles
from parcel_intel.cli import main
from parcel_intel.domain.comparison_image import FLIGHTS, attribution_for
from parcel_intel.domain.disappearance import (
    DisappearanceInterval,
    DisappearanceResult,
    Inconclusive,
    NoChange,
    NotObserved,
    ObservationState,
    SeriesEntry,
    SeriesImage,
    YearObservation,
    comparison_series,
    compute_interval,
    period_years,
    series_fingerprint,
)
from parcel_intel.domain.orthophoto import HistoricalVintage
from parcel_intel.ports.errors import YearObservationFileError
from tests.fixtures.candidatos_observaciones import generar as obs_fixture
from tests.fixtures.candidatos_publicar import generar as publicar
from tests.fixtures.candidatos_publicar import generar_idem
from tests.fixtures.candidatos_revision import generar as revision

pytestmark = pytest.mark.acceptance

INE = revision.INE
APPROVED = revision.candidates()["aprobado"]
APPROVED_ID = APPROVED.candidate_id
WHEN = datetime(2026, 11, 28, tzinfo=UTC)
SECRET = "valor-secreto-rechazado"
ROOT = Path(__file__).resolve().parents[2]


def entry(vintage: HistoricalVintage) -> SeriesEntry:
    flight = FLIGHTS[vintage]
    start, end = period_years(flight.period)
    images = (SeriesImage(0, "https://ejemplo.invalido/0", "3" * 64),)
    return SeriesEntry(
        vintage, "franja", flight.period, start, end, attribution_for(vintage), images,
        series_fingerprint(vintage, images),
    )  # fmt: skip


def observed(vintage: HistoricalVintage, state: ObservationState) -> YearObservation:
    return YearObservation(
        APPROVED_ID,
        vintage,
        state,
        "revisora-sintetica",
        WHEN,
        "a" * 64,
    )


SYNTHETIC = tuple(entry(v) for v in ("SIGPAC", 2006, 2009, 2011, 2014, 2023))


def compute(
    states: dict[HistoricalVintage, ObservationState],
    series: tuple[SeriesEntry, ...] = SYNTHETIC,
) -> DisappearanceResult:
    return compute_interval(series, [observed(v, s) for v, s in states.items()])


def test_ca1_intervalo_de_la_serie_sintetica() -> None:
    """CA1. Dada una serie sintética de vuelos SIGPAC (1997-2003), 2006, 2009, 2011, 2014 y
    2023 con observaciones «visible» en SIGPAC, 2006 y 2009 y «no visible» en 2011, 2014 y
    2023, cuando se calcula el intervalo, entonces es «visible en 2009, no visible en 2011»
    (`desde_ano` 2009, `hasta_ano` 2011) y cada extremo lleva su vuelo, franja, periodo,
    atribución, URL por ventana y huella."""
    result = compute(
        {"SIGPAC": "visible", 2006: "visible", 2009: "visible",
         2011: "no_visible", 2014: "no_visible", 2023: "no_visible"}
    )  # fmt: skip
    assert isinstance(result, DisappearanceInterval)
    assert (result.from_year, result.to_year) == (2009, 2011)
    for end, vintage in ((result.visible, 2009), (result.not_visible, 2011)):
        assert end.entry.vintage == vintage
        assert end.entry.slot and end.entry.period == str(vintage)
        assert end.entry.attribution.startswith("Obra derivada de ")
        assert end.entry.images[0].url and len(end.entry.fingerprint) == 64


def test_ca2_vuelo_sin_observar_entre_a_y_b_es_no_concluyente() -> None:
    """CA2. Dada una serie con un vuelo entre A y B sin observación, cuando se calcula,
    entonces el resultado es «no concluyente» con motivo `ano_sin_observar`, no un
    intervalo más ancho."""
    result = compute({2006: "visible", 2009: "visible", 2014: "no_visible"})
    assert result == Inconclusive("ano_sin_observar")


def test_ca3_resultados_sin_intervalo() -> None:
    """CA3. Dado un tramo siempre «visible», siempre «no visible», con una sola observación
    concluyente o con «no visible» seguido de «visible», cuando se calcula, entonces el
    resultado es respectivamente `sin_cambio`, `no_visible_en_toda_la_serie`, no concluyente
    `una_sola_observacion` y no concluyente `reaparece`. Sin ninguna observación:
    `sin_observaciones`. Solo con «no concluyente»: no concluyente
    `sin_observaciones_concluyentes`."""
    all_vintages: list[HistoricalVintage] = [e.vintage for e in SYNTHETIC]
    assert compute(dict.fromkeys(all_vintages, "visible")) == NoChange("sin_cambio")
    assert compute(dict.fromkeys(all_vintages, "no_visible")) == NoChange(
        "no_visible_en_toda_la_serie"
    )
    assert compute({2006: "visible"}) == Inconclusive("una_sola_observacion")
    assert compute({2006: "no_visible", 2009: "visible"}) == Inconclusive("reaparece")
    assert compute({}) == NotObserved()
    assert compute({2006: "no_concluyente"}) == Inconclusive("sin_observaciones_concluyentes")


def test_ca4_no_concluyente_cuenta_como_sin_observar() -> None:
    """CA4. Dada una observación `no_concluyente`, cuando se calcula, entonces ese vuelo
    cuenta como sin observar (CA2), nunca como «no visible»."""
    result = compute({2006: "visible", 2009: "no_concluyente", 2011: "no_visible"})
    assert result == Inconclusive("ano_sin_observar")
    assert compute({2006: "visible", 2009: "no_concluyente"}) == Inconclusive(
        "una_sola_observacion"
    )


def test_ca5_periodos_solapados() -> None:
    """CA5. Dados dos vuelos consecutivos de la serie cuyos periodos se solapan (OLISTAT
    1997-1999 visible y SIGPAC 1997-2003 no visible), cuando se calcula, entonces el
    resultado es no concluyente `periodos_solapados`."""
    series = (entry("OLISTAT"), entry("SIGPAC"))
    result = compute({"OLISTAT": "visible", "SIGPAC": "no_visible"}, series)
    assert result == Inconclusive("periodos_solapados")


def test_ca6_fixture_real_del_candidato_aprobado() -> None:
    """CA6. Dado el manifiesto de `tests/fixtures/candidatos_publicar/` y el candidato
    `cb30d538bb5ea601` (serie OLISTAT, 2006, 2017, 2023) con OLISTAT y 2006 «visible» y 2017
    y 2023 «no visible», cuando se calcula, entonces el intervalo es `desde_ano` 2006,
    `hasta_ano` 2017; con OLISTAT «visible» y 2006, 2017 y 2023 «no visible», es
    `desde_ano` 1997 (inicio del periodo 1997-1999), `hasta_ano` 2006."""
    assert APPROVED_ID == "cb30d538bb5ea601"
    fingerprints = obs_fixture.fingerprints()
    manifest = JsonComparisonManifestReader(publicar.DIRECTORY / "comparacion")
    found = manifest.get_manifest(INE)
    assert found is not None
    comparison = found.stretch(APPROVED_ID)
    assert comparison is not None
    series = comparison_series(APPROVED.stretch, comparison)
    assert [str(e.vintage) for e in series] == ["OLISTAT", "2006", "2017", "2023"]

    def run(states: tuple[ObservationState, ...]) -> Any:
        observations = [
            dataclasses.replace(observed(e.vintage, s), image_sha256=fingerprints[e.vintage])
            for e, s in zip(series, states, strict=True)
        ]
        return compute_interval(series, observations)

    first = run(("visible", "visible", "no_visible", "no_visible"))
    assert (first.from_year, first.to_year) == (2006, 2017)
    second = run(("visible", "no_visible", "no_visible", "no_visible"))
    assert (second.from_year, second.to_year) == (1997, 2006)


def test_ca7_huella_de_un_tramo_con_dos_ventanas() -> None:
    """CA7. Dado un tramo con dos ventanas y un vuelo con imagen solo en una de ellas,
    cuando se construye la serie, entonces la huella del vuelo cubre solo las imágenes que
    existen (con su índice de ventana) y cambiar el sha256 de cualquiera de ellas cambia la
    huella."""
    candidate = generar_idem.two_window_candidate()
    comparison = publicar.stretch_comparison(candidate)
    first, second = comparison.windows
    partial = dataclasses.replace(
        comparison,
        windows=(first, dataclasses.replace(second, images=second.images[1:])),
    )
    dropped = second.images[0].vintage
    full_entry = {e.vintage: e for e in comparison_series(candidate.stretch, comparison)}[dropped]
    part_entry = {e.vintage: e for e in comparison_series(candidate.stretch, partial)}[dropped]
    assert [i.window_index for i in full_entry.images] == [0, 1]
    assert [i.window_index for i in part_entry.images] == [0]
    assert full_entry.fingerprint != part_entry.fingerprint
    for position in (0, 1):
        window = comparison.windows[position]
        changed = dataclasses.replace(window.images[0], sha256="9" * 64)
        windows = list(comparison.windows)
        windows[position] = dataclasses.replace(window, images=(changed, *window.images[1:]))
        other = dataclasses.replace(comparison, windows=tuple(windows))
        again = {e.vintage: e for e in comparison_series(candidate.stretch, other)}[dropped]
        assert again.fingerprint != full_entry.fingerprint


def _document(**changes: object) -> dict[str, Any]:
    document = obs_fixture.observations_document()
    document["observaciones"][0].update(changes)
    return document


def _write(directory: Path, document: object) -> CuratedYearObservationFiles:
    target = directory / INE
    target.mkdir(parents=True, exist_ok=True)
    (target / "observaciones.json").write_text(json.dumps(document), encoding="utf-8")
    return CuratedYearObservationFiles(directory)


def test_ca8_lector_valida_el_fichero_entero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado `curated/candidatos/<ine>/observaciones.json` válido, cuando se lee, entonces
    da `YearObservation` del dominio. Si falta `reviewed_by`, `reviewed_at` (o no lleva zona
    horaria) o `imagen_sha256`; si hay una clave desconocida, un `estado` o `vuelo`
    desconocido, un par (`candidate_id`, `vuelo`) repetido, un `municipio` que no es el del
    directorio, o una `nota` con referencia catastral, localizador de parcela o palabra
    vetada, entonces se rechaza el fichero entero (`YearObservationFileError`) y ningún
    mensaje (stdout ni stderr) contiene el valor rechazado (centinela
    `valor-secreto-rechazado`, lección de #168). Sin fichero: `()`."""
    reader = _write(tmp_path / "bien", obs_fixture.observations_document())
    observations = reader.observations(INE)
    assert len(observations) == 4 and all(isinstance(o, YearObservation) for o in observations)
    assert CuratedYearObservationFiles(tmp_path / "nada").observations(INE) == ()

    def without(key: str) -> dict[str, Any]:
        document = _document()
        del document["observaciones"][0][key]
        return document

    repeated = obs_fixture.observations_document()
    repeated["observaciones"].append(dict(repeated["observaciones"][0]))
    invalid: list[dict[str, Any]] = [
        without("reviewed_by"),
        without("reviewed_at"),
        without("imagen_sha256"),
        _document(reviewed_at="2026-11-28T10:00:00"),
        _document(**{f"clave-{SECRET}": 1}),
        _document(estado=SECRET),
        _document(vuelo=SECRET),
        repeated,
        {**obs_fixture.observations_document(), "municipio": "28013"},
        _document(nota=f"{SECRET} 28043A00100001"),
        _document(nota=f"{SECRET} https://sede.invalido/?parcela=15"),
        _document(nota=f"{SECRET} del propietario"),
    ]
    for index, document in enumerate(invalid):
        bad = _write(tmp_path / f"mal{index}", document)
        with pytest.raises(YearObservationFileError) as caught:
            bad.observations(INE)
        out = capsys.readouterr()
        assert SECRET not in str(caught.value) + out.out + out.err, index


@dataclass
class Dirs:
    base: Path

    def __post_init__(self) -> None:
        self.curated = self.base / "curated"
        self.entrada = self.base / "candidatos"
        self.comparacion = self.base / "comparacion"
        (self.curated / INE).mkdir(parents=True)
        shutil.copy(publicar.DIRECTORY / "curated" / INE / "revision.json", self.curated / INE)
        shutil.copytree(publicar.DIRECTORY / "candidatos", self.entrada)
        shutil.copytree(publicar.DIRECTORY / "comparacion", self.comparacion)
        shutil.copy(
            obs_fixture.DIRECTORY / "curated" / INE / "observaciones.json", self.curated / INE
        )

    @property
    def observations(self) -> Path:
        return self.curated / INE / "observaciones.json"


def _run(capsys: pytest.CaptureFixture[str], dirs: Dirs, *codes: str) -> tuple[int, str, str]:
    argv = ["observaciones-candidatos"]
    for code in codes:
        argv += ["--municipio", code]
    argv += [
        "--curated", str(dirs.curated),
        "--entrada", str(dirs.entrada),
        "--comparacion", str(dirs.comparacion),
    ]  # fmt: skip
    args = main._build_parser().parse_args(argv)
    exit_code: int = args.func(args)
    captured = capsys.readouterr()
    return exit_code, captured.out, captured.err


def test_ca9_listado(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA9. Dado un municipio con candidatos, manifiesto y observaciones, cuando se ejecuta
    `observaciones-candidatos --municipio 28043`, entonces lista, por candidato, su estado de
    revisión, cada vuelo de su serie con franja, periodo, **huella actual** (la que se copia
    en `imagen_sha256`) y lo observado (o «sin observar»), y el resultado (intervalo, sin
    cambio o no concluyente con su motivo); después las observaciones caducadas y huérfanas
    y un resumen. No escribe nada."""
    dirs = Dirs(tmp_path)
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    code, out, err = _run(capsys, dirs, INE)
    assert code == 0, err
    assert f"{INE}: 5 candidatos; observaciones: 4 vigentes, 0 caducadas, 0 huérfanas" in out
    assert (
        f"{APPROVED_ID} aprobado: intervalo 2006 → 2017 (visible en 2006, no visible en 2017)"
        in out
    )
    fingerprints = obs_fixture.fingerprints()
    expected: tuple[tuple[HistoricalVintage, str], ...] = (
        ("OLISTAT", "visible"),
        (2006, "visible"),
        (2017, "no_visible"),
    )
    for vintage, line in expected:
        assert any(
            row.split()[:1] == [str(vintage)]
            and fingerprints[vintage] in row
            and row.endswith(line)
            for row in out.splitlines()
        ), vintage
    assert any(
        row.endswith("sin observar") or row.endswith("no_visible") for row in out.splitlines()
    )
    assert "sin observaciones" in out  # los demás candidatos
    assert "revisora-sintetica" not in out
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before


def test_ca10_caducadas_huerfanas_y_fallos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. Dada una observación cuya huella ya no es la actual (caducada) o cuyo candidato
    o vuelo ya no está en la serie (huérfana), cuando se ejecuta el comando, entonces la
    nombra por `candidate_id` y vuelo y sale con 1. Un municipio sin fichero de candidatos
    sale «sin candidatos» y no es fallo; un código no válido o un fichero no válido falla ese
    municipio (sin repetir el código) y el lote sigue."""
    dirs = Dirs(tmp_path)
    document = json.loads(dirs.observations.read_text(encoding="utf-8"))
    document["observaciones"][2]["imagen_sha256"] = "f" * 64  # 2017 caducada
    document["observaciones"].append(  # vuelo fuera de la serie del candidato
        {**document["observaciones"][0], "vuelo": "2011"}
    )
    document["observaciones"].append(  # candidato que no existe
        {**document["observaciones"][0], "candidate_id": "0" * 16}
    )
    dirs.observations.write_text(json.dumps(document), encoding="utf-8")
    code, out, _ = _run(capsys, dirs, INE)
    assert code == 1
    assert f"caducadas: {APPROVED_ID} 2017" in out
    assert f"{APPROVED_ID} 2011" in out and f"{'0' * 16} OLISTAT" in out

    (tmp_path / "curated" / "28013").mkdir()
    code, out, err = _run(capsys, Dirs(tmp_path / "otro"), "28013", "2804X", INE)
    assert code == 1
    assert "28013: sin candidatos" in out
    assert "2804X" not in err and "(no válido)" in err
    assert f"{INE}: 5 candidatos" in out  # el lote sigue

    broken = Dirs(tmp_path / "roto")
    broken.observations.write_text("{" + SECRET, encoding="utf-8")
    code, out, err = _run(capsys, broken, "28013", INE)
    assert code == 1 and SECRET not in out + err
    assert "28013: sin candidatos" in out or "28013" in err


def test_ca11_vuelos_nuevos_solo_cambian_datos() -> None:
    """CA11. Dado que la serie gana vuelos (p. ej. `CM_1975`, `CM_1991` de #208), cuando se
    añaden observaciones de esos vuelos, entonces el cálculo y el formato del fichero no
    cambian: el orden sale del periodo de `FLIGHTS`."""
    series = tuple(entry(v) for v in (2006, "CM_1991", "CM_1975"))
    series = tuple(sorted(series, key=lambda e: (e.start_year, e.end_year, str(e.vintage))))
    assert [str(e.vintage) for e in series] == ["CM_1975", "CM_1991", "2006"]
    result = compute({"CM_1975": "visible", "CM_1991": "visible", 2006: "no_visible"}, series)
    assert isinstance(result, DisappearanceInterval)
    assert (result.from_year, result.to_year) == (1991, 2006)
    document = _document(vuelo="CM_1975")
    reader = CuratedYearObservationFilesFrom(document)
    assert reader[0].vintage == "CM_1975"


def CuratedYearObservationFilesFrom(document: dict[str, Any]) -> tuple[YearObservation, ...]:
    from parcel_intel.adapters.curated_candidates import parse_observations

    return parse_observations(json.dumps(document), INE)


def test_ca12_sin_red_ni_llm_ni_base_y_documentado(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA12. El cálculo no usa red, LLM ni base de datos; `lint-imports`, `uv run mypy` y
    `ruff check .` en verde. El ADR del diseño de #210 existe en `docs/adr/` con el número
    siguiente libre; `CLAUDE.md` documenta `observaciones-candidatos` y el formato de
    `observaciones.json`."""

    def forbidden(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("observaciones-candidatos intentó usar red, base de datos o LLM")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(main, "get_connection", forbidden)
    monkeypatch.setattr(main, "DeepSeekAdapter", forbidden)
    code, _, err = _run(capsys, Dirs(tmp_path), INE)
    assert code == 0, err
    adrs = sorted((ROOT / "docs" / "adr").glob("0063-intervalo-de-desaparicion*.md"))
    assert len(adrs) == 1
    claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    assert "observaciones-candidatos" in claude and "observaciones.json" in claude
    assert "imagen_sha256" in claude
