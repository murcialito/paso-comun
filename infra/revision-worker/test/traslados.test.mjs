// Tests de las decisiones trasladadas en el Worker (historia #943, hija B de #941, ADR 0164).
// Sin red: dobles de ASSETS (índice y `/traslados/…`) y de R2.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { OPERACIONES_MAX } from "../src/api.js";
import { MES_RE, RESULTADOS } from "../src/campo.js";
import { CANDIDATOS, INDICIOS } from "../src/colecciones.js";
import { MAX_TRASLADOS, conTraslados, efectiva, validarTraslados } from "../src/decisiones.js";
import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const OLD = "00000000000000a1"; // id de origen (ya no está en el índice)
const NEW = "00000000000000b1"; // id de destino
const SAME = "00000000000000c1"; // mismo id con huella nueva
const HUERFANA = "00000000000000d1"; // decisión sin copia, sobre un id que ya no está
const SHA = (n) => String(n).repeat(64).slice(0, 64);
const INDICE = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  indicios: [
    { tramo_id: NEW, indicio: "x", tramo_sha256: SHA(2), fichero: `${NEW}.json` },
    { tramo_id: SAME, indicio: "x", tramo_sha256: SHA(4), fichero: `${SAME}.json` },
  ],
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

// Una copia de `decisiones` con los campos por defecto.
const copia = (id, revisora, decidido_en, extra = {}) => ({
  id,
  sha: SHA(2),
  revisora,
  decision: "aprobado",
  decidido_en,
  origen: { id: OLD, sha: SHA(1) },
  ...extra,
});
const fichero = (decisiones = [], campo, extra = {}) => {
  const doc = { esquema: "traslados_backoffice@1", municipio: INE, coleccion: "indicios", decisiones, ...extra };
  if (campo !== undefined) doc.campo = campo;
  return doc;
};

