// Tests de la API de decisiones (historia #463, ADR 0078 §4 y §5, ADR 0089). Sin red.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { MAX_NOTA, notaProblema } from "../src/decisiones.js";
import { OPERACIONES_MAX } from "../src/api.js";
import { CABECERAS } from "../src/respuestas.js";
import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const IDS = ["0000000000000001", "0000000000000002", "0000000000000003", "0000000000000004"];
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const INDICE = {
  esquema: "indice_paquetes@1",
  municipio: INE,
  candidatos: IDS.map((id, i) => ({ candidate_id: id, candidate_sha256: SHA(i + 1) })),
};
const [C1, C2, C3] = IDS;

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

async function montar({ doble = "1", indices = { [INE]: INDICE } } = {}) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices,
    env: { REVISION_DOBLE: doble ?? "0" },
  });
  const yo = (alias) => ({
    decidir: async (cuerpo, { cabeceras = {}, texto } = {}) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/decisiones", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN, ...cabeceras },
        cuerpo: texto ?? JSON.stringify(cuerpo),
      });
    },
    mias: (ine = INE) => e.pedir(`/api/mis-decisiones?municipio=${ine}`, { jwt: jwts[alias] }),
    exportar: (ine = INE) => e.pedir(`/api/exportar?municipio=${ine}`, { jwt: jwts[alias] }),
  });
  return { e, yo };
}

const cuerpoDe = (id, decision, extra = {}) => ({
  municipio: INE,
  candidate_id: id,
  candidate_sha256: SHA(IDS.indexOf(id) + 1),
  decision,
  ...extra,
});
const leer = async (r) => JSON.parse(await r.text());
const NOTA = "Motivo de la revisión sin más.";
const claves_ = (e) => [...e.decisiones.objetos.keys()];

// --- CA1 ----------------------------------------------------------------------------------------

test("H463 CA1: una decisión válida da 201 y deja un objeto decision@2 (desde #839) con el alias y el reloj del Worker", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir(cuerpoDe(C1, "aprobado", { nota: NOTA }));
  assert.equal(r.status, 201);
  const cuerpo = await leer(r);
  assert.deepEqual(Object.keys(cuerpo).sort(), ["decidido_en", "decision_id"]);
  assert.match(cuerpo.decision_id, /^[0-9a-f]{16}$/);
  assert.match(cuerpo.decidido_en, /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/);
  const [clave] = claves_(e);
  const compacto = cuerpo.decidido_en.replace(/[-:]/g, "");
  assert.equal(clave, `decisiones/${INE}/${C1}/pc-1/${compacto}-${cuerpo.decision_id}.json`);
  const guardado = JSON.parse(e.decisiones.objetos.get(clave).valor);
  assert.deepEqual(guardado, {
    esquema: "decision@2",
    decision_id: cuerpo.decision_id,
    municipio: INE,
    candidate_id: C1,
    candidate_sha256: SHA(1),
    decision: "aprobado",
    revisora: "pc-1",
    decidido_en: cuerpo.decidido_en,
    nota: NOTA,
  });
});

test("H463 CA1: lo guardado nunca lleva el correo, la IP ni el agente de usuario", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir(cuerpoDe(C1, "rechazado", { nota: NOTA }), {
    cabeceras: { "User-Agent": "agente-secreto/1.0", "CF-Connecting-IP": "203.0.113.7" },
  });
  assert.equal(r.status, 201);
  const [objeto] = e.decisiones.objetos.values();
  const todo = (claves_(e).join("") + objeto.valor + JSON.stringify(objeto.customMetadata)).toLowerCase();
  for (const x of ["ana@", "ejemplo.test", "agente-secreto", "203.0.113.7"]) assert.ok(!todo.includes(x), x);
});

// --- CA2 ----------------------------------------------------------------------------------------

test("H463 CA2: con una huella que no es la del índice desplegado, 409 huella_caducada y nada en R2", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir({ ...cuerpoDe(C1, "aprobado"), candidate_sha256: SHA(7) });
  assert.equal(r.status, 409);
  assert.deepEqual(await leer(r), { error: "huella_caducada" });
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H463 CA2: un candidato que ya no está en el índice también da huella_caducada", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir({ ...cuerpoDe(C1, "aprobado"), candidate_id: "ffffffffffffffff" });
  assert.equal(r.status, 409);
  assert.deepEqual(await leer(r), { error: "huella_caducada" });
  assert.equal(e.decisiones.objetos.size, 0);
});

