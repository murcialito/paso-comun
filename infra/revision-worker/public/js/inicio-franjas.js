// Composition root de la cola `/franjas` (historia #774, ADR 0135 §5): el único sitio de esta
// página que usa la red, `location` y el documento reales. Los recursos son del propio despliegue
// (CSP `connect-src 'self'`).

import { iniciarColaFranjas } from "./pagina-cola-franjas.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });

iniciarColaFranjas({ documento: document, pedir, busqueda: location.search });
