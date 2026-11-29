// Tests del receptor de avisos (historia #368). Sin red: `fetch` global prohibido, dobles de R2
// y de Turnstile, JPEG sintéticos. Los nombres `H368 CA<n>: …` los filtra
// `tests/acceptance/test_historia_368.py`; los `unidad: …`, `tests/infra/test_avisos_worker.py`.

import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { CODIGO_RE, CONTRATO, generarCodigo, validarAviso } from "../src/contrato.js";
import { inspeccionarJpeg } from "../src/jpeg.js";
import { crearVerificador, URL_SITEVERIFY } from "../src/turnstile.js";
import { huellaIp } from "../src/limite.js";
import { ERRORES } from "../src/respuestas.js";
import {
  CAPA_GRATUITA_BYTES,
  PLAZOS_DIAS,
  RESERVA_PUBLICADAS_BYTES,
  RETRASO_BORRADO_DIAS,
  UMBRAL_AVISO,
} from "../src/plazos.js";
import { manejar, TOPE_ENVIO } from "../src/manejador.js";
import { frontera, leerMultipart } from "../src/multipart.js";
import worker from "../src/worker.js";
import { crearBucketMemoria, crearFetchFalso, crearTurnstileFalso } from "./dobles.mjs";
import {
  APP0_JFIF_MINIATURA,
  APP0_JFXX,
  APP13_IPTC,
  APP14_ADOBE,
  APP1_EXIF,
  APP1_XMP,
  APP2_ICC,
  COM,
  construirJpeg,
  PNG,
  segmento,
} from "./jpeg-sintetico.mjs";

const RAIZ = fileURLToPath(new URL("..", import.meta.url));
const ORIGEN = "https://pasocomun.org";
const IP = "203.0.113.77";
const AHORA = new Date("2026-11-29T10:00:00Z");
const DIA = "2026-11-29";
const SECRETO_LIMITE = "secreto-de-prueba-del-limite";

const ENV = Object.freeze({
  ORIGEN_PERMITIDO: ORIGEN,
  HOSTNAME_TURNSTILE: "pasocomun.org",
  ACCION_TURNSTILE: "aviso",
  LIMITE_DIARIO_IP: "10",
  LIMITE_DIARIO_TOTAL: "30",
  TURNSTILE_SECRETO: "secreto-turnstile",
  LIMITE_SECRETO: SECRETO_LIMITE,
});

let fetchOriginal;
before(() => {
  fetchOriginal = globalThis.fetch;
  globalThis.fetch = () => {
    throw new Error("los tests del Worker no usan la red");
  };
});
after(() => {
  globalThis.fetch = fetchOriginal;
});

function azarDeterminista(semilla = 1) {
  let estado = semilla;
  return (n) => {
    const bytes = new Uint8Array(n);
    for (let i = 0; i < n; i += 1) {
      estado = (estado * 1103515245 + 12345) & 0x7fffffff;
      bytes[i] = estado & 0xff;
    }
    return bytes;
  };
}

function avisoValido(cambios = {}) {
  const base = {
    contrato: "aviso@1",
    municipio: "28043",
    capa: "candidatos",
    trail_public_id: "0123456789abcdef",
    sentido: "confirma",
    mes_visita: "2026-11",
    mayor_14: true,
    turnstile: "token-de-prueba",
  };
  const aviso = { ...base, ...cambios };
  for (const [clave, valor] of Object.entries(cambios)) {
    if (valor === undefined) delete aviso[clave];
  }
  return aviso;
}

const FOTO = construirJpeg();

// Construye la petición como la enviaría el navegador, con su Content-Length.
async function peticion({
  aviso = avisoValido(),
  avisoTexto = null,
  fotos = [FOTO],
  nombreFoto = "foto.jpg",
  tipoFoto = "image/jpeg",
  partesExtra = [],
  origen = ORIGEN,
  ip = IP,
  ruta = "/avisos",
  metodo = "POST",
  tipo = null,
  longitud = null,
  sinLongitud = false,
} = {}) {
  const url = `https://paso-comun-avisos.example.workers.dev${ruta}`;
  const cabeceras = new Headers();
  if (origen !== null) cabeceras.set("Origin", origen);
  if (ip !== null) cabeceras.set("CF-Connecting-IP", ip);
  if (metodo !== "POST") return new Request(url, { method: metodo, headers: cabeceras });
  const formulario = new FormData();
  formulario.append("aviso", avisoTexto ?? JSON.stringify(aviso));
  for (const foto of fotos) {
    formulario.append("foto", new Blob([foto], { type: tipoFoto }), nombreFoto);
  }
  for (const [nombre, valor, fichero] of partesExtra) {
    if (fichero) formulario.append(nombre, new Blob([valor]), fichero);
    else formulario.append(nombre, valor);
  }
  const serializada = new Request(url, { method: "POST", body: formulario });
  const cuerpo = new Uint8Array(await serializada.arrayBuffer());
  cabeceras.set("Content-Type", tipo ?? serializada.headers.get("Content-Type"));
  if (!sinLongitud) cabeceras.set("Content-Length", String(longitud ?? cuerpo.length));
  return new Request(url, { method: "POST", headers: cabeceras, body: cuerpo });
}

async function enviar(opciones = {}, { bucket, turnstile, aleatorio, env } = {}) {
  const b = bucket ?? crearBucketMemoria();
  const verificar = turnstile ?? crearTurnstileFalso("ok");
  const conTraza = async (token) => {
    b.operaciones.push({ op: "turnstile" });
    return verificar(token);
  };
  const respuesta = await manejar(
    await peticion(opciones),
    { ...ENV, ...(env ?? {}), PENDIENTES: b },
    { verificarTurnstile: conTraza, ahora: () => AHORA, aleatorio: aleatorio ?? azarDeterminista() },
  );
  const texto = await respuesta.text();
  return {
    respuesta,
    estado: respuesta.status,
    texto,
    cuerpo: texto ? JSON.parse(texto) : null,
    bucket: b,
    turnstile: verificar,
  };
}

