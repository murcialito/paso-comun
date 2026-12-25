// Tests de la nota propia (`GET …/mi-nota`) y del calificativo de la aprobación de un indicio
// (historia #760, ADR 0134 §3 y §7). Sin red.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { CALIFICATIVOS_INDICIOS, CANDIDATOS, INDICIOS } from "../src/colecciones.js";
import { calificativosValidos, entradaDe, validarCuerpo } from "../src/decisiones.js";
import { escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const T1 = "00000000000000a1";
const T2 = "00000000000000a2-1";
const C1 = "0000000000000001";
const INDICE = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  indicios: [T1, T2].map((id, i) => ({ tramo_id: id, indicio: "x", tramo_sha256: SHA(i + 1), fichero: `${id}.json` })),
};
const INDICE_CANDIDATOS = {
  esquema: "indice_paquetes@1",
  municipio: INE,
  candidatos: [{ candidate_id: C1, candidate_sha256: SHA(1) }],
};
const PERSONAS = [
  { correo: "ana@ejemplo.test", alias: "pc-1", roles: ["revisora"] },
  { correo: "beto@ejemplo.test", alias: "pc-2", roles: ["revisora"] },
  { correo: "solo-exportar@ejemplo.test", alias: "pc-9", roles: ["exportar"] },
];
const NOTA_ANA = "Motivo de Ana: el camino sigue abierto.";
const NOTA_BETO = "Motivo de Beto: no se ve en la ortofoto.";
const CAL = "estrechamiento_requiere_deslinde";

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
    // #1047: estos casos rechazan sin motivo; el motivo obligatorio se prueba en motivo-rechazo.test.mjs.
    exigirMotivoRechazo: false,
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices: { [INE]: INDICE_CANDIDATOS },
    indicesIndicios: { [INE]: INDICE },
    env: { REVISION_DOBLE: "0" },
  });
  const como = (alias) => ({
    decidir: (cuerpo, ruta = "/api/indicios/decisiones") => {
      e.tiempo.avanzar(2000);
      return e.pedir(ruta, {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
        cuerpo: JSON.stringify(cuerpo),
      });
    },
    nota: (consulta, ruta = "/api/indicios/mi-nota") => e.pedir(`${ruta}?${consulta}`, { jwt: jwts[alias] }),
    mias: () => e.pedir(`/api/indicios/mis-decisiones?municipio=${INE}`, { jwt: jwts[alias] }),
    exportar: () => e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts[alias] }),
  });
  return { e, como };
}

const cuerpoDe = (id, decision, extra = {}) => ({
  municipio: INE,
  tramo_id: id,
  tramo_sha256: SHA([T1, T2].indexOf(id) + 1),
  decision,
  ...extra,
});
const leer = async (r) => JSON.parse(await r.text());

// --- Nota propia (CA8, CA9, CA18) --------------------------------------------------------------

test("H760 CA18: cada persona recibe solo su nota; sin decisión propia, decision null", async () => {
  const { como } = await montar();
  assert.equal((await como("pc-1").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA_ANA }))).status, 201);
  assert.equal((await como("pc-2").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA_BETO }))).status, 201);
  const ana = await leer(await como("pc-1").nota(`municipio=${INE}&tramo_id=${T1}`));
  assert.equal(ana.esquema, "mi_nota_indicio@1");
  assert.equal(ana.nota, NOTA_ANA);
  assert.equal(ana.decision, "rechazado");
  assert.equal(ana.tramo_sha256, SHA(1));
  const beto = await leer(await como("pc-2").nota(`municipio=${INE}&tramo_id=${T1}`));
  assert.equal(beto.nota, NOTA_BETO);
  assert.ok(!JSON.stringify(ana).includes(NOTA_BETO) && !JSON.stringify(ana).includes("pc-2"));
  const nadie = await leer(await como("pc-1").nota(`municipio=${INE}&tramo_id=${T2}`));
  assert.deepEqual(nadie, { esquema: "mi_nota_indicio@1", municipio: INE, tramo_id: T2, decision: null, nota: null });
});

test("H760 CA9: solo la última decisión propia; una aprobación sin nota da nota null", async () => {
  const { como } = await montar();
  await como("pc-1").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA_ANA }));
  await como("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  const r = await leer(await como("pc-1").nota(`municipio=${INE}&tramo_id=${T1}`));
  assert.equal(r.decision, "aprobado");
  assert.equal(r.nota, null);
});

