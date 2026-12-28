"""Historia #477: `Colada-Abrevadero` entra en la tabla de papeles de los tipos de vía pecuaria."""

import unicodedata
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.adapters.livestock_trails.parsing import parse_wfs_livestock_trails
from parcel_intel.adapters.shapely_geometry import ShapelyEnclosureCover, ShapelyParcelStripCover
from parcel_intel.adapters.shapely_geometry.strip_skeleton import ShapelyStripSkeleton
from parcel_intel.application.associate_legal_widths import AssociateLegalWidthsUseCase
from parcel_intel.application.compute_indicio_stretches import ComputeIndicioStretchesUseCase
from parcel_intel.application.detect_parcel_in_strip import DetectParcelInStripUseCase
from parcel_intel.application.detect_strip_occupation import DetectStripOccupationUseCase
from parcel_intel.domain.discrepancy_report import MunicipalDiscrepancyReport
from parcel_intel.domain.geometry import Geometry, MultiLineGeometry
from parcel_intel.domain.indicio_stretches import MunicipalIndicioStretchReport
from parcel_intel.domain.legal_width import MunicipalLegalWidthReport
from parcel_intel.domain.livestock_trail import (
    LIVESTOCK_TRAIL_LICENSE,
    LIVESTOCK_TRAIL_TYPE_ROLE,
    LivestockTrail,
    UnknownLivestockTrailTypeError,
    livestock_trail_role,
    livestock_trail_to_trail,
)
from parcel_intel.domain.livestock_trail_route import route_id
from parcel_intel.domain.municipal_livestock_trails import (
    MunicipalLivestockTrailLayer,
    livestock_trail_piece_ids,
)
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.published_legal_status import legal_status_unit
from tests import indicio_comparison_support as comparison
from tests.cut_signal_support import ParcelsPort
from tests.legal_width_support import CURATED, REPO, real_layers
from tests.parcel_strip_support import Layers, ParcelStripSink
from tests.strip_occupation_support import FakeSigpac, OccupationSink, sigpac_of
from tests.strip_sources_support import piece

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

PIECES = ("2813203", "2813204")
# `2813204` está en la fixture cruda pero fuera del término de Chinchón: el recorte con el
# límite del IGN la descarta, así que en la capa recortada solo queda `2813203`.
IN_LAYER = ("2813203",)
FIXTURE = REPO / "tests/fixtures/livestock_trails/wfs_getfeature_bbox_municipio_28052.xml"


@pytest.fixture(scope="module")
def chinchon(tmp_path_factory: pytest.TempPathFactory) -> MunicipalLivestockTrailLayer:
    layers = real_layers(tmp_path_factory.mktemp("cache"))
    return next(layer for layer in layers if layer.municipality.ine_code == "28052")


def _colada(layer: MunicipalLivestockTrailLayer) -> list[str]:
    return [p.source.trail_code for p in layer.trails if p.source.trail_type == "Colada-Abrevadero"]


def test_ca1_colada_abrevadero_es_via_y_los_otros_conservan_su_papel() -> None:
    """CA1. Dado `Colada-Abrevadero` cuando se pide su papel con `livestock_trail_role` (también
    con espacios de borde o en NFD) entonces devuelve `via`, y los otros 8 valores conservan su
    papel."""
    assert livestock_trail_role("Colada-Abrevadero", "x") == "via"
    assert livestock_trail_role("  Colada-Abrevadero ", "x") == "via"
    assert livestock_trail_role(unicodedata.normalize("NFD", "Colada-Abrevadero"), "x") == "via"
    others = {k: v for k, v in LIVESTOCK_TRAIL_TYPE_ROLE.items() if k != "Colada-Abrevadero"}
    assert others == {
        "Cañada": "via",
        "Cordel": "via",
        "Vereda": "via",
        "Colada": "via",
        "Abrevadero": "anejo",
        "Descansadero": "anejo",
        "Descansadero-Abrevadero": "anejo",
        "Abrevadero-Descansadero": "anejo",
    }


def test_ca2_tipo_desconocido_sigue_lanzando() -> None:
    """CA2. Dado un valor realmente desconocido (p. ej. `Tipo-Inventado`) cuando se pide su
    papel entonces sigue lanzando `UnknownLivestockTrailTypeError` con el mensaje actual."""
    with pytest.raises(UnknownLivestockTrailTypeError) as caught:
        livestock_trail_role("Tipo-Inventado", "2899901")
    assert "DS_TIPO desconocido 'Tipo-Inventado'" in str(caught.value)
    assert "añádelo a LIVESTOCK_TRAIL_TYPE_ROLE" in str(caught.value)


