// Tests de la API de decisiones de franjas (historia #773, ADR 0135 §4). Sin red.
// Misma API que la de indicios, con su propio prefijo de R2, índice, esquemas y un id `<señal>/<pieza>`.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { FRANJAS, MOTIVOS_INDICIOS, STRIP_ID_RE } from "../src/colecciones.js";
import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const IDS = [
  "parcela_en_franja/2804301,2-3",
  "parcela_en_franja/2804302",
  "estrechamiento_via_pecuaria/2804303-1",
  "estrechamiento_via_pecuaria/2804304",
];
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const INDICE = {
  esquema: "indice_paquetes_franjas@1",
  municipio: INE,
  franjas: IDS.map((id, i) => ({ franja_id: id, franja_sha256: SHA(i + 1), fichero: `${id}.json` })),
};
const INDICE_INDICIOS = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  indicios: [{ tramo_id: "00000000000000a1", tramo_sha256: SHA(1) }],
};
const [F1, F2, F3] = IDS;
const NOTA = "Motivo de la revisión sin más.";
const PERSONAS = [
  { correo: "ana@ejemplo.test", alias: "pc-1", roles: ["revisora"] },
  { correo: "beto@ejemplo.test", alias: "pc-2", roles: ["revisora"] },
  { correo: "cris@ejemplo.test", alias: "pc-3", roles: ["revisora"] },
  { correo: "fundador@ejemplo.test", alias: "murcialito", roles: ["revisora", "desempate", "exportar"] },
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

async function montar({ doble = "1" } = {}) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indicesIndicios: { [INE]: INDICE_INDICIOS },
    indicesFranjas: { [INE]: INDICE },
    env: { REVISION_DOBLE: doble ?? "0" },
  });
  const yo = (alias) => ({
    decidir: async (cuerpo, { cabeceras = {}, texto } = {}) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/franjas/decisiones", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN, ...cabeceras },
        cuerpo: texto ?? JSON.stringify(cuerpo),
      });
    },
    mias: (ine = INE) => e.pedir(`/api/franjas/mis-decisiones?municipio=${ine}`, { jwt: jwts[alias] }),
    nota: (id) => e.pedir(`/api/franjas/mi-nota?municipio=${INE}&franja_id=${encodeURIComponent(id)}`, { jwt: jwts[alias] }),
    exportar: (ine = INE) => e.pedir(`/api/franjas/exportar?municipio=${ine}`, { jwt: jwts[alias] }),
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

test("H773 CA1: una decisión válida da 201 y deja un decision_franja@1 bajo decisiones-franjas/<ine>/<señal>/<pieza>/<alias>/", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir(cuerpoDe(F2, "rechazado", { nota: NOTA }));
  assert.equal(r.status, 201);
  const { decision_id: id, decidido_en: instante } = await leer(r);
  const [clave] = claves_(e);
  assert.equal(clave, `decisiones-franjas/${INE}/${F2}/pc-1/${instante.replace(/[-:]/g, "")}-${id}.json`);
  assert.deepEqual(JSON.parse(e.decisiones.objetos.get(clave).valor), {
    esquema: "decision_franja@1",
    decision_id: id,
    municipio: INE,
    franja_id: F2,
    franja_sha256: SHA(2),
    decision: "rechazado",
    revisora: "pc-1",
    decidido_en: instante,
    nota: NOTA,
  });
  assert.deepEqual(e.decisiones.objetos.get(clave).customMetadata, { decision: "rechazado", sha: SHA(2), nota: "1" });
});

