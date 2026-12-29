"""Historia #568: competencia por fuente del trazado y catálogo curado de destinatarios.

Un test por criterio. Se compone a mano el adapter (`CuratedRecipientCatalog`) con el
dominio (`resolve_competence` + `assign_recipients`), como hará el caso de uso de #570.
La fixture de `tests/fixtures/informes/` es SINTÉTICA (municipios 99001 y 99002). CA9 lee
el fichero real `curated/informes/destinatarios.json` y `site/datos/cobertura.geojson`. Sin red.
"""

import copy
import itertools
import json
from datetime import date
from pathlib import Path
from typing import Any, get_args

import pytest

from parcel_intel.adapters.curated_recipients import CuratedRecipientCatalog
from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.report_recipient import (
    COMPETENCE_AREAS,
    COMPETENCE_PRIORITY,
    SOURCE_COMPETENCE,
    CompetenceArea,
    CompetenceResolutionError,
    InvalidRecipientError,
    Recipient,
    RecipientCatalog,
    RecipientProvenance,
    assign_recipients,
    resolve_competence,
)
from parcel_intel.domain.trail import SourceKind
from parcel_intel.ports.errors import RecipientCatalogFileError

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / "tests" / "fixtures" / "informes" / "destinatarios.json"
REAL = REPO / "curated" / "informes"
COVERAGE = REPO / "site" / "datos" / "cobertura.geojson"
SENTINEL = "valor-secreto-rechazado"
FAKE_REFERENCE = "99999A00109101"  # forma válida, municipio inexistente

Doc = dict[str, Any]


def _fixture() -> Doc:
    document: Doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return document


def _catalog(tmp_path: Path, document: Doc) -> RecipientCatalog:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "destinatarios.json").write_text(
        json.dumps(document, ensure_ascii=False), encoding="utf-8"
    )
    return CuratedRecipientCatalog(tmp_path).catalog()


def _rejection(tmp_path: Path, document: Doc) -> str:
    with pytest.raises(RecipientCatalogFileError) as info:
        _catalog(tmp_path, document)
    return str(info.value)


def test_ca1_via_pecuaria_va_a_la_comunidad_con_copia_al_ayuntamiento(tmp_path: Path) -> None:
    """Dado un tramo aprobado cuyo registro base es una pieza de vías pecuarias, cuando se
    resuelve su competencia, entonces el destinatario principal es la Comunidad de Madrid
    (Área de Vías Pecuarias) y el ayuntamiento del tramo figura como copia informativa."""
    catalog = CuratedRecipientCatalog(REAL).catalog()
    competence = resolve_competence("via_pecuaria_oficial")
    assignment = assign_recipients(competence, "28043", catalog)
    assert competence.area == "vias_pecuarias"
    assert assignment.principal.name == "Comunidad de Madrid"
    assert assignment.principal.unit == "Área de Vías Pecuarias"
    assert [r.name for r in assignment.informative_copies] == ["Ayuntamiento de Colmenar de Oreja"]
    assert assignment.informative_copies[0].kind == "ayuntamiento"


@pytest.mark.parametrize("source", ["catastro_vt", "mtn50_historico", "minuta_mtn50_historica"])
def test_ca2_camino_de_catastro_o_mtn_va_al_ayuntamiento(source: SourceKind) -> None:
    """Dado un tramo cuyo trazado viene solo de camino de Catastro o del MTN, cuando se
    resuelve, entonces el destinatario es el ayuntamiento de su municipio."""
    catalog = CuratedRecipientCatalog(REAL).catalog()
    assignment = assign_recipients(resolve_competence(source), "28052", catalog)
    assert assignment.competence.area == "caminos_municipales"
    assert assignment.principal.name == "Ayuntamiento de Chinchón"
    assert assignment.principal.kind == "ayuntamiento"
    assert assignment.informative_copies == ()