// --- CA3 ----------------------------------------------------------------------------------------

test("H463 CA3: quien solo tiene el rol exportar no puede decidir (403, nada escrito)", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-9").decidir(cuerpoDe(C1, "aprobado"));
  assert.equal(r.status, 403);
  assert.equal(e.decisiones.objetos.size, 0);
  assert.equal(e.decisiones.operaciones, 0);
});

test("H463 CA3: sin entrada en REVISORAS o sin JWT, 403 vacío y nada escrito", async () => {
  const { e } = await montar();
  const ajeno = await jwtValido(claves, { carga: { email: "nadie@ejemplo.test" } });
  for (const jwt of [ajeno, undefined]) {
    const r = await e.pedir("/api/decisiones", {
      jwt,
      metodo: "POST",
      cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
      cuerpo: JSON.stringify(cuerpoDe(C1, "aprobado")),
    });
    assert.equal(r.status, 403);
    assert.equal((await r.text()).length, 0);
  }
  assert.equal(e.decisiones.operaciones, 0);
});

// --- CA4 ----------------------------------------------------------------------------------------

test("H463 CA4: mis-decisiones devuelve solo las de quien llama y nada de las demás", async () => {
  const { yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado", { nota: "nota-secreta-de-ana" }));
  await yo("pc-2").decidir(cuerpoDe(C1, "rechazado", { nota: "nota-secreta-de-beto" }));
  await yo("pc-2").decidir(cuerpoDe(C2, "dudoso"));
  const r = await yo("pc-1").mias();
  assert.equal(r.status, 200);
  const texto = await r.text();
  const cuerpo = JSON.parse(texto);
  assert.equal(cuerpo.esquema, "mis_decisiones@1");
  assert.deepEqual(
    cuerpo.decisiones.map((d) => [d.candidate_id, d.decision, d.vigente]),
    [[C1, "aprobado", true]],
  );
  assert.ok(!("disputas" in cuerpo));
  for (const x of ["pc-2", "beto", "nota-secreta", "rechazado", "dudoso"]) assert.ok(!texto.includes(x), x);
});

test("H463 CA4: con dos decisiones vigentes de otras dos, la tercera sin rol de desempate recibe 409 revision_completa", async () => {
  const { e, yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(C1, "aprobado"));
  const antes = e.decisiones.objetos.size;
  const r = await yo("pc-3").decidir(cuerpoDe(C1, "aprobado"));
  assert.equal(r.status, 409);
  assert.deepEqual(await leer(r), { error: "revision_completa" });
  assert.equal(e.decisiones.objetos.size, antes);
  const cerrados = (await leer(await yo("pc-3").mias())).cerrados;
  assert.deepEqual(cerrados, [C1]);
});

test("H463 CA4: en disputa, solo quien tiene rol de desempate ve las disputas y puede decidir (con nota)", async () => {
  const { e, yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(C1, "rechazado", { nota: NOTA }));
  assert.equal((await yo("pc-3").decidir(cuerpoDe(C1, "aprobado", { nota: NOTA }))).status, 409);
  assert.ok(!("disputas" in (await leer(await yo("pc-3").mias()))));
  const fundador = yo("murcialito");
  const mias = await leer(await fundador.mias());
  assert.deepEqual(mias.disputas.map((d) => d.candidate_id), [C1]);
  assert.deepEqual(mias.cerrados, []);
  const sinNota = await fundador.decidir(cuerpoDe(C1, "aprobado"));
  assert.equal(sinNota.status, 422);
  const ok = await fundador.decidir(cuerpoDe(C1, "aprobado", { nota: NOTA }));
  assert.equal(ok.status, 201);
  assert.equal(claves_(e).length, 3);
});

test("H463 CA4: una de las dos personas en disputa no es desempatadora aunque tenga el rol", async () => {
  const { yo } = await montar();
  await yo("murcialito").decidir(cuerpoDe(C1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(C1, "rechazado", { nota: NOTA }));
  const mias = await leer(await yo("murcialito").mias());
  assert.deepEqual(mias.disputas, []);
  // Para ella es un cambio de opinión, no un desempate: no se le exige nota en un aprobado.
  assert.equal((await yo("murcialito").decidir(cuerpoDe(C1, "aprobado"))).status, 201);
});

// --- CA5 ----------------------------------------------------------------------------------------

async function exportado(yo) {
  const r = await yo("murcialito").exportar();
  assert.equal(r.status, 200);
  const texto = await r.text();
  assert.ok(!texto.includes("nota"), "la exportación no lleva notas ni la palabra nota");
  return JSON.parse(texto);
}

test("H463 CA5: solo el rol exportar puede exportar", async () => {
  const { yo } = await montar();
  assert.equal((await yo("pc-1").exportar()).status, 403);
  assert.equal((await yo("pc-9").exportar()).status, 200);
});

test("H463 CA5: acuerdo de dos sale con las dos; disputa sin desempate, una sola con doble y dudoso no salen", async () => {
  const { yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(C1, "aprobado"));
  await yo("pc-1").decidir(cuerpoDe(C2, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(C2, "rechazado", { nota: NOTA }));
  await yo("pc-1").decidir(cuerpoDe(C3, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(IDS[3], "dudoso"));
  const x = await exportado(yo);
  assert.equal(x.esquema, "exportacion@1");
  assert.equal(x.regimen, "doble");
  assert.deepEqual(
    x.decisiones.map((d) => [d.candidate_id, d.revisora, d.decision, d.modalidad]),
    [
      [C1, "pc-1", "aprobado", "doble"],
      [C1, "pc-2", "aprobado", "doble"],
    ],
  );
  assert.deepEqual(x.resumen.no_exportados, {
    dudoso: 1,
    una_sola_decision: 1,
    disputa_sin_desempate: 1,
    huella_caducada: 0,
    fuera_del_indice: 0,
    inconsistente: 0,
  });
});

test("H463 CA5: una disputa con desempate válido sale con las tres", async () => {
  const { yo } = await montar();
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  await yo("pc-2").decidir(cuerpoDe(C1, "rechazado", { nota: NOTA }));
  await yo("murcialito").decidir(cuerpoDe(C1, "rechazado", { nota: NOTA }));
  const x = await exportado(yo);
  assert.deepEqual(x.decisiones.map((d) => [d.revisora, d.modalidad]), [
    ["pc-1", "desempate"],
    ["pc-2", "desempate"],
    ["murcialito", "desempate"],
  ]);
  assert.equal(x.resumen.candidatos_exportados, 1);
});

test("H463 CA5: en transición (sin REVISION_DOBLE) una sola decisión sale como simple", async () => {
  const { yo } = await montar({ doble: null });
  await yo("pc-1").decidir(cuerpoDe(C1, "rechazado", { nota: NOTA }));
  const x = await exportado(yo);
  assert.equal(x.regimen, "transicion");
  assert.deepEqual(x.decisiones.map((d) => d.modalidad), ["simple"]);
});

test("H463 CA5: huellas caducadas y candidatos fuera del índice no salen y se cuentan", async () => {
  const { e, yo } = await montar({ doble: null });
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  await yo("pc-1").decidir(cuerpoDe(C2, "aprobado"));
  // El índice desplegado cambia: C1 con otra huella y C2 desaparece.
  const nuevo = { ...INDICE, candidatos: [{ candidate_id: C1, candidate_sha256: SHA(8) }] };
  e.assets.fetch = ((original) => async (rq) => {
    if (new URL(rq.url).pathname === `/paquetes/${INE}/indice.json`) return new Response(JSON.stringify(nuevo));
    return original(rq);
  })(e.assets.fetch.bind(e.assets));
  const x = await leer(await e.pedir(`/api/exportar?municipio=${INE}`, { jwt: jwts.murcialito }));
  assert.deepEqual(x.decisiones, []);
  assert.equal(x.resumen.no_exportados.huella_caducada, 1);
  assert.equal(x.resumen.no_exportados.fuera_del_indice, 1);
});

// --- CA7 ----------------------------------------------------------------------------------------

test("H463 CA7: notas con forma de referencia, localizador, palabra vetada, larga o vacía dan 422 sin repetirlas", async () => {
  const { e, yo } = await montar();
  const malas = [
    "ver 28043A00100012 en el plano",
    "mirar http://x/?parcela=12",
    "indicio de usurpación",
    "x".repeat(MAX_NOTA + 1),
    "",
    "   ",
  ];
  for (const nota of malas) {
    const r = await yo("pc-1").decidir(cuerpoDe(C1, "aprobado", { nota }));
    assert.equal(r.status, 422, JSON.stringify(nota).slice(0, 20));
    const texto = await r.text();
    assert.deepEqual(JSON.parse(texto), { error: "nota_no_valida" });
  }
  assert.equal(e.decisiones.objetos.size, 0);
  assert.equal((await yo("pc-1").decidir(cuerpoDe(C1, "aprobado", { nota: "x".repeat(MAX_NOTA) }))).status, 201);
});

test("H463 CA7: un rechazado sin nota da 422 y un aprobado sin nota vale", async () => {
  const { e, yo } = await montar();
  assert.equal((await yo("pc-1").decidir(cuerpoDe(C1, "rechazado"))).status, 422);
  assert.equal(e.decisiones.objetos.size, 0);
  assert.equal((await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"))).status, 201);
});

test("H463 CA7: notaProblema acepta una nota normal y rechaza sin tildes ni mayúsculas la palabra vetada", () => {
  assert.equal(notaProblema("Se ve el trazado en 1956."), null);
  assert.notEqual(notaProblema("Un PROPIETARIO cerró"), null);
  assert.notEqual(notaProblema("USURPACION"), null);
  assert.notEqual(notaProblema("titularidad dudosa"), null);
});

// --- CA8 ----------------------------------------------------------------------------------------

test("H463 CA8: sin Content-Type application/json, 415 y nada escrito", async () => {
  const { e, yo } = await montar();
  for (const tipo of ["text/plain", "application/x-www-form-urlencoded"]) {
    const r = await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"), { cabeceras: { "Content-Type": tipo } });
    assert.equal(r.status, 415);
    assert.deepEqual(await leer(r), { error: "tipo_no_admitido" });
  }
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H463 CA8: con Origin distinto o ausente, 403 y nada escrito", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"), { cabeceras: { Origin: "https://otro.example" } });
  assert.equal(r.status, 403);
  assert.deepEqual(await leer(r), { error: "origen_no_admitido" });
  const sin = await e.pedir("/api/decisiones", {
    jwt: jwts["pc-1"],
    metodo: "POST",
    cabeceras: { "Content-Type": "application/json" },
    cuerpo: JSON.stringify(cuerpoDe(C1, "aprobado")),
  });
  assert.equal(sin.status, 403);
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H463 CA8: un cuerpo de más de 4096 bytes da 413 y nada escrito", async () => {
  const { e, yo } = await montar();
  const r = await yo("pc-1").decidir(null, { texto: JSON.stringify({ ...cuerpoDe(C1, "aprobado"), nota: "x".repeat(5000) }) });
  assert.equal(r.status, 413);
  assert.deepEqual(await leer(r), { error: "cuerpo_demasiado_grande" });
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H463 CA8: JSON no válido o claves fuera de la lista, 400 con código fijo y nada escrito", async () => {
  const { e, yo } = await montar();
  const casos = [
    { texto: "{roto" },
    { texto: "[]" },
    { texto: "null" },
    { texto: JSON.stringify({ ...cuerpoDe(C1, "aprobado"), revisora: "pc-2" }) },
    { texto: JSON.stringify({ ...cuerpoDe(C1, "aprobado"), decision: "quizá" }) },
    { texto: JSON.stringify({ ...cuerpoDe(C1, "aprobado"), candidate_sha256: "abc" }) },
    { texto: JSON.stringify({ ...cuerpoDe(C1, "aprobado"), municipio: "../x" }) },
    { texto: JSON.stringify({ ...cuerpoDe(C1, "aprobado"), nota: 5 }) },
    { texto: JSON.stringify({ municipio: INE, decision: "aprobado" }) },
  ];
  for (const c of casos) {
    const r = await yo("pc-1").decidir(null, c);
    assert.equal(r.status, 400, c.texto);
    assert.deepEqual(await leer(r), { error: "peticion_no_valida" });
  }
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H463 CA8: un put que no se completa porque el objeto existe da 409 conflicto", async () => {
  const { e, yo } = await montar();
  e.decisiones.put = async () => null;
  const r = await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  assert.equal(r.status, 409);
  assert.deepEqual(await leer(r), { error: "conflicto" });
});

test("H463 CA8: el put es de solo crear (onlyIf etagDoesNotMatch)", async () => {
  const { e, yo } = await montar();
  let opciones;
  const original = e.decisiones.put.bind(e.decisiones);
  e.decisiones.put = async (k, v, o) => {
    opciones = o;
    return original(k, v, o);
  };
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  assert.deepEqual(opciones.onlyIf, { etagDoesNotMatch: "*" });
});

// --- CA9 ----------------------------------------------------------------------------------------

test("H463 CA9: una segunda decisión de la misma persona crea otro objeto y cuenta la última", async () => {
  const { e, yo } = await montar({ doble: null });
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  const [primera] = claves_(e);
  await yo("pc-1").decidir(cuerpoDe(C1, "rechazado", { nota: NOTA }));
  assert.equal(e.decisiones.objetos.size, 2);
  assert.ok(e.decisiones.objetos.has(primera));
  const mias = await leer(await yo("pc-1").mias());
  assert.deepEqual(mias.decisiones.map((d) => d.decision), ["rechazado"]);
  const x = await exportado(yo);
  assert.deepEqual(x.decisiones.map((d) => d.decision), ["rechazado"]);
});

test("H463 CA9: un dudoso posterior a un aprobado deja a esa persona sin decisión decisiva", async () => {
  const { yo } = await montar({ doble: null });
  await yo("pc-1").decidir(cuerpoDe(C1, "aprobado"));
  await yo("pc-1").decidir(cuerpoDe(C1, "dudoso"));
  const x = await exportado(yo);
  assert.deepEqual(x.decisiones, []);
  assert.equal(x.resumen.no_exportados.dudoso, 1);
  // …y una segunda persona puede decidir sin que cuente la primera.
  await yo("pc-2").decidir(cuerpoDe(C1, "aprobado"));
  assert.equal((await exportado(yo)).decisiones.length, 1);
});

test("H463 CA9: con la misma hora gana la clave mayor (decision_id)", async () => {
  const { e, yo } = await montar({ doble: null });
  const base = `decisiones/${INE}/${C1}/pc-1/20271231T235959Z-`;
  const meta = (decision) => ({ decision, sha: SHA(1), nota: "1" });
  e.decisiones.objetos.set(base + "00000000000000aa.json", { valor: "{}", customMetadata: meta("aprobado") });
  e.decisiones.objetos.set(base + "00000000000000bb.json", { valor: "{}", customMetadata: meta("rechazado") });
  const x = await exportado(yo);
  assert.deepEqual(x.decisiones.map((d) => d.decision), ["rechazado"]);
});

// --- CA10 ---------------------------------------------------------------------------------------

test("H463 CA10: toda respuesta de la API lleva las cabeceras comunes", async () => {
  const { yo } = await montar();
  const respuestas = [
    await yo("pc-1").decidir(cuerpoDe(C1, "aprobado")),
    await yo("pc-1").decidir({ nada: 1 }),
    await yo("pc-1").mias(),
    await yo("pc-1").exportar(),
    await yo("murcialito").exportar(),
    await yo("murcialito").mias("00000"),
  ];
  assert.deepEqual(respuestas.map((r) => r.status), [201, 400, 200, 403, 200, 404]);
  for (const r of respuestas) {
    for (const [nombre, valor] of Object.entries(CABECERAS)) assert.equal(r.headers.get(nombre), valor, nombre);
    assert.equal(r.headers.get("Cache-Control"), "private, no-store");
    assert.match(r.headers.get("Content-Type"), /^application\/json/);
  }
});

test("H463 CA10: con 300 candidatos y 900 decisiones, cada petición hace como mucho 20 operaciones", async () => {
  const candidatos = Array.from({ length: 300 }, (_, i) => ({
    candidate_id: i.toString(16).padStart(16, "0"),
    candidate_sha256: SHA(i % 9),
  }));
  const { e, yo } = await montar({ indices: { [INE]: { ...INDICE, candidatos } } });
  let n = 0;
  for (const c of candidatos) {
    for (const alias of ["pc-1", "pc-2", "murcialito"]) {
      n += 1;
      const clave = `decisiones/${INE}/${c.candidate_id}/${alias}/20271231T2359${String(n % 60).padStart(2, "0")}Z-${n.toString(16).padStart(16, "0")}.json`;
      e.decisiones.objetos.set(clave, {
        valor: "{}",
        customMetadata: { decision: n % 2 ? "aprobado" : "rechazado", sha: c.candidate_sha256, nota: "1" },
      });
    }
  }
  assert.equal(e.decisiones.objetos.size, 900);
  const operaciones = () => e.decisiones.operaciones + e.assets.llamadas.length;
  const medir = async (peticion) => {
    const antes = operaciones();
    const r = await peticion();
    assert.ok(r.status < 500, String(r.status));
    return [r, operaciones() - antes];
  };
  const [r1, o1] = await medir(() => yo("murcialito").exportar());
  assert.equal(r1.status, 200);
  const [r2, o2] = await medir(() => yo("murcialito").mias());
  assert.equal(r2.status, 200);
  const [, o3] = await medir(() => yo("pc-3").decidir({ ...cuerpoDe(C1, "aprobado"), candidate_id: candidatos[5].candidate_id, candidate_sha256: candidatos[5].candidate_sha256 }));
  for (const o of [o1, o2, o3]) assert.ok(o >= 1 && o <= OPERACIONES_MAX, String(o));
});

test("H463 CA10: si hiciera falta pasar de 20 operaciones, 503 no_disponible en vez de seguir", async () => {
  const { e, yo } = await montar();
  const original = e.decisiones.list.bind(e.decisiones);
  e.decisiones.list = async (o) => ({ ...(await original(o)), truncated: true, cursor: "0" });
  const r = await yo("murcialito").exportar();
  assert.equal(r.status, 503);
  assert.deepEqual(await leer(r), { error: "no_disponible" });
});

test("H463 CA10: una ruta o método que no es de la API da 404 vacío", async () => {
  const { e } = await montar();
  for (const [ruta, metodo] of [["/api/decisiones", "GET"], ["/api/otra", "GET"], ["/api/exportar", "POST"]]) {
    const r = await e.pedir(ruta, { jwt: jwts.murcialito, metodo });
    assert.equal(r.status, 404, ruta);
    assert.equal((await r.text()).length, 0);
  }
});

// --- CA11 ---------------------------------------------------------------------------------------

test("H463 CA11: REVISION_DOBLE ausente o distinto de «0» y «1» cierra la API con 403 vacío", async () => {
  for (const valor of [undefined, "", "true", "2", "01", " 1"]) {
    const e = await escenario({
      claves,
      revisoras: await revisorasPara(PERSONAS),
      indices: { [INE]: INDICE },
      env: { REVISION_DOBLE: valor },
    });
    const rutas = [
      [`/api/exportar?municipio=${INE}`, "GET"],
      [`/api/mis-decisiones?municipio=${INE}`, "GET"],
      ["/api/decisiones", "POST"],
    ];
    for (const [ruta, metodo] of rutas) {
      const r = await e.pedir(ruta, { jwt: jwts.murcialito, metodo });
      assert.equal(r.status, 403, `${valor} ${ruta}`);
      assert.equal((await r.text()).length, 0);
    }
    assert.equal(e.decisiones.objetos.size, 0);
  }
});

test("H463 CA11: REVISION_DOBLE «0» y «1» abren la API", async () => {
  for (const valor of ["0", "1"]) {
    const { yo } = await montar({ doble: valor });
    assert.equal((await yo("murcialito").exportar()).status, 200, valor);
  }
});

test("H463 CA11: REVISORAS con dos alias iguales sin distinguir mayúsculas cierra el acceso", async () => {
  const personas = [
    { correo: "ana@ejemplo.test", alias: "Ana", roles: ["revisora"] },
    { correo: "beto@ejemplo.test", alias: "ana", roles: ["revisora"] },
  ];
  const e = await escenario({ claves, revisoras: await revisorasPara(personas), indices: { [INE]: INDICE } });
  const r = await e.pedir(`/api/mis-decisiones?municipio=${INE}`, { jwt: jwts["pc-1"] });
  assert.equal(r.status, 403);
  assert.equal((await r.text()).length, 0);
});
