"""Tipos de documento paginados `plano_real_sitio` (Loup 1810) y `topografia_grabada` (Aguirre
1775) — historia #536, ADR 0110. Todo sintético: ninguna imagen ni PDF reales."""

import dataclasses
import re
from datetime import UTC, date, datetime
from typing import Any, get_args

import pytest

from parcel_intel.domain.digitization import (
    LABEL_FORBIDDEN_KINDS,
    DigitizedTrail,
    ForbiddenTrailLabelError,
    InvalidDigitizationError,
    check_trail_labels,
)
from parcel_intel.domain.geometry import LineGeometry
from parcel_intel.domain.georeferencing import (
    _PROVENANCE_SOURCE_PATTERNS,
    _UNIT_ID_RE,
    DRAWN_DOCUMENT_THRESHOLDS,
    IGN_HISTORIC_LICENSE,
    THRESHOLD_POLICY,
    UNIT_ID_PREFIX,
    ControlPoint,
    ControlPointSet,
    GeoreferenceThresholds,
    GeoreferenceUnit,
    UnitSpec,
    WorkingImage,
    WorkingImageKind,
    check_acceptable,
    fit_affine,
    thresholds_m,
    unit_thresholds,
)
from parcel_intel.domain.historic_trail import (
    HISTORIC_SOURCE_KIND,
    PAGED_DOCUMENTS,
    UNIT_ID_PATTERN,
    HistoricDocumentKind,
    HistoricTrail,
    PagedDocumentKind,
    SheetDocumentKind,
    derived_work_attribution,
    is_paged,
    paged_document_id,
    paged_page,
)
from parcel_intel.domain.provenance import Provenance, Redistribution

_NOW = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
LOUP_URL = "https://www.ign.es/web/catalogo-cartoteca/resources/html/009572.html"
AGUIRRE_URL = (
    "https://bibliotecavirtualmadrid.comunidad.madrid/bvmadrid_publicacion/es/consulta/"
    "registro.do?id=23827"
)
LOUP_SOURCE_P3 = (
    "Santiago Loup, Planos del Real Sitio de Aranjuez, Cartoteca del IGN, signatura G-10-1, "
    "página 3"
)
AGUIRRE_SOURCE_P7 = (
    "Domingo de Aguirre, Topografía del Real Sitio de Aranjuez, Biblioteca Regional de Madrid, "
    "signatura Mp.VI/31, página 7"
)


def loup_spec(**overrides: Any) -> UnitSpec:
    values: dict[str, Any] = {
        "unit_id": "loup1810-p03-h1",
        "document_id": "loup1810-p03",
        "document_kind": "plano_real_sitio",
        "municipality_code": "28013",
        "document_date": date(1810, 1, 1),
        "document_date_precision": "year",
        "scale_denominator": None,
        "image_kind": "pagina_pdf",
        "image_url": LOUP_URL,
        "image_sha256": "a" * 64,
        "image_width_px": 1000,
        "image_height_px": 800,
        "image_retrieved_at": date(2026, 12, 1),
        "provenance_source": LOUP_SOURCE_P3,
        "georeferenced_by": "murcialito",
        "georeferenced_at": _NOW,
    }
    values.update(overrides)
    return UnitSpec(**values)


def aguirre_spec(**overrides: Any) -> UnitSpec:
    values: dict[str, Any] = {
        "unit_id": "aguirre1775-p07-h1",
        "document_id": "aguirre1775-p07",
        "document_kind": "topografia_grabada",
        "document_date": date(1775, 1, 1),
        "scale_denominator": 4100,
        "image_url": AGUIRRE_URL,
        "provenance_source": AGUIRRE_SOURCE_P7,
    }
    values.update(overrides)
    return loup_spec(**values)


def sheet_spec(**overrides: Any) -> UnitSpec:
    values: dict[str, Any] = {
        "unit_id": "280075-w1",
        "document_id": "280075",
        "document_kind": "planimetria",
        "document_date": date(1875, 8, 6),
        "document_date_precision": "day",
        "scale_denominator": 25000,
        "image_kind": "wms_render",
        "image_url": "https://www.ign.es/wms/minutas-cartograficas?x=1",
        "provenance_source": "Planimetría de Colmenar de Oreja, IGN, documento 280075",
    }
    values.update(overrides)
    return loup_spec(**values)


