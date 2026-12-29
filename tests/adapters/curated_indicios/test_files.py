import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_indicios import CuratedIndicioReviewFiles
from parcel_intel.ports.errors import IndicioReviewFileError
from tests.fixtures.indicios_revision import (
    ID_A,
    ID_B,
    INDICIO_AB,
    INE,
    review_entry,
    write_reviews,
)

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")


def _reader(tmp_path: Path) -> CuratedIndicioReviewFiles:
    return CuratedIndicioReviewFiles(tmp_path / "curated", tmp_path / "revisoras.json")


def _detail(tmp_path: Path) -> str:
    with pytest.raises(IndicioReviewFileError) as error:
        _reader(tmp_path).reviews(INE)
    return error.value.detail


def test_sin_directorio_no_hay_revisiones(tmp_path: Path) -> None:
    result = _reader(tmp_path).reviews(INE)
    assert result.reviews == ()
    assert not result.roster.double_required()


def test_lee_revisiones_validas_y_el_regimen(tmp_path: Path) -> None:
    root = tmp_path / "curated"
    write_reviews(root, "ana", [review_entry(ID_A, INDICIO_AB, "ana")])
    write_reviews(
        root,
        "bea",
        [review_entry(ID_B, INDICIO_AB, "bea", "rechazado", note="No se ve nada.")],
    )
    (tmp_path / "revisoras.json").write_text(
        json.dumps({"revisoras": ["ana", "bea"], "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )
    result = _reader(tmp_path).reviews(INE)
    assert [(r.tramo_id, r.status, r.reviewed_by) for r in result.reviews] == [
        (ID_A, "approved", "ana"),
        (ID_B, "rejected", "bea"),
    ]
    assert result.roster.double_required()


def test_codigo_ine_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        _reader(tmp_path).reviews("2804")


def _entry(**changes: object) -> dict[str, object]:
    entry = review_entry(ID_A, INDICIO_AB, "ana")
    entry.update(changes)
    return entry


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([_entry(extra="x")], "claves"),
        ([_entry(tramo="NO-VALE-secreto")], "revisión 1: tramo no cumple el formato"),
        ([_entry(indicio="NO-VALE-secreto")], f"{ID_A}: indicio no cumple el formato"),
        ([_entry(review="otro")], f"{ID_A}: review no reconocido"),
        ([_entry(reviewed_by="bea")], f"{ID_A}: reviewed_by no coincide"),
        ([_entry(reviewed_at="ayer")], f"{ID_A}: reviewed_at no es un instante"),
        ([_entry(reviewed_at="2026-12-03T10:00:00")], "reviewed_at con zona horaria"),
        ([_entry(huella_sha256="nada")], "huella_sha256 debe ser 64 hex"),
        ([_entry(), _entry()], f"{ID_A}: tramo repetido en el fichero"),
        (
            [review_entry(ID_B, INDICIO_AB, "ana", "rechazado", note="Ver 28043A12345678")],
            "referencia catastral",
        ),
        (
            [review_entry(ID_B, INDICIO_AB, "ana", "rechazado", note="Es un delito.")],
            "palabras vetadas",
        ),
        ([review_entry(ID_B, INDICIO_AB, "ana", "rechazado")], "necesita review_note"),
        ([_entry(huella_sha256=None)], "huella_sha256"),
    ],
)
def test_formato_cerrado_sin_repetir_valores(
    tmp_path: Path, entries: list[dict[str, object]], expected: str
) -> None:
    if entries and entries[0].get("huella_sha256", "x") is None:
        entries[0].pop("huella_sha256")
    write_reviews(tmp_path / "curated", "ana", entries)
    detail = _detail(tmp_path)
    assert expected in detail
    assert detail.startswith("revisiones/ana.json: ")
    for value in ("secreto", "28043A12345678", "delito", "ayer"):
        assert value not in detail


def test_municipio_que_no_casa(tmp_path: Path) -> None:
    path = write_reviews(tmp_path / "curated", "ana", [_entry()])
    path.write_text(json.dumps({"municipio": "28001", "revisiones": []}), encoding="utf-8")
    assert "municipio no coincide con el directorio" in _detail(tmp_path)


def test_dos_ficheros_de_la_misma_revisora_sin_distinguir_mayusculas(tmp_path: Path) -> None:
    root = tmp_path / "curated"
    write_reviews(root, "Ana", [_entry(reviewed_by="Ana")])
    write_reviews(root, "ana", [_entry()])
    detail = _detail(tmp_path)
    assert "dos ficheros de la misma revisora" in detail
    assert "ana" not in detail.lower().replace("revisora", "")


@pytest.mark.parametrize("name", ["no valido!.json", "ana.txt", "ana.json.bak"])
def test_nombre_de_fichero_no_valido(tmp_path: Path, name: str) -> None:
    directory = tmp_path / "curated" / INE / "revisiones"
    directory.mkdir(parents=True)
    (directory / name).write_text("{}", encoding="utf-8")
    detail = _detail(tmp_path)
    assert "un fichero no se llama <usuario>.json" in detail
    assert name not in detail


def test_json_roto_no_se_repite(tmp_path: Path) -> None:
    directory = tmp_path / "curated" / INE / "revisiones"
    directory.mkdir(parents=True)
    (directory / "ana.json").write_text('{"municipio": "secreto', encoding="utf-8")
    assert "secreto" not in _detail(tmp_path)


def test_revisoras_no_valido(tmp_path: Path) -> None:
    (tmp_path / "revisoras.json").write_text('{"x": 1}', encoding="utf-8")
    assert _detail(tmp_path).startswith("revisoras.json: ")


def test_1047_motivo_fuera_de_la_lista_o_con_una_aprobacion_se_rechaza(tmp_path: Path) -> None:
    from parcel_intel.adapters.curated_candidates.files import InvalidReviewFile  # noqa: F401
    from parcel_intel.adapters.curated_indicios.files import parse_indicio_reviews

    def text(**extra: object) -> str:
        entry = {
            "tramo": "a1b2c3d4e5f60718",
            "indicio": "aa00bb11cc22dd33",
            "review": "rechazado",
            "reviewed_by": "ana",
            "reviewed_at": "2026-12-03T10:00:00+00:00",
            "review_note": "Motivo en el registro privado del backoffice.",
            **extra,
        }
        return json.dumps({"municipio": "28043", "revisiones": [entry]})

    (ok,) = parse_indicio_reviews(text(motivo="otro"), "28043", "ana")
    assert ok.rejection_reason == "otro"
    (sin,) = parse_indicio_reviews(text(), "28043", "ana")
    assert sin.rejection_reason is None
    for malo in ("Texto libre con CENTINELA1047", "", 3, ["otro"]):
        with pytest.raises(Exception) as error:  # noqa: PT011 (InvalidReviewFile)
            parse_indicio_reviews(text(motivo=malo), "28043", "ana")
        assert "CENTINELA1047" not in str(error.value)
    with pytest.raises(Exception, match="solo con una revisión rechazado"):  # noqa: PT011
        parse_indicio_reviews(
            text(review="aprobado", huella_sha256="a" * 64, review_note=None, motivo="otro"),
            "28043",
            "ana",
        )
