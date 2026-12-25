"""Historia #1048 — comando `candidatas-reglas` con las señales de la feature (hija A de #1041).

Sin red, LLM ni reloj; fixtures SINTÉTICAS en `tmp_path`. El caso `[integración]` corre sobre los
datos reales del piloto y se salta si faltan.
"""
# ruff: noqa: E501  (las docstrings copian el criterio literal)

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.indicio_package import reviewable_indicios
from parcel_intel.domain.indicio_review import INDICIO_QUALIFIERS
from parcel_intel.domain.review_signals import SIGNAL_CATALOGUE, SIGNAL_NAMES, feature_signals
from parcel_intel.domain.rule_candidate_report import validate_report_document
from parcel_intel.domain.rule_mining import ACTIVE_RULES, RuleMiningError
from tests.fixtures.indicios_revision import published_file, review_entry, write_reviews
from tests.network_guard import no_network
from tests.rule_mining_support import INE, document, indicio_id, tramo_id, write_pilot

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
SENTINELS = ("ZZCENTINELAZZ", "QQSECRETOQQ")
CLASSES = (
    "unida",
    "unida_por_traslado",
    "unida_heredada",
    "caducada",
    "en_disputa",
    "no_decisiva",
    "huerfana_id_anterior",
    "huerfana_tramo_sustituido",
    "huerfana_indicio_retirado",
)


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in cli.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)


def _cli(*argv: str) -> int:
    args = cli._build_parser().parse_args(["candidatas-reglas", *argv])
    with no_network():
        code: int = args.func(args)
    return code


def _confidence(index: int, properties: dict[str, object]) -> None:
    properties["confianza"] = "baja" if index < 6 else "alta"


def _options(root: Path, out: Path) -> list[str]:
    return [
        "--municipio",
        INE,
        "--publicado",
        str(root / "pub"),
        "--curated",
        str(root / "curated"),
        "--revisoras",
        str(root / "sin-revisoras.json"),
        "--revisables",
        str(root / "sin-revisables"),
        "--salida",
        str(out),
    ]


def _pilot(root: Path, rejected: int = 6, approved: int = 6, **kwargs: object) -> None:
    decisions = {i: "rechazado" for i in range(rejected)} | {
        i: "aprobado" for i in range(rejected, rejected + approved)
    }
    write_pilot(root, document(14, _confidence), decisions, **kwargs)  # type: ignore[arg-type]


def _run(root: Path, *extra: str) -> Any:
    out = root / "informe.json"
    assert _cli(*_options(root, out), *extra) == 0
    report: Any = json.loads(out.read_text(encoding="utf-8"))
    return report


def _tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_ca1_cada_revision_cae_en_una_sola_clase(tmp_path: Path) -> None:
    """CA1. Dado `curated/indicios/<ine>/revisiones/` y la colección revisable de cada municipio cuando se ejecuta `candidatas-reglas` entonces cada revisión leída cae en exactamente una clase de `ReviewAccounting` (unida, unida_por_traslado, unida_heredada, caducada, en_disputa, huerfana_id_anterior, huerfana_tramo_sustituido, huerfana_indicio_retirado) y `leidas` = suma de las clases; el informe solo da recuentos, sin ids."""
    _pilot(tmp_path)
    write_reviews(
        tmp_path / "curated",
        "bea",
        [
            review_entry(tramo_id(13), indicio_id(13), "bea", sha="7" * 64),  # caducada
            review_entry("f" * 16, "e" * 16, "bea", sha="1" * 64),  # indicio retirado
        ],
    )
    count = _run(tmp_path)["recuento_decisiones"]["actual"]
    assert count["leidas"] == 14 == sum(count[name] for name in CLASSES)
    assert (count["unida"], count["caducada"], count["huerfana_indicio_retirado"]) == (12, 1, 1)
    text = (tmp_path / "informe.json").read_text(encoding="utf-8")
    assert re.search(r"[0-9a-f]{16}", re.sub(r"[0-9a-f]{64}", "", text)) is None


