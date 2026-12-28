"""Historia #399 — el estado jurídico de la vía pecuaria entra en la ficha del indicio
(ADR 0088).

Escenario sintético (lección 0012): las capas de #94 (`tests/fixtures/discrepancias_publicar`,
28043) con sus cuatro indicios publicados, que tocan `VP-2` (dos, como sujeto) y `VP-3` (uno
como sujeto y otro, el `DESPLAZAMIENTO` IGN → vías pecuarias, como contraparte). Cada test
copia la capa de vías pecuarias y cambia solo las propiedades del tramo de la IDEM de esas
piezas (nombre, código, tipo y municipio del tramo), lo que no cambia los indicios. El dato
curado es el sintético de #390 (`tests/legal_status_support.py`): el de Villarejo (28180),
con la Vereda de las Asperillas de dos tramos (el 2 deslindado, el 1 solo clasificado), y el
de Colmenar (28043), con el antecedente de 1913 de la Vereda de la Mesa. Nada lee
`curated/` real salvo CA9, que se pasa en local.

Escenario por defecto: `VP-2` es el tramo 1 de la Vereda de las Asperillas, de un tramo de
**Villarejo** (CA11: se asocia con el fichero de 28180 aunque se publique 28043), y `VP-3` es
la Vereda de la Mesa de 28043.
"""

import ast
import copy
import json
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyReportReader
from parcel_intel.adapters.trail_layers.livestock_trail_pieces_reader import (
    GeoJsonLivestockTrailPiecesReader,
)
from parcel_intel.application.associate_legal_statuses import AssociateLegalStatusesUseCase
from parcel_intel.application.build_indicio_legal_statuses import (
    BuildIndicioLegalStatusesUseCase,
)
from parcel_intel.cli import main
from parcel_intel.domain import published_legal_status as pls
from parcel_intel.domain.dossier_checks import OWNERSHIP_TERMS
from parcel_intel.domain.kit_campo import ALLOWED_PROPERTIES
from parcel_intel.domain.legal_status import (
    BOCM_LICENSE,
    BOPM_LICENSE,
    TRAIL_LEGAL_STATES,
    ActScope,
    LegalAct,
)
from parcel_intel.domain.legal_width import BOE_REUSE_LICENSE
from parcel_intel.domain.provenance import Provenance
from parcel_intel.domain.public_card import banned_words_in
from parcel_intel.domain.published_discrepancy import indicio_livestock_trail_ids
from tests.fixtures.candidatos_publicar import generar
from tests.indicio_comparison_support import line, record, report
from tests.indicio_comparison_support import write_internal as write_internal_report
from tests.indicio_publication_support import indicio_publication_options
from tests.legal_status_support import (
    BOPM_URL,
    acts,
    colmenar_document,
    document,
    trails,
    widths_document,
    write_statuses,
    write_widths,
)
from tests.marcas import assert_referencia_aprobacion

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]


@pytest.fixture(autouse=True)
def _sin_union_por_fuente_de_contraste(monkeypatch: pytest.MonkeyPatch) -> None:
    """Estos fixtures traen `AUSENTE_EN_FUENTE` del mismo tramo frente a Catastro y frente al IGN,
    que con la marca del fundador se unen (historia #759, ADR 0133) y cambiarían recuentos, ids,
    textos y peso. Aquí se prueba lo de esta historia, no la unión (la cubre
    `test_historia_759.py`): se quita la marca solo en el test."""
    from parcel_intel.domain import indicio_union_texts

    monkeypatch.setattr(indicio_union_texts, "UNION_TEXT_VALIDATION", None)


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "discrepancias_publicar" / "entrada"
CAPAS_315 = ROOT / "tests" / "fixtures" / "candidatos_publicar" / "capas"
KIT_FIXTURES = ROOT / "tests" / "fixtures" / "kit_campo" / "datos"
INE = "28043"
ERROR = f"ERROR {INE}: estado jurídico: "

Pieces = Mapping[str, Mapping[str, str | None]]
"""Propiedades del tramo de la IDEM por pieza (`None` borra la propiedad)."""

ASPERILLAS_1: dict[str, str | None] = {
    "nombre": "Vereda de las Asperillas. Tramo 1º",
    "codigo_via": "2818003,1",
    "tipo": "Vereda",
    "municipio_tramo": "28180",
}
ASPERILLAS_2: dict[str, str | None] = {
    **ASPERILLAS_1,
    "nombre": "Vereda de las Asperillas. Tramo 2º",
    "codigo_via": "2818003,2",
}
MESA: dict[str, str | None] = {
    "nombre": "Vereda de la Mesa",
    "codigo_via": "2804301",
    "tipo": "Vereda",
    "municipio_tramo": "28043",
}
SCENARIO: Pieces = {"VP-2": ASPERILLAS_1, "VP-3": MESA}
ITEM_KEYS = {"via", "estado", "texto", "actos"}
ACT_KEYS = {"tipo", "fecha", "cita", "url"}
CLASSIFIED = {
    "via": "Vereda de las Asperillas",
    "estado": "clasificada_sin_deslinde_localizado",
    "texto": "Vía clasificada; deslinde no localizado en las fuentes consultadas",
    "actos": [
        {
            "tipo": "clasificacion",
            "fecha": "1974-05-20",
            "cita": "BOE-A-1974-44786",
            "url": "https://www.boe.es/buscar/doc.php?id=BOE-A-1974-44786",
        }
    ],
}
DELIMITED = {
    "via": "Vereda de las Asperillas",
    "estado": "deslindada",
    "texto": "Vía deslindada (resolución de 3-12-2010, BOCM-20110114-14)",
    "actos": [
        CLASSIFIED["actos"][0],
        {
            "tipo": "deslinde_informacion_publica",
            "fecha": "2010-02-08",
            "cita": "BOCM-20100420-5",
            "url": "https://www.bocm.es/boletin/CM_Orden_BOCM/2010/04/20/BOCM-20100420-5.PDF",
        },
        {
            "tipo": "deslinde_aprobado",
            "fecha": "2010-12-03",
            "cita": "BOCM-20110114-14",
            "url": "https://www.bocm.es/boletin/CM_Orden_BOCM/2011/01/14/BOCM-20110114-14.PDF",
        },
    ],
}
PRECEDENT = {
    "via": "Vereda de la Mesa",
    "estado": "antecedente_sin_deslinde_aprobado",
    "texto": "acuerdo municipal de deslindar (1913); sin deslinde aprobado localizado",
    "actos": [
        {
            "tipo": "antecedente_acuerdo_municipal",
            "fecha": "1913-02",
            "cita": "BOPM de 31-05-1913, p. 3",
            "url": BOPM_URL,
        }
    ],
}
NO_DATA = {"actos": [], "estado": "sin_datos", "texto": "Sin datos de estado jurídico"}
NEW_MODULES = (
    "domain/published_legal_status.py",
    "application/build_indicio_legal_statuses.py",
    "adapters/published_layers/legal_status.py",
    "adapters/trail_layers/livestock_trail_pieces_reader.py",
    "ports/livestock_trail_pieces.py",
)


