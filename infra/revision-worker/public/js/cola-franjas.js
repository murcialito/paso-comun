// Cola de revisión de los indicios de franja (historia #774, ADR 0135 §5). Une `indice.json` (en el
// orden del fichero: NUNCA se reordena aquí) con `mis_decisiones_franjas@1` y da el estado de cada
// franja PARA QUIEN MIRA. Puro: sin DOM, sin red. Solo usa las decisiones propias, la lista de
// franjas cerradas y, a quien puede desempatar, las franjas en disputa; nunca el contenido de
// decisiones ajenas.

import { TEXTOS, TEXTOS_FRANJAS } from "./config.js";
import { ESTADOS_INDICIOS, estadoDeIndicio } from "./cola-indicios.js";
import { analizarIdFranja, enlaceFichaFranja, ORIGEN_RETIRADO, porcentajeTexto } from "./paquete-franja.js";

// Los mismos estados que la cola de indicios: dos decisiones, sin «dudoso».
export const ESTADOS_FRANJAS = ESTADOS_INDICIOS;

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const esIdFranja = (x) => analizarIdFranja(x) !== null;
const DECISIONES = ["aprobado", "rechazado"];

// `mis_decisiones_franjas@1` tal como la da la API; `null` si no vale. Devuelve la misma forma que
// la de los indicios (`propias`, `cerrados`, `disputas`), con `franja_id`.
export function validarMisDecisionesFranjas(json, municipio) {
  try {
    if (!esObjeto(json) || json.esquema !== "mis_decisiones_franjas@1" || json.municipio !== municipio) return null;
    if (!Array.isArray(json.decisiones) || !Array.isArray(json.cerrados)) return null;
    const propias = new Map();
    for (const d of json.decisiones) {
      if (!esObjeto(d) || !esIdFranja(d.franja_id) || !DECISIONES.includes(d.decision)) return null;
      if (typeof d.decidido_en !== "string" || typeof d.vigente !== "boolean") return null;
      propias.set(d.franja_id, {
        decision: d.decision,
        decidido_en: d.decidido_en,
        vigente: d.vigente,
        franja_sha256: typeof d.franja_sha256 === "string" ? d.franja_sha256 : null,
        calificativos: [],
      });
    }
    if (!json.cerrados.every(esIdFranja)) return null;
    let disputas = null;
    if (Object.hasOwn(json, "disputas")) {
      if (!Array.isArray(json.disputas)) return null;
      disputas = new Map();
      for (const d of json.disputas) {
        if (!esObjeto(d) || !esIdFranja(d.franja_id) || !Array.isArray(d.decisiones)) return null;
        const decisiones = [];
        for (const e of d.decisiones) {
          if (!esObjeto(e) || typeof e.revisora !== "string" || typeof e.decidido_en !== "string") return null;
          if (!DECISIONES.includes(e.decision)) return null;
          decisiones.push({ revisora: e.revisora, decision: e.decision, decidido_en: e.decidido_en });
        }
        disputas.set(d.franja_id, decisiones);
      }
    }
    return { propias, cerrados: new Set(json.cerrados), disputas };
  } catch {
    return null;
  }
}

// Estado de una franja para quien mira: su última decisión vigente > caducada > en disputa >
// completo > pendiente (la misma precedencia que la cola de indicios).
export const estadoDeFranja = estadoDeIndicio;

// `indice` ya validado; `mis` es lo que devuelve `validarMisDecisionesFranjas` o `null` (la API no
// respondió: los estados no se conocen y se dice, no se inventan).
export function modeloColaFranjas(indice, mis) {
  const conteo = Object.fromEntries(ESTADOS_FRANJAS.map((e) => [e, 0]));
  const filas = indice.franjas.map((c, i) => {
    const estado = mis === null ? null : estadoDeFranja(c.franja_id, mis);
    if (estado !== null) conteo[estado] += 1;
    const retirado = c.origen === ORIGEN_RETIRADO;
    const fila = {
      posicion: i + 1,
      franja: c.franja_id,
      enlace: enlaceFichaFranja(indice.municipio, c.franja_id),
      nombre: c.nombre,
      senal: c.senal,
      senalTexto: TEXTOS_FRANJAS[`senal_${c.senal}`] ?? c.senal,
      confianza: TEXTOS_FRANJAS[`confianza_${c.confianza}`] ?? c.confianza,
      afectada: porcentajeTexto(c.fraccion_afectada),
      estado,
      estadoTexto: estado === null ? TEXTOS.estadoNoDisponible : TEXTOS.estados[estado],
      centro: c.centro ?? null,
    };
    // Solo los trozos retirados (#784) llevan marca de origen y motivo: la fila de una franja es la de #774.
    if (retirado) {
      fila.origen = ORIGEN_RETIRADO;
      fila.origenTexto = TEXTOS_FRANJAS.origen_retirado;
      fila.motivo = c.motivo;
    }
    return fila;
  });
  // «en disputa» solo lo ve quien desempata (la API da `disputas` solo a esa persona).
  const mostrados = mis === null || mis.disputas === null ? ESTADOS_FRANJAS.filter((e) => e !== "en_disputa") : ESTADOS_FRANJAS;
  const ids = new Set(indice.franjas.map((c) => c.franja_id));
  const huerfanas = mis === null ? 0 : [...mis.propias.keys()].filter((id) => !ids.has(id)).length;
  return {
    municipio: indice.municipio,
    hayRetirados: filas.some((f) => f.origen === ORIGEN_RETIRADO),
    huerfanas,
    decisionesDisponibles: mis !== null,
    filas,
    resumen: mostrados.map((estado) => ({ estado, texto: TEXTOS.estados[estado], n: conteo[estado] })),
  };
}
