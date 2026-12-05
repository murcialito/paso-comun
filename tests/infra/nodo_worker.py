"""Lanza los tests del receptor de avisos (`infra/avisos-worker/test/*.test.mjs`) con `node --test`.

Historia #368 (ADR 0077), mismo patrón que `tests/site/nodo.py`: si `node` no está en el `PATH`,
el test **falla** con un mensaje claro; no se salta. Los tests de Node no usan la red: sustituyen
el `fetch` global por una función que lanza y usan dobles de R2 y de Turnstile.

Lección de #208: el contador de `node --test` cuenta el fichero como un test que pasa cuando el
patrón no casa con ninguno. Por eso aquí se cuentan los casos por nombre en la salida TAP y los
tests de Python exigen el número exacto de casos de cada criterio.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
WORKER = ROOT / "infra" / "avisos-worker"
TEST_DIR = WORKER / "test"

_OK_RE = re.compile(r"^\s*ok \d+ - (.+?)(?: # (SKIP|TODO).*)?$", re.MULTILINE)
_NOT_OK_RE = re.compile(r"^\s*not ok \d+ - (.+)$", re.MULTILINE)


@dataclass(frozen=True)
class NodeResult:
    returncode: int
    output: str
    passed: tuple[str, ...]
    failed: tuple[str, ...]


def worker_test_files() -> list[Path]:
    return sorted(TEST_DIR.glob("*.test.mjs"))


def run_worker_tests(pattern: str) -> NodeResult:
    """Ejecuta los casos cuyo nombre casa con `pattern` (regex de `--test-name-pattern`)."""
    node = shutil.which("node")
    assert node is not None, (
        "No se encuentra `node` en el PATH: los tests del receptor de avisos (historia #368) lo "
        "necesitan. En CI viene en la imagen ubuntu-latest; en local, instala Node >= 20."
    )
    ficheros = worker_test_files()
    assert ficheros, f"no hay tests de Node en {TEST_DIR}"
    proceso = subprocess.run(
        [
            node,
            "--test",
            "--test-reporter=tap",
            f"--test-name-pattern={pattern}",
            *(str(f) for f in ficheros),
        ],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=180,
        check=False,
    )
    salida = proceso.stdout + proceso.stderr
    nombre = re.compile(pattern)
    passed = tuple(
        m.group(1)
        for m in _OK_RE.finditer(salida)
        if m.group(2) is None and nombre.search(m.group(1))
    )
    failed = tuple(m.group(1) for m in _NOT_OK_RE.finditer(salida))
    return NodeResult(proceso.returncode, salida, passed, failed)


def assert_worker_tests_pass(pattern: str, exact: int) -> NodeResult:
    """Exige que casen exactamente `exact` casos, que pasen todos y que ninguno falle."""
    resultado = run_worker_tests(pattern)
    assert resultado.returncode == 0 and not resultado.failed, resultado.output
    assert len(resultado.passed) == exact, (
        f"{len(resultado.passed)} casos casan con {pattern!r} (se esperaban {exact}):\n"
        + "\n".join(resultado.passed)
    )
    return resultado


_VOLCADO = (
    'import { CONTRATO } from "./src/contrato.js";'
    'import * as plazos from "./src/plazos.js";'
    'import { TOPE_ENVIO } from "./src/manejador.js";'
    "console.log(JSON.stringify({ CONTRATO, ...plazos, TOPE_ENVIO }));"
)


def dump_constants() -> dict[str, Any]:
    """`CONTRATO`, las constantes de `plazos.js` y `TOPE_ENVIO` como JSON (patrón `volcar_base`
    de `tests/site/nodo.py`). #367 y #370 pueden usarlo para comparar su dominio con el contrato."""
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", _VOLCADO],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    constantes: dict[str, Any] = json.loads(proceso.stdout)
    return constantes


