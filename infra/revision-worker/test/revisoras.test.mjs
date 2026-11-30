// H417 CA2: solo entra un correo cuya huella está en REVISORAS; si no, 403 sin cuerpo.
// H417 CA6: la huella que calcula el Worker es la del runbook (sha256 del correo en minúsculas).
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { after, before, test } from "node:test";

import { ALIAS_RE, ROLES, buscarRevisora, huellaCorreo, leerRevisoras, tieneRol } from "../src/revisoras.js";
import { CORREO, INDEX_HTML, cuerpo, escenario, generarClaves, huella, jwtValido, prohibirRed, revisorasPara, subtle } from "./dobles.mjs";

let claves;
let jwt;
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  jwt = await jwtValido(claves);
});

after(() => restaurar());

async function prohibido(revisoras) {
  const e = await escenario({ claves, revisoras });
  for (const ruta of ["/", "/robots.txt", "/api/decisiones"]) {
    const r = await e.pedir(ruta, { jwt });
    assert.equal(r.status, 403, ruta);
    assert.equal((await cuerpo(r)).byteLength, 0, ruta);
  }
  assert.deepEqual(e.assets.llamadas, []);
}

async function entrada(cambios = {}) {
  return { correo_sha256: await huella(CORREO), alias: "murcialito", roles: ["revisora"], ...cambios };
}

test("H417 CA2: correo fuera de la lista, 403 vacío", async () => {
  await prohibido(await revisorasPara([{ correo: "otra@ejemplo.test", alias: "pc-1", roles: ["revisora"] }]));
});

test("H417 CA2: REVISORAS ausente, 403 vacío", async () => {
  await prohibido(null);
  const e = await escenario({ claves, env: { REVISORAS: undefined } });
  assert.equal(e.env.REVISORAS, undefined);
  const r = await e.pedir("/", { jwt });
  assert.equal(r.status, 403);
  assert.equal((await cuerpo(r)).byteLength, 0);
});

test("H417 CA2: REVISORAS con JSON roto, 403 vacío", async () => {
  await prohibido('[{"correo_sha256": ');
  await prohibido("");
});

test("H417 CA2: REVISORAS lista vacía (o no lista), 403 vacío", async () => {
  await prohibido("[]");
  await prohibido(JSON.stringify(await entrada()));
  await prohibido("null");
});

test("H417 CA2: huella en mayúsculas, 403 vacío", async () => {
  const e = await entrada();
  await prohibido(JSON.stringify([{ ...e, correo_sha256: e.correo_sha256.toUpperCase() }]));
});

test("H417 CA2: clave extra o ausente, 403 vacío", async () => {
  await prohibido(JSON.stringify([await entrada({ nombre: "x" })]));
  const { roles: _roles, ...sinRoles } = await entrada();
  await prohibido(JSON.stringify([sinRoles]));
});

test("H417 CA2: rol desconocido, vacío o repetido, 403 vacío", async () => {
  await prohibido(JSON.stringify([await entrada({ roles: ["admin"] })]));
  await prohibido(JSON.stringify([await entrada({ roles: [] })]));
  await prohibido(JSON.stringify([await entrada({ roles: ["revisora", "revisora"] })]));
  await prohibido(JSON.stringify([await entrada({ roles: "revisora" })]));
});

test("H417 CA2: alias que no casa con el patrón de usuario de GitHub, 403 vacío", async () => {
  for (const alias of ["-pc", "pc_1", "", "a".repeat(40), "pc 1", "pc-1\n"]) {
    assert.equal(ALIAS_RE.test(alias), false, alias);
    await prohibido(JSON.stringify([await entrada({ alias })]));
  }
  assert.equal(ALIAS_RE.test("a".repeat(39)), true);
});

test("H417 CA2: alias repetido, 403 vacío", async () => {
  const otra = { correo_sha256: await huella("otra@ejemplo.test"), alias: "murcialito", roles: ["revisora"] };
  await prohibido(JSON.stringify([await entrada(), otra]));
});

test("H417 CA2: huella repetida, 403 vacío", async () => {
  await prohibido(JSON.stringify([await entrada(), await entrada({ alias: "pc-2" })]));
});

test("H417 CA2: correo con mayúsculas y huella de su versión en minúsculas, 200 con la página de public/", async () => {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara([
      { correo: "otra@ejemplo.test", alias: "pc-1", roles: ["revisora"] },
      { correo: CORREO.toLowerCase(), alias: "murcialito", roles: ["revisora", "desempate", "exportar"] },
    ]),
  });
  const r = await e.pedir("/", { jwt });
  assert.equal(r.status, 200);
  assert.equal(new TextDecoder().decode(await cuerpo(r)), INDEX_HTML);
  assert.deepEqual(e.assets.llamadas, ["/"]);
});

test("H417 CA2: tieneRol con los tres roles y con uno ausente", async () => {
  assert.deepEqual([...ROLES], ["revisora", "desempate", "exportar"]);
  const lista = leerRevisoras(
    await revisorasPara([
      { correo: CORREO, alias: "murcialito", roles: ["revisora", "desempate", "exportar"] },
      { correo: "otra@ejemplo.test", alias: "pc-1", roles: ["revisora"] },
    ]),
  );
  const fundador = await buscarRevisora(lista, CORREO, subtle);
  const otra = await buscarRevisora(lista, "otra@ejemplo.test", subtle);
  for (const rol of ROLES) assert.equal(tieneRol(fundador, rol), true, rol);
  assert.equal(tieneRol(otra, "revisora"), true);
  assert.equal(tieneRol(otra, "desempate"), false);
  assert.equal(tieneRol(otra, "exportar"), false);
  assert.equal(tieneRol(null, "revisora"), false);
  assert.deepEqual(Object.keys(fundador).sort(), ["alias", "roles"]);
  assert.ok(Object.isFrozen(fundador) && Object.isFrozen(lista));
});

test("H417 CA6: la huella del runbook (sha256 del correo en minúsculas, sin salto de línea) es la que acepta el Worker", async () => {
  const runbook = createHash("sha256").update(CORREO.toLowerCase(), "utf8").digest("hex");
  assert.equal(await huellaCorreo(CORREO, subtle), runbook);
  const lista = leerRevisoras(JSON.stringify([{ correo_sha256: runbook, alias: "murcialito", roles: ["revisora"] }]));
  assert.notEqual(await buscarRevisora(lista, CORREO, subtle), null);
});

test("H417 CA6: una huella calculada con salto de línea o espacios no entra (no se recorta)", async () => {
  for (const variante of [CORREO.toLowerCase() + "\n", " " + CORREO.toLowerCase()]) {
    const mal = createHash("sha256").update(variante, "utf8").digest("hex");
    await prohibido(JSON.stringify([{ correo_sha256: mal, alias: "murcialito", roles: ["revisora"] }]));
  }
});
