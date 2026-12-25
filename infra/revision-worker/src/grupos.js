// Grupos de dos tramos del backoffice (historia #1025, hija B de #1018; ADR de #1018).
//
// `grupos.json` (`grupos_tramos_backoffice@1`) lo deja el armado junto a `indice.json`: pares de
// tramos de la misma vía en los que el corto queda casi entero dentro del largo. Aquí solo se
// validan (lista blanca exacta, ids en el índice desplegado) y se calcula el conflicto entre las
// decisiones de los dos tramos. Sin E/S. Un documento que no vale se ignora entero (como los
// traslados del ADR 0164 §4): el Worker responde como si no hubiera grupos.

import { INDICIOS } from "./colecciones.js";
import { decisivas } from "./decisiones.js";

export const ESQUEMA_GRUPOS = "grupos_tramos_backoffice@1";
export const MAX_GRUPOS = 200_000;
const METODO = "tramo_contenido@1";
const UMBRALES = Object.freeze({ fraccion_minima: 0.9, tolerancia_m: 10, longitud_minima_m: 50, proporcion_minima: 0.5 });
const CLAVES_RAIZ = Object.freeze(["esquema", "grupos", "metodo", "municipio", "tramos_ambiguos", "umbrales"]);
const CLAVES_GRUPO = Object.freeze(["corto", "fraccion", "largo", "longitud_corto_m", "longitud_largo_m"]);

const claves = (o) => Object.keys(o).sort();
const mismas = (o, lista) => {
  const k = claves(o);
  return k.length === lista.length && k.every((c, i) => c === lista[i]);
};
const objeto = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const entero = (v) => Number.isInteger(v) && v >= 0;

// `doc`: el JSON ya leído; `ine`: el municipio pedido; `huellas`: Map<tramo_id, sha> del índice
// desplegado. Devuelve Map<tramo_id, {otro, rol}> (rol `largo` o `corto`, en el orden del documento)
// o `null` si algo no vale: claves de más o de menos, tipos, otro municipio, un id que no está en el
// índice, un tramo agrupado consigo mismo o en dos grupos.
export function validarGrupos(doc, ine, huellas) {
  if (!objeto(doc) || !mismas(doc, CLAVES_RAIZ)) return null;
  if (doc.esquema !== ESQUEMA_GRUPOS || doc.municipio !== ine || doc.metodo !== METODO) return null;
  if (!entero(doc.tramos_ambiguos)) return null;
  const u = doc.umbrales;
  if (!objeto(u) || !mismas(u, claves(UMBRALES))) return null;
  if (!Object.entries(UMBRALES).every(([k, v]) => u[k] === v)) return null;
  if (!Array.isArray(doc.grupos) || doc.grupos.length === 0) return null;
  const mapa = new Map();
  for (const g of doc.grupos) {
    if (!objeto(g) || !mismas(g, CLAVES_GRUPO)) return null;
    if (typeof g.largo !== "string" || typeof g.corto !== "string") return null;
    if (!INDICIOS.idRe.test(g.largo) || !INDICIOS.idRe.test(g.corto) || g.largo === g.corto) return null;
    if (typeof g.fraccion !== "number" || !(g.fraccion >= UMBRALES.fraccion_minima && g.fraccion <= 1)) return null;
    if (!entero(g.longitud_largo_m) || !entero(g.longitud_corto_m)) return null;
    if (!huellas.has(g.largo) || !huellas.has(g.corto)) return null;
    if (mapa.has(g.largo) || mapa.has(g.corto)) return null;
    mapa.set(g.largo, { otro: g.corto, rol: "largo" });
    mapa.set(g.corto, { otro: g.largo, rol: "corto" });
  }
  return mapa;
}

// Grupos en conflicto para quien desempata (CA5 de #1025). `personasDe(id)` da el Map<persona,
// entrada> efectivo del tramo (directas y copias trasladadas); `huellas`, el índice. Hay conflicto
// si los dos tramos tienen alguna decisión decisiva vigente (con la huella del índice) y entre las
// de los dos hay `aprobado` y `rechazado`. Devuelve [{tramos: [largo, corto], decisiones: [...]}] en
// el orden del documento; cada decisión lleva solo tramo, alias, decisión y fecha.
export function conflictosDeGrupo(grupos, huellas, personasDe) {
  const salida = [];
  for (const [largo, { otro: corto, rol }] of grupos) {
    if (rol !== "largo") continue;
    const porTramo = [largo, corto].map((id) => decisivas(personasDe(id)).filter((e) => e.sha === huellas.get(id)));
    if (porTramo.some((lista) => lista.length === 0)) continue;
    const todas = porTramo.flat();
    if (!(todas.some((e) => e.decision === "aprobado") && todas.some((e) => e.decision === "rechazado"))) continue;
    salida.push({
      tramos: [largo, corto],
      decisiones: [largo, corto].flatMap((id, i) =>
        porTramo[i].map((e) => ({ tramo_id: id, revisora: e.alias, decision: e.decision, decidido_en: e.decidido_en })),
      ),
    });
  }
  return salida;
}
