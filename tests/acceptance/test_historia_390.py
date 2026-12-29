"""Historia #390: estado jurídico de cada vía pecuaria como dato curado con procedencia
(clasificación, deslinde, amojonamiento). Un test por criterio de aceptación.

Los ficheros de entrada son sintéticos (`tests/legal_status_support.py`) salvo en CA9, que
lee los `curated/vias_pecuarias/<ine>/estado_juridico.json` reales y se salta mientras una
persona no los haya transcrito contra los PDF (`pendiente-local`). La capa de la IDEM sale
siempre de las fixtures reales, con `--sin-red`."""

import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.cli import main as cli
from parcel_intel.domain import legal_status, legal_width, livestock_trail
from parcel_intel.domain.legal_status import (
    LEGAL_ACT_KINDS,
    TRAIL_LEGAL_STATES,
    ActScope,
    LegalAct,
    TrailLegalStatus,
    associate_legal_statuses,
    describe_legal_status,
    legal_state,
    resolve_legal_statuses,
)
from parcel_intel.domain.provenance import Provenance
from parcel_intel.ports.errors import LegalStatusCatalogFileError
from tests.legal_status_support import (
    acts,
    colmenar_document,
    document,
    trails,
    widths_document,
    write_both,
    write_statuses,
    write_widths,
)
from tests.legal_width_support import CURATED, SENTINEL, idem_trail, real_layers

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

REPO = Path(__file__).resolve().parents[2]
REGISTRY = REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
REGISTRY_SECTION = "## Estado jurídico curado de las vías pecuarias (historia #390)"


@pytest.fixture(scope="module")
def cache_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("cache")
    real_layers(path)
    return path


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args = cli._build_parser().parse_args(["estado-juridico-vias", *argv])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def _read(root: Path, code: str = "28180") -> tuple[TrailLegalStatus, ...]:
    catalog = CuratedLegalStatusCatalog(root).get_catalog(code)
    assert catalog is not None
    return resolve_legal_statuses(catalog, CuratedLegalWidthCatalog(root).get_catalog(code))


def _with_landmarking(doc: dict[str, object]) -> dict[str, object]:
    disposiciones = doc["disposiciones"]
    assert isinstance(disposiciones, list)
    disposiciones.append(
        {
            **disposiciones[2],
            "id": "BOCM-20140110-3",
            "url": "https://www.bocm.es/boletin/CM_Orden_BOCM/2014/01/10/BOCM-20140110-3.PDF",
        }
    )
    acts(doc, 0).append(
        {
            "tipo": "amojonamiento",
            "disposicion": "BOCM-20140110-3",
            "fecha": "2013-12-02",
            "alcance": "via_completa",
        }
    )
    return doc


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_ca1_lee_una_entidad_por_via_con_actos_ordenados(tmp_path: Path) -> None:
    """CA1. Dado un `estado_juridico.json` válido con una vía con clasificación, deslinde
    (inicio, información pública y aprobación) y amojonamiento, cuando se lee, entonces se
    obtiene una entidad por vía con sus actos ordenados por fecha, cada uno con tipo cerrado
    (`clasificacion`, `deslinde_inicio`, `deslinde_informacion_publica`, `deslinde_aprobado`,
    `amojonamiento`, `antecedente_acuerdo_municipal`), fecha, disposición (id BOE/BOCM/BOPM
    con su URL canónica) y tramo descrito."""
    doc = _with_landmarking(document())
    acts(doc, 0).reverse()  # el orden del fichero no importa
    acts(doc, 0)[0]["tramo_descrito"] = "de la raya de Fuentidueña de Tajo al casco"
    write_both(tmp_path, doc)
    statuses = _read(tmp_path)
    assert [s.name for s in statuses] == [t["nombre"] for t in trails(doc)]
    canuelo = statuses[0]
    assert [a.kind for a in canuelo.acts] == [
        "clasificacion",
        "deslinde_inicio",
        "deslinde_informacion_publica",
        "deslinde_aprobado",
        "amojonamiento",
    ]
    assert [a.act_date for a in canuelo.acts] == sorted(a.act_date for a in canuelo.acts)
    assert set(LEGAL_ACT_KINDS) == {
        "clasificacion",
        "deslinde_inicio",
        "deslinde_informacion_publica",
        "deslinde_aprobado",
        "amojonamiento",
        "antecedente_acuerdo_municipal",
        "clasificacion_anulada_sentencia",  # #794, ADR 0139
        "referencia_clasificacion",  # #810: solo del BOCM histórico
    }
    by_kind = {a.kind: a for a in canuelo.acts}
    assert by_kind["clasificacion"].url == "https://www.boe.es/buscar/doc.php?id=BOE-A-1969-49149"
    assert by_kind["deslinde_aprobado"].identifier == "BOCM-20130417-22"
    assert by_kind["deslinde_aprobado"].act_date == date(2013, 3, 8)
    assert by_kind["deslinde_aprobado"].published_on == date(2013, 4, 17)
    assert by_kind["deslinde_aprobado"].url == (
        "https://www.bocm.es/boletin/CM_Orden_BOCM/2013/04/17/BOCM-20130417-22.PDF"
    )
    assert by_kind["amojonamiento"].section_description == (
        "de la raya de Fuentidueña de Tajo al casco"
    )
    # BOPM, con su página y precisión de mes.
    write_statuses(tmp_path, colmenar_document(), "28043")
    [mesa] = _read(tmp_path, "28043")
    [antecedent] = mesa.acts
    assert (antecedent.bulletin, antecedent.page, antecedent.date_precision) == ("BOPM", 3, "mes")


