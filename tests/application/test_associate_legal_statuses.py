"""Caso de uso `AssociateLegalStatusesUseCase` (historia #390), con ports falsos y las capas
reales de #36 sobre las fixtures de IGN e IDEM."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_status import parse_legal_statuses
from parcel_intel.adapters.curated_legal_widths import parse_legal_widths
from parcel_intel.application.associate_legal_statuses import (
    REASON_NO_LAYER,
    REASON_OUT_OF_SCOPE,
    AssociateLegalStatusesUseCase,
    MunicipalLegalStatusFailure,
)
from parcel_intel.domain.legal_status import LegalStatusCatalog, MunicipalLegalStatusReport
from parcel_intel.domain.legal_width import LegalWidthCatalog
from parcel_intel.domain.municipal_livestock_trails import MunicipalLivestockTrailLayer
from parcel_intel.ports.errors import LegalStatusCatalogFileError, LegalWidthCatalogFileError
from tests.legal_status_support import acts, colmenar_document, document, widths_document
from tests.legal_width_support import real_layers

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")


@pytest.fixture(scope="module")
def layers(tmp_path_factory: pytest.TempPathFactory) -> tuple[MunicipalLivestockTrailLayer, ...]:
    return real_layers(tmp_path_factory.mktemp("cache"))


class _Statuses:
    def __init__(self, catalogs: dict[str, LegalStatusCatalog | Exception]) -> None:
        self._catalogs = catalogs

    def get_catalog(self, municipality_code: str) -> LegalStatusCatalog | None:
        value = self._catalogs.get(municipality_code)
        if isinstance(value, Exception):
            raise value
        return value

    def location(self, municipality_code: str) -> str:
        return f"curated/{municipality_code}/estado_juridico.json"


class _Widths:
    def __init__(self, catalog: LegalWidthCatalog | Exception | None) -> None:
        self._catalog = catalog
        self.calls: list[str] = []

    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        self.calls.append(municipality_code)
        if isinstance(self._catalog, Exception):
            raise self._catalog
        return self._catalog


def _villarejo(doc: dict[str, object] | None = None) -> LegalStatusCatalog:
    return parse_legal_statuses(json.dumps(document() if doc is None else doc), "28180")


def _widths() -> LegalWidthCatalog:
    return parse_legal_widths(json.dumps(widths_document()), "28180")


def test_ambito_capa_y_sin_fichero(layers: tuple[MunicipalLivestockTrailLayer, ...]) -> None:
    widths = _Widths(_widths())
    use_case = AssociateLegalStatusesUseCase(_Statuses({}), widths)
    out_of_scope, no_layer, chinchon = use_case.execute(
        [layer for layer in layers if layer.municipality.ine_code != "28043"],
        ["28999", "28043", "28052"],
    )
    assert out_of_scope == MunicipalLegalStatusFailure(None, REASON_OUT_OF_SCOPE)
    assert no_layer == MunicipalLegalStatusFailure("28043", REASON_NO_LAYER)
    assert isinstance(chinchon, MunicipalLegalStatusReport)
    assert not chinchon.has_file
    assert chinchon.count_state("sin_datos") == len(chinchon.matches)
    assert widths.calls == []  # sin fichero de estado jurídico no se lee anchuras.json (CA13)


def test_villarejo_casado(layers: tuple[MunicipalLivestockTrailLayer, ...]) -> None:
    widths = _Widths(_widths())
    [report] = AssociateLegalStatusesUseCase(_Statuses({"28180": _villarejo()}), widths).execute(
        layers, ["28180"]
    )
    assert isinstance(report, MunicipalLegalStatusReport)
    assert report.has_file and report.count("casada") == 4 and report.orphans == ()
    assert report.count_state("deslindada") == 3
    assert report.other_municipality_trails == 3
    assert widths.calls == ["28180"]


def test_sin_clasificaciones_no_lee_anchuras(
    layers: tuple[MunicipalLivestockTrailLayer, ...],
) -> None:
    widths = _Widths(LegalWidthCatalogFileError("x", "no debe leerse"))
    catalog = parse_legal_statuses(json.dumps(colmenar_document()), "28043")
    [report] = AssociateLegalStatusesUseCase(_Statuses({"28043": catalog}), widths).execute(
        layers, ["28043"]
    )
    assert isinstance(report, MunicipalLegalStatusReport)
    assert report.count_state("antecedente_sin_deslinde_aprobado") == 1
    assert widths.calls == []


def test_fallos_por_municipio_y_el_lote_sigue(
    layers: tuple[MunicipalLivestockTrailLayer, ...],
) -> None:
    doc = document()
    acts(doc, 0)[0]["disposicion"] = "BOE-A-1999-1"
    statuses = _Statuses(
        {
            "28180": _villarejo(doc),
            "28052": LegalStatusCatalogFileError("p", "vía 1: falta nombre"),
            "28043": parse_legal_statuses(json.dumps(colmenar_document()), "28043"),
        }
    )
    results = AssociateLegalStatusesUseCase(statuses, _Widths(_widths())).execute(
        layers, ["28180", "28052", "28043"]
    )
    villarejo, chinchon, colmenar = results
    assert isinstance(villarejo, MunicipalLegalStatusFailure)
    assert villarejo.reason.startswith("curated/28180/estado_juridico.json: vía 1, acto 1:")
    assert "BOE-A-1999-1" not in villarejo.reason
    assert isinstance(chinchon, MunicipalLegalStatusFailure)
    assert "falta nombre" in chinchon.reason
    assert isinstance(colmenar, MunicipalLegalStatusReport)
    broken = AssociateLegalStatusesUseCase(
        _Statuses({"28180": _villarejo()}),
        _Widths(LegalWidthCatalogFileError("a", "orden 1: licencia")),
    ).execute(layers, ["28180"])
    assert broken == (
        MunicipalLegalStatusFailure(
            "28180", "Fichero de anchuras legales no válido a: orden 1: licencia"
        ),
    )


def test_fichero_de_anchuras_ausente_con_clasificaciones(
    layers: tuple[MunicipalLivestockTrailLayer, ...], tmp_path: Path
) -> None:
    [result] = AssociateLegalStatusesUseCase(
        _Statuses({"28180": _villarejo()}), _Widths(None)
    ).execute(layers, ["28180"])
    assert isinstance(result, MunicipalLegalStatusFailure)
    assert "anchuras.json no declara" in result.reason