function escrituras(bucket) {
  return bucket.operaciones.filter((o) => o.op === "put" || o.op === "delete");
}

function operacionesR2(bucket) {
  return bucket.operaciones.filter((o) => o.op !== "turnstile");
}

// ---------------------------------------------------------------- CA1

test("H368 CA1: un envío válido con dos fotos responde 201 con un código que genera el Worker", async () => {
  const r = await enviar({ fotos: [FOTO, construirJpeg({ ancho: 800, alto: 1600 })] });
  assert.equal(r.estado, 201);
  assert.deepEqual(Object.keys(r.cuerpo), ["codigo"]);
  assert.match(r.cuerpo.codigo, CODIGO_RE);
  const c = r.cuerpo.codigo;
  assert.deepEqual([...r.bucket.objetos.keys()].filter((k) => k.startsWith("pendientes/")).sort(), [
    `pendientes/${c}/aviso.json`,
    `pendientes/${c}/foto-1.jpg`,
    `pendientes/${c}/foto-2.jpg`,
  ]);
  const aviso = JSON.parse(r.bucket.texto(`pendientes/${c}/aviso.json`));
  assert.deepEqual(Object.keys(aviso).sort(), [
    "capa", "codigo", "contrato", "fotos", "mayor_14", "mes_visita", "municipio", "punto",
    "recibido", "sentido", "tiene_contacto", "trail_public_id",
  ]);
  assert.equal(aviso.codigo, c);
  assert.equal(aviso.recibido, "2026-11-29T10:00:00Z");
  assert.equal(aviso.punto, null);
  assert.equal(aviso.tiene_contacto, false);
  assert.deepEqual(aviso.fotos.map((f) => [f.nombre, f.ancho, f.alto]), [
    ["foto-1.jpg", 1200, 900],
    ["foto-2.jpg", 800, 1600],
  ]);
  assert.equal(aviso.fotos[0].bytes, FOTO.length);
  assert.match(aviso.fotos[0].sha256, /^[0-9a-f]{64}$/);
  assert.deepEqual(new Uint8Array(r.bucket.objetos.get(`pendientes/${c}/foto-1.jpg`)), FOTO);
  const opciones = r.bucket.opciones.get(`pendientes/${c}/foto-1.jpg`);
  assert.equal(opciones.sha256, aviso.fotos[0].sha256);
  assert.equal(opciones.httpMetadata.contentType, "image/jpeg");
  assert.equal(opciones.customMetadata, undefined);
});

test("H368 CA1: un envío válido con una foto, correo y punto se guarda bajo su código", async () => {
  const r = await enviar({
    aviso: avisoValido({ correo: "alguien@example.org", punto: [-3.4123456789, 40.1234567891] }),
  });
  assert.equal(r.estado, 201);
  const aviso = JSON.parse(r.bucket.texto(`pendientes/${r.cuerpo.codigo}/aviso.json`));
  assert.deepEqual(aviso.punto, [-3.412346, 40.123457]);
  assert.equal(aviso.tiene_contacto, true);
  assert.equal(aviso.fotos.length, 1);
});

test("H368 CA1: aviso.json es la última escritura del aviso", async () => {
  const r = await enviar({ aviso: avisoValido({ correo: "alguien@example.org" }), fotos: [FOTO, FOTO] });
  const puts = r.bucket.operaciones.filter((o) => o.op === "put").map((o) => o.clave);
  const c = r.cuerpo.codigo;
  assert.deepEqual(puts.slice(0, 4), [
    `pendientes/${c}/foto-1.jpg`,
    `pendientes/${c}/foto-2.jpg`,
    `contacto/${c}.json`,
    `pendientes/${c}/aviso.json`,
  ]);
});

test("H368 CA1: sin token de Turnstile válido responde 403 sin tocar R2", async () => {
  const r = await enviar({}, { turnstile: crearTurnstileFalso("rechazado") });
  assert.equal(r.estado, 403);
  assert.deepEqual(r.cuerpo, { error: "verificacion_fallida" });
  assert.deepEqual(operacionesR2(r.bucket), []);
  assert.deepEqual(r.turnstile.tokens, ["token-de-prueba"]);
});

test("H368 CA1: Turnstile da ok solo con success, hostname y action configurados", async () => {
  const casos = [
    [{ success: true, hostname: "pasocomun.org", action: "aviso" }, "ok"],
    [{ success: true, hostname: "otro.example", action: "aviso" }, "rechazado"],
    [{ success: true, hostname: "pasocomun.org", action: "otra" }, "rechazado"],
    [{ success: true, hostname: "pasocomun.org" }, "rechazado"],
    [{ success: false, hostname: "pasocomun.org", action: "aviso" }, "rechazado"],
    [{ success: "true", hostname: "pasocomun.org", action: "aviso" }, "rechazado"],
  ];
  for (const [datos, esperado] of casos) {
    const pedir = crearFetchFalso(async () => Response.json(datos));
    const verificar = crearVerificador(pedir, "secreto", { hostname: "pasocomun.org", accion: "aviso" });
    assert.equal(await verificar("tok"), esperado, JSON.stringify(datos));
  }
});

