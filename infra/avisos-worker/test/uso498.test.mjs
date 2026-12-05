// Tests del aviso de uso «aquí se pasaba» (historia #498, ADR 0098). Sin red: `fetch` global
// prohibido, dobles de R2 y de Turnstile, JPEG sintéticos. Los nombres `H498 CA<n>: …` los filtra
// `tests/acceptance/test_historia_498.py` con el número exacto de casos de cada criterio.

import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { createHash, createHmac } from "node:crypto";

import { CODIGO_RE } from "../src/contrato.js";
import {
  CONTRATO_USO,
  decadaActual,
  LIMITE_USO_TRAMO_DIA,
  validarAvisoUso,
} from "../src/contrato_uso.js";
import {
  claveAvisoUso,
  claveContactoUso,
  claveFotoUso,
  guardarAvisoUso,
} from "../src/almacen_uso.js";
import { huellaIp, huellaIpTramo } from "../src/limite.js";
import { PLAZOS_DIAS } from "../src/plazos.js";
import { ERRORES } from "../src/respuestas.js";
import { manejar } from "../src/manejador.js";
import { crearBucketMemoria, crearTurnstileFalso } from "./dobles.mjs";
import { APP1_EXIF, construirJpeg, PNG } from "./jpeg-sintetico.mjs";

const ORIGEN = "https://pasocomun.org";
const IP = "203.0.113.77";
const AHORA = new Date("2026-11-29T10:00:00Z");
const DIA = "2026-11-29";
const SECRETO_LIMITE = "secreto-de-prueba-del-limite";
const CODIGO_FORMA_368 = /^pendientes\/[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}\//;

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

// El primer código que da `azarDeterminista(1)` (el mismo que con `aviso@1`).
const CODIGO_1 = "6000-000R-0000";

function conCambios(base, cambios) {
  const aviso = { ...base, ...cambios };
  for (const [clave, valor] of Object.entries(cambios)) {
    if (valor === undefined) delete aviso[clave];
  }
  return aviso;
}

function usoValido(cambios = {}) {
  return conCambios(
    {
      contrato: "aviso_uso@1",
      municipio: "28043",
      capa: "discrepancias",
      trail_public_id: "0123456789abcdef",
      decada_desde: 1970,
      decada_hasta: 1990,
      modo: ["a_pie"],
      estado_actual: ["valla"],
      fotos: [],
      mayor_14: true,
      consentimiento_cita: false,
      turnstile: "token-de-prueba",
    },
    cambios,
  );
}

function avisoFotoValido(cambios = {}) {
  return conCambios(
    {
      contrato: "aviso@1",
      municipio: "28043",
      capa: "candidatos",
      trail_public_id: "0123456789abcdef",
      sentido: "confirma",
      mes_visita: "2026-11",
      mayor_14: true,
      turnstile: "token-de-prueba",
    },
    cambios,
  );
}

const FOTO = construirJpeg();
const FOTO_B = construirJpeg({ ancho: 800, alto: 1600 });

async function peticion({ aviso = usoValido(), fotos = [], nombreFoto = "recuerdo.jpg", ip = IP } = {}) {
  const url = "https://paso-comun-avisos.example.workers.dev/avisos";
  const formulario = new FormData();
  formulario.append("aviso", JSON.stringify(aviso));
  for (const foto of fotos) {
    formulario.append("foto", new Blob([foto], { type: "image/jpeg" }), nombreFoto);
  }
  const serializada = new Request(url, { method: "POST", body: formulario });
  const cuerpo = new Uint8Array(await serializada.arrayBuffer());
  const cabeceras = new Headers();
  cabeceras.set("Origin", ORIGEN);
  cabeceras.set("CF-Connecting-IP", ip);
  cabeceras.set("Content-Type", serializada.headers.get("Content-Type"));
  cabeceras.set("Content-Length", String(cuerpo.length));
  return new Request(url, { method: "POST", headers: cabeceras, body: cuerpo });
}

async function enviar(opciones = {}, { bucket, turnstile, aleatorio, ahora } = {}) {
  const b = bucket ?? crearBucketMemoria();
  const verificar = turnstile ?? crearTurnstileFalso("ok");
  const conTraza = async (token) => {
    b.operaciones.push({ op: "turnstile" });
    return verificar(token);
  };
  const respuesta = await manejar(
    await peticion(opciones),
    { ...ENV, PENDIENTES: b },
    {
      verificarTurnstile: conTraza,
      ahora: () => ahora ?? AHORA,
      aleatorio: aleatorio ?? azarDeterminista(),
    },
  );
  const texto = await respuesta.text();
  return { respuesta, estado: respuesta.status, texto, cuerpo: texto ? JSON.parse(texto) : null, bucket: b };
}