async function montar({ traslados = {}, indicesIndicios = { [INE]: INDICE }, indices = {} } = {}) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices,
    indicesIndicios,
    traslados,
    env: { REVISION_DOBLE: "1" },
  });
  const yo = (alias) => ({
    mias: () => e.pedir(`/api/indicios/mis-decisiones?municipio=${INE}`, { jwt: jwts[alias] }),
    nota: (id) => e.pedir(`/api/indicios/mi-nota?municipio=${INE}&tramo_id=${id}`, { jwt: jwts[alias] }),
    camposMias: () => e.pedir(`/api/campo/mis-registros?municipio=${INE}`, { jwt: jwts[alias] }),
    decidir: (cuerpo) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/indicios/decisiones", {
        jwt: jwts[alias],
        metodo: "POST",
        cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
        cuerpo: JSON.stringify(cuerpo),
      });
    },
    registrar: (cuerpo) => {
      e.tiempo.avanzar(2000);
      return e.pedir("/api/campo/registros", {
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
// Una decisión directa en R2, con su documento (para `mi-nota`).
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

// --- CA1 -----------------------------------------------------------------------------------------

test("H943 CA1: mis-decisiones da vigente la copia y mi-nota la nota de la raíz, sin contarla como huérfana", async () => {
  const { e, yo } = await montar({
    traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-1", T1, { calificativos: ["desplazado_transitable"] })]) },
  });
  poner(e, OLD, "pc-1", T1, "aprobado", SHA(1), { nota: NOTA, calificativos: ["desplazado_transitable"] });
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones, [
    { tramo_id: NEW, tramo_sha256: SHA(2), decision: "aprobado", decidido_en: T1, vigente: true, calificativos: ["desplazado_transitable"] },
  ]);
  const n = await leer(await yo("pc-1").nota(NEW));
  assert.deepEqual(n, {
    esquema: "mi_nota_indicio@1",
    municipio: INE,
    tramo_id: NEW,
    tramo_sha256: SHA(2),
    decision: "aprobado",
    decidido_en: T1,
    nota: NOTA,
    calificativos: ["desplazado_transitable"],
  });
  // Otra persona no ve nada de pc-1 (registro ciego): ni la copia ni la raíz.
  const otra = await leer(await yo("pc-2").mias());
  assert.deepEqual(otra.decisiones, []);
  assert.equal((await leer(await yo("pc-2").nota(NEW))).decision, null);
});

test("H943 CA1: mi-nota de una copia sin la raíz en R2 da nota null con la huella de la copia", async () => {
  const { yo } = await montar({ traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-1", T1)]) } });
  const n = await leer(await yo("pc-1").nota(NEW));
  assert.equal(n.nota, null);
  assert.equal(n.tramo_sha256, SHA(2));
  assert.equal(n.decision, "aprobado");
});

test("H943 CA1: mi-nota con una copia gasta como mucho el tope de operaciones", async () => {
  const { e, yo } = await montar({ traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-1", T1)]) } });
  poner(e, OLD, "pc-1", T1, "aprobado", SHA(1), { nota: NOTA });
  e.decisiones.operaciones = 0;
  e.assets.llamadas.length = 0;
  assert.equal((await yo("pc-1").nota(NEW)).status, 200);
  assert.ok(e.decisiones.operaciones + e.assets.llamadas.length <= OPERACIONES_MAX);
});

// --- CA2 -----------------------------------------------------------------------------------------

test("H943 CA2: mismo id con huella nueva: la copia gana a la directa caducada con el mismo instante", async () => {
  const { e, yo } = await montar({
    traslados: { [`indicios/${INE}`]: fichero([copia(SAME, "pc-1", T1, { sha: SHA(4), origen: { id: SAME, sha: SHA(3) } })]) },
  });
  poner(e, SAME, "pc-1", T1, "aprobado", SHA(3), { nota: NOTA });
  const m = await leer(await yo("pc-1").mias());
  assert.equal(m.decisiones.length, 1);
  assert.equal(m.decisiones[0].tramo_sha256, SHA(4));
  assert.equal(m.decisiones[0].vigente, true);
  const n = await leer(await yo("pc-1").nota(SAME));
  assert.equal(n.nota, NOTA);
  assert.equal(n.tramo_sha256, SHA(4));
});

// --- CA3 -----------------------------------------------------------------------------------------

test("H943 CA3: una copia con huella distinta de la del índice sale caducada", async () => {
  const { yo } = await montar({ traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-1", T1, { sha: SHA(3) })]) } });
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((d) => [d.tramo_id, d.tramo_sha256, d.vigente]), [[NEW, SHA(3), false]]);
});

// --- CA4 -----------------------------------------------------------------------------------------

test("H943 CA4: gana la más reciente; en empate, la directa si es vigente y si no, la copia", async () => {
  const { e, yo } = await montar({ traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-1", T2)]) } });
  // Directa nueva más reciente: gana a la copia.
  poner(e, NEW, "pc-1", T3, "rechazado", SHA(2), { nota: NOTA });
  let m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((d) => [d.decision, d.decidido_en]), [["rechazado", T3]]);
  assert.equal((await leer(await yo("pc-1").nota(NEW))).nota, NOTA);
  // La copia más reciente que la directa: gana la copia.
  e.decisiones.objetos.clear();
  poner(e, NEW, "pc-1", T1, "rechazado", SHA(2), { nota: NOTA });
  m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((d) => [d.decision, d.decidido_en]), [["aprobado", T2]]);
  // Empate con directa vigente: la directa.
  e.decisiones.objetos.clear();
  poner(e, NEW, "pc-1", T2, "rechazado", SHA(2), { nota: NOTA });
  m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((d) => d.decision), ["rechazado"]);
  // Empate con directa caducada: la copia.
  e.decisiones.objetos.clear();
  poner(e, NEW, "pc-1", T2, "rechazado", SHA(7), { nota: NOTA });
  m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.decisiones.map((d) => [d.decision, d.vigente]), [["aprobado", true]]);
});

test("H943 CA4: conTraslados y efectiva puros", () => {
  const d = { alias: "A", decidido_en: T2, sha: SHA(2), decision: "rechazado" };
  const c = { alias: "A", decidido_en: T2, sha: SHA(2), decision: "aprobado", trasladada: true };
  assert.equal(efectiva(d, c, SHA(2)), d);
  assert.equal(efectiva(d, c, SHA(5)), c);
  assert.equal(efectiva(undefined, c, SHA(2)), c);
  assert.equal(efectiva(d, undefined, SHA(2)), d);
  const personas = new Map([["a", d]]);
  assert.equal(conTraslados(personas, undefined, SHA(2)), personas);
  assert.equal(conTraslados(personas, new Map(), SHA(2)), personas);
  const r = conTraslados(personas, new Map([["a", { ...c, decidido_en: T3 }], ["b", c]]), SHA(2));
  assert.deepEqual([...r.keys()].sort(), ["a", "b"]);
  assert.equal(r.get("a").decidido_en, T3);
  assert.equal(personas.size, 1, "no muta la entrada");
});

// --- CA5 -----------------------------------------------------------------------------------------

test("H943 CA5: las copias vigentes cuentan como decisiones de otra persona: cerrados y puerta", async () => {
  const { e, yo } = await montar({
    traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-3", T1), copia(NEW, "pc-2", T1)]) },
  });
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(m.cerrados, [NEW]);
  const r = await yo("pc-1").decidir({ municipio: INE, tramo_id: NEW, tramo_sha256: SHA(2), decision: "aprobado" });
  assert.equal(r.status, 409);
  assert.deepEqual(await leer(r), { error: "revision_completa" });
  assert.equal([...e.decisiones.objetos.keys()].length, 0);
  // Una copia con huella caducada no cuenta.
  const { yo: yo2 } = await montar({
    traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-3", T1, { sha: SHA(9) }), copia(NEW, "pc-2", T1)]) },
  });
  assert.deepEqual((await leer(await yo2("pc-1").mias())).cerrados, []);
});

test("H943 CA5: disputa entre una copia y una directa: la ve y la desempata quien desempata", async () => {
  const { e, yo } = await montar({ traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-3", T1, { decision: "rechazado" })]) } });
  poner(e, NEW, "pc-2", T2, "aprobado", SHA(2));
  const m = await leer(await yo("murcialito").mias());
  assert.equal(m.disputas.length, 1);
  assert.deepEqual(
    m.disputas[0].decisiones.map((d) => [d.revisora, d.decision]).sort(),
    [["pc-2", "aprobado"], ["pc-3", "rechazado"]],
  );
  assert.equal((await leer(await yo("pc-1").mias())).disputas, undefined);
  // Sin nota no desempata; con nota, sí.
  const cuerpo = { municipio: INE, tramo_id: NEW, tramo_sha256: SHA(2), decision: "aprobado" };
  assert.equal((await yo("murcialito").decidir(cuerpo)).status, 422);
  assert.equal((await yo("murcialito").decidir({ ...cuerpo, nota: NOTA })).status, 201);
});

// --- CA6 -----------------------------------------------------------------------------------------

test("H943 CA6: mis-registros da vigente la comprobación trasladada y no lista la raíz", async () => {
  const campo = [{ id: NEW, sha: SHA(2), revisora: "pc-1", resultado: "comprobado_en_campo", mes: "2027-01", registrado_en: T1, origen: { id: OLD, sha: SHA(1) } }];
  const { e, yo } = await montar({ traslados: { [`indicios/${INE}`]: fichero([], campo) } });
  ponerCampo(e, OLD, "pc-1", T1, "comprobado_en_campo", SHA(1));
  const m = await leer(await yo("pc-1").camposMias());
  assert.deepEqual(m.registros, [
    { coleccion: "indicios", id: NEW, resultado: "comprobado_en_campo", mes: "2027-01", registrado_en: T1, vigente: true },
  ]);
  // Otra persona no ve nada.
  assert.deepEqual((await leer(await yo("pc-2").camposMias())).registros, []);
  // Registrar una comprobación nueva sigue como antes y gana por ser más reciente.
  const r = await yo("pc-1").registrar({
    municipio: INE,
    coleccion: "indicios",
    id: NEW,
    huella: SHA(2),
    resultado: "no_comprobable",
    comprobado_en: "2027-01-14T10:00:00Z",
  });
  assert.equal(r.status, 201);
  const despues = await leer(await yo("pc-1").camposMias());
  assert.deepEqual(despues.registros.map((x) => [x.id, x.resultado, x.vigente]), [[NEW, "no_comprobable", true]]);
});

test("H943 CA6: la copia de campo caducada sale no vigente; la directa vigente empata a su favor", async () => {
  const campo = [{ id: NEW, sha: SHA(3), revisora: "pc-1", resultado: "comprobado_en_campo", mes: "2027-01", registrado_en: T1, origen: { id: OLD, sha: SHA(1) } }];
  const { e, yo } = await montar({ traslados: { [`indicios/${INE}`]: fichero([], campo) } });
  assert.equal((await leer(await yo("pc-1").camposMias())).registros[0].vigente, false);
  ponerCampo(e, NEW, "pc-1", T1, "no_comprobable", SHA(2));
  const m = await leer(await yo("pc-1").camposMias());
  assert.deepEqual(m.registros.map((x) => [x.resultado, x.vigente]), [["no_comprobable", true]]);
});

// --- CA7 -----------------------------------------------------------------------------------------

test("H943 CA7: una decisión sobre un id que ninguna copia toma como raíz sigue saliendo como propia no vigente", async () => {
  const { e, yo } = await montar({ traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-1", T1)]) } });
  poner(e, OLD, "pc-1", T1, "aprobado", SHA(1)); // raíz: no sale
  poner(e, HUERFANA, "pc-1", T2, "rechazado", SHA(6), { nota: NOTA }); // huérfana: sale
  poner(e, OLD, "pc-1", T3, "rechazado", SHA(1), { nota: NOTA }); // posterior a la exportación: la última de pc-1 sobre OLD
  const m = await leer(await yo("pc-1").mias());
  assert.deepEqual(
    m.decisiones.map((d) => [d.tramo_id, d.decision, d.vigente]),
    [[OLD, "rechazado", false], [NEW, "aprobado", true], [HUERFANA, "rechazado", false]],
  );
});

test("H943 CA7: sin fichero de traslados cada respuesta sale byte a byte igual", async () => {
  const sin = await montar();
  const vacio = await montar({ traslados: { [`indicios/${INE}`]: fichero([]) } });
  for (const { e } of [sin, vacio]) {
    poner(e, NEW, "pc-1", T1, "aprobado", SHA(2), { nota: NOTA });
    poner(e, SAME, "pc-1", T2, "rechazado", SHA(3), { nota: NOTA });
    poner(e, HUERFANA, "pc-2", T2, "aprobado", SHA(6));
    poner(e, NEW, "pc-2", T2, "aprobado", SHA(2));
    poner(e, NEW, "pc-3", T2, "rechazado", SHA(2), { nota: NOTA });
    ponerCampo(e, NEW, "pc-1", T1, "no_comprobable", SHA(2));
  }
  for (const alias of ["pc-1", "pc-2", "murcialito"]) {
    assert.equal(await (await vacio.yo(alias).mias()).text(), await (await sin.yo(alias).mias()).text(), alias);
    assert.equal(await (await vacio.yo(alias).nota(NEW)).text(), await (await sin.yo(alias).nota(NEW)).text(), alias);
    assert.equal(await (await vacio.yo(alias).camposMias()).text(), await (await sin.yo(alias).camposMias()).text(), alias);
  }
  assert.equal((await leer(await sin.yo("murcialito").mias())).cerrados.length, 1);
});

// --- CA8 -----------------------------------------------------------------------------------------

const CAMPO_OK = { id: NEW, sha: SHA(2), revisora: "pc-1", resultado: "comprobado_en_campo", mes: "2027-01", registrado_en: T1, origen: { id: OLD, sha: SHA(1) } };
const mal = (nombre, cambia) => [nombre, cambia];
const MALOS = [
  mal("esquema", (d) => ({ ...d, esquema: "traslados_backoffice@2" })),
  mal("municipio", (d) => ({ ...d, municipio: "28001" })),
  mal("coleccion", (d) => ({ ...d, coleccion: "candidatos" })),
  mal("clave desconocida", (d) => ({ ...d, extra: 1 })),
  mal("clave desconocida en una copia", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], nota: "x" }] })),
  mal("falta una clave", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], origen: undefined }] })),
  mal("decisiones no es lista", (d) => ({ ...d, decisiones: {} })),
  mal("id", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], id: "no-es-un-id" }] })),
  mal("huella", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], sha: "abc" }] })),
  mal("alias", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], revisora: "-mal alias" }] })),
  mal("decisión", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], decision: "dudoso" }] })),
  mal("calificativo", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], calificativos: ["inventado"] }] })),
  mal("calificativo con rechazo", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], decision: "rechazado", calificativos: ["desplazado_transitable"] }] })),
  mal("instante", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], decidido_en: "2027-02-30T10:00:00Z" }] })),
  mal("instante sin Z", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], decidido_en: "2027-01-10T10:00:00" }] })),
  mal("origen", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], origen: { id: OLD } }] })),
  mal("origen con huella", (d) => ({ ...d, decisiones: [{ ...d.decisiones[0], origen: { id: OLD, sha: "x" } }] })),
  mal("copia repetida", (d) => ({ ...d, decisiones: [d.decisiones[0], { ...d.decisiones[0], revisora: "PC-1" }] })),
  mal("campo: mes", (d) => ({ ...d, campo: [{ ...CAMPO_OK, mes: "2027-13" }] })),
  mal("campo: resultado", (d) => ({ ...d, campo: [{ ...CAMPO_OK, resultado: "otro" }] })),
  mal("campo: clave desconocida", (d) => ({ ...d, campo: [{ ...CAMPO_OK, nota: "x" }] })),
  mal("campo: instante", (d) => ({ ...d, campo: [{ ...CAMPO_OK, registrado_en: "ayer" }] })),
];