test("H368 CA1: Turnstile se verifica en siteverify sin enviar la IP y con idempotency_key", async () => {
  const pedir = crearFetchFalso(async () =>
    Response.json({ success: true, hostname: "pasocomun.org", action: "aviso" }),
  );
  const verificar = crearVerificador(
    pedir,
    "secreto",
    { hostname: "pasocomun.org", accion: "aviso" },
    () => "11111111-2222-4333-8444-555555555555",
  );
  await verificar("tok");
  assert.equal(pedir.peticiones.length, 1);
  const { url, opciones } = pedir.peticiones[0];
  assert.equal(url, URL_SITEVERIFY);
  assert.equal(url, "https://challenges.cloudflare.com/turnstile/v0/siteverify");
  assert.equal(opciones.method, "POST");
  const cuerpo = new URLSearchParams(opciones.body.toString());
  assert.deepEqual([...cuerpo.keys()].sort(), ["idempotency_key", "response", "secret"]);
  assert.equal(cuerpo.get("response"), "tok");
  assert.equal(cuerpo.get("idempotency_key"), "11111111-2222-4333-8444-555555555555");
});

test("H368 CA1: Turnstile caído (red o no 200) responde 503 sin tocar R2", async () => {
  for (const responder of [
    async () => {
      throw new Error("red");
    },
    async () => new Response("x", { status: 500 }),
    async () => new Response("no es json", { status: 200 }),
  ]) {
    const verificar = crearVerificador(crearFetchFalso(responder), "s", {
      hostname: "pasocomun.org",
      accion: "aviso",
    });
    assert.equal(await verificar("tok"), "caido");
  }
  const r = await enviar({}, { turnstile: crearTurnstileFalso("caido") });
  assert.equal(r.estado, 503);
  assert.deepEqual(r.cuerpo, { error: "no_disponible" });
  assert.deepEqual(operacionesR2(r.bucket), []);
});

test("H368 CA1: si el código ya existe se genera otro, y tras 3 colisiones responde 503", async () => {
  const primero = generarCodigo(azarDeterminista(7));
  const ocupado = crearBucketMemoria({ previos: { [`pendientes/${primero}/aviso.json`]: "{}" } });
  const r = await enviar({}, { bucket: ocupado, aleatorio: azarDeterminista(7) });
  assert.equal(r.estado, 201);
  assert.notEqual(r.cuerpo.codigo, primero);

  const repetido = () => azarDeterminista(9)(12);
  const fijo = generarCodigo(repetido);
  const lleno = crearBucketMemoria({ previos: { [`pendientes/${fijo}/aviso.json`]: "{}" } });
  const r2 = await enviar({}, { bucket: lleno, aleatorio: repetido });
  assert.equal(r2.estado, 503);
  assert.equal(lleno.operaciones.filter((o) => o.op === "head").length, 3);
  assert.equal(escrituras(lleno).length, 0);
});

test("H368 CA1: la composition root usa el fetch real y sin red responde 503", async () => {
  const bucket = crearBucketMemoria();
  const respuesta = await worker.fetch(await peticion(), { ...ENV, PENDIENTES: bucket });
  assert.equal(respuesta.status, 503);
  assert.deepEqual(await respuesta.json(), { error: "no_disponible" });
  assert.deepEqual(bucket.operaciones, []);
});

// ---------------------------------------------------------------- CA2

const PROHIBIDAS = [
  ["APP1 Exif", construirJpeg({ extras: [APP1_EXIF] })],
  ["APP1 XMP", construirJpeg({ extras: [APP1_XMP] })],
  ["APP2 ICC", construirJpeg({ extras: [APP2_ICC] })],
  ["APP13 IPTC", construirJpeg({ extras: [APP13_IPTC] })],
  ["APP14 Adobe", construirJpeg({ extras: [APP14_ADOBE] })],
  ["COM", construirJpeg({ extras: [COM] })],
  ["JFIF con miniatura", construirJpeg({ app0: APP0_JFIF_MINIATURA })],
  ["JFXX", construirJpeg({ extras: [APP0_JFXX] })],
  ["APP1 entre dos SOS de un progresivo", construirJpeg({ sofMarcador: 0xc2, barridos: 3, entreBarridos: APP1_EXIF })],
  ["un byte tras el EOI", construirJpeg({ trasEoi: [0x00] })],
  ["sin EOI", construirJpeg({ sinEoi: true })],
  ["longitud que se sale", Uint8Array.from([0xff, 0xd8, 0xff, 0xdb, 0x10, 0x00, 0, 1, 2])],
  ["PNG", PNG],
  ["1.000.001 bytes", construirJpeg({ total: 1_000_001 })],
  ["1601 px de lado largo", construirJpeg({ ancho: 1601, alto: 900 })],
  ["SOF3", construirJpeg({ sofMarcador: 0xc3 })],
  ["dos SOI", construirJpeg({ dosSoi: true })],
  ["lado de 0 px", construirJpeg({ ancho: 0 })],
];

for (const [caso, bytes] of PROHIBIDAS) {
  test(`H368 CA2: rechaza ${caso}`, () => {
    assert.deepEqual(inspeccionarJpeg(bytes), { ok: false });
  });
}

const ADMITIDAS = [
  ["JFIF mínimo", construirJpeg(), 1200, 900],
  ["sin APP0", construirJpeg({ app0: null }), 1200, 900],
  ["progresivo con tres SOS", construirJpeg({ sofMarcador: 0xc2, barridos: 3 }), 1200, 900],
  ["RST en los datos", construirJpeg({ rst: true, bytesEntropia: 4000 }), 1200, 900],
  ["relleno FF FF", construirJpeg({ relleno: true }), 1200, 900],
  ["1.000.000 bytes y 1600 px", construirJpeg({ total: 1_000_000, ancho: 1600, alto: 1200 }), 1600, 1200],
];

for (const [caso, bytes, ancho, alto] of ADMITIDAS) {
  test(`H368 CA2: admite ${caso}`, () => {
    assert.deepEqual(inspeccionarJpeg(bytes), { ok: true, ancho, alto });
  });
}

test("H368 CA2: una foto con EXIF rechaza el envío entero sin guardar nada", async () => {
  const r = await enviar({ fotos: [FOTO, construirJpeg({ extras: [APP1_EXIF] })] });
  assert.equal(r.estado, 400);
  assert.deepEqual(r.cuerpo, { error: "foto_no_valida" });
  assert.deepEqual(r.bucket.operaciones, []);
});