function operacionesR2(bucket) {
  return bucket.operaciones.filter((o) => o.op !== "turnstile");
}

function hmac16(texto) {
  return createHmac("sha256", SECRETO_LIMITE).update(texto).digest("hex").slice(0, 32);
}

function claveTramo(dia, ip, { municipio = "28043", capa = "discrepancias", trail = "0123456789abcdef" } = {}) {
  return `limite/${dia}/uso/${hmac16(`${dia}|uso|${municipio}|${capa}|${trail}|${ip}`)}`;
}

// Afirma que el envío se rechaza con `codigo`, sin repetir nada y sin tocar R2.
function rechazado(r, codigo, centinelas = []) {
  assert.equal(r.estado, ERRORES[codigo], r.texto);
  assert.deepEqual(r.cuerpo, { error: codigo });
  for (const c of centinelas) assert.ok(!r.texto.includes(String(c)), c);
  assert.deepEqual(r.bucket.operaciones.filter((o) => o.op === "put"), []);
}

// ---------------------------------------------------------------- CA2

test("H498 CA2: el contrato lleva solo las claves cerradas, sin texto libre ni coordenadas", () => {
  assert.equal(CONTRATO_USO.version, "aviso_uso@1");
  assert.deepEqual([...CONTRATO_USO.obligatorias].sort(), [
    "capa", "consentimiento_cita", "contrato", "decada_desde", "decada_hasta", "estado_actual",
    "fotos", "mayor_14", "modo", "municipio", "trail_public_id", "turnstile",
  ]);
  assert.deepEqual([...CONTRATO_USO.opcionales], ["correo"]);
  assert.deepEqual([...CONTRATO_USO.capas], ["discrepancias", "candidatos"]);
  assert.deepEqual([...CONTRATO_USO.modos], ["a_pie", "bici", "caballo", "ganado", "vehiculo"]);
  assert.deepEqual([...CONTRATO_USO.estados], ["valla", "cancela", "cartel", "cultivo", "nada", "no_se"]);
  assert.deepEqual([...CONTRATO_USO.estados_solos], ["nada", "no_se"]);
  assert.deepEqual([...CONTRATO_USO.roles_foto], ["antes", "ahora"]);
  assert.deepEqual({ ...CONTRATO_USO.partes }, { aviso: 1, foto_min: 0, foto_max: 2 });
  assert.equal(CONTRATO_USO.decada_minima, 1900);
  assert.equal(CONTRATO_USO.municipio_re, "^[0-9]{5}$");
  assert.equal(CONTRATO_USO.trail_public_id_re, "^[0-9a-f]{16}(-[1-9][0-9]*)?$");
  assert.ok(Object.isFrozen(CONTRATO_USO) && Object.isFrozen(CONTRATO_USO.obligatorias));
  for (const prohibida of ["punto", "nota", "texto", "sentido", "mes_visita", "coordenadas", "candidate_id", "record_id"]) {
    assert.ok(![...CONTRATO_USO.obligatorias, ...CONTRATO_USO.opcionales].includes(prohibida), prohibida);
  }
});

test("H498 CA2: consentimiento_cita es un booleano estricto independiente del envío", () => {
  for (const valor of [true, false]) {
    const r = validarAvisoUso(usoValido({ consentimiento_cita: valor }), AHORA);
    assert.equal(r.ok, true);
    assert.equal(r.aviso.consentimiento_cita, valor);
  }
  for (const valor of ["true", 1, 0, null, undefined]) {
    assert.deepEqual(validarAvisoUso(usoValido({ consentimiento_cita: valor }), AHORA), { ok: false });
  }
  assert.deepEqual(validarAvisoUso(usoValido({ mayor_14: false }), AHORA), { ok: false });
  assert.deepEqual(validarAvisoUso(usoValido({ mayor_14: undefined }), AHORA), { ok: false });
});

test("H498 CA2: el correo es opcional y con la misma validación que aviso@1", () => {
  const con = validarAvisoUso(usoValido({ correo: "alguien@example.org" }), AHORA);
  assert.equal(con.ok, true);
  assert.equal(con.correo, "alguien@example.org");
  assert.equal(validarAvisoUso(usoValido(), AHORA).correo, null);
  for (const malo of ["sin-arroba", "a b@example.org", "a@b", 7, `${"a".repeat(250)}@example.org`]) {
    assert.deepEqual(validarAvisoUso(usoValido({ correo: malo }), AHORA), { ok: false });
  }
});

