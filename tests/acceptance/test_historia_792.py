"""Historia #792: las astillas del límite municipal no son sujeto de discrepancia (ADR 0083,
enmienda del 2026-12-12). Todo SINTÉTICO: ninguna vía, id ni coordenada reales."""

import dataclasses
import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.discrepancy_files.geojson_reader import read_report
from parcel_intel.adapters.road_layer_files import livestock_layer_to_geojson_text
from parcel_intel.adapters.trail_layers import GeoJsonTrailLayerReader
from parcel_intel.adapters.trail_layers.livestock_trail_pieces_reader import LAYER_PROPERTY_KEYS
from parcel_intel.cli import main
from parcel_intel.domain import livestock_trail_route as route
from parcel_intel.domain.discrepancy_detection import (
    criterion_label,
    detect_municipal_discrepancies,
    indicio_public_base_id,
)
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport, TrailLayer
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.livestock_trail import LivestockTrail
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    MunicipalLivestockTrailLayer,
)
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.trail import SourceKind, Trail
from tests.trail_factories import (
    MUNICIPALITY,
    line_shape,
    make_layer,
    make_trail,
    strip_shape,
)

pytestmark = pytest.mark.acceptance

VIA: SourceKind = "via_pecuaria_oficial"
IGN: SourceKind = "ign_red_transporte"
LENGTH = 1000.0
_D = date(2026, 11, 26)


def _strip(index: int, width: float) -> Geometry:
    """Franja de `width` × 1000 m, separada 5 km de las demás."""
    y0 = index * 5000.0
    return strip_shape(0.0, y0, LENGTH, y0 + width)


def _width(index: int, width: float) -> float:
    return route.mean_width_m(_strip(index, width))


def _via_trail(identifier: str, index: int, width: float, source_width: float | None) -> Trail:
    return make_trail(identifier, VIA, _strip(index, width), source_mean_width_m=source_width)


def _detect(trails: list[Trail], ign: list[Trail] | None = None) -> MunicipalDiscrepancyReport:
    far = make_trail("FAR", IGN, line_shape((0.0, -50000.0), (LENGTH, -50000.0)))
    layers: list[TrailLayer] = [
        make_layer(VIA, trails),
        make_layer(IGN, [far, *(ign or [])]),
    ]
    return detect_municipal_discrepancies(MUNICIPALITY, layers, [])


def _subjects(report: MunicipalDiscrepancyReport) -> set[str]:
    return {r.discrepancy.subject.trail_id for r in report.records}


def _ids(report: MunicipalDiscrepancyReport, subject: str) -> list[tuple[object, ...]]:
    return [
        (
            r.record_id,
            indicio_public_base_id(r.discrepancy),
            r.predecessor_public_id,
            r.earlier_public_ids,
        )
        for r in report.records
        if r.discrepancy.subject.trail_id == subject
    ]


def test_ca1_la_astilla_absoluta_no_es_sujeto() -> None:
    """Dado un sujeto `via_pecuaria_oficial` con anchura media < 1,0 m (astilla absoluta),
    cuando se detectan discrepancias, entonces no genera ningún indicio frente a ninguna
    fuente."""
    thin = _via_trail("ABS", 0, 0.5, source_width=0.5)
    control = _via_trail("CTL", 1, 12.0, source_width=12.0)

    report = _detect([thin, control])

    assert "ABS" not in _subjects(report)
    assert "CTL" in _subjects(report)  # el control discrimina: sin astilla sí hay indicio
    # También sin anchura de la vía (capa anterior): la absoluta se aplica igual.
    assert "ABS" not in _subjects(_detect([_via_trail("ABS", 0, 0.5, source_width=None)]))


def test_ca2_la_astilla_relativa_no_es_sujeto_y_las_desigualdades_son_estrictas() -> None:
    """Dada una pieza con anchura media < 8,0 m y < 0,35 × `anchura_media_via_m` (astilla
    relativa), cuando se detectan discrepancias, entonces no genera indicios. Desigualdades
    estrictas: una pieza de 8,0 m exactos o de cociente 0,35 exacto sí es sujeto."""
    piece = _width(0, 5.0)
    rel = _via_trail("REL", 0, 5.0, source_width=19.5)
    report = _detect([rel])
    assert "REL" not in _subjects(report)

    assert route.sliver_kind(8.0, 1000.0) is None
    assert route.sliver_kind(7.0, 20.0) is None  # cociente exacto 0,35
    assert route.sliver_kind(piece, piece / 0.35 + 0.01) == "relativa"
    assert route.sliver_kind(piece, piece / 0.35 - 0.01) is None
    assert "CTL" in _subjects(_detect([_via_trail("CTL", 1, 12.0, source_width=19.5)]))


