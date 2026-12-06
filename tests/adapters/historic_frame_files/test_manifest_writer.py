"""Manifiesto y copias de trabajo de los fotogramas (historia #626)."""

import hashlib
import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.historic_frame_files.manifest_writer import (
    HistoricFrameFilesSink,
    manifest_text,
)
from parcel_intel.domain.historic_frame import (
    CandidateFrames,
    FrameCropRecord,
    FrameFootprint,
    FrameResult,
    HistoricFrameManifest,
    crop_key,
)
from parcel_intel.domain.orthophoto import OrthophotoWindow
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.ports.errors import HistoricFrameFileError

WINDOW = OrthophotoWindow(461244, 4437344, 461756, 4437856, 25830, 1024, 1024)
CONTENT = b"\x89PNG\r\n\x1a\n" + b"contenido"
FRAME = FrameFootprint(
    "A-0004_0606_00D_0004",
    "A-0004",
    "07/1977",
    1977,
    "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/HUSO_30/A-0004_0606_00D_0004.ecw",
    (459230.0, 4435470.0, 463843.0, 4439735.0),
)


def _record(content: bytes = CONTENT) -> FrameCropRecord:
    return FrameCropRecord(
        FRAME,
        hashlib.sha256(content).hexdigest(),
        len(content),
        Provenance(
            "fototeca-cnig",
            "https://wms-fototeca.idee.es/fototeca?SERVICE=WMS",
            date(2026, 12, 6),
            "CC BY 4.0 scne.es",
            Redistribution.INTERNAL_ONLY,
        ),
    )


def _manifest() -> HistoricFrameManifest:
    return HistoricFrameManifest(
        "28043",
        (
            CandidateFrames(
                "bbbbbbbbbbbbbbbb",
                None,
                (
                    FrameResult("interministerial", skip_reason="tramo_demasiado_largo"),
                    FrameResult("nacional", skip_reason="tramo_demasiado_largo"),
                ),
            ),
            CandidateFrames(
                "aaaaaaaaaaaaaaaa",
                WINDOW,
                (
                    FrameResult("interministerial", crop=_record()),
                    FrameResult("nacional", skip_reason="sin_huella_que_contenga_el_tramo"),
                ),
            ),
        ),
    )


CROPS = {crop_key("aaaaaaaaaaaaaaaa", "interministerial"): CONTENT}


def test_escribe_manifiesto_y_copia_de_trabajo(tmp_path: Path) -> None:
    path = HistoricFrameFilesSink(tmp_path).write(_manifest(), CROPS)
    assert path == tmp_path / "28043" / "manifiesto.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["formato"] == "fotogramas_candidatos@2"
    assert document["atribucion"] == "Sistema Cartográfico Nacional (SCNE)"
    assert [c["id"] for c in document["candidatos"]] == ["aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb"]
    first = document["candidatos"][0]["vuelos"][0]
    assert first["estado"] == "con_recorte"
    assert first["fotograma"]["codigo"] == "A-0004_0606_00D_0004"
    assert first["archivo"] == "trabajo/aaaaaaaaaaaaaaaa-interministerial.png"
    assert first["procedencia"]["licencia"] == "CC BY 4.0 scne.es"
    assert first["procedencia"]["redistribucion"] == "solo_uso_interno"
    assert document["candidatos"][0]["vuelos"][1]["motivo"] == "sin_huella_que_contenga_el_tramo"
    assert document["candidatos"][1]["ventana"] is None
    copy = tmp_path / "28043" / "trabajo" / "aaaaaaaaaaaaaaaa-interministerial.png"
    assert copy.read_bytes() == CONTENT


def test_reproducible_byte_a_byte_y_retira_copias_obsoletas(tmp_path: Path) -> None:
    sink = HistoricFrameFilesSink(tmp_path)
    path = sink.write(_manifest(), CROPS)
    first = path.read_bytes()
    stale = tmp_path / "28043" / "trabajo" / "cccccccccccccccc-nacional.png"
    stale.write_bytes(b"viejo")
    assert sink.write(_manifest(), CROPS).read_bytes() == first
    assert not stale.exists()
    assert manifest_text(_manifest()).encode("utf-8") == first


@pytest.mark.parametrize(
    "directory", ["site/datos/fotogramas", "curated/fotogramas", "site", "curated"]
)
def test_se_niega_a_escribir_bajo_site_o_curated(
    directory: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(HistoricFrameFileError):
        HistoricFrameFilesSink(Path(directory))
    assert not (tmp_path / directory).exists()


def test_un_recorte_de_mas_de_25_millones_de_bytes_no_escribe_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_intel.adapters.historic_frame_files import manifest_writer

    monkeypatch.setattr(manifest_writer, "MAX_CROP_BYTES", len(CONTENT) - 1)
    with pytest.raises(HistoricFrameFileError):
        HistoricFrameFilesSink(tmp_path).write(_manifest(), CROPS)
    assert list(tmp_path.iterdir()) == []


def test_un_manifiesto_de_mas_de_3_millones_no_escribe_nada(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_intel.adapters.historic_frame_files import manifest_writer

    monkeypatch.setattr(manifest_writer, "MAX_MANIFEST_BYTES", 100)
    with pytest.raises(HistoricFrameFileError):
        HistoricFrameFilesSink(tmp_path).write(_manifest(), CROPS)
    assert list(tmp_path.iterdir()) == []


def test_recortes_que_no_casan_con_el_manifiesto_no_escriben_nada(tmp_path: Path) -> None:
    sink = HistoricFrameFilesSink(tmp_path)
    with pytest.raises(HistoricFrameFileError):
        sink.write(_manifest(), {})
    with pytest.raises(HistoricFrameFileError):
        sink.write(_manifest(), {crop_key("aaaaaaaaaaaaaaaa", "interministerial"): b"otro"})
    assert list(tmp_path.iterdir()) == []


def test_el_manifiesto_no_lleva_referencias_catastrales_ni_titularidad() -> None:
    from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE

    text = manifest_text(_manifest())
    assert CADASTRAL_REFERENCE_RE.search(text) is None
    assert PARCEL_LOCATOR_RE.search(text) is None
    for word in ("titular", "propietari", "nombre"):
        assert word not in text.lower()