// ---------------------------------------------------------------- CA3

test("H498 CA3: un envío válido con dos fotos y correo se guarda en privado y responde solo el código", async () => {
  const r = await enviar({
    aviso: usoValido({ fotos: ["antes", "ahora"], correo: "alguien@example.org", consentimiento_cita: true }),
    fotos: [FOTO, FOTO_B],
  });
  assert.equal(r.estado, 201);
  assert.deepEqual(Object.keys(r.cuerpo), ["codigo"]);
  assert.match(r.cuerpo.codigo, CODIGO_RE);
  const c = r.cuerpo.codigo;
  assert.deepEqual([...r.bucket.objetos.keys()].filter((k) => !k.startsWith("limite/")).sort(), [
    `contacto/uso/${c}.json`,
    `pendientes/uso/${c}/aviso.json`,
    `pendientes/uso/${c}/foto-1.jpg`,
    `pendientes/uso/${c}/foto-2.jpg`,
  ]);
  for (const [k, foto] of [[1, FOTO], [2, FOTO_B]]) {
    const opciones = r.bucket.opciones.get(`pendientes/uso/${c}/foto-${k}.jpg`);
    assert.equal(opciones.sha256, createHash("sha256").update(foto).digest("hex"));
    assert.deepEqual(opciones.httpMetadata, { contentType: "image/jpeg" });
  }
  assert.deepEqual(JSON.parse(r.bucket.texto(`pendientes/uso/${c}/aviso.json`)), {
    contrato: "aviso_uso@1",
    codigo: c,
    recibido: "2026-11-29T10:00:00Z",
    municipio: "28043",
    capa: "discrepancias",
    trail_public_id: "0123456789abcdef",
    decada_desde: 1970,
    decada_hasta: 1990,
    modo: ["a_pie"],
    estado_actual: ["valla"],
    mayor_14: true,
    consentimiento_cita: true,
    fotos: [
      { nombre: "foto-1.jpg", rol: "antes", sha256: createHash("sha256").update(FOTO).digest("hex"), bytes: FOTO.length, ancho: 1200, alto: 900 },
      { nombre: "foto-2.jpg", rol: "ahora", sha256: createHash("sha256").update(FOTO_B).digest("hex"), bytes: FOTO_B.length, ancho: 800, alto: 1600 },
    ],
    tiene_contacto: true,
  });
  assert.deepEqual(JSON.parse(r.bucket.texto(`contacto/uso/${c}.json`)), {
    codigo: c,
    correo: "alguien@example.org",
    recibido: "2026-11-29T10:00:00Z",
  });
});

test("H498 CA3: un envío válido sin fotos (el recuerdo vale sin foto) guarda solo aviso.json", async () => {
  const r = await enviar();
  assert.equal(r.estado, 201);
  const c = r.cuerpo.codigo;
  assert.deepEqual([...r.bucket.objetos.keys()].filter((k) => !k.startsWith("limite/")), [
    `pendientes/uso/${c}/aviso.json`,
  ]);
  const aviso = JSON.parse(r.bucket.texto(`pendientes/uso/${c}/aviso.json`));
  assert.deepEqual(aviso.fotos, []);
  assert.equal(aviso.tiene_contacto, false);
  assert.equal(aviso.consentimiento_cita, false);
});

test("H498 CA3: las fotos pasan por la misma lista blanca de JPEG que aviso@1", async () => {
  const exif = await enviar({ aviso: usoValido({ fotos: ["ahora"] }), fotos: [construirJpeg({ extras: [APP1_EXIF] })] });
  rechazado(exif, "foto_no_valida");
  const grande = await enviar({ aviso: usoValido({ fotos: ["ahora"] }), fotos: [construirJpeg({ ancho: 1601 })] });
  rechazado(grande, "foto_no_valida");
  const una = await enviar({ aviso: usoValido({ fotos: ["ahora"] }), fotos: [FOTO] });
  assert.equal(una.estado, 201);
});

// ---------------------------------------------------------------- CA4

const CENTINELA = "centinela-del-envio-498";

test("H498 CA4: una clave fuera de la lista rechaza el envío con fuera_de_contrato sin repetirla", async () => {
  for (const clave of ["punto", "nota", "texto", "sentido", "mes_visita", "coordenadas", "nombre", CENTINELA]) {
    const valor = clave === "punto" ? [-3.4, 40.1] : CENTINELA;
    const r = await enviar({ aviso: usoValido({ [clave]: valor }) });
    rechazado(r, "fuera_de_contrato", [CENTINELA]);
    assert.deepEqual(operacionesR2(r.bucket), []);
  }
  for (const falta of CONTRATO_USO.obligatorias) {
    const r = await enviar({ aviso: usoValido({ [falta]: undefined }) });
    rechazado(r, "fuera_de_contrato");
  }
});

