// Simula la cola del backoffice para una colección y un municipio (historia #944, CA7): arma el
// Worker con el índice y el fichero de traslados reales, vuelca en un R2 falso las decisiones que se
// le pasan y devuelve `mis-decisiones` de cada persona. Uso: `node test/simular-cola.mjs <entrada.json>`
// con `{coleccion, ine, indice, traslados|null, entradas: [{id, alias, decidido_en, decision, sha}]}`.
// Sin red. No es un test: lo lanza el de integración de `tests/acceptance/test_historia_944.py`.

import { readFileSync } from "node:fs";

import { CORREO, escenario, generarClaves, jwtValido, prohibirRed, revisorasPara } from "./dobles.mjs";

const entrada = JSON.parse(readFileSync(process.argv[2], "utf-8"));
const { coleccion, ine, indice, traslados, entradas } = entrada;
const indicios = coleccion === "indicios";
prohibirRed();

const alias = [...new Set([...entradas.map((e) => e.alias), ...(traslados?.decisiones ?? []).map((d) => d.revisora)])].sort();
const personas = alias.map((a, i) => ({ correo: `persona${i}@ejemplo.test`, alias: a, roles: ["revisora"] }));
if (!personas.some((p) => p.alias.toLowerCase() === "murcialito")) {
  personas.push({ correo: CORREO, alias: "murcialito", roles: ["revisora", "desempate", "exportar"] });
}
const claves = await generarClaves("clave-1");
const e = await escenario({
  claves,
  revisoras: await revisorasPara(personas),
  indices: indicios ? {} : { [ine]: indice },
  indicesIndicios: indicios ? { [ine]: indice } : {},
  traslados: traslados === null ? {} : { [`${coleccion}/${ine}`]: traslados },
  env: { REVISION_DOBLE: "1" },
});

const prefijo = indicios ? "decisiones-indicios" : "decisiones";
const doc = indicios ? "decision_indicio@1" : "decision_candidato@1";
let n = 0;
for (const x of entradas) {
  n += 1;
  const hash = n.toString(16).padStart(16, "0");
  const compacto = x.decidido_en.replace(/[-:]/g, "");
  const clave = `${prefijo}/${ine}/${x.id}/${x.alias}/${compacto}-${hash}.json`;
  e.decisiones.objetos.set(clave, {
    valor: JSON.stringify({ esquema: doc, decision_id: hash, municipio: ine, decision: x.decision, revisora: x.alias, decidido_en: x.decidido_en }),
    customMetadata: { decision: x.decision, sha: x.sha, nota: "0" },
  });
}

const ruta = indicios ? "/api/indicios/mis-decisiones" : "/api/mis-decisiones";
const salida = {};
for (const a of alias) {
  const idx = personas.findIndex((p) => p.alias === a);
  const jwt = await jwtValido(claves, { carga: { email: personas[idx].correo } });
  const r = await e.pedir(`${ruta}?municipio=${ine}`, { jwt });
  if (r.status !== 200) throw new Error(`mis-decisiones ${r.status}`);
  const cuerpo = JSON.parse(await r.text());
  salida[a] = cuerpo.decisiones.map((d) => ({ id: d[indicios ? "tramo_id" : "candidate_id"], vigente: d.vigente }));
}
process.stdout.write(JSON.stringify(salida));
