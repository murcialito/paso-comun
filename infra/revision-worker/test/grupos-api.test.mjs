// Tests de la API de decisión de grupo (historia #1025, hija B de #1018). Sin red.
// `POST /api/indicios/decisiones-grupo` y `conflictos_grupo` de `mis-decisiones`, con un
// `grupos.json` sintético (el documento real lo produce la hija A de #1018).

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { OPERACIONES_MAX } from "../src/api.js";
import { INDICIOS } from "../src/colecciones.js";
import { validarCuerpoGrupo } from "../src/decisiones.js";
import { ESQUEMA_GRUPOS, MAX_GRUPOS, validarGrupos } from "../src/grupos.js";
import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const [LARGO, CORTO, SUELTO, OTRO_LARGO, OTRO_CORTO] = [
  "00000000000000a1",
  "00000000000000a2-1",
  "00000000000000a3",
  "00000000000000b1",
  "00000000000000b2",
];
const IDS = [LARGO, CORTO, SUELTO, OTRO_LARGO, OTRO_CORTO];
const INDICE = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  nombre_municipio: "Colmenar de Oreja",
  indicios: IDS.map((id, i) => ({ tramo_id: id, indicio: "x", tramo_sha256: SHA(i + 1), fichero: `${id}.json` })),
};
const sha = (id) => SHA(IDS.indexOf(id) + 1);
const grupo = (largo, corto, extra = {}) => ({ largo, corto, fraccion: 0.97, longitud_largo_m: 376, longitud_corto_m: 260, ...extra });
const GRUPOS = {
  esquema: ESQUEMA_GRUPOS,
  municipio: INE,
  metodo: "tramo_contenido@1",
  umbrales: { fraccion_minima: 0.9, tolerancia_m: 10, longitud_minima_m: 50, proporcion_minima: 0.5 },
  tramos_ambiguos: 0,
  grupos: [grupo(LARGO, CORTO), grupo(OTRO_LARGO, OTRO_CORTO)],
};
const NOTA = "Motivo de la revisión sin más.";
const T1 = "2027-01-10T10:00:00Z";
const T2 = "2027-01-11T10:00:00Z";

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

async function montar({ doble = "1", grupos = GRUPOS, traslados = {} } = {}) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indicesIndicios: { [INE]: INDICE },
    gruposIndicios: grupos === null ? {} : { [INE]: grupos },
    traslados,
    env: { REVISION_DOBLE: doble },
  });
  const yo = (alias) => ({
    grupo: async (cuerpo, { cabeceras = {}, texto } = {}) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/indicios/decisiones-grupo", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN, ...cabeceras },
        cuerpo: texto ?? JSON.stringify(cuerpo),
      });
    },
    decidir: async (cuerpo) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/indicios/decisiones", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
        cuerpo: JSON.stringify(cuerpo),
      });
    },
    mias: () => e.pedir(`/api/indicios/mis-decisiones?municipio=${INE}`, { jwt: jwts[alias] }),
    exportar: () => e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts[alias] }),
  });
  return { e, yo };
}

const tramos = (a = LARGO, b = CORTO) => [a, b].map((id) => ({ tramo_id: id, tramo_sha256: sha(id) }));
const cuerpoGrupo = (decision, extra = {}) => ({ municipio: INE, decision, tramos: tramos(), ...extra });
const leer = async (r) => JSON.parse(await r.text());
const compacto = (iso) => iso.replace(/[-:]/g, "");
// Una decisión directa en R2 (como las de `traslados.test.mjs`).
function poner(e, id, alias, iso, decision, huella = sha(id), { nota } = {}) {
  e.n = (e.n ?? 0) + 1;
  const hash = e.n.toString(16).padStart(16, "0");
  const clave = `decisiones-indicios/${INE}/${id}/${alias}/${compacto(iso)}-${hash}.json`;
  e.decisiones.objetos.set(clave, {
    valor: "{}",
    customMetadata: { decision, sha: huella, nota: nota === undefined ? "0" : "1" },
  });
}
const claves_ = (e) => [...e.decisiones.objetos.keys()];

