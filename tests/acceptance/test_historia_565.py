"""Historia #565 — listado interno de la revisión de indicios (`revision-indicios`) y
`curated/indicios/` (ADR de #513). Todo con la fixture SINTÉTICA de #563 en `tmp_path`."""

import argparse
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.cli import main as cli
from parcel_intel.ports.errors import IndicioReviewFileError
from tests.fixtures.backoffice_indicios.generar import write_published
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    ID_C,
    ID_D,
    INDICIO_AB,
    INDICIO_D,
    INE,
    fingerprint_of,
    review_entry,
    write_reviews,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]


def _run(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, *extra: str, published: bool = True
) -> tuple[int, str, str]:
    if published:
        write_published(tmp_path / "pub")
    argv = [
        "revision-indicios",
        "--publicado",
        str(tmp_path / "pub"),
        "--curated",
        str(tmp_path / "curated"),
        "--revisoras",
        str(tmp_path / "revisoras.json"),
        *extra,
    ]
    args: argparse.Namespace = cli._build_parser().parse_args(argv)
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _roster(tmp_path: Path, *names: str) -> None:
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": list(names), "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )


def test_ca1_formato_cerrado_de_las_revisiones(tmp_path: Path) -> None:
    """CA1. Dado `curated/indicios/<ine>/revisiones/<alias>.json` con el formato cerrado del
    ADR, cuando se lee, entonces se aceptan las revisiones válidas; una clave de más, un id que
    no cumple `TRAMO_ID_RE`, un `tramo` repetido, dos ficheros de la misma revisora (sin
    distinguir mayúsculas), un nombre de fichero no válido, una nota con referencia o palabra
    vetada o un `municipio` que no casa fallan el municipio nombrando campo y posición, sin
    repetir el valor."""
    root = tmp_path / "curated"
    reader = CuratedIndicioReviewFiles(root, tmp_path / "revisoras.json")
    write_reviews(root, "ana", [review_entry(ID_A, INDICIO_AB, "ana")])
    assert [r.tramo_id for r in reader.reviews(INE).reviews] == [ID_A]

    def failure(entries: list[dict[str, object]]) -> str:
        write_reviews(root, "ana", entries)
        with pytest.raises(IndicioReviewFileError) as error:
            reader.reviews(INE)
        return error.value.detail

    good = review_entry(ID_A, INDICIO_AB, "ana")
    assert "1 claves desconocidas" in failure([{**good, "extra": "secreto"}])
    bad_id = failure([{**good, "tramo": "MAL-secreto"}])
    assert "revisión 1: tramo no cumple" in bad_id and "secreto" not in bad_id
    assert "tramo repetido" in failure([good, good])
    note = review_entry(ID_B, INDICIO_AB, "ana", "rechazado", note="Es un delito.")
    assert "palabras vetadas" in failure([note])
    path = write_reviews(root, "ana", [good])
    path.write_text(json.dumps({"municipio": "28001", "revisiones": []}), encoding="utf-8")
    with pytest.raises(IndicioReviewFileError, match="municipio no coincide"):
        reader.reviews(INE)
    write_reviews(root, "Ana", [review_entry(ID_A, INDICIO_AB, "Ana")])
    with pytest.raises(IndicioReviewFileError, match="dos ficheros de la misma revisora"):
        reader.reviews(INE)
    (root / INE / "revisiones" / "Ana.json").unlink()
    (root / INE / "revisiones" / "ana.json").unlink()
    (root / INE / "revisiones" / "no valido!.json").write_text("{}", encoding="utf-8")
    with pytest.raises(IndicioReviewFileError, match="no se llama <usuario>.json"):
        reader.reviews(INE)


