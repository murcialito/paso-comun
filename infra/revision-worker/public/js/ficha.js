// Composition root de la ficha (historias #394 y #464, ADR 0086): el único sitio, con inicio.js,
// que usa la red, `location`, la librería de mapas global y el documento reales. Los recursos son
// del propio despliegue (CSP `connect-src 'self'`); `POST /api/decisiones` lleva el `Origin` que
// pone el navegador.

import { arrancarFicha } from "./pagina-ficha.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });
const escritorio = window.matchMedia("(min-width: 48rem)").matches;
const oscuro = window.matchMedia("(prefers-color-scheme: dark)").matches;

arrancarFicha({
  documento: document,
  pedir,
  busqueda: location.search,
  L: window.L ?? null,
  abiertas: escritorio,
  tema: oscuro ? "oscuro" : "claro",
});
