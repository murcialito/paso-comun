"""Tests del caso de uso de los paquetes de evidencia (historia #393, ADR 0080), sobre la
fixture SINTÉTICA `tests/fixtures/backoffice/` con los adapters reales de ficheros."""

import json
from pathlib import Path

from parcel_intel.adapters.comparison_files import JsonComparisonManifestReader
from parcel_intel.application.associate_legal_widths import (
    REASON_NO_LAYER,
    AssociateLegalWidthsUseCase,
    MunicipalLegalWidthFailure,
)
from parcel_intel.domain.disappearance import comparison_series, vintage_label
from parcel_intel.domain.evidence_package import NO_LEGAL_WIDTH_LAYER
from parcel_intel.domain.legal_width import MunicipalLegalWidthReport
from tests.fixtures.backoffice import generar
from tests.fixtures.backoffice.ayudantes import FIXTURE, FakeLegalWidths, load, use_case

INE = generar.INE


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_escribe_un_paquete_por_candidato_y_el_indice(tmp_path: Path) -> None:
    results = use_case(tmp_path).execute([INE], None)
    assert len(results) == 1
    result = results[0]
    assert result.outcome == "escrito" and result.packages == 4
    assert result.written is not None and result.written.files == 5
    assert result.written.directory == INE


def test_codigo_no_valido_falla_sin_repetirlo(tmp_path: Path) -> None:
    result = use_case(tmp_path).execute(["28O43"], None)[0]
    assert result.outcome == "fallo"
    assert result.reason == "el código de municipio no cumple ^[0-9]{5}$"


def test_sin_fichero_de_candidatos_no_es_fallo(tmp_path: Path) -> None:
    result = use_case(tmp_path, entrada=tmp_path / "vacio").execute([INE], None)[0]
    assert result.outcome == "sin_candidatos"
    assert not (tmp_path / "paquetes").exists()


def test_un_municipio_que_falla_no_frena_el_lote(tmp_path: Path) -> None:
    results = use_case(tmp_path).execute(["28O43", INE], None)
    assert [r.outcome for r in results] == ["fallo", "escrito"]


def test_informe_publicable_de_discrepancias_falla(tmp_path: Path) -> None:
    source = FIXTURE / "discrepancias" / "interno" / f"{INE}.geojson"
    document = json.loads(source.read_text(encoding="utf-8"))
    document["properties"]["publicable"] = True
    directory = tmp_path / "publicable"
    _write(directory / f"{INE}.geojson", json.dumps(document))
    result = use_case(tmp_path, discrepancias=directory).execute([INE], None)[0]
    assert result.outcome == "fallo"
    assert result.reason == "el informe de discrepancias es la versión publicable; pasa el interno"


def test_capa_rota_falla_con_motivo_fijo(tmp_path: Path) -> None:
    capas = tmp_path / "capas"
    for name in ("camino_actual", "camino_asfaltado", "catastro_caminos"):
        source = FIXTURE / "capas" / name / f"{INE}.geojson"
        _write(capas / name / f"{INE}.geojson", source.read_text(encoding="utf-8"))
    _write(capas / "vias_pecuarias" / f"{INE}.geojson", '{"type": "rota"}')
    result = use_case(tmp_path, capas=capas).execute([INE], None)[0]
    assert result.outcome == "fallo"
    assert result.reason == "capa via_pecuaria_oficial no válida; regenera las capas derivadas"


def test_camino_actual_sin_asfaltado_falla(tmp_path: Path) -> None:
    capas = tmp_path / "capas"
    for name in ("vias_pecuarias", "camino_actual", "catastro_caminos"):
        source = FIXTURE / "capas" / name / f"{INE}.geojson"
        _write(capas / name / f"{INE}.geojson", source.read_text(encoding="utf-8"))
    result = use_case(tmp_path, capas=capas).execute([INE], None)[0]
    assert result.outcome == "fallo"
    assert "capa ign_red_transporte no válida" in (result.reason or "")


def test_manifiesto_roto_falla(tmp_path: Path) -> None:
    directory = tmp_path / "comparacion"
    _write(directory / f"{INE}.json", "{")
    result = use_case(tmp_path, comparacion=directory).execute([INE], None)[0]
    assert result.outcome == "fallo"


def test_medicion_de_otro_metodo_es_sin_datos(tmp_path: Path) -> None:
    document = json.loads(generar.MEASUREMENT.read_text(encoding="utf-8"))
    document["metodo_candidatos"] = ["candidato_corte@9"]
    path = _write(tmp_path / "medicion.json", json.dumps(document))
    assert use_case(tmp_path, medicion=path).execute([INE], None)[0].outcome == "escrito"
    candidate = generar.candidates()["simple"]
    package = load(tmp_path / "paquetes" / INE / f"{candidate.candidate_id}.json")
    medicion = package["medicion"]
    assert isinstance(medicion, dict) and medicion["estado"] == "sin_datos"
    assert medicion["motivo"].startswith("informe de medición no utilizable: ")


