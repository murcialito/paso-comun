// H417 CA4: el Worker solo lee del entorno los tres secretos y el binding de activos.
// H417 CA5: ni consola ni red global; la única red es la petición de claves inyectada.
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { cuerpo, escenario, generarClaves, jwtValido, prohibirRed } from "./dobles.mjs";

let claves;
let jwt;
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  jwt = await jwtValido(claves);
});

after(() => restaurar());

const RUTAS = ["/", "/index.html", "/robots.txt", "/api/decisiones", "/avisos/x", "/no-existe"];

test("H417 CA4: del entorno solo se leen ACCESS_EQUIPO, ACCESS_AUD, REVISION_DOBLE, REVISORAS y ASSETS", async () => {
  const e = await escenario({ claves });
  const leidas = new Set();
  const espia = new Proxy(e.env, {
    get(objetivo, clave) {
      if (typeof clave === "string") leidas.add(clave);
      return objetivo[clave];
    },
  });
  const { crearManejador } = await import("../src/worker.js");
  const { subtle } = await import("./dobles.mjs");
  const manejar = crearManejador({ pedir: e.certs, subtle, ahoraMs: e.tiempo.ahoraMs });
  for (const ruta of RUTAS) {
    for (const cabecera of [{ "Cf-Access-Jwt-Assertion": jwt }, {}]) {
      await manejar(new Request("https://x.workers.dev" + ruta, { headers: cabecera }), espia, {});
    }
  }
  assert.deepEqual([...leidas].sort(), ["ACCESS_AUD", "ACCESS_EQUIPO", "ASSETS", "REVISION_DOBLE", "REVISORAS"]);
});

test("H417 CA5: ningún módulo escribe en la consola en ningún camino", async () => {
  const metodos = ["log", "info", "warn", "error", "debug", "trace", "dir", "table"];
  const originales = Object.fromEntries(metodos.map((m) => [m, console[m]]));
  const escritos = [];
  for (const m of metodos) console[m] = (...a) => escritos.push([m, a]);
  try {
    for (const revisoras of [undefined, "[]", "roto"]) {
      const e = await escenario({ claves, revisoras });
      for (const ruta of RUTAS) {
        await cuerpo(await e.pedir(ruta, { jwt }));
        await cuerpo(await e.pedir(ruta, { jwt: jwt.slice(0, -2) }));
        await cuerpo(await e.pedir(ruta, { jwt, metodo: "POST" }));
      }
    }
  } finally {
    for (const m of metodos) console[m] = originales[m];
  }
  assert.deepEqual(escritos, []);
});

test("H417 CA5: el Worker no usa el fetch global; solo la petición de claves inyectada", async () => {
  let globales = 0;
  const anterior = globalThis.fetch;
  globalThis.fetch = () => {
    globales += 1;
    throw new Error("red");
  };
  try {
    const e = await escenario({ claves });
    for (const ruta of RUTAS) {
      const r = await e.pedir(ruta, { jwt });
      assert.notEqual(r.status, 403, ruta);
    }
    assert.equal(e.certs.llamadas.length, 1);
  } finally {
    globalThis.fetch = anterior;
  }
  assert.equal(globales, 0);
});
