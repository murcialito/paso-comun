// H417 CA1: sin un JWT de Access válido, 403 sin cuerpo en cualquier ruta (activos y /api).
import assert from "node:assert/strict";
import { webcrypto } from "node:crypto";
import { after, before, test } from "node:test";

import { MAX_JWT, verificarJwt } from "../src/acceso.js";
import { crearAlmacenClaves } from "../src/claves.js";
import {
  AUD,
  EQUIPO,
  INICIO_MS,
  base64url,
  cargaValida,
  cuerpo,
  escenario,
  firmarJwt,
  generarClaves,
  jwtValido,
  pedirCertsFalso,
  prohibirRed,
} from "./dobles.mjs";

const subtle = webcrypto.subtle;
let claves;
let otras;
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  otras = await generarClaves("clave-2");
});

after(() => restaurar());

const RUTAS = ["/", "/index.html", "/api/decisiones"];

async function motivo(jwt) {
  const almacen = crearAlmacenClaves({
    pedir: pedirCertsFalso({ claves: [claves] }),
    subtle,
    ahoraMs: () => INICIO_MS,
    equipo: EQUIPO,
  });
  const r = await verificarJwt(jwt, {
    equipo: EQUIPO,
    aud: AUD,
    claves: almacen,
    subtle,
    ahoraS: Math.floor(INICIO_MS / 1000),
  });
  return r.ok ? "ok" : r.motivo;
}

// El JWT se rechaza por `esperado`, y en las tres rutas la respuesta es 403 sin cuerpo y
// ASSETS no se toca.
async function rechazado(jwt, esperado) {
  assert.equal(await motivo(jwt), esperado);
  const e = await escenario({ claves });
  for (const ruta of RUTAS) {
    const r = await e.pedir(ruta, { jwt });
    assert.equal(r.status, 403, ruta);
    assert.equal((await cuerpo(r)).byteLength, 0, ruta);
  }
  assert.deepEqual(e.assets.llamadas, []);
}

function cambiarCarga(jwt, carga) {
  const [cab, , firma] = jwt.split(".");
  return cab + "." + base64url(JSON.stringify(carga)) + "." + firma;
}

const ahoraS = Math.floor(INICIO_MS / 1000);

test("H417 CA1: sin la cabecera Cf-Access-Jwt-Assertion, 403 vacío en activos y /api", async () => {
  await rechazado(undefined, "sin_cabecera");
});

test("H417 CA1: cabecera vacía, 403 vacío", async () => {
  await rechazado("", "sin_cabecera");
});

test("H417 CA1: JWT de dos partes, 403 vacío", async () => {
  const jwt = await jwtValido(claves);
  await rechazado(jwt.split(".").slice(0, 2).join("."), "mal_formado");
});

test("H417 CA1: base64url no válido, 403 vacío", async () => {
  const [cab, carga, firma] = (await jwtValido(claves)).split(".");
  await rechazado(cab + "." + carga + "+/=." + firma, "mal_formado");
  await rechazado("e30.e30.e30", "alg");
});

test("H417 CA1: alg none, 403 vacío", async () => {
  const sinFirma =
    base64url(JSON.stringify({ alg: "none", kid: claves.kid })) +
    "." +
    base64url(JSON.stringify(cargaValida())) +
    ".AA";
  await rechazado(sinFirma, "alg");
});

test("H417 CA1: alg HS256 (y RS512), 403 vacío", async () => {
  await rechazado(await jwtValido(claves, { cabecera: { alg: "HS256" } }), "alg");
  await rechazado(await jwtValido(claves, { cabecera: { alg: "RS512" } }), "alg");
  await rechazado(await jwtValido(claves, { cabecera: { alg: "rs256" } }), "alg");
});

test("H417 CA1: kid desconocido, 403 vacío", async () => {
  await rechazado(await jwtValido(otras), "kid");
  await rechazado(await jwtValido(claves, { cabecera: { kid: undefined } }), "kid");
});

test("H417 CA1: firmado con otra clave, 403 vacío (la jwk de la cabecera se ignora)", async () => {
  const jwt = await firmarJwt({
    cabecera: { alg: "RS256", kid: claves.kid, jwk: otras.jwk },
    carga: cargaValida(),
    clavePrivada: otras.privada,
  });
  await rechazado(jwt, "firma");
});

