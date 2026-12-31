"""Lanza los tests de módulo del visor (`tests/site/visor.test.mjs`) con `node --test`.

Historia #85 (ADR 0037): los módulos de `site/` se copian a un directorio temporal con un
`package.json` `{"type": "module"}` para que Node los cargue como ES modules sin tocar `site/`
(que no debe llevar `package.json`: sería un `.json` sin procedencia). Si `node` no está en el
`PATH`, el test **falla** con un mensaje claro; no se salta (lección de #44).
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from parcel_intel.domain.comparison_image import FLIGHTS
from parcel_intel.domain.notice import MONTH_NAMES, PUBLIC_TEMPLATES
from parcel_intel.domain.public_card import BANNED_WORDS
from parcel_intel.domain.published_discrepancy import CADASTRAL_REFERENCE_RE

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
TEST_FILE = Path(__file__).with_name("visor.test.mjs")
FIXTURES = ROOT / "tests" / "fixtures" / "visor" / "datos"
CANDIDATOS = ROOT / "tests" / "fixtures" / "site" / "candidatos_28043.geojson"
CANDIDATOS_IMG = ROOT / "tests" / "fixtures" / "site" / "candidatos_comparacion_28043.geojson"
CANDIDATOS_IDEM = ROOT / "tests" / "fixtures" / "site" / "candidatos_comparacion_idem_28043.geojson"
CANDIDATOS_DESAPARICION = (
    ROOT / "tests" / "fixtures" / "site" / "candidatos_desaparicion_28043.geojson"
)
INDICIOS_REVISION = ROOT / "tests" / "fixtures" / "site" / "indicios_revision_28043.geojson"
DISENO = ROOT / "docs" / "design-system" / "site" / "js" / "estilos-capas.js"
MODULOS = (
    "avisos.js",
    "borradores-avisos.js",  # historia #541: borrador del aviso en el dispositivo (puro)
    "cinta.js",  # historia #865: cinta de tramos del modo Ruta (pura)
    "eje.js",  # historia #1150: km y extremos sobre el eje aproximado (puro)
    "config.js",
    "controlador.js",
    "cortina.js",  # historia #864: cortina del modo Historia (pura)
    "enlace.js",
    "estilos-capas.js",
    "gpx.js",
    "mapa.js",
    "medicion.js",
    "modos.js",  # historia #856: tabla de modos (pura)
    "recorrer-aviso.js",
    "recorrer.js",
    "recorte.js",
    "reproductor.js",  # historia #862: recorrido por los vuelos (puro)
    "vista-avisos.js",
    "vista-reproductor.js",  # historia #862: el reproductor (DOM inyectado)
    "vista-cinta.js",  # historia #865: tarjeta del modo Ruta
    "vista-cortina.js",  # historia #864: tarjeta del modo Historia
    "vista.js",
)
# Historia #369: el contrato y el inspector de JPEG del Worker, para la comprobación cruzada (CA12).
WORKER_SRC = ROOT / "infra" / "avisos-worker" / "src"
WORKER_MODULOS = ("contrato.js", "contrato_uso.js", "jpeg.js")
AVISOS_FIXTURES = ROOT / "tests" / "fixtures" / "avisos"


@dataclass(frozen=True)
class NodeResult:
    returncode: int
    output: str
    passed: int
    failed: int


def _count(output: str, label: str) -> int:
    match = re.search(rf"^# {label} (\d+)$", output, re.MULTILINE)
    return int(match.group(1)) if match else -1


def run_node_tests(pattern: str, workdir: Path) -> NodeResult:
    """Ejecuta los tests cuyo nombre casa con `pattern` (regex de `--test-name-pattern`)."""
    node = shutil.which("node")
    assert node is not None, (
        "No se encuentra `node` en el PATH: los tests del visor (historia #85) lo necesitan. "
        "En CI viene en la imagen ubuntu-latest; en local, instala Node >= 18."
    )
    copia = copiar_visor(workdir)
    env = {
        **os.environ,
        "VISOR_DIR": str(copia),
        "VISOR_FIXTURES": str(FIXTURES),
        "VISOR_DATOS": str(SITE / "datos"),
        # Fichero publicado de tramos a verificar, sintético (historia #171).
        "VISOR_CANDIDATOS": str(CANDIDATOS),
        # El mismo con `imagenes_comparacion` y el bloque `comparacion` de #172 (historia #178).
        "VISOR_CANDIDATOS_IMG": str(CANDIDATOS_IMG),
        # Publicado con imágenes de la IDEM (1975 y 1991), caso de dos ventanas (historia #208).
        "VISOR_CANDIDATOS_IDEM": str(CANDIDATOS_IDEM),
        # Con el bloque `desaparicion` de #253 en un tramo y sin él en otro (historia #254).
        "VISOR_CANDIDATOS_DESAPARICION": str(CANDIDATOS_DESAPARICION),
        # Indicios con revisión «revisado»/«sin confirmar» y campo, sintético (historia #736).
        "VISOR_INDICIOS_REVISION": str(INDICIOS_REVISION),
        # Original del sistema de diseño, contra el que se compara estilos-capas.js (#165 CA1).
        "VISOR_DISENO": str(DISENO),
        "VISOR_REFCAT_RE": CADASTRAL_REFERENCE_RE.pattern,
        "VISOR_BANNED_WORDS": json.dumps([w.lower() for w in BANNED_WORDS]),
        # Historia #369: Worker copiado, plantillas y meses del dominio, JPEG de cámara sintéticos.
        "VISOR_WORKER": str(copia / "worker"),
        "VISOR_PLANTILLAS": json.dumps(
            {s.value: texto for s, texto in PUBLIC_TEMPLATES.items()}, ensure_ascii=False
        ),
        "VISOR_MESES": json.dumps(list(MONTH_NAMES), ensure_ascii=False),
        "VISOR_AVISOS_FIXTURES": str(AVISOS_FIXTURES),
        # Historia #862: periodos reales de la serie de vuelos, en su orden (ritmo del reproductor).
        "VISOR_VUELOS": json.dumps([f.period for f in FLIGHTS.values()], ensure_ascii=False),
    }
    proceso = subprocess.run(
        [
            node,
            "--test",
            "--test-reporter=tap",
            f"--test-name-pattern={pattern}",
            str(TEST_FILE),
        ],
        capture_output=True,
        text=True,
        env=env,
        cwd=ROOT,
        timeout=120,
        check=False,
    )
    salida = proceso.stdout + proceso.stderr
    return NodeResult(
        returncode=proceso.returncode,
        output=salida,
        passed=_count(salida, "pass"),
        failed=_count(salida, "fail"),
    )


def copiar_visor(workdir: Path) -> Path:
    """Copia los módulos del visor (y el contrato y el inspector del Worker, en `worker/`) a un
    directorio con `package.json` `{"type": "module"}`."""
    copia = workdir / "visor"
    (copia / "worker").mkdir(parents=True, exist_ok=True)
    for nombre in MODULOS:
        shutil.copyfile(SITE / nombre, copia / nombre)
    for nombre in WORKER_MODULOS:
        shutil.copyfile(WORKER_SRC / nombre, copia / "worker" / nombre)
    for carpeta in (copia, copia / "worker"):
        (carpeta / "package.json").write_text(json.dumps({"type": "module"}), encoding="utf-8")
    return copia


def _node_json(workdir: Path, guion: str, entrada: str = "") -> object:
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    copia = copiar_visor(workdir)
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", guion],
        input=entrada,
        capture_output=True,
        text=True,
        cwd=copia,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    return json.loads(proceso.stdout)


_LIMPIAR = (
    'import { limpiarJpeg } from "./avisos.js";'
    'import { inspeccionarJpeg } from "./worker/jpeg.js";'
    'import { readFileSync } from "node:fs";'
    "const entrada = JSON.parse(readFileSync(0, 'utf8'));"
    "console.log(JSON.stringify(entrada.map((b64) => {"
    "  const limpio = limpiarJpeg(new Uint8Array(Buffer.from(b64, 'base64')));"
    "  return limpio === null ? null"
    "    : { bytes: Buffer.from(limpio).toString('base64'), worker: inspeccionarJpeg(limpio) };"
    "})));"
)


@dataclass(frozen=True)
class CleanedJpeg:
    data: bytes
    worker: dict[str, object]


def clean_jpegs(workdir: Path, imagenes: list[bytes]) -> list[CleanedJpeg | None]:
    """Pasa cada JPEG por `limpiarJpeg` del visor y su salida por `inspeccionarJpeg` del Worker."""
    entrada = json.dumps([base64.b64encode(b).decode("ascii") for b in imagenes])
    salida = _node_json(workdir, _LIMPIAR, entrada)
    assert isinstance(salida, list)
    return [
        None if r is None else CleanedJpeg(base64.b64decode(r["bytes"]), dict(r["worker"]))
        for r in salida
    ]


def dump_viewer_contract(workdir: Path) -> dict[str, object]:
    """`CONTRATO_VISOR` de `site/avisos.js` como JSON (CA12 de #369)."""
    guion = (
        'import { CONTRATO_VISOR } from "./avisos.js";console.log(JSON.stringify(CONTRATO_VISOR));'
    )
    salida = _node_json(workdir, guion)
    assert isinstance(salida, dict)
    return salida


def dump_notice_config(workdir: Path, config: Path = SITE / "config.js") -> dict[str, object]:
    """`AVISOS_ABIERTOS`, `AVISOS_TEXTOS_VALIDACION` y `CONFIG.avisos` de un `config.js`."""
    copia = copiar_visor(workdir)
    shutil.copyfile(config, copia / "config.js")
    guion = (
        'import { AVISOS_ABIERTOS, AVISOS_TEXTOS_VALIDACION, CONFIG } from "./config.js";'
        "console.log(JSON.stringify({ abiertos: AVISOS_ABIERTOS,"
        " validacion: AVISOS_TEXTOS_VALIDACION, avisos: CONFIG.avisos }));"
    )
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copia,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    salida: dict[str, object] = json.loads(proceso.stdout)
    return salida


def dump_measurement_config(workdir: Path, config: Path = SITE / "config.js") -> dict[str, object]:
    """`MEDICION_ACTIVA`, `MEDICION_TEXTOS_VALIDACION` y `CONFIG.medicion` de un `config.js`
    (historia #480)."""
    copia = copiar_visor(workdir)
    shutil.copyfile(config, copia / "config.js")
    guion = (
        'import { MEDICION_ACTIVA, MEDICION_TEXTOS_VALIDACION, CONFIG } from "./config.js";'
        "console.log(JSON.stringify({ activa: MEDICION_ACTIVA,"
        " validacion: MEDICION_TEXTOS_VALIDACION, medicion: CONFIG.medicion }));"
    )
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", guion],
        capture_output=True,
        text=True,
        cwd=copia,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    salida: dict[str, object] = json.loads(proceso.stdout)
    return salida


def assert_node_tests_pass(pattern: str, workdir: Path, minimum: int = 1) -> NodeResult:
    """Exige que haya al menos `minimum` tests que casen y que ninguno falle."""
    resultado = run_node_tests(pattern, workdir)
    assert resultado.returncode == 0 and resultado.failed == 0, resultado.output
    assert resultado.passed >= minimum, (
        f"solo {resultado.passed} tests casan con {pattern!r} (mínimo {minimum}):\n"
        f"{resultado.output}"
    )
    return resultado


def volcar_base(workdir: Path) -> dict[str, object]:
    """`BASE` de `site/estilos-capas.js` como JSON (historia #166, CA2), sin tocar `site/`."""
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    copia = workdir / "base"
    copia.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SITE / "estilos-capas.js", copia / "estilos-capas.js")
    (copia / "package.json").write_text(json.dumps({"type": "module"}), encoding="utf-8")
    proceso = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            'import { BASE } from "./estilos-capas.js"; console.log(JSON.stringify(BASE));',
        ],
        capture_output=True,
        text=True,
        cwd=copia,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    base: dict[str, object] = json.loads(proceso.stdout)
    return base