test("H943 CA8: un fichero que no valida se ignora entero y la respuesta es la de sin traslados", async () => {
  const bueno = fichero([copia(NEW, "pc-1", T1), copia(NEW, "pc-2", T1, { decision: "rechazado" })], [CAMPO_OK]);
  const sin = await montar();
  const ref = await (await sin.yo("pc-1").mias()).text();
  const refCampo = await (await sin.yo("pc-1").camposMias()).text();
  // El bueno cambia la respuesta (si no, la prueba no probaría nada).
  const ok = await montar({ traslados: { [`indicios/${INE}`]: bueno } });
  assert.notEqual(await (await ok.yo("pc-1").mias()).text(), ref);
  assert.notEqual(await (await ok.yo("pc-1").camposMias()).text(), refCampo);
  for (const [nombre, cambia] of MALOS) {
    const doc = JSON.parse(JSON.stringify(cambia(JSON.parse(JSON.stringify(bueno)))));
    const { yo } = await montar({ traslados: { [`indicios/${INE}`]: cambia(bueno) } });
    const r = await (await yo("pc-1").mias()).text();
    assert.equal(r, ref, nombre);
    assert.equal(await (await yo("pc-1").camposMias()).text(), refCampo, nombre);
    assert.equal(validarTraslados(doc, INDICIOS, INE), null, nombre);
    assert.ok(!r.includes("pc-2") && !r.includes("rechazado"), nombre);
  }
  assert.notEqual(validarTraslados(JSON.parse(JSON.stringify(bueno)), INDICIOS, INE), null);
});