test("H498 CA4: un valor fuera de los cerrados se rechaza sin repetirlo", async () => {
  const casos = [
    { capa: CENTINELA },
    { municipio: CENTINELA },
    { modo: [CENTINELA] },
    { modo: [] },
    { modo: "a_pie" },
    { modo: ["a_pie", "bici", "caballo", "ganado", "vehiculo", "a_pie"] },
    { estado_actual: [CENTINELA] },
    { estado_actual: [] },
    { estado_actual: ["valla", "cancela", "cartel", "cultivo", "valla"] },
    { fotos: [CENTINELA] },
    { contrato: CENTINELA },
  ];
  for (const cambios of casos) {
    const r = await enviar({ aviso: usoValido(cambios) });
    rechazado(r, "fuera_de_contrato", [CENTINELA]);
  }
});

test("H498 CA4: una década no válida o desde > hasta se rechaza", async () => {
  for (const cambios of [
    { decada_desde: 1890 },
    { decada_hasta: 2030 },
    { decada_desde: 1975 },
    { decada_desde: "1970" },
    { decada_desde: 1970.5 },
    { decada_desde: null },
    { decada_desde: 1990, decada_hasta: 1970 },
  ]) {
    const r = await enviar({ aviso: usoValido(cambios) });
    rechazado(r, "fuera_de_contrato");
  }
});

test("H498 CA4: un id de tramo con forma incorrecta se rechaza", async () => {
  for (const id of ["0123456789ABCDEF", "0123456789abcde", "0123456789abcdef-0", "0123456789abcdef-", "vp-2805203-2", 123]) {
    const r = await enviar({ aviso: usoValido({ trail_public_id: id }) });
    rechazado(r, "fuera_de_contrato");
  }
  const sufijo = await enviar({ aviso: usoValido({ trail_public_id: "0123456789abcdef-2" }) });
  assert.equal(sufijo.estado, 201);
});

test("H498 CA4: más de 2 fotos o un número de fotos distinto de sus roles se rechaza", async () => {
  rechazado(await enviar({ aviso: usoValido({ fotos: ["antes", "ahora", "ahora"] }), fotos: [FOTO, FOTO, FOTO] }), "fuera_de_contrato");
  rechazado(await enviar({ aviso: usoValido({ fotos: ["antes", "ahora"] }), fotos: [FOTO, FOTO, FOTO] }), "fuera_de_contrato");
  rechazado(await enviar({ aviso: usoValido({ fotos: ["antes"] }), fotos: [] }), "fuera_de_contrato");
  rechazado(await enviar({ aviso: usoValido({ fotos: [] }), fotos: [FOTO] }), "fuera_de_contrato");
});

test("H498 CA4: una foto no JPEG o de más de 1.000.000 bytes se rechaza con foto_no_valida", async () => {
  rechazado(await enviar({ aviso: usoValido({ fotos: ["ahora"] }), fotos: [PNG] }), "foto_no_valida");
  const enorme = construirJpeg({ total: 1_000_001 });
  assert.equal(enorme.length, 1_000_001);
  rechazado(await enviar({ aviso: usoValido({ fotos: ["ahora"] }), fotos: [enorme] }), "foto_no_valida");
});

test("H498 CA4: sin Turnstile o con Turnstile rechazado no se acepta", async () => {
  rechazado(await enviar({ aviso: usoValido({ turnstile: undefined }) }), "fuera_de_contrato");
  rechazado(await enviar({ aviso: usoValido({ turnstile: "" }) }), "fuera_de_contrato");
  const r = await enviar({ aviso: usoValido({ turnstile: CENTINELA }) }, { turnstile: crearTurnstileFalso("rechazado") });
  rechazado(r, "verificacion_fallida", [CENTINELA]);
  assert.deepEqual(operacionesR2(r.bucket), []);
});

// ---------------------------------------------------------------- CA5

test("H498 CA5: un segundo aviso de uso del mismo origen, tramo y día se rechaza con limite_diario", async () => {
  assert.equal(LIMITE_USO_TRAMO_DIA, 1);
  const bucket = crearBucketMemoria();
  const uno = await enviar({}, { bucket });
  assert.equal(uno.estado, 201);
  assert.equal(bucket.texto(claveTramo(DIA, IP)), "1");
  const antes = [...bucket.objetos.keys()].sort();
  const dos = await enviar({ aviso: usoValido({ decada_desde: 1950, modo: ["ganado"] }) }, { bucket, aleatorio: azarDeterminista(7) });
  assert.equal(dos.estado, 429);
  assert.deepEqual(dos.cuerpo, { error: "limite_diario" });
  assert.deepEqual([...bucket.objetos.keys()].sort(), antes);
});

