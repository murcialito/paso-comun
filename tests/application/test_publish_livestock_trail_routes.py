"""Caso de uso de #404: comprobación con lo publicado y puerta, antes de escribir. Desde #469,
anchura legal por vía; desde #523, estado jurídico; desde #522, divulgación del tipo."""

from dataclasses import replace
from datetime import date

import pytest

from parcel_intel.application.associate_legal_statuses import AssociateLegalStatusesUseCase
from parcel_intel.application.publish_livestock_trail_routes import (
    PublishLivestockTrailRoutesUseCase,
)
from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain import published_legal_width as plw
from parcel_intel.domain import published_type_text as ptt
from parcel_intel.domain.geometry import Ring
from parcel_intel.domain.inventory_connections import ConnectionLayerElement, ConnectionLayerId
from parcel_intel.domain.legal_status import (
    BOCM_LICENSE,
    BOCM_SOURCE,
    ActScope,
    BulletinDisposition,
    CuratedLegalAct,
    CuratedTrailLegalStatus,
    LegalStatusCatalog,
    bocm_pdf_url,
)
from parcel_intel.domain.legal_width import LegalWidth, LegalWidthCatalog
from parcel_intel.domain.livestock_trail_route import (
    PublishedAxisFile,
    PublishedRouteFile,
    RouteConsistencyError,
    RouteLegalStatusError,
    RouteLegalWidthError,
    RouteSet,
    RouteTypeTextError,
)
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.domain.normative_citation import NormativeCatalog
from parcel_intel.domain.provenance import Provenance, Redistribution
from parcel_intel.domain.publication import NotRedistributableError
from parcel_intel.domain.published_axis import RecordedAxes, RouteAxisMismatchError
from parcel_intel.domain.strip_axis import SecondaryAxisSummary, Segment
from parcel_intel.ports.errors import (
    LegalStatusCatalogFileError,
    LegalWidthCatalogFileError,
    NormativeCatalogFileError,
    StripSkeletonUnavailableError,
)
from parcel_intel.ports.published_trail_layers import PublishedLayerFileError
from tests.domain.test_legal_width import catalog, via
from tests.domain.test_livestock_trail_route import PROVENANCE, WIDE, layer, piece, rect
from tests.fixtures.inventario.sintetico import (
    normativa_con_texto_art4,
    normativa_real,
    normativa_sin_art4,
)
from tests.legal_status_publication_support import FakeStatusCatalog

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")


class FakeCatalogs:
    def __init__(
        self,
        catalogs: dict[str, LegalWidthCatalog] | None = None,
        broken: str | None = None,
    ) -> None:
        self.catalogs = catalogs or {}
        self.broken = broken
        self.reads: list[str] = []

    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        self.reads.append(municipality_code)
        if municipality_code == self.broken:
            raise LegalWidthCatalogFileError(
                f"curated/vias_pecuarias/{municipality_code}/anchuras.json", "vía 2: anchuras"
            )
        return self.catalogs.get(municipality_code)


class FakeNormative:
    def __init__(self, catalog: NormativeCatalog | None = None, broken: bool = False) -> None:
        self._catalog = catalog
        self.broken = broken
        self.reads = 0

    def catalog(self) -> NormativeCatalog:
        self.reads += 1
        if self.broken:
            raise NormativeCatalogFileError("curated/normativa/catalogo.json", "cita 2: texto")
        return self._catalog or normativa_real()


class FakePublished:
    def __init__(self, layers: dict[str, list[tuple[str, str, str]]] | None = None) -> None:
        self.layers = layers or {}
        self.reads: list[tuple[str, str]] = []
        self.error: Exception | None = None

    def read(
        self, layer_id: ConnectionLayerId, municipality_code: str
    ) -> tuple[ConnectionLayerElement, ...] | None:
        self.reads.append((layer_id, municipality_code))
        if self.error is not None:
            raise self.error
        if municipality_code not in self.layers:
            return None
        return tuple(
            ConnectionLayerElement(
                layer="vias_pecuarias",
                identifier=identifier,
                name=name,
                trail_type=trail_type,
                shape=WIDE,
            )
            for identifier, name, trail_type in self.layers[municipality_code]
        )


