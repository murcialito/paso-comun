// Escenarios de la exportación para el test de aceptación en Python (historia #463, CA6).
//
// No es un test: lo lanza pytest con `node escenarios-exportacion.mjs '<json>'`, donde el JSON es
// `{"candidatos": {papel: {"id", "sha"}}, "alias": {"a", "b", "t"}}` con los ids y las huellas
// reales de la fixture de Python. Escribe en la salida estándar, por escenario, la `exportacion@1`
// que da el Worker y los documentos guardados en el bucket falso (`decision@2` desde #839). Sin red.
//
// Historia #839 (ADR 0156): con `"con_calificativos": true` en el JSON se añade el escenario
// `rechazo_calificado` (dos rechazos en doble, uno con calificativo y otro sin él). Sin esa clave la
// salida es la de siempre.

import { CABECERAS } from "../src/respuestas.js";
import { escenario, generarClaves, jwtValido, revisorasPara } from "./dobles.mjs";

const { candidatos, alias, con_calificativos: conCalificativos = false } = JSON.parse(process.argv[2]);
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
  esquema: "indice_paquetes@1",
  municipio: INE,
  candidatos: Object.values(candidatos).map((c) => ({ candidate_id: c.id, candidate_sha256: c.sha })),
};

// [papel, alias, decision, calificativos?]
const ESCENARIOS = {
  acuerdo: { doble: true, pasos: [["aprobado", alias.a, "aprobado"], ["aprobado", alias.b, "aprobado"]] },
  rechazo_doble: { doble: true, pasos: [["rechazado", alias.a, "rechazado"], ["rechazado", alias.b, "rechazado"]] },
  disputa: { doble: true, pasos: [["propuesto", alias.a, "aprobado"], ["propuesto", alias.b, "rechazado"]] },
  desempate: {
    doble: true,
    pasos: [["caducado", alias.a, "aprobado"], ["caducado", alias.b, "rechazado"], ["caducado", alias.t, "rechazado"]],
  },
  transicion: { doble: false, pasos: [["sin_revision", alias.a, "aprobado"]] },
};
if (conCalificativos) {
  ESCENARIOS.rechazo_calificado = {
    doble: true,
    pasos: [["rechazado", alias.a, "rechazado", ["desplazado_transitable"]], ["rechazado", alias.b, "rechazado"]],
  };
}

const salida = {};
for (const [nombre, { doble, pasos }] of Object.entries(ESCENARIOS)) {
  const e = await escenario({
    claves,
    revisoras: await revisorasPara(PERSONAS),
    indices: { [INE]: indice },
    env: doble ? { REVISION_DOBLE: "1" } : {},
  });
  for (const [papel, quien, decision, calificativos] of pasos) {
    e.tiempo.avanzar(2000);
    const r = await e.pedir("/api/decisiones", {
      jwt: jwts[quien],
      metodo: "POST",
      cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
      cuerpo: JSON.stringify({
        municipio: INE,
        candidate_id: candidatos[papel].id,
        candidate_sha256: candidatos[papel].sha,
        decision,
        nota: decision === "aprobado" ? undefined : NOTA,
        calificativos,
      }),
    });
    if (r.status !== 201) throw new Error(`${nombre}: ${r.status}`);
  }
  const r = await e.pedir(`/api/exportar?municipio=${INE}`, { jwt: jwts[alias.t] });
  if (r.status !== 200 || r.headers.get("Cache-Control") !== CABECERAS["Cache-Control"]) throw new Error(nombre);
  salida[nombre] = {
    exportacion: JSON.parse(await r.text()),
    documentos: [...e.decisiones.objetos.values()].map((o) => JSON.parse(o.valor)),
  };
}
process.stdout.write(JSON.stringify(salida));
