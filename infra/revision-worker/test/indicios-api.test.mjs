// Tests de la API de decisiones de indicios (historia #564, §5 del diseño de #513). Sin red.
// Misma API que la de candidatos (#463), con su propio prefijo de R2, índice y esquemas.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { CANDIDATOS, INDICIOS, MOTIVOS_INDICIOS, TRAMO_ID_RE } from "../src/colecciones.js";
import { OPERACIONES_MAX } from "../src/api.js";
import { DESEMPATADORES, MAX_NOTA, PALABRAS_VETADAS, REFERENCIA_RE } from "../src/decisiones.js";
import { CABECERAS } from "../src/respuestas.js";
import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const IDS = ["00000000000000a1", "00000000000000a2-1", "00000000000000a2-2", "00000000000000a3"];
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const INDICE = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  nombre_municipio: "Colmenar de Oreja",
  indicios: IDS.map((id, i) => ({ tramo_id: id, indicio: "x", tramo_sha256: SHA(i + 1), fichero: `${id}.json` })),
};
const INDICE_CANDIDATOS = {
  esquema: "indice_paquetes@1",
  municipio: INE,
  candidatos: [{ candidate_id: "0000000000000001", candidate_sha256: SHA(1) }],
};
const [T1, T2, T3] = IDS;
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

async function montar({ doble = "1", indicesIndicios = { [INE]: INDICE } } = {}) {
  const e = await escenario({
    // #1047: estos casos rechazan sin motivo; el motivo obligatorio se prueba en motivo-rechazo.test.mjs.
    exigirMotivoRechazo: false,
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices: { [INE]: INDICE_CANDIDATOS },
    indicesIndicios,
    env: { REVISION_DOBLE: doble ?? "0" },
  });
  const yo = (alias) => ({
    decidir: async (cuerpo, { cabeceras = {}, texto } = {}) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/indicios/decisiones", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN, ...cabeceras },
        cuerpo: texto ?? JSON.stringify(cuerpo),
      });
    },
    mias: (ine = INE) => e.pedir(`/api/indicios/mis-decisiones?municipio=${ine}`, { jwt: jwts[alias] }),
    exportar: (ine = INE) => e.pedir(`/api/indicios/exportar?municipio=${ine}`, { jwt: jwts[alias] }),
  });
  return { e, yo };
}

const cuerpoDe = (id, decision, extra = {}) => ({
  municipio: INE,
  tramo_id: id,
  tramo_sha256: SHA(IDS.indexOf(id) + 1),
  decision,
  ...extra,
});
const leer = async (r) => JSON.parse(await r.text());
const claves_ = (e) => [...e.decisiones.objetos.keys()];

// --- CA1 ----------------------------------------------------------------------------------------

test("H564 CA1: una decisión válida da 201 y deja un decision_indicio@1 bajo decisiones-indicios/ con sus customMetadata", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA }));
  assert.equal(r.status, 201);
  const { decision_id: id, decidido_en: instante } = await leer(r);
  assert.match(id, /^[0-9a-f]{16}$/);
  assert.match(instante, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/);
  const [clave] = claves_(e);
  assert.equal(clave, `decisiones-indicios/${INE}/${T1}/pc-1/${instante.replace(/[-:]/g, "")}-${id}.json`);
  const objeto = e.decisiones.objetos.get(clave);
  assert.deepEqual(JSON.parse(objeto.valor), {
    esquema: "decision_indicio@1",
    decision_id: id,
    municipio: INE,
    tramo_id: T1,
    tramo_sha256: SHA(1),
    decision: "rechazado",
    revisora: "pc-1",
    decidido_en: instante,
    nota: NOTA,
  });
  assert.deepEqual(objeto.customMetadata, { decision: "rechazado", sha: SHA(1), nota: "1" });
});