class Staged[T]:
    """`StagedPublication` de prueba: anota en `log` al colocar o descartar (#1156)."""

    def __init__(self, result: T, log: list[str], name: str) -> None:
        self.result = result
        self.log = log
        self.name = name

    def commit(self) -> T:
        self.log.append(self.name)
        return self.result

    def discard(self) -> None:
        self.log.append(f"descartado {self.name}")


class RecordingSink:
    def __init__(self, log: list[str] | None = None, fail: Exception | None = None) -> None:
        self.published: list[RouteSet] = []
        self.log = log if log is not None else []
        self.fail = fail

    def prepare(self, routes: RouteSet) -> Staged[PublishedRouteFile]:
        if self.fail is not None:
            raise self.fail
        self.published.append(routes)
        return Staged(PublishedRouteFile(path="vias.json", size_bytes=1), self.log, "vias")


class RecordingAxisSink:
    def __init__(self, log: list[str]) -> None:
        self.published: list[RouteSet] = []
        self.log = log

    def prepare(self, routes: RouteSet) -> Staged[PublishedAxisFile]:
        self.published.append(routes)
        result = PublishedAxisFile(path="ejes.json", size_bytes=1, axes=len(routes.axes), lines=0)
        return Staged(result, self.log, "ejes")


class MidlineSkeleton:
    """`StripSkeletonPort` de prueba: la mediana horizontal del rectángulo del anillo (#1148);
    un anillo marcado en `unavailable` no tiene esqueleto."""

    def __init__(self) -> None:
        self.calls = 0
        self.unavailable: set[Ring] = set()

    def skeleton(self, part: Ring, step_m: float) -> tuple[Segment, ...]:
        self.calls += 1
        if part in self.unavailable:
            raise StripSkeletonUnavailableError()
        xs = [p[0] for p in part]
        ys = [p[1] for p in part]
        y = (min(ys) + max(ys)) / 2
        return (((min(xs), y), (max(xs), y)),)


LAYERS = [
    layer("28013", piece("2801301", WIDE), piece("2804302", WIDE)),
    layer("28019"),
    layer("28043", piece("2801301", WIDE)),
]
PUBLISHED = {
    "28013": [("2801301", "Vereda Sintética", "Vereda"), ("2804302", "Vereda Sintética", "Vereda")],
    "28043": [("2801301", "Vereda Sintética", "Vereda")],
}


def _use_case(
    published: FakePublished,
    catalogs: FakeCatalogs | None = None,
    statuses: FakeStatusCatalog | None = None,
    normative: FakeNormative | None = None,
    skeleton: MidlineSkeleton | None = None,
    recorded: tuple[RecordedAxes, ...] = (),
) -> tuple[PublishLivestockTrailRoutesUseCase, RecordingSink]:
    log: list[str] = []
    sink = RecordingSink(log)
    widths = catalogs or FakeCatalogs()
    return (
        PublishLivestockTrailRoutesUseCase(
            published=published,
            sink=sink,
            legal_widths=widths,
            legal_statuses=AssociateLegalStatusesUseCase(statuses or FakeStatusCatalog(), widths),
            normative=normative or FakeNormative(),
            skeleton=skeleton or MidlineSkeleton(),
            axis_sink=RecordingAxisSink(log),
            recorded_axes=recorded,
        ),
        sink,
    )


def test_publica_si_lo_publicado_coincide_y_lee_todos_los_municipios() -> None:
    published = FakePublished(PUBLISHED)
    use_case, sink = _use_case(published)
    routes, file, _ = use_case.execute(LAYERS)
    assert file.path == "vias.json"
    assert sink.published == [routes]
    assert published.reads == [
        ("vias_pecuarias", "28013"),
        ("vias_pecuarias", "28019"),
        ("vias_pecuarias", "28043"),
    ]


