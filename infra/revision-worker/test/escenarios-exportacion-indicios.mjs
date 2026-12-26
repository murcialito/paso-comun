// Escenarios de la exportación de indicios para los tests de Python (historia #564, CA4).
//
// No es un test: lo lanza pytest con `node escenarios-exportacion-indicios.mjs '<json>'`, donde el
// JSON es `{"tramos": {papel: {"id", "sha"}}, "alias": {"a", "b", "t"}}` con ids de tramo (con o
// sin sufijo `-N`) y huellas reales. Hay un escenario por fila de la tabla del ADR 0089 §5, sin la
// de `dudoso` (los indicios no lo admiten): simple, doble, desempate, una_sola_decision,
// disputa_sin_desempate, huella_caducada, fuera_del_indice e inconsistente. Escribe en la salida
// estándar, por escenario, la `exportacion_indicios@1` que da el Worker y los `decision_indicio@1`
// guardados en el bucket falso. La hermana de importación (historia posterior) reutiliza este
// mismo guion. Sin red.

import { CABECERAS } from "../src/respuestas.js";
import { escenario, generarClaves, jwtValido, revisorasPara } from "./dobles.mjs";

const { tramos, alias } = JSON.parse(process.argv[2]);
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const INE = "28043";
const NOTA = "Se ve.";
const PERSONAS = [
  { correo: "a@ejemplo.test", alias: alias.a, roles: ["revisora"] },
  { correo: "b@ejemplo.test", alias: alias.b, roles: ["revisora"] },
  { correo: "t@ejemplo.test", alias: alias.t, roles: ["revisora", "desempate", "exportar"] },
];

const claves = await generarClaves("clave-1");
const jwts = {};
for (const p of PERSONAS) jwts[p.alias] = await jwtValido(claves, { carga: { email: p.correo } });
const indice = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  nombre_municipio: "Colmenar de Oreja",
  indicios: Object.values(tramos).map((t) => ({ tramo_id: t.id, indicio: "x", tramo_sha256: t.sha, fichero: `${t.id}.json` })),
};

// [papel, alias, decision]; `despues` cambia el índice o el bucket tras las decisiones.
const ESCENARIOS = {
  simple: { doble: false, pasos: [["simple", alias.a, "aprobado"]] },
  doble: { doble: true, pasos: [["doble", alias.a, "aprobado"], ["doble", alias.b, "aprobado"]] },
  desempate: {
    doble: true,
    pasos: [["desempate", alias.a, "aprobado"], ["desempate", alias.b, "rechazado"], ["desempate", alias.t, "rechazado"]],
  },
  una_sola_decision: { doble: true, pasos: [["una_sola_decision", alias.a, "aprobado"]] },
  disputa_sin_desempate: {
    doble: true,
    pasos: [["disputa_sin_desempate", alias.a, "aprobado"], ["disputa_sin_desempate", alias.b, "rechazado"]],
  },
  huella_caducada: { doble: true, pasos: [["huella_caducada", alias.a, "aprobado"]], despues: "caducar" },
  fuera_del_indice: { doble: true, pasos: [["fuera_del_indice", alias.a, "aprobado"]], despues: "quitar" },
  inconsistente: {
    doble: true,
    pasos: [["inconsistente", alias.a, "aprobado"], ["inconsistente", alias.b, "rechazado"]],
    despues: "desempate_sin_nota",
  },
};

const salida = {};
for (const [nombre, { doble, pasos, despues }] of Object.entries(ESCENARIOS)) {
  const e = await escenario({
    // #1047: estos casos rechazan sin motivo; el motivo obligatorio se prueba en motivo-rechazo.test.mjs.
    exigirMotivoRechazo: false,
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indicesIndicios: { [INE]: indice },
    env: doble ? { REVISION_DOBLE: "1" } : {},
  });
  for (const [papel, quien, decision] of pasos) {
    e.tiempo.avanzar(2000);
    const r = await e.pedir("/api/indicios/decisiones", {
      jwt: jwts[quien],
      metodo: "POST",
      cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
      cuerpo: JSON.stringify({
        municipio: INE,
        tramo_id: tramos[papel].id,
        tramo_sha256: tramos[papel].sha,
        decision,
        nota: decision === "aprobado" ? undefined : NOTA,
      }),
    });
    if (r.status !== 201) throw new Error(`${nombre}: ${r.status}`);
  }
  const papel = nombre;
  if (despues === "caducar" || despues === "quitar") {
    const otro = despues === "caducar"
      ? { ...indice, indicios: indice.indicios.map((t) => (t.tramo_id === tramos[papel].id ? { ...t, tramo_sha256: "f".repeat(64) } : t)) }
      : { ...indice, indicios: indice.indicios.filter((t) => t.tramo_id !== tramos[papel].id) };
    const original = e.assets.fetch.bind(e.assets);
    e.assets.fetch = async (rq) =>
      new URL(rq.url).pathname === `/paquetes-indicios/${INE}/indice.json` ? new Response(JSON.stringify(otro)) : original(rq);
  }
  if (despues === "desempate_sin_nota") {
    // La API no deja un desempate sin nota; se escribe a mano en el bucket para el caso corrupto.
    e.tiempo.avanzar(2000);
    const sello = new Date(e.tiempo.ahoraMs()).toISOString().slice(0, 19).replace(/[-:]/g, "") + "Z";
    const documento = {
      esquema: "decision_indicio@1",
      decision_id: "00000000000000ff",
      municipio: INE,
      tramo_id: tramos[papel].id,
      tramo_sha256: tramos[papel].sha,
      decision: "rechazado",
      revisora: alias.t,
      decidido_en: new Date(e.tiempo.ahoraMs()).toISOString().slice(0, 19) + "Z",
    };
    await e.decisiones.put(
      `decisiones-indicios/${INE}/${tramos[papel].id}/${alias.t}/${sello}-00000000000000ff.json`,
      JSON.stringify(documento),
      { onlyIf: { etagDoesNotMatch: "*" }, customMetadata: { decision: "rechazado", sha: tramos[papel].sha, nota: "0" } },
    );
  }
  e.tiempo.avanzar(2000);
  const r = await e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts[alias.t] });
  if (r.status !== 200 || r.headers.get("Cache-Control") !== CABECERAS["Cache-Control"]) throw new Error(nombre);
  salida[nombre] = {
    exportacion: JSON.parse(await r.text()),
    documentos: [...e.decisiones.objetos.values()].map((o) => JSON.parse(o.valor)),
  };
}
process.stdout.write(JSON.stringify(salida));