test("H564 CA1: el tramo_id admite el sufijo -N y un aprobado sin nota vale", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir(cuerpoDe(T2, "aprobado"));
  assert.equal(r.status, 201);
  assert.ok(claves_(e)[0].startsWith(`decisiones-indicios/${INE}/${T2}/pc-1/`));
  assert.equal(e.decisiones.objetos.get(claves_(e)[0]).customMetadata.nota, "0");
});

// --- CA2 ----------------------------------------------------------------------------------------

test("H564 CA2: cada comprobación da su código, en el orden del ADR 0089, sin repetir el cuerpo ni un alias", async () => {
  const { e, yo } = await montar();
  const ok = cuerpoDe(T1, "aprobado");
  const casos = [
    ["sin_permiso", 403, () => yo("pc-9").decidir(ok)],
    ["tipo_no_admitido", 415, () => yo("pc-1").decidir(ok, { cabeceras: { "Content-Type": "text/plain" } })],
    ["origen_no_admitido", 403, () => yo("pc-1").decidir(ok, { cabeceras: { Origin: "https://otro.test" } })],
    ["cuerpo_demasiado_grande", 413, () => yo("pc-1").decidir(null, { texto: JSON.stringify({ ...ok, nota: "x".repeat(5000) }) })],
    ["peticion_no_valida", 400, () => yo("pc-1").decidir(null, { texto: "{no json" })],
    ["peticion_no_valida", 400, () => yo("pc-1").decidir(cuerpoDe(T1, "dudoso"))],
    ["peticion_no_valida", 400, () => yo("pc-1").decidir({ ...ok, candidate_id: "0000000000000001" })],
    ["peticion_no_valida", 400, () => yo("pc-1").decidir({ ...ok, tramo_id: "00000000000000a1-0" })],
    ["peticion_no_valida", 400, () => yo("pc-1").decidir({ ...ok, tramo_id: "00000000000000A1" })],
    ["nota_no_valida", 422, () => yo("pc-1").decidir(cuerpoDe(T1, "rechazado"))],
    ["nota_no_valida", 422, () => yo("pc-1").decidir(cuerpoDe(T1, "aprobado", { nota: "es ilegal" }))],
    ["huella_caducada", 409, () => yo("pc-1").decidir({ ...ok, tramo_sha256: SHA(7) })],
    ["municipio_desconocido", 404, () => yo("pc-1").decidir({ ...ok, municipio: "28001" })],
  ];
  for (const [codigo, estado, hacer] of casos) {
    const r = await hacer();
    assert.equal(r.status, estado, codigo);
    const texto = await r.text();
    assert.deepEqual(JSON.parse(texto), { error: codigo });
    assert.ok(!texto.includes("pc-1") && !texto.includes("ilegal") && !texto.includes(T1));
  }
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H564 CA2: tres decisiones de otras personas cierran la revisión (409) y un put que no se completa da 409 conflicto", async () => {
  const { e, yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(T1, "aprobado"));
  const r = await yo("pc-3").decidir(cuerpoDe(T1, "aprobado"));
  assert.equal(r.status, 409);
  assert.deepEqual(await leer(r), { error: "revision_completa" });
  assert.equal(e.decisiones.objetos.size, 2);
  const original = e.decisiones.put.bind(e.decisiones);
  e.decisiones.put = async () => null;
  const c = await yo("pc-1").decidir(cuerpoDe(T3, "aprobado"));
  assert.equal(c.status, 409);
  assert.deepEqual(await leer(c), { error: "conflicto" });
  e.decisiones.put = original;
});

test("H564 CA2: una disputa solo se cierra con la desempatadora, que debe dejar nota", async () => {
  const { yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA }));
  assert.equal((await yo("pc-3").decidir(cuerpoDe(T1, "aprobado"))).status, 409);
  const sinNota = await yo("murcialito").decidir(cuerpoDe(T1, "aprobado"));
  assert.equal(sinNota.status, 422);
  assert.equal((await yo("murcialito").decidir(cuerpoDe(T1, "aprobado", { nota: NOTA }))).status, 201);
});