test("H368 CA2: un PNG con Content-Type image/jpeg y nombre .jpg se rechaza", async () => {
  const r = await enviar({ fotos: [PNG], nombreFoto: "foto.jpg", tipoFoto: "image/jpeg" });
  assert.equal(r.estado, 400);
  assert.deepEqual(r.cuerpo, { error: "foto_no_valida" });
  assert.deepEqual(r.bucket.operaciones, []);
});

test("H368 CA2: la comprobación no depende del nombre ni del Content-Type de la parte", async () => {
  const r = await enviar({ fotos: [FOTO], nombreFoto: "dibujo.png", tipoFoto: "image/png" });
  assert.equal(r.estado, 201);
});

test("H368 CA2: una foto de más de 1.000.000 bytes rechaza el envío", async () => {
  const r = await enviar({ fotos: [construirJpeg({ total: 1_000_001 })] });
  assert.equal(r.estado, 400);
  assert.deepEqual(r.cuerpo, { error: "foto_no_valida" });
  assert.deepEqual(r.bucket.operaciones, []);
});

// ---------------------------------------------------------------- CA3

const FUERA_DE_CONTRATO = [
  ["nombre", { nombre: "Ana" }],
  ["teléfono", { telefono: "600000000" }],
  ["texto libre", { texto: "hay una cadena" }],
  ["GPS", { gps: [40.1, -3.4] }],
  ["referencia catastral", { referencia_catastral: "28043A00100001" }],
  ["dato de quien posee la finca", { titular: "X" }],
  ["notice_code", { notice_code: "AAAA-BBBB-CCCC" }],
  ["clave no listada", { otra: 1 }],
  ["punto como objeto anidado", { punto: { lon: -3.4, lat: 40.1 } }],
  ["punto con un tercer valor", { punto: [-3.4, 40.1, 7] }],
  ["punto con un objeto dentro", { punto: [-3.4, { lat: 40.1 }] }],
  ["un valor null", { correo: null }],
];

const FORMAS_INVALIDAS = [
  ["contrato", { contrato: "aviso@2" }],
  ["municipio corto", { municipio: "2804" }],
  ["municipio numérico", { municipio: 28043 }],
  ["capa", { capa: "vias_pecuarias" }],
  ["trail_public_id en mayúsculas", { trail_public_id: "0123456789ABCDEF" }],
  ["trail_public_id con sufijo -0", { trail_public_id: "0123456789abcdef-0" }],
  ["sentido", { sentido: "quizá" }],
  ["mes con día", { mes_visita: "2026-11-02" }],
  ["mes 13", { mes_visita: "2026-13" }],
  ["mes anterior a 2000", { mes_visita: "1999-12" }],
  ["mes futuro", { mes_visita: "2027-01" }],
  ["mayor_14 false", { mayor_14: false }],
  ["mayor_14 como texto", { mayor_14: "true" }],
  ["sin mayor_14", { mayor_14: undefined }],
  ["turnstile vacío", { turnstile: "" }],
  ["turnstile de 2049", { turnstile: "x".repeat(2049) }],
  ["correo sin arroba", { correo: "alguien.example.org" }],
  ["correo con espacio", { correo: "al guien@example.org" }],
  ["correo no ASCII", { correo: "año@example.org" }],
  ["correo de 255", { correo: `${"a".repeat(64)}@${"b".repeat(186)}.org` }],
  ["punto fuera de España", { punto: [10, 40] }],
  ["punto con null", { punto: [null, 40] }],
  ["punto como texto", { punto: ["-3.4", "40.1"] }],
];

for (const [caso, cambios] of [...FUERA_DE_CONTRATO, ...FORMAS_INVALIDAS]) {
  test(`H368 CA3: rechaza ${caso}`, async () => {
    assert.deepEqual(validarAviso(avisoValido(cambios), AHORA), { ok: false });
    const r = await enviar({ aviso: avisoValido(cambios) });
    assert.equal(r.estado, 400);
    assert.deepEqual(r.cuerpo, { error: "fuera_de_contrato" });
    assert.deepEqual(r.bucket.operaciones, []);
  });
}

const PARTES_INVALIDAS = [
  ["una parte de más", { partesExtra: [["nombre", "Ana"]] }],
  ["tres fotos", { fotos: [FOTO, FOTO, FOTO] }],
  ["ninguna foto", { fotos: [] }],
  ["dos partes aviso", { partesExtra: [["aviso", JSON.stringify(avisoValido())]] }],
  ["aviso como fichero", { partesExtra: [["aviso", "{}", "aviso.json"]] }],
  ["foto como texto", { fotos: [], partesExtra: [["foto", "no es un fichero"]] }],
  ["JSON roto", { avisoTexto: "{\"contrato\": " }],
  ["JSON que no es objeto", { avisoTexto: "[1, 2]" }],
  // JSON válido y dentro del contrato, pero de más de 4.096 bytes por el espacio final.
  ["aviso de más de 4.096 bytes", { avisoTexto: `${JSON.stringify(avisoValido())}${" ".repeat(4096)}` }],
];

for (const [caso, opciones] of PARTES_INVALIDAS) {
  test(`H368 CA3: rechaza ${caso}`, async () => {
    const r = await enviar(opciones);
    assert.equal(r.estado, 400);
    assert.deepEqual(r.cuerpo, { error: "fuera_de_contrato" });
    assert.deepEqual(r.bucket.operaciones, []);
  });
}

test("H368 CA3: el contacto, si viene, es solo un correo con formato válido", () => {
  const vale = validarAviso(avisoValido({ correo: "alguien+avisos@example.org" }), AHORA);
  assert.equal(vale.ok, true);
  assert.equal(vale.correo, "alguien+avisos@example.org");
  assert.equal(validarAviso(avisoValido({ correo: ["alguien@example.org"] }), AHORA).ok, false);
  assert.equal(validarAviso(avisoValido({ correo: { email: "a@b.es" } }), AHORA).ok, false);
});