def _fixture_trails() -> list[LivestockTrail]:
    body = FIXTURE.read_bytes()
    provenance = Provenance(
        "idem",
        "https://idem.comunidad.madrid/",
        date(2026, 11, 26),
        LIVESTOCK_TRAIL_LICENSE,
        Redistribution.PUBLIC,
    )
    return [
        LivestockTrail(
            trail_type=raw["trail_type"],
            name=raw["name"],
            municipality_code=raw["municipality_code"],
            municipality_name=raw["municipality_name"],
            trail_code=raw["trail_code"],
            length_m=raw["length_m"],
            area_m2=raw["area_m2"],
            geometry=Geometry(rings=raw["rings"], srid=25830),
            provenance=provenance,
        )
        for raw in parse_wfs_livestock_trails(body)
    ]


def test_ca3_fixture_de_chinchon_sin_fallos_y_las_dos_piezas_son_via() -> None:
    """CA3. Dada la fixture real de Chinchón cuando se convierten todas sus piezas a `Trail`
    entonces ninguna falla, y `2813203` y `2813204` salen con `role = "via"` y su `CD_VP`."""
    trails = {t.trail_code: livestock_trail_to_trail(t) for t in _fixture_trails()}
    assert set(PIECES) <= set(trails)
    for code in PIECES:
        assert trails[code].role == "via"
        assert code in trails[code].identifier


def test_ca4_parcela_en_franja_y_ocupacion_evaluan_las_dos_piezas(
    chinchon: MunicipalLivestockTrailLayer,
) -> None:
    """CA4. Dada la capa de Chinchón con las dos piezas cuando corren `parcela-en-franja` y
    `ocupacion-franja` (con fixtures y sin red) entonces el municipio no falla y las piezas
    `2813203` y `2813204` son evaluadas como las demás vías (no quedan en `sin_datos` por tipo
    desconocido)."""
    strip = DetectParcelInStripUseCase(
        Layers(chinchon),
        lambda _code: ParcelsPort([]),
        ShapelyParcelStripCover(),
        ParcelStripSink(),
        900.0,
    ).execute("28052")
    evaluated = {r.piece_id: r.assessment for r in strip.pieces}
    assert strip.pieces
    for code in IN_LAYER:
        assert evaluated[code].outcome in ("sin_indicio", "indicio", "no_evaluable")

    occupation = DetectStripOccupationUseCase(
        Layers(chinchon),
        FakeSigpac(sigpac_of(ine="28052")),
        ShapelyEnclosureCover(),
        OccupationSink(),
    ).execute("28052")
    assert occupation.outcome != "sin_datos"
    ids = {r.piece_id for r in occupation.pieces}
    assert set(IN_LAYER) <= ids


