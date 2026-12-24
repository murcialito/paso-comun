// Exportación con decisiones trasladadas (historia #944, hija C de #941, ADR 0164): se resuelve con
// las copias pero solo se emiten las directas. Sin red: dobles de ASSETS y de R2.

import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const INE = "28043";
const OLD = "00000000000000a1"; // id de origen (ya no está en el índice)
const NEW = "00000000000000b1"; // id de destino
const SAME = "00000000000000c1"; // mismo id con huella nueva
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

const copia = (id, revisora, decidido_en, decision = "aprobado", extra = {}) => ({
  id,
  sha: SHA(2),
  revisora,
  decision,
  decidido_en,
  origen: { id: OLD, sha: SHA(1) },
  ...extra,
});
const fichero = (decisiones = [], campo) => {
  const doc = { esquema: "traslados_backoffice@1", municipio: INE, coleccion: "indicios", decisiones };
  if (campo !== undefined) doc.campo = campo;
  return doc;
};
const compacto = (iso) => iso.replace(/[-:]/g, "");

async function montar({ decisiones = [], campo, doble = "1" } = {}) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices: {},
    indicesIndicios: { [INE]: INDICE },
    traslados: decisiones.length === 0 && campo === undefined ? {} : { [`indicios/${INE}`]: fichero(decisiones, campo) },
    env: { REVISION_DOBLE: doble },
  });
  return e;
}
function poner(e, id, alias, iso, decision, sha, { nota } = {}) {
  e.n = (e.n ?? 0) + 1;
  const hash = e.n.toString(16).padStart(16, "0");
  const clave = `decisiones-indicios/${INE}/${id}/${alias}/${compacto(iso)}-${hash}.json`;
  const doc = { esquema: "decision_indicio@1", decision_id: hash, municipio: INE, tramo_id: id, tramo_sha256: sha, decision, revisora: alias, decidido_en: iso };
  if (nota !== undefined) doc.nota = nota;
  e.decisiones.objetos.set(clave, { valor: JSON.stringify(doc), customMetadata: { decision, sha, nota: nota === undefined ? "0" : "1" } });
}
function ponerCampo(e, id, alias, iso, resultado, sha, mes = "2027-01") {
  e.n = (e.n ?? 0) + 1;
  const hash = e.n.toString(16).padStart(16, "0");
  const clave = `campo/${INE}/indicios/${id}/${alias}/${compacto(iso)}-${hash}.json`;
  e.decisiones.objetos.set(clave, { valor: "{}", customMetadata: { resultado, sha, mes, fotos: "0" } });
}
const exportar = async (e, ruta = "/api/indicios/exportar") => JSON.parse(await (await e.pedir(`${ruta}?municipio=${INE}`, { jwt: jwts.murcialito })).text());
const resumen = (x) => x.resumen.no_exportados;

test("H944 CA2: una copia no sale ni cuenta; la raíz sobre el id de origen cuenta como fuera_del_indice", async () => {
  const e = await montar({ decisiones: [copia(NEW, "pc-1", T1), copia(SAME, "pc-2", T1, "aprobado", { sha: SHA(4) })] });
  poner(e, OLD, "pc-1", T1, "aprobado", SHA(1)); // raíz de la copia de NEW
  poner(e, SAME, "pc-2", T1, "aprobado", SHA(3)); // raíz sobre el mismo id con huella vieja
  const x = await exportar(e);
  assert.deepEqual(x.decisiones, []);
  assert.equal(x.resumen.decisiones_exportadas, 0);
  assert.equal(resumen(x).fuera_del_indice, 1);
  assert.equal(resumen(x).huella_caducada, 0);
  assert.equal(resumen(x).una_sola_decision, 0);
  const suma = Object.values(resumen(x)).reduce((a, b) => a + b, 0);
  assert.ok(x.resumen.tramos_con_decisiones >= x.resumen.tramos_exportados + suma);
});

test("H944 CA2: una copia caducada sin directa tampoco cuenta como huella_caducada", async () => {
  const e = await montar({ decisiones: [copia(NEW, "pc-1", T1, "aprobado", { sha: SHA(5) })] });
  const x = await exportar(e);
  assert.deepEqual(x.decisiones, []);
  assert.equal(resumen(x).huella_caducada, 0);
});

test("H944 CA3: copia de X más directa de Y coincidente sale doble y solo se emite la de Y", async () => {
  const e = await montar({ decisiones: [copia(NEW, "pc-1", T1)] });
  poner(e, NEW, "pc-2", T2, "aprobado", SHA(2));
  const x = await exportar(e);
  assert.deepEqual(x.decisiones.map((d) => [d.revisora, d.decision, d.modalidad]), [["pc-2", "aprobado", "doble"]]);
  assert.equal(resumen(x).una_sola_decision, 0);
  assert.equal(x.resumen.decisiones_exportadas, 1);
  assert.equal(x.resumen.tramos_exportados, 1);
});