test("H368 CA3: el mes de visita admite el mes siguiente solo dentro del margen de 14 h", () => {
  const finDeMes = new Date("2026-11-30T10:00:00Z");
  assert.equal(validarAviso(avisoValido({ mes_visita: "2026-12" }), finDeMes).ok, true);
  assert.equal(validarAviso(avisoValido({ mes_visita: "2026-12" }), AHORA).ok, false);
  assert.equal(validarAviso(avisoValido({ mes_visita: "2000-01" }), AHORA).ok, true);
});

test("H368 CA3: el nombre de fichero de las fotos no se guarda ni se devuelve", async () => {
  const centinela = "IMG_Centinela-Persona-Nombre";
  const r = await enviar({ nombreFoto: `${centinela}.jpg`, aviso: avisoValido({ correo: "a@example.org" }) });
  assert.equal(r.estado, 201);
  assert.ok(!r.texto.includes(centinela));
  for (const [clave, bytes] of r.bucket.objetos) {
    assert.ok(!clave.includes(centinela), clave);
    assert.ok(!new TextDecoder().decode(bytes).includes(centinela), clave);
  }
  for (const opciones of r.bucket.opciones.values()) {
    assert.ok(!JSON.stringify(opciones).includes(centinela));
  }
});

// ---------------------------------------------------------------- CA4

async function huella() {
  return huellaIp(SECRETO_LIMITE, DIA, IP);
}

test("H368 CA4: la huella de la IP es un HMAC-SHA256 con secreto y fecha, recortado a 32", async () => {
  const esperada = createHmac("sha256", SECRETO_LIMITE).update(`${DIA}|${IP}`).digest("hex").slice(0, 32);
  assert.equal(await huella(), esperada);
  assert.notEqual(await huellaIp(SECRETO_LIMITE, "2026-11-30", IP), esperada);
  assert.notEqual(await huellaIp("otro-secreto", DIA, IP), esperada);
});

test("H368 CA4: pasado el límite por IP responde 429 sin escribir", async () => {
  const h = await huella();
  const bucket = crearBucketMemoria({ previos: { [`limite/${DIA}/${h}`]: "10" } });
  const r = await enviar({}, { bucket });
  assert.equal(r.estado, 429);
  assert.deepEqual(r.cuerpo, { error: "limite_diario" });
  assert.deepEqual(escrituras(bucket), []);
});

test("H368 CA4: pasado el límite global responde 429 con el mismo error", async () => {
  const bucket = crearBucketMemoria({ previos: { [`limite/${DIA}/total`]: "30" } });
  const r = await enviar({}, { bucket });
  assert.equal(r.estado, 429);
  const h = await huella();
  const porIp = await enviar({}, { bucket: crearBucketMemoria({ previos: { [`limite/${DIA}/${h}`]: "10" } }) });
  assert.equal(r.texto, porIp.texto);
  assert.deepEqual([...r.respuesta.headers], [...porIp.respuesta.headers]);
  assert.ok(!r.texto.includes(IP) && !r.texto.includes("total") && !r.texto.includes("ip"));
});

test("H368 CA4: por debajo del límite se acepta y se incrementan los dos contadores", async () => {
  const h = await huella();
  const bucket = crearBucketMemoria({ previos: { [`limite/${DIA}/${h}`]: "9", [`limite/${DIA}/total`]: "29" } });
  const r = await enviar({}, { bucket });
  assert.equal(r.estado, 201);
  assert.equal(bucket.texto(`limite/${DIA}/${h}`), "10");
  assert.equal(bucket.texto(`limite/${DIA}/total`), "30");
  const otra = await enviar({}, { bucket });
  assert.equal(otra.estado, 429);
});

test("H368 CA4: la IP no se guarda en claro en ninguna clave ni objeto", async () => {
  const r = await enviar({ aviso: avisoValido({ correo: "a@example.org" }) });
  assert.equal(r.estado, 201);
  const h = await huella();
  const claves = [...r.bucket.objetos.keys()];
  assert.ok(claves.includes(`limite/${DIA}/${h}`));
  for (const clave of claves) {
    assert.ok(!clave.includes(IP), clave);
    const texto = new TextDecoder().decode(r.bucket.objetos.get(clave));
    assert.ok(!texto.includes(IP), clave);
    if (clave.startsWith("pendientes/") || clave.startsWith("contacto/")) {
      assert.ok(!texto.includes(h), clave);
    }
  }
  for (const clave of claves.filter((k) => k.includes(h))) assert.ok(clave.startsWith("limite/"));
});

test("H368 CA4: sin cabecera de IP responde 503 sin escribir", async () => {
  const r = await enviar({ ip: null });
  assert.equal(r.estado, 503);
  assert.deepEqual(escrituras(r.bucket), []);
});

// ---------------------------------------------------------------- CA5

function sumarMeses(fecha, meses) {
  const y = fecha.getUTCFullYear();
  const m = fecha.getUTCMonth() + meses;
  const ultimo = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return new Date(Date.UTC(y, m, Math.min(fecha.getUTCDate(), ultimo)));
}

function minimoDiasTresMeses() {
  let minimo = Infinity;
  for (let t = Date.UTC(2000, 0, 1); t < Date.UTC(2101, 0, 1); t += 86_400_000) {
    const inicio = new Date(t);
    minimo = Math.min(minimo, (sumarMeses(inicio, 3) - inicio) / 86_400_000);
  }
  return minimo;
}

