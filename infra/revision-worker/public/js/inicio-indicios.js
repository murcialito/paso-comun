// Composition root de la cola única `/indicios` (historia #969): el único sitio de esta página que
// usa la red, `location` y el documento reales. Los recursos son del propio despliegue (CSP
// `connect-src 'self'`).

import { iniciarColaAmbitoIndicios } from "./pagina-cola-indicios.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });

iniciarColaAmbitoIndicios({ documento: document, pedir, busqueda: location.search });