test("H944 CA3: la disputa entre una copia y una directa la resuelve el desempate con nota", async () => {
  const e = await montar({ decisiones: [copia(NEW, "pc-1", T1, "aprobado")] });
  poner(e, NEW, "pc-2", T2, "rechazado", SHA(2), { nota: NOTA });
  let x = await exportar(e);
  assert.deepEqual(x.decisiones, []);
  assert.equal(resumen(x).disputa_sin_desempate, 1);
  poner(e, NEW, "murcialito", T3, "rechazado", SHA(2), { nota: NOTA });
  x = await exportar(e);
  assert.deepEqual(
    x.decisiones.map((d) => [d.revisora, d.decision, d.modalidad]),
    [["pc-2", "rechazado", "desempate"], ["murcialito", "rechazado", "desempate"]],
  );
  assert.equal(resumen(x).disputa_sin_desempate, 0);
});

test("H944 CA3: el desempate sin nota no vale; con la copia como desempate sí", async () => {
  const e = await montar({ decisiones: [copia(NEW, "pc-1", T1, "aprobado"), copia(NEW, "murcialito", T3, "rechazado")] });
  poner(e, NEW, "pc-2", T2, "rechazado", SHA(2), { nota: NOTA });
  const x = await exportar(e);
  assert.deepEqual(x.decisiones.map((d) => [d.revisora, d.modalidad]), [["pc-2", "desempate"]]);
});

test("H944 CA3: en transición una directa sola sigue siendo simple y con una copia sale doble", async () => {
  const sola = await montar({ doble: "0" });
  poner(sola, NEW, "pc-2", T2, "aprobado", SHA(2));
  assert.deepEqual((await exportar(sola)).decisiones.map((d) => [d.revisora, d.modalidad]), [["pc-2", "simple"]]);
  const con = await montar({ doble: "0", decisiones: [copia(NEW, "pc-1", T1)] });
  poner(con, NEW, "pc-2", T2, "aprobado", SHA(2));
  assert.deepEqual((await exportar(con)).decisiones.map((d) => [d.revisora, d.modalidad]), [["pc-2", "doble"]]);
});

test("H944 CA5: campo/exportar no exporta las trasladadas ni las cuenta, salvo la raíz sobre su id de origen", async () => {
  const campo = [
    { id: NEW, sha: SHA(2), revisora: "pc-1", resultado: "comprobado_en_campo", mes: "2027-01", registrado_en: T1, origen: { id: OLD, sha: SHA(1) } },
    { id: SAME, sha: SHA(4), revisora: "pc-2", resultado: "no_comprobable", mes: "2027-01", registrado_en: T1, origen: { id: SAME, sha: SHA(3) } },
  ];
  const e = await montar({ campo });
  ponerCampo(e, OLD, "pc-1", T1, "comprobado_en_campo", SHA(1)); // raíz sobre el id de origen
  ponerCampo(e, SAME, "pc-2", T1, "no_comprobable", SHA(3)); // raíz sobre el mismo id: sustituida
  ponerCampo(e, NEW, "pc-8", T2, "no_comprobable", SHA(2)); // directa propia de otra persona
  const x = await exportar(e, "/api/campo/exportar");
  assert.deepEqual(x.registros.map((r) => [r.id, r.revisora]), [[NEW, "pc-8"]]);
  assert.deepEqual(x.resumen.no_exportados, { huella_caducada: 0, fuera_del_indice: 1 });
});

test("H944 CA1: sin copias las tres exportaciones salen byte a byte iguales que sin fichero de traslados", async () => {
  const vacio = await montar({ campo: [] });
  const sin = await montar();
  for (const e of [vacio, sin]) {
    poner(e, NEW, "pc-1", T1, "aprobado", SHA(2));
    poner(e, NEW, "pc-2", T2, "aprobado", SHA(2));
    poner(e, OLD, "pc-1", T1, "aprobado", SHA(1));
    poner(e, SAME, "pc-1", T1, "rechazado", SHA(3), { nota: NOTA });
    ponerCampo(e, NEW, "pc-1", T1, "no_comprobable", SHA(2));
    ponerCampo(e, OLD, "pc-2", T1, "no_comprobable", SHA(1));
  }
  const sinHora = (t) => t.replace(/"exportado_en":"[^"]*"/, "");
  for (const ruta of ["/api/indicios/exportar", "/api/campo/exportar"]) {
    const a = await vacio.pedir(`${ruta}?municipio=${INE}`, { jwt: jwts.murcialito });
    const b = await sin.pedir(`${ruta}?municipio=${INE}`, { jwt: jwts.murcialito });
    assert.equal(a.status, 200);
    assert.equal(sinHora(await a.text()), sinHora(await b.text()), ruta);
  }
});
