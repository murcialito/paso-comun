"""Historia #794: anchura vigente en Villarejo de Salvanés tras la orden de 1978 que ejecuta
una sentencia del Supremo (ADR 0139). Un test por criterio de aceptación.

Los rechazos se prueban sobre copias sintéticas de `anchuras.json` y `estado_juridico.json`
(`tests/legal_width_support.py`, `tests/legal_status_support.py`); lo real se lee de
`curated/vias_pecuarias/28180/`. En la IDEM (fixtures reales) la vía anulada no tiene tramo
propio en 28180: sale huérfana, en `main` y en la rama; los casos «casada» usan un tramo
sintético de la IDEM con su nombre.
"""

import ast
import json
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.adapters.curated_legal_status import CuratedLegalStatusCatalog
from parcel_intel.adapters.curated_legal_widths import CuratedLegalWidthCatalog
from parcel_intel.cli import main as cli
from parcel_intel.domain.inventory_official_width import build_official_width
from parcel_intel.domain.legal_status import (
    InvalidLegalStatusError,
    TrailLegalStatus,
    describe_legal_status,
    legal_state,
    resolve_legal_statuses,
)
from parcel_intel.domain.legal_width import (
    LegalWidthCatalog,
    associate_legal_widths,
    boe_record_url,
    describe_legal_width,
)
from parcel_intel.domain.published_legal_status import (
    REASON_ANNULMENT_NOT_PUBLISHABLE,
    LegalStatusNotPublishableError,
    public_legal_status_text,
)
from parcel_intel.domain.published_legal_width import (
    REASON_ANNULLED_NOT_PUBLISHABLE,
    PublishedLegalWidthError,
    PublishedWidthValue,
)
from parcel_intel.ports.errors import LegalWidthCatalogFileError
from tests.fixtures.inventario.sintetico import coincidencia, elemento, normativa_real
from tests.legal_status_support import document as statuses_document
from tests.legal_status_support import trails as status_trails
from tests.legal_status_support import write_statuses
from tests.legal_width_support import (
    CURATED,
    document,
    idem_trail,
    orders,
    real_layers,
    trails,
    write_catalog,
)

pytestmark = pytest.mark.acceptance

REPO = Path(__file__).resolve().parents[2]
ANNULLING = "BOE-A-1978-27728"
ANNULLED = "BOE-A-1974-44786"
ANNULLED_NAME = "Colada Toledana"
ANNULLED_TEXT = (
    "clasificación anulada por sentencia (orden BOE-A-1978-27728); la orden BOE-A-1974-44786 "
    "que la clasificaba no rige para esta vía; sin anchura vigente"
)
OTHER_LINES = {
    ("Vereda del Cañuelo", None): (
        "20,89 m según la orden BOE-A-1969-49149; la orden dice que la anchura quedará "
        "definitivamente fijada al practicarse el deslinde"
    ),
    ("Vereda de San José", None): (
        "20,89 m según la orden BOE-A-1969-49149; la orden dice que la anchura quedará "
        "definitivamente fijada al practicarse el deslinde"
    ),
    ("Vereda de las Esperillas", None): (
        "20,89 m según la orden BOE-A-1969-49149; la orden dice que la anchura quedará "
        "definitivamente fijada al practicarse el deslinde"
    ),
    ("Vereda de las Asperillas", 1): "33,43 m según la orden BOE-A-1974-44786",
    ("Vereda de las Asperillas", 2): "la orden BOE-A-1974-44786 no da anchura",
}
"""Las líneas de `anchuras-legales` de las demás vías de 28180 en `main` (antes de #794)."""


def _annulment_order() -> dict[str, object]:
    base = dict(orders(document())[1])
    base.update(
        {
            "id": ANNULLING,
            "tipo": "cumplimiento_de_sentencia",
            "fecha_orden": "1978-09-15",
            "url_ficha": boe_record_url(ANNULLING),
            "url_pdf": "https://www.boe.es/boe/dias/1978/11/07/pdfs/A25501-25501.pdf",
            "fecha_descarga": "2026-12-12",
            "frase_deslinde": False,
            "anula": ANNULLED,
        }
    )
    return base


def _annulled_doc() -> dict[str, object]:
    """`anchuras.json` sintético con la orden de 1978 y la vía anulada (vía 3)."""
    doc = document()
    orders(doc).append(_annulment_order())
    trails(doc)[2]["anchuras"] = [
        {"tramo": 1, "estado": "clasificacion_anulada", "anulada_por": ANNULLING}
    ]
    return doc


