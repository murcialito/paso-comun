"""Historia #840 — texto de nota propuesto en la caja de decisión del backoffice (ADR 0158).

Dominio y paquete en Python sobre la fixture SINTÉTICA de #393 (`tests/fixtures/backoffice/`);
la ficha es JavaScript y sus casos de Node (`H840 CA<n>: …`, en
`infra/revision-worker/test/nota-propuesta.test.mjs`) se lanzan por nombre con `node --test`, sin
red (lección de #208). Ningún dato real: todas las rutas del comando apuntan a la fixture o a
`tmp_path`.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import json
import re
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.evidence_packages.json_sink import package_document
from parcel_intel.domain.candidate_review import candidate_fingerprint
from parcel_intel.domain.evidence_package import (
    PACKAGE_LAYER_KEYS,
    NoData,
    PackageLayer,
    PackageLayerElement,
    build_evidence_package,
    package_document_problems,
    package_provenance,
)
from parcel_intel.domain.geometry import MultiLineGeometry, TrailShape
from parcel_intel.domain.review_note_proposal import (
    CONDITION_PHRASES,
    MAX_PROPOSED_NOTE,
    REJECT_LABELS,
    SIGNAL_LABELS,
    NoteProposal,
    ProposalSignal,
    propose_notes,
)
from tests.fixtures.backoffice import generar
from tests.fixtures.backoffice.ayudantes import load, package_files, run
from tests.infra.nodo_revision import assert_node_tests_pass, node_eval_json, written_case_names

pytestmark = pytest.mark.acceptance

HISTORIA = 840
INE = generar.INE
REPO = Path(__file__).resolve().parents[2]
FICHA = REPO / "tests" / "fixtures" / "backoffice_ficha"
X0, Y0 = 440_000.0, 4_430_000.0
DECISIONS = ("aprobado", "rechazado", "dudoso")
VERDICT_WORDS = ("ilegal", "cerrado", "cerrada", "corte ", "cortado", "usurp", "delito")
ALL_SIGNALS = (
    ProposalSignal("parcela_no_camino", "dentro_de_cierre", 0.734),
    ProposalSignal("ocupacion_franja_sigpac", "dentro_de_cierre", 0.5),
    ProposalSignal("limite_poligono_catastral", "existencia_previa", 0.2),
)


def _casos(criterio: int) -> None:
    escritos = written_case_names(criterio, HISTORIA)
    assert len(escritos) >= 1, criterio
    assert_node_tests_pass(rf"^H{HISTORIA} CA{criterio}:", len(escritos))


def _line(x1: float, x2: float, y: float = 0.0) -> MultiLineGeometry:
    return MultiLineGeometry(lines=(((X0 + x1, Y0 + y), (X0 + x2, Y0 + y)),), srid=25830)


def _notes(
    length: float,
    paved: tuple[TrailShape, ...] | None = None,
    road: bool | None = None,
    signals: tuple[ProposalSignal, ...] = (),
) -> NoteProposal:
    return propose_notes(
        stretch=_line(0, length),
        length_m=length,
        conditions=("no_se_distingue", "dentro_de_cierre"),
        signals=signals,
        paved=paved,
        road_connection=road,
    )


def _every_proposal() -> list[NoteProposal]:
    """Cada regla, el genérico y el aprobado con todas las señales."""
    return [
        _notes(100, paved=(_line(0, 100),), signals=ALL_SIGNALS),
        _notes(50, road=True, signals=ALL_SIGNALS),
        _notes(30, signals=ALL_SIGNALS),
        _notes(120, signals=ALL_SIGNALS),
        _notes(99_999.4, signals=ALL_SIGNALS),
    ]


def _texts(proposal: NoteProposal) -> list[str]:
    return [proposal.approved, proposal.rejected, proposal.doubtful]


def _js(expresion: str) -> Any:
    return node_eval_json(
        "import * as config from './public/js/config.js';\n"
        "import * as paquete from './public/js/paquete.js';\n"
        "import * as decisiones from './src/decisiones.js';\n"
        f"process.stdout.write(JSON.stringify({expresion}));"
    )


def _generated(capsys: pytest.CaptureFixture[str], tmp_path: Path, name: str) -> Path:
    salida = tmp_path / name
    code, _, err = run(capsys, tmp_path, salida=salida)
    assert code == 0, err
    return salida / INE


def _paved_package(role: str) -> dict[str, object]:
    candidate = generar.candidates()[role]
    provenance = package_provenance(generar.IGN_PROVENANCE)
    element = PackageLayerElement("via", None, None, candidate.stretch, None)
    layers: dict[str, object] = {key: NoData(f"sin capa {key}") for key in PACKAGE_LAYER_KEYS}
    layers["camino_asfaltado"] = PackageLayer("ign_red_transporte", True, (element,), provenance)
    blocks: dict[str, object] = {
        "discrepancies": NoData("d"),
        "layers": layers,
        "images": NoData("i"),
        "measurement": NoData("m"),
        "convergence": NoData("v"),
        "strip_parcels": NoData("f"),
        "priority": NoData("p"),
        "disappearance": NoData("x"),
        "connections": NoData("n"),
    }
    return package_document(build_evidence_package(candidate, **blocks))  # type: ignore[arg-type]


def test_ca1_bloque_nota_propuesta_en_el_paquete(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado un candidato con evidencia suficiente, cuando se construye su paquete, entonces el documento trae un bloque de primer nivel `nota_propuesta` con un texto por decisión (`aprobado`, `rechazado`, `dudoso`), cada uno de 500 caracteres como máximo."""
    directory = _generated(capsys, tmp_path, "salida")
    packages = [load(p) for p in sorted(directory.glob("*.json")) if p.name != "indice.json"]
    assert len(packages) == 4
    for document in packages:
        block = document["nota_propuesta"]
        assert isinstance(block, dict)
        assert sorted(block) == ["aprobado", "dudoso", "metodo", "rechazado"]
        assert block["metodo"] == "nota_propuesta@1"
        for decision in DECISIONS:
            assert isinstance(block[decision], str)
            assert 0 < len(block[decision]) <= MAX_PROPOSED_NOTE
        assert package_document_problems(document, "paquete") == ()


