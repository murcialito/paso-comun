// Composition root de la lista provisional (historia #394, ADR 0086): con ficha.js, el único sitio
// que usa la red y el documento reales.

import { arrancarInicio } from "./pagina-inicio.js";

const pedir = (ruta) => fetch(ruta, { credentials: "same-origin", headers: { Accept: "application/json" } });

arrancarInicio({ documento: document, pedir });
