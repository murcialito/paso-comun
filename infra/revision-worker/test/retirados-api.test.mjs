// Tests de la API de decisiones con trozos retirados por #416 (historia #784, ADR 0138 §5). Sin red.
// Un trozo retirado es un elemento más de la colección `franjas`: id `retirado/<pieza>/<k>`, misma
// huella del índice, mismas reglas que una franja. Los casos se llaman `H784 CA<n>: …`.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { FRANJAS, STRIP_ID_RE, STRIP_ITEM_ID_RE, WITHDRAWN_STRIP_ID_RE } from "../src/colecciones.js";
import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const IDS = ["parcela_en_franja/2804301,2-3", "retirado/2804301,2-3/2", "retirado/2804302-2/1", "retirado/2804302-2/9999"];
const [F1, R1, R2, R3] = IDS;
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const INDICE = {
  esquema: "indice_paquetes_franjas@1",
  municipio: INE,
  franjas: IDS.map((id, i) => ({
    franja_id: id,
    franja_sha256: SHA(i + 1),
    fichero: `${id}.json`,
    ...(id.startsWith("retirado/") ? { origen: "retirado", motivo: "Retirado del mapa por suelo urbano; señal de franja media o alta" } : {}),
  })),
};
const INDICE_INDICIOS = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  indicios: [{ tramo_id: "00000000000000a1", tramo_sha256: SHA(1) }],
};
const NOTA = "Motivo de la revisión sin más.";
const PERSONAS = [
  { correo: "ana@ejemplo.test", alias: "pc-1", roles: ["revisora"] },
  { correo: "beto@ejemplo.test", alias: "pc-2", roles: ["revisora"] },
  { correo: "solo-exportar@ejemplo.test", alias: "pc-9", roles: ["exportar"] },
  { correo: CORREO, alias: "pc-8", roles: ["revisora"] },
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

async function montar() {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indicesIndicios: { [INE]: INDICE_INDICIOS },
    indicesFranjas: { [INE]: INDICE },
    env: { REVISION_DOBLE: "1" },
  });
  const yo = (alias) => ({
    decidir: async (cuerpo, { texto } = {}) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/franjas/decisiones", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
        cuerpo: texto ?? JSON.stringify(cuerpo),
      });
    },
    mias: () => e.pedir(`/api/franjas/mis-decisiones?municipio=${INE}`, { jwt: jwts[alias] }),
    nota: (id) => e.pedir(`/api/franjas/mi-nota?municipio=${INE}&franja_id=${encodeURIComponent(id)}`, { jwt: jwts[alias] }),
    exportar: () => e.pedir(`/api/franjas/exportar?municipio=${INE}`, { jwt: jwts[alias] }),
  });
  return { e, yo };
}

const cuerpoDe = (id, decision, extra = {}) => ({
  municipio: INE,
  franja_id: id,
  franja_sha256: SHA(IDS.indexOf(id) + 1),
  decision,
  ...extra,
});
const leer = async (r) => JSON.parse(await r.text());
const claves_ = (e) => [...e.decisiones.objetos.keys()];

test("H784 CA1: un franja_id retirado/<pieza>/<k> con la huella del índice se guarda bajo decisiones-franjas/<ine>/retirado/<pieza>/<k>/<alias>/", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir(cuerpoDe(R2, "rechazado", { nota: NOTA }));
  assert.equal(r.status, 201);
  const { decision_id: id, decidido_en: instante } = await leer(r);
  const [clave] = claves_(e);
  assert.equal(clave, `decisiones-franjas/${INE}/${R2}/pc-1/${instante.replace(/[-:]/g, "")}-${id}.json`);
  assert.deepEqual(JSON.parse(e.decisiones.objetos.get(clave).valor), {
    esquema: "decision_franja@1",
    decision_id: id,
    municipio: INE,
    franja_id: R2,
    franja_sha256: SHA(3),
    decision: "rechazado",
    revisora: "pc-1",
    decidido_en: instante,
    nota: NOTA,
  });
});