def _reject(tmp_path: Path, doc: dict[str, object]) -> str:
    write_catalog(tmp_path, doc)
    with pytest.raises(LegalWidthCatalogFileError) as error:
        CuratedLegalWidthCatalog(tmp_path).get_catalog("28180")
    return str(error.value)


def _real_widths() -> LegalWidthCatalog:
    catalog = CuratedLegalWidthCatalog(CURATED).get_catalog("28180")
    assert catalog is not None
    return catalog


def test_ca1_orden_de_cumplimiento_de_sentencia_y_rechazos(tmp_path: Path) -> None:
    """CA1. Dado el catálogo curado de anchuras de 28180 cuando se transcribe la orden de 1978
    (id, fecha, URL, licencia y atribución literales, `frase_deslinde: false`,
    `anula: "BOE-A-1974-44786"`, sin nombres de partes) entonces el validador la acepta como
    orden de un tipo cerrado nuevo (`cumplimiento_de_sentencia`) y rechaza, con motivo que
    nombra el campo y la posición y no repite el valor: una sin `anula`; `anula` en una orden
    de otro tipo; `anula` a una orden no declarada, a sí misma o a una de fecha igual o
    posterior; una de cumplimiento de sentencia citada como `orden` de una vía; una que
    ninguna anchura cita en `anulada_por`."""
    catalog = _real_widths()
    [order] = [o for o in catalog.orders if o.identifier == ANNULLING]
    assert order.kind == "cumplimiento_de_sentencia"
    assert order.annuls == ANNULLED
    assert order.order_date == date(1978, 9, 15)
    assert order.record_url == boe_record_url(ANNULLING)
    assert order.pdf_url == "https://www.boe.es/boe/dias/1978/11/07/pdfs/A25501-25501.pdf"
    assert order.survey_clause is False
    raw = json.loads((CURATED / "28180" / "anchuras.json").read_text(encoding="utf-8"))
    [entry] = [o for o in raw["ordenes"] if o["id"] == ANNULLING]
    assert set(entry) == {
        "id",
        "tipo",
        "fecha_orden",
        "url_ficha",
        "url_pdf",
        "fecha_descarga",
        "licencia",
        "atribucion",
        "frase_deslinde",
        "anula",
    }

    foreign = "BOE-A-1999-424242"

    def missing(doc: dict[str, object]) -> None:
        del orders(doc)[2]["anula"]

    def other_kind(doc: dict[str, object]) -> None:
        orders(doc)[1]["anula"] = foreign

    def undeclared(doc: dict[str, object]) -> None:
        orders(doc)[2]["anula"] = foreign

    def itself(doc: dict[str, object]) -> None:
        orders(doc)[2]["anula"] = ANNULLING

    def not_earlier(doc: dict[str, object]) -> None:
        orders(doc)[2]["fecha_orden"] = "1974-05-20"

    def as_trail_order(doc: dict[str, object]) -> None:
        trails(doc)[2]["orden"] = ANNULLING

    def uncited(doc: dict[str, object]) -> None:
        trails(doc)[2]["anchuras"] = [
            {"tramo": 1, "estado": "variable_con_minimo", "minimo_metros": 6}
        ]

    cases = [
        (missing, "orden 3: falta anula"),
        (other_kind, "orden 2: anula solo vale en cumplimiento_de_sentencia"),
        (undeclared, "orden 3: anula no está declarada en ordenes"),
        (itself, "orden 3: anula no puede ser la propia orden"),
        (not_earlier, "orden 3: anula una orden de fecha igual o posterior"),
        (as_trail_order, "vía 3: orden no es de clasificación ni de modificación"),
        (uncited, "orden 3: ninguna vía la cita"),
    ]
    for mutate, expected in cases:
        doc = _annulled_doc()
        mutate(doc)
        message = _reject(tmp_path, doc)
        assert expected in message, (expected, message)
        assert foreign not in message
        assert ANNULLING not in message


