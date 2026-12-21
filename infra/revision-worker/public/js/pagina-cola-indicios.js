// Flujo de la cola `/indicios` (historia #567, ADR 0107 §5), con el documento y `pedir` inyectados.
// El composition root real es `inicio-indicios.js`. Por municipio: el índice desplegado (orden de
// la cola) y `GET /api/indicios/mis-decisiones` (solo las decisiones propias y, si puede
// desempatar, las disputas). Un municipio sin índice desplegado sale «sin paquetes desplegados» sin
// romper los demás.

import { modeloColaIndicios, validarMisDecisionesIndicios } from "./cola-indicios.js";
import { CONFIG, MUNICIPIOS_INDICIOS, RUTA_PAQUETES_INDICIOS, TEXTOS, TEXTOS_CRUCES, TEXTOS_INDICIOS } from "./config.js";
import { rutaMisDecisionesIndicios } from "./pagina-decision.js";
import { pedirJson } from "./pagina-ficha.js";
import { rutaIndiceIndicios, validarIndiceIndicios } from "./paquete-indicio.js";
import { almacenNavegador } from "./filtro-pendientes.js";
import { crearVistaColaIndicios } from "./vista-cola-indicios.js";

// Índice y decisiones propias de un municipio (también lo usa la página del municipio, #760).
export async function cargarColaIndiciosMunicipio(pedir, municipio) {
  const jsonIndice = await pedirJson(pedir, rutaIndiceIndicios(RUTA_PAQUETES_INDICIOS, municipio));
  const indice = validarIndiceIndicios(jsonIndice, municipio);
  // Sin índice válido no se piden las decisiones de ese municipio (la API responde 404).
  if (!indice.ok) return { municipio, modelo: null };
  const mis = validarMisDecisionesIndicios(await pedirJson(pedir, rutaMisDecisionesIndicios(municipio)), municipio);
  return { municipio, modelo: modeloColaIndicios(indice.indice, mis) };
}

export async function arrancarInicioIndicios({ documento, pedir, municipios = MUNICIPIOS_INDICIOS, crucesActivo = CONFIG.cruces.activo, almacen = almacenNavegador() }) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaColaIndicios(documento, TEXTOS, TEXTOS_INDICIOS, crucesActivo ? TEXTOS_CRUCES : null, null, almacen);
  vista.pintarCargando(raiz);
  const resultados = await Promise.all(municipios.map((municipio) => cargarColaIndiciosMunicipio(pedir, municipio)));
  vista.pintarCola(raiz, resultados);
  return resultados;
}
