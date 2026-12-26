"""Historia #905 (hija B de #902): publicar los tramos de los ejes secundarios y trasladar sus
revisiones (ADR 0160 §6, §7 y §11).

Datos SINTÉTICOS (escritor real del fichero interno de tramos, lector y sumidero reales). La
fixture de Aranjuez de la hija A (`_aranjuez` de `test_historia_904`) da el caso de la carretera.
"""

import contextlib
import dataclasses
import hashlib
import io
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

import tests.acceptance.test_historia_316 as historia_316
from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.indicio_stretch_files.json_reader import parse_stretch_file
from parcel_intel.adapters.indicio_stretch_files.json_writer import (
    JsonIndicioStretchWriter,
    report_to_json_text,
)
from parcel_intel.domain import published_stretches
from parcel_intel.domain.indicio_package import (
    PublishedIndicioFeature,
    indicio_fingerprint,
    parse_reviewable_indicio,
)
from parcel_intel.domain.indicio_pieces import indicio_pieces
from parcel_intel.domain.indicio_stretches import (
    IndicioStretch,
    IndicioStretches,
    MunicipalIndicioStretchReport,
    PieceMapping,
    SecondaryAxisRef,
)
from parcel_intel.domain.published_stretches import (
    SECONDARY_STRETCH_KM_WARNING,
    STRETCH_KM_WARNING,
    public_stretch_id,
)
from parcel_intel.domain.review_transfer import match_elements
from parcel_intel.domain.review_transfer_elements import indicio_element
from parcel_intel.domain.strip_axis import SecondaryAxis, StripAxis
from tests.acceptance.test_historia_860 import _como_antes_de_851
from tests.acceptance.test_historia_904 import _aranjuez
from tests.indicio_comparison_support import X0, Y0, line, record, report
from tests.indicio_publication_support import indicio_publication_options

pytestmark = pytest.mark.acceptance

INE = "28043"
ROUTE = "vp-2899901"
RECORD_ID = "00000000000004c1"  # 1000 m: tres ventanas en el manifiesto (#456)
NAME = "Colmenar de Oreja"

# `sha256` de la capa publicada y de su `.procedencia.json` para un municipio SIN ejes
# secundarios (los tramos sintéticos de `_publish(..., secondary=False)`), generados con el código
# de `main` ANTES de #905 (commit 773993a5). Solo se recalculan al subir el criterio (ids `@5` y
# etiqueta `v5`, #1033; antes `@4`): son el oráculo de CA3.
GOLDEN_LAYER_SHA256 = "2ae4c07492f295fdb49e972d1a782d01678cd727d1b5682ba5399ec2c98291ca"
GOLDEN_SIDECAR_SHA256 = "cec6b11860ebc394761b690759e63416f94687341bf0fb0aec290c58c0dfd73f"


def _stretch(index: int, axis: int, start: float, end: float, x_from: float) -> IndicioStretch:
    return IndicioStretch(
        stretch_id=f"ti-{index:016x}",
        km_start=start,
        km_end=end,
        length_m=end - start,
        too_short=end - start < 50.0,
        municipality_code=INE,
        route_municipalities=(INE,),
        line=((x_from, Y0), (x_from + end - start, Y0)),
        axis=axis,
    )


def _strip_axis(with_branch: bool) -> StripAxis:
    branch = SecondaryAxis(1, "ramal", 0, 123.4, ((X0 + 800.0, Y0), (X0 + 920.0, Y0)), 120.0)
    return StripAxis(
        route_id=ROUTE,
        line=((X0, Y0), (X0 + 1000.0, Y0)),
        length_m=1000.0,
        parts_used=1,
        parts_discarded=0,
        gaps_m=(),
        idem_length_m=1000.0,
        secondary=(branch,) if with_branch else (),
    )


