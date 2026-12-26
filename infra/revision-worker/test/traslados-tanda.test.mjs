// Tests del mapa de traslados de una tanda en revisión en el Worker (historia #1045, hija C de
// #1037, ADR 0175). Sin red: dobles de ASSETS (índice y `/traslados/tanda/…`) y de R2.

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

// --- CA1 -----------------------------------------------------------------------------------------

test("H1045 CA1: la cola y la ficha ven la decisión de R2 sobre el id nuevo, con calificativos, instante y nota", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1), { nota: NOTA, calificativos: ["desplazado_transitable"] });
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones, [
    { tramo_id: d(1), tramo_sha256: D(1), decision: "aprobado", decidido_en: T1, vigente: true, calificativos: ["desplazado_transitable"] },
  ]);
  const n = await leer(await yo("pc-1").nota(d(1)));
  assert.equal(n.nota, NOTA);
  assert.equal(n.decidido_en, T1);
  assert.equal(n.tramo_sha256, D(1));
  // Registro ciego: otra persona no ve nada de pc-1.
  assert.deepEqual((await leer(await yo("pc-2").mias())).decisiones, []);
  assert.equal((await leer(await yo("pc-2").nota(d(1)))).decision, null);
});

test("H1045 CA1: el cierre cuenta las copias de dos personas y la cola las da en cerrados", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(e, o(1), "pc-2", T2, "aprobado", O(1));
  const r = await yo("pc-3").decidir(cuerpoDecidir(1, "aprobado"));
  assert.equal(r.status, 409);
  assert.equal((await leer(r)).error, "revision_completa");
  assert.deepEqual((await leer(await yo("pc-3").mias())).cerrados, [d(1)]);
  assert.equal(e.decisiones.objetos.size, 2);
});

test("H1045 CA1: el desempate ve la disputa entre copias y puede decidir; otra persona no", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1), { nota: NOTA });
  poner(e, o(1), "pc-2", T2, "rechazado", O(1), { nota: NOTA });
  const f = await leer(await yo("murcialito").mias());
  assert.deepEqual(f.disputas, [
    {
      tramo_id: d(1),
      tramo_sha256: D(1),
      decisiones: [
        { revisora: "pc-1", decision: "aprobado", decidido_en: T1 },
        { revisora: "pc-2", decision: "rechazado", decidido_en: T2 },
      ],
    },
  ]);
  assert.equal((await yo("pc-3").decidir(cuerpoDecidir(1, "aprobado"))).status, 409);
  const r = await yo("murcialito").decidir(cuerpoDecidir(1, "aprobado", { nota: NOTA }));
  assert.equal(r.status, 201);
});

test("H1045 CA1: la raíz no sale como propia sobre el id viejo", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  const m = await leer(await yo("pc-1").mias());
  assert.ok(!m.decisiones.some((x) => x.tramo_id === o(1)));
});

// --- CA2 -----------------------------------------------------------------------------------------

test("H1045 CA2: una aprobación con otra huella no viaja; un rechazo sí, sea cual sea su huella", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(e, o(2), "pc-1", T1, "aprobado", OTRA);
  poner(e, o(3), "pc-1", T1, "rechazado", OTRA, { nota: NOTA });
  const m = await leer(await yo("pc-1").mias());
  const por = Object.fromEntries(m.decisiones.map((x) => [x.tramo_id, x]));
  assert.equal(por[d(1)].decision, "aprobado");
  assert.equal(por[d(1)].vigente, true);
  assert.equal(por[d(2)], undefined);
  assert.equal(por[d(3)].decision, "rechazado");
  assert.equal(por[d(3)].vigente, true);
  // La que no viaja sigue como hoy: propia no vigente sobre su id de origen.
  assert.equal(por[o(2)].vigente, false);
});

test("H1045 CA2: dudoso no viaja", async () => {
  const { e, yo } = await montar();
  poner(e, o(4), "pc-1", T1, "dudoso", O(4));
  const m = await leer(await yo("pc-1").mias());
  assert.equal(m.decisiones.some((x) => x.tramo_id === d(4)), false);
});