@pytest.mark.parametrize(
    ("layers", "detail"),
    [
        ({**PUBLISHED, "28043": []}, "faltan: 2801301"),
        (
            {**PUBLISHED, "28043": [*PUBLISHED["28043"], ("9", "x", "Vereda")]},
            "sobran: 9",
        ),
        (
            {**PUBLISHED, "28043": [("2801301", "Otro", "Vereda")]},
            "cambian nombre o tipo: 2801301",
        ),
        (
            {**PUBLISHED, "28043": [("2801301", "Vereda Sintética", "Cañada")]},
            "cambian nombre o tipo: 2801301",
        ),
        ({**PUBLISHED, "28019": [("2801301", "x", "Vereda")]}, "sobran: 2801301"),
        (
            {**PUBLISHED, "28043": [*PUBLISHED["28043"], *PUBLISHED["28043"]]},
            "id publicado repetido: 2801301",
        ),
    ],
)
def test_lo_publicado_no_corresponde(
    layers: dict[str, list[tuple[str, str, str]]], detail: str
) -> None:
    use_case, sink = _use_case(FakePublished(layers))
    with pytest.raises(RouteConsistencyError) as info:
        use_case.execute(LAYERS)
    assert detail in info.value.reason
    assert sink.published == []


def test_municipio_con_trozos_sin_capa_publicada() -> None:
    use_case, sink = _use_case(FakePublished({"28013": PUBLISHED["28013"]}))
    with pytest.raises(RouteConsistencyError) as info:
        use_case.execute(LAYERS)
    assert (info.value.municipality_code, info.value.reason) == ("28043", "sin capa publicada")
    assert sink.published == []


def test_fichero_publicado_no_valido_se_propaga() -> None:
    published = FakePublished(PUBLISHED)
    published.error = PublishedLayerFileError("roto")
    use_case, sink = _use_case(published)
    with pytest.raises(PublishedLayerFileError):
        use_case.execute(LAYERS)
    assert sink.published == []


def test_trozo_no_redistribuible_no_pasa_la_puerta() -> None:
    internal = replace(PROVENANCE, redistribution=Redistribution.INTERNAL_ONLY)
    layers = [layer("28013", piece("2801301", WIDE, provenance=internal))]
    use_case, sink = _use_case(FakePublished({"28013": [PUBLISHED["28013"][0]]}))
    with pytest.raises(NotRedistributableError):
        use_case.execute(layers)
    assert sink.published == []


# --- Anchura legal (historia #469) ---------------------------------------------------------

RASO = catalog(via("Vereda Sintética", LegalWidth(1, "pendiente_de_deslinde", 20.89)))  # 28180
IN_SCOPE_LAYERS = [
    layer("28013", piece("2818001", WIDE, municipality_code="28180")),
    layer("28043", piece("2804301", WIDE, municipality_code="28043")),
    layer(
        "28052", piece("2813201", WIDE, municipality_code="28132", trail_type="Colada-Abrevadero")
    ),
]
IN_SCOPE_PUBLISHED = {
    "28013": [("2818001", "Vereda Sintética", "Vereda")],
    "28043": [("2804301", "Vereda Sintética", "Vereda")],
    "28052": [("2813201", "Vereda Sintética", "Colada-Abrevadero")],
}


def test_anchura_legal_por_cd_muni_del_tramo_y_lee_los_7_municipios() -> None:
    catalogs = FakeCatalogs({"28180": RASO})
    use_case, sink = _use_case(FakePublished(IN_SCOPE_PUBLISHED), catalogs)
    routes, _, _ = use_case.execute(IN_SCOPE_LAYERS)
    assert catalogs.reads == ["28043", "28013", "28052", "28019", "28170", "28180", "28157"]
    by_code = {route.trail_code: route.legal_width for route in routes.routes}
    casada = by_code["2818001"]
    assert casada is not None and casada.outcome == "con_cifra"
    assert casada.values[0].metres == 20.89
    # Sin catálogo y fuera del ámbito (con un DS_TIPO fuera de la tabla): sin dato, sin fallo.
    assert by_code["2804301"] == plw.NO_LEGAL_WIDTH
    assert by_code["2813201"] == plw.NO_LEGAL_WIDTH
    assert routes.municipalities_with_order == ("28180",)
    assert sink.published == [routes]
    # No cambia nada más de la vía.
    assert [r.route_id for r in routes.routes] == ["vp-2804301", "vp-2813201", "vp-2818001"]