def _mutate_missing_disposition(doc: dict[str, object]) -> None:
    del acts(doc, 0)[1]["disposicion"]


def _mutate_missing_date(doc: dict[str, object]) -> None:
    del acts(doc, 0)[3]["fecha"]


def _mutate_bad_identifier(doc: dict[str, object]) -> None:
    disposiciones = doc["disposiciones"]
    assert isinstance(disposiciones, list)
    disposiciones[0]["id"] = f"BOCM-{SENTINEL}"


def _mutate_unknown_key(doc: dict[str, object]) -> None:
    acts(doc, 0)[2][SENTINEL] = SENTINEL


def _mutate_classification_with_date(doc: dict[str, object]) -> None:
    acts(doc, 0)[0]["fecha"] = "1969-10-08"


@pytest.mark.parametrize(
    ("mutate", "where", "field"),
    [
        (_mutate_missing_disposition, "vía 1, acto 2", "disposicion"),
        (_mutate_missing_date, "vía 1, acto 4", "fecha"),
        (_mutate_bad_identifier, "disposición 1", "id"),
        (_mutate_unknown_key, "vía 1, acto 3", "claves desconocidas"),
        (_mutate_classification_with_date, "vía 1, acto 1", "claves desconocidas"),
    ],
)
def test_ca2_acto_incompleto_o_mal_formado_rechaza_el_fichero(
    tmp_path: Path, mutate: object, where: str, field: str
) -> None:
    """CA2. Dado un acto sin disposición, sin fecha, con un identificador que no cumple el
    formato de su boletín o con una clave fuera de la lista cerrada, cuando se lee, entonces
    el fichero entero se rechaza y el mensaje nombra fichero, posición y campo, sin repetir
    el valor. *(Precisión del arquitecto: un acto `clasificacion` no lleva `fecha`; su fecha
    es la de la orden de `anchuras.json`, y llevar `fecha` en él es una clave fuera de la
    lista.)*"""
    doc = document()
    assert callable(mutate)
    mutate(doc)
    path = write_statuses(tmp_path, doc)
    with pytest.raises(LegalStatusCatalogFileError) as info:
        CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")
    message = str(info.value)
    assert str(path) in message and "estado_juridico.json" in message
    assert where in message and field in message
    assert SENTINEL not in message