def test_ca3_varias_fuentes_prioridad_cerrada_y_fuente_decisiva() -> None:
    """Dado un tramo con trazados de varias fuentes, cuando se resuelve, entonces la regla es
    determinista y documentada (prioridad cerrada) y el resultado lleva la fuente que decidió."""
    assert COMPETENCE_PRIORITY == (
        "vias_pecuarias",
        "dominio_publico_hidraulico",
        "montes_utilidad_publica",
        "caminos_municipales",
    )
    competence = resolve_competence(
        "planimetria_historica", ["catastro_vt", "via_pecuaria_oficial", "mtn50_historico"]
    )
    assert competence.area == "vias_pecuarias"
    assert competence.deciding_source == "via_pecuaria_oficial"
    assert competence.considered_sources == (
        "catastro_vt",
        "mtn50_historico",
        "planimetria_historica",
        "via_pecuaria_oficial",
    )
    municipal = resolve_competence("planimetria_historica", ["mtn50_historico", "catastro_vt"])
    assert municipal.area == "caminos_municipales"
    assert municipal.deciding_source == "catastro_vt"  # la menor de las que dan el área
    adr = next((REPO / "docs" / "adr").glob("0105-*.md")).read_text(encoding="utf-8")
    assert "Prioridad cerrada" in adr


def test_ca4_dph_y_montes_modelados_sin_uso_y_fuente_sin_competencia_falla() -> None:
    """Dado un destinatario no previsto (DPH, montes), cuando se pide, entonces existe como
    valor cerrado del modelo pero ningún tramo actual lo produce; una fuente sin competencia
    definida falla con motivo, nunca por defecto."""
    assert "dominio_publico_hidraulico" in COMPETENCE_AREAS
    assert "montes_utilidad_publica" in COMPETENCE_AREAS
    produced = {area for area in SOURCE_COMPETENCE.values() if area is not None}
    assert "dominio_publico_hidraulico" not in produced
    assert "montes_utilidad_publica" not in produced
    assert set(SOURCE_COMPETENCE) == set(get_args(SourceKind))
    for source in get_args(SourceKind):
        area = SOURCE_COMPETENCE[source]
        if area is not None:
            assert resolve_competence(source).area == area
    partial: dict[SourceKind, CompetenceArea | None] = {
        key: value for key, value in SOURCE_COMPETENCE.items() if key != "catastro_vt"
    }
    with pytest.raises(CompetenceResolutionError) as info:
        resolve_competence("catastro_vt", table=partial)
    assert info.value.reason == "fuente_sin_competencia_definida"
    assert "catastro_vt" in str(info.value)


def test_ca5_entidad_nueva_sin_cambiar_codigo_y_fichero_no_valido_sin_valores(
    tmp_path: Path,
) -> None:
    """Dado el catálogo curado de destinatarios (`curated/informes/destinatarios.json`,
    entrada humana bajo la guardia de curated/**), cuando se añade una entidad nueva,
    entonces se puede usar sin cambiar código; un fichero no válido falla sin repetir valores."""
    document = _fixture()
    document["destinatarios"].append(
        {
            "id": "entidad-sintetica-dph",
            "tipo": "entidad",
            "nombre": "Confederación sintética de prueba",
            "competencias": ["dominio_publico_hidraulico"],
            "municipios": ["99001"],
            "procedencia": {
                "url": "https://example.org/sintetica/dph",
                "consultado": "2099-01-01",
                "licencia": "licencia sintética de prueba",
            },
        }
    )
    catalog = _catalog(tmp_path / "nuevo", document)
    competence = resolve_competence(
        "catastro_vt", [], table={"catastro_vt": "dominio_publico_hidraulico"}
    )
    assignment = assign_recipients(competence, "99001", catalog)
    assert assignment.principal.recipient_id == "entidad-sintetica-dph"
    assert [r.recipient_id for r in assignment.informative_copies] == ["ayto-99001"]

    broken = _fixture()
    broken["destinatarios"][1]["tipo"] = SENTINEL
    message = _rejection(tmp_path / "roto", broken)
    assert "destinatario 2: tipo" in message
    assert SENTINEL not in message
    (tmp_path / "ausente").mkdir()
    with pytest.raises(RecipientCatalogFileError):
        CuratedRecipientCatalog(tmp_path / "ausente").catalog()