// --- CA1 ----------------------------------------------------------------------------------------

test("H1025 CA1: una decisión de grupo deja dos decision_indicio@1 normales, una por tramo, con el mismo instante", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").grupo(cuerpoGrupo("aprobado", { nota: NOTA, calificativos: ["desplazado_transitable"] }));
  assert.equal(r.status, 201);
  const cuerpo = await leer(r);
  assert.deepEqual(Object.keys(cuerpo).sort(), ["decidido_en", "saltados", "tramos"]);
  assert.deepEqual(cuerpo.tramos, [LARGO, CORTO]);
  assert.deepEqual(cuerpo.saltados, []);
  assert.equal(e.decisiones.objetos.size, 2);
  const ids = new Set();
  for (const id of [LARGO, CORTO]) {
    const clave = claves_(e).find((c) => c.startsWith(`decisiones-indicios/${INE}/${id}/pc-1/`));
    assert.ok(clave, id);
    const objeto = e.decisiones.objetos.get(clave);
    const doc = JSON.parse(objeto.valor);
    assert.match(doc.decision_id, /^[0-9a-f]{16}$/);
    ids.add(doc.decision_id);
    assert.deepEqual(doc, {
      esquema: "decision_indicio@1",
      decision_id: doc.decision_id,
      municipio: INE,
      tramo_id: id,
      tramo_sha256: sha(id),
      decision: "aprobado",
      revisora: "pc-1",
      decidido_en: cuerpo.decidido_en,
      nota: NOTA,
      calificativos: ["desplazado_transitable"],
    });
    assert.equal(clave, `decisiones-indicios/${INE}/${id}/pc-1/${compacto(cuerpo.decidido_en)}-${doc.decision_id}.json`);
    assert.deepEqual(objeto.customMetadata, { decision: "aprobado", sha: sha(id), nota: "1", calificativos: "desplazado_transitable" });
  }
  assert.equal(ids.size, 2);
});

test("H1025 CA1: el orden de los dos tramos del cuerpo no importa y las decisiones se ven como propias en cada tramo", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").grupo({ ...cuerpoGrupo("rechazado", { nota: NOTA }), tramos: tramos(CORTO, LARGO) });
  assert.equal(r.status, 201);
  assert.deepEqual((await leer(r)).tramos, [CORTO, LARGO]);
  assert.equal(e.decisiones.objetos.size, 2);
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((d) => d.tramo_id).sort(), [CORTO, LARGO].sort());
  assert.ok(m.decisiones.every((d) => d.decision === "rechazado" && d.vigente === true));
});

// --- CA2 ----------------------------------------------------------------------------------------