_MUESTRAS_JPEG = """
import * as j from "./test/jpeg-sintetico.mjs";
import { inspeccionarJpeg } from "./src/jpeg.js";
const casos = {
  valido: j.construirJpeg(),
  valido_sin_app0: j.construirJpeg({ app0: null }),
  valido_progresivo: j.construirJpeg({ sofMarcador: 0xc2, barridos: 3 }),
  valido_con_rst: j.construirJpeg({ rst: true, bytesEntropia: 600 }),
  valido_con_relleno: j.construirJpeg({ relleno: true }),
  exif: j.construirJpeg({ extras: [j.APP1_EXIF] }),
  xmp: j.construirJpeg({ extras: [j.APP1_XMP] }),
  icc: j.construirJpeg({ extras: [j.APP2_ICC] }),
  iptc: j.construirJpeg({ extras: [j.APP13_IPTC] }),
  adobe_app14: j.construirJpeg({ extras: [j.APP14_ADOBE] }),
  comentario: j.construirJpeg({ extras: [j.COM] }),
  jfif_con_miniatura: j.construirJpeg({ app0: j.APP0_JFIF_MINIATURA }),
  jfxx: j.construirJpeg({ app0: j.APP0_JFXX }),
  exif_entre_barridos: j.construirJpeg({
    sofMarcador: 0xc2, barridos: 3, entreBarridos: j.APP1_EXIF,
  }),
  datos_tras_eoi: j.construirJpeg({ trasEoi: [1, 2, 3] }),
  sin_eoi: j.construirJpeg({ sinEoi: true }),
  dos_soi: j.construirJpeg({ dosSoi: true }),
  sof3: j.construirJpeg({ sofMarcador: 0xc3 }),
  lado_1601: j.construirJpeg({ ancho: 1601, alto: 900 }),
  lado_1600: j.construirJpeg({ ancho: 1600, alto: 1200 }),
  ancho_cero: j.construirJpeg({ ancho: 0 }),
  png: j.PNG,
  diminuto: Uint8Array.from([0xff, 0xd8, 0xff]),
};
const salida = {};
for (const [nombre, bytes] of Object.entries(casos)) {
  const r = inspeccionarJpeg(bytes);
  salida[nombre] = {
    hex: Buffer.from(bytes).toString("hex"),
    ok: r.ok,
    ancho: r.ok ? r.ancho : 0,
    alto: r.ok ? r.alto : 0,
  };
}
console.log(JSON.stringify(salida));
"""


def jpeg_samples() -> dict[str, dict[str, Any]]:
    """Los JPEG sintéticos de `test/jpeg-sintetico.mjs` con lo que dice `inspeccionarJpeg` de
    cada uno (`hex`, `ok`, `ancho`, `alto`). #427 compara `inspect_jpeg` con ello."""
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", _MUESTRAS_JPEG],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    muestras: dict[str, dict[str, Any]] = json.loads(proceso.stdout)
    return muestras


_AVISOS_ESCRITOS = """
import { crearBucketMemoria } from "./test/dobles.mjs";
import * as a from "./src/almacen.js";
const CODIGO = "ABCD-0123-WXYZ";
const foto = (k) => ({ bytes: new Uint8Array(100 + k), ancho: 1600, alto: 1200 + k,
  sha256: String(k).repeat(64).slice(0, 64) });
const variantes = {
  una_foto_sin_punto_sin_contacto: { fotos: [foto(1)], punto: null, correo: null },
  dos_fotos_con_punto_y_contacto: {
    fotos: [foto(1), foto(2)], punto: [-3.412346, 40.123457], correo: "alguien@example.org",
  },
  una_foto_con_punto: { fotos: [foto(3)], punto: [-3.4, 40.1], correo: null },
  dos_fotos_con_contacto: { fotos: [foto(4), foto(5)], punto: null, correo: "a@example.org" },
};
const salida = { claves: {}, avisos: {} };
salida.claves = {
  aviso: a.claveAviso(CODIGO),
  foto1: a.claveFoto(CODIGO, 1),
  foto2: a.claveFoto(CODIGO, 2),
  contacto: a.claveContacto(CODIGO),
  codigo: CODIGO,
};
for (const [nombre, v] of Object.entries(variantes)) {
  const bucket = crearBucketMemoria();
  const aviso = { contrato: "aviso@1", municipio: "28043", capa: "discrepancias",
    trail_public_id: "0123456789abcdef", sentido: "confirma", mes_visita: "2026-11",
    punto: v.punto };
  await a.guardarAviso(bucket, { codigo: CODIGO, aviso, fotos: v.fotos, correo: v.correo,
    recibido: "2026-11-29T10:15:30Z" });
  salida.avisos[nombre] = {
    aviso: bucket.texto(a.claveAviso(CODIGO)),
    contacto: v.correo === null ? null : bucket.texto(a.claveContacto(CODIGO)),
  };
}
console.log(JSON.stringify(salida));
"""


def written_notices() -> dict[str, Any]:
    """Lo que `almacen.js` (`guardarAviso`) escribe de verdad: `aviso.json` y
    `contacto/<código>.json` de varias variantes, y las claves (`claveAviso`, `claveFoto`,
    `claveContacto`) de un código."""
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", _AVISOS_ESCRITOS],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    escritos: dict[str, Any] = json.loads(proceso.stdout)
    return escritos