def test_fichero_curado_no_valido_falla_aunque_ninguna_via_lo_use() -> None:
    use_case, sink = _use_case(
        FakePublished(IN_SCOPE_PUBLISHED), FakeCatalogs({"28180": RASO}, broken="28157")
    )
    with pytest.raises(RouteLegalWidthError) as info:
        use_case.execute(IN_SCOPE_LAYERS)
    assert (info.value.municipality_code, info.value.reason) == ("28157", "vía 2: anchuras")
    assert sink.published == []


def test_ds_tipo_desconocido_en_el_ambito_con_orden_falla() -> None:
    layers = [layer("28013", piece("2818001", WIDE, municipality_code="28180", trail_type="Raro"))]
    published = {"28013": [("2818001", "Vereda Sintética", "Raro")]}
    use_case, sink = _use_case(FakePublished(published), FakeCatalogs({"28180": RASO}))
    with pytest.raises(RouteLegalWidthError) as info:
        use_case.execute(layers)
    assert info.value.municipality_code == "28180"
    assert "DS_TIPO desconocido" in info.value.reason
    assert "Raro" not in info.value.reason
    assert sink.published == []


def test_textos_sin_aprobar_no_publican(monkeypatch: pytest.MonkeyPatch) -> None:
    texts = {**plw.PUBLISHED_LEGAL_WIDTH_TEXTS, "LEGAL_WIDTH_NO_DATA": "Anchura legal: ?"}
    monkeypatch.setattr(plw, "PUBLISHED_LEGAL_WIDTH_TEXTS", texts)
    catalogs = FakeCatalogs()
    use_case, sink = _use_case(FakePublished(PUBLISHED), catalogs)
    with pytest.raises(RouteLegalWidthError) as info:
        use_case.execute(LAYERS)
    assert info.value.municipality_code is None
    assert "aprobados" in info.value.reason
    assert catalogs.reads == []
    assert sink.published == []


# --- Estado jurídico (historia #523) -------------------------------------------------------

_BOCM = "BOCM-20130417-22"
_BOCM_URL = bocm_pdf_url(_BOCM)
DESLINDE = LegalStatusCatalog(
    "28180",
    (
        BulletinDisposition(
            _BOCM,
            "BOCM",
            date(2013, 4, 17),
            _BOCM_URL,
            Provenance(BOCM_SOURCE, _BOCM_URL, date(2026, 11, 29), BOCM_LICENSE),
        ),
    ),
    (
        CuratedTrailLegalStatus(
            "Vereda Sintética",
            1,
            (
                CuratedLegalAct(
                    "deslinde_aprobado", _BOCM, ActScope("via_completa"), date(2013, 3, 8)
                ),
            ),
        ),
    ),
)


def test_estado_juridico_por_cd_muni_del_tramo_y_lee_los_7_municipios() -> None:
    statuses = FakeStatusCatalog({"28180": DESLINDE})
    use_case, sink = _use_case(FakePublished(IN_SCOPE_PUBLISHED), statuses=statuses)
    routes, _, _ = use_case.execute(IN_SCOPE_LAYERS)
    assert statuses.calls == ["28043", "28013", "28052", "28019", "28170", "28180", "28157"]
    by_code = {route.trail_code: route.legal_status for route in routes.routes}
    [casada] = by_code["2818001"] or ()
    assert casada.state == "deslindada"
    assert casada.text == f"Vía deslindada (resolución de 8-03-2013, {_BOCM})"
    # Sin fichero y fuera del ámbito (DS_TIPO fuera de la tabla): un elemento sin datos.
    for code in ("2804301", "2813201"):
        [item] = by_code[code] or ()
        assert (item.state, item.text, item.acts) == ("sin_datos", pls.LEGAL_STATUS_NO_DATA, ())
    assert routes.municipalities_with_legal_status == ("28180",)
    assert routes.legal_status_notes is not None
    assert [d.citation for d in routes.legal_status_notes.dispositions] == [_BOCM]
    assert sink.published == [routes]