test("H773 CA1: solo aprobado o rechazado, id con forma de franja, huella del índice y rechazo con nota", async () => {
  const { e, yo } = await montar();
  const ok = cuerpoDe(F1, "aprobado");
  const casos = [
    ["peticion_no_valida", 400, cuerpoDe(F1, "dudoso")],
    ["peticion_no_valida", 400, { ...ok, franja_id: "otra_senal/2804301" }],
    ["peticion_no_valida", 400, { ...ok, franja_id: "parcela_en_franja/2804301,2-3/x" }],
    ["peticion_no_valida", 400, { ...ok, franja_id: "parcela_en_franja/280430" }],
    ["peticion_no_valida", 400, { ...ok, tramo_id: "00000000000000a1" }],
    ["peticion_no_valida", 400, { ...ok, calificativos: ["estrechamiento_requiere_deslinde"] }],
    ["huella_caducada", 409, { ...ok, franja_sha256: SHA(7) }],
    ["municipio_desconocido", 404, { ...ok, municipio: "28001" }],
  ];
  for (const [codigo, estado, cuerpo] of casos) {
    const r = await yo("pc-1").decidir(cuerpo);
    assert.equal(r.status, estado, codigo);
    const texto = await r.text();
    assert.deepEqual(JSON.parse(texto), { error: codigo });
    assert.ok(!texto.includes("pc-1") && !texto.includes("ilegal") && !texto.includes("2804301") && !texto.includes("28043A"));
  }
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H773 CA5: ningún error repite un valor recibido y una nota con referencia, localizador o palabra vetada se rechaza", async () => {
  const { e, yo } = await montar();
  const casos = [
    ["nota_no_valida", 422, cuerpoDe(F1, "rechazado")],
    ["nota_no_valida", 422, cuerpoDe(F1, "aprobado", { nota: "es ilegal" })],
    ["nota_no_valida", 422, cuerpoDe(F1, "aprobado", { nota: "ver 28043A00100001 aquí" })],
    ["nota_no_valida", 422, cuerpoDe(F1, "aprobado", { nota: "ver ?poligono=3&parcela=5" })],
  ];
  for (const [codigo, estado, cuerpo] of casos) {
    const r = await yo("pc-1").decidir(cuerpo);
    assert.equal(r.status, estado, codigo);
    const texto = await r.text();
    assert.deepEqual(JSON.parse(texto), { error: codigo });
    assert.ok(!texto.includes("pc-1") && !texto.includes("ilegal") && !texto.includes("2804301") && !texto.includes("28043A"));
  }
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H773 CA3: el id con «,n» y «-k» se guarda, se lista, da su nota y se exporta", async () => {
  const { e, yo } = await montar();
  assert.ok(STRIP_ID_RE.test("parcela_en_franja/2804301,2-3"));
  assert.equal((await yo("pc-1").decidir(cuerpoDe(F1, "rechazado", { nota: NOTA }))).status, 201);
  assert.equal((await yo("pc-2").decidir(cuerpoDe(F1, "rechazado", { nota: NOTA }))).status, 201);
  assert.ok(claves_(e)[0].startsWith(`decisiones-franjas/${INE}/parcela_en_franja/2804301,2-3/pc-1/`));
  const mis = await leer(await yo("pc-1").mias());
  assert.equal(mis.esquema, "mis_decisiones_franjas@1");
  assert.deepEqual(mis.decisiones.map((d) => [d.franja_id, d.franja_sha256, d.decision, d.vigente]), [[F1, SHA(1), "rechazado", true]]);
  const nota = await leer(await yo("pc-1").nota(F1));
  assert.equal(nota.esquema, "mi_nota_franja@1");
  assert.deepEqual([nota.franja_id, nota.decision, nota.nota], [F1, "rechazado", NOTA]);
  const sin = await leer(await yo("pc-1").nota(F2));
  assert.deepEqual([sin.decision, sin.nota], [null, null]);
  assert.equal((await yo("pc-1").nota("parcela_en_franja/x")).status, 400);
  const x = await leer(await yo("pc-9").exportar());
  assert.equal(x.esquema, "exportacion_franjas@1");
  assert.deepEqual(x.decisiones.map((d) => [d.franja_id, d.franja_sha256, d.revisora, d.modalidad]), [
    [F1, SHA(1), "pc-1", "doble"],
    [F1, SHA(1), "pc-2", "doble"],
  ]);
  assert.deepEqual(Object.keys(x.resumen), ["franjas_con_decisiones", "franjas_exportadas", "decisiones_exportadas", "no_exportados"]);
  assert.deepEqual(Object.keys(x.resumen.no_exportados), [...MOTIVOS_INDICIOS]);
  assert.ok(!JSON.stringify(x).includes(NOTA));
});

