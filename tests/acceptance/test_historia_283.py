"""Historia #283: anchura legal de las vías pecuarias como dato curado, con su orden y su
estado, y asociada a los tramos de la IDEM por nombre y tramo exactos.

Sin red. El dato real es `curated/vias_pecuarias/{28052,28170,28180}/anchuras.json`
(transcrito de las órdenes del BOE de #281 y comprobado contra la imagen de
`tests/fixtures/caminos/boe_BOE-A-*.pdf`). Los tramos de la IDEM salen de las fixtures
reales por el pipeline de #36 (`tests/municipal_layer_fixtures.py`). Los casos de
ambigüedad, conflicto de tramo, tipo desconocido y discrepancia de `CD_VP` son
sintéticos y lo dicen en su nombre o docstring.
"""

import dataclasses
import json
import re
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.application.associate_legal_widths import (
    AssociateLegalWidthsUseCase,
    MunicipalLegalWidthFailure,
)
from parcel_intel.cli import main as cli
from parcel_intel.domain.legal_width import (
    BOE_ATTRIBUTION,
    BOE_REUSE_LICENSE,
    BOE_SOURCE,
    REASON_ANEJO,
    REASON_NO_MATCH,
    REASON_NO_ORDER,
    REASON_TRAMO_CONFLICT,
    ClassificationOrder,
    ClassifiedLivestockTrail,
    InvalidLegalWidthError,
    LegalWidth,
    LegalWidthCatalog,
    MunicipalLegalWidthReport,
    associate_legal_widths,
    describe_legal_width,
)
from parcel_intel.domain.livestock_trail import livestock_trail_role
from parcel_intel.domain.municipal_livestock_trails import (
    ClippedLivestockTrail,
    MunicipalLivestockTrailLayer,
)
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.provenance import Redistribution
from parcel_intel.ports.errors import LegalWidthCatalogFileError
from tests.legal_width_support import (
    CURATED,
    REPO,
    SENTINEL,
    document,
    idem_trail,
    orders,
    real_layers,
    trails,
    write_catalog,
)

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

SRC = REPO / "src" / "parcel_intel"
MODULES = (
    SRC / "domain" / "legal_width.py",
    SRC / "ports" / "legal_width_catalog.py",
    SRC / "application" / "associate_legal_widths.py",
    SRC / "adapters" / "curated_legal_widths" / "files.py",
    SRC / "adapters" / "curated_legal_widths" / "__init__.py",
)
REGISTRY = SRC / "sources" / "REGISTRY.md"
REGISTRY_SECTION = "## Anchura legal curada de las vías pecuarias (historia #283)"
NO_ORDER = ("28043", "28013", "28019", "28157")

# Nombres de las tablas de REGISTRY.md, sección de #281 (uno por vía y orden).
REGISTRY_NAMES = {
    ("28052", "BOE-A-1974-44784"): {
        "Cañada Galiana",
        "Cordel llamado de La Julia",
        "Vereda de La Blanca",
        "Vereda de La Carcabilla y Mojón Alto",
        "Vereda de Molincaldo",
        "Vereda del Rosario, Rostro de Valquegigoso y Valladares",
        "Vereda de La Cuesta del Gramoso",
        "Vereda de Valdelazarza",
        "Colada del Puente de Tablas o del Quiñón",
        "Colada del Serranillo",
    },
    ("28180", "BOE-A-1969-49149"): {
        "Vereda del Cañuelo",
        "Vereda de San José",
        "Vereda de las Esperillas",
    },
    ("28180", "BOE-A-1974-44786"): {"Vereda de las Asperillas", "Colada Toledana"},
    ("28170", "BOE-A-1972-46448"): {"Vereda del Raso", "Vereda del Rosario"},
}


@pytest.fixture(scope="module")
def cache_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("cache")
    real_layers(path)
    return path


@pytest.fixture(scope="module")
def layers(cache_dir: Path) -> tuple[MunicipalLivestockTrailLayer, ...]:
    return real_layers(cache_dir)


def _real_catalog(code: str) -> LegalWidthCatalog:
    catalog = CuratedLegalWidthCatalog(CURATED).get_catalog(code)
    assert catalog is not None
    return catalog