@pytest.mark.parametrize(
    "mutation",
    ["clave_persona", "tramo_don", "tramo_sociedad", "referencia_catastral", "titularidad"],
)
def test_ca3_campos_de_persona_titularidad_o_catastro_se_rechazan(
    tmp_path: Path, mutation: str
) -> None:
    """CA3. Dado un fichero con un campo que parezca nombre de persona o sociedad,
    referencia catastral o dato de titularidad (clave fuera de la lista blanca), cuando se
    lee, entonces se rechaza entero (la lista blanca no admite texto libre salvo
    `tramo_descrito` con longitud máxima y sin esas marcas)."""
    invented = "Fulgencio Arrabalde Quintanilla"
    doc = document()
    aprobado = acts(doc, 2)[2]
    if mutation == "clave_persona":
        aprobado["alegante"] = invented
    elif mutation == "tramo_don":
        aprobado["tramo_descrito"] = f"hasta las tierras de don {invented}"
    elif mutation == "tramo_sociedad":
        aprobado["tramo_descrito"] = f"junto a {invented} S.L."
    elif mutation == "referencia_catastral":
        aprobado["tramo_descrito"] = "junto a 28043A01200034"
    else:
        trails(doc)[0]["titular"] = invented
    write_both(tmp_path, doc)
    with pytest.raises(LegalStatusCatalogFileError) as info:
        CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")
    message = str(info.value)
    assert invented not in message and "Fulgencio" not in message
    assert "28043A01200034" not in message
    # Longitud máxima de tramo_descrito.
    doc = document()
    acts(doc, 2)[2]["tramo_descrito"] = "a" * 201
    write_statuses(tmp_path, doc)
    with pytest.raises(LegalStatusCatalogFileError, match="tramo_descrito"):
        CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")


def test_ca4_estado_cerrado_con_prioridad_y_amojonamiento_coherente(tmp_path: Path) -> None:
    """CA4. *(ajustado por el arquitecto)* Dado el estado de una unidad (vía, o vía y
    tramo), cuando se calcula, entonces es uno de un conjunto cerrado y se deduce solo de
    los actos que la alcanzan, en este orden de prioridad: `deslindada` (hay
    `deslinde_aprobado`), `deslinde_sin_tramo_asignado` (la vía tiene un acto de deslinde de
    una parte que el dato no asigna a ningún tramo y ningún `deslinde_aprobado` alcanza esta
    unidad), `deslinde_en_tramitacion` (inicio o información pública sin aprobación),
    `clasificada_sin_deslinde_localizado` (hay clasificación y ningún acto de deslinde),
    `antecedente_sin_deslinde_aprobado` (solo un antecedente) o `sin_datos`. Un amojonamiento
    sin un `deslinde_aprobado` de fecha igual o anterior que alcance todos sus tramos es un
    error de datos (fichero rechazado)."""
    assert TRAIL_LEGAL_STATES == (
        "deslindada",
        "deslinde_sin_tramo_asignado",
        "deslinde_en_tramitacion",
        "clasificada_sin_deslinde_localizado",
        "sin_clasificacion_vigente_localizada",  # #794, ADR 0139
        "antecedente_sin_deslinde_aprobado",
        "referencia_clasificacion_bocm",  # #810
        "sin_datos",
    )

    def act(kind: str, scope: ActScope | None = None) -> LegalAct:
        return LegalAct(
            kind=kind,  # type: ignore[arg-type]
            act_date=date(2010, 1, 1),
            date_precision="dia",
            scope=scope or ActScope("via_completa"),
            identifier="BOCM-20100420-5",
            bulletin="BOCM",
            url="https://example.invalid",
            published_on=date(2010, 4, 20),
            page=None,
            section_description=None,
            provenance=Provenance("x", "https://example.invalid", date(2026, 11, 29)),
        )

    unassigned = ActScope("sin_tramo_asignado")
    cases = [
        ((act("clasificacion"), act("deslinde_inicio"), act("deslinde_aprobado")), "deslindada"),
        (
            (act("deslinde_aprobado"), act("deslinde_inicio", unassigned)),
            "deslindada",
        ),
        (
            (act("deslinde_inicio"), act("deslinde_aprobado", unassigned)),
            "deslinde_sin_tramo_asignado",
        ),
        ((act("clasificacion"), act("deslinde_informacion_publica")), "deslinde_en_tramitacion"),
        (
            (act("clasificacion"), act("antecedente_acuerdo_municipal")),
            "clasificada_sin_deslinde_localizado",
        ),
        ((act("antecedente_acuerdo_municipal"),), "antecedente_sin_deslinde_aprobado"),
        ((), "sin_datos"),
    ]
    for reached, expected in cases:
        assert legal_state(TrailLegalStatus("X", 1, reached), None) == expected
    # Solo los actos que la alcanzan: un deslinde del tramo 2 no hace deslindado el tramo 1.
    other = TrailLegalStatus("X", 2, (act("deslinde_aprobado", ActScope("tramos", (2,))),))
    assert legal_state(other, 1) == "sin_datos"
    # Amojonamiento sin deslinde aprobado anterior: fichero rechazado.
    doc = _with_landmarking(document())
    acts(doc, 0)[-1]["fecha"] = "2013-03-07"
    path = write_both(tmp_path, doc)
    with pytest.raises(LegalStatusCatalogFileError, match="amojonamiento") as info:
        CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")
    assert str(path) in str(info.value) and "vía 1" in str(info.value)


