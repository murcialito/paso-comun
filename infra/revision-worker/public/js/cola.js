// Cola de revisión (historia #464, ADR 0086 y ADR 0089): une `indice.json` (orden ya calculado
// con `review_queue_key`, nunca se reordena aquí) con `mis_decisiones@1` y da el estado de cada
// candidato PARA QUIEN MIRA. Puro: sin DOM, sin red. Solo usa las decisiones propias, la lista de
// candidatos cerrados y, a quien puede desempatar, los candidatos en disputa; nunca el contenido de
// decisiones ajenas.

import { TEXTOS } from "./config.js";
import { confianzaTexto, enlaceFicha, metrosTexto } from "./paquete.js";

export const ESTADOS = Object.freeze([
  "pendiente",
  "dudoso",
  "aprobado",
  "rechazado",
  "caducada",
  "completo",
  "en_disputa",
]);

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const CANDIDATO_RE = /^[0-9a-f]{16}$/;

// `mis_decisiones@1` tal como la da la API (`decisiones` es una lista); `null` si no vale.
export function validarMisDecisiones(json, municipio) {
  try {
    if (!esObjeto(json) || json.esquema !== "mis_decisiones@1" || json.municipio !== municipio) return null;
    if (!Array.isArray(json.decisiones) || !Array.isArray(json.cerrados)) return null;
    const propias = new Map();
    for (const d of json.decisiones) {
      if (!esObjeto(d) || typeof d.candidate_id !== "string" || !CANDIDATO_RE.test(d.candidate_id)) return null;
      if (!["aprobado", "rechazado", "dudoso"].includes(d.decision)) return null;
      if (typeof d.decidido_en !== "string" || typeof d.vigente !== "boolean") return null;
      propias.set(d.candidate_id, {
        decision: d.decision,
        decidido_en: d.decidido_en,
        vigente: d.vigente,
        candidate_sha256: typeof d.candidate_sha256 === "string" ? d.candidate_sha256 : null,
      });
    }
    if (!json.cerrados.every((c) => typeof c === "string" && CANDIDATO_RE.test(c))) return null;
    // `disputas` solo llega a quien puede desempatar.
    let disputas = null;
    if (Object.hasOwn(json, "disputas")) {
      if (!Array.isArray(json.disputas)) return null;
      disputas = new Map();
      for (const d of json.disputas) {
        if (!esObjeto(d) || typeof d.candidate_id !== "string" || !CANDIDATO_RE.test(d.candidate_id)) return null;
        if (!Array.isArray(d.decisiones)) return null;
        const decisiones = [];
        for (const e of d.decisiones) {
          if (!esObjeto(e) || typeof e.revisora !== "string" || typeof e.decidido_en !== "string") return null;
          if (!["aprobado", "rechazado"].includes(e.decision)) return null;
          decisiones.push({ revisora: e.revisora, decision: e.decision, decidido_en: e.decidido_en });
        }
        disputas.set(d.candidate_id, decisiones);
      }
    }
    return { propias, cerrados: new Set(json.cerrados), disputas };
  } catch {
    return null;
  }
}

// Estado de un candidato para quien mira (diseño de #396 §3):
// su última decisión vigente > caducada > en disputa > completo > pendiente.
export function estadoDe(candidato, mis) {
  const propia = mis.propias.get(candidato);
  if (propia !== undefined) return propia.vigente ? propia.decision : "caducada";
  if (mis.disputas?.has(candidato)) return "en_disputa";
  if (mis.cerrados.has(candidato)) return "completo";
  return "pendiente";
}

// `indice` ya validado; `mis` es lo que devuelve `validarMisDecisiones` o `null` (la API no
// respondió: los estados no se conocen y se dice, no se inventan).
export function modeloCola(indice, mis) {
  const conteo = Object.fromEntries(ESTADOS.map((e) => [e, 0]));
  const filas = indice.candidatos.map((c, i) => {
    const estado = mis === null ? null : estadoDe(c.candidate_id, mis);
    if (estado !== null) conteo[estado] += 1;
    return {
      posicion: i + 1,
      candidato: c.candidate_id,
      enlace: enlaceFicha(indice.municipio, c.candidate_id),
      prioridad: c.puntuacion === null ? TEXTOS.sinPrioridad + (c.sin_prioridad ?? "") : String(c.puntuacion),
      confianza: confianzaTexto(c.confianza),
      longitud: metrosTexto(c.longitud_m),
      condiciones: c.condiciones.join(", "),
      estado,
      estadoTexto: estado === null ? TEXTOS.estadoNoDisponible : TEXTOS.estados[estado],
      centro: c.centro ?? null,
    };
  });
  const mostrados = mis?.disputas === null || mis === null ? ESTADOS.filter((e) => e !== "en_disputa") : ESTADOS;
  const ids = new Set(indice.candidatos.map((c) => c.candidate_id));
  const huerfanas = mis === null ? 0 : [...mis.propias.keys()].filter((id) => !ids.has(id)).length;
  return {
    municipio: indice.municipio,
    huerfanas,
    decisionesDisponibles: mis !== null,
    filas,
    resumen: mostrados.map((estado) => ({ estado, texto: TEXTOS.estados[estado], n: conteo[estado] })),
  };
}