def test_ca2_listado_en_el_orden_publicado(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Dado el fichero publicado y las revisiones, cuando se ejecuta `revision-indicios
    --municipio <ine>`, entonces imprime en el orden del fichero publicado, por tramo, estado,
    `revision=simple|doble|desempate|-`, la huella actual y el rótulo del tramo (o el motivo
    sin eje); debajo, una línea por revisión decisiva (alias, decisión, instante; nunca la
    nota); después las huérfanas y un resumen con recuentos por estado."""
    write_reviews(
        tmp_path / "curated",
        "ana",
        [
            review_entry(ID_A, INDICIO_AB, "ana"),
            review_entry(ID_B, INDICIO_AB, "ana", "rechazado", note="Nota privada."),
            review_entry("9999999999999999", INDICIO_AB, "ana", sha="1" * 64),
        ],
    )
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE)
    lines = out.splitlines()
    heads = [
        line.split()[0] for line in lines if line.startswith("  ") and not line.startswith("    ")
    ]
    assert heads[:4] == [ID_A, ID_B, ID_C, ID_D]
    assert f"{ID_A} aprobado revision=simple huella={fingerprint_of(ID_A)} km 0.0–1.2" in out
    assert f"{ID_B} rechazado revision=simple" in out
    assert f"{ID_C} propuesto revision=- huella={fingerprint_of(ID_C)} sin eje: sin_eje_via" in out
    assert "    ana aprobado 2026-12-03T10:00:00+01:00" in out
    assert "Nota privada" not in out
    assert f"huérfana 9999999999999999 ana motivo=tramo_sustituido actuales={ID_A},{ID_B}" in out
    assert (
        f"resumen {INE}: tramos=4 propuestos=2 aprobados=1 rechazados=1 en_disputa=0 "
        "caducados=0 huerfanas=1" in out
    )
    assert code == 1  # por la huérfana


def test_ca3_misma_tabla_de_resolucion_que_los_candidatos(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Dada la tabla de resolución, cuando hay dos aprobaciones, dos rechazos, una y una,
    desempate de `murcialito` posterior con nota, o una sola con `revisoras.json` de dos o más,
    entonces el estado es el mismo que daría `resolve_reviews` a un candidato con esas
    revisiones (tabla común, sin copia)."""
    from parcel_intel.domain import review_resolution

    root = Path(__file__).resolve().parents[2]
    source = (root / "src/parcel_intel/domain/indicio_review.py").read_text("utf-8")
    assert "from parcel_intel.domain.review_resolution import" in source
    assert "resolve_reviews(" in source and "def resolve_reviews" not in source
    assert review_resolution.resolve_reviews is not None
    _roster(tmp_path, "ana", "bea")
    root = tmp_path / "curated"
    later = "2026-12-03T11:00:00+01:00"
    write_reviews(
        root,
        "ana",
        [
            review_entry(ID_A, INDICIO_AB, "ana"),
            review_entry(ID_B, INDICIO_AB, "ana", "rechazado", note="No."),
            review_entry(ID_C, ID_C, "ana"),
            review_entry(ID_D, INDICIO_D, "ana"),
        ],
    )
    write_reviews(
        root,
        "bea",
        [
            review_entry(ID_A, INDICIO_AB, "bea", at=later),
            review_entry(ID_B, INDICIO_AB, "bea", "rechazado", note="Tampoco.", at=later),
            review_entry(ID_D, INDICIO_D, "bea", "rechazado", note="Dudoso.", at=later),
        ],
    )
    write_reviews(
        root,
        "murcialito",
        [
            review_entry(
                ID_D, INDICIO_D, "murcialito", note="Decido.", at="2026-12-04T09:00:00+01:00"
            )
        ],
    )
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE)
    assert f"{ID_A} aprobado revision=doble" in out
    assert f"{ID_B} rechazado revision=doble" in out
    assert f"{ID_C} propuesto revision=-" in out  # una sola con doble obligatoria
    assert f"{ID_D} aprobado revision=desempate" in out
    assert code == 0
    # Una y una: en disputa, sin tercera revisión; no hace salir con 1.
    (root / INE / "revisiones" / "murcialito.json").unlink()
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE, published=False)
    assert f"{ID_D} en_disputa revision=-" in out
    assert "en_disputa=1" in out
    assert code == 0


