// Tests del service token de solo exportar (historia #710, ADR 0127). Sin red.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { verificarJwt } from "../src/acceso.js";
import { crearAlmacenClaves } from "../src/claves.js";
import {
  AUD,
  CORREO,
  EQUIPO,
  INICIO_MS,
  cuerpo,
  escenario,
  generarClaves,
  jwtValido,
  pedirCertsFalso,
  prohibirRed,
  revisorasPara,
  subtle,
} from "./dobles.mjs";

const INE = "28043";
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const TRAMO = "00000000000000a1";
const CLIENT_ID = "abc123.access-servicio_1";
const INDICES = {
  [INE]: {
    esquema: "indice_paquetes@1",
    municipio: INE,
    candidatos: [{ candidate_id: "0000000000000001", candidate_sha256: SHA(1) }],
  },
};
const INDICES_INDICIOS = {
  [INE]: {
    esquema: "indice_paquetes_indicios@1",
    municipio: INE,
    indicios: [{ tramo_id: TRAMO, indicio: "ind-publico-1", tramo_sha256: SHA(1), fichero: `${TRAMO}.json` }],
  },
};
const INDICES_FRANJAS = {
  [INE]: {
    esquema: "indice_paquetes_franjas@1",
    municipio: INE,
    franjas: [{ franja_id: "parcela_en_franja/2804301", franja_sha256: SHA(1), fichero: "parcela_en_franja/2804301.json" }],
  },
};
const EXPORTAR = [
  `/api/exportar?municipio=${INE}`,
  `/api/indicios/exportar?municipio=${INE}`,
  `/api/campo/exportar?municipio=${INE}`,
  `/api/franjas/exportar?municipio=${INE}`,
];

let claves;
let restaurar;
let jwtServicio;
let jwtPersona;

const servicio = (carga = {}) =>
  jwtValido(claves, { carga: { email: undefined, type: "app", sub: "", common_name: CLIENT_ID, ...carga } });

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  jwtServicio = await servicio();
  jwtPersona = await jwtValido(claves, { carga: { email: "exporta@ejemplo.test" } });
});

after(() => restaurar());

async function montar(env = { SERVICIO_EXPORTAR: CLIENT_ID }) {
  return escenario({
    claves,
    revisoras: await revisorasPara([{ correo: "exporta@ejemplo.test", alias: "pc-9", roles: ["exportar"] }]),
    indices: INDICES,
    indicesIndicios: INDICES_INDICIOS,
    indicesFranjas: INDICES_FRANJAS,
    env,
  });
}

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

test("H710 CA1: las cuatro rutas de exportar dan al servicio los mismos bytes que a una persona con rol exportar", async () => {
  const e = await montar();
  for (const ruta of EXPORTAR) {
    const a = await e.pedir(ruta, { jwt: jwtServicio });
    const b = await e.pedir(ruta, { jwt: jwtPersona });
    assert.equal(a.status, 200, ruta);
    assert.equal(b.status, 200, ruta);
    assert.deepEqual(await cuerpo(a), await cuerpo(b), ruta);
  }
});

const TABLA = [
  ["POST", "/api/decisiones"],
  ["POST", "/api/indicios/decisiones"],
  ["POST", "/api/campo/registros"],
  ["GET", "/api/mis-decisiones"],
  ["GET", "/api/indicios/mis-decisiones"],
  ["GET", "/api/campo/mis-registros"],
  ["HEAD", `/api/exportar?municipio=${INE}`],
  ["HEAD", `/api/indicios/exportar?municipio=${INE}`],
  ["HEAD", `/api/campo/exportar?municipio=${INE}`],
  ["HEAD", `/api/franjas/exportar?municipio=${INE}`],
  ["POST", `/api/franjas/exportar?municipio=${INE}`],
  ["POST", "/api/franjas/decisiones"],
  ["GET", "/api/franjas/mis-decisiones"],
  ["GET", "/api/franjas/mi-nota"],
  ["POST", `/api/exportar?municipio=${INE}`],
  ["GET", "/"],
  ["GET", "/index.html"],
  ["GET", "/robots.txt"],
  ["GET", "/avisos/x"],
  ["GET", "/dossier"],
  ["GET", "/api/exportar/"],
  ["GET", "/api/otra"],
];