def points(noise_scale: float = 1.0) -> tuple[ControlPoint, ...]:
    """Ocho puntos SINTÉTICOS en los cuatro cuadrantes de una imagen de 1000 x 800 px: afín
    exacta (2 m/px) más un ruido fijo multiplicado por `noise_scale`."""
    pixels = [
        (100.0, 100.0),
        (900.0, 150.0),
        (500.0, 400.0),
        (150.0, 700.0),
        (850.0, 650.0),
        (300.0, 300.0),
        (700.0, 500.0),
        (420.0, 90.0),
    ]
    noise = [(0.4, -0.3), (-0.2, 0.5), (0.1, 0.1), (-0.5, -0.2)] * 2
    return tuple(
        ControlPoint(
            point_id=f"P{i + 1:02d}",
            col=col,
            row=row,
            target=(
                440000.0 + 2.0 * col + dx * noise_scale,
                4430000.0 - 2.0 * row + dy * noise_scale,
            ),
            coordinate_source="PNOA 1:1.000",
            description="esquina de una calle arbolada",
            retained=True,
            discard_reason=None,
        )
        for i, ((col, row), (dx, dy)) in enumerate(zip(pixels, noise, strict=True))
    )


def points_with_loo(target_loo_m: float) -> tuple[ControlPoint, ...]:
    """Los mismos puntos con el ruido escalado para que el RMSE LOO valga `target_loo_m`
    (el ajuste es lineal en el ruido, así que el LOO también)."""
    base = fit_affine(points()).loo_rmse_m
    return points(target_loo_m / base)


def image(spec: UnitSpec, **overrides: Any) -> WorkingImage:
    paged = is_paged(spec.document_kind)
    license_ = (
        PAGED_DOCUMENTS[spec.document_kind].license  # type: ignore[index]
        if paged
        else IGN_HISTORIC_LICENSE
    )
    values: dict[str, Any] = {
        "kind": spec.image_kind,
        "sha256": spec.image_sha256,
        "width_px": spec.image_width_px,
        "height_px": spec.image_height_px,
        "format": "image/jpeg" if paged else "image/png",
        "provenance": Provenance(
            source=spec.provenance_source,
            url=spec.image_url,
            retrieved_at=date(2026, 12, 1),
            license=license_,
            redistribution=Redistribution.INTERNAL_ONLY,
        ),
    }
    values.update(overrides)
    return WorkingImage(**values)


def unit(spec: UnitSpec, **image_overrides: Any) -> GeoreferenceUnit:
    pts = points()
    return GeoreferenceUnit(
        spec=spec,
        image=image(spec, **image_overrides),
        control_points=ControlPointSet(pts, "c" * 64),
        fit=fit_affine(pts),
    )


# --- Vocabulario --------------------------------------------------------------------------


def test_cinco_tipos_y_particion_hoja_paginado() -> None:
    kinds = get_args(HistoricDocumentKind)
    assert kinds == (
        "planimetria",
        "mtn50",
        "minuta_mtn50",
        "plano_real_sitio",
        "topografia_grabada",
    )
    assert set(get_args(SheetDocumentKind)) | set(get_args(PagedDocumentKind)) == set(kinds)
    assert not set(get_args(SheetDocumentKind)) & set(get_args(PagedDocumentKind))
    assert set(PAGED_DOCUMENTS) == set(get_args(PagedDocumentKind))
    assert [is_paged(k) for k in kinds] == [False, False, False, True, True]
    assert HISTORIC_SOURCE_KIND["plano_real_sitio"] == "plano_real_sitio_historico"
    assert HISTORIC_SOURCE_KIND["topografia_grabada"] == "topografia_grabada_historica"


def test_slugs_de_la_tabla_son_los_del_patron() -> None:
    slugs = {document.slug for document in PAGED_DOCUMENTS.values()}
    assert slugs == {"loup1810", "aguirre1775"}
    paged_part = re.search(r"\(\?:([a-z0-9|]+)\)-p", UNIT_ID_PATTERN)
    assert paged_part is not None
    assert set(paged_part.group(1).split("|")) == slugs


