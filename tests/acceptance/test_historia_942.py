"""Historia #942 — la preparación del backoffice lleva las decisiones trasladadas de `curated/`
(hija A de #941, ADR 0164).

Sintético: los paquetes de indicios son los de `tests/fixtures/backoffice_indicios/paquetes`, los
de candidatos salen del generador de #393 y los lectores de `curated/` son dobles en memoria con
los mismos tipos que devuelven los reales. El lado anterior de cada traslado es de otro criterio
(ids viejos que no están en el índice).
"""

import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.evidence_packages.deployment_directory import (
    FileBackofficeDeploymentDirectory,
)
from parcel_intel.application.assemble_backoffice_deployment import (
    AssembleBackofficeDeploymentUseCase,
    BackofficeTransferSources,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain import backoffice_transfers as domain
from parcel_intel.domain.backoffice_release import deployment_fingerprint
from parcel_intel.domain.candidate_review import CandidateReviewSet
from parcel_intel.domain.field_check import FieldCheckSet
from parcel_intel.domain.indicio_review import IndicioReviewSet
from parcel_intel.domain.review_transfer import ReviewTransfer
from parcel_intel.ports.errors import BackofficeDeploymentRejectedError
from tests.fixtures import backoffice_transfers as t
from tests.fixtures.backoffice.preparar import WORKER, clear_env, prepare, ready, tree

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
INDICIO_FIXTURE = REPO / "tests" / "fixtures" / "backoffice_indicios" / "paquetes"


@pytest.fixture(autouse=True)
def _sin_guarda(monkeypatch: pytest.MonkeyPatch) -> None:
    clear_env(monkeypatch)


def _sources(
    indicios: IndicioReviewSet | None = None,
    candidates: CandidateReviewSet | None = None,
    checks: FieldCheckSet | None = None,
) -> BackofficeTransferSources:
    return BackofficeTransferSources(
        t.IndicioSource(indicios or IndicioReviewSet()),
        t.CandidateSource(candidates or CandidateReviewSet()),
        t.CheckSource(checks or FieldCheckSet()),
    )


def _candidate_scenario(index: Path) -> tuple[CandidateReviewSet, str]:
    """Un rechazo sobre un id viejo que viaja al primer candidato del índice (sin calificativos)."""
    entry = json.loads(index.read_text(encoding="utf-8"))["candidatos"][0]
    transfers = (t.transfer("candidatos", t.CAND_OLD, t.SHA_OLD, entry["candidate_id"], t.SHA_NEW),)
    review = t.candidate_review(t.CAND_OLD, "rejected", t.SHA_OLD, "Luis", 3)
    return CandidateReviewSet(reviews=(review,), transfers=transfers), entry["candidate_id"]


def _layout(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> FileBackofficeDeploymentDirectory:
    """Paquetes de candidatos generados y de indicios de fixture en `tmp_path`."""
    ready(capsys, tmp_path, monkeypatch)
    shutil.copytree(INDICIO_FIXTURE / t.INE, tmp_path / "indicios" / t.INE)
    return FileBackofficeDeploymentDirectory(
        tmp_path / "paquetes",
        WORKER,
        tmp_path / "despliegue",
        tmp_path / "indicios",
        tmp_path / "franjas",
    )


def _arm(
    directory: FileBackofficeDeploymentDirectory, sources: BackofficeTransferSources | None
) -> object:
    return AssembleBackofficeDeploymentUseCase(directory, sources).execute((t.INE,), (t.INE,))


def _read(root: Path, collection: str) -> dict[str, object]:
    path = root / "public" / "traslados" / collection / f"{t.INE}.json"
    loaded: dict[str, object] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def test_ca1_el_directorio_lleva_las_copias_que_curated_traslada(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA1. Dado `curated/` con traslados (cadena A→B→C incluida y mismo id con huella nueva) y
    los índices de paquetes del despliegue, cuando corre `preparar-despliegue-backoffice` (y
    `armar-backoffice`), entonces el directorio armado tiene
    `public/traslados/<colección>/<ine>.json` (`traslados_backoffice@1`) con exactamente las
    copias que `transferred_*` de `curated/` llevan a un elemento presente en el índice. Cada
    copia lleva el id y la huella de destino, la revisora, la decisión, el instante, los
    calificativos y el origen raíz (id y huella). Las comprobaciones de campo van en `campo`."""
    directory = _layout(capsys, tmp_path, monkeypatch)
    review_set, checks = t.indicio_scenario()
    candidates, candidate_id = _candidate_scenario(tmp_path / "paquetes" / t.INE / "indice.json")
    result = AssembleBackofficeDeploymentUseCase(
        directory, _sources(review_set, candidates, checks)
    ).execute((t.INE,), (t.INE,))
    out = tmp_path / "despliegue"
    document = _read(out, "indicios")
    assert document["esquema"] == "traslados_backoffice@1"
    assert (document["municipio"], document["coleccion"]) == (t.INE, "indicios")
    expected = domain.carried_indicio_decisions(
        review_set, {t.TARGET, t.SAME_ID, t.SECOND, t.UNCOPIED}
    )
    assert (
        document["decisiones"]
        == domain.backoffice_transfers_document(
            domain.BackofficeTransfers("indicios", t.INE, expected, ())
        )["decisiones"]
    )
    by_id = {(d["id"], d["revisora"]): d for d in document["decisiones"]}  # type: ignore[attr-defined]
    chain = by_id[(t.TARGET, "Ana-Rev")]
    assert chain["origen"] == {"id": t.ORIGIN_A, "sha": t.SHA_OLD} and chain["sha"] == t.SHA_NEW
    assert chain["calificativos"] == ["estrechamiento_requiere_deslinde"]
    assert by_id[(t.SAME_ID, "ana-rev")]["origen"] == {"id": t.SAME_ID, "sha": t.SHA_OLD}
    assert [c["id"] for c in document["campo"]] == [t.TARGET]  # type: ignore[attr-defined]
    candidate_document = _read(out, "candidatos")
    assert candidate_document["campo"] == []
    shipped = candidate_document["decisiones"]
    assert isinstance(shipped, list) and len(shipped) == 1
    assert (shipped[0]["id"], shipped[0]["sha"], shipped[0]["decision"]) == (
        candidate_id,
        t.SHA_NEW,
        "rechazado",
    )
    assert (result.transferred_decisions, result.transferred_field_checks) == (4, 1)
    assert result.transfer_municipalities == 1


def test_ca2_otra_huella_se_escribe_y_sin_copias_no_hay_fichero(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA2. Una copia cuyo destino está en el índice con otra huella se escribe igual, con la
    huella de destino del traslado. Sin traslados en un municipio y una colección, o sin copias
    que lleguen a un elemento presente, no hay fichero."""
    directory = _layout(capsys, tmp_path, monkeypatch)
    review_set, _ = t.indicio_scenario()
    # El índice desplegado tiene la huella de SAME_ID del fixture, no `SHA_NEW`: se escribe igual.
    _arm(directory, _sources(review_set))
    out = tmp_path / "despliegue"
    shipped = {d["id"]: d["sha"] for d in _read(out, "indicios")["decisiones"]}  # type: ignore[attr-defined]
    assert shipped[t.SAME_ID] == t.SHA_NEW
    assert not (out / "public" / "traslados" / "candidatos").exists()
    # Sin traslados: ningún fichero ni directorio.
    _arm(directory, _sources())
    assert not (out / "public" / "traslados").exists()
    # Con traslados pero sin copias que lleguen a un elemento presente: tampoco.
    only_old = IndicioReviewSet(
        reviews=(t.indicio_review(t.ORIGIN_X, t.INDICIO_D, "approved", t.SHA_OTHER, "Luis", 1),),
        transfers=(t.transfer("indicios", t.ORIGIN_X, t.SHA_OLD, t.TARGET, t.SHA_NEW,
                              t.INDICIO_C, t.INDICIO_C),),
    )  # fmt: skip
    _arm(directory, _sources(only_old))
    assert not (out / "public" / "traslados").exists()


def _failing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sources: BackofficeTransferSources
) -> None:
    monkeypatch.setattr(cli, "_backoffice_transfer_sources", lambda _curated: sources)


def test_ca3_traslado_incoherente_falla_en_armado_con_mensaje_fijo(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3. Validez (CA8 de #941): un fichero de traslados mal formado (lector), o incoherente
    con el índice desplegado (`transfer_problem`: origen sin revisión ni comprobación, destino no
    presente salvo que sea origen de uno posterior, indicio de destino distinto, destino
    repetido), o una copia sin instante, hace fallar la preparación en la fase `armado` (sale con
    4). El mensaje es fijo, `FALLO armado: <N> problemas en traslados de <ine>`, sin ids, huellas
    ni alias. No se escribe nada y el despliegue anterior queda intacto."""
    ready(capsys, tmp_path, monkeypatch)
    code, _, err = prepare(capsys, tmp_path, "--curated", str(tmp_path / "curated"))
    assert code == 0, err
    previous = tree(tmp_path / "despliegue")
    indice = json.loads((tmp_path / "indicios" / t.INE / "indice.json").read_text("utf-8"))
    entry = indice["indicios"][0]
    target, indicio = entry["tramo_id"], entry["indicio"]

    def mk(origin: str, destination: str, source: str, wanted: str) -> ReviewTransfer:
        return t.transfer("indicios", origin, t.SHA_OLD, destination, t.SHA_NEW, source, wanted)

    bad_cases = {
        "origen sin revisión": IndicioReviewSet(
            transfers=(mk(t.ORIGIN_A, target, indicio, indicio),)
        ),
        "destino no presente": IndicioReviewSet(
            reviews=(t.indicio_review(t.ORIGIN_A, indicio, "rejected", t.SHA_OLD, "Luis", 1),),
            transfers=(mk(t.ORIGIN_A, t.ORIGIN_B, indicio, indicio),),
        ),
        "indicio distinto": IndicioReviewSet(
            reviews=(t.indicio_review(t.ORIGIN_A, indicio, "rejected", t.SHA_OLD, "Luis", 1),),
            transfers=(mk(t.ORIGIN_A, target, indicio, t.INDICIO_D),),
        ),
    }  # fmt: skip
    for name, review_set in bad_cases.items():
        _failing(tmp_path, monkeypatch, _sources(review_set))
        code, out, err = prepare(capsys, tmp_path, "--curated", str(tmp_path / "curated"))
        assert code == 4, name
        assert re.fullmatch(
            rf"FALLO armado: 1 problemas en traslados de {t.INE}\n"
            "El despliegue anterior queda intacto.\n",
            err,
        ), (name, err)
        for secret in (target, indicio, "Luis", t.SHA_OLD, t.SHA_NEW):
            assert secret not in err and secret not in out
        assert tree(tmp_path / "despliegue") == previous


def test_ca3_lector_ilegible_y_copia_invalida_fallan_con_mensaje_fijo(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA3 (fichero mal formado y copia sin instante), con `armar-backoffice` sobre el directorio
    real: `BackofficeDeploymentRejectedError` con mensajes fijos, sin ids ni alias."""
    from parcel_intel.ports.errors import IndicioReviewFileError

    directory = _layout(capsys, tmp_path, monkeypatch)

    class Broken:
        def reviews(self, municipality_code: str) -> IndicioReviewSet:
            raise IndicioReviewFileError("x.json", t.SHA_OLD)

    sources = BackofficeTransferSources(
        Broken(), t.CandidateSource(CandidateReviewSet()), t.CheckSource(FieldCheckSet())
    )
    with pytest.raises(BackofficeDeploymentRejectedError) as error:
        _arm(directory, sources)
    assert error.value.problems == (f"traslados {t.INE}/indicios: {domain.UNREADABLE}",)
    # Una copia sin instante: `reviewed_at` a `None` a mano (el constructor no lo admite).
    review_set, _ = t.indicio_scenario()
    object.__setattr__(review_set.reviews[0], "reviewed_at", None)
    with pytest.raises(BackofficeDeploymentRejectedError) as error:
        _arm(directory, _sources(review_set))
    assert error.value.problems == (f"traslados {t.INE}/indicios: {domain.BAD_COPY}",)
    assert not (tmp_path / "despliegue").exists()


def test_ca4_la_barrera_corre_antes_de_escribir(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA4. Barrera antes de escribir (`backoffice_transfers_problems`): lista blanca exacta de
    claves y tipos, ids según la colección, huellas de 64 hex, alias con el patrón de
    `human_review`, decisión y calificativos de listas cerradas, instantes
    `AAAA-MM-DDTHH:MM:SSZ`, ningún `@` fuera de `esquema`, ninguna referencia catastral ni
    localizador, y como mucho 2.000.000 bytes. Los mensajes nombran la ruta de claves, nunca el
    valor."""
    directory = _layout(capsys, tmp_path, monkeypatch)
    review_set, _ = t.indicio_scenario()
    monkeypatch.setattr(domain, "BACKOFFICE_TRANSFERS_MAX_BYTES", 100)
    with pytest.raises(BackofficeDeploymentRejectedError) as error:
        _arm(directory, _sources(review_set))
    (problem,) = error.value.problems
    assert problem.startswith(f"traslados {t.INE}/indicios: $: pesa ")
    assert not (tmp_path / "despliegue").exists()
    monkeypatch.undo()
    document = domain.backoffice_transfers_document(
        domain.BackofficeTransfers(
            "indicios", t.INE, domain.carried_indicio_decisions(review_set, {t.TARGET}), ()
        )
    )
    assert domain.backoffice_transfers_problems(document) == []
    document["decisiones"][0]["revisora"] = "x@y.es"  # type: ignore[index]
    document["decisiones"][0]["nota"] = "texto"  # type: ignore[index]
    found = domain.backoffice_transfers_problems(document)
    assert "$.decisiones[0].nota: clave no permitida" in found
    assert all("x@y.es" not in p for p in found)


def test_ca5_ruta_reservada_origen_limpio_y_salida_solo_con_recuentos(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA5. El Worker no sirve `/traslados/…` al navegador: `rutas.js` la reserva (404 tras
    Access, como `/avisos`), y `source_problems` rechaza unos activos de origen que ya traigan
    `public/traslados`. Nada va a `site/`. La salida del comando solo da recuentos
    (`traslados: <d> decisiones y <c> comprobaciones en <m> municipios`)."""
    rutas = (WORKER / "src" / "rutas.js").read_text(encoding="utf-8")
    assert 'RESERVADAS = Object.freeze(["/avisos", "/dossier", "/traslados"])' in rutas
    worker = tmp_path / "worker"
    shutil.copytree(WORKER, worker, ignore=shutil.ignore_patterns("node_modules", ".wrangler"))
    traslados = worker / "public" / "traslados"
    traslados.mkdir()
    assert FileBackofficeDeploymentDirectory(
        tmp_path / "p", worker, tmp_path / "salida"
    ).source_problems() == ("public/traslados: los activos de origen no pueden traer traslados",)
    assert not (REPO / "site" / "datos" / "traslados").exists()
    # La salida del comando: solo recuentos.
    ready(capsys, tmp_path, monkeypatch)
    code, _, _ = prepare(capsys, tmp_path, "--curated", str(tmp_path / "curated"))
    assert code == 0
    indice = json.loads((tmp_path / "indicios" / t.INE / "indice.json").read_text("utf-8"))
    entry = indice["indicios"][0]
    review = t.indicio_review(t.ORIGIN_A, entry["indicio"], "rejected", t.SHA_OLD, "Luis", 1)
    moved = t.transfer("indicios", t.ORIGIN_A, t.SHA_OLD, entry["tramo_id"], t.SHA_NEW,
                       entry["indicio"], entry["indicio"])  # fmt: skip
    _failing(tmp_path, monkeypatch, _sources(IndicioReviewSet((review,), transfers=(moved,))))
    code, out, err = prepare(capsys, tmp_path, "--curated", str(tmp_path / "curated"))
    assert code == 0, err
    assert "traslados: 1 decisiones y 0 comprobaciones en 1 municipios\n" in out
    assert "Luis" not in out and entry["tramo_id"] not in out and t.SHA_NEW not in out


def test_ca6_reproducible_y_la_huella_cambia_solo_con_los_traslados(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA6. Reproducible: mismos ficheros, mismos bytes. La huella `huella_despliegue@1` cambia
    si cambian los traslados y no cambia en lo demás. Los paquetes y los índices salen byte a
    byte iguales."""
    directory = _layout(capsys, tmp_path, monkeypatch)
    review_set, checks = t.indicio_scenario()
    out = tmp_path / "despliegue"

    def run(sources: BackofficeTransferSources | None) -> tuple[dict[str, bytes], str]:
        _arm(directory, sources)
        return tree(out), deployment_fingerprint(directory.assembled_file_digests())

    base_tree, base_fingerprint = run(None)
    first_tree, first_fingerprint = run(_sources(review_set, checks=checks))
    again_tree, again_fingerprint = run(_sources(review_set, checks=checks))
    assert first_tree == again_tree and first_fingerprint == again_fingerprint
    assert first_fingerprint != base_fingerprint
    added = set(first_tree) - set(base_tree)
    assert added == {"public/traslados/indicios/28043.json"}
    assert {k: v for k, v in first_tree.items() if k in base_tree} == base_tree
    # Un traslado distinto cambia la huella; sin ellos, vuelve a la de antes.
    fewer = IndicioReviewSet(review_set.reviews[:1], transfers=review_set.transfers[:2])
    _, other_fingerprint = run(_sources(fewer, checks=checks))
    assert other_fingerprint not in (base_fingerprint, first_fingerprint)
    assert run(None)[1] == base_fingerprint


@pytest.mark.integration
def test_ca7_con_curated_real_el_recuento_coincide_con_la_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA7. [integración] Con `curated/` real y los índices reales de los cinco municipios con
    traslados (`28013`, `28043`, `28052`, `28170`, `28180`), la preparación pasa, y el recuento
    de copias por municipio y colección coincide con el de copias que `revision-indicios` /
    `revision-candidatos` cuentan como trasladadas."""
    import os

    from parcel_intel.domain.candidate_review import transferred_candidate_reviews
    from parcel_intel.domain.indicio_review import transferred_indicio_reviews

    packages = Path(os.environ.get("H944_BACKOFFICE_DIR", REPO / "data" / "derived" / "backoffice"))
    codes = ("28013", "28043", "28052", "28170", "28180")
    if not all((packages / "paquetes" / c / "indice.json").is_file() for c in codes) or not all(
        (packages / "paquetes_indicios" / c / "indice.json").is_file() for c in codes
    ):
        pytest.skip("faltan los índices reales de los paquetes en data/derived/backoffice/")
    curated = REPO / "curated"
    # `tests/conftest.py` oculta los traslados reales del repo (`_sin_traslados_del_repo`): aquí se
    # necesitan, así que se restaura el lector original (el que envuelve el guardián).
    from parcel_intel.adapters.curated_candidates import transfers as transfer_files

    wrapper = transfer_files._read_files
    if wrapper.__closure__:
        monkeypatch.setattr(transfer_files, "_read_files", wrapper.__closure__[0].cell_contents)
    sources = cli._backoffice_transfer_sources(curated)
    total = 0
    for code in codes:
        for collection in ("indicios", "candidatos"):
            index = json.loads(
                (
                    packages
                    / ("paquetes_indicios" if collection == "indicios" else "paquetes")
                    / code
                    / "indice.json"
                ).read_text("utf-8")
            )
            present = set(domain.index_fingerprints(index, collection))
            if collection == "indicios":
                review_set = sources.indicios.reviews(code)
                wanted = sum(
                    len(pairs)
                    for target, pairs in transferred_indicio_reviews(review_set).items()
                    if target in present
                )
                got = len(domain.carried_indicio_decisions(review_set, present))
            else:
                candidate_set = sources.candidates.reviews(code)
                wanted = sum(
                    len(pairs)
                    for target, pairs in transferred_candidate_reviews(candidate_set).items()
                    if target in present
                )
                got = len(domain.carried_candidate_decisions(candidate_set, present))
            assert got == wanted, (code, collection)
            total += got
            print(code, collection, got)
    print("total", total)
    assert total > 0, "el recuento no puede ser 0 con los traslados reales"