def test_anchura_legal_sin_capa_de_la_idem(tmp_path: Path) -> None:
    class NoLayer(AssociateLegalWidthsUseCase):
        def __init__(self) -> None:
            pass

        def execute(  # type: ignore[override]
            self, layers: object, codes: list[str]
        ) -> tuple[MunicipalLegalWidthReport | MunicipalLegalWidthFailure, ...]:
            return tuple(MunicipalLegalWidthFailure(code, REASON_NO_LAYER) for code in codes)

    assert use_case(tmp_path, legal_widths=NoLayer()).execute([INE], ())[0].outcome == "escrito"
    candidate = generar.candidates()["simple"]
    package = load(tmp_path / "paquetes" / INE / f"{candidate.candidate_id}.json")
    for element in package["capas"]["vias_pecuarias"]["elementos"]:  # type: ignore[index]
        assert element["anchura_legal"] == {"estado": "sin_datos", "motivo": NO_LEGAL_WIDTH_LAYER}


def test_anchura_legal_con_fichero_curado_no_valido_falla(tmp_path: Path) -> None:
    class Broken(FakeLegalWidths):
        def execute(  # type: ignore[override]
            self, layers: object, codes: list[str]
        ) -> tuple[MunicipalLegalWidthReport | MunicipalLegalWidthFailure, ...]:
            return tuple(
                MunicipalLegalWidthFailure(code, "fichero curado no válido") for code in codes
            )

    result = use_case(tmp_path, legal_widths=Broken([])).execute([INE], ())[0]
    assert result.outcome == "fallo"
    assert result.reason == "anchura legal: fichero curado no válido"


def _observations(state: str = "visible", stale: bool = False) -> str:
    candidate = generar.candidates()["simple"]
    manifest = JsonComparisonManifestReader(FIXTURE / "comparacion").get_manifest(INE)
    assert manifest is not None
    comparison = manifest.stretch(candidate.candidate_id)
    assert comparison is not None
    series = comparison_series(candidate.stretch, comparison)
    states = ["visible", "visible", "no_visible", "no_visible"]
    observations = [
        {
            "candidate_id": candidate.candidate_id,
            "vuelo": vintage_label(entry.vintage),
            "estado": states[position],
            "reviewed_by": "revisora-sintetica",
            "reviewed_at": "2026-11-29T10:00:00+01:00",
            "imagen_sha256": "0" * 64 if stale else entry.fingerprint,
            "nota": "nota centinela de observación",
        }
        for position, entry in enumerate(series[:4])
    ]
    return json.dumps({"municipio": INE, "observaciones": observations})


def test_intervalo_de_desaparicion_sin_usuario_ni_nota(tmp_path: Path) -> None:
    curated = tmp_path / "curated"
    _write(curated / INE / "observaciones.json", _observations())
    assert use_case(tmp_path, curated=curated).execute([INE], None)[0].outcome == "escrito"
    candidate = generar.candidates()["simple"]
    path = tmp_path / "paquetes" / INE / f"{candidate.candidate_id}.json"
    package = load(path)
    block = package["desaparicion"]
    assert isinstance(block, dict) and block["estado"] == "con_datos"
    assert block["desde_ano"] < block["hasta_ano"]
    text = path.read_text(encoding="utf-8")
    assert "revisora-sintetica" not in text and "centinela" not in text


def test_observacion_caducada_hace_fallar_el_municipio(tmp_path: Path) -> None:
    curated = tmp_path / "curated"
    _write(curated / INE / "observaciones.json", _observations(stale=True))
    result = use_case(tmp_path, curated=curated).execute([INE], None)[0]
    assert result.outcome == "fallo"
    assert (result.reason or "").startswith("observaciones por vuelo no vigentes; caducadas: ")
    assert not (tmp_path / "paquetes" / INE).exists()


def test_no_lee_revisiones(tmp_path: Path) -> None:
    """CA7: el caso de uso no recibe ningún port de revisiones; un `revision.json` ilegible no
    cambia nada."""
    curated = tmp_path / "curated"
    _write(curated / INE / "revision.json", "{ilegible")
    _write(curated / INE / "revisiones" / "ana.json", "{ilegible")
    _write(curated / INE / "inventario.json", "{ilegible")
    assert use_case(tmp_path, curated=curated).execute([INE], None)[0].outcome == "escrito"