def test_ca4_caducadas_y_huerfanas(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA4. Dada una aprobación con huella distinta de la actual, cuando se lista, entonces el
    tramo sale `caducado` y el comando sale con 1; dada una revisión de un `tramo` que ya no
    está, entonces sale como huérfana con su motivo cerrado: `tramo_sustituido`, `id_anterior`
    o `indicio_retirado`; nunca se traslada a otro tramo, y sale con 1. `en_disputa` no hace
    salir con 1."""
    write_reviews(
        tmp_path / "curated", "ana", [review_entry(ID_A, INDICIO_AB, "ana", sha="0" * 64)]
    )
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE)
    assert code == 1
    assert f"{ID_A} caducado" in out and f"aprobada={'0' * 64}" in out
    assert "caducados=1" in out
    write_reviews(
        tmp_path / "curated",
        "ana",
        [
            review_entry("ffffffffffffffff", INDICIO_D, "ana", sha="1" * 64),
            review_entry("9999999999999999", INDICIO_AB, "ana", sha="1" * 64),
            review_entry("8888888888888888", "7777777777777777", "ana", sha="1" * 64),
        ],
    )
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE, published=False)
    assert code == 1
    assert "huérfana 8888888888888888 ana motivo=indicio_retirado" in out
    assert f"huérfana 9999999999999999 ana motivo=tramo_sustituido actuales={ID_A},{ID_B}" in out
    assert f"huérfana ffffffffffffffff ana motivo=id_anterior actuales={ID_D}" in out
    assert "propuestos=4" in out  # nada se traslada a otro tramo


def test_ca5_sin_publicado_formato_anterior_y_sin_municipio(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA5. Dado un municipio sin fichero publicado, entonces «sin indicios publicados» (no es
    fallo; con revisiones, todas huérfanas `indicio_retirado` y sale con 1); dado un fichero
    publicado en formato anterior, `FALLO <ine>: …` con «vuelve a publicar con
    publicar-discrepancias». Sin `--municipio` ni `--ambito` sale con 1. No escribe nada, sin
    red ni LLM."""
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE, published=False)
    assert (code, out.splitlines()[0]) == (0, f"{INE}: sin indicios publicados")
    write_reviews(
        tmp_path / "curated", "ana", [review_entry(ID_A, INDICIO_AB, "ana", sha="1" * 64)]
    )
    code, out, _ = _run(capsys, tmp_path, "--municipio", INE, published=False)
    assert code == 1 and f"huérfana {ID_A} ana motivo=indicio_retirado" in out
    path = tmp_path / "pub" / "discrepancias" / f"{INE}.geojson"
    write_published(tmp_path / "pub")
    document = json.loads(path.read_text(encoding="utf-8"))
    del document["properties"]["formato"]
    path.write_text(json.dumps(document), encoding="utf-8")
    code, out, err = _run(capsys, tmp_path, "--municipio", INE, published=False)
    assert code == 1
    assert f"FALLO {INE}:" in err and "vuelve a publicar con publicar-discrepancias" in err
    code, _, err = _run(capsys, tmp_path, published=False)
    assert code == 1 and "--municipio" in err
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    _run(capsys, tmp_path, "--municipio", INE, published=False)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_ca6_candidatos_y_franjas_no_cambian() -> None:
    """CA6. Dados los comandos de candidatos y franjas, cuando se ejecuta el listado de
    indicios, entonces `revision-candidatos`, `revision-franja` y sus tests no cambian;
    `curated/candidatos/` solo se lee para `revisoras.json`."""
    parser = cli._build_parser()
    for command in ("revision-candidatos", "revision-franja", "revision-indicios"):
        assert parser.parse_args([command]).func is not None
    root = Path(__file__).resolve().parents[2]
    source = (root / "src/parcel_intel/adapters/curated_indicios/files.py").read_text("utf-8")
    assert "curated_candidates.files import" in source
    assert "candidatos" in source  # solo en la documentación del roster
    assert "revision.json" not in source.replace("`revision.json`", "")