test("H773 CA2: cerrados, disputas, motivos de no exportación y permisos", async () => {
  const { e, yo } = await montar();
  assert.equal((await yo("pc-9").decidir(cuerpoDe(F1, "aprobado"))).status, 403);
  assert.equal((await yo("pc-1").exportar()).status, 403);
  await yo("pc-1").decidir(cuerpoDe(F1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(F1, "aprobado"));
  assert.equal((await yo("pc-3").decidir(cuerpoDe(F1, "aprobado"))).status, 409);
  await yo("pc-1").decidir(cuerpoDe(F2, "aprobado"));
  await yo("pc-1").decidir(cuerpoDe(F3, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(F3, "rechazado", { nota: NOTA }));
  const t = await leer(await yo("murcialito").mias());
  assert.deepEqual(t.cerrados, [F1]);
  assert.deepEqual(t.disputas.map((d) => d.franja_id), [F3]);
  assert.ok(!("disputas" in (await leer(await yo("pc-3").mias()))));
  const x = await leer(await yo("pc-9").exportar());
  assert.deepEqual(x.resumen.no_exportados, {
    una_sola_decision: 1,
    disputa_sin_desempate: 1,
    huella_caducada: 0,
    fuera_del_indice: 0,
    inconsistente: 0,
  });
  e.assets.fetch = ((original) => async (rq) => {
    if (new URL(rq.url).pathname === `/paquetes-franjas/${INE}/indice.json`) {
      return new Response(JSON.stringify({ ...INDICE, franjas: [{ franja_id: F1, franja_sha256: SHA(8) }] }));
    }
    return original(rq);
  })(e.assets.fetch.bind(e.assets));
  const z = await leer(await yo("pc-9").exportar());
  assert.equal(z.resumen.no_exportados.huella_caducada, 1);
  assert.equal(z.resumen.no_exportados.fuera_del_indice, 2);
  assert.equal((await leer(await yo("pc-1").mias())).decisiones.find((d) => d.franja_id === F1).vigente, false);
});

test("H773 CA2: en transición una sola decisión sale como simple", async () => {
  const { yo } = await montar({ doble: null });
  await yo("pc-1").decidir(cuerpoDe(F2, "aprobado"));
  const x = await leer(await yo("pc-9").exportar());
  assert.equal(x.regimen, "transicion");
  assert.deepEqual(x.decisiones.map((d) => d.modalidad), ["simple"]);
});

test("H773 CA3: las listas de decisiones-franjas/ no ven decisiones/ ni decisiones-indicios/, ni a la inversa", async () => {
  const { e, yo } = await montar();
  const poner = (prefijo, id) =>
    e.decisiones.objetos.set(`${prefijo}/${INE}/${id}/pc-1/20271231T100000Z-0000000000000001.json`, {
      valor: "{}",
      customMetadata: { decision: "aprobado", sha: SHA(1), nota: "0" },
    });
  poner("decisiones", "0000000000000001");
  poner("decisiones-indicios", "00000000000000a1");
  await yo("pc-1").decidir(cuerpoDe(F1, "aprobado"));
  const prefijos = [];
  const original = e.decisiones.list.bind(e.decisiones);
  e.decisiones.list = async (o) => {
    prefijos.push(o.prefix);
    return original(o);
  };
  const x = await leer(await yo("pc-9").exportar());
  assert.equal(x.resumen.franjas_con_decisiones, 1);
  assert.ok(prefijos.every((p) => p.startsWith("decisiones-franjas/")));
  prefijos.length = 0;
  for (const ruta of [`/api/indicios/exportar?municipio=${INE}`]) await e.pedir(ruta, { jwt: jwts["pc-9"] });
  await e.pedir(`/api/exportar?municipio=${INE}`, { jwt: jwts["pc-9"] });
  assert.ok(prefijos.every((p) => !p.startsWith("decisiones-franjas/")));
  assert.equal(FRANJAS.claveRe.test(`decisiones-indicios/${INE}/${F1}/pc-1/20271231T100000Z-0000000000000001.json`), false);
});