test("H943 CA8: texto que no es JSON, de más de 2.000.000 bytes o de otra colección se ignora", async () => {
  const sin = await montar();
  const ref = await (await sin.yo("pc-1").mias()).text();
  const bueno = JSON.stringify(fichero([copia(NEW, "pc-1", T1)]));
  const casos = {
    "no es JSON": "{no",
    "demasiado grande": bueno + " ".repeat(MAX_TRASLADOS),
    "multibyte": bueno + "ñ".repeat(MAX_TRASLADOS / 2),
    "cuerpo vacío": "",
    "lista": "[]",
  };
  for (const [nombre, texto] of Object.entries(casos)) {
    const { yo } = await montar({ traslados: { [`indicios/${INE}`]: texto } });
    assert.equal(await (await yo("pc-1").mias()).text(), ref, nombre);
  }
  // Justo bajo el tope, vale.
  const holgado = bueno + " ".repeat(MAX_TRASLADOS - bueno.length);
  const { yo } = await montar({ traslados: { [`indicios/${INE}`]: holgado } });
  assert.equal((await leer(await yo("pc-1").mias())).decisiones.length, 1);
  // Un fichero de indicios no vale como de candidatos.
  assert.equal(validarTraslados(fichero([copia(NEW, "pc-1", T1)]), CANDIDATOS, INE), null);
});