test("H498 CA5: otro tramo, otra capa, otro origen u otro día sí se aceptan", async () => {
  const bucket = crearBucketMemoria();
  assert.equal((await enviar({}, { bucket, aleatorio: azarDeterminista(1) })).estado, 201);
  const otros = [
    [{ aviso: usoValido({ trail_public_id: "fedcba9876543210" }) }, {}],
    [{ aviso: usoValido({ capa: "candidatos" }) }, {}],
    [{ aviso: usoValido({ municipio: "28013" }) }, {}],
    [{ ip: "198.51.100.4" }, {}],
    [{}, { ahora: new Date("2026-11-30T10:00:00Z") }],
  ];
  for (const [k, [opciones, extra]] of otros.entries()) {
    const r = await enviar(opciones, { bucket, aleatorio: azarDeterminista(k + 2), ...extra });
    assert.equal(r.estado, 201, `caso ${k}`);
  }
});

test("H498 CA5: los límites de #368 por IP y en total siguen vigentes y se comparten con aviso@1", async () => {
  const huella = hmac16(`${DIA}|${IP}`);
  const porIp = crearBucketMemoria({ previos: { [`limite/${DIA}/${huella}`]: "10" } });
  assert.equal((await enviar({}, { bucket: porIp })).estado, 429);
  const total = crearBucketMemoria({ previos: { [`limite/${DIA}/total`]: "30" } });
  assert.equal((await enviar({}, { bucket: total })).estado, 429);
  const compartido = crearBucketMemoria({ previos: { [`limite/${DIA}/${huella}`]: "3", [`limite/${DIA}/total`]: "7" } });
  assert.equal((await enviar({}, { bucket: compartido })).estado, 201);
  assert.equal(compartido.texto(`limite/${DIA}/${huella}`), "4");
  assert.equal(compartido.texto(`limite/${DIA}/total`), "8");
  assert.equal(compartido.texto(claveTramo(DIA, IP)), "1");
  // Un aviso de uso no cuenta para el contador de tramo de otro aviso de uso ni lo usa aviso@1.
  assert.equal(await huellaIp(SECRETO_LIMITE, DIA, IP), huella);
});

test("H498 CA5: la huella del tramo es un HMAC de día, tramo e IP, sin nada en claro", async () => {
  const tramo = { municipio: "28043", capa: "discrepancias", trail_public_id: "0123456789abcdef" };
  const h = await huellaIpTramo(SECRETO_LIMITE, DIA, IP, tramo);
  assert.equal(h, hmac16(`${DIA}|uso|28043|discrepancias|0123456789abcdef|${IP}`));
  assert.match(h, /^[0-9a-f]{32}$/);
  assert.notEqual(h, await huellaIp(SECRETO_LIMITE, DIA, IP));
  const r = await enviar();
  for (const [clave, bytes] of r.bucket.objetos) {
    const texto = new TextDecoder().decode(bytes);
    assert.ok(!clave.includes(IP) && !texto.includes(IP), clave);
    if (clave.startsWith("limite/")) assert.ok(!clave.includes("0123456789abcdef"), clave);
  }
});

// ---------------------------------------------------------------- CA6

// Operaciones de R2 de un `aviso@1` grabadas con el manejador anterior a #498.
const OPERACIONES_AVISO_1 = [
  ["get", `limite/${DIA}/45c13e5a858b462269d11f319495e948`],
  ["get", `limite/${DIA}/total`],
  ["head", `pendientes/${CODIGO_1}/aviso.json`],
  ["put", `pendientes/${CODIGO_1}/foto-1.jpg`],
  ["put", `pendientes/${CODIGO_1}/foto-2.jpg`],
  ["put", `contacto/${CODIGO_1}.json`],
  ["put", `pendientes/${CODIGO_1}/aviso.json`],
  ["put", `limite/${DIA}/45c13e5a858b462269d11f319495e948`],
  ["put", `limite/${DIA}/total`],
];

