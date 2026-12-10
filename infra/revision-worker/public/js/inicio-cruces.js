// Composition root de la página de cruces (historia #747, hija de #737): el único sitio de este
// flujo que usa la red y el documento reales.

import { arrancarPaginaCruces } from "./pagina-cruces.js";

const pedir = (ruta, init = {}) =>
  fetch(ruta, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init.headers ?? {}) },
  });

arrancarPaginaCruces({ documento: document, pedir, busqueda: location.search });