test("H1025 CA2: cada comprobación da su código y no escribe nada, sin repetir el cuerpo, la nota ni un alias", async () => {
  const { e, yo } = await montar();
  const ok = cuerpoGrupo("aprobado");
  const casos = [
    ["sin_permiso", 403, () => yo("pc-9").grupo(ok)],
    ["tipo_no_admitido", 415, () => yo("pc-1").grupo(ok, { cabeceras: { "Content-Type": "text/plain" } })],
    ["origen_no_admitido", 403, () => yo("pc-1").grupo(ok, { cabeceras: { Origin: "https://otro.test" } })],
    ["cuerpo_demasiado_grande", 413, () => yo("pc-1").grupo(null, { texto: JSON.stringify({ ...ok, nota: "x".repeat(5000) }) })],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo(null, { texto: "{no json" })],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo({ ...ok, otra: 1 })],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo({ ...ok, tramos: [...tramos(), ...tramos(SUELTO, OTRO_LARGO).slice(0, 1)] })],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo({ ...ok, tramos: tramos().slice(0, 1) })],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo({ ...ok, tramos: [tramos()[0], tramos()[0]] })],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo({ ...ok, tramos: [{ ...tramos()[0], extra: 1 }, tramos()[1]] })],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo({ ...ok, tramos: [{ tramo_id: LARGO }, tramos()[1]] })],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo(cuerpoGrupo("dudoso"))],
    ["peticion_no_valida", 400, () => yo("pc-1").grupo({ ...ok, tramos: "x" })],
    ["nota_no_valida", 422, () => yo("pc-1").grupo(cuerpoGrupo("rechazado"))],
    ["nota_no_valida", 422, () => yo("pc-1").grupo(cuerpoGrupo("aprobado", { nota: "es ilegal" }))],
    ["grupo_desconocido", 409, () => yo("pc-1").grupo({ ...ok, tramos: tramos(LARGO, SUELTO) })],
    ["grupo_desconocido", 409, () => yo("pc-1").grupo({ ...ok, tramos: tramos(CORTO, OTRO_LARGO) })],
    ["huella_caducada", 409, () => yo("pc-1").grupo({ ...ok, tramos: [{ ...tramos()[0], tramo_sha256: SHA(8) }, tramos()[1]] })],
    ["huella_caducada", 409, () => yo("pc-1").grupo({ ...ok, tramos: [tramos()[0], { ...tramos()[1], tramo_sha256: SHA(8) }] })],
    ["municipio_desconocido", 404, () => yo("pc-1").grupo({ ...ok, municipio: "28001" })],
  ];
  for (const [codigo, estado, hacer] of casos) {
    const r = await hacer();
    assert.equal(r.status, estado, codigo);
    const texto = await r.text();
    assert.deepEqual(JSON.parse(texto), { error: codigo });
    assert.ok(!texto.includes("pc-1") && !texto.includes("ilegal") && !texto.includes(LARGO), codigo);
  }
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H1025 CA2: sin grupos.json, o con uno que no vale, no hay grupo (409 grupo_desconocido) y no se escribe nada", async () => {
  const malos = [
    null,
    "{no json",
    { ...GRUPOS, extra: 1 },
    { ...GRUPOS, municipio: "28001" },
    { ...GRUPOS, esquema: "otro@1" },
    { ...GRUPOS, grupos: [grupo(LARGO, "00000000000000ff")] },
    { ...GRUPOS, grupos: [grupo(LARGO, CORTO), grupo(CORTO, SUELTO)] },
    { ...GRUPOS, grupos: [grupo(LARGO, LARGO)] },
    { ...GRUPOS, grupos: [grupo(LARGO, CORTO, { longitud_corto_m: 1.5 })] },
    { ...GRUPOS, grupos: [{ ...grupo(LARGO, CORTO), geometria: [] }] },
    { ...GRUPOS, umbrales: { ...GRUPOS.umbrales, tolerancia_m: 20 } },
    { ...GRUPOS, grupos: [] },
    JSON.stringify(GRUPOS) + " ".repeat(MAX_GRUPOS),
  ];
  for (const grupos of malos) {
    const { e, yo } = await montar({ grupos });
    const r = await yo("pc-1").grupo(cuerpoGrupo("aprobado"));
    assert.equal(r.status, 409, JSON.stringify(grupos)?.slice(0, 60));
    assert.deepEqual(await leer(r), { error: "grupo_desconocido" });
    assert.equal(e.decisiones.objetos.size, 0);
  }
});

test("H1025 CA2: un tramo cerrado para quien decide se salta y sale en saltados; con los dos cerrados, 409 revision_completa", async () => {
  const { e, yo } = await montar();
  poner(e, LARGO, "pc-1", T1, "aprobado");
  poner(e, LARGO, "pc-2", T2, "aprobado");
  const antes = e.decisiones.objetos.size;
  const r = await yo("pc-3").grupo(cuerpoGrupo("aprobado"));
  assert.equal(r.status, 201);
  const cuerpo = await leer(r);
  assert.deepEqual(cuerpo.tramos, [CORTO]);
  assert.deepEqual(cuerpo.saltados, [LARGO]);
  assert.equal(e.decisiones.objetos.size, antes + 1);
  assert.ok(claves_(e).some((c) => c.startsWith(`decisiones-indicios/${INE}/${CORTO}/pc-3/`)));
  assert.ok(!claves_(e).some((c) => c.startsWith(`decisiones-indicios/${INE}/${LARGO}/pc-3/`)));

  poner(e, CORTO, "pc-1", T1, "aprobado");
  poner(e, CORTO, "pc-2", T2, "aprobado");
  const n = e.decisiones.objetos.size;
  const c = await yo("pc-8").grupo(cuerpoGrupo("aprobado"));
  assert.equal(c.status, 409);
  assert.deepEqual(await leer(c), { error: "revision_completa" });
  assert.equal(e.decisiones.objetos.size, n);
});