test("H498 CA6: un aviso@1 válido con dos fotos y correo hace las mismas operaciones de R2 que antes", async () => {
  assert.equal(hmac16(`${DIA}|${IP}`), "45c13e5a858b462269d11f319495e948");
  const r = await enviar({ aviso: avisoFotoValido({ correo: "a@example.org" }), fotos: [FOTO, FOTO] });
  assert.equal(r.estado, 201);
  assert.deepEqual(r.cuerpo, { codigo: CODIGO_1 });
  assert.deepEqual(operacionesR2(r.bucket).map((o) => [o.op, o.clave]), OPERACIONES_AVISO_1);
  const rechazo = await enviar({ aviso: avisoFotoValido({ correo: "a@example.org" }), fotos: [FOTO, FOTO] }, { turnstile: crearTurnstileFalso("rechazado") });
  assert.equal(rechazo.estado, 403);
  assert.deepEqual(operacionesR2(rechazo.bucket), []);
});

test("H498 CA6: aviso@1 sigue exigiendo una foto y no admite campos del aviso de uso", async () => {
  rechazado(await enviar({ aviso: avisoFotoValido(), fotos: [] }), "fuera_de_contrato");
  rechazado(await enviar({ aviso: avisoFotoValido({ consentimiento_cita: true }), fotos: [FOTO] }), "fuera_de_contrato");
  rechazado(await enviar({ aviso: avisoFotoValido({ contrato: "aviso@2" }), fotos: [FOTO] }), "fuera_de_contrato");
  rechazado(await enviar({ aviso: usoValido({ sentido: "confirma", mes_visita: "2026-11" }), fotos: [] }), "fuera_de_contrato");
});

// ---------------------------------------------------------------- CA7

test("H498 CA7: el receptor no recibe ni guarda candidate_id, record_id ni geometría", async () => {
  for (const clave of ["candidate_id", "record_id", "geometry", "geometria", "punto"]) {
    rechazado(await enviar({ aviso: usoValido({ [clave]: "0123456789abcdef" }) }), "fuera_de_contrato");
  }
  // Valida solo la forma del id: un id bien formado que no está publicado se acepta (lo comprueba #500).
  const r = await enviar({ aviso: usoValido({ trail_public_id: "ffffffffffffffff" }) });
  assert.equal(r.estado, 201);
  const aviso = JSON.parse(r.bucket.texto(claveAvisoUso(r.cuerpo.codigo)));
  for (const clave of ["candidate_id", "record_id", "geometry", "geometria", "punto"]) {
    assert.ok(!Object.hasOwn(aviso, clave), clave);
  }
});

// ---------------------------------------------------------------- CA8

test("H498 CA8: ningún campo admite texto propio: un valor ajeno en cualquier clave se rechaza sin eco", async () => {
  for (const clave of CONTRATO_USO.obligatorias) {
    if (clave === "turnstile") continue;
    for (const valor of [CENTINELA, [CENTINELA]]) {
      const r = await enviar({ aviso: usoValido({ [clave]: valor }) });
      rechazado(r, "fuera_de_contrato", [CENTINELA]);
    }
  }
  // El token es opaco: solo va a Turnstile y nunca se guarda.
  const r = await enviar({ aviso: usoValido({ turnstile: CENTINELA }) });
  assert.equal(r.estado, 201);
  for (const bytes of r.bucket.objetos.values()) {
    assert.ok(!new TextDecoder().decode(bytes).includes(CENTINELA));
  }
});

// ---------------------------------------------------------------- CA9

test("H498 CA9: aviso.json lleva solo lo del registro y nunca IP, correo, token ni nombre de fichero", async () => {
  const r = await enviar({
    aviso: usoValido({ fotos: ["ahora"], correo: "alguien@example.org", turnstile: "token-secreto-498" }),
    fotos: [FOTO],
    nombreFoto: "IMG_casa_de_alguien.jpg",
  });
  assert.equal(r.estado, 201);
  const texto = r.bucket.texto(claveAvisoUso(r.cuerpo.codigo));
  assert.deepEqual(Object.keys(JSON.parse(texto)), [
    "contrato", "codigo", "recibido", "municipio", "capa", "trail_public_id", "decada_desde",
    "decada_hasta", "modo", "estado_actual", "mayor_14", "consentimiento_cita", "fotos", "tiene_contacto",
  ]);
  assert.deepEqual(Object.keys(JSON.parse(texto).fotos[0]), ["nombre", "rol", "sha256", "bytes", "ancho", "alto"]);
  for (const prohibido of [IP, "alguien@example.org", "token-secreto-498", "IMG_casa", "correo", "turnstile"]) {
    assert.ok(!texto.includes(prohibido), prohibido);
  }
});

// ---------------------------------------------------------------- CA10