def test_ca3_los_controles_negativos_conservan_sus_indicios_y_ids() -> None:
    """Controles negativos (fixtures sintéticas): una vía estrecha real (pieza 5,6 m, vía
    5,6 m, cociente 1,0) y una pieza legítima recortada (22,75 m frente a 38,9 m, cociente
    0,58) siguen generando los mismos indicios, con el mismo `record_id` y el mismo id público
    que antes del cambio."""
    narrow = _via_trail("NAR", 0, 5.6, source_width=_width(0, 5.6))
    clipped = _via_trail("CLI", 1, 22.75, source_width=_width(1, 22.75) / 0.58)
    before = _detect(
        [
            dataclasses.replace(narrow, source_mean_width_m=None),
            dataclasses.replace(clipped, source_mean_width_m=None),
        ]
    )
    after = _detect([narrow, clipped])

    assert _ids(after, "NAR") and _ids(after, "CLI")
    assert _ids(after, "NAR") == _ids(before, "NAR")
    assert _ids(after, "CLI") == _ids(before, "CLI")


def test_ca4_la_astilla_sigue_siendo_contraparte() -> None:
    """Una pieza astilla sigue siendo contraparte como hoy: con la misma entrada, los
    registros cuyo sujeto es de otra fuente son idénticos antes y después del cambio (mismo
    `record_id`, id público, `predecesor` y `predecesores_anteriores`)."""
    sliver_after = _via_trail("REL", 0, 5.0, source_width=30.0)
    sliver_before = dataclasses.replace(sliver_after, source_mean_width_m=None)
    ign = make_trail("RD", IGN, line_shape((0.0, 25.0), (LENGTH, 25.0)))

    before = _detect([sliver_before], [ign])
    after = _detect([sliver_after], [ign])

    assert "REL" not in _subjects(after)
    assert _ids(before, "RD") == _ids(after, "RD")
    assert _ids(after, "RD")  # no es vacuo


def _layer_with_source_width() -> MunicipalLivestockTrailLayer:
    ring = ((0.0, 0.0), (10.0, 0.0), (10.0, 3.0), (0.0, 3.0), (0.0, 0.0))
    piece_ring = ((0.0, 0.0), (1.0, 0.0), (1.0, 3.0), (0.0, 3.0), (0.0, 0.0))
    idem = Provenance("idem", "https://example.invalid/idem", _D, "CC BY 4.0")
    full = Geometry((ring,), 25830)
    source = LivestockTrail("Vereda", "V", "28043", "C", "A", 10.0, 99.0, full, idem)
    geometry = Geometry((piece_ring,), 25830)
    piece = ClippedLivestockTrail(source, geometry, 3.0, 0.1)
    boundary = MunicipalBoundary("28043", "Municipio", geometry, idem)
    return MunicipalLivestockTrailLayer(boundary, (piece,))


def test_ca5_la_capa_derivada_lleva_la_anchura_de_la_via_y_el_resto_no_cambia() -> None:
    """`vias-pecuarias-municipios --sin-red` escribe en cada pieza de la capa derivada
    `anchura_media_via_m` (anchura media 2·área/perímetro del elemento completo de la IDEM
    antes del recorte, EPSG:25830, 2 decimales). El resto del fichero no cambia byte a byte;
    `publicar-capas` da los mismos ficheros y el lector estricto de `publicar-franja`
    (`LAYER_PROPERTY_KEYS`) acepta la clave nueva."""
    text = livestock_layer_to_geojson_text(_layer_with_source_width())
    document = json.loads(text)
    properties = document["features"][0]["properties"]

    assert properties["anchura_media_via_m"] == 2.31  # 2·30/26
    assert "anchura_media_via_m" in LAYER_PROPERTY_KEYS
    assert set(properties) <= LAYER_PROPERTY_KEYS
    # Quitar solo la línea de la clave nueva deja el fichero que había antes, byte a byte
    # salvo esa línea: el JSON restante es el mismo documento sin la clave.
    old_text = "".join(
        line for line in text.splitlines(keepends=True) if "anchura_media_via_m" not in line
    )
    del properties["anchura_media_via_m"]
    assert json.loads(old_text) == document
    # `publicar-capas` (route_sink) no copia propiedades: lista blanca propia.
    from parcel_intel.adapters.published_layers.route_sink import PIECE_KEYS

    assert "anchura_media_via_m" not in PIECE_KEYS