test("H1025 CA2: con un tramo en desempate la nota es obligatoria, también en un aprobado", async () => {
  const { e, yo } = await montar();
  poner(e, LARGO, "pc-1", T1, "aprobado");
  poner(e, LARGO, "pc-2", T2, "rechazado", sha(LARGO), { nota: "1" });
  const antes = e.decisiones.objetos.size;
  const sin = await yo("murcialito").grupo(cuerpoGrupo("aprobado"));
  assert.equal(sin.status, 422);
  assert.deepEqual(await leer(sin), { error: "nota_no_valida" });
  assert.equal(e.decisiones.objetos.size, antes);
  const con = await yo("murcialito").grupo(cuerpoGrupo("aprobado", { nota: NOTA }));
  assert.equal(con.status, 201);
  assert.equal(e.decisiones.objetos.size, antes + 2);
  // Una persona sin desempate no puede decidir ese tramo: se salta y solo se escribe el otro.
  const { e: e2, yo: yo2 } = await montar();
  poner(e2, LARGO, "pc-1", T1, "aprobado");
  poner(e2, LARGO, "pc-2", T2, "rechazado", sha(LARGO), { nota: "1" });
  const otra = await leer(await yo2("pc-3").grupo(cuerpoGrupo("aprobado")));
  assert.deepEqual(otra.saltados, [LARGO]);
});

// --- CA3 ----------------------------------------------------------------------------------------

test("H1025 CA3: si falla el segundo put, 503 sin repetir nada y mis-decisiones da la decisión solo en un tramo", async () => {
  const { e, yo } = await montar();
  const original = e.decisiones.put.bind(e.decisiones);
  let n = 0;
  e.decisiones.put = async (...args) => {
    n += 1;
    if (n === 2) throw new Error("R2 caído");
    return original(...args);
  };
  const r = await yo("pc-1").grupo(cuerpoGrupo("aprobado", { nota: NOTA }));
  assert.equal(r.status, 503);
  const texto = await r.text();
  assert.deepEqual(JSON.parse(texto), { error: "no_disponible" });
  assert.ok(!texto.includes("pc-1") && !texto.includes(NOTA) && !texto.includes("R2"));
  assert.equal(e.decisiones.objetos.size, 1);
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((d) => d.tramo_id), [LARGO]);
  // Si se repite, el tramo que ya estaba se vuelve a escribir (decisión nueva y vigente) y el otro se completa.
  e.decisiones.put = original;
  const otra = await yo("pc-1").grupo(cuerpoGrupo("aprobado", { nota: NOTA }));
  assert.equal(otra.status, 201);
  const m2 = await leer(await yo("pc-1").mias());
  assert.deepEqual(m2.decisiones.map((d) => d.tramo_id).sort(), [CORTO, LARGO].sort());
});

test("H1025 CA3: si el primer put no se completa, 409 conflicto y no queda nada", async () => {
  const { e, yo } = await montar();
  e.decisiones.put = async () => null;
  const r = await yo("pc-1").grupo(cuerpoGrupo("aprobado"));
  assert.equal(r.status, 409);
  assert.deepEqual(await leer(r), { error: "conflicto" });
  assert.equal(e.decisiones.objetos.size, 0);
});

// --- CA4 ----------------------------------------------------------------------------------------