def test_ca5_deslinde_parcial_solo_en_los_tramos_declarados(tmp_path: Path) -> None:
    """CA5. Dado un tramo (vía y número de tramo), cuando el deslinde cubre un tramo parcial
    («desde la raya de Fuentidueña hasta la zona concentrada de Villamanrique»), entonces el
    estado `deslindada` se aplica a los tramos que el fichero declara y no a la vía
    entera."""
    write_both(tmp_path)
    asperillas = _read(tmp_path)[2]
    assert asperillas.name == "Vereda de las Asperillas"
    assert legal_state(asperillas, 2) == "deslindada"
    assert legal_state(asperillas, 1) == "clasificada_sin_deslinde_localizado"


def test_ca6_asociacion_exacta_y_nombres_unicos(tmp_path: Path) -> None:
    """CA6. *(ajustado por el arquitecto)* Dados los tramos de la IDEM de un municipio,
    cuando se asocian al estado jurídico, entonces la asociación es exacta (nombre
    normalizado y tramo, reutilizando `normalize_trail_name`, `split_idem_section` y
    `livestock_trail_role` de #283), con resultado `casada`, `ambigua`, `sin_casar` o
    `huerfana`, nunca por parecido; una vía sin entrada es `sin_datos`, no «sin deslinde».
    Dos vías del fichero con el mismo nombre normalizado rechazan el fichero entero (así
    `ambigua` no puede darse y el recuento lo muestra a 0)."""
    assert vars(legal_status)["normalize_trail_name"] is legal_width.normalize_trail_name
    assert vars(legal_status)["split_idem_section"] is legal_width.split_idem_section
    assert vars(legal_status)["livestock_trail_role"] is livestock_trail.livestock_trail_role
    write_both(tmp_path)
    statuses = _read(tmp_path)
    matches, orphans = associate_legal_statuses(
        "28180",
        [
            idem_trail("2818001", "VEREDA DEL CAÑUELO"),
            idem_trail("2818003,1", "Vereda de las Esperillas.(Tramo 1)"),
            idem_trail("2818009", "Vereda Desconocida"),
        ],
        statuses,
    )
    outcomes = {m.trail_code: (m.outcome, m.state) for m in matches}
    assert outcomes["2818001"] == ("casada", "deslindada")
    assert outcomes["2818003,1"] == ("sin_casar", "sin_datos")  # nunca por parecido
    assert outcomes["2818009"] == ("sin_casar", "sin_datos")
    assert {(o.name, o.section) for o in orphans} == {
        ("Vereda de San José", None),
        ("Vereda de las Asperillas", 1),
        ("Vereda de las Asperillas", 2),
    }
    doc = document()
    trails(doc).append({**trails(doc)[0], "nombre": "vereda del canuelo"})
    write_statuses(tmp_path, doc)
    with pytest.raises(LegalStatusCatalogFileError, match="mismo nombre normalizado"):
        CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")