def test_ca2_solo_salen_las_senales_del_catalogo_y_ningun_texto_libre(tmp_path: Path) -> None:
    """CA2. Dado un tramo cuando se extraen sus señales entonces solo salen las de `SIGNAL_CATALOGUE` (§2.1) con valores de su lista cerrada; un valor fuera de lista sale `otro`; `review_note`, `texto`, `rotulo`, `aviso`, `etiqueta`, evidencias y URLs no se leen nunca (test con una feature cuyos textos llevan palabras de una lista centinela: ninguna llega al informe). Los calificativos solo son objetivo, nunca señal."""

    def poison(index: int, properties: dict[str, object]) -> None:
        _confidence(index, properties)
        for key in ("texto", "etiqueta", "aviso", "descripcion_criterio"):
            properties[key] = SENTINELS[0]
        stretch = properties["tramo"]
        assert isinstance(stretch, dict)
        stretch["rotulo"] = SENTINELS[1]
        for entry in properties["evidencia"]:  # type: ignore[attr-defined]
            entry["origen"] = SENTINELS[0]
            entry["url"] = f"https://example.org/{SENTINELS[1]}"

    decisions = {i: "rechazado" for i in range(6)} | {i: "aprobado" for i in range(6, 12)}
    write_pilot(
        tmp_path,
        document(14, poison),
        decisions,
        notes={i: f"{SENTINELS[0]} {SENTINELS[1]}." for i in range(6)},
    )
    _run(tmp_path)
    text = (tmp_path / "informe.json").read_text(encoding="utf-8")
    assert not any(word in text for word in SENTINELS)
    for item in reviewable_indicios(published_file(document(3, poison))):
        signals = feature_signals(item)
        assert tuple(signals) == SIGNAL_NAMES
        assert all(signals[s.name] in {*s.values, "otro"} for s in SIGNAL_CATALOGUE)
        assert not any(q in name for q in INDICIO_QUALIFIERS for name in signals)
    assert feature_signals(reviewable_indicios(published_file(document(1)))[0])["tipo"] == "otro"


def test_ca3_cada_condicion_lleva_sus_recuentos_y_cae_en_una_clase(tmp_path: Path) -> None:
    """CA3. Dado `--soporte-minimo` y `--precision-minima` (por defecto 5 y 0,75) cuando se mina entonces cada condición de 1 o 2 señales lleva `cubre_objetivo`, `cubre_resto`, `soporte` y `precision`, y el informe cuenta las descartadas por soporte, por precisión y por redundancia (§3.3), cada condición en una sola clase."""
    _pilot(tmp_path)
    report = _run(tmp_path)
    rejected = report["objetivos"][0]
    assert report["umbrales"] == {
        "maximo": 20,
        "precision_minima": 0.75,
        "soporte_minimo": 5,
        "umbral_validado": False,
    }
    (candidate,) = rejected["candidatas"]
    assert [candidate[k] for k in ("cubre_objetivo", "cubre_resto", "soporte", "precision")] == [
        6,
        0,
        6,
        1.0,
    ]
    discards = rejected["descartes"]
    assert (
        sum(discards.values()) + len(rejected["candidatas"]) + rejected["truncadas"]
        == rejected["condiciones_evaluadas"]
    )
    assert discards["redundancia"] > 0 and discards["soporte"] > 0
    strict = _run(tmp_path, "--soporte-minimo", "7")["objetivos"][0]
    assert strict["candidatas"] == [] and strict["motivo_vacio"] == "pocos_casos"