// --- CA3 ----------------------------------------------------------------------------------------

test("H564 CA3: mis-decisiones solo trae lo de quien llama, con vigente frente al índice, y los cerrados", async () => {
  const { e, yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(T1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(T2, "rechazado", { nota: NOTA }));
  const r = await yo("pc-1").mias();
  assert.equal(r.status, 200);
  const texto = await r.text();
  const cuerpo = JSON.parse(texto);
  assert.equal(cuerpo.esquema, "mis_decisiones_indicios@1");
  assert.equal(cuerpo.municipio, INE);
  assert.deepEqual(cuerpo.decisiones.map((d) => [d.tramo_id, d.tramo_sha256, d.decision, d.vigente]), [[T1, SHA(1), "aprobado", true]]);
  assert.deepEqual(cuerpo.cerrados, []);
  assert.ok(!("disputas" in cuerpo));
  assert.ok(!texto.includes("pc-2") && !texto.includes(NOTA));
  // Con el índice cambiado, la decisión deja de ser vigente.
  e.assets.fetch = ((original) => async (rq) => {
    if (new URL(rq.url).pathname === `/paquetes-indicios/${INE}/indice.json`) {
      return new Response(JSON.stringify({ ...INDICE, indicios: [{ tramo_id: T1, tramo_sha256: SHA(8) }] }));
    }
    return original(rq);
  })(e.assets.fetch.bind(e.assets));
  const otra = await leer(await yo("pc-1").mias());
  assert.equal(otra.decisiones[0].vigente, false);
});

test("H564 CA3: la desempatadora ve las disputas sin nota (y no si es de las dos personas en disputa); un tercero ve el tramo cerrado", async () => {
  const { yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA }));
  await yo("pc-1").decidir(cuerpoDe(T2, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(T2, "aprobado"));
  const t = await yo("murcialito").mias();
  const texto = await t.text();
  const cuerpo = JSON.parse(texto);
  assert.deepEqual(cuerpo.disputas.map((d) => [d.tramo_id, d.tramo_sha256, d.decisiones.map((x) => x.revisora).join()]), [[T1, SHA(1), "pc-1,pc-2"]]);
  assert.ok(!texto.includes(NOTA) && !texto.includes('"nota"'));
  assert.deepEqual(cuerpo.cerrados, [T2]);
  assert.ok(!("disputas" in (await leer(await yo("pc-3").mias()))));
  // Para quien no es desempatadora, la disputa también está cerrada.
  assert.deepEqual((await leer(await yo("pc-3").mias())).cerrados, [T1, T2]);
});

// --- CA4 ----------------------------------------------------------------------------------------

test("H564 CA4: solo el rol exportar exporta, y municipio o parámetros no válidos dan 400/404", async () => {
  const { yo } = await montar();
  assert.equal((await yo("pc-1").exportar()).status, 403);
  assert.equal((await yo("pc-9").exportar()).status, 200);
  assert.equal((await yo("pc-9").exportar("2804")).status, 400);
  assert.equal((await yo("pc-9").exportar("28001")).status, 404);
});