test("H710 CA2: con la identidad de servicio, todo lo que no es GET de exportar da 403 vacío", async () => {
  const e = await montar();
  for (const [metodo, ruta] of TABLA) {
    const r = await e.pedir(ruta, {
      jwt: jwtServicio,
      metodo,
      cabeceras: { Origin: "https://paso-comun-revision.ejemplo.workers.dev" },
      cuerpo: metodo === "POST" ? "{}" : undefined,
    });
    assert.equal(r.status, 403, `${metodo} ${ruta}`);
    assert.equal((await cuerpo(r)).byteLength, 0, `${metodo} ${ruta}`);
  }
  assert.deepEqual(e.assets.llamadas, []);
  assert.deepEqual([...e.decisiones.objetos.keys()], []);
});

test("H710 CA3: sin SERVICIO_EXPORTAR, vacío o distinto, el JWT de servicio da 403 en todas las rutas", async () => {
  for (const valor of [undefined, "", CLIENT_ID.toUpperCase(), CLIENT_ID + " ", " " + CLIENT_ID, "otro", 5]) {
    const e = await montar({ SERVICIO_EXPORTAR: valor });
    for (const ruta of [...EXPORTAR, ...TABLA.map((t) => t[1])]) {
      const r = await e.pedir(ruta, { jwt: jwtServicio });
      assert.equal(r.status, 403, `${String(valor)} ${ruta}`);
      assert.equal((await cuerpo(r)).byteLength, 0);
    }
  }
});

test("H710 CA4: sin email, formas de service token no válidas dan 403", async () => {
  const malas = [
    { type: "user" },
    { type: undefined },
    { sub: "x" },
    { sub: undefined },
    { common_name: undefined },
    { common_name: "" },
    { common_name: "a".repeat(129) },
    { common_name: "con espacio" },
    { common_name: "con/barra" },
    { common_name: "añ" },
    { common_name: 5 },
  ];
  const e = await montar();
  for (const cambios of malas) {
    const jwt = await servicio(cambios);
    assert.equal(await motivo(jwt), "sin_identidad", JSON.stringify(cambios));
    const r = await e.pedir(EXPORTAR[0], { jwt });
    assert.equal(r.status, 403, JSON.stringify(cambios));
  }
  assert.equal(await motivo(await servicio({ common_name: "a".repeat(128) })), "ok");
  assert.equal(await motivo(await servicio({ email: "" })), "sin_identidad");
});

test("H710 CA4: firma, iss, aud o exp malos también dan 403 con la forma de servicio", async () => {
  const e = await montar();
  const otras = await generarClaves("clave-1");
  const jwts = [
    [await servicio({ iss: "https://otro.cloudflareaccess.com" }), "iss"],
    [await servicio({ aud: ["otro"] }), "aud"],
    [await servicio({ exp: Math.floor(INICIO_MS / 1000) - 1 }), "exp"],
    [await jwtValido(otras, { carga: { email: undefined, type: "app", sub: "", common_name: CLIENT_ID } }), "firma"],
  ];
  for (const [jwt, esperado] of jwts) {
    assert.equal(await motivo(jwt), esperado);
    assert.equal((await e.pedir(EXPORTAR[0], { jwt })).status, 403, esperado);
  }
});

test("H710 CA5: un JWT con email y common_name sigue el camino de persona e ignora common_name", async () => {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara([{ correo: CORREO, alias: "pc-1", roles: ["revisora"] }]),
    indices: INDICES,
    indicesIndicios: INDICES_INDICIOS,
    env: { SERVICIO_EXPORTAR: CLIENT_ID },
  });
  const jwt = await jwtValido(claves, { carga: { common_name: CLIENT_ID, type: "app", sub: "" } });
  assert.equal((await e.pedir(EXPORTAR[0], { jwt })).status, 403);
  assert.equal((await e.pedir("/", { jwt })).status, 200);
  const sin = await escenario({ claves, indices: INDICES });
  assert.equal((await sin.pedir("/", { jwt: await jwtValido(claves) })).status, 200);
});