test("H417 CA1: carga cambiada tras firmar, 403 vacío", async () => {
  const jwt = await jwtValido(claves);
  await rechazado(cambiarCarga(jwt, cargaValida({ email: "otra@ejemplo.test" })), "firma");
});

test("H417 CA1: iss de otro equipo, 403 vacío", async () => {
  await rechazado(await jwtValido(claves, { carga: { iss: "https://otro.cloudflareaccess.com" } }), "iss");
  await rechazado(await jwtValido(claves, { carga: { iss: undefined } }), "iss");
});

test("H417 CA1: aud distinto (cadena y lista), 403 vacío", async () => {
  await rechazado(await jwtValido(claves, { carga: { aud: "otro-aud" } }), "aud");
  await rechazado(await jwtValido(claves, { carga: { aud: ["otro-aud", "mas"] } }), "aud");
  await rechazado(await jwtValido(claves, { carga: { aud: undefined } }), "aud");
});

test("H417 CA1: exp pasado (o igual a ahora), 403 vacío", async () => {
  await rechazado(await jwtValido(claves, { carga: { exp: ahoraS - 1 } }), "exp");
  await rechazado(await jwtValido(claves, { carga: { exp: ahoraS } }), "exp");
});

test("H417 CA1: exp ausente o no entero, 403 vacío", async () => {
  await rechazado(await jwtValido(claves, { carga: { exp: undefined } }), "exp");
  await rechazado(await jwtValido(claves, { carga: { exp: String(ahoraS + 600) } }), "exp");
});

test("H417 CA1: nbf futuro, 403 vacío", async () => {
  await rechazado(await jwtValido(claves, { carga: { nbf: ahoraS + 61 } }), "nbf");
  assert.equal(await motivo(await jwtValido(claves, { carga: { nbf: ahoraS + 60 } })), "ok");
});

test("H417 CA1: sin email ni forma de service token, 403 vacío", async () => {
  await rechazado(await jwtValido(claves, { carga: { email: undefined } }), "sin_identidad");
  await rechazado(await jwtValido(claves, { carga: { email: "" } }), "sin_identidad");
});

test("H417 CA1: JWT de más de 8192 caracteres, 403 vacío", async () => {
  const jwt = await jwtValido(claves, { carga: { relleno: "x".repeat(MAX_JWT) } });
  assert.ok(jwt.length > MAX_JWT);
  await rechazado(jwt, "mal_formado");
});

test("H417 CA1: sin JWT ningún activo llega a ASSETS (run_worker_first)", async () => {
  const e = await escenario({ claves });
  for (const ruta of ["/", "/index.html", "/robots.txt", "/css/x.css"]) {
    for (const metodo of ["GET", "HEAD", "POST"]) {
      const r = await e.pedir(ruta, { metodo });
      assert.equal(r.status, 403, `${metodo} ${ruta}`);
      assert.equal((await cuerpo(r)).byteLength, 0);
    }
  }
  assert.deepEqual(e.assets.llamadas, []);
  assert.equal(e.certs.llamadas.length, 0);
});

test("H417 CA1: sin ACCESS_AUD, 403 vacío incluso con un JWT válido", async () => {
  const jwt = await jwtValido(claves);
  for (const aud of [undefined, ""]) {
    const e = await escenario({ claves, env: { ACCESS_AUD: aud } });
    const r = await e.pedir("/", { jwt });
    assert.equal(r.status, 403);
    assert.equal((await cuerpo(r)).byteLength, 0);
    assert.equal(e.certs.llamadas.length, 0);
  }
});

test("H417 CA1: positivo con aud en lista, 200", async () => {
  const e = await escenario({ claves });
  const r = await e.pedir("/", { jwt: await jwtValido(claves, { carga: { aud: ["x", AUD] } }) });
  assert.equal(r.status, 200);
});

test("H417 CA1: positivo con aud cadena, 200", async () => {
  const e = await escenario({ claves });
  const r = await e.pedir("/", { jwt: await jwtValido(claves, { carga: { aud: AUD } }) });
  assert.equal(r.status, 200);
});
