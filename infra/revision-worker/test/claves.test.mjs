// H417 CA8: almacén de claves de Access con caché por isolate, límite de refresco y plazo.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { PLAZO_MS, REINTENTO_KID_MS, TTL_MS } from "../src/claves.js";
import { EQUIPO, cuerpo, escenario, generarClaves, jwks, jwtValido, pedirCertsFalso, prohibirRed, urlCerts } from "./dobles.mjs";

let claves;
let nueva;
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  nueva = await generarClaves("clave-2");
});

after(() => restaurar());

async function sin(e, estado, jwt) {
  const r = await e.pedir("/", { jwt });
  assert.equal(r.status, estado);
  if (estado !== 200) assert.equal((await cuerpo(r)).byteLength, 0);
}

test("H417 CA8: dos peticiones seguidas piden las claves una sola vez, a la URL del equipo", async () => {
  const e = await escenario({ claves });
  await sin(e, 200, await jwtValido(claves));
  await sin(e, 200, await jwtValido(claves));
  assert.equal(e.certs.llamadas.length, 1);
  assert.equal(e.certs.llamadas[0].url, urlCerts(EQUIPO));
  assert.equal(e.certs.llamadas[0].url, "https://pruebas.cloudflareaccess.com/cdn-cgi/access/certs");
});

test("H417 CA8: peticiones simultáneas con la caché vacía comparten una sola petición de claves", async () => {
  const e = await escenario({ claves });
  const jwt = await jwtValido(claves);
  const respuestas = await Promise.all([e.pedir("/", { jwt }), e.pedir("/", { jwt }), e.pedir("/", { jwt })]);
  assert.deepEqual(respuestas.map((r) => r.status), [200, 200, 200]);
  assert.equal(e.certs.llamadas.length, 1);
});

test("H417 CA8: pasada una hora se vuelven a pedir", async () => {
  const e = await escenario({ claves });
  await sin(e, 200, await jwtValido(claves));
  e.tiempo.avanzar(TTL_MS - 1);
  await sin(e, 200, await jwtValido(claves, { ahoraMs: e.tiempo.ahoraMs() }));
  assert.equal(e.certs.llamadas.length, 1);
  e.tiempo.avanzar(1);
  await sin(e, 200, await jwtValido(claves, { ahoraMs: e.tiempo.ahoraMs() }));
  assert.equal(e.certs.llamadas.length, 2);
});

test("H417 CA8: un kid nuevo a los 30 s no pide nada y da 403", async () => {
  let ronda = 0;
  const e = await escenario({
    claves,
    pedir: pedirCertsFalso({
      responder: (n) => {
        ronda = n;
        return new Response(n === 1 ? jwks(claves) : jwks(claves, nueva), { status: 200 });
      },
    }),
  });
  await sin(e, 200, await jwtValido(claves));
  e.tiempo.avanzar(30_000);
  for (let i = 0; i < 5; i++) await sin(e, 403, await jwtValido(nueva, { ahoraMs: e.tiempo.ahoraMs() }));
  assert.equal(e.certs.llamadas.length, 1);
  assert.equal(ronda, 1);
});

test("H417 CA8: un kid nuevo a los 61 s pide una vez y entra si ya está", async () => {
  const e = await escenario({
    claves,
    pedir: pedirCertsFalso({
      responder: (n) => new Response(n === 1 ? jwks(claves) : jwks(claves, nueva), { status: 200 }),
    }),
  });
  await sin(e, 200, await jwtValido(claves));
  e.tiempo.avanzar(REINTENTO_KID_MS + 1_000);
  await sin(e, 200, await jwtValido(nueva, { ahoraMs: e.tiempo.ahoraMs() }));
  await sin(e, 200, await jwtValido(nueva, { ahoraMs: e.tiempo.ahoraMs() }));
  assert.equal(e.certs.llamadas.length, 2);
});

test("H417 CA8: una ráfaga de kid inventados pide como mucho una vez por minuto", async () => {
  const e = await escenario({ claves });
  await sin(e, 200, await jwtValido(claves));
  for (let s = 0; s < 180; s += 5) {
    e.tiempo.avanzar(5_000);
    const jwt = await jwtValido(claves, { cabecera: { kid: `inventado-${s}` }, ahoraMs: e.tiempo.ahoraMs() });
    await sin(e, 403, jwt);
  }
  // 1 inicial + 3 refrescos en 180 s (a los 60, 120 y 180 s)
  assert.ok(e.certs.llamadas.length <= 4, String(e.certs.llamadas.length));
});

test("H417 CA8: sin caché, si la petición de claves lanza, 403", async () => {
  const e = await escenario({
    claves,
    pedir: pedirCertsFalso({
      responder: () => {
        throw new Error("red caída");
      },
    }),
  });
  await sin(e, 403, await jwtValido(claves));
});

test("H417 CA8: sin caché, una respuesta que no es 200 da 403", async () => {
  for (const status of [301, 404, 500, 503]) {
    const e = await escenario({ claves, pedir: pedirCertsFalso({ responder: () => new Response(jwks(claves), { status }) }) });
    await sin(e, 403, await jwtValido(claves));
  }
});