def test_ca4_la_salida_protegida_sale_con_1_y_el_informe_cumple_la_lista_blanca(
    tmp_path: Path,
) -> None:
    """CA4. Dado `--salida` bajo `site/` o `curated/` (resuelto, también con `..` o enlace simbólico) cuando se ejecuta entonces sale con 1 sin escribir nada; por defecto escribe `data/derived/candidatas_reglas/informe.json` (`informe_candidatas_reglas@1`), cuya lista blanca no admite ids de tramo o indicio (`^[0-9a-f]{16}`), coordenadas, `ti-`, referencias catastrales ni rutas (test de barrera con un documento envenenado)."""
    _pilot(tmp_path)
    (tmp_path / "site").mkdir()
    (tmp_path / "curated").mkdir(exist_ok=True)
    (tmp_path / "enlace").symlink_to(tmp_path / "site", target_is_directory=True)
    before = _tree(tmp_path)
    options = _options(tmp_path, tmp_path / "x")[:-2]
    for bad in ("site/i.json", "curated/i.json", "enlace/i.json", "data/../site/i.json"):
        assert _cli(*options, "--salida", bad) == 1
    assert _tree(tmp_path) == before
    assert _cli(*options) == 0
    default = tmp_path / "data" / "derived" / "candidatas_reglas" / "informe.json"
    assert (
        json.loads(default.read_text(encoding="utf-8"))["formato"] == "informe_candidatas_reglas@1"
    )
    poisoned = json.loads(default.read_text(encoding="utf-8"))
    for value in ("a1b2c3d4e5f60718", "ti-12", "40.4167 -3.7033", "28043A00100012", "data/x"):
        poisoned["aviso"] = value
        with pytest.raises(RuleMiningError):
            validate_report_document(poisoned)


def test_ca5_cada_candidata_lleva_su_impacto_y_no_se_toca_ningun_fichero(tmp_path: Path) -> None:
    """CA5. Dado una candidata cuando se informa entonces lleva `impacto` por entrada (aquí solo `actual`): `cambiarian_de_estado`, `rechazos_que_coinciden`, `aprobados_que_se_perderian`, `pendientes_afectados` y `estado: "candidata_no_activa"`; tras ejecutarlo, `site/`, `curated/` y los ficheros revisables quedan byte a byte (test)."""
    _pilot(tmp_path)
    revisables = tmp_path / "revisables"
    revisables.mkdir()
    shutil.copy(tmp_path / "pub" / "discrepancias" / f"{INE}.geojson", revisables)
    before = _tree(tmp_path)
    out = tmp_path / "salida" / "informe.json"
    options = _options(tmp_path, out)
    options[options.index("--revisables") + 1] = str(revisables)
    assert _cli(*options) == 0
    after = _tree(tmp_path)
    assert {k: v for k, v in after.items() if k in before} == before
    assert set(after) - set(before) == {"salida/informe.json"}
    (candidate,) = json.loads(out.read_text(encoding="utf-8"))["objetivos"][0]["candidatas"]
    assert candidate["estado"] == "candidata_no_activa"
    assert list(candidate["impacto"]) == ["actual"]
    assert candidate["impacto"]["actual"] == {
        "cambiarian_de_estado": 0,  # cubre solo los 6 rechazados de confianza baja
        "rechazos_que_coinciden": 6,
        "aprobados_que_se_perderian": 0,
        "pendientes_afectados": 0,
    }


def test_ca6_sin_rechazos_suficientes_sale_vacio_con_motivo_y_con_0(tmp_path: Path) -> None:
    """CA6. Dado un lote sin rechazos, o con menos que el soporte mínimo, cuando se ejecuta entonces el objetivo `rechazado` sale con `candidatas: []` y `motivo_vacio: "pocos_casos"` y el comando sale con 0."""
    for rejected in (0, 3):
        root = tmp_path / f"lote{rejected}"
        root.mkdir()
        _pilot(root, rejected=rejected, approved=8)
        objective = _run(root)["objetivos"][0]
        assert objective["objetivo"] == "rechazado"
        assert objective["candidatas"] == [] and objective["motivo_vacio"] == "pocos_casos"


def test_ca7_las_reglas_activas_nunca_se_omiten(tmp_path: Path) -> None:
    """CA7. Dado el catálogo `ACTIVE_RULES` (hoy solo `cruce_cauce@1`) cuando la entrada no trae la señal de la regla entonces el informe la lista con `resultado: "no_medible"` y su motivo `sin_senal`; nunca se omite."""
    assert [r.method for r in ACTIVE_RULES] == ["cruce_cauce@1"]
    _pilot(tmp_path)
    rules = _run(tmp_path)["reglas_activas"]
    assert [r["metodo"] for r in rules] == [r.method for r in ACTIVE_RULES]
    assert rules[0]["resultados"]["actual"]["resultado"] == "no_medible"
    assert rules[0]["resultados"]["actual"]["motivo"] == "sin_senal"


