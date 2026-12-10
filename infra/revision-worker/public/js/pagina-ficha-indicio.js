// Flujo de la página de la ficha del indicio (historia #567, ADR 0107 §8), con todo inyectado: el
// documento, `pedir`, la búsqueda de la URL y la librería de mapas. El composition root real es
// `ficha-indicio.js`.
//
// Orden: parámetros → (solo si valen) paquete, índice y decisiones propias → esquema, ids, lista
// blanca y huella contra el índice → pintar. Cualquier fallo: mensaje fijo, nada más. Es ciega:
// solo pide `GET /api/indicios/mis-decisiones` (CA3).

import { CONFIG, ENLACES_EXTERNOS_VALIDADOS, FONDO_INICIAL, FONDOS, RUTA_PAQUETES_INDICIOS, TEXTOS, TEXTOS_CRUCES, TEXTOS_ENLACES_EXTERNOS, TEXTOS_INDICIOS } from "./config.js";
import { validarMisDecisionesIndicios } from "./cola-indicios.js";
import { crucesDelIndicio, rutaCruces, validarCruces } from "./cruces.js";
import { DECISIONES_INDICIOS } from "./decision.js";
import { crearMapaFicha } from "./mapa-ficha.js";
import { crearSeccionCampo } from "./pagina-campo.js";
import { crearControlDecision, RUTA_DECISIONES_INDICIOS, rutaMisDecisionesIndicios } from "./pagina-decision.js";
import { pedirJson } from "./pagina-ficha.js";
import {
  entradaDelIndiceIndicios,
  modeloFichaIndicio,
  rutaIndiceIndicios,
  rutaPaqueteIndicio,
  validarIndiceIndicios,
  validarPaqueteIndicio,
  validarParametrosIndicio,
} from "./paquete-indicio.js";
import { crearVistaCruces } from "./vista-cruces.js";
import { crearVistaDecision } from "./vista-decision.js";
import { crearVistaFichaIndicio } from "./vista-ficha-indicio.js";

export const COLECCION_INDICIOS = Object.freeze({
  ruta: RUTA_DECISIONES_INDICIOS,
  admitidas: DECISIONES_INDICIOS,
  campoId: "tramo_id",
  campoHuella: "tramo_sha256",
});

export async function arrancarFichaIndicio({ documento, pedir, busqueda, L = null, abiertas = true, tema = "claro", campoActivo = CONFIG.campo.activo, crucesActivo = CONFIG.cruces.activo, ahora }) {
  const raiz = documento.getElementById("ficha");
  const vista = crearVistaFichaIndicio(documento, TEXTOS, TEXTOS_INDICIOS, ENLACES_EXTERNOS_VALIDADOS ? TEXTOS_ENLACES_EXTERNOS : null);
  const error = () => {
    vista.pintarError(raiz);
    return { estado: "error" };
  };

  const parametros = validarParametrosIndicio(busqueda);
  if (!parametros.ok) return error();
  const { municipio, tramo } = parametros;

  vista.pintarCargando(raiz);
  // Cruces con infraestructura (#747): con el interruptor apagado no se pide el fichero.
  const [json, jsonIndice, jsonMis, jsonCruces] = await Promise.all([
    pedirJson(pedir, rutaPaqueteIndicio(RUTA_PAQUETES_INDICIOS, municipio, tramo)),
    pedirJson(pedir, rutaIndiceIndicios(RUTA_PAQUETES_INDICIOS, municipio)),
    pedirJson(pedir, rutaMisDecisionesIndicios(municipio)),
    crucesActivo ? pedirJson(pedir, rutaCruces(RUTA_PAQUETES_INDICIOS, municipio)) : null,
  ]);
  const paquete = validarPaqueteIndicio(json, { municipio, tramo });
  if (!paquete.ok) return error();
  const indice = validarIndiceIndicios(jsonIndice, municipio);
  if (!indice.ok) return error();
  const entrada = entradaDelIndiceIndicios(indice.indice, tramo, paquete.paquete.tramo_sha256);
  if (entrada === null) return error();

  const modelo = modeloFichaIndicio(paquete.paquete, entrada);
  // Tu decisión: la huella enviada es la del paquete abierto, no la del índice de ahora.
  const vistaDecision = crearVistaDecision(documento, TEXTOS, DECISIONES_INDICIOS);
  const decision = crearControlDecision({
    vista: vistaDecision,
    pedir,
    municipio,
    candidato: tramo,
    huella: paquete.paquete.tramo_sha256,
    mis: validarMisDecisionesIndicios(jsonMis, municipio),
    coleccion: COLECCION_INDICIOS,
  });
  // Comprobación de campo (#657): con el interruptor apagado no se pinta ni se pide nada.
  const campo = campoActivo
    ? await crearSeccionCampo({ documento, pedir, municipio, coleccion: "indicios", id: tramo, huella: paquete.paquete.tramo_sha256, ahora })
    : null;
  // Sin fichero (404) no hay sección; un fichero que no vale deja el error fijo y el resto igual.
  let cruces = null;
  if (crucesActivo && jsonCruces !== null) {
    const vistaCruces = crearVistaCruces(documento, TEXTOS_CRUCES, ENLACES_EXTERNOS_VALIDADOS ? TEXTOS_ENLACES_EXTERNOS : null);
    const valido = validarCruces(jsonCruces, municipio);
    if (!valido.ok) {
      cruces = vistaCruces.seccionError();
    } else {
      const propios = crucesDelIndicio(valido.doc, paquete.paquete.indicio);
      if (propios.length > 0) cruces = vistaCruces.seccionFicha(propios);
    }
  }
  let mapa = null;
  const pintada = vista.pintarFicha(raiz, modelo, {
    fondos: FONDOS,
    fondoInicial: FONDO_INICIAL,
    abiertas,
    alCambiarFondo: (id) => mapa?.ponerFondo(id),
    alCambiarCapa: (id, visible) => mapa?.mostrarCapa(id, visible),
    decision: vistaDecision.raiz,
    campo: campo?.raiz ?? null,
    cruces,
  });
  if (L) {
    mapa = crearMapaFicha(L, pintada.contenedorMapa, modelo.mapa, {
      fondos: FONDOS,
      fondoInicial: FONDO_INICIAL,
      documento,
      textos: TEXTOS,
      tema,
      alFallarTesela: () => pintada.avisarFondo(),
    });
  }
  return { estado: "ficha", modelo, mapa, decision, vistaDecision, campo };
}
