// Escenario de la exportación de comprobaciones de campo para los tests de Python (historia #658, CA7).
//
// No es un test: lo lanza pytest con `node escenarios-exportacion-campo.mjs '<json>'`, donde el
// JSON es `{"indicios": [{"id", "indicio", "sha"}], "candidatos": [{"id", "sha"}],
// "alias": {"a", "b", "t"}}` con ids y huellas reales (las de la fixture publicada y las del
// fichero interno de candidatos). Registra, por la API de #656, comprobaciones de dos revisoras (con
// nota y fotos, que no deben llegar a la exportación) y escribe en la salida estándar la
// `exportacion_campo@1` que da el Worker y los `registro_campo@1` guardados en el bucket falso.
// Sin red.

import { CABECERAS } from "../src/respuestas.js";
import { escenario, generarClaves, jwtValido, revisorasPara } from "./dobles.mjs";

const { indicios, candidatos, alias } = JSON.parse(process.argv[2]);
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const INE = "28043";
const NOTA = "Portillo cerrado con alambre, se ve el camino al otro lado.";
const PERSONAS = [
  { correo: "a@ejemplo.test", alias: alias.a, roles: ["revisora"] },
  { correo: "b@ejemplo.test", alias: alias.b, roles: ["revisora"] },
  { correo: "t@ejemplo.test", alias: alias.t, roles: ["revisora", "desempate", "exportar"] },
];

const claves = await generarClaves("clave-1");
const jwts = {};
for (const p of PERSONAS) jwts[p.alias] = await jwtValido(claves, { carga: { email: p.correo } });
const e = await escenario({
  claves,
  revisoras: await revisorasPara(PERSONAS),
  indicesIndicios: {
    [INE]: {
      esquema: "indice_paquetes_indicios@1",
      municipio: INE,
      nombre_municipio: "Colmenar de Oreja",
      indicios: indicios.map((t) => ({ tramo_id: t.id, indicio: t.indicio, tramo_sha256: t.sha, fichero: `${t.id}.json` })),
    },
  },
  indices: {
    [INE]: {
      esquema: "indice_paquetes@1",
      municipio: INE,
      candidatos: candidatos.map((c) => ({ candidate_id: c.id, candidate_sha256: c.sha })),
    },
  },
});

const registrar = async (quien, coleccion, elemento, resultado, comprobadoEn, extra = {}) => {
  e.tiempo.avanzar(2000);
  const r = await e.pedir("/api/campo/registros", {
    jwt: jwts[quien],
    metodo: "POST",
    cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
    cuerpo: JSON.stringify({
      municipio: INE,
      coleccion,
      id: elemento.id,
      huella: elemento.sha,
      resultado,
      comprobado_en: comprobadoEn,
      ...extra,
    }),
  });
  if (r.status !== 201) throw new Error(`registro ${coleccion}: ${r.status}`);
};

await registrar(alias.a, "indicios", indicios[0], "comprobado_en_campo", "2027-01-14T12:00:00+01:00", {
  nota: NOTA,
  fotos: ["valla-1.jpg", "valla-2.png"],
});
await registrar(alias.a, "candidatos", candidatos[0], "no_comprobable", "2027-01-15T09:30:00Z");
await registrar(alias.b, "indicios", indicios[0], "comprobado_en_campo", "2026-12-20T10:00:00Z");
await registrar(alias.b, "indicios", indicios[1], "no_comprobable", "2026-12-21T10:00:00Z", { nota: NOTA });

e.tiempo.avanzar(2000);
const r = await e.pedir(`/api/campo/exportar?municipio=${INE}`, { jwt: jwts[alias.t] });
if (r.status !== 200 || r.headers.get("Cache-Control") !== CABECERAS["Cache-Control"]) throw new Error("exportar");
process.stdout.write(
  JSON.stringify({
    exportacion: JSON.parse(await r.text()),
    documentos: [...e.decisiones.objetos.values()].map((o) => JSON.parse(o.valor)),
  }),
);
