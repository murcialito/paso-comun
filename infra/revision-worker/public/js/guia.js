// Glosario de la ficha (historia #760, CA14, ADR 0134 §4). Puro: sin DOM, sin red. Da a las vistas
// el glosario, los rótulos de la interfaz y qué rótulo pintado lleva qué «?». Con el interruptor
// `GUIA_VALIDADA` apagado devuelve `null` y las vistas no pintan ninguna ayuda.

import { GLOSARIO, GUIA_VALIDADA, TEXTOS, TEXTOS_INDICIOS, TEXTOS_NAVEGACION } from "./config.js";

// Rótulo pintado (tal cual sale en la ficha) → clave de `GLOSARIO`.
export function rotulosDelGlosario() {
  return new Map([
    [TEXTOS.metodo, "metodo"],
    ["método", "metodo"],
    [TEXTOS.huella, "huella"],
    [TEXTOS.version, "version"],
    [TEXTOS.apoya, "apoya"],
    [TEXTOS.contraparte, "contraparte"],
    [TEXTOS.conjunto, "conjunto"],
    [TEXTOS.pesos, "pesos"],
    [TEXTOS.condiciones, "condiciones"],
    [TEXTOS.puntuacion, "puntuacion"],
    [TEXTOS.confianza, "confianza"],
    [TEXTOS.franja.confianza, "confianza"],
    [TEXTOS.criterio, "criterio"],
    [TEXTOS_INDICIOS.col_tipo, "tipo"],
    [TEXTOS_INDICIOS.muy_corto, "muy_corto"],
  ]);
}

export function guiaDeLaFicha({ activa = GUIA_VALIDADA } = {}) {
  if (!activa) return null;
  return { glosario: GLOSARIO, textos: TEXTOS_NAVEGACION, rotulos: rotulosDelGlosario() };
}