def test_estado_juridico_fichero_no_valido_falla_aunque_ninguna_via_lo_use() -> None:
    broken = LegalStatusCatalogFileError(
        "curated/vias_pecuarias/28157/estado_juridico.json", "vía 1: actos"
    )
    statuses = FakeStatusCatalog({"28180": DESLINDE, "28157": broken})
    use_case, sink = _use_case(FakePublished(IN_SCOPE_PUBLISHED), statuses=statuses)
    with pytest.raises(RouteLegalStatusError) as info:
        use_case.execute(IN_SCOPE_LAYERS)
    assert info.value.municipality_code == "28157"
    assert sink.published == []


def test_estado_juridico_ds_tipo_desconocido_en_el_ambito_falla() -> None:
    layers = [layer("28013", piece("2818001", WIDE, municipality_code="28180", trail_type="Raro"))]
    published = {"28013": [("2818001", "Vereda Sintética", "Raro")]}
    use_case, sink = _use_case(
        FakePublished(published), statuses=FakeStatusCatalog({"28180": DESLINDE})
    )
    with pytest.raises(RouteLegalStatusError) as info:
        use_case.execute(layers)
    assert info.value.municipality_code == "28180"
    assert info.value.reason == pls.REASON_UNKNOWN_TYPE
    assert sink.published == []


def test_estado_juridico_textos_sin_aprobar_no_leen_nada(monkeypatch: pytest.MonkeyPatch) -> None:
    texts = {**pls.LEGAL_STATUS_TEXTS, "LEGAL_STATUS_NO_DATA": "Sin datos"}
    monkeypatch.setattr(pls, "LEGAL_STATUS_TEXTS", texts)
    statuses = FakeStatusCatalog()
    use_case, sink = _use_case(FakePublished(PUBLISHED), statuses=statuses)
    with pytest.raises(RouteLegalStatusError) as info:
        use_case.execute(LAYERS)
    assert info.value.municipality_code is None
    assert info.value.reason == pls.REASON_TEXTS_NOT_APPROVED
    assert statuses.calls == []
    assert sink.published == []


def test_fallo_de_anchura_antes_que_el_de_estado() -> None:
    statuses = FakeStatusCatalog({"28157": LegalStatusCatalogFileError("x", "y")})
    use_case, sink = _use_case(
        FakePublished(IN_SCOPE_PUBLISHED), FakeCatalogs(broken="28157"), statuses
    )
    with pytest.raises(RouteLegalWidthError):
        use_case.execute(IN_SCOPE_LAYERS)
    assert statuses.calls == []
    assert sink.published == []


# --- Divulgación del tipo (#522) ---------------------------------------------------------


def test_divulgacion_del_tipo_por_via_con_la_cita_del_catalogo() -> None:
    normative = FakeNormative()
    use_case, sink = _use_case(FakePublished(PUBLISHED), normative=normative)
    routes, _, _ = use_case.execute(LAYERS)
    assert normative.reads == 1
    assert routes.type_text_source is not None
    assert routes.type_text_source.citation_id == "ley-3-1995-art-04"
    for route in routes.routes:
        assert route.type_text is not None
        assert route.type_text.text_class == "vereda"
        assert route.type_text.text == ptt.TYPE_TEXT_VEREDA
        assert route.type_text.source is not None
        assert route.type_text.source.url == routes.type_text_source.url
    assert sink.published == [routes]


def test_tipo_desconocido_sale_sin_dato_y_no_falla() -> None:
    """Sintético: un `DS_TIPO` fuera de la tabla (sin orden en su municipio)."""
    layers = [layer("28043", piece("2804301", WIDE, trail_type="Tipo-Inventado"))]
    published = FakePublished({"28043": [("2804301", "Vereda Sintética", "Tipo-Inventado")]})
    use_case, _ = _use_case(published)
    routes, _, _ = use_case.execute(layers)
    [route] = routes.routes
    assert route.type_text == ptt.NO_TYPE_TEXT