def test_ca2_estado_clasificacion_anulada_y_rechazos(tmp_path: Path) -> None:
    """CA2. Dado el formato de anchuras cuando una vía queda con su única clasificación
    anulada entonces sus tramos llevan el estado cerrado `clasificacion_anulada` con
    `anulada_por` (sin `metros` ni `minimo_metros`), la vía conserva su `orden` (la que la
    creó) y la de 33,43 m y las tres de 20,89 m salen idénticas a antes. Se rechaza:
    `clasificacion_anulada` sin `anulada_por` o con cifra; `anulada_por` en otro estado;
    `anulada_por` a una orden que no es de cumplimiento de sentencia o cuyo `anula` no es la
    `orden` de la vía; una vía con unos tramos anulados y otros no."""
    catalog = _real_widths()
    by_name = {trail.name: trail for trail in catalog.trails}
    annulled = by_name[ANNULLED_NAME]
    assert annulled.order.identifier == ANNULLED
    [width] = annulled.widths
    assert width.status == "clasificacion_anulada"
    assert width.metres is None and width.minimum_m is None
    assert width.annulled_by is not None and width.annulled_by.identifier == ANNULLING
    for (name, section), line in OTHER_LINES.items():
        trail = by_name[name]
        found = trail.widths[(section or 1) - 1]
        assert describe_legal_width(found, trail.order) == line

    def without_ref(doc: dict[str, object]) -> None:
        trails(doc)[2]["anchuras"] = [{"tramo": 1, "estado": "clasificacion_anulada"}]

    def with_figure(doc: dict[str, object]) -> None:
        trails(doc)[2]["anchuras"][0]["minimo_metros"] = 6  # type: ignore[index]

    def ref_elsewhere(doc: dict[str, object]) -> None:
        trails(doc)[0]["anchuras"][0]["anulada_por"] = ANNULLING  # type: ignore[index]

    def ref_not_judgment(doc: dict[str, object]) -> None:
        trails(doc)[2]["anchuras"][0]["anulada_por"] = ANNULLED  # type: ignore[index]

    def ref_other_order(doc: dict[str, object]) -> None:
        trails(doc)[2]["orden"] = "BOE-A-1969-49149"

    def mixed(doc: dict[str, object]) -> None:
        trails(doc)[1]["anchuras"][1] = {  # type: ignore[index]
            "tramo": 2,
            "estado": "clasificacion_anulada",
            "anulada_por": ANNULLING,
        }

    cases = [
        (without_ref, "vía 3, anchura 1: falta anulada_por"),
        (with_figure, "vía 3, anchura 1: clasificacion_anulada no lleva cifra"),
        (ref_elsewhere, "vía 1, anchura 1: anulada_por solo vale en clasificacion_anulada"),
        (
            ref_not_judgment,
            "vía 3, anchura 1: anulada_por no es una orden de cumplimiento de sentencia",
        ),
        (ref_other_order, "vía 3: anulada_por no anula la orden de la vía"),
        (mixed, "vía 2: o todos los tramos de una vía están anulados o ninguno"),
    ]
    for mutate, expected in cases:
        doc = _annulled_doc()
        mutate(doc)
        message = _reject(tmp_path, doc)
        assert expected in message, (expected, message)


def test_ca3_anchuras_legales_casada_con_texto_interno_sin_cifra(tmp_path: Path) -> None:
    """CA3. Dado `anchuras-legales` sobre 28180 cuando se ejecuta entonces esa vía sale
    `casada` con el texto interno «clasificación anulada por sentencia (orden
    BOE-A-1978-27728); la orden BOE-A-1974-44786 que la clasificaba no rige para esta vía; sin
    anchura vigente», sin cifra, y no sale `variable_con_minimo`. Las demás vías dan la misma
    línea que en `main`."""
    catalog = _real_widths()
    idem = [
        idem_trail("2818001", "Vereda del Cañuelo"),
        idem_trail("2818002", "Vereda de San José"),
        idem_trail("2818003,1", "Vereda de las Asperillas.(Tramo 1)"),
        idem_trail("2818003,2", "Vereda de las Asperillas.(Tramo 2)"),
        idem_trail("2818009", ANNULLED_NAME, "Colada"),  # tramo sintético
    ]
    matches, _ = associate_legal_widths("28180", idem, catalog)
    by_code = {m.trail_code: m for m in matches}
    toledana = by_code["2818009"]
    assert toledana.outcome == "casada"
    assert toledana.width is not None and toledana.order is not None
    assert toledana.width.status == "clasificacion_anulada"
    text = describe_legal_width(toledana.width, toledana.order)
    assert text == ANNULLED_TEXT
    assert not any(c.isdigit() for c in text.replace(ANNULLING, "").replace(ANNULLED, ""))
    expected = {
        "2818001": OTHER_LINES[("Vereda del Cañuelo", None)],
        "2818002": OTHER_LINES[("Vereda de San José", None)],
        "2818003,1": OTHER_LINES[("Vereda de las Asperillas", 1)],
        "2818003,2": OTHER_LINES[("Vereda de las Asperillas", 2)],
    }
    for code, line in expected.items():
        match = by_code[code]
        assert match.outcome == "casada"
        assert match.width is not None and match.order is not None
        assert describe_legal_width(match.width, match.order) == line
    assert all(
        m.width is None or m.width.status != "variable_con_minimo" for m in matches
    )


