// Flujo de la página de la ficha (historia #394, ADR 0086), con todo inyectado: el documento, la
// función que pide un recurso (`pedir`, que en el navegador envuelve la red), la búsqueda de la
// URL y la librería de mapas. El composition root real es `ficha.js`.
//
// Orden (CA9): parámetros → (solo si valen) paquete e índice → esquema, identificadores y bloques
// → entrada del índice con la misma huella → pintar. Cualquier fallo: mensaje fijo, nada más.

import { CALIFICATIVOS_CANDIDATOS, CONFIG, ENLACES_EXTERNOS_VALIDADOS, CAPAS_TESELAS, FONDO_INICIAL, FONDOS, RUTA_PAQUETES, TEXTOS, TEXTOS_ENLACES_EXTERNOS, TEXTOS_NAVEGACION, MOTIVOS_RAPIDOS } from "./config.js";
import { validarMisDecisiones } from "./cola.js";
import { crearMapaFicha } from "./mapa-ficha.js";
import { guiaDeLaFicha } from "./guia.js";
import { enlaceVolver } from "./municipio.js";
import { crearSeccionCampo } from "./pagina-campo.js";
import { crearControlDecision, rutaMisDecisiones } from "./pagina-decision.js";
import {
  entradaDelIndice,
  modeloFicha,
  notaPropuesta,
  rutaIndice,
  rutaPaquete,
  validarIndice,
  validarPaquete,
  validarParametros,
} from "./paquete.js";
import { crearVistaDecision } from "./vista-decision.js";
import { crearVistaFicha } from "./vista-ficha.js";

// JSON de una ruta propia; `null` si no carga (404, red, JSON roto).
export async function pedirJson(pedir, ruta) {
  try {
    const respuesta = await pedir(ruta);
    if (!respuesta || !respuesta.ok) return null;
    return await respuesta.json();
  } catch {
    return null;
  }
}

export async function arrancarFicha({ documento, pedir, busqueda, L = null, abiertas = true, tema = "claro", campoActivo = CONFIG.campo.activo, guia = guiaDeLaFicha(), ahora }) {
  const raiz = documento.getElementById("ficha");
  const vista = crearVistaFicha(documento, TEXTOS, ENLACES_EXTERNOS_VALIDADOS ? TEXTOS_ENLACES_EXTERNOS : null, { guia, nav: TEXTOS_NAVEGACION });
  const error = () => {
    vista.pintarError(raiz);
    return { estado: "error" };
  };

  const parametros = validarParametros(busqueda);
  if (!parametros.ok) return error();
  const { municipio, candidato } = parametros;

  vista.pintarCargando(raiz);
  const [json, jsonIndice, jsonMis] = await Promise.all([
    pedirJson(pedir, rutaPaquete(RUTA_PAQUETES, municipio, candidato)),
    pedirJson(pedir, rutaIndice(RUTA_PAQUETES, municipio)),
    pedirJson(pedir, rutaMisDecisiones(municipio)),
  ]);
  const paquete = validarPaquete(json, { municipio, candidato });
  if (!paquete.ok) return error();
  const indice = validarIndice(jsonIndice, municipio);
  if (!indice.ok) return error();
  const entrada = entradaDelIndice(indice.indice, candidato, paquete.paquete.candidate_sha256);
  if (entrada === null) return error();

  const modelo = modeloFicha(paquete.paquete, entrada);
  // Tu decisión (#464): la huella enviada es la del paquete abierto, no la del índice de ahora.
  // Calificativo del rechazo (#839, ADR 0156): las casillas siguen a los motivos rápidos y solo
  // valen con «Rechazar».
  const vistaDecision = crearVistaDecision(documento, TEXTOS, undefined, {
    nav: TEXTOS_NAVEGACION,
    // Texto propuesto (#840, ADR 0158): sale del paquete ya descargado; ni una petición más.
    notasPropuestas: notaPropuesta(paquete.paquete),
    motivosRapidos: MOTIVOS_RAPIDOS,
    calificativos: CALIFICATIVOS_CANDIDATOS,
    textosCalificativo: {
      leyenda: TEXTOS_NAVEGACION.calificativo_leyenda_rechazo,
      nota: TEXTOS_NAVEGACION.calificativo_solo_rechazar,
    },
  });
  const decision = crearControlDecision({
    vista: vistaDecision,
    pedir,
    municipio,
    candidato,
    huella: paquete.paquete.candidate_sha256,
    mis: validarMisDecisiones(jsonMis, municipio),
    coleccion: { calificable: "rechazado" },
  });
  // Comprobación de campo (#657): con el interruptor apagado no se pinta ni se pide nada.
  const campo = campoActivo
    ? await crearSeccionCampo({ documento, pedir, municipio, coleccion: "candidatos", id: candidato, huella: paquete.paquete.candidate_sha256, ahora })
    : null;
  let mapa = null;
  const pintada = vista.pintarFicha(raiz, modelo, {
    fondos: FONDOS,
    fondoInicial: FONDO_INICIAL,
    capasTeselas: CAPAS_TESELAS,
    abiertas,
    alCambiarFondo: (id) => mapa?.ponerFondo(id),
    alCambiarCapa: (id, visible) => mapa?.mostrarCapa(id, visible),
    decision: vistaDecision.raiz,
    campo: campo?.raiz ?? null,
    volver: enlaceVolver(busqueda, { municipio, pestana: "candidatos", id: candidato }),
  });
  if (L) {
    mapa = crearMapaFicha(L, pintada.contenedorMapa, modelo.mapa, {
      fondos: FONDOS,
      fondoInicial: FONDO_INICIAL,
      capasTeselas: CAPAS_TESELAS,
      documento,
      textos: TEXTOS,
      tema,
      alFallarTesela: () => pintada.avisarFondo(),
    });
  }
  return { estado: "ficha", modelo, mapa, decision, vistaDecision, campo };
}