def test_ca5_el_indicio_sobre_la_pieza_ya_no_sale_tipo_desconocido(
    chinchon: MunicipalLivestockTrailLayer,
) -> None:
    """CA5. Dado un indicio de discrepancia sobre `2813203` cuando se calcula su eje entonces ya
    no sale `sin_eje_tipo_desconocido` por el tipo (puede salir otro motivo legítimo, p. ej.
    geometría). Se calcula con `ComputeIndicioStretchesUseCase` (#458) sobre la capa real de
    Chinchón y un indicio sintético que recorre la pieza."""
    ids = dict(zip(livestock_trail_piece_ids(chinchon.trails), chinchon.trails, strict=True))
    [(piece_id, piece)] = [(pid, p) for pid, p in ids.items() if p.source.trail_code == "2813203"]
    ring = piece.geometry.rings[0]
    zone = MultiLineGeometry(lines=(tuple(ring[: max(2, len(ring) // 2)]),), srid=25830)
    rec = comparison.record("ca5", zone, subject_trail_id=piece_id)

    class _Reports:
        def get_report(self, municipality_code: str) -> MunicipalDiscrepancyReport:
            return comparison.report(rec, municipality_code=municipality_code)

    class _Layers:
        def get_layer(self, municipality_code: str) -> MunicipalLivestockTrailLayer:
            return chinchon

    written: list[MunicipalIndicioStretchReport] = []

    class _Sink:
        def write(self, report: MunicipalIndicioStretchReport) -> None:
            written.append(report)

    result = ComputeIndicioStretchesUseCase(
        _Reports(), _Layers(), ShapelyStripSkeleton(), _Sink(), ("28052",)
    ).execute("28052")
    assert result is not None
    [indicio] = result.indicios
    assert indicio.route_id == route_id("2813203")
    assert indicio.no_axis_reason != "sin_eje_tipo_desconocido"


def test_ca6_los_tests_con_tipo_desconocido_usan_un_valor_sintetico() -> None:
    """CA6. Dados los tests que usaban `Colada-Abrevadero` como ejemplo de tipo desconocido
    cuando se ejecuta la suite entonces siguen probando el fallo con un valor sintético
    inexistente, y los que la usan como pieza real esperan `via`."""
    root = REPO / "tests"
    for name in (
        "acceptance/test_historia_283.py",
        "application/test_associate_legal_widths.py",
        "domain/test_published_legal_status.py",
    ):
        assert "Tipo-Inventado" in (root / name).read_text(encoding="utf-8")
    assert livestock_trail_role("Colada-Abrevadero", "2813203") == "via"


def test_ca7_comandos_por_municipio_con_la_pieza_de_28132_sin_fallo(
    chinchon: MunicipalLivestockTrailLayer,
) -> None:
    """CA7. Dados los comandos con `--ambito` cuando se revisa qué comandos llaman a
    `livestock_trail_role` entonces cada uno tiene su test con una pieza `Colada-Abrevadero` de
    28132 en la capa de Chinchón que muestra el comportamiento resultante (sin fallo)."""
    assert "2813203" in _colada(chinchon)
    # anchuras-legales / publicar-vias: tramo de otro CD_MUNI, no se asocia y no falla.
    [report] = AssociateLegalWidthsUseCase(CuratedLegalWidthCatalog(CURATED)).execute(
        (chinchon,), ["28052"]
    )
    assert isinstance(report, MunicipalLegalWidthReport)
    assert not {m.trail_code for m in report.matches} & set(PIECES)
    assert report.other_municipality_trails >= 1
    # estado-juridico / publicar-discrepancias: fuera del ámbito, «sin_datos», sin fallo.
    source = next(p.source for p in chinchon.trails if p.source.trail_code == "2813203")
    unit = legal_status_unit(
        piece(
            "VP-2813203",
            code=source.trail_code,
            name=source.name,
            trail_type=source.trail_type,
            municipality="28132",
        ),
        None,
        False,
    )
    assert unit is not None and unit.state == "sin_datos"


def test_ca8_documentacion() -> None:
    """CA8. Dada la documentación cuando se revisa la PR entonces el docstring de
    `livestock_trail.py`, `REGISTRY.md` y una enmienda al ADR 0029 recogen que
    `Colada-Abrevadero` entra como `via`, y los ADR 0073/0083/0088/0090 remiten a ella."""
    texts = {
        "src/parcel_intel/domain/livestock_trail.py": "#477",
        "src/parcel_intel/sources/REGISTRY.md": "Colada-Abrevadero",
        "docs/lessons/LESSONS.md": "#477",
    }
    for path, needle in texts.items():
        assert needle in (REPO / path).read_text(encoding="utf-8"), path
    adr = Path(REPO / "docs/adr")
    for number in ("0029", "0073", "0083", "0088", "0090"):
        [adr_file] = adr.glob(f"{number}-*.md")
        text = adr_file.read_text(encoding="utf-8")
        assert "#477" in text and "Colada-Abrevadero" in text, number
    registry = (REPO / "src/parcel_intel/sources/REGISTRY.md").read_text(encoding="utf-8")
    assert "`Colada-Abrevadero` (solo 28132, fuera del ámbito) no entra" not in registry


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca9_ambito_real_en_local() -> None:
    """CA9. [integración, local] Dado el caché real cuando el fundador ejecuta
    `parcela-en-franja --ambito` y `ocupacion-franja --ambito` entonces terminan con 0 en los 7
    municipios (no cabe en Actions: Catastro rechaza sus peticiones)."""
    pytest.skip("Se pasa a mano en local: ver la descripción de la PR.")
