// Tests de `raices_tanda=1` en las exportaciones del Worker (historia #1078, hija 1 de #1077). Sin red: dobles de ASSETS (índice y `/traslados/tanda/…`) y de R2.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { OPERACIONES_MAX } from "../src/api.js";
import { INDICIOS } from "../src/colecciones.js";
import {
  MAX_CADENA_TANDA,
  MAX_TRASLADOS_TANDA,
  copiasDeTanda,
  validarTrasladosTanda,
} from "../src/decisiones.js";
import { ESQUEMA_GRUPOS } from "../src/grupos.js";
import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const o = (k) => `00000000000000a${k}`; // id de origen (ya no está en el índice)
const d = (k) => `00000000000000b${k}`; // id de destino
const D = (k) => String(k).repeat(64).slice(0, 64); // huella del destino (la del índice)
const O = (k) => String.fromCharCode(96 + k).repeat(64); // huella del origen
const OTRA = "f".repeat(64);
const N = 7;
const INDICE = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  indicios: Array.from({ length: N }, (_, i) => ({ tramo_id: d(i + 1), indicio: "x", tramo_sha256: D(i + 1), fichero: `${d(i + 1)}.json` })),
};
const T1 = "2027-01-10T10:00:00Z";
const T2 = "2027-01-11T10:00:00Z";
const T3 = "2027-01-12T10:00:00Z";
const NOTA = "Motivo de la revisión, sin más.";

const PERSONAS = [
  { correo: "ana@ejemplo.test", alias: "pc-1", roles: ["revisora"] },
  { correo: "beto@ejemplo.test", alias: "pc-2", roles: ["revisora"] },
  { correo: "cris@ejemplo.test", alias: "pc-3", roles: ["revisora"] },
  { correo: "fundador@ejemplo.test", alias: "murcialito", roles: ["revisora", "desempate", "exportar"] },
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

// Un par del mapa: origen `ido` con huella `sho` → destino `idd` con la huella del índice.
const par = (k, extra = {}) => ({
  destino: { tramo_id: d(k), tramo_sha256: D(k) },
  origenes: [{ tramo_id: o(k), tramo_sha256: O(k) }],
  solape: 0.9,
  ...extra,
});
const mapa = (pares, extra = {}) => ({
  esquema: "traslados_tanda@1",
  metodo: "traslado_revision@1",
  municipio: INE,
  tanda: "lote-1",
  criterio_origen: "discrepancia_trazados@4",
  criterio_destino: "discrepancia_trazados@5",
  umbral: 0.5,
  pares,
  sin_traslado: [],
  ...extra,
});
const TODOS = mapa([1, 2, 3, 4, 5, 6].map((k) => par(k)));

async function montar({ traslados = { [`tanda/${INE}`]: TODOS }, gruposIndicios = {}, indice = INDICE } = {}) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indicesIndicios: { [INE]: indice },
    gruposIndicios,
    traslados,
    env: { REVISION_DOBLE: "1" },
  });
  const yo = (alias) => ({
    mias: () => e.pedir(`/api/indicios/mis-decisiones?municipio=${INE}`, { jwt: jwts[alias] }),
    nota: (id) => e.pedir(`/api/indicios/mi-nota?municipio=${INE}&tramo_id=${id}`, { jwt: jwts[alias] }),
    exportar: () => e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts[alias] }),
    camposMias: () => e.pedir(`/api/campo/mis-registros?municipio=${INE}`, { jwt: jwts[alias] }),
    camposExportar: () => e.pedir(`/api/campo/exportar?municipio=${INE}`, { jwt: jwts[alias] }),
    decidir: (cuerpo) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/indicios/decisiones", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
        cuerpo: JSON.stringify(cuerpo),
      });
    },
  });
  return { e, yo };
}

const compacto = (iso) => iso.replace(/[-:]/g, "");
function poner(e, id, alias, iso, decision, sha, { nota, calificativos } = {}) {
  e.n = (e.n ?? 0) + 1;
  const hash = e.n.toString(16).padStart(16, "0");
  const clave = `decisiones-indicios/${INE}/${id}/${alias}/${compacto(iso)}-${hash}.json`;
  const doc = { esquema: "decision_indicio@1", decision_id: hash, municipio: INE, tramo_id: id, tramo_sha256: sha, decision, revisora: alias, decidido_en: iso };
  if (nota !== undefined) doc.nota = nota;
  const meta = { decision, sha, nota: nota === undefined ? "0" : "1" };
  if (calificativos !== undefined) meta.calificativos = calificativos.join(",");
  e.decisiones.objetos.set(clave, { valor: JSON.stringify(doc), customMetadata: meta });
}
function ponerCampo(e, id, alias, iso, resultado, sha, mes = "2027-01") {
  e.n = (e.n ?? 0) + 1;
  const hash = e.n.toString(16).padStart(16, "0");
  const clave = `campo/${INE}/indicios/${id}/${alias}/${compacto(iso)}-${hash}.json`;
  e.decisiones.objetos.set(clave, { valor: "{}", customMetadata: { resultado, sha, mes, fotos: "0" } });
}
const leer = async (r) => JSON.parse(await r.text());
const cuerpoDecidir = (k, decision, extra = {}) => ({ municipio: INE, tramo_id: d(k), tramo_sha256: D(k), decision, ...extra });


