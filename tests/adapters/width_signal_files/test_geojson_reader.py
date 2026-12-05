from pathlib import Path

import pytest

from parcel_intel.adapters.width_signal_files.geojson_reader import GeoJsonWidthSignalReader
from parcel_intel.ports.errors import StripSignalFileError, StripSignalUnavailableError
from tests.strip_review_support import INE, width_text


def _read(tmp_path: Path, text: str) -> dict[str, tuple[str, str | None, float | None]]:
    (tmp_path / f"{INE}.geojson").write_text(text, encoding="utf-8")
    file = GeoJsonWidthSignalReader(tmp_path).read(INE)
    assert file.signal == "estrechamiento_via_pecuaria" and file.lists_all_pieces
    return {p.piece_id: (p.outcome, p.confidence, p.fraction) for p in file.pieces}


def test_tabla_de_resultados(tmp_path: Path) -> None:
    result = _read(
        tmp_path,
        width_text(
            {
                "2804301": ("indicio", 0.2, 0.7),
                "2804302-1": ("sin_indicio", 0.9, None),
                "2804302-2": ("sin_parcela_camino", None, None),
                "2804303": ("sin_datos", None, None),
            }
        ),
    )
    assert result == {
        "2804301": ("indicio", "alta", 0.2),
        "2804302-1": ("sin_indicio", None, 0.9),
        "2804302-2": ("sin_indicio", None, None),
        "2804303": ("sin_datos", None, None),
    }


@pytest.mark.parametrize(("confidence", "band"), [(0.1, "baja"), (0.25, "media"), (0.5, "alta")])
def test_bandas_de_confianza(tmp_path: Path, confidence: float, band: str) -> None:
    result = _read(tmp_path, width_text({"2804301": ("indicio", 0.1, confidence)}))
    assert result["2804301"][1] == band


def test_un_cociente_mayor_que_uno_se_acota(tmp_path: Path) -> None:
    result = _read(tmp_path, width_text({"2804301": ("sin_indicio", 1.4, None)}))
    assert result["2804301"] == ("sin_indicio", None, 1.0)


def test_sin_fichero(tmp_path: Path) -> None:
    with pytest.raises(StripSignalUnavailableError):
        GeoJsonWidthSignalReader(tmp_path).read(INE)


def test_indicio_sin_confianza_es_fichero_no_valido(tmp_path: Path) -> None:
    (tmp_path / f"{INE}.geojson").write_text(
        width_text({"2804301": ("indicio", 0.2, None)}), encoding="utf-8"
    )
    with pytest.raises(StripSignalFileError):
        GeoJsonWidthSignalReader(tmp_path).read(INE)


def test_codigo_de_municipio_no_valido(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="5 dígitos"):
        GeoJsonWidthSignalReader(tmp_path).read("x")