def _write_stretches(base: Path, secondary: bool) -> None:
    internal = GeoJsonDiscrepancyReportReader(base / "interno").get_report(INE)
    discrepancy = next(r for r in internal.records if r.record_id == RECORD_ID).discrepancy
    pieces = indicio_pieces(discrepancy.zone)
    stretches = [_stretch(1, 0, 0.0, 200.0, X0)]
    if secondary:
        stretches.append(_stretch(2, 1, 0.0, 120.0, X0 + 800.0))
    entry = IndicioStretches(
        record_id=RECORD_ID,
        kind=discrepancy.kind,
        counterpart_source=discrepancy.counterpart_source.kind,
        route_id=ROUTE,
        no_axis_reason=None,
        no_axis_detail=None,
        stretches=tuple(stretches),
        pieces=tuple(
            PieceMapping(
                k, 1.0, stretches[0].stretch_id, tuple(s.stretch_id for s in stretches[1:]), None
            )
            for k in range(len(pieces))
        ),
    )
    shutil.rmtree(base / "tramos_indicio")
    JsonIndicioStretchWriter(base / "tramos_indicio").write(
        MunicipalIndicioStretchReport(
            INE, internal.criterion_id, (entry,), (_strip_axis(secondary),), ()
        )
    )


def _publish(tmp_path: Path, *, secondary: bool) -> tuple[int, Path, str]:
    base = historia_316._write_pair(
        tmp_path / "base",
        report(record(RECORD_ID, line(X0, Y0, 1000.0), subject_trail_id="VP-SINT-1")),
    )
    options = indicio_publication_options(base / "publicable", historia_316.CAPAS_315)
    _write_stretches(base, secondary)
    site = tmp_path / "site"
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = historia_316._publicar(base, site, capas=historia_316.CAPAS_315, options=options)
    return code, site, err.getvalue()


def _document(site: Path) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (site / "discrepancias" / f"{INE}.geojson").read_text(encoding="utf-8")
    )
    return loaded


def test_ca3_sin_ejes_secundarios_los_mismos_bytes_y_las_mismas_huellas(tmp_path: Path) -> None:
    """CA3 (público). En un municipio sin ejes secundarios, `publicar-discrepancias` da los
    mismos bytes que `main` y las huellas de revisión (`indicio_fingerprint`) de sus tramos no
    cambian."""
    code, site, _ = _publish(tmp_path, secondary=False)
    assert code == 0
    layer = site / "discrepancias" / f"{INE}.geojson"
    sidecar = site / "discrepancias" / f"{INE}.geojson.procedencia.json"
    assert hashlib.sha256(layer.read_bytes()).hexdigest() == GOLDEN_LAYER_SHA256
    # Desde #851 (ADR 0150) la retirada suma la red del IGN: método, bloque y recuentos nuevos.
    before_851 = _como_antes_de_851(sidecar.read_text("utf-8"))
    assert hashlib.sha256(before_851.encode("utf-8")).hexdigest() == GOLDEN_SIDECAR_SHA256
    document = _document(site)
    assert all("eje" not in f["properties"]["tramo"] for f in document["features"])
    assert "tramos_ejes_secundarios" not in json.loads(sidecar.read_text("utf-8"))["tramos"]
    for feature in document["features"]:
        item = parse_reviewable_indicio(
            PublishedIndicioFeature(feature["id"], feature["geometry"], feature["properties"]),
            INE,
            0,
        )
        assert not any(key.startswith("eje_") for key in item.stretch)
        assert len(indicio_fingerprint(item)) == 64