def test_ca2_determinista_y_fuera_de_la_huella(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Dado el mismo candidato y la misma evidencia, cuando se construye dos veces, entonces `nota_propuesta` es idéntica byte a byte (función pura, sin fechas ni azar), y no cambia `candidate_sha256` ni ningún dato de huella."""
    first = _generated(capsys, tmp_path, "una")
    second = _generated(capsys, tmp_path, "dos")
    assert package_files(first) == package_files(second)
    index = load(first / "indice.json")
    assert "nota_propuesta" not in json.dumps(index)
    candidates = {c.candidate_id: c for c in generar.candidates().values()}
    entries: list[dict[str, Any]] = index["candidatos"]  # type: ignore[assignment]
    for entry in entries:
        document = load(first / entry["fichero"])
        expected = candidate_fingerprint(candidates[entry["candidate_id"]])
        assert document["candidate_sha256"] == entry["candidate_sha256"] == expected
    # La huella no ve el bloque: un paquete con otro texto propuesto (capa asfaltada) tiene la
    # misma huella que el de la fixture.
    paved = _paved_package("simple")
    plain = load(first / f"{generar.candidates()['simple'].candidate_id}.json")
    assert paved["nota_propuesta"] != plain["nota_propuesta"]
    assert paved["candidate_sha256"] == plain["candidate_sha256"]


def test_ca3_reglas_del_rechazo_con_cifras_y_redaccion_de_los_motivos() -> None:
    """CA3. Dado un candidato cuyas señales o medición hacen aplicable una regla (p. ej. el tramo discurre por carretera asfaltada de la red IGN, o es una conexión o cruce de red, o es una geometría degenerada de longitud muy corta), cuando se calcula el texto de `rechazado`, entonces nombra ese hecho con sus cifras (metros, porcentaje del tramo) y usa la misma redacción que el motivo rápido correspondiente de #848. Si ninguna regla aplica, el texto es el genérico, sin afirmar ningún hecho no medido."""
    motivos = _js("config.TEXTOS_NAVEGACION.motivos_rapidos")
    for rule, label in REJECT_LABELS.items():
        assert motivos[rule] == label
    paved = _notes(100, paved=(_line(0, 100),))
    assert paved.reject_rule == "va_por_carretera"
    assert paved.rejected.startswith("Va por carretera: el 100 % del tramo (100 m de 100 m)")
    crossing = _notes(50, road=True)
    assert crossing.rejected.startswith("Cruce o glorieta: tramo corto (50 m)")
    artefact = _notes(30)
    assert artefact.rejected.startswith("Artefacto de geometría: tramo de solo 30 m")
    generic = _notes(120)
    assert generic.reject_rule is None
    assert generic.rejected == (
        "No se mantiene como indicio a verificar tras revisar la evidencia del paquete "
        "(tramo de 120 m)."
    )
    assert not any(label in generic.rejected for label in REJECT_LABELS.values())
    # Sin dato (capa o conexiones sin datos) la regla no aplica.
    assert _notes(50, paved=None, road=None).reject_rule is None
    _casos(3)


def test_ca4_aprobado_solo_lo_medido_y_vocabulario_de_indicio() -> None:
    """CA4. Dado cualquier candidato, entonces el texto de `aprobado` resume solo lo medido a favor (qué capa o señal apoya el corte y en qué fracción) y no emite veredicto jurídico ni afirma «ilegal», «cerrado», «corte» como hecho: usa el vocabulario de indicio a verificar."""
    assert _js("paquete.FRASES_CONDICION") == dict(CONDITION_PHRASES)
    assert _js("config.ROTULOS_SENAL") == dict(SIGNAL_LABELS)
    approved = _notes(120, signals=ALL_SIGNALS).approved
    assert approved.startswith("Se mantiene como indicio a verificar (tramo de 120 m): ")
    assert f"{SIGNAL_LABELS['parcela_no_camino']}: 73 % del tramo." in approved
    assert f"{SIGNAL_LABELS['ocupacion_franja_sigpac']}: 50 % del tramo." in approved
    assert (
        f"Corrobora que el trazado existía: {SIGNAL_LABELS['limite_poligono_catastral']}."
        in approved
    )
    for proposal in _every_proposal():
        lowered = proposal.approved.lower()
        assert "indicio a verificar" in lowered
        for word in VERDICT_WORDS:
            assert word not in lowered, word


def test_ca5_sin_titularidad_ni_referencias() -> None:
    """CA5. Dado cualquier texto propuesto, entonces no contiene nombres de propietarios, referencias catastrales ni localizadores de parcela (se reutiliza la barrera `CADASTRAL_REFERENCE_RE` / `PARCEL_LOCATOR_RE`), y la lista blanca del paquete rechaza el bloque si los lleva."""
    from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE, PARCEL_LOCATOR_RE

    for proposal in _every_proposal():
        for text in _texts(proposal):
            assert CADASTRAL_REFERENCE_RE.search(text) is None
            assert PARCEL_LOCATOR_RE.search(text) is None
    document = _paved_package("simple")
    assert package_document_problems(document, "paquete") == ()
    block = dict(document["nota_propuesta"])  # type: ignore[call-overload]
    for key, bad, reason in (
        ("rechazado", "Ver 99999A00109101.", "referencia catastral"),
        ("aprobado", "https://x/?parcela=1", "localizador de parcela"),
        ("dudoso", "Lo dijo el propietario.", "palabra vetada"),
    ):
        hostile = {**document, "nota_propuesta": {**block, key: bad}}
        problems = package_document_problems(hostile, "paquete")
        assert len(problems) == 1 and reason in problems[0] and bad not in problems[0]


def test_ca6_paquete_antiguo_sin_controles_nuevos() -> None:
    """CA6. Dado un paquete antiguo sin `nota_propuesta`, cuando se abre la ficha, entonces no sale ningún control nuevo y todo funciona como hoy (sin error en consola). Un bloque mal formado se ignora en silencio."""
    _casos(6)


def test_ca7_botones_rellenan_la_caja_sin_enviar() -> None:
    """CA7. Dada la ficha de un tramo con `nota_propuesta`, cuando el revisor pulsa «Texto propuesto: aprobar» o «Texto propuesto: rechazar», entonces la caja se rellena con ese texto si estaba vacía o si contenía otro texto propuesto sin tocar; si tiene texto propio, lo añade en una línea nueva (misma regla que `notaConMotivo`, #848) y avisa si pasaría de 500. Pulsarlo no envía nada: confirmar sigue siendo Aprobar/Rechazar."""
    _casos(7)


def test_ca8_revision_ciega() -> None:
    """CA8. Dada la revisión ciega (ADR 0089), cuando la ficha pinta el texto propuesto, entonces ese texto depende solo de la evidencia del paquete: es el mismo para toda revisora y no consulta ninguna ruta de decisiones, `mis-decisiones` ni R2."""
    _casos(8)
    fuente = (REPO / "infra" / "revision-worker" / "public" / "js" / "paquete.js").read_text(
        "utf-8"
    )
    cuerpo = fuente[fuente.index("export function notaPropuesta") :]
    cuerpo = cuerpo[: cuerpo.index("\n}\n")]
    assert "pedir" not in cuerpo and "fetch" not in cuerpo and "/api/" not in cuerpo


def test_ca9_el_worker_no_distingue_la_nota_propuesta() -> None:
    """CA9. Dada una decisión enviada con el texto propuesto sin editar, entonces el cuerpo guardado es el de siempre (`nota` trimmed, validada por el Worker); el Worker no distingue ni guarda si la nota vino propuesta o escrita."""
    _casos(9)
    worker = REPO / "infra" / "revision-worker" / "src"
    for path in worker.glob("*.js"):
        text = path.read_text("utf-8")
        assert "nota_propuesta" not in text and "notaPropuesta" not in text, path.name


@pytest.mark.integration
def test_ca10_paquete_regenerado_en_la_ficha(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA10. [integración] Dado el paquete de un municipio de piloto regenerado y desplegado en el Worker de pruebas, cuando se abre un tramo, entonces los dos botones muestran su texto en la caja."""
    # Lo que un agente puede comprobar: el comando real `paquete-evidencia` produce los paquetes
    # que sirve la ficha (fixtures versionadas = salida del código real) y la ficha los pinta con
    # los dos botones (casos de Node de CA7). El despliegue en el Worker y la apertura con datos
    # del piloto los hace el fundador (ningún agente despliega el backoffice, ADR 0122).
    directory = _generated(capsys, tmp_path, "salida")
    for path in sorted(directory.glob("*.json")):
        if path.name == "indice.json":
            continue
        versioned = load(FICHA / "faltan" / INE / path.name)
        assert "nota_propuesta" in versioned
    _casos(7)


def test_ca11_documentado_en_comandos_y_runbook() -> None:
    """CA11. Dado el CLI de paquetes y `docs/comandos.md`, entonces el bloque nuevo y su ausencia en paquetes ya subidos están documentados, y una nota en `docs/runbook-backoffice.md` explica que hay que regenerar y volver a subir los paquetes para que aparezca."""
    comandos = (REPO / "docs" / "comandos.md").read_text("utf-8")
    assert "nota_propuesta" in comandos and "#840" in comandos
    runbook = (REPO / "docs" / "runbook-backoffice.md").read_text("utf-8")
    seccion = runbook[runbook.index("nota_propuesta") - 2000 :]
    assert "#840" in runbook
    assert "paquete-evidencia" in seccion and "subir-paquetes" in seccion
    assert re.search(r"primero.*fusiona", seccion, re.IGNORECASE | re.DOTALL)


def test_ca12_clave_opcional_en_validar_paquete() -> None:
    """CA12 (añadido en diseño). Dado un paquete con `nota_propuesta` (válido o mal formado), cuando la ficha lo valida, entonces `validarPaquete` lo acepta igual que sin ella: la clave es opcional y un bloque mal formado no hace fallar la ficha, solo deja sin botones (lección de #760: `validarPaquete` exige hoy el juego exacto de claves y un paquete con una clave nueva daría «error» en la ficha)."""
    assert _js("paquete.CLAVES_OPCIONALES_PAQUETE") == ["nota_propuesta"]
    _casos(12)


def test_ca13_textos_pasan_las_barreras_del_worker_y_del_dominio() -> None:
    """CA13 (añadido en diseño). Dado cualquier texto que produzca `propose_notes` en los tests (cada regla, el genérico y el aprobado con todas las señales), entonces pasa `notaProblema` del Worker (`src/decisiones.js`: referencia, localizador, palabras vetadas, 500) y `package_document_problems` del dominio; un test JS lee los textos de la fixture regenerada y los pasa por `notaProblema`."""
    proposals = _every_proposal()
    assert {p.reject_rule for p in proposals} == {
        "va_por_carretera",
        "cruce_o_glorieta",
        "artefacto_geometria",
        None,
    }
    texts = [t for p in proposals for t in _texts(p)]
    assert _js(f"{json.dumps(texts, ensure_ascii=False)}.map(decisiones.notaProblema)") == [
        None
    ] * len(texts)
    document = _paved_package("simple")
    for proposal in proposals:
        block = {
            "metodo": "nota_propuesta@1",
            "aprobado": proposal.approved,
            "rechazado": proposal.rejected,
            "dudoso": proposal.doubtful,
        }
        assert package_document_problems({**document, "nota_propuesta": block}, "paquete") == ()
    _casos(13)


def test_ca14_prioridad_de_va_por_carretera_y_casos_frontera() -> None:
    """CA14 (añadido en diseño). Dado un tramo cuyo 50 % o más discurre a 10 m o menos de un elemento de la capa `camino_asfaltado` del paquete, y que además es corto y conecta con la red del IGN, entonces el texto de `rechazado` es el de «Va por carretera» (la regla de más prioridad) y no menciona las otras; y dado un tramo con el 49 % a menos de 10 m y otro con elementos asfaltados a 11 m, ninguno de los dos aplica la regla (caso frontera exigido por las lecciones de umbrales)."""
    # 30 m, conecta con la red del IGN y la mitad (puntos medios 0,5..14,5 a <= 10 m de 0..5 m).
    both = _notes(30, paved=(_line(0, 5),), road=True)
    assert both.reject_rule == "va_por_carretera"
    assert both.rejected.startswith("Va por carretera: el 50 % del tramo (15 m de 30 m)")
    assert "Cruce o glorieta" not in both.rejected
    assert "Artefacto de geometría" not in both.rejected
    # 49 %: 100 m con la vía asfaltada en 0..39 m (puntos medios 0,5..48,5 cubiertos).
    assert _notes(100, paved=(_line(0, 39),)).reject_rule is None
    # Vía asfaltada paralela a 11 m: nada a <= 10 m.
    assert _notes(100, paved=(_line(0, 100, y=11),)).reject_rule is None
