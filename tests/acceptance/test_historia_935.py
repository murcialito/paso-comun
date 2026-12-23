"""Historia #935 — las huérfanas anotadas en un traslado no bloquean la revisión de indicios
ni la exportación (ampliación de la enmienda de 2026-12-23 del ADR 0148). Datos sintéticos."""

import argparse
import dataclasses
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from parcel_intel.application.import_indicio_decisions import ImportIndicioDecisionsUseCase
from parcel_intel.application.list_candidate_reviews import MunicipalReviewListing
from parcel_intel.application.list_field_checks import MunicipalFieldCheckListing
from parcel_intel.cli import main as cli
from parcel_intel.domain.candidate_review import (
    TRANSITION,
    CandidateReview,
    CandidateReviewSet,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.field_check import FieldCheckSet, reconcile_field_checks
from parcel_intel.domain.indicio_review import IndicioReviewSet
from parcel_intel.domain.review_transfer import NoTransfer
from tests.application.test_import_indicio_decisions import (
    DOUBLE,
    _Exports,
    _prior,
    _Published,
    _Reviews,
    _Sink,
)
from tests.fixtures.backoffice_indicios.generar import write_published
from tests.fixtures.campo import INE
from tests.fixtures.candidatos_revision import generar as cand
from tests.fixtures.indicios_revision import (
    ID_A,
    INDICIO_AB,
    published_file,
    review_entry,
    reviewables,
    write_reviews,
)

pytestmark = pytest.mark.acceptance

GONE = "8888888888888888"
GONE2 = "9999999999999999"
GONE3 = "ffffffffffffffff"
OLD_INDICIO = "7777777777777777"


def _transfer_file(root: Path, collection: str, listed: dict[str, str]) -> None:
    directory = root / INE / "traslados"
    directory.mkdir(parents=True, exist_ok=True)
    document = {
        "metodo": "traslado_revision@1",
        "municipio": INE,
        "coleccion": collection,
        "fecha": "2026-12-23",
        "criterio_origen": "viejo",
        "criterio_destino": "nuevo",
        "umbral_solape": 0.5,
        "procedencia": {"commit_site_datos": None, "candidatos_anteriores": None},
        "traslados": [],
        "sin_traslado": [
            {"origen": origin, "motivo": reason, "relacionados": []}
            for origin, reason in listed.items()
        ],
    }
    (directory / "2026-12-23-prueba.json").write_text(json.dumps(document), encoding="utf-8")


def _run(capsys: pytest.CaptureFixture[str], tmp_path: Path, *extra: str) -> tuple[int, str, str]:
    write_published(tmp_path / "pub")
    argv = [
        "revision-indicios",
        "--publicado",
        str(tmp_path / "pub"),
        "--curated",
        str(tmp_path / "curated"),
        "--revisoras",
        str(tmp_path / "revisoras.json"),
        "--municipio",
        INE,
        *extra,
    ]
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _orphans(tmp_path: Path, *ids: str) -> None:
    write_reviews(
        tmp_path / "curated",
        "ana",
        [review_entry(i, OLD_INDICIO, "ana", sha="1" * 64) for i in ids],
    )


def test_ca1_huerfana_listada_en_sin_traslado_no_cuenta_para_el_fallo(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado un municipio con una revisión de indicio huérfana cuyo `tramo_id` es `origen` de
    un `sin_traslado` de un traslado vigente, cuando se ejecuta `revision-indicios`, entonces esa
    revisión no cuenta para el fallo y la salida termina en 0 si no hay otra causa."""
    _orphans(tmp_path, GONE)
    _transfer_file(tmp_path / "curated", "indicios", {GONE: "sin_pareja"})
    code, out, _ = _run(capsys, tmp_path)
    assert code == 0
    assert f"huérfana {GONE}" not in out


def test_ca2_huerfana_no_listada_sigue_fallando(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Dada una huérfana cuyo `tramo_id` no figura en ningún `sin_traslado`, cuando se
    ejecuta `revision-indicios`, entonces sale con 1."""
    _orphans(tmp_path, GONE, GONE2)
    _transfer_file(tmp_path / "curated", "indicios", {GONE: "sin_pareja"})
    code, out, _ = _run(capsys, tmp_path)
    assert code == 1
    assert f"huérfana {GONE2} ana motivo=indicio_retirado" in out


def test_ca3_salida_con_recuento_por_motivo_sin_ids_ni_revisoras(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. La salida informa aparte de las listadas con su recuento por motivo de `sin_traslado`
    (una línea por municipio), sin ids de tramo ni nombres de revisora en esa línea. La línea
    `resumen` separa `huerfanas` (bloqueantes) de `listadas`."""
    _orphans(tmp_path, GONE, GONE2, GONE3)
    _transfer_file(
        tmp_path / "curated",
        "indicios",
        {GONE: "sin_pareja", GONE2: "sin_pareja", GONE3: "cubierto_por_red_ign"},
    )
    code, out, _ = _run(capsys, tmp_path)
    assert code == 0
    line = (
        f"{INE}: revisiones huérfanas listadas en sin_traslado, sin publicar "
        "(cubierto_por_red_ign 1, sin_pareja 2)"
    )
    assert line in out.splitlines()
    assert "huerfanas=0 listadas=3" in out


def test_ca4_aprobacion_caducada_sigue_fallando_con_huerfanas_listadas(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Una aprobación caducada sigue haciendo salir con 1 aunque haya huérfanas listadas."""
    write_reviews(
        tmp_path / "curated",
        "ana",
        [
            review_entry(ID_A, INDICIO_AB, "ana", sha="0" * 64),
            review_entry(GONE, OLD_INDICIO, "ana", sha="1" * 64),
        ],
    )
    _transfer_file(tmp_path / "curated", "indicios", {GONE: "sin_pareja"})
    code, out, _ = _run(capsys, tmp_path)
    assert code == 1
    assert "caducados=1" in out and "listadas=1" in out


def test_ca5_revision_candidatos_alineada_con_las_listadas() -> None:
    """CA5. Dado que `revision-candidatos` tiene huérfanas listadas en un `sin_traslado` de
    candidatos, cuando se ejecuta, entonces no cuentan para el fallo y se informan aparte con su
    recuento por motivo; una no listada sigue fallando."""
    report = cand.report()
    first = next(iter(cand.candidates().values()))
    base = (
        CandidateReview(
            first.candidate_id,
            "approved",
            reviewed_by="ana",
            reviewed_at=datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
            candidate_sha256=candidate_fingerprint(first),
        ),
    )
    gone = dataclasses.replace(base[0], candidate_id="1" * 16)
    other = dataclasses.replace(base[0], candidate_id="2" * 16)
    listed = NoTransfer("candidatos", "1" * 16, "sin_pareja")
    ok = reconcile(report, CandidateReviewSet((*base, gone), TRANSITION, (), (listed,)))
    listing = MunicipalReviewListing(report.municipality_code, "listado", state=ok)
    assert not listing.failed
    assert listing.listed_by_reason == (("sin_pareja", 1),)
    bad = reconcile(report, CandidateReviewSet((*base, gone, other), TRANSITION, (), (listed,)))
    assert MunicipalReviewListing(report.municipality_code, "listado", state=bad).failed


def test_ca6_revision_campo_alineada_con_las_listadas() -> None:
    """CA6. `revision-campo`: una comprobación huérfana cuyo elemento figura en un
    `sin_traslado` de su colección no hace salir con 1 y se informa aparte; una no listada sigue
    fallando."""
    from tests.domain.test_field_check import _check

    items = reviewables()
    listed = NoTransfer("indicios", GONE, "tramo_no_significativo")
    gone = _check(GONE, indicio=OLD_INDICIO, sha="a" * 64)
    other = _check(GONE2, indicio=OLD_INDICIO, sha="a" * 64)
    ok = reconcile_field_checks(INE, items, None, FieldCheckSet((gone,), (), (listed,)))
    listing = MunicipalFieldCheckListing(INE, "listado", state=ok)
    assert not listing.failed
    assert listing.listed_by_reason == (("tramo_no_significativo", 1),)
    bad = reconcile_field_checks(INE, items, None, FieldCheckSet((gone, other), (), (listed,)))
    assert MunicipalFieldCheckListing(INE, "listado", state=bad).failed


def test_ca7_importar_decisiones_indicios_no_cambia_ante_huerfanas_guardadas() -> None:
    """CA7. `importar-decisiones-indicios` no cambia su comportamiento ante huérfanas guardadas."""
    t9 = datetime(2026, 12, 9, 10, tzinfo=UTC)
    orphan = dataclasses.replace(_prior("ana", t9), tramo_id=GONE, indicio=OLD_INDICIO)
    reviews = _Reviews(
        IndicioReviewSet((orphan,), no_transfers=(NoTransfer("indicios", GONE, "sin_pareja"),))
    )
    sink = _Sink()
    use_case = ImportIndicioDecisionsUseCase(
        _Exports({"e": DOUBLE}), _Published(published_file()), reviews, sink
    )
    result = use_case.execute([INE], ["e"])
    assert result.ok()


@pytest.mark.integration
@pytest.mark.skipif(
    not os.environ.get("PASO_COMUN_DATOS_REALES"),
    reason="PASO_COMUN_DATOS_REALES=1 con site/datos y curated/ reales en el directorio actual",
)
def test_ca8_datos_reales_de_la_regeneracion_4(capsys: pytest.CaptureFixture[str]) -> None:
    """CA8. [integración, con los datos reales de `@4`] `revision-indicios` sobre los cinco
    municipios sale con 0 y lista 67 huérfanas anotadas (21, 24, 20, 1, 1), y
    `revision-candidatos` sobre los mismos municipios sale con 0."""
    municipios = ["28043", "28013", "28052", "28170", "28180"]
    flags = [f for code in municipios for f in ("--municipio", code)]
    parser = cli._build_parser()
    args = parser.parse_args(["revision-indicios", *flags])
    assert int(args.func(args)) == 0
    out = capsys.readouterr().out
    resumenes = [ln for ln in out.splitlines() if ln.startswith("resumen ")]
    assert sum(int(ln.split("listadas=")[1].split()[0]) for ln in resumenes) == 67
    args = parser.parse_args(["revision-candidatos", *flags])
    assert int(args.func(args)) == 0