@pytest.mark.parametrize(
    ("normative", "needle"),
    [
        (FakeNormative(broken=True), "cita 2: texto"),
        (FakeNormative(normativa_sin_art4()), "cita ley-3-1995-art-04: no está"),
        (
            FakeNormative(normativa_con_texto_art4("Texto inventado del artículo.")),
            "cita ley-3-1995-art-04: no trae como línea completa",
        ),
    ],
)
def test_catalogo_ausente_no_valido_o_sin_la_cita_no_publica(
    normative: FakeNormative, needle: str
) -> None:
    use_case, sink = _use_case(FakePublished(PUBLISHED), normative=normative)
    with pytest.raises(RouteTypeTextError) as info:
        use_case.execute(LAYERS)
    assert needle in info.value.reason
    assert sink.published == []


def test_textos_del_tipo_sin_aprobar_no_publican(monkeypatch: pytest.MonkeyPatch) -> None:
    texts = {**ptt.PUBLISHED_TYPE_TEXTS, "TYPE_TEXT_NO_DATA": "Tipo de vía: ?"}
    monkeypatch.setattr(ptt, "PUBLISHED_TYPE_TEXTS", texts)
    normative = FakeNormative()
    use_case, sink = _use_case(FakePublished(PUBLISHED), normative=normative)
    with pytest.raises(RouteTypeTextError) as info:
        use_case.execute(LAYERS)
    assert "aprobados" in info.value.reason
    assert normative.reads == 0
    assert sink.published == []


# --- Ejes (historia #1148, ADR 0184) -------------------------------------------------------
def _axis_layers() -> tuple[
    list[MunicipalLivestockTrailLayer], dict[str, list[tuple[str, str, str]]]
]:
    layers = [
        layer(
            "28043",
            piece("2804301", WIDE),
            piece("2804302", WIDE, trail_type="Abrevadero"),
            piece("2804303", WIDE, trail_type="Tipo-Inventado"),
            piece("2804304", NO_SKELETON),
        )
    ]
    published = {
        "28043": [
            ("2804301", "Vereda Sintética", "Vereda"),
            ("2804302", "Vereda Sintética", "Abrevadero"),
            ("2804303", "Vereda Sintética", "Tipo-Inventado"),
            ("2804304", "Vereda Sintética", "Vereda"),
        ]
    }
    return layers, published


NO_SKELETON = rect(0, 100, 100, 10)


def _skeleton() -> MidlineSkeleton:
    skeleton = MidlineSkeleton()
    skeleton.unavailable.add(NO_SKELETON.rings[0])
    return skeleton


def test_calcula_el_eje_de_cada_via_no_anejo_y_cuenta_las_que_no_lo_tienen() -> None:
    layers, published = _axis_layers()
    use_case, sink = _use_case(FakePublished(published), skeleton=_skeleton())
    routes, _, _ = use_case.execute(layers)
    by_id = {route.route_id: route for route in routes.routes}
    assert by_id["vp-2804301"].axis_length_m == 100.0
    assert by_id["vp-2804301"].secondary_axes == ()
    assert all(by_id[i].axis_length_m is None for i in ("vp-2804302", "vp-2804303", "vp-2804304"))
    assert [axis.route_id for axis in routes.axes] == ["vp-2804301"]
    [line] = routes.axes[0].lines
    assert (line.number, line.kind, line.km_m, line.gaps_km_m) == (0, "principal", (0.0, 100.0), ())
    assert dict(routes.axis_failures) == {
        "vp-2804302": "anejo",
        "vp-2804303": "tipo_desconocido",
        "vp-2804304": "esqueleto_no_disponible",
    }
    assert sink.log == ["ejes", "vias"]