def test_tabla_de_documentos_paginados() -> None:
    loup = PAGED_DOCUMENTS["plano_real_sitio"]
    aguirre = PAGED_DOCUMENTS["topografia_grabada"]
    assert (loup.year, loup.pages, loup.scale_denominator) == (1810, 11, None)
    assert (aguirre.year, aguirre.pages, aguirre.scale_denominator) == (1775, 16, 4100)
    assert loup.catalog_url == LOUP_URL
    assert aguirre.catalog_url == AGUIRRE_URL
    assert loup.provenance_source.format(page=3) == LOUP_SOURCE_P3
    assert aguirre.provenance_source.format(page=7) == AGUIRRE_SOURCE_P7
    assert loup.license == "CC-BY 4.0 ign.es"
    assert aguirre.license == "Public Domain Mark 1.0"


@pytest.mark.parametrize(
    ("unit_id", "matches"),
    [
        ("280075-w1", True),
        ("0606-h2", True),
        ("c0606-w1", True),
        ("loup1810-p03-h1", True),
        ("aguirre1775-p16-h2", True),
        ("loup1810-p03-w1", False),
        ("cloup1810-p03-h1", False),
        ("loup1810-p3-h1", False),
        ("aguirre1776-p07-h1", False),
        ("loup1810-p03", False),
    ],
)
def test_patron_unico_del_unit_id(unit_id: str, matches: bool) -> None:
    assert bool(re.fullmatch(UNIT_ID_PATTERN, unit_id)) is matches
    assert bool(_UNIT_ID_RE.fullmatch(unit_id)) is matches


@pytest.mark.parametrize("unit_id", ["loup1810-p00-h1", "loup1810-p12-h1", "aguirre1775-p17-h1"])
def test_paginas_fuera_del_pdf_casan_el_patron_pero_no_la_unidad(unit_id: str) -> None:
    kind = "plano_real_sitio" if unit_id.startswith("loup") else "topografia_grabada"
    document_id = unit_id.rsplit("-h", 1)[0]
    builder = loup_spec if kind == "plano_real_sitio" else aguirre_spec
    with pytest.raises(ValueError, match="document_id de") as error:
        builder(unit_id=unit_id, document_id=document_id)
    assert document_id not in str(error.value)


def test_paged_document_id_y_paged_page() -> None:
    assert paged_document_id("plano_real_sitio", 3) == "loup1810-p03"
    assert paged_document_id("topografia_grabada", 16) == "aguirre1775-p16"
    assert paged_page("loup1810-p03") == 3
    assert paged_page("aguirre1775-p16") == 16
    for bad in (0, 12, True):
        with pytest.raises(ValueError):
            paged_document_id("plano_real_sitio", bad)
    for bad_id in ("loup1810-3", "otro1810-p03", "280075"):
        with pytest.raises(ValueError):
            paged_page(bad_id)


# --- Invariantes de UnitSpec (CA1) ----------------------------------------------------------


def test_unidades_validas() -> None:
    assert loup_spec().scale_denominator is None
    assert aguirre_spec().scale_denominator == 4100
    assert UNIT_ID_PREFIX["plano_real_sitio"] == UNIT_ID_PREFIX["topografia_grabada"] == ""


_INCOHERENT: dict[str, tuple[dict[str, Any], str]] = {
    "año distinto": ({"document_date": date(1811, 1, 1)}, "document_date"),
    "precisión día": ({"document_date_precision": "day"}, "document_date_precision"),
    "escala con valor en Loup": ({"scale_denominator": 9876}, "scale_denominator"),
    "escala booleana": ({"scale_denominator": True}, "scale_denominator"),
    "imagen de WMS": ({"image_kind": "wms_render"}, "image_kind"),
    "otra URL": ({"image_url": "https://example.invalid/plano-xyz"}, "image_url"),
    "procedencia de otra página": (
        {"provenance_source": LOUP_SOURCE_P3.replace("página 3", "página 4")},
        "provenance_source",
    ),
    "unit_id de otra página": ({"unit_id": "loup1810-p04-h1"}, "unit_id"),
    "unit_id sin forma": ({"unit_id": "loup1810-x99"}, "unit_id"),
    "document_id de Aguirre": ({"document_id": "aguirre1775-p03"}, "document_id"),
}