test("H498 CA10: guardarAvisoUso escribe solo bajo los subprefijos uso/ de prefijos con ciclo de vida", async () => {
  assert.deepEqual({ ...PLAZOS_DIAS }, { pendientes: 88, contacto: 119, limite: 1 });
  const bucket = crearBucketMemoria();
  const fotos = [
    { bytes: FOTO, ancho: 1600, alto: 1200, sha256: "a".repeat(64) },
    { bytes: FOTO_B, ancho: 800, alto: 1600, sha256: "b".repeat(64) },
  ];
  const aviso = validarAvisoUso(usoValido({ fotos: ["antes", "ahora"] }), AHORA).aviso;
  await guardarAvisoUso(bucket, { codigo: CODIGO_1, aviso, fotos, correo: "a@example.org", recibido: "2026-11-29T10:00:00Z" });
  const claves = [...bucket.objetos.keys()];
  assert.deepEqual(claves, [
    claveFotoUso(CODIGO_1, 1),
    claveFotoUso(CODIGO_1, 2),
    claveContactoUso(CODIGO_1),
    claveAvisoUso(CODIGO_1),
  ]);
  for (const clave of claves) {
    assert.ok(Object.keys(PLAZOS_DIAS).some((p) => clave.startsWith(`${p}/uso/`)), clave);
    assert.ok(!CODIGO_FORMA_368.test(clave), clave);
    assert.notEqual(clave, `contacto/${CODIGO_1}.json`);
  }
});

test("H498 CA10: un envío completo deja todas sus claves, contadores incluidos, bajo uso/", async () => {
  const r = await enviar({ aviso: usoValido({ fotos: ["antes", "ahora"], correo: "a@example.org" }), fotos: [FOTO, FOTO] });
  assert.equal(r.estado, 201);
  const huella = hmac16(`${DIA}|${IP}`);
  for (const clave of r.bucket.objetos.keys()) {
    assert.ok(Object.keys(PLAZOS_DIAS).some((p) => clave.startsWith(`${p}/`)), clave);
    assert.ok(!CODIGO_FORMA_368.test(clave), clave);
    assert.ok(!/^contacto\/[^/]+\.json$/.test(clave), clave);
    const compartido = clave === `limite/${DIA}/${huella}` || clave === `limite/${DIA}/total`;
    assert.ok(compartido || clave.startsWith("pendientes/uso/") || clave.startsWith("contacto/uso/") || clave.startsWith(`limite/${DIA}/uso/`), clave);
  }
});

// ---------------------------------------------------------------- CA11

test("H498 CA11: un código ya usado por un aviso con foto o por uno de uso se descarta", async () => {
  for (const previo of [`pendientes/${CODIGO_1}/aviso.json`, `pendientes/uso/${CODIGO_1}/aviso.json`]) {
    const bucket = crearBucketMemoria({ previos: { [previo]: "{}" } });
    const r = await enviar({}, { bucket });
    assert.equal(r.estado, 201, previo);
    assert.notEqual(r.cuerpo.codigo, CODIGO_1);
    assert.match(r.cuerpo.codigo, CODIGO_RE);
    const heads = bucket.operaciones.filter((o) => o.op === "head").map((o) => o.clave);
    assert.ok(heads.includes(`pendientes/${r.cuerpo.codigo}/aviso.json`));
    assert.ok(heads.includes(`pendientes/uso/${r.cuerpo.codigo}/aviso.json`));
  }
});

test("H498 CA11: tras 3 colisiones responde 503 no_disponible sin escribir el aviso", async () => {
  const fijo = () => new Uint8Array(12);
  const codigo = "0000-0000-0000";
  for (const previo of [`pendientes/${codigo}/aviso.json`, `pendientes/uso/${codigo}/aviso.json`]) {
    const bucket = crearBucketMemoria({ previos: { [previo]: "{}" } });
    const r = await enviar({}, { bucket, aleatorio: fijo });
    assert.equal(r.estado, 503);
    assert.deepEqual(r.cuerpo, { error: "no_disponible" });
    assert.equal(bucket.operaciones.filter((o) => o.op === "head").length, previo.includes("/uso/") ? 6 : 3);
    assert.deepEqual(bucket.operaciones.filter((o) => o.op === "put"), []);
  }
});

// ---------------------------------------------------------------- CA12

test("H498 CA12: si falla cualquier escritura, se borra lo escrito de ese código y responde 503", async () => {
  // Escrituras de un aviso de uso con dos fotos y correo: foto-1, foto-2, contacto, aviso y 3 contadores.
  for (let n = 1; n <= 7; n += 1) {
    const bucket = crearBucketMemoria({ fallarEn: n });
    const r = await enviar({ aviso: usoValido({ fotos: ["antes", "ahora"], correo: "a@example.org" }), fotos: [FOTO, FOTO] }, { bucket });
    assert.equal(r.estado, 503, `fallo en la escritura ${n}`);
    assert.deepEqual(r.cuerpo, { error: "no_disponible" });
    const quedan = [...bucket.objetos.keys()].filter((k) => !k.startsWith("limite/"));
    assert.deepEqual(quedan, [], `fallo en la escritura ${n}`);
  }
});