test("H784 CA1: las mismas reglas que una franja: sin dudoso, rechazo con nota, huella del índice y nada fuera del índice", async () => {
  const { e, yo } = await montar();
  const casos = [
    ["peticion_no_valida", 400, cuerpoDe(R1, "dudoso")],
    ["peticion_no_valida", 400, { ...cuerpoDe(R1, "aprobado"), tramo_id: "00000000000000a1" }],
    ["huella_caducada", 409, { ...cuerpoDe(R1, "aprobado"), franja_sha256: SHA(7) }],
    ["nota_no_valida", 422, cuerpoDe(R1, "rechazado")],
    ["nota_no_valida", 422, cuerpoDe(R1, "aprobado", { nota: "es ilegal" })],
  ];
  for (const [codigo, estado, cuerpo] of casos) {
    const r = await yo("pc-1").decidir(cuerpo);
    assert.equal(r.status, estado, codigo);
    assert.deepEqual(JSON.parse(await r.text()), { error: codigo });
  }
  // Un id bien formado pero que el índice desplegado no trae no se guarda.
  const fuera = await yo("pc-1").decidir({ ...cuerpoDe(R1, "aprobado"), franja_id: "retirado/2804301,2-3/3" });
  assert.equal(fuera.status, 409);
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H784 CA1: mis-decisiones, mi-nota y exportar devuelven el trozo con las reglas de una franja (dos decisiones)", async () => {
  const { yo } = await montar();
  assert.equal((await yo("pc-1").decidir(cuerpoDe(R1, "aprobado"))).status, 201);
  const una = await leer(await yo("pc-9").exportar());
  assert.deepEqual(una.decisiones, []);
  assert.equal(una.resumen.no_exportados.una_sola_decision, 1);
  assert.equal((await yo("pc-2").decidir(cuerpoDe(R1, "aprobado"))).status, 201);
  const mis = await leer(await yo("pc-1").mias());
  assert.equal(mis.esquema, "mis_decisiones_franjas@1");
  assert.deepEqual(mis.decisiones.map((d) => [d.franja_id, d.franja_sha256, d.decision, d.vigente]), [[R1, SHA(2), "aprobado", true]]);
  const nota = await leer(await yo("pc-1").nota(R1));
  assert.equal(nota.esquema, "mi_nota_franja@1");
  assert.deepEqual([nota.franja_id, nota.decision], [R1, "aprobado"]);
  const x = await leer(await yo("pc-9").exportar());
  assert.deepEqual(x.decisiones.map((d) => [d.franja_id, d.franja_sha256, d.revisora, d.modalidad]), [
    [R1, SHA(2), "pc-1", "doble"],
    [R1, SHA(2), "pc-2", "doble"],
  ]);
  assert.equal(x.resumen.franjas_exportadas, 1);
});

test("H784 CA2: retirado/2804301,2-3/2 se guarda, se lista y se exporta junto a una franja sin mezclarse", async () => {
  const { e, yo } = await montar();
  for (const id of [F1, R1]) {
    assert.equal((await yo("pc-1").decidir(cuerpoDe(id, "aprobado"))).status, 201);
    assert.equal((await yo("pc-2").decidir(cuerpoDe(id, "aprobado"))).status, 201);
  }
  const x = await leer(await yo("pc-9").exportar());
  assert.deepEqual([...new Set(x.decisiones.map((d) => d.franja_id))].sort(), [F1, R1].sort());
  assert.equal(x.resumen.franjas_con_decisiones, 2);
  const todas = [];
  const original = e.decisiones.list.bind(e.decisiones);
  e.decisiones.list = async (o) => {
    const r = await original(o);
    todas.push([o.prefix, r.objects.map((x) => x.key)]);
    return r;
  };
  await yo("pc-1").mias();
  // Una lista de franjas por señal no ve los objetos de `retirado/`, ni a la inversa.
  const deSenal = await original({ prefix: `decisiones-franjas/${INE}/parcela_en_franja/` });
  const deRetirado = await original({ prefix: `decisiones-franjas/${INE}/retirado/` });
  assert.equal(deSenal.objects.length, 2);
  assert.equal(deRetirado.objects.length, 2);
  assert.ok(deSenal.objects.every((o) => !o.key.includes("/retirado/")));
  assert.ok(deRetirado.objects.every((o) => o.key.includes("/retirado/")));
  // Un ordinal no es prefijo de otro: `/retirado/<pieza>/1/` no ve `/retirado/<pieza>/12/`.
  e.decisiones.objetos.set(`decisiones-franjas/${INE}/retirado/2804302-2/12/pc-1/20271231T100000Z-0000000000000001.json`, {
    valor: "{}",
    customMetadata: { decision: "aprobado", sha: SHA(1), nota: "0" },
  });
  const uno = await original({ prefix: `decisiones-franjas/${INE}/retirado/2804302-2/1/` });
  assert.equal(uno.objects.length, 0);
});

test("H784 CA2: retirado/<pieza>/0, con más de 4 cifras o con ceros a la izquierda se rechaza sin repetir el valor", async () => {
  const { e, yo } = await montar();
  assert.ok(WITHDRAWN_STRIP_ID_RE.test("retirado/2804301,2-3/2"));
  assert.ok(WITHDRAWN_STRIP_ID_RE.test("retirado/2804301/9999"));
  assert.ok(STRIP_ITEM_ID_RE.test("retirado/2804301/1") && STRIP_ITEM_ID_RE.test("parcela_en_franja/2804301"));
  assert.ok(!STRIP_ID_RE.test("retirado/2804301/1"), "STRIP_ID_RE sigue siendo solo el de las señales");
  const malos = ["retirado/2804301/0", "retirado/2804301/10000", "retirado/2804301/01", "retirado/2804301", "retirado/2804301/1/2", "retirado/280430/1", "retirado/2804301/-1"];
  for (const id of malos) {
    assert.equal(FRANJAS.idRe.test(id), false, id);
    const r = await yo("pc-1").decidir({ municipio: INE, franja_id: id, franja_sha256: SHA(1), decision: "aprobado" });
    assert.equal(r.status, 400, id);
    const texto = await r.text();
    assert.deepEqual(JSON.parse(texto), { error: "peticion_no_valida" });
    assert.ok(!texto.includes("2804301") && !texto.includes("retirado"), id);
    assert.equal((await yo("pc-1").nota(id)).status, 400, id);
  }
  assert.equal(e.decisiones.objetos.size, 0);
  // El ordinal máximo (4 cifras) sí vale.
  assert.equal((await yo("pc-1").decidir(cuerpoDe(R3, "aprobado"))).status, 201);
});