test("H564 CA4: exportacion_indicios@1 con doble, desempate, simple y los cinco motivos, sin nota", async () => {
  const { e, yo } = await montar();
  // T1: acuerdo (doble). T2: una sola decisión. T3: disputa sin desempate.
  await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(T1, "aprobado"));
  await yo("pc-1").decidir(cuerpoDe(T2, "aprobado"));
  await yo("pc-1").decidir(cuerpoDe(T3, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(T3, "rechazado", { nota: NOTA }));
  const r = await yo("pc-9").exportar();
  const texto = await r.text();
  const x = JSON.parse(texto);
  assert.ok(!texto.includes(NOTA) && !texto.includes('"nota"'));
  assert.equal(x.esquema, "exportacion_indicios@1");
  assert.equal(x.regimen, "doble");
  assert.deepEqual(x.decisiones.map((d) => [d.tramo_id, d.tramo_sha256, d.revisora, d.decision, d.modalidad]), [
    [T1, SHA(1), "pc-1", "aprobado", "doble"],
    [T1, SHA(1), "pc-2", "aprobado", "doble"],
  ]);
  assert.deepEqual(Object.keys(x.resumen), ["tramos_con_decisiones", "tramos_exportados", "decisiones_exportadas", "no_exportados"]);
  assert.deepEqual(x.resumen.no_exportados, {
    una_sola_decision: 1,
    disputa_sin_desempate: 1,
    huella_caducada: 0,
    fuera_del_indice: 0,
    inconsistente: 0,
  });
  assert.deepEqual(Object.keys(x.resumen.no_exportados), [...MOTIVOS_INDICIOS]);
  assert.equal(x.resumen.tramos_con_decisiones, 3);
  assert.equal(x.resumen.tramos_exportados, 1);
  assert.equal(x.resumen.decisiones_exportadas, 2);
  // El desempate (con nota y posterior) cierra la disputa.
  await yo("murcialito").decidir(cuerpoDe(T3, "rechazado", { nota: NOTA }));
  const y = await leer(await yo("pc-9").exportar());
  assert.deepEqual(y.decisiones.filter((d) => d.tramo_id === T3).map((d) => d.modalidad), ["desempate", "desempate", "desempate"]);
  assert.equal(y.resumen.no_exportados.disputa_sin_desempate, 0);
  // Huella caducada y fuera del índice.
  e.assets.fetch = ((original) => async (rq) => {
    if (new URL(rq.url).pathname === `/paquetes-indicios/${INE}/indice.json`) {
      return new Response(JSON.stringify({ ...INDICE, indicios: [{ tramo_id: T1, tramo_sha256: SHA(8) }] }));
    }
    return original(rq);
  })(e.assets.fetch.bind(e.assets));
  const z = await leer(await yo("pc-9").exportar());
  assert.deepEqual(z.decisiones, []);
  assert.equal(z.resumen.no_exportados.huella_caducada, 1);
  assert.equal(z.resumen.no_exportados.fuera_del_indice, 2);
});

test("H564 CA4: en transición una sola decisión sale como simple; un desempate sin nota o anterior es inconsistente", async () => {
  const { e, yo } = await montar({ doble: null });
  await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  const x = await leer(await yo("pc-9").exportar());
  assert.equal(x.regimen, "transicion");
  assert.deepEqual(x.decisiones.map((d) => d.modalidad), ["simple"]);
  // Tres decisiones sin nota en la tercera: se inserta a mano en R2.
  const base = { sha: SHA(2) };
  const poner = (alias, decision, sello, nota) =>
    e.decisiones.objetos.set(`decisiones-indicios/${INE}/${T2}/${alias}/${sello}-${"0".repeat(15)}${alias.length % 10}.json`, {
      valor: "{}",
      customMetadata: { ...base, decision, nota },
    });
  poner("pc-1", "aprobado", "20271231T100000Z", "0");
  poner("pc-2", "rechazado", "20271231T100100Z", "1");
  poner("murcialito", "rechazado", "20271231T100200Z", "0");
  const y = await leer(await yo("pc-9").exportar());
  assert.equal(y.resumen.no_exportados.inconsistente, 1);
});

test("H564 CA4: un dudoso escrito a mano en R2 no es una decisión de indicios y no se cuenta", async () => {
  const { e, yo } = await montar();
  e.decisiones.objetos.set(`decisiones-indicios/${INE}/${T1}/pc-1/20271231T100000Z-0000000000000001.json`, {
    valor: "{}",
    customMetadata: { decision: "dudoso", sha: SHA(1), nota: "0" },
  });
  const x = await leer(await yo("pc-9").exportar());
  assert.equal(x.resumen.tramos_con_decisiones, 0);
  assert.deepEqual(x.decisiones, []);
});

// --- CA5 ----------------------------------------------------------------------------------------