def test_ca7_textos_cerrados_con_disposicion_y_no_localizado() -> None:
    """CA7. Dado el texto de un estado, cuando se describe, entonces sale de una única
    función con textos cerrados que incluyen siempre la disposición citada (salvo
    `sin_datos`, que no tiene ninguna) y la frase «no localizado» (nunca «no existe») para la
    ausencia; los textos nuevos son **internos** hasta que #366 hija B (#399) los lleve a
    público con visto bueno del fundador."""

    def act(kind: str, scope: str = "via_completa") -> LegalAct:
        return LegalAct(
            kind=kind,  # type: ignore[arg-type]
            act_date=date(2010, 12, 3),
            date_precision="dia",
            scope=ActScope(scope),  # type: ignore[arg-type]
            identifier="BOCM-20110114-14",
            bulletin="BOCM",
            url="https://example.invalid",
            published_on=date(2011, 1, 14),
            page=None,
            section_description=None,
            provenance=Provenance("x", "https://example.invalid", date(2026, 11, 29)),
        )

    cited = {
        "deslindada": [act("deslinde_aprobado")],
        "deslinde_sin_tramo_asignado": [act("deslinde_aprobado", "sin_tramo_asignado")],
        "deslinde_en_tramitacion": [act("deslinde_inicio")],
        "clasificada_sin_deslinde_localizado": [act("clasificacion")],
        "antecedente_sin_deslinde_aprobado": [act("antecedente_acuerdo_municipal")],
        "sin_datos": [],
        # #794 (ADR 0139): la clasificación y el acto que la anula.
        "sin_clasificacion_vigente_localizada": [
            act("clasificacion"),
            LegalAct(
                kind="clasificacion_anulada_sentencia",
                act_date=date(2011, 1, 1),
                date_precision="dia",
                scope=ActScope("via_completa"),
                identifier="BOE-A-1978-27728",
                bulletin="BOE",
                url="https://example.invalid",
                published_on=None,
                page=None,
                section_description=None,
                provenance=Provenance("x", "https://example.invalid", date(2026, 11, 29)),
                annuls="BOCM-20110114-14",
            ),
        ],
    }
    # #810: la referencia del BOCM histórico (acto propio, sin clasificación).
    cited["referencia_clasificacion_bocm"] = [
        LegalAct(
            kind="referencia_clasificacion",
            act_date=date(1990, 1, 5),
            date_precision="dia",
            scope=ActScope("via_completa"),
            identifier="bh-901",
            bulletin="BOCM",
            url="https://www.bocm.es/boletin/CM_Boletin_BOCM/1990/01/05/00300.pdf",
            published_on=date(1990, 1, 5),
            page=12,
            section_description=None,
            provenance=Provenance("x", "https://example.invalid", date(2026, 11, 29)),
            origin="bocm_historico",
        )
    ]
    for state in TRAIL_LEGAL_STATES:
        text = describe_legal_status(state, cited[state])
        assert "no existe" not in text
        if state == "referencia_clasificacion_bocm":
            assert "referencia a una orden de clasificación" in text and "no se ha leído" in text
            continue
        if state == "sin_datos":
            assert "BOCM" not in text
        else:
            assert "BOCM-20110114-14" in text
        if state != "deslindada":
            assert "no localizad" in text
    # Única función: ningún otro módulo de src/ la llama salvo la CLI, y nada la publica.
    callers = sorted(
        str(p.relative_to(REPO))
        for p in (REPO / "src").rglob("*.py")
        if "describe_legal_status(" in p.read_text(encoding="utf-8")
    )
    assert callers == [
        "src/parcel_intel/cli/main.py",
        "src/parcel_intel/domain/legal_status.py",
    ]
    # Desde #399 (ADR 0088) el estado jurídico se publica con sus textos PÚBLICOS
    # (`published_legal_status`); los internos de esta historia siguen sin publicarse.
    for p in (REPO / "src").rglob("*.py"):
        text = p.read_text(encoding="utf-8")
        if "describe_legal_status" in text or "cite_legal_act" in text:
            assert "publish" not in p.stem and "sink" not in p.stem, p