# --- Utilidades -----------------------------------------------------------------------


def _run(args: list[str]) -> int:
    parsed = main._build_parser().parse_args(args)
    code: int = parsed.func(parsed)
    return code


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _snapshot(directory: Path) -> dict[str, bytes]:
    if not directory.exists():
        return {}
    return {
        str(path.relative_to(directory)): path.read_bytes()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _files(site: Path, code: str = INE) -> tuple[Path, Path]:
    return (
        site / "discrepancias" / f"{code}.geojson",
        site / "discrepancias" / f"{code}.geojson.procedencia.json",
    )


def _capas(base: Path, pieces: Pieces, source: Path = FIXTURES) -> Path:
    """Copia de las capas con las propiedades del tramo de la IDEM cambiadas por pieza
    (`None` borra la propiedad)."""
    capas = base / "capas"
    shutil.copytree(source, capas)
    path = capas / "vias_pecuarias" / f"{INE}.geojson"
    layer = _load(path)
    for feature in layer["features"]:
        for key, value in pieces.get(feature["id"], {}).items():
            if value is None:
                feature["properties"].pop(key, None)
            else:
                feature["properties"][key] = value
    path.write_text(json.dumps(layer, ensure_ascii=False), encoding="utf-8")
    return capas


def _curated(
    base: Path,
    villarejo: dict[str, object] | None = None,
    colmenar: dict[str, object] | None = None,
) -> Path:
    curated = base / "curated"
    write_widths(curated, widths_document())
    write_statuses(curated, document() if villarejo is None else villarejo, "28180")
    write_statuses(curated, colmenar_document() if colmenar is None else colmenar, "28043")
    return curated


@pytest.fixture(scope="module")
def derived(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """`discrepancias` sobre las capas de #94 (28043), con su manifiesto de indicios."""
    out = tmp_path_factory.mktemp("h399") / "discrepancias"
    assert (
        _run(
            ["discrepancias", "--municipio", INE, "--entrada", str(FIXTURES), "--salida", str(out)]
        )
        == 0
    )
    indicio_publication_options(out / "publicable", FIXTURES)  # genera el manifiesto una vez
    return out


def _pieces_by_indicio(derived: Path) -> dict[str, tuple[str, ...]]:
    public = GeoJsonDiscrepancyReportReader(derived / "publicable").get_report(INE)
    internal = GeoJsonDiscrepancyReportReader(derived / "interno").get_report(INE)
    return {public_id: ids for _, public_id, ids in indicio_livestock_trail_ids(public, internal)}


def _publicar(
    derived: Path,
    site: Path,
    capas: Path,
    curated: Path,
    *extra: str,
    codes: tuple[str, ...] = (INE,),
) -> int:
    options = indicio_publication_options(derived / "publicable", capas, codes=())
    options[options.index("--curated-vias") + 1] = str(curated)
    args = [
        "publicar-discrepancias",
        "--entrada",
        str(derived / "publicable"),
        "--salida",
        str(site),
    ]
    for code in codes:
        args += ["--municipio", code]
    return _run([*args, *options, *extra])


def _publish_ok(
    derived: Path,
    base: Path,
    capsys: pytest.CaptureFixture[str],
    pieces: Pieces = SCENARIO,
    curated: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    capsys.readouterr()
    site = base / "site"
    code = _publicar(derived, site, _capas(base, pieces), curated or _curated(base))
    assert code == 0, capsys.readouterr().err
    layer, sidecar = _files(site)
    return _load(layer), _load(sidecar)


def _fails(
    derived: Path,
    base: Path,
    capsys: pytest.CaptureFixture[str],
    pieces: Pieces,
    curated: Path | None = None,
    capas: Path | None = None,
) -> str:
    capsys.readouterr()
    site = base / "site"
    code = _publicar(derived, site, capas or _capas(base, pieces), curated or _curated(base))
    err = capsys.readouterr().err
    assert code == 1, err
    assert _snapshot(site) == {}
    assert "No se ha escrito nada" in err
    return err


def _by_id(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {feature["id"]: feature for feature in document["features"]}


class _NoLegalStatuses:
    """Sustituye el caso de uso de #399 por uno que no aporta nada: la salida de antes."""

    def __init__(self, *args: object) -> None:
        pass

    def execute(self, *args: object) -> dict[str, object]:
        return {}


def _act(
    kind: str,
    day: tuple[int, int, int],
    identifier: str = "BOCM-20130417-22",
    scope: ActScope | None = None,
    precision: str = "dia",
) -> LegalAct:
    from datetime import date

    bulletin = identifier.split("-")[0]
    published = None if bulletin == "BOE" else date(2013, 4, 17)
    page = None
    if bulletin == "BOPM":
        published, page = date(1913, 5, 31), 3
    return LegalAct(
        kind=kind,  # type: ignore[arg-type]
        act_date=date(*day),
        date_precision=precision,  # type: ignore[arg-type]
        scope=scope or ActScope("via_completa"),
        identifier=identifier,
        bulletin=bulletin,  # type: ignore[arg-type]
        url="https://example.invalid/disposicion",
        published_on=published,
        page=page,
        section_description=None,
        provenance=Provenance("x", "https://example.invalid", date(2026, 11, 29)),
    )


# --- CA1 ------------------------------------------------------------------------------


def test_ca1_cada_indicio_sobre_vias_lleva_estado_juridico_con_lista_blanca(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA1. Dado un indicio publicable cuyo sujeto o alguna contraparte es una pieza de vías
    pecuarias (IDEM) de la capa de #36, cuando se publica, entonces su feature lleva
    `estado_juridico`: lista, sin duplicados y en orden determinista, con un elemento por vía y
    estado distintos (`via`: nombre de la IDEM sin el sufijo de tramo; `estado`: valor cerrado
    de #390; `texto`: texto público aprobado; `actos`: por acto, `tipo`, `fecha`, `cita` de la
    disposición y `url` canónica). Nada más (lista blanca), y nunca `tramo_descrito`."""
    document_, _ = _publish_ok(derived, tmp_path, capsys)
    features = _by_id(document_)
    pieces = _pieces_by_indicio(derived)
    assert len(pieces) == 4 and set(pieces) == set(features)  # oráculo de #94
    for public_id, ids in pieces.items():
        items = features[public_id]["properties"]["estado_juridico"]
        assert isinstance(items, list) and items
        assert len({json.dumps(i, sort_keys=True) for i in items}) == len(items)
        for item in items:
            assert set(item) == ITEM_KEYS
            assert item["estado"] in TRAIL_LEGAL_STATES
            for act in item["actos"]:
                assert set(act) == ACT_KEYS
        # VP-2: Asperillas tramo 1 (de Villarejo); VP-3: Vereda de la Mesa (sujeto o contraparte).
        assert items == ([CLASSIFIED] if ids == ("VP-2",) else [PRECEDENT]), public_id
    text = _files(tmp_path / "site")[0].read_text(encoding="utf-8")
    assert "tramo_descrito" not in text
    assert "raya jurisdiccional" not in text  # el `tramo_descrito` sintético de Asperillas
    assert ". Tramo 1º" not in text  # la vía, sin el sufijo de tramo


# --- CA2 ------------------------------------------------------------------------------


def test_ca2_textos_aprobados_con_fecha_y_cita_y_marca_de_validacion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CA2. Dado un estado `deslindada`, `deslinde_sin_tramo_asignado`,
    `deslinde_en_tramitacion`, `clasificada_sin_deslinde_localizado`,
    `antecedente_sin_deslinde_aprobado` o `sin_datos`, cuando se genera el texto, entonces es
    exactamente el aprobado por el fundador (incluido el de `deslinde_sin_tramo_asignado`: «Vía
    con deslinde de una parte (resolución de 3-12-2010, BOCM-20110114-14); tramo no localizado
    en las fuentes consultadas»), con fecha en formato `8-03-2013` y la disposición citada;
    varios deslindes aprobados se enumeran; nunca aparece «no existe deslinde» (test sobre todos
    los textos). Cambiar un texto sin renovar la marca de validación hace fallar un test."""
    unassigned = ActScope("sin_tramo_asignado")
    approved = _act("deslinde_aprobado", (2013, 3, 8))
    texts = {
        "deslindada": pls.public_legal_status_text("deslindada", [approved]),
        "deslinde_sin_tramo_asignado": pls.public_legal_status_text(
            "deslinde_sin_tramo_asignado",
            [_act("deslinde_aprobado", (2010, 12, 3), "BOCM-20110114-14", unassigned)],
        ),
        "deslinde_en_tramitacion": pls.public_legal_status_text(
            "deslinde_en_tramitacion", [_act("deslinde_inicio", (2010, 7, 5))]
        ),
        "clasificada_sin_deslinde_localizado": pls.public_legal_status_text(
            "clasificada_sin_deslinde_localizado",
            [_act("clasificacion", (1969, 10, 8), "BOE-A-1969-49149")],
        ),
        "antecedente_sin_deslinde_aprobado": pls.public_legal_status_text(
            "antecedente_sin_deslinde_aprobado",
            [_act("antecedente_acuerdo_municipal", (1913, 2, 1), "BOPM-19130531-p3", None, "mes")],
        ),
        "sin_datos": pls.public_legal_status_text("sin_datos", []),
    }
    assert texts == {
        "deslindada": "Vía deslindada (resolución de 8-03-2013, BOCM-20130417-22)",
        "deslinde_sin_tramo_asignado": (
            "Vía con deslinde de una parte (resolución de 3-12-2010, BOCM-20110114-14); tramo "
            "no localizado en las fuentes consultadas"
        ),
        "deslinde_en_tramitacion": "Vía con deslinde en tramitación",
        "clasificada_sin_deslinde_localizado": (
            "Vía clasificada; deslinde no localizado en las fuentes consultadas"
        ),
        "antecedente_sin_deslinde_aprobado": (
            "acuerdo municipal de deslindar (1913); sin deslinde aprobado localizado"
        ),
        "sin_datos": "Sin datos de estado jurídico",
    }
    # #794 (ADR 0139): el estado de una clasificación anulada por sentencia no tiene aún texto
    # público aprobado; publicarlo falla con un motivo fijo.
    assert set(texts) == set(TRAIL_LEGAL_STATES) - {
        "sin_clasificacion_vigente_localizada",
        "referencia_clasificacion_bocm",  # #810: su texto y su marca van aparte
    }
    assert (
        pls.public_legal_status_text("referencia_clasificacion_bocm", [])
        == pls.LEGAL_STATUS_BOCM_REFERENCE
    )
    with pytest.raises(pls.LegalStatusNotPublishableError) as annulled:
        pls.public_legal_status_text("sin_clasificacion_vigente_localizada", [])
    assert annulled.value.reason == pls.REASON_ANNULMENT_NOT_PUBLISHABLE
    # Varios deslindes aprobados se enumeran, en orden de fecha.
    second = _act("deslinde_aprobado", (2015, 11, 20), "BOCM-20151201-7")
    assert pls.public_legal_status_text("deslindada", [second, approved]) == (
        "Vía deslindada (resolución de 8-03-2013, BOCM-20130417-22; resolución de 20-11-2015, "
        "BOCM-20151201-7)"
    )
    # La cita del BOPM: fecha y página.
    bopm = _act("antecedente_acuerdo_municipal", (1913, 2, 1), "BOPM-19130531-p3", None, "mes")
    assert pls.public_citation(bopm) == "BOPM de 31-05-1913, p. 3"
    assert pls.public_act_date(bopm) == "02-1913"
    # Nunca «no existe deslinde»: ni en las plantillas ni en los textos ni en el fuente.
    source = (ROOT / "src" / "parcel_intel" / NEW_MODULES[0]).read_text(encoding="utf-8")
    for text in [*texts.values(), *pls.LEGAL_STATUS_TEXTS.values(), source]:
        assert "no existe" not in text.casefold()
    # Marca de validación: la huella de hoy es la validada, y cambiar un texto la rompe.
    validation = pls.LEGAL_STATUS_TEXT_VALIDATION
    assert validation.text_hash == pls.compute_legal_status_text_hash()
    assert_referencia_aprobacion(validation.validation_url)
    monkeypatch.setitem(pls.LEGAL_STATUS_TEXTS, "LEGAL_STATUS_NO_DATA", "Sin datos jurídicos")
    assert pls.compute_legal_status_text_hash() != validation.text_hash


# --- CA3 ------------------------------------------------------------------------------


def test_ca3_todos_los_estados_distintos_y_ninguno_cambia_la_confianza(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA3. Dado un indicio cuya vía tiene estados distintos en sus tramos o que toca varias
    vías, cuando se publica, entonces salen todos los estados distintos (uno por vía y estado),
    nunca uno solo elegido, y ninguno sube ni baja `confianza`."""
    # Por la CLI: los dos tramos de Asperillas, con estados distintos, en indicios distintos.
    both = {"VP-2": ASPERILLAS_1, "VP-3": ASPERILLAS_2}
    document_, _ = _publish_ok(derived, tmp_path / "cli", capsys, both)
    pieces = _pieces_by_indicio(derived)
    for public_id, feature in _by_id(document_).items():
        expected = [CLASSIFIED] if pieces[public_id] == ("VP-2",) else [DELIMITED]
        assert feature["properties"]["estado_juridico"] == expected
    # Sin estado jurídico (como antes de #399), la confianza es la misma.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(main, "BuildIndicioLegalStatusesUseCase", _NoLegalStatuses)
        before, _ = _publish_ok(derived, tmp_path / "antes", capsys, both)
    for public_id, feature in _by_id(before).items():
        assert "estado_juridico" not in feature["properties"]
        after = _by_id(document_)[public_id]["properties"]
        assert after["confianza"] == feature["properties"]["confianza"]

    # Un mismo indicio con los dos tramos y con otra vía: un elemento por vía y estado.
    capas = _capas(tmp_path / "uc", {"VP-1": MESA, "VP-2": ASPERILLAS_1, "VP-3": ASPERILLAS_2})
    curated = _curated(tmp_path / "uc")
    use_case = BuildIndicioLegalStatusesUseCase(
        GeoJsonLivestockTrailPiecesReader(capas / "vias_pecuarias"),
        AssociateLegalStatusesUseCase(
            CuratedLegalStatusCatalog(curated), CuratedLegalWidthCatalog(curated)
        ),
    )
    result = use_case.execute(
        INE,
        [
            ("r1", "p1", ("VP-2", "VP-3")),
            ("r2", "p2", ("VP-1", "VP-2", "VP-3")),
            ("r3", "p3", ("VP-2",)),
        ],
    )
    assert [(s.trail_name, s.state) for s in result["r1"]] == [
        ("Vereda de las Asperillas", "deslindada"),
        ("Vereda de las Asperillas", "clasificada_sin_deslinde_localizado"),
    ]
    assert [(s.trail_name, s.state) for s in result["r2"]] == [
        ("Vereda de la Mesa", "antecedente_sin_deslinde_aprobado"),
        ("Vereda de las Asperillas", "deslindada"),
        ("Vereda de las Asperillas", "clasificada_sin_deslinde_localizado"),
    ]
    assert [(s.trail_name, s.state) for s in result["r3"]] == [
        ("Vereda de las Asperillas", "clasificada_sin_deslinde_localizado")
    ]


# --- CA4 ------------------------------------------------------------------------------


def test_ca4_que_falte_el_dato_no_es_fallo(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA4. Dado un municipio sin `estado_juridico.json`, una vía sin pareja exacta en el dato
    curado, una pieza de un tramo cuyo municipio (`CD_MUNI`) está fuera del ámbito o un indicio
    cuya pareja de trazados no incluye vías pecuarias (p. ej. IGN frente a Catastro), cuando se
    publica, entonces el indicio sale sin cambios si no hay vía; con vía sin dato sale el texto
    «Sin datos de estado jurídico». Que falte el dato no es fallo. Un anejo (abrevadero,
    descansadero) no aporta elemento."""
    pieces = _pieces_by_indicio(derived)
    on_vp2 = [p for p, ids in pieces.items() if ids == ("VP-2",)]
    on_vp3 = [p for p, ids in pieces.items() if ids == ("VP-3",)]

    # Sin ningún fichero curado: todos «Sin datos».
    empty = tmp_path / "vacio" / "curated"
    empty.mkdir(parents=True)
    document_, _ = _publish_ok(derived, tmp_path / "vacio", capsys, curated=empty)
    for feature in document_["features"]:
        (item,) = feature["properties"]["estado_juridico"]
        assert item == {**NO_DATA, "via": item["via"]}

    # Sin pareja exacta (VP-3) y fuera del ámbito (VP-2, de 28132, con un DS_TIPO que la tabla
    # cerrada no recogía antes de #477, hoy `via`: no hay dato curado posible, ADR 0088 §3).
    pieces_case = {
        "VP-2": {**ASPERILLAS_1, "municipio_tramo": "28132", "tipo": "Colada-Abrevadero"},
        "VP-3": {**MESA, "nombre": "Vereda de la Mesilla"},
    }
    document_, _ = _publish_ok(derived, tmp_path / "sin_pareja", capsys, pieces_case)
    features = _by_id(document_)
    for public_id in on_vp2:
        assert features[public_id]["properties"]["estado_juridico"] == [
            {**NO_DATA, "via": "Vereda de las Asperillas"}
        ]
    for public_id in on_vp3:
        assert features[public_id]["properties"]["estado_juridico"] == [
            {**NO_DATA, "via": "Vereda de la Mesilla"}
        ]

    # Un anejo no aporta elemento: el indicio sale sin la propiedad.
    anejo = {"VP-2": ASPERILLAS_1, "VP-3": {**MESA, "tipo": "Abrevadero"}}
    document_, sidecar = _publish_ok(derived, tmp_path / "anejo", capsys, anejo)
    features = _by_id(document_)
    for public_id in on_vp3:
        assert "estado_juridico" not in features[public_id]["properties"]
    for public_id in on_vp2:
        assert features[public_id]["properties"]["estado_juridico"] == [CLASSIFIED]
    assert "estado_juridico" in sidecar

    # IGN frente a Catastro: sin vía, sin propiedad ni bloque.
    base = tmp_path / "ign_catastro"
    rep = report(
        record(
            "00000000000004a1",
            line(460000.0, 4436000.0, 200.0),
            subject_kind="ign_red_transporte",
            counterpart_kind="catastro_vt",
        )
    )
    _write_pair(base, rep)
    site = base / "site"
    options = indicio_publication_options(base / "publicable", CAPAS_315, http=generar.fake_wms)
    options[options.index("--curated-vias") + 1] = str(empty)
    capsys.readouterr()
    args = ["publicar-discrepancias", "--municipio", INE, "--entrada", str(base / "publicable")]
    assert _run([*args, "--salida", str(site), *options]) == 0, capsys.readouterr().err
    layer, sidecar_path = _files(site)
    assert "estado_juridico" not in layer.read_text(encoding="utf-8")
    assert "estado_juridico" not in sidecar_path.read_text(encoding="utf-8")


def _write_pair(base: Path, rep: Any) -> None:
    from parcel_intel.adapters.discrepancy_files import GeoJsonDiscrepancyWriter
    from parcel_intel.domain.discrepancy_policy import redact_for_publication

    write_internal_report(base / "interno", rep)
    GeoJsonDiscrepancyWriter(base / "publicable", publishable=True).write(
        redact_for_publication(rep)
    )


# --- CA5 ------------------------------------------------------------------------------


def test_ca5_nada_se_degrada_a_sin_datos(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA5. Dado un `estado_juridico.json` (o el `anchuras.json` que cita) no válido, un tramo
    con conflicto de tramo entre nombre y código (lo más parecido a una «ambigua»: #390 no
    produce `ambigua`), un `DS_TIPO` desconocido, un estado `deslinde_sin_tramo_asignado` sin
    resolución aprobada (no tiene texto aprobado), o una capa de vías pecuarias ausente, corrupta
    o que no casa con el informe, cuando se publica un municipio con indicios sobre vías,
    entonces el municipio falla entero (todo o nada, sale con 1, nada se escribe) con un mensaje
    `ERROR <ine>: estado jurídico: <motivo>` que nunca repite un valor del fichero curado ni un
    `record_id` ni un `trail_id`; nada se degrada a «sin datos»."""
    errors: list[str] = []

    def case(name: str, expected: str, **kwargs: Any) -> None:
        err = _fails(derived, tmp_path / name, capsys, kwargs.pop("pieces", SCENARIO), **kwargs)
        lines = [line_ for line_ in err.splitlines() if line_.startswith(ERROR)]
        assert len(lines) == 1, err
        assert expected in lines[0], (name, lines[0])
        errors.append(lines[0])

    # Fichero curado no válido, con un valor centinela que no debe repetirse.
    colmenar = colmenar_document()
    trails(colmenar)[0]["nombre"] = "Vereda  CENTINELA"
    base = tmp_path / "curado"
    case("curado", "estado_juridico.json", curated=_curated(base, colmenar=colmenar))
    # El `anchuras.json` que cita la clasificación de Villarejo, no válido.
    base = tmp_path / "anchuras"
    curated = _curated(base)
    (curated / "28180" / "anchuras.json").write_text("{", encoding="utf-8")
    case("anchuras", "anchuras.json", curated=curated)
    # Conflicto de tramo entre nombre y código.
    conflict = {"VP-2": {**ASPERILLAS_1, "codigo_via": "2818003,2"}, "VP-3": MESA}
    case("conflicto", pls.REASON_TRAMO_CONFLICT_PUBLIC, pieces=conflict)
    # DS_TIPO desconocido en un tramo del ámbito.
    unknown = {"VP-2": {**ASPERILLAS_1, "tipo": "Tipo-Inventado"}, "VP-3": MESA}
    # Desde #853 el lector de capas rechaza antes un `tipo` fuera de la tabla cerrada (ADR 0029):
    # el municipio sigue fallando entero, ahora con el error de capa no válida de la convergencia.
    err = _fails(derived, tmp_path / "tipo", capsys, unknown)
    assert "ERROR 28043: tabla de convergencia: capa via_pecuaria_oficial no válida" in err
    assert "Tipo-Inventado" not in err
    # Deslinde sin tramo asignado sin resolución aprobada.
    villarejo = document()
    asperillas = acts(villarejo, 2)
    asperillas[1]["alcance"] = "sin_tramo_asignado"
    del asperillas[2]
    disposiciones = villarejo["disposiciones"]
    assert isinstance(disposiciones, list)
    villarejo["disposiciones"] = [d for d in disposiciones if d["id"] != "BOCM-20110114-14"]
    base = tmp_path / "sin_resolucion"
    case(
        "sin_resolucion",
        pls.REASON_PARTIAL_WITHOUT_RESOLUTION,
        curated=_curated(base, villarejo=villarejo),
    )
    # Capa ausente (la tabla de convergencia la da por «Sin cobertura»).
    base = tmp_path / "ausente"
    capas = _capas(base, SCENARIO)
    (capas / "vias_pecuarias" / f"{INE}.geojson").unlink()
    case("ausente", "capa de vías pecuarias ausente", capas=capas)
    # Capa corrupta para esta lectura (la tabla de convergencia sí la lee).
    corrupt = {"VP-2": {**ASPERILLAS_1, "municipio_tramo": "2818"}, "VP-3": MESA}
    case("corrupta", "capa de vías pecuarias no válida", pieces=corrupt)
    # Capa que no casa con el informe: una pieza citada no está.
    base = tmp_path / "no_casa"
    capas = _capas(base, SCENARIO)
    path = capas / "vias_pecuarias" / f"{INE}.geojson"
    layer = _load(path)
    for feature in layer["features"]:
        if feature["id"] == "VP-3":
            feature["id"] = "VP-9"
    path.write_text(json.dumps(layer, ensure_ascii=False), encoding="utf-8")
    case("no_casa", "la capa de vías pecuarias no corresponde al informe", capas=capas)

    public = GeoJsonDiscrepancyReportReader(derived / "publicable").get_report(INE)
    record_ids = [r.record_id for r in public.records]
    for err in errors:
        for forbidden in ("CENTINELA", "VP-2", "VP-3", "VP-9", "2818003", "2804301", *record_ids):
            assert forbidden not in err, (forbidden, err)


# --- CA6 ------------------------------------------------------------------------------


def test_ca6_procedencia_por_disposicion_y_lo_demas_igual_byte_a_byte(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. Dado un indicio publicado, cuando se revisa el `.geojson` y el `.procedencia.json`,
    entonces el estado jurídico lleva su procedencia (por disposición citada: boletín, cita, URL
    canónica, fecha de descarga y licencia literal) en un bloque `estado_juridico` del
    `.procedencia.json`, con la marca de validación de los textos y el aviso de uso; no hay
    `CD_VP` ni `trail_id` ni titularidad en ninguno de los dos; y `confianza`, `evidencia`,
    `texto` y `convergencia` salen byte a byte iguales que antes."""
    after, sidecar = _publish_ok(derived, tmp_path / "despues", capsys)
    validation = pls.LEGAL_STATUS_TEXT_VALIDATION
    block = sidecar["estado_juridico"]
    assert set(block) == {"textos", "uso", "disposiciones"}
    assert block["textos"] == {
        "validado_por_fundador": validation.validated_by_founder.isoformat(),
        "url": validation.validation_url,
        "huella": pls.compute_legal_status_text_hash(),
    }
    assert block["uso"] == pls.LEGAL_STATUS_USE_NOTICE
    assert block["disposiciones"] == [
        {
            "boletin": "BOE",
            "cita": "BOE-A-1974-44786",
            "origen": "BOE",
            "url": "https://www.boe.es/buscar/doc.php?id=BOE-A-1974-44786",
            "fecha_descarga": "2026-11-27",
            "licencia": BOE_REUSE_LICENSE,
        },
        {
            "boletin": "BOPM",
            "cita": "BOPM de 31-05-1913, p. 3",
            "origen": "BOPM (Biblioteca Digital de Madrid)",
            "url": BOPM_URL,
            "fecha_descarga": "2026-11-29",
            "licencia": BOPM_LICENSE,
        },
    ]
    # La licencia literal del BOCM viaja con su disposición (Asperillas tramo 2).
    _, sidecar_2 = _publish_ok(
        derived, tmp_path / "bocm", capsys, {"VP-2": ASPERILLAS_1, "VP-3": ASPERILLAS_2}
    )
    licenses = {d["cita"]: d["licencia"] for d in sidecar_2["estado_juridico"]["disposiciones"]}
    assert licenses["BOCM-20110114-14"] == BOCM_LICENSE
    # Ni CD_VP, ni trail_id, ni titularidad.
    for path in _files(tmp_path / "despues/site"):
        text = path.read_text(encoding="utf-8")
        for forbidden in ("2818003", "2804301", "VP-2", "VP-3", "codigo_via", "municipio_tramo"):
            assert forbidden not in text, (path.name, forbidden)
        assert not any(term in text.casefold() for term in OWNERSHIP_TERMS)
        assert banned_words_in(text) == ()
    # Lo demás, igual que antes de #399.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(main, "BuildIndicioLegalStatusesUseCase", _NoLegalStatuses)
        before, sidecar_before = _publish_ok(derived, tmp_path / "antes", capsys)
    for public_id, feature in _by_id(before).items():
        properties = dict(_by_id(after)[public_id]["properties"])
        del properties["estado_juridico"]
        assert properties == feature["properties"]
        for key in ("confianza", "evidencia", "texto", "convergencia"):
            assert json.dumps(properties[key]) == json.dumps(feature["properties"][key])
    rest = {k: v for k, v in sidecar.items() if k != "estado_juridico"}
    assert rest == sidecar_before
    assert {k: v for k, v in after.items() if k != "features"} == {
        k: v for k, v in before.items() if k != "features"
    }


# --- CA7 ------------------------------------------------------------------------------


def test_ca7_sin_indicios_sobre_vias_no_cambia_nada_ni_lee_nada(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA7. Dado un municipio sin indicios en vías pecuarias, cuando se vuelve a publicar,
    entonces su fichero y su `.procedencia.json` son idénticos a los actuales (la propiedad y el
    bloque solo aparecen donde hay vía; sin leer la capa de piezas ni el dato curado) y la
    publicación es reproducible byte a byte."""
    base = tmp_path / "ign"
    rep = report(
        record(
            "00000000000005a1",
            line(460000.0, 4436000.0, 200.0),
            subject_kind="ign_red_transporte",
            counterpart_kind="catastro_vt",
        )
    )
    _write_pair(base, rep)
    # Sin capa de vías pecuarias y con un dato curado roto: si se leyeran, fallaría.
    capas = tmp_path / "capas"
    shutil.copytree(CAPAS_315, capas)
    shutil.rmtree(capas / "vias_pecuarias")
    broken = tmp_path / "curated_roto"
    for code in ("28043", "28180"):
        (broken / code).mkdir(parents=True)
        (broken / code / "estado_juridico.json").write_text("{", encoding="utf-8")
    options = indicio_publication_options(base / "publicable", capas, http=generar.fake_wms)
    options[options.index("--curated-vias") + 1] = str(broken)
    args = ["publicar-discrepancias", "--municipio", INE, "--entrada", str(base / "publicable")]

    def publish(site: Path) -> dict[str, bytes]:
        capsys.readouterr()
        assert _run([*args, "--salida", str(site), *options]) == 0, capsys.readouterr().err
        return _snapshot(site)

    first = publish(tmp_path / "s1")
    second = publish(tmp_path / "s2")
    assert first == second
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(main, "BuildIndicioLegalStatusesUseCase", _NoLegalStatuses)
        before = publish(tmp_path / "antes")
    assert first == before  # idéntico a como se publicaba antes de #399
    for name, content in first.items():
        assert b"estado_juridico" not in content, name


# --- CA8 ------------------------------------------------------------------------------


def test_ca8_el_kit_admite_y_no_exporta_y_vocabulario(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA8. Dado el contrato de la capa, cuando se ejecutan las puertas existentes, entonces
    `publicar-kit-campo` y `publicar-kit-campo-qfield` **admiten** `estado_juridico` en
    `discrepancias` (está en `ALLOWED_PROPERTIES`, como `convergencia`) y **no lo exportan**; y
    los tests de vocabulario no encuentran palabras vetadas ni de titularidad en los textos ni en
    el código nuevo."""
    assert "estado_juridico" in ALLOWED_PROPERTIES["discrepancias"]
    _publish_ok(derived, tmp_path / "pub", capsys)
    entrada = tmp_path / "entrada"
    shutil.copytree(KIT_FIXTURES, entrada)
    for path in _files(tmp_path / "pub" / "site"):
        shutil.copy(path, entrada / "discrepancias" / path.name)
    capsys.readouterr()
    salida = tmp_path / "salida"
    common = ["--municipio", INE, "--entrada", str(entrada), "--salida", str(salida)]
    assert _run(["publicar-kit-campo", *common]) == 0, capsys.readouterr().err
    assert _run(["publicar-kit-campo-qfield", *common]) == 0, capsys.readouterr().err
    written = [p for p in (salida / "kit").rglob("*") if p.is_file() and p.suffix != ".zip"]
    assert any(p.suffix == ".gpx" for p in written)
    assert any(p.suffix == ".gpkg" for p in written)
    markers = ["estado_juridico", "Vía clasificada", "acuerdo municipal de deslindar", "BOPM de"]
    for file in written:
        content = file.read_bytes()
        for marker in markers:
            assert marker.encode("utf-8") not in content, (file.name, marker)

    # Vocabulario: textos públicos y código nuevo (docstrings y comentarios incluidos).
    for text in pls.LEGAL_STATUS_TEXTS.values():
        assert banned_words_in(text) == ()
        assert not any(term in text.casefold() for term in OWNERSHIP_TERMS)
    assert banned_words_in(pls.LEGAL_STATUS_USE_NOTICE) == ()
    for relative in NEW_MODULES:
        source = (ROOT / "src" / "parcel_intel" / relative).read_text(encoding="utf-8")
        ast.parse(source)
        assert banned_words_in(source) == (), relative
        folded = source.casefold()
        assert not any(term in folded for term in OWNERSHIP_TERMS), relative
        assert "no existe" not in folded, relative


# --- CA9 ------------------------------------------------------------------------------

REAL_DATA = ROOT / "data"
VILLAREJO = "28180"
VILLAREJO_IDS = (
    "2b1d7fac5fbe2613",
    "ab4e6a74c502dcef",
    "ab87671ce63c5122",
    "ad5d7ba34f35503d",
    "025f4cf581938057",
)


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca9_villarejo_real_lleva_el_estado_de_su_via(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA9 [integración]. Dados los 5 indicios publicados de Villarejo (`2b1d7fac5fbe2613`,
    `ab4e6a74c502dcef`, `ab87671ce63c5122`, `ad5d7ba34f35503d`, `025f4cf581938057`), cuando se
    regenera en local la capa (`vias-pecuarias-municipios --sin-red`), `discrepancias` y
    `site/datos/discrepancias/28180.geojson`, entonces cada uno lleva el estado de su vía según
    el dato curado de #390; el resultado se anota en la PR. Si alguno sale `sin_datos` o falla
    por nombre o tramo, se informa tal cual y no se «arregla» el dato aquí. Hasta que se pase en
    local, el test se salta con `pendiente-local`.

    (Lee la caché cruda `data/raw` y las capas derivadas de `data/derived` del equipo del
    fundador; escribe solo en `tmp_path`. Imprime el estado de cada indicio para la PR.)"""
    raw = REAL_DATA / "raw"
    derived = REAL_DATA / "derived"
    needed = [
        derived / layer / f"{VILLAREJO}.geojson" for layer in ("camino_actual", "camino_asfaltado")
    ]
    if not raw.is_dir() or not all(path.is_file() for path in needed):
        pytest.skip(
            "pendiente-local: falta data/raw o data/derived/{camino_actual,camino_asfaltado}"
        )
    capas = tmp_path / "derived"
    for layer in ("camino_actual", "camino_asfaltado", "catastro_caminos"):
        if (derived / layer).is_dir():
            shutil.copytree(derived / layer, capas / layer)
    vias = ["vias-pecuarias-municipios", "--sin-red", "--cache", str(raw)]
    assert _run([*vias, "--salida", str(capas / "vias_pecuarias")]) == 0
    out = tmp_path / "discrepancias"
    assert (
        _run(
            [
                "discrepancias",
                "--municipio",
                VILLAREJO,
                "--entrada",
                str(capas),
                "--salida",
                str(out),
            ]
        )
        == 0
    )
    comparison = tmp_path / "comparacion_indicios"
    assert (
        _run(
            [
                "imagenes-comparacion-indicios",
                "--municipio",
                VILLAREJO,
                "--entrada",
                str(out / "interno"),
                "--salida",
                str(comparison),
                "--cache",
                str(raw),
                "--sin-red",
            ]
        )
        == 0
    )
    site = tmp_path / "site"
    capsys.readouterr()
    code = _run(
        [
            "publicar-discrepancias",
            "--municipio",
            VILLAREJO,
            "--entrada",
            str(out / "publicable"),
            "--interno",
            str(out / "interno"),
            "--comparacion",
            str(comparison),
            "--capas",
            str(capas),
            "--curated-vias",
            str(ROOT / "curated" / "vias_pecuarias"),
            "--salida",
            str(site),
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    features = _by_id(_load(_files(site, VILLAREJO)[0]))
    with capsys.disabled():
        for public_id in VILLAREJO_IDS:
            feature = features.get(public_id)
            if feature is None:
                print(f"{public_id}: no publicado")
                continue
            items = feature["properties"].get("estado_juridico", [])
            summary = "; ".join(f"{i['via']}: {i['estado']} «{i['texto']}»" for i in items)
            print(f"{public_id} {feature['properties']['tipo']}: {summary or 'sin vía'}")
    assert set(VILLAREJO_IDS) <= set(features)
    for public_id in VILLAREJO_IDS:
        assert features[public_id]["properties"].get("estado_juridico"), public_id


# --- CA10 -----------------------------------------------------------------------------


def test_ca10_capa_anterior_a_399_falla_con_la_pista(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA10. Dada una capa derivada de vías pecuarias anterior a esta historia (sin
    `municipio_tramo` o sin `codigo_via` en alguna pieza citada), cuando se publica un municipio
    con indicios sobre vías, entonces falla con `estado jurídico: la capa de vías pecuarias es
    anterior a #399; regenera con vias-pecuarias-municipios --sin-red` y no escribe nada.
    Regenerarla no cambia los `id` de las piezas ni el resultado de `discrepancias`."""
    message = (
        f"{ERROR}la capa de vías pecuarias es anterior a #399; regenera con "
        "vias-pecuarias-municipios --sin-red"
    )
    for name, pieces in (
        ("sin_municipio", {"VP-2": {**ASPERILLAS_1, "municipio_tramo": None}, "VP-3": MESA}),
        ("sin_codigo", {"VP-2": ASPERILLAS_1, "VP-3": {**MESA, "codigo_via": None}}),
    ):
        err = _fails(derived, tmp_path / name, capsys, pieces)
        assert message in err.splitlines(), err

    # Con y sin las propiedades nuevas, `discrepancias` da los mismos ficheros.
    old = _capas(
        tmp_path / "antigua",
        {f"VP-{k}": {"municipio_tramo": None, "codigo_via": None} for k in (1, 2, 3)},
    )
    out_old = tmp_path / "d_antigua"
    out_new = tmp_path / "d_nueva"
    for capas, out in ((old, out_old), (FIXTURES, out_new)):
        args = ["discrepancias", "--municipio", INE, "--entrada", str(capas), "--salida", str(out)]
        assert _run(args) == 0
    assert _snapshot(out_old) == _snapshot(out_new)


def test_ca10_el_escritor_de_83_anade_municipio_tramo_sin_cambiar_ids() -> None:
    """CA10 (escritor). La capa que escribe `vias-pecuarias-municipios` lleva `municipio_tramo`
    (el `CD_MUNI` del tramo) en cada pieza y sus `id` son los de siempre."""
    import tempfile

    from tests.fixtures.published_layers import write_real_derived_layers

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        write_real_derived_layers(base / "derived", base / "raw")
        layer = _load(base / "derived" / "vias_pecuarias" / "28180.geojson")
    ids = [feature["id"] for feature in layer["features"]]
    published = _load(ROOT / "site" / "datos" / "vias_pecuarias" / "28180.geojson")
    assert ids == [feature["id"] for feature in published["features"]]
    for feature in layer["features"]:
        properties = feature["properties"]
        assert properties["municipio_tramo"] == properties["codigo_via"][:5]


# --- CA11 -----------------------------------------------------------------------------


def test_ca11_cada_pieza_con_el_fichero_del_municipio_de_su_tramo(
    derived: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA11. Dada una pieza de un tramo cuyo `CD_MUNI` es otro municipio del ámbito, cuando se
    publica, entonces su estado sale del `estado_juridico.json` de **ese** municipio (no del que
    se publica); si ese fichero no es válido, falla el municipio que se publica con el motivo y
    la ruta del fichero ajeno."""
    pieces = _pieces_by_indicio(derived)
    on_vp3 = [p for p, ids in pieces.items() if ids == ("VP-3",)]
    # VP-2 es de Villarejo y se publica Colmenar: sale el estado de 28180 (CA1). Y una vía con
    # el nombre de una de Colmenar en un tramo de Villarejo no toma el dato de Colmenar.
    homonym = {"VP-2": ASPERILLAS_1, "VP-3": {**MESA, "municipio_tramo": "28180"}}
    document_, _ = _publish_ok(derived, tmp_path / "homonima", capsys, homonym)
    for public_id in on_vp3:
        assert _by_id(document_)[public_id]["properties"]["estado_juridico"] == [
            {**NO_DATA, "via": "Vereda de la Mesa"}
        ]
    # Al revés: con la Vereda de la Mesa también en Villarejo, con otro estado.
    villarejo = document()
    mesa = copy.deepcopy(trails(villarejo)[0])
    mesa["nombre"] = "Vereda de la Mesa"
    trails(villarejo).append(mesa)
    base = tmp_path / "homonima_curada"
    document_, _ = _publish_ok(
        derived, base, capsys, homonym, curated=_curated(base, villarejo=villarejo)
    )
    for public_id in on_vp3:
        (item,) = _by_id(document_)[public_id]["properties"]["estado_juridico"]
        assert (item["via"], item["estado"]) == ("Vereda de la Mesa", "deslindada")

    # El fichero ajeno no válido hace fallar el municipio que se publica, con su ruta.
    base = tmp_path / "ajeno_roto"
    curated = _curated(base)
    (curated / "28180" / "estado_juridico.json").write_text("{", encoding="utf-8")
    err = _fails(derived, base, capsys, SCENARIO, curated=curated)
    (line_,) = [line_ for line_ in err.splitlines() if line_.startswith(ERROR)]
    assert "dato curado de 28180" in line_
    assert str(curated / "28180" / "estado_juridico.json") in line_
