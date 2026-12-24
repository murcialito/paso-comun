// H417 CA3: cabeceras comunes en toda respuesta, sin correo ni JWT.
// H417 CA7: /avisos y /dossier (y subrutas) dan 404 con JWT válido.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { CABECERAS, CSP } from "../src/respuestas.js";
import { RESERVADAS, esApi, esReservada } from "../src/rutas.js";
import { AUD, CORREO, cuerpo, escenario, generarClaves, jwtValido, prohibirRed } from "./dobles.mjs";

let claves;
let jwt;
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  jwt = await jwtValido(claves);
});

after(() => restaurar());

function comunes(r, contexto) {
  for (const [nombre, valor] of Object.entries(CABECERAS)) {
    assert.equal(r.headers.get(nombre), valor, `${contexto}: ${nombre}`);
  }
  assert.equal(r.headers.get("Set-Cookie"), null, contexto);
}

// Ni el correo (en cualquier capitalización), ni el JWT, ni el AUD en cabeceras ni en el cuerpo.
async function sinFugas(r, contexto) {
  const texto = new TextDecoder().decode(await cuerpo(r)).toLowerCase();
  const cabeceras = [...r.headers].map(([k, v]) => `${k}: ${v}`).join("\n").toLowerCase();
  for (const secreto of [CORREO.toLowerCase(), jwt.toLowerCase(), jwt.split(".")[1].toLowerCase(), AUD]) {
    assert.ok(!texto.includes(secreto), `${contexto}: cuerpo`);
    assert.ok(!cabeceras.includes(secreto), `${contexto}: cabeceras`);
  }
}

test("H417 CA3: un 200 de ASSETS lleva las cabeceras comunes (set, no append)", async () => {
  const e = await escenario({ claves });
  const r = await e.pedir("/", { jwt });
  assert.equal(r.status, 200);
  comunes(r, "200");
  assert.equal(r.headers.get("Cache-Control"), "private, no-store");
  assert.equal(r.headers.get("Content-Type"), "text/html; charset=utf-8");
  await sinFugas(r, "200");
});

test("H417 CA3: un 307 de ASSETS lleva las cabeceras comunes y pierde la Set-Cookie", async () => {
  const e = await escenario({ claves });
  const r = await e.pedir("/index.html", { jwt });
  assert.equal(r.status, 307);
  assert.equal(r.headers.get("Location"), "/");
  comunes(r, "307");
  await sinFugas(r, "307");
});

test("H417 CA3: 403 con las cabeceras comunes y sin cuerpo", async () => {
  const e = await escenario({ claves });
  for (const peticion of [{}, { jwt: jwt + "x" }]) {
    const r = await e.pedir("/", peticion);
    assert.equal(r.status, 403);
    comunes(r, "403");
    await sinFugas(r, "403");
  }
  const sinLista = await escenario({ claves, revisoras: "[]" });
  const r = await sinLista.pedir("/", { jwt });
  assert.equal(r.status, 403);
  comunes(r, "403 sin revisora");
  await sinFugas(r, "403 sin revisora");
});

test("H417 CA3: 404 (ASSETS, /api y reservadas) con las cabeceras comunes y sin cuerpo", async () => {
  const e = await escenario({ claves });
  for (const ruta of ["/no-existe", "/api/decisiones", "/avisos/"]) {
    const r = await e.pedir(ruta, { jwt });
    assert.equal(r.status, 404, ruta);
    comunes(r, `404 ${ruta}`);
    assert.equal((await cuerpo(r)).byteLength, 0, ruta);
  }
});

test("H417 CA3: 405 con las cabeceras comunes y Allow", async () => {
  const e = await escenario({ claves });
  for (const metodo of ["POST", "PUT", "DELETE"]) {
    const r = await e.pedir("/", { jwt, metodo });
    assert.equal(r.status, 405, metodo);
    assert.equal(r.headers.get("Allow"), "GET, HEAD");
    comunes(r, `405 ${metodo}`);
    await sinFugas(r, "405");
  }
  assert.deepEqual(e.assets.llamadas, []);
});

test("H417 CA3: la CSP solo admite scripts propios y las imágenes de los WMS oficiales", () => {
  const directivas = Object.fromEntries(
    CSP.split(";").map((d) => d.trim().split(/\s+/)).map(([k, ...v]) => [k, v]),
  );
  assert.deepEqual(directivas["default-src"], ["'none'"]);
  assert.deepEqual(directivas["script-src"], ["'self'"]);
  assert.deepEqual(directivas["img-src"], [
    "'self'",
    "https://www.ign.es",
    "https://idem.comunidad.madrid",
    "https://ovc.catastro.meh.es",
  ]);
  assert.deepEqual(directivas["frame-ancestors"], ["'none'"]);
  assert.ok(!CSP.includes("unsafe"));
  assert.ok(!CSP.includes("*"));
});

test("H417 CA7: /avisos y /dossier (y subrutas) con JWT válido dan 404 vacío sin tocar ASSETS", async () => {
  assert.deepEqual([...RESERVADAS], ["/avisos", "/dossier", "/traslados"]);
  const e = await escenario({ claves });
  for (const ruta of [
    "/avisos", "/avisos/", "/avisos/x", "/dossier", "/dossier/", "/dossier/a/b",
    "/traslados", "/traslados/", "/traslados/indicios/28043.json",
  ]) {
    for (const metodo of ["GET", "HEAD", "POST"]) {
      const r = await e.pedir(ruta, { jwt, metodo });
      assert.equal(r.status, 404, `${metodo} ${ruta}`);
      assert.equal((await cuerpo(r)).byteLength, 0);
    }
  }
  assert.deepEqual(e.assets.llamadas, []);
});

test("H417 CA7: /avisos y /dossier sin JWT dan 403", async () => {
  const e = await escenario({ claves });
  for (const ruta of ["/avisos", "/avisos/x", "/dossier/a/b", "/traslados/candidatos/28043.json"]) {
    const r = await e.pedir(ruta);
    assert.equal(r.status, 403, ruta);
  }
  assert.deepEqual(e.assets.llamadas, []);
});

test("H417 CA7: /avisosx no es reservada y va a ASSETS", async () => {
  assert.equal(esReservada("/avisosx"), false);
  assert.equal(esReservada("/dossiers"), false);
  assert.equal(esReservada("/trasladosx"), false);
  assert.equal(esApi("/apix"), false);
  assert.equal(esApi("/api"), true);
  const e = await escenario({ claves });
  const r = await e.pedir("/avisosx", { jwt });
  assert.equal(r.status, 404);
  assert.deepEqual(e.assets.llamadas, ["/avisosx"]);
});
