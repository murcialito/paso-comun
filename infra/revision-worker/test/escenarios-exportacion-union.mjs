// Escenario de exportación de un tramo unido por fuente de contraste para los tests de Python
// (historia #759, CA11).
//
// No es un test: lo lanza pytest con `node escenarios-exportacion-union.mjs '<json>'`, donde el
// JSON es `{"ine", "unido": {"id", "sha"}, "origenes": [{"id", "sha"}], "decisiones": [[id, sha,
// decision, alias]]}`. Arma el backoffice con el índice de antes de unir (un tramo por origen, con
// su huella de origen), registra las decisiones por la API, vuelve a armarlo con el índice unido
// (la entrada del tramo unido con su huella actual y `origenes`) y escribe en la salida estándar la
// `exportacion_indicios@1` que da el Worker. En transición (una decisión basta). Sin red.
//
// Con `"restos": [{"id", "sha", "origenes": [{"id", "sha"}]}]` (historia #930, ADR 0163), el índice
// unido lleva además la entrada de cada resto de unión con sus `origenes` (él mismo y el origen
// absorbido del que sale, que también es origen del tramo unido).

import { escenario, generarClaves, jwtValido, revisorasPara } from "./dobles.mjs";

const { ine, unido, origenes, decisiones, restos = [] } = JSON.parse(process.argv[2]);
const ORIGEN = "https://paso-comun-revision.ejemplo.workers.dev";
const NOTA = "Se ve.";
const alias = [...new Set(decisiones.map((d) => d[3]))];
const personas = [
  ...alias.map((a, i) => ({ correo: `r${i}@ejemplo.test`, alias: a, roles: ["revisora"] })),
  { correo: "exporta@ejemplo.test", alias: "pc-99", roles: ["exportar"] },
];
const claves = await generarClaves("clave-1");
const jwts = {};
for (const p of personas) jwts[p.alias] = await jwtValido(claves, { carga: { email: p.correo } });
const entrada = (id, sha) => ({ tramo_id: id, indicio: "x", tramo_sha256: sha, fichero: `${id}.json` });
const antes = {
  esquema: "indice_paquetes_indicios@1",
  municipio: ine,
  nombre_municipio: "Municipio",
  indicios: origenes.map((o) => entrada(o.id, o.sha)),
};
const despues = {
  ...antes,
  indicios: [
    { ...entrada(unido.id, unido.sha), origenes: origenes.map((o) => ({ tramo_id: o.id, tramo_sha256: o.sha })) },
    ...restos.map((r) => ({
      ...entrada(r.id, r.sha),
      origenes: r.origenes.map((o) => ({ tramo_id: o.id, tramo_sha256: o.sha })),
    })),
  ],
};
const e = await escenario({ exigirMotivoRechazo: false, claves, revisoras: await revisorasPara(personas), indicesIndicios: { [ine]: antes } });
for (const [id, sha, decision, quien] of decisiones) {
  e.tiempo.avanzar(2000);
  const r = await e.pedir("/api/indicios/decisiones", {
    jwt: jwts[quien],
    metodo: "POST",
    cabeceras: { "Content-Type": "application/json", Origin: ORIGEN },
    cuerpo: JSON.stringify({ municipio: ine, tramo_id: id, tramo_sha256: sha, decision, nota: decision === "rechazado" ? NOTA : undefined }),
  });
  if (r.status !== 201) throw new Error(`decisión: ${r.status}`);
}
const original = e.assets.fetch.bind(e.assets);
e.assets.fetch = async (rq) =>
  new URL(rq.url).pathname === `/paquetes-indicios/${ine}/indice.json` ? new Response(JSON.stringify(despues)) : original(rq);
e.tiempo.avanzar(2000);
const r = await e.pedir(`/api/indicios/exportar?municipio=${ine}`, { jwt: jwts["pc-99"] });
if (r.status !== 200) throw new Error(`exportar: ${r.status}`);
process.stdout.write(await r.text());
