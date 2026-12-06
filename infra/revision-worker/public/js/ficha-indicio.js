// Composition root de la ficha del indicio (historia #567, ADR 0107): con inicio-indicios.js, el
// único sitio de este flujo que usa la red, `location`, la librería de mapas global y el documento
// reales. Los recursos son del propio despliegue (CSP `connect-src 'self'`);
// `POST /api/indicios/decisiones` lleva el `Origin` que pone el navegador.

import { arrancarFichaIndicio } from "./pagina-ficha-indicio.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });
const escritorio = window.matchMedia("(min-width: 48rem)").matches;
const oscuro = window.matchMedia("(prefers-color-scheme: dark)").matches;

arrancarFichaIndicio({
  documento: document,
  pedir,
  busqueda: location.search,
  L: window.L ?? null,
  abiertas: escritorio,
  tema: oscuro ? "oscuro" : "claro",
});