def test_ca6_sin_titularidad_ni_referencias_en_modelo_ni_catalogo() -> None:
    """Ningún dato de titularidad ni referencia catastral entra en el modelo ni en el catálogo."""
    fields = set(Recipient.__dataclass_fields__) | set(RecipientProvenance.__dataclass_fields__)
    assert fields == {
        "recipient_id",
        "kind",
        "name",
        "unit",
        "parent_body",
        "competences",
        "municipalities",
        "provenance",
        "url",
        "consulted_on",
        "licence",
    }
    for path in (REAL / "destinatarios.json", FIXTURE):
        text = path.read_text(encoding="utf-8")
        assert not CADASTRAL_REFERENCE_RE.search(text)
        assert "@" not in text.replace('"destinatarios@1"', "")  # solo la marca de formato
        for term in ("titular", "propietari", "dueño", "a nombre de"):
            assert term not in text.casefold()


def test_ca7_convergencia_con_via_pecuaria_red_del_ign_no_decide_y_ninguna_decide() -> None:
    """Dado un tramo cuyo sujeto es `catastro_vt` y cuya tabla de convergencia dice que la vía
    pecuaria oficial «aparece», cuando se resuelve, entonces el principal es el Área de Vías
    Pecuarias, `fuente_decisiva = via_pecuaria_oficial`, y el ayuntamiento va en copia. Dado
    un tramo en el que solo «aparece» además `ign_red_transporte`, entonces esa fuente no
    cambia nada (no decide competencia) y decide la del sujeto. Dado un tramo en el que
    **ninguna** fuente decide (solo `ign_red_transporte`), entonces falla con
    `sin_fuente_con_competencia`. El resultado es el mismo con las fuentes en cualquier
    orden y repetidas."""
    catalog = CuratedRecipientCatalog(REAL).catalog()
    competence = resolve_competence("catastro_vt", ["via_pecuaria_oficial"])
    assignment = assign_recipients(competence, "28180", catalog)
    assert competence.deciding_source == "via_pecuaria_oficial"
    assert assignment.principal.unit == "Área de Vías Pecuarias"
    assert [r.recipient_id for r in assignment.informative_copies] == ["ayto-28180"]

    only_ign = resolve_competence("catastro_vt", ["ign_red_transporte"])
    assert only_ign.area == "caminos_municipales"
    assert only_ign.deciding_source == "catastro_vt"

    with pytest.raises(CompetenceResolutionError) as info:
        resolve_competence("ign_red_transporte", ["ign_red_transporte"])
    assert info.value.reason == "sin_fuente_con_competencia"

    sources: list[SourceKind] = ["via_pecuaria_oficial", "ign_red_transporte", "mtn50_historico"]
    results = {
        resolve_competence("catastro_vt", list(order) + list(order))
        for order in itertools.permutations(sources)
    }
    assert len(results) == 1


def test_ca8_cero_o_varios_destinatarios_fallan_y_sin_copia_si_principal_es_ayuntamiento(
    tmp_path: Path,
) -> None:
    """Dado el catálogo, cuando para un (área de competencia, municipio) hay cero
    destinatarios, entonces la resolución falla con `sin_destinatario` nombrando área y
    código INE; con dos o más, falla con `destinatario_ambiguo` (nunca elige uno). Si el
    principal ya es el ayuntamiento, no hay copia (nunca el mismo destinatario dos veces)."""
    catalog = _catalog(tmp_path / "base", _fixture())
    via = resolve_competence("via_pecuaria_oficial")
    with pytest.raises(CompetenceResolutionError) as missing:
        assign_recipients(via, "99003", catalog)
    assert missing.value.reason == "sin_destinatario"
    assert "vias_pecuarias" in str(missing.value)
    assert "99003" in str(missing.value)

    twice = _fixture()
    duplicate = copy.deepcopy(twice["destinatarios"][0])
    duplicate["id"] = "entidad-sintetica-vias-bis"
    twice["destinatarios"].append(duplicate)
    ambiguous = _catalog(tmp_path / "doble", twice)
    with pytest.raises(CompetenceResolutionError) as info:
        assign_recipients(via, "99001", ambiguous)
    assert info.value.reason == "destinatario_ambiguo"

    municipal = assign_recipients(resolve_competence("catastro_vt"), "99001", catalog)
    assert municipal.principal.recipient_id == "ayto-99001"
    assert municipal.informative_copies == ()