test("H943 CA8: las constantes copiadas de campo.js coinciden", () => {
  const doc = fichero([], [{ ...CAMPO_OK }]);
  for (const r of RESULTADOS) assert.notEqual(validarTraslados({ ...doc, campo: [{ ...CAMPO_OK, resultado: r }] }, INDICIOS, INE), null);
  for (const mes of ["2027-01", "2099-12", "2020-06"]) {
    assert.ok(MES_RE.test(mes));
    assert.notEqual(validarTraslados({ ...doc, campo: [{ ...CAMPO_OK, mes }] }, INDICIOS, INE), null);
  }
  for (const mes of ["2027-00", "1999-01", "2027-1"]) {
    assert.ok(!MES_RE.test(mes));
    assert.equal(validarTraslados({ ...doc, campo: [{ ...CAMPO_OK, mes }] }, INDICIOS, INE), null);
  }
});

test("H943 CA8: validarTraslados da la forma esperada", () => {
  const t = validarTraslados(fichero([copia(NEW, "Pc-1", T1, { calificativos: ["desplazado_transitable"] })], [CAMPO_OK]), INDICIOS, INE);
  const v = t.decisiones.get(NEW).get("pc-1");
  assert.equal(v.trasladada, true);
  assert.deepEqual(v.origen, { id: OLD, sha: SHA(1) });
  assert.equal(v.alias, "Pc-1");
  assert.deepEqual(v.calificativos, ["desplazado_transitable"]);
  assert.ok(t.raices.has(`${OLD}|pc-1|${T1}`));
  assert.ok(t.raices.has(`campo|indicios|${OLD}|pc-1|${T1}`));
  assert.equal(t.campo.get(`indicios|${NEW}`).get("pc-1").resultado, "comprobado_en_campo");
});

