// Composition root de la cola de los indicios (historia #567, ADR 0107): con ficha-indicio.js, el
// único sitio de este flujo que usa la red y el documento reales.

import { arrancarInicioIndicios } from "./pagina-cola-indicios.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });

arrancarInicioIndicios({ documento: document, pedir });