test("H564 CA5: las rutas de candidatos nunca listan decisiones-indicios/ y las de indicios nunca listan decisiones/", async () => {
  const { e, yo } = await montar();
  const prefijos = [];
  const original = e.decisiones.list.bind(e.decisiones);
  e.decisiones.list = async (o) => {
    prefijos.push(o.prefix);
    return original(o);
  };
  await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  await yo("pc-9").exportar();
  await yo("pc-1").mias();
  const candidatos = "0000000000000001";
  const idxCand = (id) => ({ municipio: INE, candidate_id: id, candidate_sha256: SHA(1), decision: "aprobado" });
  e.tiempo.avanzar(2000);
  const r = await e.pedir("/api/decisiones", {
    jwt: jwts["pc-1"],
    metodo: "POST",
    cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
    cuerpo: JSON.stringify(idxCand(candidatos)),
  });
  assert.equal(r.status, 201);
  await e.pedir(`/api/exportar?municipio=${INE}`, { jwt: jwts.murcialito });
  await e.pedir(`/api/mis-decisiones?municipio=${INE}`, { jwt: jwts["pc-1"] });
  assert.ok(prefijos.length >= 6);
  for (const p of prefijos) assert.ok(p.startsWith("decisiones-indicios/") || p.startsWith("decisiones/"), p);
  const deIndicios = prefijos.slice(0, 3);
  const deCandidatos = prefijos.slice(3);
  assert.ok(deIndicios.every((p) => p.startsWith("decisiones-indicios/")));
  assert.ok(deCandidatos.every((p) => p.startsWith("decisiones/")));
  // Con los dos tipos de objeto en el bucket, cada colección solo ve los suyos.
  const x = await leer(await e.pedir(`/api/exportar?municipio=${INE}`, { jwt: jwts.murcialito }));
  assert.equal(x.esquema, "exportacion@1");
  assert.equal(x.resumen.candidatos_con_decisiones, 1);
  const i = await leer(await yo("murcialito").exportar());
  assert.equal(i.resumen.tramos_con_decisiones, 1);
  assert.ok(!("candidatos_con_decisiones" in i.resumen));
});

test("H564 CA5: un índice de candidatos no vale para indicios ni al revés", async () => {
  const { e, yo } = await montar({ indicesIndicios: { [INE]: INDICE_CANDIDATOS } });
  const r = await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  assert.equal(r.status, 404);
  const s = await e.pedir("/api/decisiones", {
    jwt: jwts["pc-1"],
    metodo: "POST",
    cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
    cuerpo: JSON.stringify({ municipio: INE, candidate_id: "00000000000000a1", candidate_sha256: SHA(1), decision: "aprobado" }),
  });
  // El índice de candidatos sí existe, pero ese candidato no está en él: otra respuesta, otro prefijo.
  assert.equal(s.status, 409);
  assert.equal(e.decisiones.objetos.size, 0);
});

// --- CA6 ----------------------------------------------------------------------------------------

test("H564 CA6: la regex del tramo_id y el orden de los motivos son los literales del diseño", () => {
  assert.equal(TRAMO_ID_RE.source, "^[0-9a-f]{16}(-[1-9][0-9]*)?$");
  assert.deepEqual([...MOTIVOS_INDICIOS], [
    "una_sola_decision",
    "disputa_sin_desempate",
    "huella_caducada",
    "fuera_del_indice",
    "inconsistente",
  ]);
  assert.deepEqual([...INDICIOS.decisiones], ["aprobado", "rechazado"]);
  for (const bueno of ["0123456789abcdef", "0123456789abcdef-1", "0123456789abcdef-12"]) assert.ok(TRAMO_ID_RE.test(bueno), bueno);
  for (const malo of ["0123456789abcde", "0123456789abcdef-0", "0123456789abcdef-", "0123456789abcdef-01", "0123456789ABCDEF", "0123456789abcdef-1\n"]) {
    assert.ok(!TRAMO_ID_RE.test(malo), malo);
  }
});

