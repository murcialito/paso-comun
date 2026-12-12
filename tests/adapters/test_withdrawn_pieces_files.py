"""Fichero interno de trozos retirados: escritor y lector (historia #772, ADR 0136)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.withdrawn_pieces_files import (
    JsonWithdrawnPiecesReader,
    JsonWithdrawnPiecesSink,
    withdrawn_pieces_to_json_text,
)
from parcel_intel.domain.withdrawn_pieces import MunicipalWithdrawnPieces, WithdrawnPieceRecord
from parcel_intel.ports.errors import WithdrawnPiecesFileError, WithdrawnPiecesWriteError

PIECE = WithdrawnPieceRecord(
    via="vp-2804301",
    reason="suelo_urbano",
    length_m=200.0,
    km=((10.0, 210.0),),
    line=((400.0, 37.5), (600.0, 37.5)),
)
ITEM = MunicipalWithdrawnPieces("28043", "retirada_trozos@2", "a" * 64, (PIECE,))


def test_el_lector_relee_lo_escrito_y_los_bytes_son_estables(tmp_path: Path) -> None:
    sink = JsonWithdrawnPiecesSink(tmp_path)
    assert sink.write([ITEM]) == 1
    first = (tmp_path / "28043.json").read_bytes()
    sink.write([ITEM])
    assert (tmp_path / "28043.json").read_bytes() == first
    stored = JsonWithdrawnPiecesReader(tmp_path).read("28043")
    assert stored is not None
    assert (stored.method, stored.publication_fingerprint) == ("retirada_trozos@2", "a" * 64)
    assert stored.pieces == (PIECE,)
    assert JsonWithdrawnPiecesReader(tmp_path).read("28052") is None


def test_el_escritor_rechaza_lo_no_valido_sin_escribir_nada(tmp_path: Path) -> None:
    ok_line = ((0.0, 0.0), (1.0, 0.0))

    def one(**changes: object) -> MunicipalWithdrawnPieces:
        fields: dict[str, object] = {"via": None, "reason": "suelo_urbano", "length_m": 1.0}
        fields.update(km=(), line=ok_line)
        fields.update(changes)
        return MunicipalWithdrawnPieces(
            "28043",
            "m",
            "a" * 64,
            (WithdrawnPieceRecord(**fields),),  # type: ignore[arg-type]
        )

    for bad in (
        MunicipalWithdrawnPieces("2804", "m", "a" * 64, ()),
        MunicipalWithdrawnPieces("28043", "m", "xyz", ()),
        one(via="ti-1"),
        one(length_m=0.0),
        one(km=((5.0, 1.0),)),
        one(line=((0.0, 0.0),)),
    ):
        with pytest.raises(WithdrawnPiecesWriteError):
            JsonWithdrawnPiecesSink(tmp_path / "x").write([ITEM, bad])
    assert not (tmp_path / "x").exists()
    with pytest.raises(WithdrawnPiecesWriteError):
        JsonWithdrawnPiecesSink(tmp_path).write([ITEM, ITEM])  # municipio repetido


def test_el_documento_no_lleva_ids_internos_ni_claves_de_mas() -> None:
    document = json.loads(withdrawn_pieces_to_json_text(ITEM))
    assert set(document) == {
        "formato",
        "municipio",
        "metodo",
        "huella_publicacion",
        "aviso",
        "trozos",
    }
    assert set(document["trozos"][0]) == {"via", "motivo", "longitud_m", "km", "linea"}


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda d: d.update(formato="otro@1"), "formato distinto"),
        (lambda d: d.update(municipio="28052"), "es de otro municipio"),
        (lambda d: d.update(extra=1), "estructura no válida"),
        (lambda d: d["trozos"][0].update(motivo="otro"), "estructura no válida"),
        (lambda d: d["trozos"][0].update(clave=1), "estructura no válida"),
        (lambda d: d.update(huella_publicacion="x"), "estructura no válida"),
    ],
)
def test_el_lector_rechaza_con_motivo_fijo(tmp_path: Path, mutate: object, reason: str) -> None:
    JsonWithdrawnPiecesSink(tmp_path).write([ITEM])
    path = tmp_path / "28043.json"
    document = json.loads(path.read_text("utf-8"))
    mutate(document)  # type: ignore[operator]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(WithdrawnPiecesFileError) as caught:
        JsonWithdrawnPiecesReader(tmp_path).read("28043")
    assert reason in caught.value.reason and str(tmp_path) not in caught.value.reason


def test_el_lector_rechaza_lo_que_no_es_json(tmp_path: Path) -> None:
    (tmp_path / "28043.json").write_text("{", encoding="utf-8")
    with pytest.raises(WithdrawnPiecesFileError, match="no es JSON"):
        JsonWithdrawnPiecesReader(tmp_path).read("28043")