test("H1045 CA2: una aprobación caducada más reciente impide que viaje el rechazo anterior de la misma persona", async () => {
  const { e, yo } = await montar();
  poner(e, o(5), "pc-1", T1, "rechazado", O(5), { nota: NOTA });
  poner(e, o(5), "pc-1", T2, "aprobado", OTRA);
  const m = await leer(await yo("pc-1").mias());
  assert.equal(m.decisiones.some((x) => x.tramo_id === d(5)), false);
  // Y al revés: el rechazo más reciente sí viaja aunque haya una aprobación caducada antes.
  poner(e, o(6), "pc-1", T1, "aprobado", OTRA);
  poner(e, o(6), "pc-1", T2, "rechazado", OTRA, { nota: NOTA });
  const m2 = await leer(await yo("pc-1").mias());
  assert.deepEqual(m2.decisiones.filter((x) => x.tramo_id === d(6)).map((x) => x.decision), ["rechazado"]);
});

test("H1045 CA2: copiasDeTanda elige la última entre los orígenes y, en empate, la del origen posterior", () => {
  const m = { pares: new Map([[d(1), { sha: D(1), origenes: [{ id: o(1), sha: O(1) }, { id: o(2), sha: O(2) }] }]]) };
  const e = (id, decision, sha, t) => new Map([["pc-1", { candidato: id, alias: "pc-1", decidido_en: t, decision, sha, nota: false }]]);
  const r = copiasDeTanda(m, INE, new Map([[o(1), e(o(1), "rechazado", O(1), T1)], [o(2), e(o(2), "rechazado", O(2), T1)]]), undefined);
  assert.equal(r.decisiones.get(d(1)).get("pc-1").origen.id, o(2));
  assert.ok(r.raices.has(`${o(2)}|pc-1|${T1}`));
});

// --- CA3 -----------------------------------------------------------------------------------------

test("H1045 CA3: entre la copia y una directa de la misma persona gana la más reciente; en empate, la regla de efectiva", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(e, d(1), "pc-1", T2, "rechazado", D(1), { nota: NOTA });
  let m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((x) => [x.decision, x.decidido_en]), [["rechazado", T2]]);
  // La copia más reciente gana a la directa.
  poner(e, o(2), "pc-1", T3, "rechazado", O(2), { nota: NOTA });
  poner(e, d(2), "pc-1", T1, "aprobado", D(2));
  m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.filter((x) => x.tramo_id === d(2)).map((x) => x.decision), ["rechazado"]);
  // Empate: la directa vigente.
  poner(e, o(3), "pc-1", T1, "aprobado", O(3));
  poner(e, d(3), "pc-1", T1, "rechazado", D(3), { nota: NOTA });
  m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.filter((x) => x.tramo_id === d(3)).map((x) => x.decision), ["rechazado"]);
});

test("H1045 CA3: con origen = destino la copia gana a la directa caducada de la que sale", async () => {
  const mismo = mapa([{ destino: { tramo_id: d(6), tramo_sha256: D(6) }, origenes: [{ tramo_id: d(6), tramo_sha256: O(6) }], solape: 1 }]);
  const { e, yo } = await montar({ traslados: { [`tanda/${INE}`]: mismo } });
  poner(e, d(6), "pc-1", T1, "aprobado", O(6), { nota: NOTA });
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((x) => [x.tramo_id, x.tramo_sha256, x.vigente]), [[d(6), D(6), true]]);
  assert.equal((await leer(await yo("pc-1").nota(d(6)))).nota, NOTA);
});

// --- CA4 -----------------------------------------------------------------------------------------

test("H1045 CA4: una decisión sobre el id de origen tomada después de calcular el mapa viaja igual", async () => {
  const { e, yo } = await montar();
  assert.deepEqual((await leer(await yo("pc-1").mias())).decisiones, []);
  poner(e, o(1), "pc-1", T3, "rechazado", O(1), { nota: NOTA });
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((x) => [x.tramo_id, x.decision, x.vigente]), [[d(1), "rechazado", true]]);
});