def _write_layers(tmp_path: Path, with_width: bool) -> Path:
    derived = tmp_path / "derivada"
    for name in ("vias_pecuarias", "camino_actual", "camino_asfaltado"):
        (derived / name).mkdir(parents=True)
    provenance = {
        "fuente": "SINTÉTICO",
        "url": "https://example.invalid/x",
        "fecha_descarga": "2026-11-26",
        "licencia": "SINTÉTICA",
    }

    def collection(
        source: str, features: list[dict[str, object]], surface: str | None = None
    ) -> str:
        return json.dumps(
            {
                "type": "FeatureCollection",
                "crs": {"type": "name", "properties": {"name": "EPSG:25830"}},
                "properties": {
                    "fuente": source,
                    "municipio": "28043",
                    "procedencia": provenance,
                    **({"superficie": surface} if surface else {}),
                },
                "features": features,
            }
        )

    def polygon(
        identifier: str, index: int, width: float, extra: dict[str, object]
    ) -> dict[str, object]:
        y0 = index * 5000.0
        ring = [[0, y0], [LENGTH, y0], [LENGTH, y0 + width], [0, y0 + width], [0, y0]]
        return {
            "type": "Feature",
            "id": identifier,
            "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {"nombre": "V", "tipo": "Vereda", **extra},
        }

    def key(value: float) -> dict[str, object]:
        return {"anchura_media_via_m": value} if with_width else {}

    features = [
        polygon("ABS", 0, 0.5, key(0.5)),
        polygon("REL", 1, 5.0, key(30.0)),
        polygon("CTL", 2, 12.0, key(12.0)),
    ]
    (derived / "vias_pecuarias" / "28043.geojson").write_text(
        collection(VIA, features), encoding="utf-8"
    )
    far: dict[str, object] = {
        "type": "Feature",
        "id": "FAR",
        "geometry": {"type": "LineString", "coordinates": [[0, -50000], [LENGTH, -50000]]},
        "properties": {},
    }
    (derived / "camino_actual" / "28043.geojson").write_text(
        collection(IGN, [far]), encoding="utf-8"
    )
    (derived / "camino_asfaltado" / "28043.geojson").write_text(
        collection(IGN, [], "paved"), encoding="utf-8"
    )
    return derived


def _run(derived: Path, out: Path) -> int:
    parser = main._build_parser()
    args = parser.parse_args(
        ["discrepancias", "--municipio", "28043", "--entrada", str(derived), "--salida", str(out)]
    )
    return int(main._discrepancias(args))


