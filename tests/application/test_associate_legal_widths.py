"""Caso de uso de la asociación de anchuras legales (historia #283). Dobles sintéticos."""

from datetime import date

from parcel_intel.application.associate_legal_widths import (
    REASON_NO_LAYER,
    REASON_OUT_OF_SCOPE,
    AssociateLegalWidthsUseCase,
    MunicipalLegalWidthFailure,
)
from parcel_intel.domain.geometry import Geometry
from parcel_intel.domain.legal_width import (
    REASON_NO_ORDER,
    LegalWidthCatalog,
    MunicipalLegalWidthReport,
)
from parcel_intel.domain.livestock_trail import LivestockTrail
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    MunicipalLivestockTrailLayer,
)
from parcel_intel.domain.municipality import MunicipalBoundary
from parcel_intel.domain.provenance import Provenance
from parcel_intel.ports.errors import LegalWidthCatalogFileError
from tests.domain.test_legal_width import catalog, via
from tests.legal_width_support import idem_trail

_SQUARE = Geometry(rings=(((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 0.0)),), srid=25830)
_IGN = Provenance("IGN (sintético)", "https://example.invalid/ign", date(2026, 11, 27))


def layer(code: str, *trails: LivestockTrail) -> MunicipalLivestockTrailLayer:
    return MunicipalLivestockTrailLayer(
        municipality=MunicipalBoundary(code, f"Municipio {code}", _SQUARE, _IGN),
        trails=tuple(
            ClippedLivestockTrail(source=t, geometry=_SQUARE, area_m2=50.0, share_of_source=0.5)
            for t in trails
        ),
    )


class Catalogs:
    def __init__(self, by_code: dict[str, LegalWidthCatalog | Exception]) -> None:
        self._by_code = by_code
        self.requests: list[str] = []

    def get_catalog(self, municipality_code: str) -> LegalWidthCatalog | None:
        self.requests.append(municipality_code)
        value = self._by_code.get(municipality_code)
        if isinstance(value, Exception):
            raise value
        return value


def test_lote_con_fallos_aislados_y_otros_municipios() -> None:
    port = Catalogs(
        {
            "28180": catalog(via("Vereda del Raso")),
            "28170": LegalWidthCatalogFileError("x/28170/anchuras.json", "vía 1: falta clase"),
        }
    )
    layers = [
        layer(
            "28180",
            idem_trail("2818001", "Vereda del Raso"),
            idem_trail("2818001", "Vereda del Raso"),  # dos piezas del mismo tramo
            idem_trail("2806002", "Vereda Toledana", municipality_code="28060"),
            idem_trail("2806002", "Vereda Toledana", municipality_code="28060"),
            idem_trail("2814601", "Otra", municipality_code="28146"),
        ),
        layer("28170", idem_trail("2817001", "Vereda del Raso", municipality_code="28170")),
        layer("28043", idem_trail("2804301", "Vereda del Cristo", municipality_code="28043")),
    ]
    results = AssociateLegalWidthsUseCase(port).execute(
        layers, ["28180", "99999", "28170", "28052", "28043"]
    )
    ok, out_of_scope, bad_file, no_layer, no_order = results
    assert isinstance(ok, MunicipalLegalWidthReport)
    assert ok.municipality_name == "Municipio 28180" and ok.has_catalog
    assert ok.count("casada") == 1 and ok.other_municipality_trails == 2
    assert out_of_scope == MunicipalLegalWidthFailure(None, REASON_OUT_OF_SCOPE)
    assert isinstance(bad_file, MunicipalLegalWidthFailure)
    assert bad_file.municipality_code == "28170" and "falta clase" in bad_file.reason
    assert no_layer == MunicipalLegalWidthFailure("28052", REASON_NO_LAYER)
    assert isinstance(no_order, MunicipalLegalWidthReport) and not no_order.has_catalog
    assert [m.reason for m in no_order.matches] == [REASON_NO_ORDER]
    # El código fuera del ámbito ni se pide al port.
    assert port.requests == ["28180", "28170", "28043"]


def test_tipo_desconocido_falla_solo_ese_municipio() -> None:
    port = Catalogs({"28180": catalog(via("Vereda del Raso"))})
    layers = [
        layer("28180", idem_trail("2818001", "X", "Colada-Abrevadero")),
        layer("28043", idem_trail("2804301", "X", "Colada-Abrevadero", "28043")),
    ]
    failed, fine = AssociateLegalWidthsUseCase(port).execute(layers, ["28180", "28043"])
    assert isinstance(failed, MunicipalLegalWidthFailure)
    assert failed.municipality_code == "28180" and "Colada-Abrevadero" in failed.reason
    assert isinstance(fine, MunicipalLegalWidthReport)