def test_ca9_catalogo_real_valido_y_completo_para_el_hito() -> None:
    """Dado el `curated/informes/destinatarios.json` real de la PR, cuando se valida, entonces
    es válido y resuelve las dos áreas en uso (`vias_pecuarias`, `caminos_municipales`) para
    los 7 municipios de `HITO_MUNICIPALITY_CODES`, con un ayuntamiento por municipio cuyo
    nombre es «Ayuntamiento de <nombre de `site/datos/cobertura.geojson`>»; y no hay ningún
    destinatario con `dominio_publico_hidraulico` ni `montes_utilidad_publica`."""
    catalog = CuratedRecipientCatalog(REAL).catalog()
    coverage = json.loads(COVERAGE.read_text(encoding="utf-8"))
    names = {f["properties"]["ine"]: f["properties"]["nombre"] for f in coverage["features"]}
    assert set(HITO_MUNICIPALITY_CODES) <= set(names)
    for code in HITO_MUNICIPALITY_CODES:
        municipal = assign_recipients(resolve_competence("catastro_vt"), code, catalog)
        assert municipal.principal.kind == "ayuntamiento"
        assert municipal.principal.name == f"Ayuntamiento de {names[code]}"
        via = assign_recipients(resolve_competence("via_pecuaria_oficial"), code, catalog)
        assert via.principal.unit == "Área de Vías Pecuarias"
        assert via.informative_copies == (municipal.principal,)
    for recipient in catalog.recipients:
        assert "dominio_publico_hidraulico" not in recipient.competences
        assert "montes_utilidad_publica" not in recipient.competences
        assert recipient.provenance.url.startswith("https://")
    assert len(catalog.recipients) == 8


_TEXT_CASES = {
    "correo": "contacto@example.org",
    "telefono": "Ayuntamiento 918 123 456",
    "referencia": f"Ayuntamiento {FAKE_REFERENCE}",
    "localizador": "https://example.org/?refcat=1",
    "titularidad": "Propietario sintético",
}


@pytest.mark.parametrize("case", sorted(_TEXT_CASES))
def test_ca10_textos_vetados_y_claves_fuera_de_lista_se_rechazan_sin_valor(
    tmp_path: Path, case: str
) -> None:
    """Dado un catálogo con un correo (`@`), un teléfono, una forma de referencia catastral o
    un localizador de parcela, un término de titularidad u otra clave fuera de la lista
    blanca en cualquier posición, cuando se lee, entonces se rechaza entero con el campo y la
    posición («destinatario 3: nombre»), nunca con el valor; y la composición de un
    `Recipient` con esos textos también falla en el dominio."""
    value = _TEXT_CASES[case]
    document = _fixture()
    field = "procedencia" if case == "localizador" else "nombre"
    if case == "localizador":
        document["destinatarios"][2]["procedencia"]["url"] = value
    else:
        document["destinatarios"][2]["nombre"] = value
    message = _rejection(tmp_path, document)
    assert f"destinatario 3: {field}" in message
    assert value not in message
    assert not CADASTRAL_REFERENCE_RE.search(message)

    with pytest.raises(InvalidRecipientError) as info:
        Recipient(
            recipient_id="entidad-x",
            kind="entidad",
            name="Entidad sintética",
            unit=None if case == "localizador" else value,
            parent_body=None,
            competences=("vias_pecuarias",),
            municipalities=("99001",),
            provenance=RecipientProvenance(
                url="https://example.org/",
                consulted_on=date(2099, 1, 1),
                licence=value if case == "localizador" else "licencia sintética",
            ),
        )
    assert value not in str(info.value)


@pytest.mark.parametrize("key", ["correo", "telefono", "direccion", "titular", "nota"])
def test_ca10_clave_fuera_de_la_lista_blanca_se_rechaza(tmp_path: Path, key: str) -> None:
    """Otra clave fuera de la lista blanca en cualquier posición se rechaza entera, sin
    nombrarla ni repetir su valor."""
    document = _fixture()
    document["destinatarios"][2][key] = SENTINEL
    with pytest.raises(RecipientCatalogFileError) as info:
        _catalog(tmp_path, document)
    assert info.value.detail == "destinatario 3: 1 claves desconocidas"
    assert SENTINEL not in str(info.value)
