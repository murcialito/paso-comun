// Composition root de la cola de revisión (historias #394 y #464, ADR 0086): con ficha.js, el
// único sitio que usa la red y el documento reales.

import { arrancarInicio } from "./pagina-cola.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });

arrancarInicio({ documento: document, pedir });