test("H564 CA6: las constantes compartidas con candidatos son las mismas y los prefijos no se solapan", () => {
  assert.equal(MAX_NOTA, 500);
  assert.ok(REFERENCIA_RE.test("28043A00100001"));
  assert.ok(PALABRAS_VETADAS.includes("propietario"));
  assert.deepEqual([...DESEMPATADORES], ["murcialito"]);
  assert.equal(CANDIDATOS.prefijo, "decisiones");
  assert.equal(INDICIOS.prefijo, "decisiones-indicios");
  assert.ok(!`${INDICIOS.prefijo}/`.startsWith(`${CANDIDATOS.prefijo}/`));
  assert.ok(!`${CANDIDATOS.prefijo}/`.startsWith(`${INDICIOS.prefijo}/`));
});

test("H564 CA6: con 300 tramos y 900 decisiones, cada petición hace como mucho 20 operaciones", async () => {
  const indicios = Array.from({ length: 300 }, (_, i) => ({
    tramo_id: i.toString(16).padStart(16, "0") + (i % 3 === 0 ? "-2" : ""),
    tramo_sha256: SHA(i % 9),
  }));
  const { e, yo } = await montar({ indicesIndicios: { [INE]: { ...INDICE, indicios } } });
  let n = 0;
  for (const c of indicios) {
    for (const alias of ["pc-1", "pc-2", "murcialito"]) {
      n += 1;
      const clave = `decisiones-indicios/${INE}/${c.tramo_id}/${alias}/20271231T2359${String(n % 60).padStart(2, "0")}Z-${n.toString(16).padStart(16, "0")}.json`;
      e.decisiones.objetos.set(clave, {
        valor: "{}",
        customMetadata: { decision: n % 2 ? "aprobado" : "rechazado", sha: c.tramo_sha256, nota: "1" },
      });
    }
  }
  assert.equal(e.decisiones.objetos.size, 900);
  const operaciones = () => e.decisiones.operaciones + e.assets.llamadas.length;
  const medir = async (peticion) => {
    const antes = operaciones();
    const r = await peticion();
    assert.ok(r.status < 500, String(r.status));
    return operaciones() - antes;
  };
  const o1 = await medir(() => yo("pc-9").exportar());
  const o2 = await medir(() => yo("murcialito").mias());
  const o3 = await medir(() => yo("pc-3").decidir({ ...cuerpoDe(T1, "aprobado"), tramo_id: indicios[5].tramo_id, tramo_sha256: indicios[5].tramo_sha256 }));
  for (const o of [o1, o2, o3]) assert.ok(o >= 1 && o <= OPERACIONES_MAX, String(o));
});

test("H564 CA6: toda respuesta lleva las cabeceras comunes y una ruta o método ajeno da 404 vacío", async () => {
  const { e, yo } = await montar();
  for (const r of [await yo("pc-1").mias(), await yo("pc-9").exportar(), await yo("pc-1").decidir(cuerpoDe(T1, "aprobado"))]) {
    for (const [k, v] of Object.entries(CABECERAS)) assert.equal(r.headers.get(k), v, k);
  }
  for (const [ruta, metodo] of [["/api/indicios/decisiones", "GET"], ["/api/indicios/otra", "GET"], ["/api/indicios/exportar", "POST"]]) {
    const r = await e.pedir(ruta, { jwt: jwts.murcialito, metodo });
    assert.equal(r.status, 404, ruta);
    assert.equal((await r.text()).length, 0);
  }
});

// --- CA7 ----------------------------------------------------------------------------------------

test("H564 CA7: el Worker sigue sin más variables ni bindings que los de candidatos", async () => {
  const { e } = await montar();
  assert.deepEqual(Object.keys(e.env).sort(), ["ACCESS_AUD", "ACCESS_EQUIPO", "ASSETS", "DECISIONES", "REVISION_DOBLE", "REVISORAS"]);
});