def test_ca8_comando_solo_imprime(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado el comando `estado-juridico-vias --municipio 28180 [--ambito] [--curated
    curated/vias_pecuarias] [--cache data/raw] [--sin-red]`, cuando se ejecuta, entonces solo
    imprime (como `anchuras-legales`): por municipio, `fichero: sí/no`, recuento por estado y
    casadas/ambiguas/sin_casar/huérfanas, una línea por vía con su estado y sus actos
    citados; no escribe nada ni toca `site/`; un fichero no válido falla ese municipio (el
    lote sigue) y sale con 1; sin `--municipio` ni `--ambito` sale con 1."""
    curated = tmp_path / "curated"
    write_both(curated)
    site = REPO / "site"
    site_before = _files(site) if site.exists() else {}
    before = _files(tmp_path)
    cache_before = _files(cache_dir)
    common = ("--curated", str(curated), "--cache", str(cache_dir), "--sin-red")
    code, out, err = _run(capsys, "--municipio", "28180", *common)
    assert code == 0, err
    lines = out.splitlines()
    assert lines[:4] == [
        "28180 Villarejo de Salvanés",
        "  fichero: sí",
        "  deslindada=3 deslinde_sin_tramo_asignado=0 deslinde_en_tramitacion=0 "
        "clasificada_sin_deslinde_localizado=1 sin_clasificacion_vigente_localizada=0 "
        "antecedente_sin_deslinde_aprobado=0 referencia_clasificacion_bocm=0 sin_datos=0",
        "  casada=4 ambigua=0 sin_casar=0 huerfana=0 otros_municipios=3",
    ]
    assert lines[4] == (
        "  tramo CD_VP=2818001 tipo=Vereda «Vereda del Cañuelo» tramo=-: casada con «Vereda "
        "del Cañuelo» tramo=-: deslindada: deslinde aprobado el 8 de marzo de 2013 "
        "(BOCM-20130417-22)"
    )
    assert lines[5].startswith("    acto clasificación el 8 de octubre de 1969 (BOE-A-1969-49149)")
    # Todo el ámbito: los municipios sin fichero salen «fichero: no».
    code, out, err = _run(capsys, "--ambito", *common)
    assert code == 0, err
    assert out.count("  fichero: no") == 6 and out.count("  fichero: sí") == 1
    # Un fichero no válido falla ese municipio y el lote sigue.
    write_statuses(curated, {"municipio": "28043"}, "28043")
    code, out, err = _run(capsys, "--municipio", "28043", "--municipio", "28180", *common)
    assert code == 1
    assert "FALLO 28043: Fichero de estado jurídico no válido" in err
    assert "28180 Villarejo de Salvanés" in out and "28043 Colmenar" not in out
    # No escribe nada.
    (curated / "28043" / "estado_juridico.json").unlink()
    assert _files(tmp_path) == before
    assert _files(cache_dir) == cache_before
    assert (_files(site) if site.exists() else {}) == site_before
    code, out, err = _run(capsys)
    assert code == 1 and out == "" and "--municipio" in err


def test_ca9_datos_reales_curados(cache_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CA9. *(ajustado por el arquitecto)* Dados los datos reales curados (Villarejo:
    Cañuelo, San José y Asperillas; Colmenar: Vereda de la Mesa con antecedente de 1913),
    cuando se ejecuta el comando con `--sin-red` sobre las fixtures reales de la IDEM,
    entonces la Vereda del Cañuelo y la Vereda de San José salen `casada` y `deslindada` con
    BOCM-20130417-22; de los dos tramos de la IDEM de la Vereda de las Asperillas, los que el
    fichero asigne al deslinde de BOCM-20110114-14 salen `deslindada` y el resto con el
    estado que les den sus actos (si la persona que transcribe no puede asignar el tramo con
    el PDF y su plano, el acto va con `alcance: "sin_tramo_asignado"` y los dos tramos salen
    `deslinde_sin_tramo_asignado`); la Vereda de la Mesa sale `casada` y
    `antecedente_sin_deslinde_aprobado`; y ninguna salida contiene nombres de personas.
    [pendiente-local: los datos reales los transcribe y verifica una persona contra los PDF
    de la caché interna; el agente no escribe en `curated/**`]"""
    real = [CURATED / code / "estado_juridico.json" for code in ("28180", "28043")]
    if not all(path.is_file() for path in real):
        pytest.skip("pendiente-local: sin estado_juridico.json real")
    code, out, err = _run(
        capsys,
        "--municipio",
        "28180",
        "--municipio",
        "28043",
        "--curated",
        str(CURATED),
        "--cache",
        str(cache_dir),
        "--sin-red",
    )
    assert code == 0, err
    heads = {
        line.split("«", 1)[1].split("»", 1)[0]
        + "|"
        + line.split(" tramo=", 1)[1].split(":")[0]: line
        for line in out.splitlines()
        if line.startswith("  tramo CD_VP=")
    }
    for name in ("Vereda del Cañuelo", "Vereda de San José"):
        line = heads[f"{name}|-"]
        assert ": casada con " in line and ": deslindada: " in line
        assert "BOCM-20130417-22" in line
    asperillas = [
        heads["Vereda de las Asperillas.(Tramo 1)|1"],
        heads["Vereda de las Asperillas.(Tramo 2)|2"],
    ]
    catalog = CuratedLegalStatusCatalog(CURATED).get_catalog("28180")
    assert catalog is not None
    [asp] = [t for t in catalog.trails if t.name == "Vereda de las Asperillas"]
    [approval] = [a for a in asp.acts if a.disposition_id == "BOCM-20110114-14"]
    for section, line in enumerate(asperillas, start=1):
        assert ": casada con " in line
        if approval.scope.kind == "sin_tramo_asignado":
            assert ": deslinde_sin_tramo_asignado: " in line
        elif approval.scope.covers(section):
            assert ": deslindada: " in line and "BOCM-20110114-14" in line
        else:
            assert ": deslindada: " not in line
    mesa = heads["Vereda de la Mesa|-"]
    assert ": casada con " in mesa and ": antecedente_sin_deslinde_aprobado: " in mesa
    # Ningún nombre de persona: la lista cerrada de claves y caracteres lo impide en la
    # entrada; aquí se comprueba que la salida no lleva marcas de persona ni de sociedad.
    for text in (out, err):
        for marker in (" don ", " doña ", " D. ", " Dña. ", " S.L.", " S.A.", "herederos"):
            assert marker not in text


def test_ca10_registry_recoge_metodo_canales_y_ausencia_no_comprobada() -> None:
    """CA10. Dado el `REGISTRY.md`, cuando se termina, entonces recoge el método de
    búsqueda (BOCM y BOPM), qué canales se consultaron y cuáles no (archivos municipales y
    Archivo Regional, BOCM 1983–2009), y que la ausencia no está comprobada."""
    text = REGISTRY.read_text(encoding="utf-8")
    start = text.index(REGISTRY_SECTION)
    end = text.index("\n## ", start + 1)
    section = text[start:end]
    for needle in (
        "BOCM",
        "BOPM",
        "frase exacta",
        "Biblioteca Digital de Madrid",
        "OCR",
        "1983",
        "2009",
        "Archivo municipal de Colmenar de Oreja",
        "Archivo Regional",
        "Fondo Documental",
        "no se pudo consultar",
        "ausencia no está comprobada",
        "BOCM-20130417-22",
        "BOCM-20110114-14",
        "BOPM de 31-05-1913",
        "1862",
        "1904",
        "Public Domain Mark",
    ):
        assert needle in section, needle
    lowered = section.lower()
    for word in ("propietari", "finca", "titular", "no existe"):
        assert word not in lowered, word
    # Remisión desde la sección de #26, sin tocar su tabla.
    section_26 = text[text.index("## Vías pecuarias — clasificación y deslinde") :]
    section_26 = section_26[: section_26.index("## Resumen de fuentes no verificadas")]
    assert REGISTRY_SECTION.removeprefix("## ") in section_26


def test_ca11_caso_de_dos_tramos_con_deslinde_y_amojonamiento_parcial(tmp_path: Path) -> None:
    """CA11. *(nuevo, caso no trivial)* Dada una vía de dos tramos con clasificación de
    `via_completa`, un deslinde (inicio, información pública y aprobación) con `alcance: [2]`
    y un amojonamiento con `alcance: [2]`, cuando se asocia con dos tramos sintéticos de la
    IDEM («X. Tramo 1º» y «X.(Tramo 2)»), entonces el tramo 2 sale `deslindada` con sus cinco
    actos y el tramo 1 `clasificada_sin_deslinde_localizado` solo con la clasificación; y con
    el mismo deslinde en `sin_tramo_asignado` los dos tramos salen
    `deslinde_sin_tramo_asignado` y el amojonamiento con `alcance: [2]` rechaza el
    fichero."""

    def build(scope: object, landmarking: bool) -> dict[str, object]:
        doc = document()
        survey = acts(doc, 0)
        for act in survey[1:]:
            act["alcance"] = scope
        if landmarking:
            survey.append(
                {
                    "tipo": "amojonamiento",
                    "disposicion": "BOCM-20130417-22",
                    "fecha": "2013-03-08",
                    "alcance": [2],
                }
            )
        doc["vias"] = [{"nombre": "X", "numero_tramos": 2, "actos": survey}]
        doc["disposiciones"] = doc["disposiciones"][:3]  # type: ignore[index]
        return doc

    idem = [idem_trail("2818001,1", "X. Tramo 1º"), idem_trail("2818001,2", "X.(Tramo 2)")]
    write_both(tmp_path, build([2], landmarking=True))
    matches, orphans = associate_legal_statuses("28180", idem, _read(tmp_path))
    first, second = matches
    assert (first.outcome, second.outcome) == ("casada", "casada") and orphans == ()
    assert second.state == "deslindada" and len(second.acts) == 5
    assert first.state == "clasificada_sin_deslinde_localizado"
    assert [a.kind for a in first.acts] == ["clasificacion"]

    write_statuses(tmp_path, build("sin_tramo_asignado", landmarking=False))
    matches, _ = associate_legal_statuses("28180", idem, _read(tmp_path))
    assert [m.state for m in matches] == ["deslinde_sin_tramo_asignado"] * 2

    write_statuses(tmp_path, build("sin_tramo_asignado", landmarking=True))
    with pytest.raises(LegalStatusCatalogFileError, match="amojonamiento"):
        CuratedLegalStatusCatalog(tmp_path).get_catalog("28180")


def test_ca12_clasificacion_sin_orden_en_anchuras_falla_el_municipio(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA12. *(nuevo)* Dado un acto `clasificacion` que cita un `BOE-A-…` que el
    `anchuras.json` del mismo municipio no declara (o no hay `anchuras.json`), cuando se
    ejecuta el comando, entonces ese municipio falla con un mensaje que nombra
    `estado_juridico.json`, la vía y el acto por posición, sin repetir el identificador, y el
    lote sigue; con un `anchuras.json` no válido, el municipio falla con el mensaje del lector
    de #283."""
    curated = tmp_path / "curated"
    doc = document()
    acts(doc, 1)[0]["disposicion"] = "BOE-A-1999-77777"
    write_both(curated, doc)
    write_statuses(curated, colmenar_document(), "28043")
    common = ("--curated", str(curated), "--cache", str(cache_dir), "--sin-red")
    code, out, err = _run(capsys, "--municipio", "28180", "--municipio", "28043", *common)
    assert code == 1
    [line] = [x for x in err.splitlines() if x.startswith("FALLO 28180")]
    assert "estado_juridico.json" in line and "vía 2, acto 1" in line
    assert "BOE-A-1999-77777" not in err
    assert "28043 Colmenar de Oreja" in out
    # Sin anchuras.json: el mismo fallo.
    (curated / "28180" / "anchuras.json").unlink()
    code, _, err = _run(capsys, "--municipio", "28180", *common)
    assert code == 1 and "vía 1, acto 1" in err and "BOE-A-1969-49149" not in err
    # anchuras.json no válido: el mensaje del lector de #283.
    bad = widths_document()
    bad["ordenes"][0]["licencia"] = SENTINEL  # type: ignore[index]
    write_widths(curated, bad)
    write_statuses(curated, document())
    code, _, err = _run(capsys, "--municipio", "28180", *common)
    assert code == 1
    assert "FALLO 28180: Fichero de anchuras legales no válido" in err
    assert SENTINEL not in err


def test_ca13_sin_estado_juridico_todo_sin_datos(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA13. *(nuevo)* Dado un municipio con `anchuras.json` y sin `estado_juridico.json`
    (Chinchón, Villaconejos), cuando se ejecuta el comando, entonces sale `fichero: no` y
    todos sus tramos `sin_casar` con estado `sin_datos`: la clasificación nunca se deduce de
    `anchuras.json` sin un acto curado."""
    curated = tmp_path / "curated"
    for ine in ("28052", "28170"):
        (curated / ine).mkdir(parents=True)
        source = CURATED / ine / "anchuras.json"
        (curated / ine / "anchuras.json").write_bytes(source.read_bytes())
    code, out, err = _run(
        capsys,
        "--municipio",
        "28052",
        "--municipio",
        "28170",
        "--curated",
        str(curated),
        "--cache",
        str(cache_dir),
        "--sin-red",
    )
    assert code == 0, err
    assert out.count("  fichero: no") == 2
    tramos = [line for line in out.splitlines() if line.startswith("  tramo ")]
    assert tramos
    assert all(": sin_casar (sin fichero de estado jurídico): sin_datos: " in t for t in tramos)
    assert "clasificada" not in "\n".join(tramos)
    for line in out.splitlines():
        if line.startswith("  deslindada="):
            assert line.split()[:-1] == [f"{s}=0" for s in TRAIL_LEGAL_STATES[:-1]]
    json.loads((curated / "28052" / "anchuras.json").read_text(encoding="utf-8"))