def _reject(tmp_path: Path, doc: dict[str, object]) -> str:
    write_catalog(tmp_path, doc)
    with pytest.raises(LegalWidthCatalogFileError) as excinfo:
        CuratedLegalWidthCatalog(tmp_path).get_catalog("28180")
    message = str(excinfo.value)
    assert SENTINEL not in message
    return message


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args = cli._build_parser().parse_args(["anchuras-legales", *argv])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _reports(
    layers: tuple[MunicipalLivestockTrailLayer, ...], root: Path, *codes: str
) -> list[MunicipalLegalWidthReport | MunicipalLegalWidthFailure]:
    return list(AssociateLegalWidthsUseCase(CuratedLegalWidthCatalog(root)).execute(layers, codes))


def test_ca1_fichero_curado_da_la_entidad_y_rechaza_lo_que_falta(tmp_path: Path) -> None:
    """CA1. Dado un fichero curado por municipio con sus órdenes (identificador BOE-A-…, URL
    de la ficha y del PDF, fecha de la orden, fecha de descarga, licencia, atribución «Basado
    en datos de la Agencia Estatal Boletín Oficial del Estado», si trae la frase de deslinde)
    y sus vías (nombre, clase, orden de la que sale, anchuras por tramo), cuando se carga,
    entonces se obtiene la entidad de dominio con todos esos campos y el municipio (INE) del
    fichero. Se rechaza un fichero al que le falte la orden de una vía (o que cite una orden
    que no declara), la fecha de descarga, la licencia o la clase, con un error que dice qué
    falta y en qué entrada («orden 2», «vía 3»), sin repetir ningún valor del fichero."""
    write_catalog(tmp_path, document())
    catalog = CuratedLegalWidthCatalog(tmp_path).get_catalog("28180")
    assert catalog is not None
    assert catalog.municipality_code == "28180"
    first, second = catalog.orders
    assert first.identifier == "BOE-A-1969-49149"
    assert first.kind == "clasificacion"
    assert first.order_date.isoformat() == "1969-10-08"
    assert first.record_url == "https://www.boe.es/buscar/doc.php?id=BOE-A-1969-49149"
    assert first.pdf_url == "https://www.boe.es/boe/dias/1969/10/16/pdfs/A16179-16179.pdf"
    assert first.attribution == BOE_ATTRIBUTION
    assert first.attribution == "Basado en datos de la Agencia Estatal Boletín Oficial del Estado"
    assert first.survey_clause is True and second.survey_clause is False
    assert first.provenance.source == BOE_SOURCE
    assert first.provenance.url == first.pdf_url
    assert first.provenance.retrieved_at.isoformat() == "2026-11-27"
    assert first.provenance.license == BOE_REUSE_LICENSE
    assert first.provenance.redistribution is Redistribution.INTERNAL_ONLY
    canuelo, asperillas, toledana = catalog.trails
    assert canuelo.name == "Vereda del Cañuelo"
    assert canuelo.trail_class == "vereda"
    assert canuelo.order is first and canuelo.municipality_code == "28180"
    assert asperillas.order is second and toledana.trail_class == "colada"
    assert canuelo.widths == (LegalWidth(1, "pendiente_de_deslinde", 20.89),)

    # Una vía sin orden (vía 3).
    doc = document()
    trails(doc)[2].pop("orden")
    message = _reject(tmp_path, doc)
    assert "vía 3" in message and "falta orden" in message
    # Una vía que cita una orden que no se declara (vía 2).
    doc = document()
    trails(doc)[1]["orden"] = "BOE-A-1999-1"
    message = _reject(tmp_path, doc)
    assert "vía 2" in message and "orden no está declarada" in message
    assert "BOE-A-1999-1" not in message
    # La fecha de descarga y la licencia de la orden 2.
    for key in ("fecha_descarga", "licencia"):
        doc = document()
        orders(doc)[1].pop(key)
        message = _reject(tmp_path, doc)
        assert "orden 2" in message and f"falta {key}" in message
    # La clase de la vía 1.
    doc = document()
    trails(doc)[0].pop("clase")
    message = _reject(tmp_path, doc)
    assert "vía 1" in message and "falta clase" in message
    # Valores rechazados que no se repiten.
    for where, position, key in (
        (orders, 0, "licencia"),
        (orders, 1, "fecha_descarga"),
        (trails, 2, "clase"),
        (trails, 0, "orden"),
        (trails, 0, SENTINEL),
    ):
        doc = document()
        where(doc)[position][key] = SENTINEL
        _reject(tmp_path, doc)