// --- CA5 -----------------------------------------------------------------------------------------

test("H1045 CA5: una decisión de grupo previa aparece sobre los dos tramos nuevos si los dos tienen pareja, y sobre uno si solo uno", async () => {
  const grupos = {
    esquema: ESQUEMA_GRUPOS,
    municipio: INE,
    metodo: "tramo_contenido@1",
    umbrales: { fraccion_minima: 0.9, tolerancia_m: 10, longitud_minima_m: 50, proporcion_minima: 0.5 },
    tramos_ambiguos: 0,
    grupos: [{ largo: d(1), corto: d(2), fraccion: 0.97, longitud_largo_m: 376, longitud_corto_m: 260 }],
  };
  // Una decisión de grupo son dos decisiones, una por tramo (#1025): se trasladan por tramo.
  const completo = await montar({ gruposIndicios: { [INE]: grupos } });
  poner(completo.e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(completo.e, o(2), "pc-1", T1, "aprobado", O(2));
  const a = await leer(await completo.yo("pc-1").mias());
  assert.deepEqual(a.decisiones.map((x) => x.tramo_id).sort(), [d(1), d(2)]);
  const mitad = await montar({ gruposIndicios: { [INE]: grupos }, traslados: { [`tanda/${INE}`]: mapa([par(1)]) } });
  poner(mitad.e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(mitad.e, o(2), "pc-1", T1, "aprobado", O(2));
  const b = await leer(await mitad.yo("pc-1").mias());
  assert.deepEqual(b.decisiones.filter((x) => x.vigente).map((x) => x.tramo_id), [d(1)]);
  // El desempate ve el conflicto de grupo con las copias.
  poner(completo.e, o(2), "pc-2", T2, "rechazado", O(2), { nota: NOTA });
  const f = await leer(await completo.yo("murcialito").mias());
  assert.equal(f.conflictos_grupo.length, 1);
});

// --- CA6 -----------------------------------------------------------------------------------------

const huellasIndice = new Map(INDICE.indicios.map((x) => [x.tramo_id, x.tramo_sha256]));
const MUTACIONES = {
  "clave de más": (m) => ({ ...m, extra: 1 }),
  "falta una clave": (m) => {
    const { umbral, ...resto } = m;
    return resto;
  },
  "otro municipio": (m) => ({ ...m, municipio: "28001" }),
  "otro esquema": (m) => ({ ...m, esquema: "traslados_tanda@2" }),
  "destino fuera del índice": (m) => ({ ...m, pares: [par(1, { destino: { tramo_id: "00000000000000e9", tramo_sha256: D(1) } })] }),
  "otra huella de destino": (m) => ({ ...m, pares: [par(1, { destino: { tramo_id: d(1), tramo_sha256: OTRA } })] }),
  "origen repetido": (m) => ({ ...m, pares: [par(1), par(2, { origenes: [{ tramo_id: o(1), tramo_sha256: O(1) }] })] }),
  "origen en sin_traslado": (m) => ({ ...m, sin_traslado: [{ tramo_id: o(1), motivo: "sin_pareja" }] }),
  "motivo desconocido": (m) => ({ ...m, sin_traslado: [{ tramo_id: o(9), motivo: "no_vigente" }] }),
  "destino repetido": (m) => ({ ...m, pares: [par(1), par(1, { origenes: [{ tramo_id: o(2), tramo_sha256: O(2) }] })] }),
  "origen con la huella del índice": (m) => ({ ...m, pares: [par(1, { origenes: [{ tramo_id: d(1), tramo_sha256: D(1) }] })] }),
  "origen en el índice sin ser su destino": (m) => ({ ...m, pares: [par(1, { origenes: [{ tramo_id: d(2), tramo_sha256: O(2) }] })] }),
  "solape fuera de rango": (m) => ({ ...m, pares: [par(1, { solape: 1.5 })] }),
  "id mal formado": (m) => ({ ...m, pares: [par(1, { origenes: [{ tramo_id: "xyz", tramo_sha256: O(1) }] })] }),
};

test("H1045 CA6: un mapa mal formado, de otro municipio, incoherente con el índice o con un origen repetido se ignora entero", async () => {
  const base = mapa([par(1), par(2)]);
  assert.notEqual(validarTrasladosTanda(base, INE, huellasIndice), null);
  for (const [nombre, mutar] of Object.entries(MUTACIONES)) {
    assert.equal(validarTrasladosTanda(mutar(base), INE, huellasIndice), null, nombre);
  }
  // Con el mapa roto, las respuestas son las de sin mapa (mismo cuerpo).
  const sin = await montar({ traslados: {} });
  poner(sin.e, o(1), "pc-1", T1, "rechazado", O(1), { nota: NOTA });
  const esperado = await (await sin.yo("pc-1").mias()).text();
  for (const [nombre, mutar] of Object.entries(MUTACIONES)) {
    const roto = mutar(base);
    const { e, yo } = await montar({ traslados: { [`tanda/${INE}`]: roto } });
    poner(e, o(1), "pc-1", T1, "rechazado", O(1), { nota: NOTA });
    assert.equal(await (await yo("pc-1").mias()).text(), esperado, nombre);
  }
});

test("H1045 CA6: una cadena más larga que MAX_CADENA_TANDA se ignora entero", () => {
  const ref = (k) => ({ tramo_id: `00000000000000c${k}`, tramo_sha256: O(1) });
  const de = (n) => mapa([par(1, { origenes: Array.from({ length: n }, (_, k) => ref(k)) })]);
  assert.equal(MAX_CADENA_TANDA, 8);
  assert.notEqual(validarTrasladosTanda(de(MAX_CADENA_TANDA), INE, huellasIndice), null);
  assert.equal(validarTrasladosTanda(de(MAX_CADENA_TANDA + 1), INE, huellasIndice), null);
  assert.equal(validarTrasladosTanda(mapa([par(1, { origenes: [] })]), INE, huellasIndice), null);
});

test("H1045 CA6: un mapa por encima del tope de bytes se ignora entero", async () => {
  const texto = JSON.stringify(mapa([par(1)], { tanda: "lote-1" })) + " ".repeat(MAX_TRASLADOS_TANDA);
  const { e, yo } = await montar({ traslados: { [`tanda/${INE}`]: texto } });
  poner(e, o(1), "pc-1", T1, "rechazado", O(1), { nota: NOTA });
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((x) => [x.tramo_id, x.vigente]), [[o(1), false]]);
});

// --- CA7 -----------------------------------------------------------------------------------------

test("H1045 CA7: con un traslados_backoffice@1 válido del municipio el mapa de tanda no se lee", async () => {
  const fichero = { esquema: "traslados_backoffice@1", municipio: INE, coleccion: "indicios", decisiones: [] };
  const con = await montar({ traslados: { [`indicios/${INE}`]: fichero, [`tanda/${INE}`]: TODOS } });
  poner(con.e, o(1), "pc-1", T1, "rechazado", O(1), { nota: NOTA });
  const m = await leer(await con.yo("pc-1").mias());
  assert.equal(m.decisiones.some((x) => x.tramo_id === d(1)), false);
  assert.equal(con.e.assets.llamadas.some((r) => r.startsWith("/traslados/tanda/")), false);
  const sin = await montar();
  await sin.yo("pc-1").mias();
  assert.equal(sin.e.assets.llamadas.filter((r) => r.startsWith("/traslados/tanda/")).length, 1);
});

// --- CA8 -----------------------------------------------------------------------------------------

test("H1045 CA8: la exportación no emite copias y un elemento con todas las efectivas copiadas no suma a no_exportados", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(e, o(1), "pc-2", T2, "aprobado", O(1));
  const x = await leer(await yo("murcialito").exportar());
  assert.deepEqual(x.decisiones, []);
  assert.equal(x.resumen.no_exportados.huella_caducada, 0);
  assert.equal(x.resumen.no_exportados.disputa_sin_desempate, 0);
  assert.equal(x.resumen.no_exportados.inconsistente, 0);
  assert.equal(x.resumen.decisiones_exportadas, 0);
});