test("H1025 CA4: la exportación saca dos entradas ordinarias, con las mismas claves que las de una decisión por tramo", async () => {
  const { yo } = await montar({ doble: "0" });
  assert.equal((await yo("pc-1").decidir({ municipio: INE, tramo_id: SUELTO, tramo_sha256: sha(SUELTO), decision: "aprobado", nota: NOTA })).status, 201);
  assert.equal((await yo("pc-1").grupo(cuerpoGrupo("aprobado", { nota: NOTA }))).status, 201);
  const exp = await leer(await yo("murcialito").exportar());
  assert.equal(exp.esquema, "exportacion_indicios@1");
  const deGrupo = exp.decisiones.filter((d) => d.tramo_id !== SUELTO);
  const normal = exp.decisiones.find((d) => d.tramo_id === SUELTO);
  assert.deepEqual(deGrupo.map((d) => d.tramo_id).sort(), [CORTO, LARGO].sort());
  for (const d of deGrupo) assert.deepEqual(Object.keys(d).sort(), Object.keys(normal).sort());
  assert.equal(new Set(deGrupo.map((d) => d.decidido_en)).size, 1);
});

// --- CA5 ----------------------------------------------------------------------------------------

test("H1025 CA5: quien desempata ve el grupo con aprobado en un tramo y rechazado en el otro; nadie más", async () => {
  const { e, yo } = await montar();
  poner(e, LARGO, "pc-1", T1, "aprobado");
  poner(e, CORTO, "pc-2", T2, "rechazado", sha(CORTO), { nota: "1" });
  const m = await leer(await yo("murcialito").mias());
  assert.deepEqual(m.conflictos_grupo, [
    {
      tramos: [LARGO, CORTO],
      decisiones: [
        { tramo_id: LARGO, revisora: "pc-1", decision: "aprobado", decidido_en: T1 },
        { tramo_id: CORTO, revisora: "pc-2", decision: "rechazado", decidido_en: T2 },
      ],
    },
  ]);
  for (const alias of ["pc-1", "pc-2", "pc-3"]) {
    const otra = await leer(await yo(alias).mias());
    assert.ok(!("conflictos_grupo" in otra) && !("disputas" in otra), alias);
    if (alias === "pc-3") assert.ok(!JSON.stringify(otra).includes("pc-1") && !JSON.stringify(otra).includes("pc-2"));
  }
});

test("H1025 CA5: sin conflicto, con grupos.json válido, la lista sale vacía; sin grupos.json o con uno inválido, no hay clave", async () => {
  const { e, yo } = await montar();
  poner(e, LARGO, "pc-1", T1, "aprobado");
  poner(e, CORTO, "pc-2", T2, "aprobado");
  assert.deepEqual((await leer(await yo("murcialito").mias())).conflictos_grupo, []);
  // Solo un tramo con decisiones: no hay conflicto.
  const { e: e2, yo: yo2 } = await montar();
  poner(e2, LARGO, "pc-1", T1, "aprobado");
  poner(e2, LARGO, "pc-2", T2, "rechazado", sha(LARGO), { nota: "1" });
  assert.deepEqual((await leer(await yo2("murcialito").mias())).conflictos_grupo, []);
  // Una decisión con huella caducada no cuenta.
  const { e: e3, yo: yo3 } = await montar();
  poner(e3, LARGO, "pc-1", T1, "aprobado");
  poner(e3, CORTO, "pc-2", T2, "rechazado", SHA(9), { nota: "1" });
  assert.deepEqual((await leer(await yo3("murcialito").mias())).conflictos_grupo, []);
  for (const grupos of [null, { ...GRUPOS, extra: 1 }]) {
    const { e: e4, yo: yo4 } = await montar({ grupos });
    poner(e4, LARGO, "pc-1", T1, "aprobado");
    poner(e4, CORTO, "pc-2", T2, "rechazado", sha(CORTO), { nota: "1" });
    assert.ok(!("conflictos_grupo" in (await leer(await yo4("murcialito").mias()))));
  }
});