@pytest.mark.parametrize("variable", ["CI", "GITHUB_ACTIONS"])
def test_ca8_se_niega_en_ci_y_es_determinista(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    variable: str,
) -> None:
    """CA8. Dado el comando cuando se ejecuta con `CI` o `GITHUB_ACTIONS` definidas (aunque vacías) entonces sale con 1 sin leer nada; sin ellas, no usa red, LLM ni reloj, y dos ejecuciones con la misma entrada dan el mismo fichero byte a byte (test)."""
    _pilot(tmp_path)
    one, two = tmp_path / "uno.json", tmp_path / "dos.json"
    assert _cli(*_options(tmp_path, one)) == 0 and _cli(*_options(tmp_path, two)) == 0
    assert one.read_bytes() == two.read_bytes()
    monkeypatch.setenv(variable, "")
    refused = tmp_path / "negado.json"
    assert _cli(*_options(tmp_path / "no-existe", refused)) == 1
    assert not refused.exists()
    assert "se niega con CI definida" in capsys.readouterr().err
    sources = [
        ROOT / "src" / "parcel_intel" / rel
        for rel in (
            "domain/rule_mining.py",
            "domain/review_signals.py",
            "domain/rule_candidate_report.py",
            "application/mine_rule_candidates.py",
            "cli/reglas_candidatas.py",
        )
    ]
    for path in sources:
        text = path.read_text(encoding="utf-8")
        assert not re.search(
            r"import (requests|time|random)|datetime\.now|date\.today|deepseek", text
        )


@pytest.mark.integration
def test_ca9_sobre_los_datos_reales_del_piloto_las_clases_suman_las_leidas(tmp_path: Path) -> None:
    """CA9. [integración] Sobre `curated/indicios/` y `site/datos` reales del piloto y `data/derived/discrepancias/revisables/`, el comando termina con 0 y `recuento_decisiones.leidas` es la suma de sus clases (se salta si falta la revisable)."""
    revisables = ROOT / "data" / "derived" / "discrepancias" / "revisables"
    if not revisables.is_dir() or not any(revisables.glob("*.geojson")):
        pytest.skip("falta la colección revisable en data/derived/discrepancias/revisables")
    out = tmp_path / "informe.json"
    code = _cli(
        "--ambito",
        "--publicado",
        str(ROOT / "site" / "datos"),
        "--curated",
        str(ROOT / "curated" / "indicios"),
        "--revisoras",
        str(ROOT / "curated" / "candidatos" / "revisoras.json"),
        "--revisables",
        str(revisables),
        "--salida",
        str(out),
    )
    assert code == 0
    count = json.loads(out.read_text(encoding="utf-8"))["recuento_decisiones"]["actual"]
    assert count["leidas"] == sum(count[name] for name in CLASSES) > 0


def test_ca1_la_primera_revision_del_regimen_doble_cuenta_como_no_decisiva(tmp_path: Path) -> None:
    """CA1 (clase `no_decisiva`): con dos revisoras, la primera revisión de un tramo no fija su estado y cuenta en `no_decisiva`; `leidas` sigue siendo la suma."""
    _pilot(tmp_path)
    revisoras = tmp_path / "revisoras.json"
    revisoras.write_text(
        json.dumps({"revisoras": ["ana", "bea"], "vigente_desde": "2026-12-01"}), encoding="utf-8"
    )
    options = _options(tmp_path, tmp_path / "informe.json")
    options[options.index("--revisoras") + 1] = str(revisoras)
    assert _cli(*options) == 0
    report = json.loads((tmp_path / "informe.json").read_text(encoding="utf-8"))
    count = report["recuento_decisiones"]["actual"]
    assert count["no_decisiva"] == 12 and count["leidas"] == sum(count[n] for n in CLASSES)