test("H1045 CA8: con una copia y una directa de acuerdo solo sale la directa", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1));
  poner(e, d(1), "pc-3", T2, "aprobado", D(1));
  const x = await leer(await yo("murcialito").exportar());
  assert.deepEqual(x.decisiones.map((v) => [v.tramo_id, v.revisora]), [[d(1), "pc-3"]]);
});

// --- CA9 -----------------------------------------------------------------------------------------

test("H1045 CA9: una comprobación de campo con la huella del origen viaja; con otra huella, no; campo/exportar no emite la copia", async () => {
  const { e, yo } = await montar();
  ponerCampo(e, o(1), "pc-1", T1, "comprobado_en_campo", O(1));
  ponerCampo(e, o(2), "pc-1", T1, "comprobado_en_campo", OTRA);
  const m = await leer(await yo("pc-1").camposMias());
  const nuevos = m.registros.filter((r) => r.id === d(1) || r.id === d(2));
  assert.deepEqual(nuevos.map((r) => [r.coleccion, r.id, r.vigente, r.mes]), [["indicios", d(1), true, "2027-01"]]);
  const x = await leer(await yo("murcialito").camposExportar());
  assert.equal(x.registros.some((r) => r.id === d(1) || r.id === d(2)), false);
});

test("H1045 CA9: las copias de campo de una persona no se ven desde otra", async () => {
  const { e, yo } = await montar();
  ponerCampo(e, o(1), "pc-1", T1, "no_comprobable", O(1));
  assert.deepEqual((await leer(await yo("pc-2").camposMias())).registros, []);
});