def _node_json(script: str) -> Any:
    node = shutil.which("node")
    assert node is not None, "No se encuentra `node` en el PATH."
    proceso = subprocess.run(
        [node, "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        cwd=WORKER,
        timeout=60,
        check=False,
    )
    assert proceso.returncode == 0, proceso.stderr
    return json.loads(proceso.stdout)


_VOLCADO_USO = (
    'import { CONTRATO_USO, LIMITE_USO_TRAMO_DIA } from "./src/contrato_uso.js";'
    "console.log(JSON.stringify({ CONTRATO_USO, LIMITE_USO_TRAMO_DIA }));"
)


def dump_usage_constants() -> dict[str, Any]:
    """`CONTRATO_USO` y `LIMITE_USO_TRAMO_DIA` de `contrato_uso.js` (historia #498, ADR 0098) como
    JSON. #500 compara con ello su lector de dominio del aviso de uso."""
    constantes: dict[str, Any] = _node_json(_VOLCADO_USO)
    return constantes


_AVISOS_USO_ESCRITOS = """
import { crearBucketMemoria } from "./test/dobles.mjs";
import { validarAvisoUso } from "./src/contrato_uso.js";
import * as a from "./src/almacen_uso.js";
const CODIGO = "ABCD-0123-WXYZ";
const AHORA = new Date("2026-11-29T10:00:00Z");
const foto = (k) => ({ bytes: new Uint8Array(100 + k), ancho: 1600, alto: 1200 + k,
  sha256: String(k).repeat(64).slice(0, 64) });
const base = { contrato: "aviso_uso@1", municipio: "28043", capa: "discrepancias",
  trail_public_id: "0123456789abcdef", decada_desde: 1970, decada_hasta: 1990,
  modo: ["a_pie"], estado_actual: ["valla"], fotos: [], mayor_14: true,
  consentimiento_cita: false, turnstile: "t" };
const variantes = {
  sin_fotos_sin_contacto: { cambios: {}, fotos: [], correo: null },
  una_foto_con_consentimiento: {
    cambios: { fotos: ["ahora"], consentimiento_cita: true, capa: "candidatos",
      trail_public_id: "fedcba9876543210-2" },
    fotos: [foto(1)], correo: null,
  },
  dos_fotos_con_contacto_y_listas: {
    cambios: { fotos: ["ahora", "antes"], modo: ["vehiculo", "a_pie"],
      estado_actual: ["cartel", "valla"], decada_desde: 1900, decada_hasta: 2020 },
    fotos: [foto(2), foto(3)], correo: "alguien@example.org",
  },
  estado_solo_no_se: {
    cambios: { estado_actual: ["no_se"], modo: ["ganado", "caballo"], decada_desde: 1950,
      decada_hasta: 1950 },
    fotos: [], correo: "a@example.org",
  },
};
const salida = {
  claves: {
    aviso: a.claveAvisoUso(CODIGO),
    foto1: a.claveFotoUso(CODIGO, 1),
    foto2: a.claveFotoUso(CODIGO, 2),
    contacto: a.claveContactoUso(CODIGO),
    codigo: CODIGO,
  },
  avisos: {},
};
for (const [nombre, v] of Object.entries(variantes)) {
  const r = validarAvisoUso({ ...base, ...v.cambios, ...(v.correo ? { correo: v.correo } : {}) },
    AHORA);
  if (!r.ok) throw new Error(`variante no válida: ${nombre}`);
  const bucket = crearBucketMemoria();
  await a.guardarAvisoUso(bucket, { codigo: CODIGO, aviso: r.aviso, fotos: v.fotos,
    correo: r.correo, recibido: "2026-11-29T10:15:30Z" });
  salida.avisos[nombre] = {
    aviso: bucket.texto(a.claveAvisoUso(CODIGO)),
    contacto: r.correo === null ? null : bucket.texto(a.claveContactoUso(CODIGO)),
    claves: [...bucket.objetos.keys()],
  };
}
console.log(JSON.stringify(salida));
"""


def written_usage_notices() -> dict[str, Any]:
    """Lo que `almacen_uso.js` (`guardarAvisoUso`) escribe de verdad (historia #498): por variante,
    `aviso.json`, `contacto/uso/<código>.json` (o `None`) y las claves escritas en orden; y las
    claves (`claveAvisoUso`, `claveFotoUso`, `claveContactoUso`) de un código. Las variantes pasan
    antes por `validarAvisoUso`, como en el receptor."""
    escritos: dict[str, Any] = _node_json(_AVISOS_USO_ESCRITOS)
    return escritos


def source_mentions(prefix: str) -> bool:
    """El prefijo de nombre (p. ej. `H368 CA2:`) aparece en algún `.test.mjs`."""
    return any(prefix in f.read_text(encoding="utf-8") for f in worker_test_files())