def _statuses_doc() -> dict[str, object]:
    doc = statuses_document()
    status_trails(doc).append(
        {
            "nombre": ANNULLED_NAME,
            "numero_tramos": 1,
            "actos": [
                {"tipo": "clasificacion", "disposicion": ANNULLED, "alcance": "via_completa"},
                {
                    "tipo": "clasificacion_anulada_sentencia",
                    "disposicion": ANNULLING,
                    "alcance": "via_completa",
                },
            ],
        }
    )
    return doc


def _resolve(root: Path, doc: dict[str, object]) -> tuple[TrailLegalStatus, ...]:
    write_catalog(root, _annulled_doc())
    write_statuses(root, doc)
    catalog = CuratedLegalStatusCatalog(root).get_catalog("28180")
    assert catalog is not None
    return resolve_legal_statuses(catalog, CuratedLegalWidthCatalog(root).get_catalog("28180"))


def test_ca4_acto_de_anulacion_y_estado_sin_clasificacion_vigente(tmp_path: Path) -> None:
    """CA4. Dado el estado jurídico (ADR 0082) cuando se registra el acto entonces existe un
    acto cerrado nuevo `clasificacion_anulada_sentencia` que cita la orden de 1978 de
    `anchuras.json` (fecha y URL tomadas de ella, sin `fecha` en el fichero) y el estado de
    esa vía es `sin_clasificacion_vigente_localizada`, con texto interno que dice «no
    localizada», nunca una ausencia afirmada. Se rechaza un acto de anulación sin una
    clasificación de la misma vía que cite la orden anulada y alcance todos sus tramos, o que
    cite una orden que no es de cumplimiento de sentencia. Con un fichero sintético, un
    `deslinde_aprobado` posterior sigue dando `deslindada` y una clasificación no anulada de
    la misma unidad da `clasificada_sin_deslinde_localizado`."""
    real = CuratedLegalStatusCatalog(CURATED).get_catalog("28180")
    assert real is not None
    resolved = resolve_legal_statuses(real, _real_widths())
    [toledana] = [s for s in resolved if s.name == ANNULLED_NAME]
    [annulment] = [a for a in toledana.acts if a.kind == "clasificacion_anulada_sentencia"]
    assert annulment.act_date == date(1978, 9, 15)
    assert annulment.url == boe_record_url(ANNULLING)
    assert annulment.annuls == ANNULLED
    raw = json.loads((CURATED / "28180" / "estado_juridico.json").read_text(encoding="utf-8"))
    [entry] = [v for v in raw["vias"] if v["nombre"] == ANNULLED_NAME]
    assert all("fecha" not in act for act in entry["actos"])
    state = legal_state(toledana, None)
    assert state == "sin_clasificacion_vigente_localizada"
    text = describe_legal_status(state, toledana.acts)
    assert "no localizada" in text or "sin clasificación vigente localizada" in text
    assert "no exist" not in text.casefold()
    assert ANNULLING in text and ANNULLED in text

    # Rechazos.
    without_classification = _statuses_doc()
    del status_trails(without_classification)[-1]["actos"][0]  # type: ignore[attr-defined]
    partial = _statuses_doc()
    status_trails(partial)[-1]["numero_tramos"] = 2
    status_trails(partial)[-1]["actos"][0]["alcance"] = [1]  # type: ignore[index]
    not_judgment = _statuses_doc()
    status_trails(not_judgment)[-1]["actos"][1]["disposicion"] = ANNULLED  # type: ignore[index]
    for doc, expected in [
        (without_classification, "la anulación no tiene en la misma vía una clasificación"),
        (partial, "la anulación no tiene en la misma vía una clasificación"),
        (not_judgment, "no es de cumplimiento de sentencia"),
    ]:
        with pytest.raises(InvalidLegalStatusError) as error:
            _resolve(tmp_path, doc)
        assert expected in str(error.value)
        assert "vía 4, acto" in str(error.value)
        assert ANNULLING not in str(error.value) and ANNULLED not in str(error.value)

    # Prioridades con ficheros sintéticos.
    surveyed = _statuses_doc()
    status_trails(surveyed)[-1]["actos"].append(  # type: ignore[attr-defined]
        {
            "tipo": "deslinde_aprobado",
            "disposicion": "BOCM-20130417-22",
            "fecha": "2013-03-08",
            "alcance": "via_completa",
        }
    )
    [*_, unit] = _resolve(tmp_path, surveyed)
    assert legal_state(unit, None) == "deslindada"
    reclassified = _statuses_doc()
    status_trails(reclassified)[-1]["actos"].append(  # type: ignore[attr-defined]
        {"tipo": "clasificacion", "disposicion": "BOE-A-1969-49149", "alcance": "via_completa"}
    )
    [*_, unit] = _resolve(tmp_path, reclassified)
    assert legal_state(unit, None) == "clasificada_sin_deslinde_localizado"


