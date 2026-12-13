// Composition root de la ficha de la franja (historia #774, ADR 0135 §5): con inicio-franjas.js, el
// único sitio de este flujo que usa la red, `location`, la librería de mapas global y el documento
// reales. Los recursos son del propio despliegue (CSP `connect-src 'self'`);
// `POST /api/franjas/decisiones` lleva el `Origin` que pone el navegador.

import { arrancarFichaFranja } from "./pagina-ficha-franja.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });
const escritorio = window.matchMedia("(min-width: 48rem)").matches;
const oscuro = window.matchMedia("(prefers-color-scheme: dark)").matches;

arrancarFichaFranja({
  documento: document,
  pedir,
  busqueda: location.search,
  L: window.L ?? null,
  abiertas: escritorio,
  tema: oscuro ? "oscuro" : "claro",
});
