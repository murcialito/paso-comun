// Medida de CPU del peor caso (historia #368, CA7). Se lanza a mano, no es un test:
//   node infra/avisos-worker/medir-cpu.mjs
// Mide con `process.cpuUsage()` (CPU de todo el proceso: incluye los hilos de GC de Node, así
// que sobrestima) dos cosas sobre dos fotos de 1.000.000 bytes con datos de entropía densos en
// FF 00, 200 repeticiones cada una:
//   - pasos 4 a 6: lectura del cuerpo, partes (`leerMultipart`), contrato y fotos;
//   - el código propio de los pasos 5 y 6, sin el lector del cuerpo de Node;
//   - `manejar` entero con dobles de R2 y de Turnstile (añade HMAC, sha256 y escrituras).
// Imprime la mediana y el p99 en ms. El resultado va al ADR 0077 («Medida de CPU»).

import { validarAviso } from "./src/contrato.js";
import { inspeccionarJpeg } from "./src/jpeg.js";
import { manejar } from "./src/manejador.js";
import { leerMultipart } from "./src/multipart.js";
import { crearBucketMemoria, crearTurnstileFalso } from "./test/dobles.mjs";
import { construirJpeg } from "./test/jpeg-sintetico.mjs";

const REPETICIONES = 200;
const AHORA = new Date("2026-11-29T10:00:00Z");
const ORIGEN = "https://pasocomun.org";
const peor = construirJpeg({ total: 1_000_000, denso: true, ancho: 1600, alto: 1200 });

const formulario = new FormData();
formulario.append(
  "aviso",
  JSON.stringify({
    contrato: "aviso@1",
    municipio: "28043",
    capa: "candidatos",
    trail_public_id: "0123456789abcdef",
    sentido: "confirma",
    mes_visita: "2026-11",
    mayor_14: true,
    turnstile: "x".repeat(2048),
    correo: "alguien@example.org",
    punto: [-3.4, 40.1],
  }),
);
formulario.append("foto", new Blob([peor]), "a.jpg");
formulario.append("foto", new Blob([peor]), "b.jpg");
const serializada = new Request("https://w.example/avisos", { method: "POST", body: formulario });
const tipo = serializada.headers.get("Content-Type");
const cuerpo = new Uint8Array(await serializada.arrayBuffer());

function peticion() {
  return new Request("https://w.example/avisos", {
    method: "POST",
    headers: {
      "Content-Type": tipo,
      "Content-Length": String(cuerpo.length),
      Origin: ORIGEN,
      "CF-Connecting-IP": "203.0.113.1",
    },
    body: cuerpo,
  });
}

async function pasos4a6() {
  const p = peticion();
  const antes = process.cpuUsage();
  const lector = p.body.getReader();
  const trozos = [];
  for (;;) {
    const { done, value } = await lector.read();
    if (done) break;
    trozos.push(value);
  }
  const datos = new Uint8Array(trozos.reduce((s, t) => s + t.length, 0));
  let desde = 0;
  for (const t of trozos) {
    datos.set(t, desde);
    desde += t.length;
  }
  const partes = leerMultipart(datos, tipo);
  const aviso = partes.find((x) => x.nombre === "aviso");
  if (!validarAviso(JSON.parse(new TextDecoder().decode(aviso.datos)), AHORA).ok) {
    throw new Error("aviso");
  }
  for (const foto of partes.filter((x) => x.nombre === "foto")) {
    if (!inspeccionarJpeg(foto.datos).ok) throw new Error("foto");
  }
  const gasto = process.cpuUsage(antes);
  return (gasto.user + gasto.system) / 1000;
}

// Solo el código propio de los pasos 5 y 6 (partes, contrato y fotos), sin el lector del
// cuerpo de Node: es lo que no depende del entorno de ejecución.
async function codigoPropio() {
  const antes = process.cpuUsage();
  const partes = leerMultipart(cuerpo, tipo);
  const aviso = partes.find((x) => x.nombre === "aviso");
  if (!validarAviso(JSON.parse(new TextDecoder().decode(aviso.datos)), AHORA).ok) {
    throw new Error("aviso");
  }
  for (const foto of partes.filter((x) => x.nombre === "foto")) {
    if (!inspeccionarJpeg(foto.datos).ok) throw new Error("foto");
  }
  const gasto = process.cpuUsage(antes);
  return (gasto.user + gasto.system) / 1000;
}

let semilla = 0;
async function entero() {
  const p = peticion();
  const env = {
    ORIGEN_PERMITIDO: ORIGEN,
    LIMITE_DIARIO_IP: "999999",
    LIMITE_DIARIO_TOTAL: "999999",
    LIMITE_SECRETO: "s",
    PENDIENTES: crearBucketMemoria(),
  };
  semilla += 1;
  const deps = {
    verificarTurnstile: crearTurnstileFalso("ok"),
    ahora: () => AHORA,
    aleatorio: (n) => new Uint8Array(n).map((_, k) => (k * 7 + semilla) & 0xff),
  };
  const antes = process.cpuUsage();
  const r = await manejar(p, env, deps);
  const gasto = process.cpuUsage(antes);
  if (r.status !== 201) throw new Error(`estado ${r.status}`);
  return (gasto.user + gasto.system) / 1000;
}

async function medir(nombre, f) {
  for (let i = 0; i < 10; i += 1) await f();
  const medidas = [];
  for (let i = 0; i < REPETICIONES; i += 1) medidas.push(await f());
  medidas.sort((a, b) => a - b);
  const mediana = medidas[Math.floor(medidas.length / 2)];
  const p99 = medidas[Math.ceil(medidas.length * 0.99) - 1];
  process.stdout.write(
    `${nombre}: node ${process.version}; ${REPETICIONES} repeticiones; ` +
      `mediana ${mediana.toFixed(2)} ms; p99 ${p99.toFixed(2)} ms\n`,
  );
}

await medir("pasos 4 a 6", pasos4a6);
await medir("código propio (pasos 5 y 6)", codigoPropio);
await medir("manejar entero", entero);
