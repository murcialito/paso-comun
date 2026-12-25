// Flujo de la cola `/` (historia #464, ADR 0086 y 0089), con el documento y `pedir` inyectados.
// El composition root real es `inicio.js`. Por municipio: el índice desplegado (orden de la cola)
// y `GET /api/mis-decisiones` (solo las decisiones propias y, si puede desempatar, las disputas).

import { modeloCola, rechazosSinCalificativo, validarMisDecisiones } from "./cola.js";
import { arrancarConAmbito, municipiosCon } from "./ambito.js";
import { RUTA_PAQUETES, TEXTOS, TEXTOS_NAVEGACION } from "./config.js";
import { rutaMisDecisiones } from "./pagina-decision.js";
import { pedirJson } from "./pagina-ficha.js";
import { rutaIndice, validarIndice } from "./paquete.js";
import { almacenNavegador } from "./filtro-pendientes.js";
import { buscarRechazosProvisionales } from "./rechazos-provisionales.js";
import { crearVistaCola } from "./vista-cola.js";

// Índice y decisiones propias de un municipio (también lo usa la página del municipio, #760).
export async function cargarColaMunicipio(pedir, municipio) {
  const [jsonIndice, jsonMis] = await Promise.all([
    pedirJson(pedir, rutaIndice(RUTA_PAQUETES, municipio)),
    pedirJson(pedir, rutaMisDecisiones(municipio)),
  ]);
  const indice = validarIndice(jsonIndice, municipio);
  const mis = validarMisDecisiones(jsonMis, municipio);
  if (!indice.ok) return { municipio, modelo: null, buscarProvisionales: null };
  // #839 (ADR 0156 §7): solo los rechazos propios sin calificativo de tramos del índice.
  const enIndice = new Set(indice.indice.candidatos.map((c) => c.candidate_id));
  const ids = rechazosSinCalificativo(mis).filter((id) => enIndice.has(id));
  let busqueda = null;
  const buscarProvisionales = () => {
    busqueda ??= buscarRechazosProvisionales({ pedir, municipio, ids });
    return busqueda;
  };
  return { municipio, modelo: modeloCola(indice.indice, mis), buscarProvisionales };
}

export async function arrancarInicio({ documento, pedir, municipios, almacen = almacenNavegador() }) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaCola(documento, TEXTOS, almacen, TEXTOS_NAVEGACION);
  vista.pintarCargando(raiz);
  const resultados = await Promise.all(municipios.map((municipio) => cargarColaMunicipio(pedir, municipio)));
  vista.pintarCola(raiz, resultados);
  return resultados;
}

// Con el ámbito del despliegue (historia #987): los municipios con paquetes de candidatos salen de
// `/ambito.json`, que se pide antes que nada.
export function iniciarCola({ documento, pedir, almacen }) {
  return arrancarConAmbito({
    documento,
    pedir,
    idRaiz: "lista",
    arrancar: (ambito) => arrancarInicio({ documento, pedir, municipios: municipiosCon(ambito, "candidatos"), almacen }),
  });
}