// --- CA9 -----------------------------------------------------------------------------------------

test("H943 CA9: exportar y campo/exportar no leen los traslados y responden como sin ellos", async () => {
  const con = await montar({
    traslados: { [`indicios/${INE}`]: fichero([copia(NEW, "pc-1", T1)], [CAMPO_OK]) },
    indices: {},
  });
  const sin = await montar();
  for (const { e } of [con, sin]) {
    poner(e, NEW, "pc-2", T2, "aprobado", SHA(2));
    poner(e, OLD, "pc-1", T1, "aprobado", SHA(1));
    ponerCampo(e, NEW, "pc-2", T1, "no_comprobable", SHA(2));
  }
  for (const ruta of [`/api/indicios/exportar?municipio=${INE}`, `/api/campo/exportar?municipio=${INE}`]) {
    const a = await con.e.pedir(ruta, { jwt: jwts.murcialito });
    const b = await sin.e.pedir(ruta, { jwt: jwts.murcialito });
    assert.equal(a.status, 200);
    assert.equal((await a.text()).replace(/"exportado_en":"[^"]*"/, ""), (await b.text()).replace(/"exportado_en":"[^"]*"/, ""), ruta);
  }
  assert.ok(!con.e.assets.llamadas.some((l) => l.startsWith("/traslados/")));
});

// --- Franjas y reserva ---------------------------------------------------------------------------

test("H943 CA7: las franjas no leen traslados", async () => {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indicesFranjas: { [INE]: { esquema: "indice_paquetes_franjas@1", municipio: INE, franjas: [] } },
    env: { REVISION_DOBLE: "1" },
  });
  const r = await e.pedir(`/api/franjas/mis-decisiones?municipio=${INE}`, { jwt: jwts["pc-1"] });
  assert.equal(r.status, 200);
  assert.ok(!e.assets.llamadas.some((l) => l.startsWith("/traslados/")));
});