test("H760 CA18: sin permiso de decidir, 403; parámetros mal formados, 400; errores sin nota ni alias", async () => {
  const { como } = await montar();
  await como("pc-1").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA_ANA }));
  const casos = [
    [403, "sin_permiso", () => como("pc-9").nota(`municipio=${INE}&tramo_id=${T1}`)],
    [400, "peticion_no_valida", () => como("pc-1").nota(`municipio=${INE}`)],
    [400, "peticion_no_valida", () => como("pc-1").nota(`municipio=${INE}&tramo_id=${T1}&tramo_id=${T1}`)],
    [400, "peticion_no_valida", () => como("pc-1").nota(`municipio=2804&tramo_id=${T1}`)],
    [400, "peticion_no_valida", () => como("pc-1").nota(`municipio=${INE}&tramo_id=XYZ`)],
    [400, "peticion_no_valida", () => como("pc-1").nota(`municipio=${INE}&tramo_id=${T1}&otra=1`)],
    [400, "peticion_no_valida", () => como("pc-1").nota(`municipio=${INE}&candidate_id=${C1}`)],
  ];
  for (const [estado, codigo, hacer] of casos) {
    const r = await hacer();
    const texto = await r.text();
    assert.equal(r.status, estado, codigo);
    assert.deepEqual(JSON.parse(texto), { error: codigo });
    assert.ok(!texto.includes(NOTA_ANA) && !texto.includes("pc-1"));
  }
});

test("H760 CA18: la identidad de servicio no puede leer notas (403)", async () => {
  const CLIENT_ID = "abc123.access-servicio_1";
  const e = await escenario({
    // #1047: estos casos rechazan sin motivo; el motivo obligatorio se prueba en motivo-rechazo.test.mjs.
    exigirMotivoRechazo: false,
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices: { [INE]: INDICE_CANDIDATOS },
    indicesIndicios: { [INE]: INDICE },
    env: { REVISION_DOBLE: "0", SERVICIO_EXPORTAR: CLIENT_ID },
  });
  const jwt = await jwtValido(claves, {
    carga: { email: undefined, type: "app", sub: "", common_name: CLIENT_ID },
  });
  for (const ruta of [`/api/indicios/mi-nota?municipio=${INE}&tramo_id=${T1}`, `/api/mi-nota?municipio=${INE}&candidate_id=${C1}`]) {
    const r = await e.pedir(ruta, { jwt });
    assert.equal(r.status, 403);
  }
  const ok = await e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt });
  assert.equal(ok.status, 200);
});

test("H760 CA18: un objeto de R2 manipulado (otra revisora o nota inválida) da 503 sin cuerpo", async () => {
  const { e, como } = await montar();
  await como("pc-1").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA_ANA }));
  const [clave] = [...e.decisiones.objetos.keys()];
  const objeto = e.decisiones.objetos.get(clave);
  objeto.valor = JSON.stringify({ ...JSON.parse(objeto.valor), revisora: "pc-2" });
  const r = await como("pc-1").nota(`municipio=${INE}&tramo_id=${T1}`);
  assert.equal(r.status, 503);
  assert.deepEqual(await leer(r), { error: "no_disponible" });
});

test("H760 CA8: la ruta de candidatos devuelve mi_nota@1 con candidate_id", async () => {
  const { como } = await montar();
  const r = await como("pc-1").decidir(
    { municipio: INE, candidate_id: C1, candidate_sha256: SHA(1), decision: "rechazado", nota: NOTA_ANA },
    "/api/decisiones",
  );
  assert.equal(r.status, 201);
  const nota = await leer(await como("pc-1").nota(`municipio=${INE}&candidate_id=${C1}`, "/api/mi-nota"));
  assert.equal(nota.esquema, "mi_nota@1");
  assert.equal(nota.candidate_id, C1);
  assert.equal(nota.candidate_sha256, SHA(1));
  assert.equal(nota.nota, NOTA_ANA);
});

// --- Calificativo (CA20) ---------------------------------------------------------------------------