def test_ca4_el_ramal_sale_como_feature_propia_con_su_eje_y_su_etiqueta(tmp_path: Path) -> None:
    """CA4 (publicado). Fixture de la hija A: el tramo del ramal sale como una feature propia,
    con `tramo.eje` y la etiqueta de ramal. El trozo de la carretera no sale."""
    code, site, _ = _publish(tmp_path, secondary=True)
    assert code == 0
    features = _document(site)["features"]
    assert len(features) == 2
    main, branch = (f["properties"]["tramo"] for f in features)
    assert "eje" not in main and main["aviso"] == STRETCH_KM_WARNING
    assert main["rotulo"].startswith("km 0,0–0,2 · ")
    assert branch["eje"] == {"n": 1, "tipo": "ramal", "sale_de": 0, "km_empalme_m": 123}
    assert branch["rotulo"].startswith("ramal 1 · km 0,0–0,1 · ")
    assert branch["aviso"] == SECONDARY_STRETCH_KM_WARNING
    assert branch["via"] == main["via"] == ROUTE  # la clave `~n` no se publica
    indicio = features[0]["properties"]["indicio"]
    ids = {f["id"] for f in features}
    assert ids == {
        public_stretch_id(indicio, ROUTE, 0, 200),
        public_stretch_id(indicio, f"{ROUTE}~1", 0, 120),
    }
    sidecar = json.loads((site / "discrepancias" / f"{INE}.geojson.procedencia.json").read_text())
    assert sidecar["tramos"]["tramos_ejes_secundarios"] == 1
    # La carretera (fixture de Aranjuez de #904): lo que cubre no da tramo; solo el desvío del
    # ramal es un tramo, y todo lo que se publica es un tramo del fichero.
    after = _aranjuez(with_road=True)
    assert [s.axis for s in after.stretches] == [1]
    assert all(
        piece.stretch_id is None or piece.stretch_id in {s.stretch_id for s in after.stretches}
        for piece in after.pieces
    )
    assert any(piece.stretch_id is None for piece in after.pieces)


def _element(feature: dict[str, Any], suffix: str = "") -> Any:
    item = parse_reviewable_indicio(
        PublishedIndicioFeature(feature["id"] + suffix, feature["geometry"], feature["properties"]),
        INE,
        0,
    )
    return indicio_element(item)


def test_ca5_traslado_con_la_clave_de_eje_y_de_unidad_a_tramos(tmp_path: Path) -> None:
    """CA5 (= CA5 de #902). Traslado con `axis_key` y paso de unidad a tramos solo 1→1; varios →
    `ambiguo_varios_destinos`. Incluye el caso de un tramo de ramal y uno del principal en los
    mismos km: ninguno hereda la revisión del otro."""
    _, site, _ = _publish(tmp_path, secondary=True)
    main_f, branch_f = _document(site)["features"]
    main, branch = _element(main_f), _element(branch_f)
    assert main.route == ROUTE and branch.route == f"{ROUTE}~1"
    # Mismos km en el principal y en el ramal: el viejo del principal no pasa al ramal.
    same_km = dataclasses.replace(main, element_id="a" * 16, interval_km=branch.interval_km)
    transfers, no_transfers = match_elements("indicios", [same_km], [branch], {"a" * 16})
    assert transfers == () and [n.reason for n in no_transfers] == ["via_distinta"]
    same_km_branch = dataclasses.replace(branch, element_id="b" * 16, interval_km=main.interval_km)
    transfers, no_transfers = match_elements("indicios", [same_km_branch], [main], {"b" * 16})
    assert transfers == () and [n.reason for n in no_transfers] == ["via_distinta"]
    # Una unidad vieja (sin eje) con dos tramos nuevos: ambiguo.
    unit = dataclasses.replace(main, element_id="c" * 16, interval_km=None, length_m=None)
    transfers, no_transfers = match_elements("indicios", [unit], [main, branch], {"c" * 16})
    assert transfers == ()
    assert [n.reason for n in no_transfers] == ["ambiguo_varios_destinos"]
    assert no_transfers[0].related == tuple(sorted((main.element_id, branch.element_id)))
    # Con un único tramo nuevo, se traslada.
    transfers, no_transfers = match_elements("indicios", [unit], [branch], {"c" * 16})
    assert [(t.origin_id, t.target_id) for t in transfers] == [("c" * 16, branch.element_id)]
    assert no_transfers == ()