test("H417 CA8: sin caché, una respuesta que no es JSON da 403", async () => {
  const e = await escenario({ claves, pedir: pedirCertsFalso({ responder: () => new Response("<html>", { status: 200 }) }) });
  await sin(e, 403, await jwtValido(claves));
});

test("H417 CA8: sin caché, un JSON sin keys (solo public_cert) da 403", async () => {
  const solo = JSON.stringify({ public_cert: { kid: claves.kid, cert: "x" }, public_certs: [{ kid: claves.kid, cert: "x" }] });
  for (const texto of [solo, "[]", "null", JSON.stringify({ keys: {} })]) {
    const e = await escenario({ claves, pedir: pedirCertsFalso({ responder: () => new Response(texto, { status: 200 }) }) });
    await sin(e, 403, await jwtValido(claves));
  }
});

test("H417 CA8: sin caché, un JWKS con solo claves kty EC (o no válidas) da 403", async () => {
  const ec = JSON.stringify({ keys: [{ kty: "EC", kid: claves.kid, crv: "P-256", x: "AA", y: "AA" }] });
  const rs512 = JSON.stringify({ keys: [{ ...claves.jwk, alg: "RS512" }] });
  const rota = JSON.stringify({ keys: [{ ...claves.jwk, n: "AA" }] });
  for (const texto of [ec, rs512, rota]) {
    const e = await escenario({ claves, pedir: pedirCertsFalso({ responder: () => new Response(texto, { status: 200 }) }) });
    await sin(e, 403, await jwtValido(claves));
  }
});

test("H417 CA8: una entrada no válida del JWKS se descarta y las demás valen", async () => {
  const texto = JSON.stringify({ keys: [{ kty: "EC", kid: "ec" }, { ...nueva.jwk, kty: "oct" }, claves.jwk] });
  const e = await escenario({ claves, pedir: pedirCertsFalso({ responder: () => new Response(texto, { status: 200 }) }) });
  await sin(e, 200, await jwtValido(claves));
});

test("H417 CA8: si las claves fallan con la caché vigente, se sigue entrando con ella", async () => {
  const e = await escenario({
    claves,
    pedir: pedirCertsFalso({
      responder: (n) => {
        if (n === 1) return new Response(jwks(claves), { status: 200 });
        throw new Error("red caída");
      },
    }),
  });
  await sin(e, 200, await jwtValido(claves));
  e.tiempo.avanzar(REINTENTO_KID_MS + 1_000);
  await sin(e, 403, await jwtValido(nueva, { ahoraMs: e.tiempo.ahoraMs() }));
  assert.equal(e.certs.llamadas.length, 2);
  await sin(e, 200, await jwtValido(claves, { ahoraMs: e.tiempo.ahoraMs() }));
});

test("H417 CA8: con la caché caducada y las claves fallando, 403 (no usa la caducada)", async () => {
  const e = await escenario({
    claves,
    pedir: pedirCertsFalso({
      responder: (n) => {
        if (n === 1) return new Response(jwks(claves), { status: 200 });
        return new Response("", { status: 500 });
      },
    }),
  });
  await sin(e, 200, await jwtValido(claves));
  e.tiempo.avanzar(TTL_MS);
  await sin(e, 403, await jwtValido(claves, { ahoraMs: e.tiempo.ahoraMs() }));
});

test("H417 CA8: la petición de claves recibe un AbortSignal con plazo de 3 s", async () => {
  assert.equal(PLAZO_MS, 3_000);
  const e = await escenario({ claves });
  await sin(e, 200, await jwtValido(claves));
  const { signal } = e.certs.llamadas[0];
  assert.ok(signal instanceof AbortSignal);
  assert.equal(signal.aborted, false);
});

test("H417 CA8: una petición de claves que tarda más de 3 s da 403", async () => {
  const lenta = pedirCertsFalso({
    responder: (_n, _url, { signal }) =>
      new Promise((_resolver, rechazar) => {
        signal.addEventListener("abort", () => rechazar(signal.reason));
      }),
  });
  const e = await escenario({ claves, pedir: lenta });
  // El temporizador de `AbortSignal.timeout` no mantiene vivo el proceso: si no queda nada más
  // pendiente (p. ej. con --test-name-pattern), Node acaba antes del plazo y cancela el test.
  const vivo = setInterval(() => {}, 1_000);
  try {
    const inicio = performance.now();
    await sin(e, 403, await jwtValido(claves));
    const ms = performance.now() - inicio;
    assert.ok(ms >= PLAZO_MS - 100 && ms < PLAZO_MS + 2_000, String(ms));
  } finally {
    clearInterval(vivo);
  }
});

test("H417 CA8: un ACCESS_EQUIPO que no casa con el patrón da 403 sin pedir nada a la red", async () => {
  const jwt = await jwtValido(claves);
  for (const equipo of ["x.evil.test/", "Pruebas", "", "a".repeat(64), "pruebas.", "pru_ebas", undefined]) {
    const e = await escenario({ claves, env: { ACCESS_EQUIPO: equipo } });
    await sin(e, 403, jwt);
    assert.equal(e.certs.llamadas.length, 0, String(equipo));
    assert.deepEqual(e.assets.llamadas, []);
  }
});