def test_ca5_publicacion_sin_cifra_anulada_y_demas_vias_iguales() -> None:
    """CA5. Dado `vias.json` y las fichas de indicio cuando se publican entonces esa vía se
    sigue publicando con `anchura_legal.resultado = "clasificacion_anulada"`, el texto
    aprobado de anchura y el de estado jurídico (los dos dicen «sin clasificación vigente
    localizada» y citan BOE-A-1974-44786 y BOE-A-1978-27728), y su valor lleva `orden` y
    `anulada_por`. Sin la marca de los textos nuevos (`None`) la publicación de 28180 falla
    con un motivo fijo y la de un municipio sin anulación no la pide. Un test comprueba que
    ni el texto ni el valor publicado llevan la cifra de 6 m ni `minimo_m` distinto de nulo,
    y que las demás vías de `vias.json` salen byte a byte como antes (lección de #523/#404:
    fijar la fecha de descarga de la cadena de fixtures).

    Pendiente de decisión del fundador (comentario en #794): la vía no tiene tramo en la
    IDEM de 28180, así que no está en `vias.json` ni en `main` ni en la rama. Mientras no
    haya texto aprobado, la publicación de una anchura o un estado anulados falla con un
    motivo fijo y nunca sale la cifra anulada."""
    catalog = _real_widths()
    [toledana] = [t for t in catalog.trails if t.name == ANNULLED_NAME]
    with pytest.raises(PublishedLegalWidthError) as error:
        PublishedWidthValue.from_width(toledana.widths[0], None, toledana.order)
    assert error.value.reason == REASON_ANNULLED_NOT_PUBLISHABLE
    real = CuratedLegalStatusCatalog(CURATED).get_catalog("28180")
    assert real is not None
    [status] = [s for s in resolve_legal_statuses(real, catalog) if s.name == ANNULLED_NAME]
    with pytest.raises(LegalStatusNotPublishableError) as status_error:
        public_legal_status_text(legal_state(status, None), status.acts)
    assert status_error.value.reason == REASON_ANNULMENT_NOT_PUBLISHABLE
    routes = json.loads((REPO / "site" / "datos" / "vias.json").read_text(encoding="utf-8"))
    for route in routes["vias"]:
        legal = route["anchura_legal"]
        assert legal["resultado"] != "variable_con_minimo" or route["codigo_via"][:5] != "28180"
        for value in legal["anchuras"]:
            if value.get("orden", {}).get("id") == ANNULLED:
                assert value.get("minimo_m") is None
        assert "Colada Toledana" not in json.dumps(route, ensure_ascii=False)


@pytest.mark.integration
def test_ca6_salidas_de_28180_y_franjas_sin_anchura_legal(
    tmp_path_factory: pytest.TempPathFactory, capsys: pytest.CaptureFixture[str]
) -> None:
    """CA6. `[integración]` Dado la caché cruda de la IDEM de 28180 cuando se regeneran, en
    `main` y en la rama, `anchuras-legales`, `estado-juridico-vias`, `vias.json`, las fichas
    de inventario y los paquetes de evidencia de 28180 entonces la PR lista, por id de indicio
    o de franja (nunca nombres de propietarios ni coordenadas), qué salidas cambian y cómo;
    las señales de franja y los indicios no cambian (la anchura legal solo entra en textos y
    citas, no en ninguna medida). Un test unitario de aplicación fija esa última afirmación:
    los casos de uso de franjas y señales no importan `legal_width`."""
    cache = tmp_path_factory.mktemp("cache")
    real_layers(cache)
    out = _cli(capsys, "anchuras-legales", "--cache", str(cache))
    assert f"huerfana {ANNULLED} «{ANNULLED_NAME}» tramo=-" in out
    for line in OTHER_LINES.values():
        if "Esperillas" not in line:
            assert line in out
    assert "clasificacion_anulada" not in out and "anulada por sentencia" not in out
    out = _cli(capsys, "estado-juridico-vias", "--cache", str(cache))
    assert f"huerfana «{ANNULLED_NAME}» tramo=-" in out
    for name in _strip_and_signal_modules():
        assert not _imports_legal_width(name), name


