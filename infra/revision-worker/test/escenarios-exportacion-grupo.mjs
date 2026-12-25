// Escenario de la exportación de una decisión de grupo para los tests de Python (historia #1025,
// CA4). No es un test: lo lanza pytest con `node escenarios-exportacion-grupo.mjs '<json>'`, donde
// el JSON es `{"tramos": [{"id","sha"}, {"id","sha"}], "alias": "<revisora>", "tiebreaker": "murcialito"}`.
// Una revisora decide el grupo con `POST /api/indicios/decisiones-grupo` y quien exporta pide
// `/api/indicios/exportar`. Escribe `{exportacion, documentos}` en la salida estándar. Sin red.

import { escenario, generarClaves, jwtValido, revisorasPara } from "./dobles.mjs";

const { tramos, alias, exportadora } = JSON.parse(process.argv[2]);
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const INE = "28043";
const PERSONAS = [
  { correo: "a@ejemplo.test", alias, roles: ["revisora"] },
  { correo: "t@ejemplo.test", alias: exportadora, roles: ["revisora", "desempate", "exportar"] },
];
const claves = await generarClaves("clave-1");
const jwts = {};
for (const p of PERSONAS) jwts[p.alias] = await jwtValido(claves, { carga: { email: p.correo } });
const indice = {
  esquema: "indice_paquetes_indicios@1",
  municipio: INE,
  nombre_municipio: "Colmenar de Oreja",
  indicios: tramos.map((t) => ({ tramo_id: t.id, indicio: "x", tramo_sha256: t.sha, fichero: `${t.id}.json` })),
};
const grupos = {
  esquema: "grupos_tramos_backoffice@1",
  municipio: INE,
  metodo: "tramo_contenido@1",
  umbrales: { fraccion_minima: 0.9, tolerancia_m: 10, longitud_minima_m: 50, proporcion_minima: 0.5 },
  tramos_ambiguos: 0,
  grupos: [{ largo: tramos[0].id, corto: tramos[1].id, fraccion: 0.97, longitud_largo_m: 376, longitud_corto_m: 260 }],
};
const e = await escenario({
  claves,
  revisoras: await revisorasPara(PERSONAS),
  indicesIndicios: { [INE]: indice },
  gruposIndicios: { [INE]: grupos },
  env: { REVISION_DOBLE: "0" },
});
e.tiempo.avanzar(2000);
const d = await e.pedir("/api/indicios/decisiones-grupo", {
  jwt: jwts[alias],
  metodo: "POST",
  cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
  cuerpo: JSON.stringify({
    municipio: INE,
    decision: "rechazado",
    nota: "Se ve.",
    tramos: tramos.map((t) => ({ tramo_id: t.id, tramo_sha256: t.sha })),
  }),
});
if (d.status !== 201) throw new Error(`decisiones-grupo: ${d.status}`);
e.tiempo.avanzar(2000);
const r = await e.pedir(`/api/indicios/exportar?municipio=${INE}`, { jwt: jwts[exportadora] });
if (r.status !== 200) throw new Error(`exportar: ${r.status}`);
process.stdout.write(
  JSON.stringify({
    exportacion: JSON.parse(await r.text()),
    documentos: [...e.decisiones.objetos.values()].map((o) => JSON.parse(o.valor)),
  }),
);