def test_una_via_de_varios_municipios_tiene_un_solo_eje() -> None:
    use_case, _ = _use_case(FakePublished(PUBLISHED))
    routes, _, _ = use_case.execute(LAYERS)
    assert [axis.route_id for axis in routes.axes] == ["vp-2801301", "vp-2804302"]


def _recorded(length: float | None, *secondary: SecondaryAxisSummary) -> RecordedAxes:
    return RecordedAxes(
        "28043",
        (("vp-2804301", length),),
        (("vp-2804301", tuple(secondary)),) if secondary else (),
    )


def test_compara_con_tramos_indicio_a_0_01_m() -> None:
    layers, published = _axis_layers()
    use_case, sink = _use_case(
        FakePublished(published), skeleton=_skeleton(), recorded=(_recorded(100.0),)
    )
    use_case.execute(layers)
    assert sink.log == ["ejes", "vias"]


@pytest.mark.parametrize(
    "recorded",
    [
        _recorded(100.02),
        _recorded(None),
        _recorded(100.0, SecondaryAxisSummary(1, "parte", None, None, 50.0)),
        RecordedAxes("28043", (("vp-2809999", 10.0),), ()),
    ],
)
def test_si_tramos_indicio_da_otro_eje_falla_y_no_escribe(recorded: RecordedAxes) -> None:
    layers, published = _axis_layers()
    use_case, sink = _use_case(FakePublished(published), skeleton=_skeleton(), recorded=(recorded,))
    with pytest.raises(RouteAxisMismatchError) as info:
        use_case.execute(layers)
    assert info.value.municipality_code == "28043"
    assert sink.log == []


def test_si_vias_json_no_se_puede_preparar_no_se_coloca_ejes_json() -> None:
    """#1156: los dos sinks preparan antes de colocar nada; si falla `vias.json`, el eje
    preparado se descarta y lo publicado no cambia."""
    layers, published = _axis_layers()
    use_case, sink = _use_case(FakePublished(published), skeleton=_skeleton())
    sink.fail = OSError("disco lleno")
    with pytest.raises(OSError, match="disco lleno"):
        use_case.execute(layers)
    assert sink.log == ["descartado ejes"]


# --- Contactos entre vías (historia #1151, ADR 0185) ----------------------------------------
def test_contactos_solo_entre_vias_con_eje_y_en_el_route_set() -> None:
    """Dos vías con eje a 2 m: un contacto. Un abrevadero y una vía sin eje encima de ellas no
    entran."""
    sin_eje = rect(0, -9, 100, 10)
    layers = [
        layer(
            "28043",
            piece("2804301", WIDE),
            piece("2804302", WIDE, trail_type="Abrevadero"),
            piece("2804304", sin_eje),
            piece("2804305", rect(0, 12, 100, 10)),
        )
    ]
    published = {
        "28043": [
            ("2804301", "Vereda Sintética", "Vereda"),
            ("2804302", "Vereda Sintética", "Abrevadero"),
            ("2804304", "Vereda Sintética", "Vereda"),
            ("2804305", "Vereda Sintética", "Vereda"),
        ]
    }
    skeleton = MidlineSkeleton()
    skeleton.unavailable.add(sin_eje.rings[0])
    use_case, _ = _use_case(FakePublished(published), skeleton=skeleton)
    routes, _, _ = use_case.execute(layers)
    [contact] = routes.contacts
    assert (contact.a.route_id, contact.b.route_id) == ("vp-2804301", "vp-2804305")
    assert (contact.a.number, contact.a.km_from_m, contact.a.km_to_m) == (0, 50.0, 50.0)
    assert routes.contact_summary is not None
    assert (routes.contact_summary.pairs_checked, routes.contact_summary.contacts) == (1, 1)


def test_sin_vias_que_se_toquen_no_hay_contactos() -> None:
    layers, published = _axis_layers()
    use_case, _ = _use_case(FakePublished(published), skeleton=_skeleton())
    routes, _, _ = use_case.execute(layers)
    assert routes.contacts == ()
    assert routes.contact_summary is not None and routes.contact_summary.pairs_checked == 0
