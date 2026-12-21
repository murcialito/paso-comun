// Flujo de la cola `/` (historia #464, ADR 0086 y 0089), con el documento y `pedir` inyectados.
// El composition root real es `inicio.js`. Por municipio: el índice desplegado (orden de la cola)
// y `GET /api/mis-decisiones` (solo las decisiones propias y, si puede desempatar, las disputas).

import { modeloCola, validarMisDecisiones } from "./cola.js";
import { MUNICIPIOS, RUTA_PAQUETES, TEXTOS } from "./config.js";
import { rutaMisDecisiones } from "./pagina-decision.js";
import { pedirJson } from "./pagina-ficha.js";
import { rutaIndice, validarIndice } from "./paquete.js";
import { almacenNavegador } from "./filtro-pendientes.js";
import { crearVistaCola } from "./vista-cola.js";

// Índice y decisiones propias de un municipio (también lo usa la página del municipio, #760).
export async function cargarColaMunicipio(pedir, municipio) {
  const [jsonIndice, jsonMis] = await Promise.all([
    pedirJson(pedir, rutaIndice(RUTA_PAQUETES, municipio)),
    pedirJson(pedir, rutaMisDecisiones(municipio)),
  ]);
  const indice = validarIndice(jsonIndice, municipio);
  const mis = validarMisDecisiones(jsonMis, municipio);
  return { municipio, modelo: indice.ok ? modeloCola(indice.indice, mis) : null };
}

export async function arrancarInicio({ documento, pedir, municipios = MUNICIPIOS, almacen = almacenNavegador() }) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaCola(documento, TEXTOS, almacen);
  vista.pintarCargando(raiz);
  const resultados = await Promise.all(municipios.map((municipio) => cargarColaMunicipio(pedir, municipio)));
  vista.pintarCola(raiz, resultados);
  return resultados;
}