const hash = (e) => e.n.toString(16).padStart(16, "0"); // decision_id de la última entrada puesta
const clave = (v) => [v.tramo_id, v.revisora, v.decision_id];

// --- CA1 -----------------------------------------------------------------------------------------

test("H1078 CA1: sin raices_tanda=1 (o con otro valor) las exportaciones son idénticas byte a byte", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(e, d(1), "pc-3", T2, "aprobado", D(1));
  ponerCampo(e, o(2), "pc-1", T1, "comprobado_en_campo", O(2));
  const f = yo("murcialito");
  const base = await (await f.exportar()).text();
  for (const v of ["0", "true", "2", ""]) {
    const r = await e.pedir(`/api/indicios/exportar?municipio=${INE}&raices_tanda=${v}`, { jwt: jwts.murcialito });
    assert.equal(await r.text(), base);
    const c = await e.pedir(`/api/campo/exportar?municipio=${INE}&raices_tanda=${v}`, { jwt: jwts.murcialito });
    assert.equal(await c.text(), await (await f.camposExportar()).text());
  }
  assert.equal(JSON.parse(base).decisiones.length, 1);
});

// --- CA2 -----------------------------------------------------------------------------------------

const exportarRaices = (e, ruta = "indicios", alias = "murcialito") =>
  e.pedir(`/api/${ruta}/exportar?municipio=${INE}&raices_tanda=1`, { jwt: jwts[alias] }).then(leer);

test("H1078 CA2: con raices_tanda=1 salen las directas y la raíz de cada copia efectiva, con su id y su huella de origen", async () => {
  const { e } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1), { calificativos: undefined });
  const id1 = hash(e);
  poner(e, d(1), "pc-3", T3, "aprobado", D(1));
  const id3 = hash(e);
  // d(2): todas sus efectivas son copias.
  poner(e, o(2), "pc-1", T1, "aprobado", O(2), { calificativos: ["desplazado_transitable"] });
  const id4 = hash(e);
  poner(e, o(2), "pc-2", T2, "aprobado", O(2));
  const id5 = hash(e);
  const x = await exportarRaices(e);
  const por = (id) => x.decisiones.filter((v) => v.tramo_id === id).map((v) => [v.revisora, v.decision_id, v.tramo_sha256]);
  assert.deepEqual(por(d(1)), [["pc-3", id3, D(1)]]);
  assert.deepEqual(por(o(1)), [["pc-1", id1, O(1)]]);
  assert.deepEqual(por(o(2)), [["pc-1", id4, O(2)], ["pc-2", id5, O(2)]]);
  const r4 = x.decisiones.find((v) => v.decision_id === id4);
  assert.equal(r4.decision, "aprobado");
  assert.equal(r4.decidido_en, T1);
  assert.deepEqual(r4.calificativos, ["desplazado_transitable"]);
  assert.equal(r4.modalidad, x.decisiones.find((v) => v.decision_id === id3).modalidad);
  assert.equal(x.resumen.decisiones_exportadas, 4);
});

// --- CA3 -----------------------------------------------------------------------------------------

test("H1078 CA3: sin mapa o con un mapa que no vale la respuesta es la de siempre; traslados_backoffice@1 nunca emite raíz", async () => {
  for (const traslados of [{}, { [`tanda/${INE}`]: { ...TODOS, municipio: "28001" } }]) {
    const { e } = await montar({ traslados });
    poner(e, o(1), "pc-1", T1, "aprobado", O(1));
    poner(e, d(1), "pc-3", T2, "aprobado", D(1));
    const con = await e.pedir(`/api/indicios/exportar?municipio=${INE}&raices_tanda=1`, { jwt: jwts.murcialito });
    const sin = await e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts.murcialito });
    assert.equal(await con.text(), await sin.text());
  }
  const fichero = {
    esquema: "traslados_backoffice@1",
    municipio: INE,
    coleccion: "indicios",
    decisiones: [{ id: d(1), sha: D(1), revisora: "pc-1", decision: "aprobado", decidido_en: T1, origen: { id: o(1), sha: O(1) } }],
  };
  const { e } = await montar({ traslados: { [`indicios/${INE}`]: fichero, [`tanda/${INE}`]: TODOS } });
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(e, d(1), "pc-3", T2, "aprobado", D(1));
  const x = await exportarRaices(e);
  assert.equal(x.decisiones.some((v) => v.tramo_id === o(1)), false);
});