test("H1025 CA5: las copias trasladadas de curated cuentan como decisiones del grupo", async () => {
  const copia = (id, revisora, decision, decidido_en) => ({
    id,
    sha: sha(id),
    revisora,
    decision,
    decidido_en,
    origen: { id: "00000000000000e1", sha: SHA(7) },
  });
  const traslados = {
    [`indicios/${INE}`]: {
      esquema: "traslados_backoffice@1",
      municipio: INE,
      coleccion: "indicios",
      decisiones: [copia(CORTO, "pc-2", "rechazado", T2)],
    },
  };
  const { e, yo } = await montar({ traslados });
  poner(e, LARGO, "pc-1", T1, "aprobado");
  const m = await leer(await yo("murcialito").mias());
  assert.deepEqual(m.conflictos_grupo, [
    {
      tramos: [LARGO, CORTO],
      decisiones: [
        { tramo_id: LARGO, revisora: "pc-1", decision: "aprobado", decidido_en: T1 },
        { tramo_id: CORTO, revisora: "pc-2", decision: "rechazado", decidido_en: T2 },
      ],
    },
  ]);
  // Las decisiones existentes no cambian: nada nuevo en R2.
  assert.equal(e.decisiones.objetos.size, 1);
});

// --- CA6 ----------------------------------------------------------------------------------------

test("H1025 CA6: cada petición se queda en OPERACIONES_MAX y las rutas por tramo siguen como antes", async () => {
  const { e, yo } = await montar();
  for (const [id, alias] of [[LARGO, "pc-1"], [CORTO, "pc-2"], [OTRO_LARGO, "pc-1"], [OTRO_CORTO, "pc-2"]]) poner(e, id, alias, T1, "aprobado");
  const operaciones = () => e.decisiones.operaciones + e.assets.llamadas.length;
  const medir = async (peticion) => {
    const antes = operaciones();
    const r = await peticion();
    assert.ok(r.status < 500, String(r.status));
    return operaciones() - antes;
  };
  const o1 = await medir(() => yo("pc-3").grupo(cuerpoGrupo("aprobado")));
  const o2 = await medir(() => yo("murcialito").mias());
  const o3 = await medir(() => yo("pc-1").decidir({ municipio: INE, tramo_id: SUELTO, tramo_sha256: sha(SUELTO), decision: "aprobado" }));
  for (const o of [o1, o2, o3]) assert.ok(o >= 1 && o <= OPERACIONES_MAX, String(o));
  assert.ok(o1 <= 10, String(o1));
});

test("H1025 CA6: validarGrupos y validarCuerpoGrupo son puras y rechazan lo que no está en la lista blanca", () => {
  const huellas = new Map(IDS.map((id) => [id, sha(id)]));
  const mapa = validarGrupos(GRUPOS, INE, huellas);
  assert.deepEqual(mapa.get(LARGO), { otro: CORTO, rol: "largo" });
  assert.deepEqual(mapa.get(CORTO), { otro: LARGO, rol: "corto" });
  assert.equal(validarGrupos(GRUPOS, "28001", huellas), null);
  assert.equal(validarGrupos(GRUPOS, INE, new Map([[LARGO, SHA(1)]])), null);
  assert.equal(validarGrupos(null, INE, huellas), null);
  assert.equal(validarGrupos([], INE, huellas), null);
  assert.deepEqual(INDICIOS.clavesCuerpoGrupo, ["calificativos", "decision", "municipio", "nota", "tramos"]);
  assert.equal(INDICIOS.rutaGrupos(INE), `/paquetes-indicios/${INE}/grupos.json`);
  assert.notEqual(validarCuerpoGrupo(cuerpoGrupo("aprobado")), null);
  assert.equal(validarCuerpoGrupo(cuerpoGrupo("dudoso")), null);
  assert.equal(validarCuerpoGrupo({ ...cuerpoGrupo("aprobado"), calificativos: ["inventado"] }), null);
  assert.equal(validarCuerpoGrupo([]), null);
});
