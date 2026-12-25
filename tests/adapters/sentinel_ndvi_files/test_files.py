"""Escritor y lector del fichero interno de la señal de NDVI (historia #954, ADR 0165)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.sentinel_ndvi_files import (
    JsonSentinelNdviSignalReader,
    JsonSentinelNdviSignalWriter,
)
from parcel_intel.adapters.sentinel_ndvi_files.json_writer import (
    SCENE_KEYS,
    STRETCH_KEYS,
    TOP_KEYS,
    report_to_json_text,
)
from parcel_intel.domain.sentinel_ndvi_signal import (
    SENTINEL_NDVI_METHOD,
    MunicipalNdviReport,
    SceneReading,
    StretchNdviReading,
    no_data_reading,
)
from parcel_intel.ports.sentinel_ndvi import SentinelNdviFileError
from tests.sentinel_ndvi_support import CAMPAIGN, INE, ROUTE, SEARCH, scene_ref


def _report() -> MunicipalNdviReport:
    series = tuple(
        SceneReading(
            f"S2_SINTETICA_{k:02d}",
            scene_ref(k).scene_date,
            0.5 + k / 3000,
            0.4 + k / 3000,
            100,
            450,
        )
        for k in range(2)
    )
    evaluated = StretchNdviReading(
        stretch_id="ti-00000000000000a1",
        indicio_ids=("i-1", "i-2"),
        route_id=ROUTE,
        status="firma_distinta",
        reason=None,
        mean_width_m=20.123456,
        strip_pixels=100,
        neighbour_pixels=450,
        neighbour_parcels=1,
        series=series,
        amplitude=0.1234567,
        median_abs_difference=0.1,
        correlation=None,
    )
    return MunicipalNdviReport(
        municipality_code=INE,
        campaign=CAMPAIGN,
        method=SENTINEL_NDVI_METHOD,
        readings=(
            evaluated,
            no_data_reading("ti-00000000000000b2", ("i-3",), ROUTE, "sin_cache_sentinel"),
        ),
        scenes_searched=14,
        scenes_failed=2,
        provenance=(SEARCH,),
    )


def test_formato_lista_blanca_y_redondeo(tmp_path: Path) -> None:
    JsonSentinelNdviSignalWriter(tmp_path).write(_report())
    text = (tmp_path / f"{INE}.json").read_text(encoding="utf-8")
    document = json.loads(text)
    assert tuple(document) == TOP_KEYS
    assert document["formato"] == document["metodo"] == "sentinel_ndvi@1"
    assert document["campana"] == 2026 and document["redistribucion"] == "solo_uso_interno"
    assert document["umbrales"]["umbral_validado"] is False
    assert (document["escenas_buscadas"], document["escenas_fallidas"]) == (14, 2)
    first, second = document["tramos"]
    assert tuple(first) == tuple(second) == STRETCH_KEYS
    assert tuple(first["serie"][0]) == SCENE_KEYS
    assert first["anchura_media_m"] == 20.12 and first["amplitud"] == 0.1235
    assert first["correlacion"] is None and first["indicios"] == ["i-1", "i-2"]
    assert first["serie"][0]["diferencia"] == 0.1
    assert (second["estado"], second["motivo"], second["serie"]) == (
        "sin_datos", "sin_cache_sentinel", []
    )  # fmt: skip
    assert second["anchura_media_m"] is None
    assert "coordinates" not in text and "geometry" not in text and "28043A" not in text
    assert text.endswith("}\n")


def test_dos_escrituras_dan_los_mismos_bytes_y_no_dejan_temporales(tmp_path: Path) -> None:
    writer = JsonSentinelNdviSignalWriter(tmp_path / "nueva" / "carpeta")
    writer.write(_report())
    path = tmp_path / "nueva" / "carpeta" / f"{INE}.json"
    first = path.read_bytes()
    writer.write(_report())
    assert path.read_bytes() == first
    assert [p.name for p in path.parent.iterdir()] == [f"{INE}.json"]


def test_ida_y_vuelta_a_cuatro_decimales(tmp_path: Path) -> None:
    JsonSentinelNdviSignalWriter(tmp_path).write(_report())
    read = JsonSentinelNdviSignalReader(tmp_path).get_report(INE)
    assert read is not None
    assert (read.campaign, read.method, read.scenes_searched) == (
        CAMPAIGN,
        SENTINEL_NDVI_METHOD,
        14,
    )
    assert read.provenance == (SEARCH,)
    first, second = read.readings
    assert first.indicio_ids == ("i-1", "i-2") and first.correlation is None
    assert first.amplitude == 0.1235 and first.mean_width_m == 20.12
    assert first.series[1].strip_valid == 100
    assert (second.status, second.reason) == ("sin_datos", "sin_cache_sentinel")
    # Lo que vuelve se reescribe igual (ya estaba redondeado).
    assert report_to_json_text(read) == (tmp_path / f"{INE}.json").read_text(encoding="utf-8")


def test_sin_fichero_es_none(tmp_path: Path) -> None:
    assert JsonSentinelNdviSignalReader(tmp_path).get_report(INE) is None


@pytest.mark.parametrize(
    "edit",
    [
        lambda d: d.update(extra=1),
        lambda d: d["tramos"][0].update(geometria=[]),
        lambda d: d["tramos"][0]["serie"][0].update(parcela="x"),
        lambda d: d.update(formato="otro"),
        lambda d: d.update(redistribucion="publica"),
        lambda d: d["tramos"][0].update(estado="inventado"),
        lambda d: d["tramos"][0].update(motivo="inventado"),
        lambda d: d.update(municipio="1"),
        lambda d: d.update(escenas_buscadas=-1),
    ],
)
def test_lista_blanca_tambien_en_lectura(tmp_path: Path, edit: object) -> None:
    JsonSentinelNdviSignalWriter(tmp_path).write(_report())
    path = tmp_path / f"{INE}.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    edit(document)  # type: ignore[operator]
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(SentinelNdviFileError):
        JsonSentinelNdviSignalReader(tmp_path).get_report(INE)


def test_json_ilegible_falla_con_error_propio(tmp_path: Path) -> None:
    (tmp_path / f"{INE}.json").write_text("{no es json", encoding="utf-8")
    with pytest.raises(SentinelNdviFileError):
        JsonSentinelNdviSignalReader(tmp_path).get_report(INE)
