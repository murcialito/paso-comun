// Exportación de decisiones sobre los tramos de origen de un tramo unido por fuente de contraste
// (historia #759, ADR 0133 §6). Sin red.
//
// El índice de indicios gana, solo en las entradas unidas, `origenes` = [{tramo_id, tramo_sha256}]
// con la huella de cada origen antes de unir. Un `rechazado` sobre un origen con esa huella se
// exporta con ella; una aprobación, nunca (sigue `fuera_del_indice` o `huella_caducada`).

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { CANDIDATOS, INDICIOS } from "../src/colecciones.js";
import { escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28170";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const A = "00000000000000a1"; // origen que conserva el id (Catastro)
const B = "00000000000000b2"; // origen absorbido (IGN)
const OTRO = "00000000000000c3";
const SHA = (c) => c.repeat(64);
const NOTA = "Se ve transitable.";

const ANTES = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  nombre_municipio: "Municipio",
  indicios: [
    { tramo_id: A, indicio: "x", tramo_sha256: SHA("1"), fichero: `${A}.json` },
    { tramo_id: B, indicio: "y", tramo_sha256: SHA("2"), fichero: `${B}.json` },
    { tramo_id: OTRO, indicio: "z", tramo_sha256: SHA("3"), fichero: `${OTRO}.json` },
  ],
};
const DESPUES = {
  ...ANTES,
  indicios: [
    {
      tramo_id: A,
      indicio: "x",
      tramo_sha256: SHA("9"),
      fichero: `${A}.json`,
      origenes: [
        { tramo_id: A, tramo_sha256: SHA("1") },
        { tramo_id: B, tramo_sha256: SHA("2") },
      ],
    },
    { tramo_id: OTRO, indicio: "z", tramo_sha256: SHA("3"), fichero: `${OTRO}.json` },
  ],
};
const PERSONAS = [
  { correo: "ana@ejemplo.test", alias: "pc-1", roles: ["revisora"] },
  { correo: "beto@ejemplo.test", alias: "pc-2", roles: ["revisora"] },
  { correo: "fundador@ejemplo.test", alias: "murcialito", roles: ["revisora", "desempate", "exportar"] },
];

let claves;
const jwts = {};
let restaurar;

before(async () => {
  restaurar = prohibirRed();
  claves = await generarClaves("clave-1");
  for (const p of PERSONAS) jwts[p.alias] = await jwtValido(claves, { carga: { email: p.correo } });
});

after(() => restaurar());

async function montar(doble = "0") {
  const e = await escenario({
    // #1047: estos casos rechazan sin motivo; el motivo obligatorio se prueba en motivo-rechazo.test.mjs.
    exigirMotivoRechazo: false,
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indicesIndicios: { [INE]: ANTES },
    env: { REVISION_DOBLE: doble },
  });
  const decidir = async (alias, id, sha, decision) => {
    e.tiempo.avanzar(2000);
    const r = await e.pedir("/api/indicios/decisiones", {
      jwt: jwts[alias],
      metodo: "POST",
      cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
      cuerpo: JSON.stringify({
        municipio: INE,
        tramo_id: id,
        tramo_sha256: sha,
        decision,
        nota: decision === "rechazado" ? NOTA : undefined,
      }),
    });
    assert.equal(r.status, 201);
  };
  // Vuelve a armar el backoffice con el índice unido.
  const armarUnido = (indice = DESPUES) => {
    const original = e.assets.fetch.bind(e.assets);
    e.assets.fetch = async (rq) =>
      new URL(rq.url).pathname === `/paquetes-indicios/${INE}/indice.json`
        ? new Response(JSON.stringify(indice))
        : original(rq);
  };
  const exportar = async () => {
    e.tiempo.avanzar(2000);
    const r = await e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts.murcialito });
    assert.equal(r.status, 200);
    return JSON.parse(await r.text());
  };
  return { decidir, armarUnido, exportar };
}