test("H368 CA5: 88 + 1 cabe en el mínimo de días de 3 meses y 119 + 1 en 120", () => {
  assert.deepEqual({ ...PLAZOS_DIAS }, { pendientes: 88, contacto: 119, limite: 1 });
  const minimo = minimoDiasTresMeses();
  assert.equal(minimo, 89);
  assert.ok(PLAZOS_DIAS.pendientes + RETRASO_BORRADO_DIAS <= minimo);
  assert.ok(PLAZOS_DIAS.contacto + RETRASO_BORRADO_DIAS <= 120);
  assert.equal(RETRASO_BORRADO_DIAS, 1);
});

test("H368 CA5: las órdenes de ciclo de vida del README usan PLAZOS_DIAS y la jurisdicción UE", () => {
  const readme = readFileSync(`${RAIZ}README.md`, "utf8");
  const ordenes = readme.split("\n").filter((l) => l.includes("r2 bucket lifecycle add"));
  const vistas = {};
  for (const orden of ordenes) {
    const m = orden.match(/lifecycle add (\S+) (\S+) (\S+)\/ --expire-days (\d+) --jurisdiction eu$/);
    assert.ok(m, orden);
    vistas[m[3]] = Number(m[4]);
  }
  assert.deepEqual(vistas, { ...PLAZOS_DIAS });
});

test("H368 CA5: el contacto se guarda aparte del aviso", async () => {
  const r = await enviar({ aviso: avisoValido({ correo: "contacto@example.org" }) });
  const c = r.cuerpo.codigo;
  const aviso = r.bucket.texto(`pendientes/${c}/aviso.json`);
  assert.ok(!aviso.includes("contacto@example.org"));
  assert.ok(!aviso.includes("correo"));
  assert.deepEqual(JSON.parse(r.bucket.texto(`contacto/${c}.json`)), {
    codigo: c,
    correo: "contacto@example.org",
    recibido: "2026-11-29T10:00:00Z",
  });
  const sin = await enviar();
  assert.ok(![...sin.bucket.objetos.keys()].some((k) => k.startsWith("contacto/")));
});

test("H368 CA5: todas las claves caen bajo un prefijo con regla de ciclo de vida", async () => {
  const r = await enviar({ aviso: avisoValido({ correo: "a@example.org" }), fotos: [FOTO, FOTO] });
  for (const clave of r.bucket.objetos.keys()) {
    assert.ok(Object.keys(PLAZOS_DIAS).some((p) => clave.startsWith(`${p}/`)), clave);
  }
});

// ---------------------------------------------------------------- CA6

test("H368 CA6: si falla una escritura a mitad, borra lo ya escrito de ese código", async () => {
  // Escrituras de un aviso con dos fotos y correo: foto-1, foto-2, contacto, aviso, 2 contadores.
  for (let n = 1; n <= 6; n += 1) {
    const bucket = crearBucketMemoria({ fallarEn: n });
    const r = await enviar({ aviso: avisoValido({ correo: "a@example.org" }), fotos: [FOTO, FOTO] }, { bucket });
    assert.equal(r.estado, 503, `fallo en la escritura ${n}`);
    assert.deepEqual(r.cuerpo, { error: "no_disponible" });
    const quedan = [...bucket.objetos.keys()].filter((k) => !k.startsWith("limite/"));
    assert.deepEqual(quedan, [], `fallo en la escritura ${n}`);
  }
});

test("H368 CA6: un fallo de lectura del bucket o del verificador da un error genérico", async () => {
  const r = await enviar({}, { bucket: crearBucketMemoria({ fallarLecturas: true }) });
  assert.equal(r.estado, 503);
  assert.deepEqual(r.cuerpo, { error: "no_disponible" });
  const roto = async () => {
    throw new Error("token-de-prueba alguien@example.org");
  };
  const r2 = await enviar({ aviso: avisoValido({ correo: "alguien@example.org" }) }, { turnstile: roto });
  assert.equal(r2.estado, 503);
  assert.deepEqual(r2.cuerpo, { error: "no_disponible" });
});

test("H368 CA6: los errores son de una lista cerrada y no repiten nada del envío", async () => {
  const centinela = "centinela-del-envio-368";
  const casos = [
    await enviar({ ruta: "/otra" }),
    await enviar({ metodo: "GET" }),
    await enviar({ origen: "https://otro.example" }),
    await enviar({ tipo: "application/json" }),
    await enviar({ sinLongitud: true }),
    await enviar({ longitud: TOPE_ENVIO + 1 }),
    await enviar({ aviso: avisoValido({ nombre: centinela }) }),
    await enviar({ aviso: avisoValido({ turnstile: centinela }) }, { turnstile: crearTurnstileFalso("rechazado") }),
    await enviar({ fotos: [construirJpeg({ extras: [segmento(0xfe, [...centinela].map((c) => c.charCodeAt(0)))] })] }),
  ];
  const vistos = new Set();
  for (const r of casos) {
    assert.deepEqual(Object.keys(r.cuerpo), ["error"]);
    assert.ok(Object.hasOwn(ERRORES, r.cuerpo.error), r.cuerpo.error);
    assert.equal(r.estado, ERRORES[r.cuerpo.error]);
    assert.ok(!r.texto.includes(centinela));
    assert.equal(r.respuesta.headers.get("Cache-Control"), "no-store");
    assert.equal(r.respuesta.headers.get("Access-Control-Allow-Origin"), ORIGEN);
    vistos.add(r.cuerpo.error);
  }
  assert.deepEqual([...vistos].sort(), [
    "falta_longitud", "foto_no_valida", "fuera_de_contrato", "metodo_no_permitido",
    "no_encontrado", "origen_no_permitido", "tipo_no_permitido", "verificacion_fallida",
    "envio_demasiado_grande",
  ].sort());
});

