// Flujo de la cola `/franjas?municipio=<ine>` (historia #774, ADR 0135 §5), con el documento y
// `pedir` inyectados. El composition root real es `inicio-franjas.js`. Pide el índice desplegado
// (orden de la cola) y `GET /api/franjas/mis-decisiones` (solo las decisiones propias y, si puede
// desempatar, las disputas). Sin índice desplegado sale «sin paquetes desplegados» y no se piden
// las decisiones (la API respondería 404).

import { arrancarConAmbito, municipiosDe } from "./ambito.js";
import { modeloColaFranjas, validarMisDecisionesFranjas } from "./cola-franjas.js";
import { RUTA_PAQUETES_FRANJAS, TEXTOS, TEXTOS_FRANJAS } from "./config.js";
import { urlMunicipio } from "./municipio.js";
import { rutaMisDecisionesFranjas } from "./pagina-decision.js";
import { pedirJson } from "./pagina-ficha.js";
import { rutaIndiceFranjas, validarIndiceFranjas, validarMunicipioFranjas } from "./paquete-franja.js";
import { almacenNavegador } from "./filtro-pendientes.js";
import { crearVistaColaFranjas } from "./vista-cola-franjas.js";

// Índice y decisiones propias de un municipio (también lo usa la página del municipio para saber si
// hay cola). `modelo` es `null` si no hay índice válido.
export async function cargarColaFranjasMunicipio(pedir, municipio) {
  const indice = validarIndiceFranjas(await pedirJson(pedir, rutaIndiceFranjas(RUTA_PAQUETES_FRANJAS, municipio)), municipio);
  if (!indice.ok) return { municipio, modelo: null };
  const mis = validarMisDecisionesFranjas(await pedirJson(pedir, rutaMisDecisionesFranjas(municipio)), municipio);
  return { municipio, modelo: modeloColaFranjas(indice.indice, mis) };
}

export async function arrancarColaFranjas({ documento, pedir, busqueda, municipios, almacen = almacenNavegador() }) {
  const raiz = documento.getElementById("lista");
  const vista = crearVistaColaFranjas(documento, TEXTOS, TEXTOS_FRANJAS, almacen);
  let parametros;
  try {
    parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  } catch {
    parametros = new URLSearchParams();
  }
  const dados = parametros.getAll("municipio");
  const ficha = dados.length === 1 && validarMunicipioFranjas(dados[0]) ? municipios.find((m) => m.ine === dados[0]) : undefined;
  if (ficha === undefined) {
    vista.pintarDesconocido(raiz);
    return { estado: "desconocido" };
  }
  vista.pintarCargando(raiz);
  const { modelo } = await cargarColaFranjasMunicipio(pedir, ficha.ine);
  vista.pintarCola(raiz, ficha, modelo, urlMunicipio({ ine: ficha.ine }));
  return { estado: "cola", municipio: ficha.ine, modelo };
}

// Con el ámbito del despliegue (historia #987): los municipios salen de `/ambito.json`, que se pide
// antes que nada.
export function iniciarColaFranjas({ documento, pedir, busqueda, almacen }) {
  return arrancarConAmbito({
    documento,
    pedir,
    idRaiz: "lista",
    arrancar: (ambito) => arrancarColaFranjas({ documento, pedir, busqueda, municipios: municipiosDe(ambito), almacen }),
  });
}
