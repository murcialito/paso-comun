// Flujo de la portada `/` (historia #760, ADR 0134 §1), con el documento inyectado. No pide nada a
// la red: la lista sale de la tabla estática `MUNICIPIOS_AMBITO`. El composition root es
// `inicio.js`.

import { MUNICIPIOS_AMBITO, TEXTOS, TEXTOS_NAVEGACION } from "./config.js";
import { crearVistaPortada } from "./vista-portada.js";

export function arrancarPortada({ documento, municipios = MUNICIPIOS_AMBITO }) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaPortada(documento, TEXTOS, TEXTOS_NAVEGACION);
  return vista.pintarPortada(raiz, municipios);
}