@pytest.mark.parametrize("case", sorted(_INCOHERENT))
def test_dato_incoherente_falla_sin_repetir_el_valor(case: str) -> None:
    overrides, field = _INCOHERENT[case]
    with pytest.raises(ValueError) as error:
        loup_spec(**overrides)
    message = str(error.value)
    assert message.startswith(field)
    for value in overrides.values():
        if isinstance(value, str):
            assert value not in message
        elif isinstance(value, int) and not isinstance(value, bool):
            assert str(value) not in message


def test_aguirre_exige_su_escala_nominal() -> None:
    for bad in (None, 4000, 25000):
        with pytest.raises(
            ValueError, match="scale_denominator de topografia_grabada debe ser 4100"
        ):
            aguirre_spec(scale_denominator=bad)


@pytest.mark.parametrize("kind", get_args(SheetDocumentKind))
def test_tipos_de_hoja_no_admiten_pagina_pdf_ni_escala_nula(kind: str) -> None:
    examples: dict[str, dict[str, Any]] = {
        "planimetria": {},
        "mtn50": {
            "unit_id": "0606-w1",
            "document_id": "0606",
            "scale_denominator": 50000,
            "provenance_source": "Primera edición MTN50, IGN, hoja 0606",
        },
        "minuta_mtn50": {
            "unit_id": "c0606-w1",
            "document_id": "0606",
            "document_date_precision": "year",
            "image_kind": "original_cnig",
            "provenance_source": "Minuta MTN50, IGN, hoja 0606",
        },
    }
    base = {"document_kind": kind, **examples[kind]}
    assert sheet_spec(**base).document_kind == kind
    with pytest.raises(ValueError, match="pagina_pdf solo vale"):
        sheet_spec(**{**base, "image_kind": "pagina_pdf"})
    with pytest.raises(ValueError, match="scale_denominator"):
        sheet_spec(**{**base, "scale_denominator": None})


# --- Umbrales (CA11) ------------------------------------------------------------------------


def test_politica_de_umbral_exhaustiva() -> None:
    assert set(THRESHOLD_POLICY) == set(get_args(HistoricDocumentKind))
    assert {k for k, v in THRESHOLD_POLICY.items() if v == "absoluto"} == set(PAGED_DOCUMENTS)
    assert set(_PROVENANCE_SOURCE_PATTERNS) == set(get_args(HistoricDocumentKind))


def test_umbrales_por_tipo() -> None:
    assert unit_thresholds(sheet_spec()) == GeoreferenceThresholds(15.0, 35.0, "1:25000")
    assert unit_thresholds(sheet_spec(scale_denominator=50000)) == GeoreferenceThresholds(
        30.0, 70.0, "1:50000"
    )
    assert thresholds_m(25000) == (15.0, 35.0)  # no cambia
    assert DRAWN_DOCUMENT_THRESHOLDS == GeoreferenceThresholds(
        20.0, 45.0, "documento dibujado, umbral absoluto"
    )
    assert unit_thresholds(loup_spec()) == DRAWN_DOCUMENT_THRESHOLDS
    # Aguirre tiene escala nominal y aun así va con el umbral absoluto (1:4.100 daría 2,46 m).
    assert unit_thresholds(aguirre_spec()) == DRAWN_DOCUMENT_THRESHOLDS


def test_loo_de_18_m_aceptable_en_loup_y_rechazado_en_planimetria() -> None:
    pts = points_with_loo(18.0)
    fit = fit_affine(pts)
    assert fit.loo_rmse_m == pytest.approx(18.0)
    assert fit.max_residual_m <= 35.0
    assert check_acceptable(pts, fit, loup_spec()).ok
    assert check_acceptable(pts, fit, aguirre_spec()).ok
    verdict = check_acceptable(pts, fit, sheet_spec())
    assert not verdict.ok
    assert verdict.reasons == ("rmse_loo 18.00 m > umbral 15.00 m (1:25000)",)


