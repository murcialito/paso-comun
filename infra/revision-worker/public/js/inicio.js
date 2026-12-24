// Composition root de la portada (historia #760, ADR 0134 §1): el único sitio de esta página que
// usa el documento y la red reales. La lista sale de `/ambito.json` (historia #987), del propio
// despliegue (CSP `connect-src 'self'`).

import { iniciarPortada } from "./pagina-portada.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });

iniciarPortada({ documento: document, pedir });