test("H498 CA12: con Turnstile rechazado o caído no hay ninguna operación de R2", async () => {
  for (const resultado of ["rechazado", "caido"]) {
    const r = await enviar({ aviso: usoValido({ fotos: ["ahora"], correo: "a@example.org" }), fotos: [FOTO] }, { turnstile: crearTurnstileFalso(resultado) });
    assert.ok(r.estado === 403 || r.estado === 503);
    assert.deepEqual(operacionesR2(r.bucket), []);
  }
});

// ---------------------------------------------------------------- CA13

test("H498 CA13: el rol sigue el orden de las partes y modo y estado se guardan en orden canónico", async () => {
  const r = await enviar({
    aviso: usoValido({ fotos: ["ahora", "antes"], modo: ["vehiculo", "a_pie"], estado_actual: ["cartel", "valla"] }),
    fotos: [FOTO_B, FOTO],
  });
  assert.equal(r.estado, 201);
  const aviso = JSON.parse(r.bucket.texto(claveAvisoUso(r.cuerpo.codigo)));
  assert.equal(aviso.fotos[0].rol, "ahora");
  assert.equal(aviso.fotos[0].ancho, 800);
  assert.equal(aviso.fotos[1].rol, "antes");
  assert.equal(aviso.fotos[1].ancho, 1200);
  assert.deepEqual(aviso.modo, ["a_pie", "vehiculo"]);
  assert.deepEqual(aviso.estado_actual, ["valla", "cartel"]);
  const roles = await enviar({ aviso: usoValido({ fotos: ["ahora", "ahora"] }), fotos: [FOTO, FOTO] });
  assert.equal(roles.estado, 201);
});

test("H498 CA13: décadas iguales, 1900 y la actual se aceptan; 1890, la siguiente y 1975 no", () => {
  assert.equal(decadaActual(AHORA), 2020);
  for (const [desde, hasta] of [[1980, 1980], [1900, 1900], [1900, 2020], [2020, 2020]]) {
    assert.equal(validarAvisoUso(usoValido({ decada_desde: desde, decada_hasta: hasta }), AHORA).ok, true, `${desde}-${hasta}`);
  }
  for (const cambios of [
    { decada_desde: 1890 },
    { decada_hasta: 2030 },
    { decada_desde: 2030, decada_hasta: 2030 },
    { decada_desde: 1975 },
    { decada_desde: "1970" },
    { decada_hasta: true },
  ]) {
    assert.deepEqual(validarAvisoUso(usoValido(cambios), AHORA), { ok: false }, JSON.stringify(cambios));
  }
  // Margen de 14 h: el 31 de diciembre de 2029 a mediodía UTC ya vale la década de 2030.
  assert.equal(decadaActual(new Date("2029-12-31T12:00:00Z")), 2030);
  assert.equal(decadaActual(new Date("2029-12-31T09:00:00Z")), 2020);
  assert.equal(validarAvisoUso(usoValido({ decada_hasta: 2030 }), new Date("2029-12-31T12:00:00Z")).ok, true);
});

test("H498 CA13: nada o no_se junto a otro estado y un valor repetido se rechazan", () => {
  for (const cambios of [
    { estado_actual: ["nada", "valla"] },
    { estado_actual: ["valla", "no_se"] },
    { estado_actual: ["nada", "no_se"] },
    { estado_actual: ["valla", "valla"] },
    { modo: ["bici", "bici"] },
  ]) {
    assert.deepEqual(validarAvisoUso(usoValido(cambios), AHORA), { ok: false }, JSON.stringify(cambios));
  }
  for (const solo of ["nada", "no_se"]) {
    assert.equal(validarAvisoUso(usoValido({ estado_actual: [solo] }), AHORA).ok, true);
  }
  const todos = validarAvisoUso(usoValido({ modo: ["vehiculo", "ganado", "caballo", "bici", "a_pie"], estado_actual: ["cultivo", "cartel", "cancela", "valla"] }), AHORA);
  assert.deepEqual([...todos.aviso.modo], [...CONTRATO_USO.modos]);
  assert.deepEqual([...todos.aviso.estado_actual], ["valla", "cancela", "cartel", "cultivo"]);
});