// --- CA10 ----------------------------------------------------------------------------------------

test("H1045 CA10: decidir y mi-nota con mapa no pasan de OPERACIONES_MAX", async () => {
  const { e, yo } = await montar();
  poner(e, o(1), "pc-1", T1, "aprobado", O(1), { nota: NOTA });
  poner(e, o(1), "pc-2", T2, "rechazado", O(1), { nota: NOTA });
  for (const llamar of [
    () => yo("murcialito").decidir(cuerpoDecidir(1, "aprobado", { nota: NOTA })),
    () => yo("pc-1").nota(d(1)),
    () => yo("pc-1").mias(),
  ]) {
    e.decisiones.operaciones = 0;
    e.assets.llamadas.length = 0;
    const r = await llamar();
    assert.ok(r.status === 200 || r.status === 201, String(r.status));
    assert.ok(e.decisiones.operaciones + e.assets.llamadas.length <= OPERACIONES_MAX);
  }
});

test("H1045 CA10: sin mapa, decidir solo añade el fetch del mapa", async () => {
  const sin = await montar({ traslados: {} });
  const r = await sin.yo("pc-1").decidir(cuerpoDecidir(1, "aprobado"));
  assert.equal(r.status, 201);
  assert.equal(sin.e.assets.llamadas.filter((x) => x.startsWith("/traslados/")).length, 2);
});

test("H1045 CA6: la colección de indicios es la única con ruta de mapa de tanda", () => {
  assert.equal(INDICIOS.rutaTrasladosTanda(INE), `/traslados/tanda/${INE}.json`);
});

// --- H1046 CA1: una cadena A -> B -> C --------------------------------------------------------

test("H1046 CA1: con origenes [B, A] una decisión tomada sobre A se ve sobre C", async () => {
  const B = (k) => `00000000000000d${k}`;
  const cadena = mapa([par(1, { origenes: [{ tramo_id: B(1), tramo_sha256: O(1) }, { tramo_id: o(1), tramo_sha256: O(2) }] })]);
  const { e, yo } = await montar({ traslados: { [`tanda/${INE}`]: cadena } });
  poner(e, o(1), "pc-1", T1, "rechazado", O(2), { nota: NOTA });
  const m = await leer(await yo("pc-1").mias());
  const copia = m.decisiones.filter((x) => x.tramo_id === d(1));
  assert.deepEqual(copia.map((x) => x.decision), ["rechazado"]);
});