def test_motivo_del_umbral_absoluto_lleva_su_rotulo() -> None:
    pts = points_with_loo(21.0)
    verdict = check_acceptable(pts, fit_affine(pts), loup_spec())
    assert verdict.reasons == (
        "rmse_loo 21.00 m > umbral 20.00 m (documento dibujado, umbral absoluto)",
    )


# --- GeoreferenceUnit e imagen ---------------------------------------------------------------


def test_unidad_paginada_exige_pagina_pdf_en_jpeg_con_su_licencia() -> None:
    assert unit(loup_spec()).image.kind == "pagina_pdf"
    assert unit(aguirre_spec()).image.provenance.license == "Public Domain Mark 1.0"
    with pytest.raises(ValueError, match="image/jpeg"):
        unit(loup_spec(), format="image/png")
    with pytest.raises(ValueError, match="pagina_pdf"):
        unit(loup_spec(), kind="wms_render")
    other_license = dataclasses.replace(image(loup_spec()).provenance, license=IGN_HISTORIC_LICENSE)
    with pytest.raises(ValueError, match="provenance.license"):
        unit(loup_spec(), provenance=other_license)


def test_unidad_de_hoja_no_admite_imagen_pagina_pdf() -> None:
    kind: WorkingImageKind = "pagina_pdf"
    with pytest.raises(ValueError, match="no puede ser pagina_pdf"):
        unit(sheet_spec(), kind=kind)


# --- Atribución por trazado ------------------------------------------------------------------


def _trail(spec: UnitSpec) -> HistoricTrail:
    return HistoricTrail(
        identifier=f"{spec.unit_id}-T001",
        municipality_code="28013",
        document_kind=spec.document_kind,
        document_id=spec.document_id,
        document_date=spec.document_date,
        document_date_precision="year",
        geometry=LineGeometry(((446000.0, 4431000.0), (446100.0, 4431050.0)), 25830),
        georeferencing_error_m=4.0,
        provenance=image(spec).provenance,
    )


def test_atribucion_derivada_de_cada_documento() -> None:
    assert derived_work_attribution(_trail(loup_spec())) == (
        "Obra derivada de Santiago Loup, Planos del Real Sitio de Aranjuez, Cartoteca del IGN, "
        "signatura G-10-1, página 3 1810 CC-BY 4.0 ign.es"
    )
    assert derived_work_attribution(_trail(aguirre_spec())) == (
        "Obra derivada de Domingo de Aguirre, Topografía del Real Sitio de Aranjuez, Biblioteca "
        "Regional de Madrid, signatura Mp.VI/31, página 7 1775 Public Domain Mark 1.0"
    )


# --- Rótulos prohibidos en Aguirre (CA8) ----------------------------------------------------


def _digitized(trail_id: str, label: str | None) -> DigitizedTrail:
    return DigitizedTrail(
        trail_id=trail_id,
        pixels=((10.0, 10.0), (50.0, 60.0)),
        kind="camino",
        label=label,
        status="proposed",
    )


def test_rotulo_prohibido_en_topografia_grabada() -> None:
    assert LABEL_FORBIDDEN_KINDS == {"topografia_grabada"}
    trails = [
        _digitized("T001", "Huerta de Fulano"),
        _digitized("T002", None),
        _digitized("T004", "Camino de Mengano"),
    ]
    with pytest.raises(ForbiddenTrailLabelError) as error:
        check_trail_labels("topografia_grabada", trails)
    message = str(error.value)
    assert message == (
        "rótulo no admitido en topografia_grabada (nombres de personas de 1775): T001, T004; "
        "no se carga nada"
    )
    assert "Fulano" not in message and "Mengano" not in message
    assert isinstance(error.value, InvalidDigitizationError)


@pytest.mark.parametrize(
    "kind", [k for k in get_args(HistoricDocumentKind) if k != "topografia_grabada"]
)
def test_rotulo_admitido_en_el_resto_de_tipos(kind: HistoricDocumentKind) -> None:
    check_trail_labels(kind, [_digitized("T001", "Camino de la Vega")])


def test_sin_rotulos_se_acepta_en_topografia_grabada() -> None:
    check_trail_labels("topografia_grabada", [_digitized("T001", None), _digitized("T002", None)])
