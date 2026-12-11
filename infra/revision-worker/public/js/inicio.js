// Composition root de la portada (historia #760, ADR 0134 §1): el único sitio de esta página que
// usa el documento real. No pide nada a la red: la lista sale de la tabla estática de `config.js`.

import { arrancarPortada } from "./pagina-portada.js";

arrancarPortada({ documento: document });