const fila = (d) => [d.tramo_id, d.tramo_sha256, d.decision, d.revisora, d.modalidad];

test("H759 CA11: un rechazo sobre el origen absorbido se exporta con su huella de origen", async () => {
  const { decidir, armarUnido, exportar } = await montar();
  await decidir("pc-1", B, SHA("2"), "rechazado");
  armarUnido();
  const x = await exportar();
  assert.deepEqual(x.decisiones.map(fila), [[B, SHA("2"), "rechazado", "pc-1", "simple"]]);
  assert.equal(x.resumen.no_exportados.fuera_del_indice, 0);
  assert.equal(x.resumen.no_exportados.huella_caducada, 0);
  assert.deepEqual(Object.keys(x), ["esquema", "municipio", "exportado_en", "regimen", "decisiones", "resumen"]);
});

test("H759 CA11: un rechazo sobre el origen que conserva el id se exporta con su huella de origen", async () => {
  const { decidir, armarUnido, exportar } = await montar();
  await decidir("pc-1", A, SHA("1"), "rechazado");
  armarUnido();
  const x = await exportar();
  assert.deepEqual(x.decisiones.map(fila), [[A, SHA("1"), "rechazado", "pc-1", "simple"]]);
  assert.equal(x.resumen.no_exportados.huella_caducada, 0);
});

test("H759 CA11: una aprobación sobre un origen no se exporta (fuera del índice o caducada)", async () => {
  const { decidir, armarUnido, exportar } = await montar();
  await decidir("pc-1", A, SHA("1"), "aprobado");
  await decidir("pc-2", B, SHA("2"), "aprobado");
  armarUnido();
  const x = await exportar();
  assert.deepEqual(x.decisiones, []);
  assert.equal(x.resumen.no_exportados.huella_caducada, 1);
  assert.equal(x.resumen.no_exportados.fuera_del_indice, 1);
});

test("H759 CA11: un rechazo con una huella que no es la de origen sigue fuera", async () => {
  const { decidir, armarUnido, exportar } = await montar();
  await decidir("pc-1", B, SHA("2"), "rechazado");
  // El índice unido declara otra huella de origen para B: el rechazo no se vio sobre ella.
  armarUnido({
    ...DESPUES,
    indicios: DESPUES.indicios.map((t) =>
      t.origenes ? { ...t, origenes: [t.origenes[0], { tramo_id: B, tramo_sha256: SHA("7") }] } : t,
    ),
  });
  const x = await exportar();
  assert.deepEqual(x.decisiones, []);
  assert.equal(x.resumen.no_exportados.fuera_del_indice, 1);
});

test("H759 CA12: rechazo en un origen y aprobación en el otro: sale el rechazo, la aprobación no", async () => {
  const { decidir, armarUnido, exportar } = await montar();
  await decidir("pc-1", A, SHA("1"), "rechazado");
  await decidir("pc-2", B, SHA("2"), "aprobado");
  armarUnido();
  const x = await exportar();
  assert.deepEqual(x.decisiones.map(fila), [[A, SHA("1"), "rechazado", "pc-1", "simple"]]);
  assert.equal(x.resumen.no_exportados.fuera_del_indice, 1);
});

test("H759 CA11: con doble revisión un rechazo solo sigue igual que hoy (una sola decisión)", async () => {
  const { decidir, armarUnido, exportar } = await montar("1");
  await decidir("pc-1", B, SHA("2"), "rechazado");
  armarUnido();
  const x = await exportar();
  assert.deepEqual(x.decisiones, []);
  // La primera resolución (fuera del índice) es la que cuenta si la segunda no exporta.
  assert.equal(x.resumen.no_exportados.fuera_del_indice, 1);
});

test("H759 CA15: solo la colección de indicios lee `origenes`", () => {
  assert.equal(INDICIOS.campoOrigenes, "origenes");
  assert.equal(CANDIDATOS.campoOrigenes, undefined);
});