def _cli(capsys: pytest.CaptureFixture[str], command: str, *argv: str) -> str:
    args = cli._build_parser().parse_args(
        [command, "--municipio", "28180", "--curated", str(CURATED), "--sin-red", *argv]
    )
    assert int(args.func(args)) == 0
    out, _ = capsys.readouterr()
    return out


def _strip_and_signal_modules() -> list[str]:
    application = REPO / "src" / "parcel_intel" / "application"
    names = sorted(
        path.stem
        for path in application.glob("*.py")
        if any(word in path.stem for word in ("strip", "signal"))
    )
    assert "detect_strip_occupation" in names and "cut_signals" in names
    return names


def _imports_legal_width(module: str) -> bool:
    path = REPO / "src" / "parcel_intel" / "application" / f"{module}.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and "legal_width" in node.module:
            return True
        if isinstance(node, ast.Import) and any("legal_width" in a.name for a in node.names):
            return True
    return False


def test_ca7_documentacion_registro_y_notice() -> None:
    """CA7. Dado `docs/comandos.md`, REGISTRY.md y `NOTICE` cuando termina la historia
    entonces recogen la orden de 1978, el tipo de orden, el estado de anchura, el acto y el
    estado jurídico nuevos; el cambio en `curated/` va en su PR, que fusiona el fundador."""
    commands = (REPO / "docs" / "comandos.md").read_text(encoding="utf-8")
    registry = (REPO / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    notice = (REPO / "NOTICE").read_text(encoding="utf-8")
    for term in (
        "cumplimiento_de_sentencia",
        "clasificacion_anulada",
        "clasificacion_anulada_sentencia",
        "sin_clasificacion_vigente_localizada",
    ):
        assert term in commands, term
    for text in (registry, notice):
        assert ANNULLING in text


def test_ca8_ficha_de_inventario_sin_anchura_de_orden_ni_de_ley() -> None:
    """CA8. Dado la ficha de inventario de un tramo cuando coincide con una vía de
    clasificación anulada entonces no cita la orden anulada como anchura ni cae al máximo del
    art. 4 de la Ley 3/1995: la entrada sale sin valores («sin dato en las fuentes
    consultadas»)."""
    catalog = _real_widths()
    for trail_type in ("Colada", "Vereda"):
        match = coincidencia(elemento("2818009", ANNULLED_NAME, trail_type))
        result = build_official_width("28180", [match], catalog, normativa_real())
        assert result.width is None
    # Con otra vía con orden en la misma ficha, la anulada sale sin valores.
    match_annulled = coincidencia(elemento("2818009", ANNULLED_NAME, "Vereda"))
    match_other = coincidencia(elemento("2818001", "Vereda del Cañuelo", "Vereda"))
    result = build_official_width(
        "28180", [match_other, match_annulled], catalog, normativa_real()
    )
    assert result.width is not None
    other, annulled = result.width.entries
    assert other.values and not annulled.values


def test_ca9_solicitud_al_fondo_documental() -> None:
    """CA9. Dado `docs/solicitud-fondo-documental-vias-pecuarias.md` cuando termina la
    historia entonces la lista de Villarejo de Salvanés cita también la Orden de 15-09-1978
    (BOE-A-1978-27728) y pide cualquier clasificación posterior de la vía a la que se refiere,
    sin nombrar a las partes del pleito."""
    text = (REPO / "docs" / "solicitud-fondo-documental-vias-pecuarias.md").read_text(
        encoding="utf-8"
    )
    start = text.index("Villarejo de Salvanés")
    section = text[start : start + 3000]
    assert ANNULLING in section
    assert "15-09-1978" in section or "15 de septiembre de 1978" in section
    assert "clasificación posterior" in section
    folded = section.casefold()
    assert " don " not in folded and " doña " not in folded and "letrado" not in folded
