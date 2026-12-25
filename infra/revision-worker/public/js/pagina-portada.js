// Flujo de la portada `/` (historia #760, ADR 0134 §1), con el documento inyectado. La lista sale
// de `/ambito.json` (historia #987, ADR 0168), lo único que pide. El composition root es `inicio.js`.

import { arrancarConAmbito, municipiosDe } from "./ambito.js";
import { TEXTOS, TEXTOS_NAVEGACION } from "./config.js";
import { crearVistaPortada } from "./vista-portada.js";

export function arrancarPortada({ documento, municipios }) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaPortada(documento, TEXTOS, TEXTOS_NAVEGACION);
  return vista.pintarPortada(raiz, municipios);
}

export function iniciarPortada({ documento, pedir }) {
  return arrancarConAmbito({
    documento,
    pedir,
    idRaiz: "lista",
    arrancar: (ambito) => arrancarPortada({ documento, municipios: municipiosDe(ambito) }),
  });
}
