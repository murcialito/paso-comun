// Composition root de la página de un municipio (historia #760, ADR 0134 §4): el único sitio de
// esta página que usa la red, el documento, la URL, el historial y la librería de mapas reales.

import { arrancarMunicipio } from "./pagina-municipio.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });

arrancarMunicipio({ documento: document, pedir, busqueda: location.search, historial: history, L: window.L ?? null });