test("H368 CA6: el código no escribe en la consola en ningún camino", async () => {
  const metodos = ["log", "info", "warn", "error", "debug", "trace", "dir", "table"];
  const originales = Object.fromEntries(metodos.map((m) => [m, console[m]]));
  const llamadas = [];
  for (const m of metodos) console[m] = (...args) => llamadas.push([m, args]);
  try {
    await enviar();
    await enviar({ aviso: avisoValido({ correo: "a@example.org" }) }, { bucket: crearBucketMemoria({ fallarEn: 2 }) });
    await enviar({ fotos: [PNG] });
    await enviar({ aviso: avisoValido({ otra: 1 }) });
    await enviar({}, { turnstile: crearTurnstileFalso("caido") });
    await enviar({}, { bucket: crearBucketMemoria({ fallarLecturas: true }) });
  } finally {
    for (const m of metodos) console[m] = originales[m];
  }
  assert.deepEqual(llamadas, []);
});

// ---------------------------------------------------------------- CA7

test("H368 CA7: el peor caso de CA2 (dos fotos de 1.000.000 bytes densas en FF 00) se admite", () => {
  const peor = construirJpeg({ total: 1_000_000, denso: true, ancho: 1600, alto: 1200 });
  assert.equal(peor.length, 1_000_000);
  assert.deepEqual(inspeccionarJpeg(peor), { ok: true, ancho: 1600, alto: 1200 });
});

// ---------------------------------------------------------------- CA8

test("H368 CA8: los tests no usan el fetch global", async () => {
  assert.throws(() => globalThis.fetch("https://example.org"), /no usan la red/);
  const r = await enviar();
  assert.equal(r.estado, 201);
});

// ---------------------------------------------------------------- CA9

const RECHAZOS = [
  ["Turnstile rechazado", {}, { turnstile: "rechazado" }],
  ["Turnstile caído", {}, { turnstile: "caido" }],
  ["foto con EXIF", { fotos: [construirJpeg({ extras: [APP1_EXIF] })] }, {}],
  ["PNG", { fotos: [PNG] }, {}],
  ["foto de 1601 px", { fotos: [construirJpeg({ ancho: 1601 })] }, {}],
  ["campo fuera de contrato", { aviso: avisoValido({ telefono: "600" }) }, {}],
  ["parte de más", { partesExtra: [["nombre", "Ana"]] }, {}],
  ["valor inválido", { aviso: avisoValido({ municipio: "x" }) }, {}],
  ["origen no permitido", { origen: "https://otro.example" }, {}],
  ["sin Content-Length", { sinLongitud: true }, {}],
];

for (const [caso, opciones, { turnstile }] of RECHAZOS) {
  test(`H368 CA9: ${caso} no hace ninguna operación de R2`, async () => {
    const r = await enviar(opciones, turnstile ? { turnstile: crearTurnstileFalso(turnstile) } : {});
    assert.ok(r.estado >= 400);
    assert.deepEqual(operacionesR2(r.bucket), []);
  });
}

test("H368 CA9: el límite diario solo lee, y solo después de Turnstile", async () => {
  const bucket = crearBucketMemoria({ previos: { [`limite/${DIA}/total`]: "30" } });
  const r = await enviar({}, { bucket });
  assert.equal(r.estado, 429);
  assert.deepEqual(escrituras(bucket), []);
  assert.equal(bucket.operaciones[0].op, "turnstile");
  assert.ok(bucket.operaciones.slice(1).every((o) => o.op === "get"));
});

test("H368 CA9: en un envío aceptado la primera operación de R2 va tras Turnstile", async () => {
  const r = await enviar();
  assert.equal(r.estado, 201);
  assert.equal(r.bucket.operaciones[0].op, "turnstile");
  assert.ok(r.bucket.operaciones.length > 1);
});

// ---------------------------------------------------------------- CA10

function limitesTotales(toml) {
  return [...toml.matchAll(/^LIMITE_DIARIO_TOTAL\s*=\s*"(\d+)"\s*$/gm)].map((m) => Number(m[1]));
}

test("H368 CA10: el almacenamiento de pendientes cabe en el 80 % menos la reserva", () => {
  const toml = readFileSync(`${RAIZ}wrangler.toml`, "utf8");
  const totales = limitesTotales(toml);
  assert.ok(totales.length >= 1);
  const total = Math.max(...totales);
  const porAviso = CONTRATO.partes.foto_max * CONTRATO.tope_foto_bytes + CONTRATO.tope_aviso_bytes;
  assert.equal(porAviso, 2_004_096);
  const dias = PLAZOS_DIAS.pendientes + RETRASO_BORRADO_DIAS;
  const maximo = total * porAviso * dias;
  const disponible = UMBRAL_AVISO * CAPA_GRATUITA_BYTES - RESERVA_PUBLICADAS_BYTES;
  assert.equal(CAPA_GRATUITA_BYTES, 10 * 1e9);
  assert.equal(UMBRAL_AVISO, 0.8);
  assert.ok(maximo <= disponible, `${maximo} > ${disponible}`);
});

test("H368 CA10: la cuenta falla si se sube el límite total o el tope de foto", () => {
  const porAviso = (tope) => CONTRATO.partes.foto_max * tope + CONTRATO.tope_aviso_bytes;
  const disponible = UMBRAL_AVISO * CAPA_GRATUITA_BYTES - RESERVA_PUBLICADAS_BYTES;
  const dias = PLAZOS_DIAS.pendientes + RETRASO_BORRADO_DIAS;
  assert.ok(31 * porAviso(CONTRATO.tope_foto_bytes) * dias > disponible);
  assert.ok(30 * porAviso(1_100_000) * dias > disponible);
});

// ---------------------------------------------------------------- unidades

test("unidad: generarCodigo usa el alfabeto Crockford en tres grupos", () => {
  const codigo = generarCodigo(() => Uint8Array.from([0, 1, 2, 31, 32, 63, 255, 128, 10, 20, 30, 17]));
  assert.equal(codigo, "012Z-0ZZ0-AMYH");
  assert.match(codigo, CODIGO_RE);
  assert.equal(CONTRATO.codigo_re, CODIGO_RE.source);
});