// --- CA4 -----------------------------------------------------------------------------------------

test("H1078 CA4: no_exportados no cambia y las raíces no suman a fuera_del_indice", async () => {
  const { e } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(e, o(1), "pc-2", T2, "aprobado", O(1));
  poner(e, o(3), "pc-1", T1, "aprobado", O(3)); // una sola persona: no resuelve, no se cuenta
  poner(e, d(2), "pc-1", T1, "aprobado", D(2)); // directa sin más: una_sola_decision
  const con = await exportarRaices(e);
  const sin = await leer(await e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts.murcialito }));
  const { fuera_del_indice: _a, ...restoCon } = con.resumen.no_exportados;
  const { fuera_del_indice: _b, ...restoSin } = sin.resumen.no_exportados;
  assert.deepEqual(restoCon, restoSin);
  // La raíz de o(1) se emite y ya no cuenta; la de o(3) (sin resolver) cuenta como siempre.
  assert.equal(con.resumen.no_exportados.fuera_del_indice, sin.resumen.no_exportados.fuera_del_indice - 1);
  assert.equal(con.decisiones.length, 2);
});

// --- CA5 -----------------------------------------------------------------------------------------

test("H1078 CA5: campo/exportar emite el registro raíz de cada copia de campo efectiva", async () => {
  const { e } = await montar();
  ponerCampo(e, o(1), "pc-1", T1, "comprobado_en_campo", O(1));
  const reg = [...e.decisiones.objetos.keys()].find((k) => k.startsWith(`campo/${INE}/indicios/${o(1)}/`)).split("-").pop().replace(".json", "");
  ponerCampo(e, o(2), "pc-1", T1, "comprobado_en_campo", OTRA); // otra huella: no viaja
  const x = await exportarRaices(e, "campo");
  const raices = x.registros.filter((r) => r.id === o(1));
  assert.deepEqual(raices.map((r) => [r.coleccion, r.huella, r.registro_id, r.revisora, r.resultado, r.mes]), [
    ["indicios", O(1), reg, "pc-1", "comprobado_en_campo", "2027-01"],
  ]);
  assert.equal(Object.hasOwn(raices[0], "indicio"), false);
  assert.equal(x.registros.some((r) => r.id === o(2) || r.id === d(1)), false);
  const sin = await leer(await e.pedir(`/api/campo/exportar?municipio=${INE}`, { jwt: jwts.murcialito }));
  assert.equal(sin.registros.length, 0);
});

// --- CA6 -----------------------------------------------------------------------------------------

test("H1078 CA6: el decision_id de la raíz no aparece en ninguna respuesta al navegador", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1), { nota: NOTA });
  const id = hash(e);
  poner(e, o(1), "pc-2", T2, "aprobado", O(1), { nota: NOTA });
  const id2 = hash(e);
  assert.ok((await (await e.pedir(`/api/indicios/exportar?municipio=${INE}&raices_tanda=1`, { jwt: jwts.murcialito })).text()).includes(id));
  for (const alias of ["pc-1", "pc-2", "murcialito"]) {
    for (const t of [await yo(alias).mias(), await yo(alias).nota(d(1)), await yo(alias).camposMias()]) {
      const texto = await t.text();
      assert.equal(texto.includes(id) || texto.includes(id2), false);
    }
  }
});

// --- CA7 -----------------------------------------------------------------------------------------

test("H1078 CA7: cadena de 8 orígenes y dos personas que decidieron sobre generaciones distintas", async () => {
  const c = (k) => `00000000000000c${k}`;
  const H = (k) => "ab".repeat(31) + k.toString(16).padStart(2, "0");
  const origenes = Array.from({ length: 8 }, (_, k) => ({ tramo_id: c(k), tramo_sha256: H(k) }));
  const { e } = await montar({ traslados: { [`tanda/${INE}`]: mapa([par(1, { origenes })]) } });
  poner(e, c(7), "pc-1", T1, "aprobado", H(7));
  const idA = hash(e);
  poner(e, c(0), "pc-2", T2, "aprobado", H(0));
  const idB = hash(e);
  const x = await exportarRaices(e);

  assert.deepEqual(x.decisiones.map(clave), [[c(7), "pc-1", idA], [c(0), "pc-2", idB]]);
  assert.deepEqual(x.decisiones.map((v) => v.tramo_sha256), [H(7), H(0)]);
});
