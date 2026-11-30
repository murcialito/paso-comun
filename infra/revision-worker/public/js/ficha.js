// Composition root de la ficha (historia #394, ADR 0086): el único sitio, con inicio.js, que usa
// la red, `location`, la librería de mapas global y el documento reales. Los recursos son del
// propio despliegue (CSP `connect-src 'self'`).

import { arrancarFicha } from "./pagina-ficha.js";

const pedir = (ruta) => fetch(ruta, { credentials: "same-origin", headers: { Accept: "application/json" } });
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