test("unidad: CONTRATO está congelado", () => {
  assert.ok(Object.isFrozen(CONTRATO));
  assert.ok(Object.isFrozen(CONTRATO.obligatorias));
  assert.throws(() => {
    CONTRATO.capas.push("otra");
  });
});

test("unidad: OPTIONS es el preflight CORS solo para el origen permitido", async () => {
  const ok = await enviar({ metodo: "OPTIONS" });
  assert.equal(ok.estado, 204);
  assert.equal(ok.respuesta.headers.get("Access-Control-Allow-Origin"), ORIGEN);
  assert.equal(ok.respuesta.headers.get("Access-Control-Allow-Methods"), "POST");
  assert.equal(ok.respuesta.headers.get("Access-Control-Allow-Headers"), "Content-Type");
  const no = await enviar({ metodo: "OPTIONS", origen: "https://otro.example" });
  assert.equal(no.estado, 403);
  assert.deepEqual(ok.bucket.operaciones, []);
});

test("unidad: un cuerpo mayor que el tope se corta aunque el Content-Length mienta", async () => {
  const grande = construirJpeg({ total: 1_000_000 });
  const r = await enviar({ fotos: [grande, grande, construirJpeg({ total: 200_000 })], longitud: 1000 });
  assert.equal(r.estado, 413);
  assert.deepEqual(r.bucket.operaciones, []);
});

function crudo(texto) {
  return Uint8Array.from([...texto].map((c) => c.charCodeAt(0)));
}

const TIPO_B = "multipart/form-data; boundary=XyZ";
const PARTE_AVISO = '--XyZ\r\nContent-Disposition: form-data; name="aviso"\r\n\r\n{}\r\n';
const PARTE_FOTO =
  '--XyZ\r\nContent-Disposition: form-data; name="foto"; filename="a.jpg"\r\n' +
  "Content-Type: image/jpeg\r\n\r\nABC\r\n";

test("unidad: leerMultipart lee lo que emite un navegador, como vistas del cuerpo", () => {
  const cuerpo = crudo(`${PARTE_AVISO}${PARTE_FOTO}--XyZ--\r\n`);
  const partes = leerMultipart(cuerpo, TIPO_B);
  assert.deepEqual(
    partes.map((p) => [p.nombre, p.fichero, new TextDecoder().decode(p.datos)]),
    [["aviso", false, "{}"], ["foto", true, "ABC"]],
  );
  assert.equal(partes[1].datos.buffer, cuerpo.buffer);
  assert.equal(frontera('multipart/form-data; boundary="a b"'), "a b");
  assert.equal(frontera("multipart/form-data"), null);
  assert.equal(frontera("text/plain; boundary=XyZ"), null);
});

const MULTIPART_INVALIDOS = [
  ["preámbulo", `basura\r\n${PARTE_AVISO}--XyZ--`],
  ["epílogo", `${PARTE_AVISO}--XyZ--\r\nbasura`],
  ["sin cierre", PARTE_AVISO],
  ["cabecera de más", '--XyZ\r\nContent-Disposition: form-data; name="aviso"\r\nX-Otra: 1\r\n\r\n{}\r\n--XyZ--'],
  ["dos Content-Type", '--XyZ\r\nContent-Disposition: form-data; name="aviso"\r\nContent-Type: a/b\r\nContent-Type: a/b\r\n\r\n{}\r\n--XyZ--'],
  ["sin Content-Disposition", "--XyZ\r\nContent-Type: a/b\r\n\r\n{}\r\n--XyZ--"],
  ["disposición que no es form-data", '--XyZ\r\nContent-Disposition: attachment; name="aviso"\r\n\r\n{}\r\n--XyZ--'],
  ["nombre de parte no admitido", '--XyZ\r\nContent-Disposition: form-data; name="nombre"\r\n\r\nAna\r\n--XyZ--'],
  ["frontera que no casa", '--Otra\r\nContent-Disposition: form-data; name="aviso"\r\n\r\n{}\r\n--Otra--'],
];

for (const [caso, texto] of MULTIPART_INVALIDOS) {
  test(`unidad: leerMultipart rechaza ${caso}`, () => {
    assert.equal(leerMultipart(crudo(texto), TIPO_B), null);
  });
}

test("unidad: una foto sin filename o un aviso con filename se rechazan en el manejador", async () => {
  const cuerpos = [
    `${PARTE_AVISO}--XyZ\r\nContent-Disposition: form-data; name="foto"\r\n\r\nABC\r\n--XyZ--`,
    `--XyZ\r\nContent-Disposition: form-data; name="aviso"; filename="a.json"\r\n\r\n{}\r\n${PARTE_FOTO}--XyZ--`,
  ];
  for (const texto of cuerpos) {
    const cuerpo = crudo(texto);
    const bucket = crearBucketMemoria();
    const r = await manejar(
      new Request("https://w.example/avisos", {
        method: "POST",
        headers: { Origin: ORIGEN, "Content-Type": TIPO_B, "Content-Length": String(cuerpo.length) },
        body: cuerpo,
      }),
      { ...ENV, PENDIENTES: bucket },
      { verificarTurnstile: crearTurnstileFalso("ok"), ahora: () => AHORA, aleatorio: azarDeterminista() },
    );
    assert.equal(r.status, 400);
    assert.deepEqual(await r.json(), { error: "fuera_de_contrato" });
    assert.deepEqual(bucket.operaciones, []);
  }
});

test("unidad: un límite mal configurado da 503 sin escribir", async () => {
  const r = await enviar({}, { env: { LIMITE_DIARIO_IP: "diez" } });
  assert.equal(r.estado, 503);
  assert.deepEqual(escrituras(r.bucket), []);
});