def test_ca7_bloque_eje_en_la_lista_blanca_recorrido_y_huella(tmp_path: Path) -> None:
    """CA7 (publicado). `tramo.eje = {n, tipo, sale_de, km_empalme_m}` solo en los ejes
    secundarios, en la lista blanca del sink. Paquete del backoffice con `eje` opcional; la suite
    del Worker sigue en verde. Cada tramo de eje secundario lleva su `recorrido` (ADR 0155) con
    su ventana. La unión de ADR 0140 no junta tramos de ejes distintos."""
    from parcel_intel.adapters.published_layers.discrepancy_sink import (
        STRETCH_AXIS_KEYS,
        _check_stretch_document,
    )

    _, site, _ = _publish(tmp_path, secondary=True)
    main_f, branch_f = _document(site)["features"]
    branch = branch_f["properties"]["tramo"]
    assert set(branch["eje"]) == set(STRETCH_AXIS_KEYS)
    _check_stretch_document(branch)  # no lanza
    with pytest.raises(ValueError, match="claves"):
        _check_stretch_document({**branch, "eje": {**branch["eje"], "propietario": "x"}})
    with pytest.raises(ValueError, match="claves"):
        _check_stretch_document({**branch, "otra": 1})
    # Cada tramo, de cualquier eje, lleva su recorrido con su ventana.
    for feature in (main_f, branch_f):
        assert feature["properties"]["recorrido"] is not None
        assert feature["properties"]["imagenes_comparacion"]["ventanas"] != []

    # La huella del tramo del ramal cambia respecto a la del mismo tramo sin eje.
    def fingerprint(feature: dict[str, Any]) -> str:
        return indicio_fingerprint(
            parse_reviewable_indicio(
                PublishedIndicioFeature(feature["id"], feature["geometry"], feature["properties"]),
                INE,
                0,
            )
        )

    without = json.loads(json.dumps(branch_f))
    del without["properties"]["tramo"]["eje"]
    assert fingerprint(without) != fingerprint(branch_f)
    # La unión no junta ejes distintos: `test_905_no_se_unen_tramos_de_ejes_distintos`.


def test_ca7_el_lector_lleva_los_ejes_del_fichero_a_cada_indicio(tmp_path: Path) -> None:
    """El lector del fichero interno pasa al indicio los datos de los ejes de su vía."""
    internal = GeoJsonDiscrepancyReportReader(
        historia_316._write_pair(
            tmp_path / "base",
            report(record(RECORD_ID, line(X0, Y0, 1000.0), subject_trail_id="VP-SINT-1")),
        )
        / "interno"
    ).get_report(INE)
    discrepancy = next(r for r in internal.records if r.record_id == RECORD_ID).discrepancy
    entry = IndicioStretches(
        RECORD_ID, discrepancy.kind, discrepancy.counterpart_source.kind, ROUTE, None, None,
        (_stretch(1, 0, 0.0, 200.0, X0), _stretch(2, 1, 0.0, 120.0, X0 + 800.0)),
        (PieceMapping(0, 1.0, "ti-" + "0" * 15 + "1", ("ti-" + "0" * 15 + "2",), None),),
    )  # fmt: skip
    text = report_to_json_text(
        MunicipalIndicioStretchReport(
            INE, internal.criterion_id, (entry,), (_strip_axis(True),), ()
        )
    )
    (parsed,) = parse_stretch_file(text, INE).indicios
    assert parsed.axes == (SecondaryAxisRef(1, "ramal", 0, 123.4),)


def test_ca9_sin_la_marca_del_fundador_el_municipio_con_ramal_falla(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA9 (= CA9 de #902). Sin la marca del fundador, el municipio con algún tramo de eje
    secundario falla con un mensaje fijo. Con la marca, se publica."""
    mark = published_stretches.SECONDARY_STRETCH_TEXT_VALIDATION
    assert published_stretches.secondary_texts_approved()
    monkeypatch.setattr(
        published_stretches,
        "SECONDARY_STRETCH_TEXT_VALIDATION",
        dataclasses.replace(mark, text_hash="0" * 64),
    )
    assert not published_stretches.secondary_texts_approved()
    code, site, err = _publish(tmp_path / "con", secondary=True)
    assert code == 1
    assert (
        f"ERROR {INE}: tramos de indicio: {published_stretches.SECONDARY_TEXTS_NOT_APPROVED}"
        in err.splitlines()
    )
    assert not (site / "discrepancias" / f"{INE}.geojson").exists()
    # Un municipio sin ejes secundarios no depende de esa marca.
    code, site, _ = _publish(tmp_path / "sin", secondary=False)
    assert code == 0 and (site / "discrepancias" / f"{INE}.geojson").exists()
    monkeypatch.undo()
    code, site, _ = _publish(tmp_path / "otra", secondary=True)
    assert code == 0 and len(_document(site)["features"]) == 2
