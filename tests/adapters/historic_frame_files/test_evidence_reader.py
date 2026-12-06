"""Lector de la evidencia de fotogramas para el dossier (historia #628)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.historic_frame_files.evidence_reader import HistoricFrameEvidenceFiles
from parcel_intel.cli import main
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.ports.errors import HistoricFrameEvidenceError
from tests.fixtures.fotogramas_encaje import montaje as m
from tests.fixtures.fotogramas_encaje.dossier_montaje import DossierMontaje

SHA = candidate_fingerprint(m.CANDIDATE)


@pytest.fixture(autouse=True)
def _sin_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in main.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def mt(tmp_path: Path) -> DossierMontaje:
    montaje = DossierMontaje(tmp_path)
    montaje.encajar()
    return montaje


def _read(mt: DossierMontaje, sha: str = SHA) -> object:
    return HistoricFrameEvidenceFiles(mt.derived).frames_for(m.INE, m.CANDIDATE_ID, sha)


def _edit(mt: DossierMontaje, flight: str, mutate: object) -> None:
    file = mt.encaje_file(flight)
    document = json.loads(file.read_text(encoding="utf-8"))
    mutate(document)  # type: ignore[operator]
    file.write_text(json.dumps(document), encoding="utf-8")


def test_lee_los_dos_vuelos_con_procedencia_interna(mt: DossierMontaje) -> None:
    found = HistoricFrameEvidenceFiles(mt.derived).frames_for(m.INE, m.CANDIDATE_ID, SHA)
    assert [f.flight_label for f in found.frames] == ["Interministerial", "Nacional"]
    assert found.missing_flights == ()
    first = found.frames[0]
    assert first.provenance.redistribution.value == "solo_uso_interno"
    assert first.content == mt.evidence_file("interministerial").read_bytes()
    assert first.date_text == "07/1977" and first.margin_m >= 1
    assert first.download_url.startswith("http://ftpcdd.cnig.es/")


def test_sin_directorio_o_sin_manifiesto_o_otro_candidato_es_sin_dato(
    mt: DossierMontaje, tmp_path: Path
) -> None:
    reader = HistoricFrameEvidenceFiles(tmp_path / "no_existe")
    assert reader.frames_for(m.INE, m.CANDIDATE_ID, SHA).frames == ()
    other = HistoricFrameEvidenceFiles(mt.derived).frames_for(m.INE, "ffffffffffffffff", SHA)
    assert other.frames == () and other.missing_flights == ("Interministerial", "Nacional")
    (mt.derived / m.INE / "manifiesto.json").unlink()
    assert (
        HistoricFrameEvidenceFiles(mt.derived).frames_for(m.INE, m.CANDIDATE_ID, SHA).frames == ()
    )


def test_sin_encaje_de_un_vuelo_ese_vuelo_es_sin_dato(mt: DossierMontaje) -> None:
    mt.encaje_file("nacional").unlink()
    found = HistoricFrameEvidenceFiles(mt.derived).frames_for(m.INE, m.CANDIDATE_ID, SHA)
    assert [f.flight_label for f in found.frames] == ["Interministerial"]
    assert found.missing_flights == ("Nacional",)


def test_candidato_distinto_caduca(mt: DossierMontaje) -> None:
    with pytest.raises(HistoricFrameEvidenceError, match="Interministerial.*caducado.*encaje"):
        _read(mt, "0" * 64)


@pytest.mark.parametrize(
    ("mutate", "motivo"),
    [
        (lambda d: d.update(formato="encaje_fotograma@2"), "no es encaje_fotograma@1"),
        (lambda d: d.update(vuelo="nacional"), "no es de esta unidad"),
        (lambda d: d.update(candidato="ffffffffffffffff"), "no es de esta unidad"),
        (lambda d: d.update(imagen_sha256="0" * 64), "no es del recorte"),
        (lambda d: d.update(fotograma="A-0004_0606_00D_9999"), "no es del recorte"),
        (lambda d: d["veredicto"].update(ok=False), "veredicto"),
        (lambda d: d["aprobacion"].update(estado="pendiente"), "no está aprobado"),
        (lambda d: d["exactitud"].update(margen_m=0), "margen"),
        (lambda d: d["exactitud"].pop("margen_m"), "margen"),
        (lambda d: d.update(evidencia=None), "evidencia"),
        (lambda d: d["evidencia"].update(archivo="../otra.jpg"), "evidencia"),
        (lambda d: d["evidencia"].update(sha256="0" * 64), "sha256"),
    ],
)
def test_incoherencias_fallan_nombrando_el_vuelo_y_sin_valores(
    mt: DossierMontaje, mutate: object, motivo: str
) -> None:
    _edit(mt, "interministerial", mutate)
    with pytest.raises(HistoricFrameEvidenceError, match=motivo) as error:
        _read(mt)
    assert "Interministerial" in str(error.value)
    assert "fotogramas-candidatos encaje" in str(error.value)
    assert "ffffffffffffffff" not in str(error.value) and "../otra" not in str(error.value)


def test_evidencia_ausente_no_jpeg_o_enorme_falla(mt: DossierMontaje) -> None:
    evidence = mt.evidence_file("interministerial")
    original = evidence.read_bytes()
    evidence.unlink()
    with pytest.raises(HistoricFrameEvidenceError, match="falta la evidencia"):
        _read(mt)
    evidence.write_bytes(b"x" * 2_000_001)
    with pytest.raises(HistoricFrameEvidenceError, match="tope"):
        _read(mt)
    evidence.write_bytes(original)
    assert _read(mt) is not None


def test_encaje_enorme_o_roto_falla(mt: DossierMontaje) -> None:
    file = mt.encaje_file("nacional")
    file.write_text("{" + " " * 200_001, encoding="utf-8")
    with pytest.raises(HistoricFrameEvidenceError, match="Nacional.*tope"):
        _read(mt)
    file.write_text("[]", encoding="utf-8")
    with pytest.raises(HistoricFrameEvidenceError, match="Nacional"):
        _read(mt)


def test_manifiesto_de_formato_antiguo_o_publicable_pide_regenerar(mt: DossierMontaje) -> None:
    manifest = mt.derived / m.INE / "manifiesto.json"
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document["formato"] = "fotogramas_candidatos@1"
    manifest.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HistoricFrameEvidenceError, match="fotogramas-candidatos preparar"):
        _read(mt)
    document["formato"] = "fotogramas_candidatos@2"
    for item in document["candidatos"]:
        for flight in item["vuelos"]:
            if flight["estado"] == "con_recorte":
                flight["procedencia"]["redistribucion"] = "publicable"
    manifest.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(HistoricFrameEvidenceError, match="solo_uso_interno"):
        _read(mt)