def test_ca2_estados_cerrados_y_nunca_firme(
    tmp_path: Path,
    layers: tuple[MunicipalLivestockTrailLayer, ...],
    cache_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA2. Dado el estado de la anchura, cuando se carga, entonces solo se admiten los
    valores cerrados `fijada_en_orden`, `pendiente_de_deslinde` (la frase de la regla común
    afecta a la vía), `variable_con_minimo` y `sin_anchura_en_orden`, y un valor nuevo
    detiene la carga. Una anchura `pendiente_de_deslinde` nunca produce el texto «anchura
    firme» ni se expone sin su estado (ningún texto del módulo dice «firme»)."""
    for status in ("firme", "deslindada", SENTINEL):
        doc = document()
        trails(doc)[0]["anchuras"] = [{"tramo": 1, "estado": status, "metros": 20.89}]
        message = _reject(tmp_path, doc)
        assert "vía 1, anchura 1" in message and "estado no reconocido" in message
        assert "fijada_en_orden" in message  # la lista de válidos, no el valor
    with pytest.raises(InvalidLegalWidthError):
        LegalWidth(1, "firme", 20.89)  # type: ignore[arg-type]

    catalog = _real_catalog("28052")
    pending = catalog.trails[0].widths[0]
    assert pending.status == "pendiente_de_deslinde"
    text = describe_legal_width(pending, catalog.orders[0])
    assert text == (
        "37,61 m según la orden BOE-A-1974-44784; la orden dice que la anchura quedará "
        "definitivamente fijada al practicarse el deslinde"
    )
    for path in MODULES:
        assert "firme" not in path.read_text(encoding="utf-8").casefold(), path
    code, out, err = _run(capsys, "--ambito", "--sin-red", "--cache", str(cache_dir))
    assert code == 0, err
    assert "firme" not in (out + err).casefold()
    # Cada cifra impresa va acompañada de su orden y, si está pendiente, de la frase.
    for line in out.splitlines():
        if " m según la orden" in line and "BOE-A-1974-44786" not in line:
            assert "quedará definitivamente fijada al practicarse el deslinde" in line


def test_ca3_dos_anchuras_por_tramo_en_orden() -> None:
    """CA3. Dada una vía con dos anchuras por tramo (Cañada Galiana, Vereda de La Blanca),
    cuando se carga, entonces conserva ambas con el orden de los tramos, y ninguna función
    las reduce a una sola."""
    catalog = _real_catalog("28052")
    by_name = {trail.name: trail for trail in catalog.trails}
    galiana = by_name["Cañada Galiana"]
    blanca = by_name["Vereda de La Blanca"]
    assert [(w.section, w.metres) for w in galiana.widths] == [(1, 37.61), (2, 75.22)]
    assert [(w.section, w.metres) for w in blanca.widths] == [(1, 6.69), (2, 20.89)]
    # La asociación da una unidad por tramo, cada una con su anchura.
    idem = [
        idem_trail("2805203,1", "Vereda de la Blanca. Tramo 1º", municipality_code="28052"),
        idem_trail("2805203,2", "Vereda de la Blanca. Tramo 2º", municipality_code="28052"),
    ]
    matches, orphans = associate_legal_widths("28052", idem, catalog)
    assert [(m.outcome, m.width) for m in matches] == [
        ("casada", blanca.widths[0]),
        ("casada", blanca.widths[1]),
    ]
    assert {(u.name, u.section) for u in orphans} >= {
        ("Cañada Galiana", 1),
        ("Cañada Galiana", 2),
    }
    with pytest.raises(InvalidLegalWidthError):
        dataclasses.replace(blanca, widths=(blanca.widths[1], blanca.widths[0]))


def test_ca4_asociacion_exacta_casada_ambigua_sin_casar_y_cd_vp_no_decide() -> None:
    """CA4. Dado el dato curado y los `LivestockTrail` de un municipio, cuando se asocia,
    entonces el resultado de cada tramo de la IDEM es exactamente uno de estos: `casada`
    (una unidad curada del mismo municipio con el mismo nombre normalizado: NFC, sin
    tildes, sin mayúsculas, sin puntuación de borde, y el mismo tramo `,1`/`,2` o `Tramo
    1º/2º` si la vía tiene tramos), `ambigua` (casa con más de una unidad; da la lista de
    candidatas y no elige) o `sin_casar` (ninguna). Nunca se asocia por parecido
    aproximado. `CD_VP` no decide la asociación; se guarda como dato curado opcional para
    contraste, y si no coincide se anota como discrepancia, sin cambiar el resultado."""
    catalog = _real_catalog("28180")
    idem = [
        # Mayúsculas, tildes y puntuación de borde: casa.
        idem_trail("2818001", "  VEREDA DEL CANUELO. "),
        # A una letra de distancia: no casa.
        idem_trail("2818002", "Vereda de San Jose de"),
        # Sintético: un CD_VP de otra vía no hace casar ni descasar.
        idem_trail("2818099,1", "Vereda de las Asperillas (Tramo 1º)"),
        idem_trail("2818003", "Vereda de las Asperillas"),  # vía con tramos, sin tramo
    ]
    matches, _ = associate_legal_widths("28180", idem, catalog)
    by_code = {m.trail_code: m for m in matches}
    assert by_code["2818001"].outcome == "casada"
    assert by_code["2818001"].unit is not None
    assert by_code["2818001"].unit.name == "Vereda del Cañuelo"
    assert by_code["2818002"].outcome == "sin_casar"
    assert by_code["2818002"].reason == REASON_NO_MATCH
    assert by_code["2818099,1"].outcome == "casada"
    assert by_code["2818099,1"].width == LegalWidth(1, "fijada_en_orden", 33.43)
    assert by_code["2818003"].outcome == "sin_casar"
    for match in matches:
        assert match.outcome in ("casada", "ambigua", "sin_casar")

    # Sintético: dos vías con el mismo nombre normalizado en dos órdenes → ambigua.
    esperillas = next(t for t in catalog.trails if t.name == "Vereda de las Esperillas")
    twin = dataclasses.replace(
        esperillas,
        name="Vereda de San José",
        order=catalog.orders[1],
        widths=(LegalWidth(1, "fijada_en_orden", 10.0),),
    )
    ambiguous = dataclasses.replace(catalog, trails=(*catalog.trails, twin))
    [match], orphans = associate_legal_widths(
        "28180", [idem_trail("2818002", "Vereda de San José")], ambiguous
    )
    assert match.outcome == "ambigua"
    assert match.unit is None and match.width is None
    assert [(c.order_id, c.name) for c in match.candidates] == [
        ("BOE-A-1969-49149", "Vereda de San José"),
        ("BOE-A-1974-44786", "Vereda de San José"),
    ]
    assert all(c.name != "Vereda de San José" for c in orphans)

    # Sintético: cd_vp_idem curado distinto → discrepancia, sigue casada.
    canuelo = catalog.trails[0]
    contrasted = dataclasses.replace(
        catalog,
        trails=(dataclasses.replace(canuelo, idem_trail_code="2818077"), *catalog.trails[1:]),
    )
    [match], _ = associate_legal_widths(
        "28180", [idem_trail("2818001", "Vereda del Cañuelo")], contrasted
    )
    assert match.outcome == "casada" and match.trail_code_discrepancy is True
    same = dataclasses.replace(
        catalog,
        trails=(dataclasses.replace(canuelo, idem_trail_code="2818001"), *catalog.trails[1:]),
    )
    [match], _ = associate_legal_widths(
        "28180", [idem_trail("2818001", "Vereda del Cañuelo")], same
    )
    assert match.outcome == "casada" and match.trail_code_discrepancy is False


def test_ca5_anejo_no_recibe_anchura(layers: tuple[MunicipalLivestockTrailLayer, ...]) -> None:
    """CA5. Dado un elemento anejo de la IDEM (abrevadero, descansadero;
    `livestock_trail_role` = `anejo`), cuando se asocia en un municipio con orden curada,
    entonces no recibe anchura y sale `sin_casar` con motivo «anejo: la orden da superficie,
    no anchura»."""
    [report] = _reports(layers, CURATED, "28052")
    assert isinstance(report, MunicipalLegalWidthReport) and report.has_catalog
    anejos = [
        m for m in report.matches if livestock_trail_role(m.trail_type, m.trail_code) == "anejo"
    ]
    assert len(anejos) == 4
    for match in anejos:
        assert match.outcome == "sin_casar"
        assert match.reason == REASON_ANEJO == "anejo: la orden da superficie, no anchura"
        assert match.width is None and match.unit is None


def test_ca6_sin_orden_todo_sin_casar_y_huerfanas_no_son_fallo(
    layers: tuple[MunicipalLivestockTrailLayer, ...],
    cache_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA6. Dado un municipio sin ninguna orden curada (Colmenar de Oreja, Aranjuez,
    Belmonte de Tajo, Valdelaguna), cuando se asocia, entonces todos sus tramos (anejos
    incluidos) salen `sin_casar` con motivo «sin orden localizada en las fuentes
    consultadas», y no es un fallo. Una unidad curada que no casa con ningún tramo de la
    IDEM se informa como `huerfana` (no es fallo)."""
    reports = _reports(layers, CURATED, *NO_ORDER)
    for report in reports:
        assert isinstance(report, MunicipalLegalWidthReport)
        assert report.has_catalog is False and report.orphans == ()
        assert all(m.outcome == "sin_casar" for m in report.matches)
        assert all(m.reason == REASON_NO_ORDER for m in report.matches)
    colmenar = reports[0]
    assert isinstance(colmenar, MunicipalLegalWidthReport)
    assert len(colmenar.matches) == 15
    assert any(
        livestock_trail_role(m.trail_type, m.trail_code) == "anejo" for m in colmenar.matches
    )

    code, out, err = _run(
        capsys,
        "--municipio",
        "28043",
        "--municipio",
        "28180",
        "--sin-red",
        "--cache",
        str(cache_dir),
    )
    assert code == 0, err
    assert "28043 Colmenar de Oreja\n  orden curada: no\n" in out
    assert "sin orden localizada en las fuentes consultadas" in out
    assert "  huerfana BOE-A-1974-44786 «Colada Toledana» tramo=-" in out
    assert "FALLO" not in err


def test_ca7_fichero_real_17_vias_y_20_anchuras() -> None:
    """CA7. Dado el fichero curado real de #281, cuando se valida, entonces contiene **17
    vías y 20 anchuras** de las cuatro disposiciones (Chinchón 10 vías / 12 anchuras;
    Villarejo 1969 3 / 3; Villarejo 1974 2 / 3; Villaconejos 2 / 2) con las cifras de
    `REGISTRY.md` (p. ej. Vereda del Raso 20,89 m en 28170; Cañada Galiana 37,61 m y 75,22
    m; Vereda de las Asperillas, primer tramo, 33,43 m; Colada Toledana variable con mínimo
    6 m), cada una con la disposición de la que sale. Por estado: 17
    `pendiente_de_deslinde`, 1 `fijada_en_orden`, 1 `variable_con_minimo` y 1
    `sin_anchura_en_orden`. Las cuatro superficies de abrevaderos/descansaderos **no**
    entran como anchura. Los nombres de personas que aparecen en las páginas del BOE no
    entran en ningún campo (el conjunto de nombres de vía es exactamente el de las tablas de
    `REGISTRY.md`)."""
    # Desde #390 hay municipios con solo `estado_juridico.json` (Colmenar, 28043): se cuentan
    # los que tienen `anchuras.json`, que es lo que vigila este criterio.
    assert sorted(p.parent.name for p in CURATED.glob("*/anchuras.json")) == [
        "28052",
        "28170",
        "28180",
    ]
    catalogs = {code: _real_catalog(code) for code in ("28052", "28170", "28180")}
    per_order: dict[tuple[str, str], tuple[int, int]] = {}
    names: dict[tuple[str, str], set[str]] = {}
    statuses: dict[str, int] = {}
    figures: dict[tuple[str, str, int], tuple[str, float | None, float | None]] = {}
    for code, catalog in catalogs.items():
        for trail in catalog.trails:
            key = (code, trail.order.identifier)
            vias, widths = per_order.get(key, (0, 0))
            per_order[key] = (vias + 1, widths + len(trail.widths))
            names.setdefault(key, set()).add(trail.name)
            for width in trail.widths:
                statuses[width.status] = statuses.get(width.status, 0) + 1
                figures[(code, trail.name, width.section)] = (
                    width.status,
                    width.metres,
                    width.minimum_m,
                )
    assert per_order == {
        ("28052", "BOE-A-1974-44784"): (10, 12),
        ("28180", "BOE-A-1969-49149"): (3, 3),
        ("28180", "BOE-A-1974-44786"): (2, 3),
        ("28170", "BOE-A-1972-46448"): (2, 2),
    }
    assert sum(v for v, _ in per_order.values()) == 17
    assert sum(w for _, w in per_order.values()) == 20
    assert statuses == {
        "pendiente_de_deslinde": 17,
        "fijada_en_orden": 1,
        # #794 (ADR 0139): la de mínimo 6 m de 28180 quedó anulada por la orden de 1978.
        "clasificacion_anulada": 1,
        "sin_anchura_en_orden": 1,
    }
    assert figures[("28170", "Vereda del Raso", 1)] == ("pendiente_de_deslinde", 20.89, None)
    assert figures[("28052", "Cañada Galiana", 1)] == ("pendiente_de_deslinde", 37.61, None)
    assert figures[("28052", "Cañada Galiana", 2)] == ("pendiente_de_deslinde", 75.22, None)
    assert figures[("28180", "Vereda de las Asperillas", 1)] == ("fijada_en_orden", 33.43, None)
    assert figures[("28180", "Vereda de las Asperillas", 2)] == ("sin_anchura_en_orden", None, None)
    # #794 (ADR 0139): anulada por la orden de 1978; ya no lleva el mínimo de 6 m.
    assert figures[("28180", "Colada Toledana", 1)] == ("clasificacion_anulada", None, None)
    assert figures[("28052", "Colada del Serranillo", 1)] == ("pendiente_de_deslinde", 12.0, None)
    assert figures[("28052", "Vereda de La Blanca", 1)] == ("pendiente_de_deslinde", 6.69, None)
    # Cifras de REGISTRY (sección de #281).
    registry = REGISTRY.read_text(encoding="utf-8")
    section = registry[
        registry.index("### Órdenes de clasificación leídas en el BOE — historia #281") :
    ]
    section = section[: section.index("### Deslinde por municipio")]
    for value in {m for _, m, _ in figures.values() if m is not None}:
        assert f"{value:.2f}".replace(".", ",").removesuffix(",00") in section
    # Nombres: exactamente los de las tablas, y cada uno figura en REGISTRY.
    assert names == REGISTRY_NAMES
    for group in REGISTRY_NAMES.values():
        for name in group:
            assert name in section, name
    # Abrevaderos y descansaderos: ninguna superficie ni nombre de anejo entra.
    text = "".join(
        (CURATED / code / "anchuras.json").read_text(encoding="utf-8") for code in catalogs
    )
    for word in ("Fuente del Valle", "Valdelaspozas", "áreas", "centiáreas", "superficie"):
        assert word not in text
    assert "29.11" not in text and "46.5" not in text
    # Ningún campo de persona: solo las claves del formato.
    for code in catalogs:
        data = json.loads((CURATED / code / "anchuras.json").read_text(encoding="utf-8"))
        assert set(data) == {"municipio", "ordenes", "vias"}
        for via in data["vias"]:
            assert set(via) <= {"nombre", "clase", "orden", "anchuras", "cd_vp_idem"}
            assert "cd_vp_idem" not in via


def test_ca8_recuento_real_por_municipio_y_registry(
    layers: tuple[MunicipalLivestockTrailLayer, ...],
    cache_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA8. Dado el dato curado y las fixtures de la IDEM de Chinchón (28052), Villaconejos
    (28170) y Villarejo de Salvanés (28180), cuando se asocia, entonces el informe cuenta
    `casada`, `ambigua`, `sin_casar` y `huerfana` por municipio, con la lista de las no
    casadas y su motivo. Coincide con el oráculo del «Diseño» (28052: 9 / 0 / 7 / 3; 28170:
    2 / 0 / 0 / 0; 28180: 4 / 0 / 0 / 2), que se confirma con el pipeline real sobre las
    fixtures antes de fijarlo. El resultado se anota en `REGISTRY.md`. No se ajustan nombres
    ni reglas para que «salga todo casado»."""
    oracle = {"28052": (9, 0, 7, 3), "28170": (2, 0, 0, 0), "28180": (4, 0, 0, 2)}
    reports = _reports(layers, CURATED, *oracle)
    for report in reports:
        assert isinstance(report, MunicipalLegalWidthReport)
        counts = (
            report.count("casada"),
            report.count("ambigua"),
            report.count("sin_casar"),
            len(report.orphans),
        )
        assert counts == oracle[report.municipality_code], report.municipality_code
    chinchon = reports[0]
    assert isinstance(chinchon, MunicipalLegalWidthReport)
    unmatched = {(m.idem_name, m.reason) for m in chinchon.matches if m.outcome == "sin_casar"}
    assert unmatched == {
        ("Vereda del Molino Caido", REASON_NO_MATCH),
        ("Senda Galiana o Cañada de las Merinas. Tramo 1º", REASON_NO_MATCH),
        ("Senda Galiana o Cañada de las Merinas. Tramo 2º", REASON_NO_MATCH),
        ("Abrevadero-Descansadero de la Fuente del Valle", REASON_ANEJO),
        ("Abrevadero-Descansadero de Valquegigoso", REASON_ANEJO),
        ("Abrevadero-Descansadero de Valdelaspozas", REASON_ANEJO),
        ("Abrevadero-Descansadero de Valdelazarza", REASON_ANEJO),
    }
    assert [(u.name, u.section) for u in chinchon.orphans] == [
        ("Cañada Galiana", 1),
        ("Cañada Galiana", 2),
        ("Vereda de Molincaldo", None),
    ]
    villarejo = reports[2]
    assert isinstance(villarejo, MunicipalLegalWidthReport)
    assert [(u.order_id, u.name) for u in villarejo.orphans] == [
        ("BOE-A-1969-49149", "Vereda de las Esperillas"),
        ("BOE-A-1974-44786", "Colada Toledana"),
    ]

    code, out, err = _run(
        capsys,
        *(a for c in oracle for a in ("--municipio", c)),
        "--sin-red",
        "--cache",
        str(cache_dir),
    )
    assert code == 0, err
    assert "casada=9 ambigua=0 sin_casar=7 huerfana=3 otros_municipios=7" in out
    assert "casada=2 ambigua=0 sin_casar=0 huerfana=0 otros_municipios=2" in out
    assert "casada=4 ambigua=0 sin_casar=0 huerfana=2 otros_municipios=3" in out
    assert (
        "  tramo CD_VP=2805205 tipo=Vereda «Vereda del Molino Caido» tramo=-: sin_casar "
        f"({REASON_NO_MATCH})" in out
    )

    registry = REGISTRY.read_text(encoding="utf-8")
    section = registry[registry.index(REGISTRY_SECTION) :]
    for line in (
        "| 28052 Chinchón | 9 | 0 | 7 | 3 |",
        "| 28170 Villaconejos | 2 | 0 | 0 | 0 |",
        "| 28180 Villarejo de Salvanés | 4 | 0 | 0 | 2 |",
    ):
        assert line in section


def test_ca9_sin_titularidad_ni_personas_y_no_escribe_nada(
    tmp_path: Path,
    cache_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA9. Dado cualquier dato o informe producido, cuando se inspecciona, entonces no
    contiene campos de titularidad, nombres de personas ni referencias catastrales, y el
    módulo no escribe nada en `site/` ni en `data/derived/` (la publicación es otra
    historia)."""
    before = sorted(p.relative_to(cache_dir) for p in cache_dir.rglob("*"))
    work = tmp_path / "trabajo"
    work.mkdir()
    monkeypatch.chdir(work)
    code, out, err = _run(
        capsys, "--ambito", "--sin-red", "--cache", str(cache_dir), "--curated", str(CURATED)
    )
    assert code == 0, err
    assert list(work.iterdir()) == []
    assert sorted(p.relative_to(cache_dir) for p in cache_dir.rglob("*")) == before
    text = out + err
    assert not CADASTRAL_REFERENCE_RE.search(text)
    for word in ("titular", "propietari", "perito", "reclamaci", " don ", "gonzález", "yustos"):
        assert word not in text.casefold(), word
    for path in MODULES:
        source = path.read_text(encoding="utf-8")
        assert "site/" not in source and "data/derived" not in source, path
        assert "write_text" not in source and "open(" not in source, path
    for field in dataclasses.fields(ClassifiedLivestockTrail):
        assert not re.search(r"owner|titular|propiet|holder", field.name)
    for field in dataclasses.fields(ClassificationOrder):
        assert not re.search(r"owner|titular|propiet|expert|perito", field.name)
    # Un fichero curado con una referencia catastral se rechaza sin repetirla.
    doc = document()
    trails(doc)[0]["nombre"] = "Vereda 28043A00109101"
    message = _reject(tmp_path / "curado", doc)
    assert "referencia catastral" in message and "28043A00109101" not in message


def test_ca10_curated_pasa_por_la_guardia_del_fundador() -> None:
    """CA10. Dado el cambio en `curated/**`, cuando se abre la PR, entonces la guardia de
    `curated/**` exige la revisión del fundador (no se auto-fusiona), y el desarrollador
    anota en la PR qué cifras y nombres comprobó contra la imagen del PDF."""
    # Paso de proceso: la guardia existe (#50) y cubre las rutas de esta historia.
    codeowners = (REPO / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
    assert re.search(r"^curated/\*\* @murcialito$", codeowners, re.MULTILINE)
    guard = (REPO / ".github" / "scripts" / "toca_curated.sh").read_text(encoding="utf-8")
    assert "curated/*) exit 0" in guard
    for code in ("28052", "28170", "28180"):
        path = CURATED / code / "anchuras.json"
        assert path.relative_to(REPO).as_posix().startswith("curated/")
    # Las fixtures contra las que se comprobaron las cifras siguen en el repo.
    for identifier in ("1974-44784", "1969-49149", "1974-44786", "1972-46448"):
        assert (REPO / "tests" / "fixtures" / "caminos" / f"boe_BOE-A-{identifier}.pdf").is_file()


def test_ca11_abrevadero_descansadero_es_anejo_y_tipo_desconocido_falla_el_municipio(
    layers: tuple[MunicipalLivestockTrailLayer, ...],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CA11. Dado un tramo de la IDEM con `DS_TIPO` `Abrevadero-Descansadero` (hay 4 reales
    en Chinchón), cuando se clasifica, entonces `livestock_trail_role` da `anejo` (hoy lanza
    `UnknownLivestockTrailTypeError`). Un `DS_TIPO` fuera de la tabla en un municipio con
    orden curada hace fallar ese municipio con su motivo; el resto del lote sigue y el
    comando sale con 1."""
    chinchon = next(layer for layer in layers if layer.municipality.ine_code == "28052")
    real = [p.source for p in chinchon.trails if p.source.trail_type == "Abrevadero-Descansadero"]
    assert len({t.trail_code for t in real}) == 4
    assert all(livestock_trail_role(t.trail_type, t.trail_code) == "anejo" for t in real)

    # Sintético: un tipo inexistente con CD_MUNI de Chinchón (`Colada-Abrevadero` es `via`, #477).
    def poisoned(piece: ClippedLivestockTrail) -> ClippedLivestockTrail:
        if piece.source.trail_code != "2805210":
            return piece
        source = dataclasses.replace(piece.source, trail_type="Tipo-Inventado")
        return dataclasses.replace(piece, source=source)

    broken = tuple(
        dataclasses.replace(layer, trails=tuple(poisoned(p) for p in layer.trails))
        if layer.municipality.ine_code == "28052"
        else layer
        for layer in layers
    )
    reports = _reports(broken, CURATED, "28052", "28170")
    assert isinstance(reports[0], MunicipalLegalWidthFailure)
    assert reports[0].municipality_code == "28052"
    assert "Tipo-Inventado" in reports[0].reason
    assert isinstance(reports[1], MunicipalLegalWidthReport)

    monkeypatch.setattr(cli, "build_municipal_layers", lambda cache, offline, **_kwargs: broken)
    code, out, err = _run(capsys, "--municipio", "28052", "--municipio", "28170")
    assert code == 1
    assert "FALLO 28052: " in err and "Tipo-Inventado" in err
    assert "28170 Villaconejos" in out
    # Sin catálogo el tipo no se clasifica: Colmenar con el mismo tipo no falla.
    colmenar = [idem_trail("2804399", "Colada sintética", "Tipo-Inventado", "28043")]
    matches, _ = associate_legal_widths("28043", colmenar, None)
    assert matches[0].reason == REASON_NO_ORDER


def test_ca12_tramo_distinto_en_nombre_y_cd_vp() -> None:
    """CA12. Dado un tramo de la IDEM cuyo número de tramo no coincide en el nombre y en el
    sufijo de `CD_VP` (sintético), cuando se asocia, entonces sale `sin_casar` con motivo
    «tramo distinto en el nombre y en CD_VP»."""
    catalog = _real_catalog("28180")
    [match], _ = associate_legal_widths(
        "28180", [idem_trail("2818003,2", "Vereda de las Asperillas.(Tramo 1)")], catalog
    )
    assert match.outcome == "sin_casar"
    assert match.reason == REASON_TRAMO_CONFLICT == "tramo distinto en el nombre y en CD_VP"
    assert match.width is None


def test_ca13_frase_de_deslinde_impide_fijada_en_orden(tmp_path: Path) -> None:
    """CA13. Dada una orden con `frase_deslinde: true`, cuando se carga una de sus vías con
    una anchura `fijada_en_orden`, entonces la carga se rechaza: en esa orden, toda anchura
    con cifra es `pendiente_de_deslinde`."""
    doc = document()
    trails(doc)[0]["anchuras"] = [{"tramo": 1, "estado": "fijada_en_orden", "metros": 20.89}]
    message = _reject(tmp_path, doc)
    assert "vía 1" in message and "pendiente_de_deslinde" in message
    catalog = _real_catalog("28170")
    with pytest.raises(InvalidLegalWidthError, match="frase de deslinde"):
        dataclasses.replace(catalog.trails[0], widths=(LegalWidth(1, "fijada_en_orden", 20.89),))