test("H760 CA20: una aprobación con calificativo se guarda en el cuerpo y en los metadatos", async () => {
  const { e, como } = await montar();
  const r = await como("pc-1").decidir(cuerpoDe(T1, "aprobado", { calificativos: [CAL] }));
  assert.equal(r.status, 201);
  const [clave] = [...e.decisiones.objetos.keys()];
  const objeto = e.decisiones.objetos.get(clave);
  assert.deepEqual(JSON.parse(objeto.valor).calificativos, [CAL]);
  assert.deepEqual(objeto.customMetadata, { decision: "aprobado", sha: SHA(1), nota: "0", calificativos: CAL });
  const mias = await leer(await como("pc-1").mias());
  assert.deepEqual(mias.decisiones[0].calificativos, [CAL]);
  const exportacion = await leer(await como("pc-9").exportar());
  assert.deepEqual(exportacion.decisiones[0].calificativos, [CAL]);
  assert.equal(exportacion.esquema, "exportacion_indicios@1");
  const nota = await leer(await como("pc-1").nota(`municipio=${INE}&tramo_id=${T1}`));
  assert.deepEqual(nota.calificativos, [CAL]);
});

test("H760 CA20: sin calificativos, mis-decisiones y la exportación salen como antes", async () => {
  const { como } = await montar();
  await como("pc-1").decidir(cuerpoDe(T1, "aprobado"));
  const mias = await leer(await como("pc-1").mias());
  assert.deepEqual(Object.keys(mias.decisiones[0]).sort(), ["decidido_en", "decision", "tramo_id", "tramo_sha256", "vigente"]);
  const exportacion = await leer(await como("pc-9").exportar());
  assert.ok(!("calificativos" in exportacion.decisiones[0]));
});

test("H760 CA20: 400 y nada guardado con rechazado, valor fuera de lista, repetido, vacío o en candidatos", async () => {
  const { e, como } = await montar();
  const casos = [
    () => como("pc-1").decidir(cuerpoDe(T1, "rechazado", { nota: NOTA_ANA, calificativos: [CAL] })),
    () => como("pc-1").decidir(cuerpoDe(T1, "aprobado", { calificativos: ["otro"] })),
    () => como("pc-1").decidir(cuerpoDe(T1, "aprobado", { calificativos: [CAL, CAL] })),
    () => como("pc-1").decidir(cuerpoDe(T1, "aprobado", { calificativos: [] })),
    () => como("pc-1").decidir(cuerpoDe(T1, "aprobado", { calificativos: CAL })),
    () =>
      como("pc-1").decidir(
        { municipio: INE, candidate_id: C1, candidate_sha256: SHA(1), decision: "aprobado", calificativos: [CAL] },
        "/api/decisiones",
      ),
  ];
  for (const hacer of casos) {
    const r = await hacer();
    assert.equal(r.status, 400);
    assert.deepEqual(await leer(r), { error: "peticion_no_valida" });
  }
  assert.equal(e.decisiones.objetos.size, 0);
});

test("H760 CA20: reglas puras del calificativo", () => {
  assert.deepEqual(INDICIOS.calificativos, CALIFICATIVOS_INDICIOS);
  // #839: los tramos a verificar tienen sus calificativos, solo con «rechazado».
  assert.deepEqual(CANDIDATOS.calificativos, ["desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"]);
  assert.deepEqual(calificativosValidos([CAL], "aprobado", INDICIOS), [CAL]);
  assert.equal(calificativosValidos([CAL], "aprobado", CANDIDATOS), null);
  assert.equal(calificativosValidos([CAL], "rechazado", INDICIOS), null);
  const v = validarCuerpo(cuerpoDe(T1, "aprobado"), INDICIOS);
  assert.equal(v.calificativos, undefined);
  const base = { key: `decisiones-indicios/${INE}/${T1}/pc-1/20270101T000000Z-0123456789abcdef.json` };
  const meta = { decision: "aprobado", sha: SHA(1), nota: "0" };
  assert.deepEqual(entradaDe({ ...base, customMetadata: { ...meta, calificativos: CAL } }, INDICIOS).calificativos, [CAL]);
  assert.equal(entradaDe({ ...base, customMetadata: { ...meta, calificativos: "otro" } }, INDICIOS), null);
  assert.equal(entradaDe({ ...base, customMetadata: { ...meta, decision: "rechazado", calificativos: CAL } }, INDICIOS), null);
  assert.ok(!("calificativos" in entradaDe({ ...base, customMetadata: meta }, INDICIOS)));
});