def test_ca6_capa_anterior_aplica_solo_la_absoluta_y_avisa(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Con una capa derivada anterior (sin `anchura_media_via_m`), `discrepancias` aplica solo
    la astilla absoluta, no falla y avisa por municipio: `aviso <ine>: N piezas de vía
    pecuaria sin anchura de la vía completa; regenera con vias-pecuarias-municipios
    --sin-red`."""
    derived = _write_layers(tmp_path, with_width=False)

    assert _run(derived, tmp_path / "salida") == 0

    captured = capsys.readouterr()
    assert (
        "aviso 28043: 3 piezas de vía pecuaria sin anchura de la vía completa; "
        "regenera con vias-pecuarias-municipios --sin-red"
    ) in captured.err
    report = read_report(tmp_path / "salida" / "interno" / "28043.geojson")
    subjects = {r.discrepancy.subject.trail_id for r in report.records}
    assert "ABS" not in subjects and {"REL", "CTL"} <= subjects


def test_ca7_el_resumen_declara_las_astillas_excluidas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """El resumen de la capa `via_pecuaria_oficial` en el informe interno y en el publicable
    lleva `ids_astilla_limite` (ids de pieza excluidos como sujeto, ordenados) y
    `sin_anchura_via` (recuento); el lector de informes los lee con `[]` y `0` por defecto en
    informes antiguos. La línea del CLI añade `astillas del límite no evaluadas: N`."""
    derived = _write_layers(tmp_path, with_width=True)
    out = tmp_path / "salida"

    assert _run(derived, out) == 0

    captured = capsys.readouterr()
    assert "astillas del límite no evaluadas: 2" in captured.out
    assert "aviso" not in captured.err
    for kind in ("interno", "publicable"):
        path = out / kind / "28043.geojson"
        layer = next(
            c
            for c in json.loads(path.read_text("utf-8"))["properties"]["capas"]
            if c["fuente"] == VIA
        )
        assert layer["ids_astilla_limite"] == ["ABS", "REL"]
        assert layer["sin_anchura_via"] == 0
        summary = next(s for s in read_report(path).layers if s.source == VIA)
        assert summary.sliver_subject_ids == ("ABS", "REL")
        # Informe antiguo: sin las claves, el lector da `[]` y `0`.
        document = json.loads(path.read_text("utf-8"))
        for capa in document["properties"]["capas"]:
            capa.pop("ids_astilla_limite", None)
            capa.pop("sin_anchura_via", None)
        old = tmp_path / f"viejo_{kind}.geojson"
        old.write_text(json.dumps(document), encoding="utf-8")
        old_summary = next(s for s in read_report(old).layers if s.source == VIA)
        assert old_summary.sliver_subject_ids == () and old_summary.without_source_width == 0


def test_ca8_el_criterio_de_comparacion_no_cambia() -> None:
    """No cambia el criterio de comparación ni su versión (`criterion_label()` igual): va en
    el id público (ADR 0044 §3)."""
    assert criterion_label() == "discrepancia_trazados@4"


@pytest.mark.integration
def test_ca9_integracion_con_los_datos_locales_del_piloto() -> None:
    """[integración] Con los datos locales del piloto, tras la regeneración, los indicios
    publicados no tienen por sujeto ninguna pieza de `ids_astilla_limite`. (El informe de
    diferencias antes/después es local y fuera de git.)"""
    directory = Path("data/derived/discrepancias/interno")
    files = sorted(directory.glob("*.geojson")) if directory.is_dir() else []
    if not files:
        pytest.skip("sin datos locales del piloto (data/ no está en git)")
    for path in files:
        report = read_report(path)
        excluded = {i for s in report.layers if s.source == VIA for i in s.sliver_subject_ids}
        assert not [r for r in report.records if r.discrepancy.subject.trail_id in excluded]


def test_ca10_constantes_adr_leccion_y_comandos() -> None:
    """Las constantes `BOUNDARY_SLIVER_MAX_MEAN_WIDTH_M = 8.0` y
    `BOUNDARY_SLIVER_MAX_WIDTH_RATIO = 0.35` viven en el dominio con la marca «elegidas sobre
    datos del piloto, no validadas», y la enmienda del ADR 0083 queda en `docs/adr/` en la
    misma PR, con lección en `docs/lessons/LESSONS.md` y el cambio documentado en
    `docs/comandos.md`."""
    assert route.BOUNDARY_SLIVER_MAX_MEAN_WIDTH_M == 8.0
    assert route.BOUNDARY_SLIVER_MAX_WIDTH_RATIO == 0.35
    source = Path(route.__file__).read_text("utf-8")
    assert "NO validadas" in source
    adr = next(Path("docs/adr").glob("0083-*.md")).read_text("utf-8")
    assert "Enmienda 2026-12-12 (historia #792)" in adr
    assert "#792" in Path("docs/lessons/LESSONS.md").read_text("utf-8")
    comandos = Path("docs/comandos.md").read_text("utf-8")
    assert "anchura_media_via_m" in comandos and "astillas del límite no evaluadas" in comandos


def test_ca5_lector_deriva_sin_clave_da_none(tmp_path: Path) -> None:
    """Complemento de CA5/CA6: el lector de capas deja `source_mean_width_m` en None."""
    derived = _write_layers(tmp_path, with_width=False)
    layer = GeoJsonTrailLayerReader({VIA: derived / "vias_pecuarias"}).get_layer(VIA, "28043")
    assert layer is not None
    assert all(t.source_mean_width_m is None for t in layer.trails)
