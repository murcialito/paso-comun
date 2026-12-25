// Flujo de la página de la ficha del indicio (historia #567, ADR 0107 §8), con todo inyectado: el
// documento, `pedir`, la búsqueda de la URL y la librería de mapas. El composition root real es
// `ficha-indicio.js`.
//
// Orden: parámetros → (solo si valen) paquete, índice y decisiones propias → esquema, ids, lista
// blanca y huella contra el índice → pintar. Cualquier fallo: mensaje fijo, nada más. Es ciega:
// solo pide `GET /api/indicios/mis-decisiones` (CA3).

import { CONFIG, ENLACES_EXTERNOS_VALIDADOS, CAPAS_TESELAS, FONDO_INICIAL, FONDOS, RUTA_PAQUETES_INDICIOS, TEXTOS, TEXTOS_CRUCE_CAUCE, TEXTOS_CRUCES, TEXTOS_CRUCES_ORIGEN, TEXTOS_ENLACES_EXTERNOS, TEXTOS_INDICIOS, TEXTOS_NAVEGACION, CALIFICATIVOS_INDICIOS, MOTIVOS_RAPIDOS, MOTIVOS_RECHAZO_INDICIOS, TEXTOS_MOTIVO_RECHAZO } from "./config.js";
import { validarMisDecisionesIndicios } from "./cola-indicios.js";
import { cargarCauces } from "./cauces.js";
import { crucesDelIndicio, rutaCruces, validarCruces } from "./cruces.js";
import { DECISIONES_INDICIOS } from "./decision.js";
import { crearMapaFicha } from "./mapa-ficha.js";
import { guiaDeLaFicha } from "./guia.js";
import { enlaceVolver } from "./municipio.js";
import { crearSeccionCampo } from "./pagina-campo.js";
import { crearControlDecision, RUTA_DECISIONES_INDICIOS, rutaMiNotaIndicio, rutaMisDecisionesIndicios } from "./pagina-decision.js";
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
import { crearVistaCauces } from "./vista-cauces.js";
import { crearVistaCruces } from "./vista-cruces.js";
import { crearVistaDecision } from "./vista-decision.js";
import { crearVistaFichaIndicio } from "./vista-ficha-indicio.js";
import { crearGuia } from "./vista-guia.js";

export const COLECCION_INDICIOS = Object.freeze({
  ruta: RUTA_DECISIONES_INDICIOS,
  admitidas: DECISIONES_INDICIOS,
  campoId: "tramo_id",
  campoHuella: "tramo_sha256",
  rutaNota: rutaMiNotaIndicio,
  esquemaNota: "mi_nota_indicio@1",
});

export async function arrancarFichaIndicio({ documento, pedir, busqueda, L = null, abiertas = true, tema = "claro", campoActivo = CONFIG.campo.activo, crucesActivo = CONFIG.cruces.activo, redIgnActivo = CONFIG.cruces.redIgn.activo, caucesActivo = CONFIG.cauces.activo, motivoRechazoActivo = CONFIG.motivoRechazo.activo, guia = guiaDeLaFicha(), ahora }) {
  const raiz = documento.getElementById("ficha");
  const vista = crearVistaFichaIndicio(documento, TEXTOS, TEXTOS_INDICIOS, ENLACES_EXTERNOS_VALIDADOS ? TEXTOS_ENLACES_EXTERNOS : null, { guia, nav: TEXTOS_NAVEGACION });
  const error = () => {
    vista.pintarError(raiz);
    return { estado: "error" };
  };

  const parametros = validarParametrosIndicio(busqueda);
  if (!parametros.ok) return error();
  const { municipio, tramo } = parametros;

  vista.pintarCargando(raiz);
  // Cruces con infraestructura (#747): con el interruptor apagado no se pide el fichero.
  const [json, jsonIndice, jsonMis, jsonCruces, cauces] = await Promise.all([
    pedirJson(pedir, rutaPaqueteIndicio(RUTA_PAQUETES_INDICIOS, municipio, tramo)),
    pedirJson(pedir, rutaIndiceIndicios(RUTA_PAQUETES_INDICIOS, municipio)),
    pedirJson(pedir, rutaMisDecisionesIndicios(municipio)),
    crucesActivo ? pedirJson(pedir, rutaCruces(RUTA_PAQUETES_INDICIOS, municipio)) : null,
    // Cruces de cauce (#1010): con el interruptor apagado no se pide el fichero.
    caucesActivo ? cargarCauces(pedir, RUTA_PAQUETES_INDICIOS, municipio) : null,
  ]);
  const paquete = validarPaqueteIndicio(json, { municipio, tramo });
  if (!paquete.ok) return error();
  const indice = validarIndiceIndicios(jsonIndice, municipio);
  if (!indice.ok) return error();
  const entrada = entradaDelIndiceIndicios(indice.indice, tramo, paquete.paquete.tramo_sha256);
  if (entrada === null) return error();

  // Imágenes de revisión (#760): van con el glosario, tras el mismo interruptor y la misma marca.
  const modelo = modeloFichaIndicio(paquete.paquete, entrada, { imagenesRevision: guia !== null });
  // Tu decisión: la huella enviada es la del paquete abierto, no la del índice de ahora.
  // El calificativo (#760, CA20) solo en la ficha de un indicio, con su «?» si la guía está activa.
  const vistaDecision = crearVistaDecision(documento, TEXTOS, DECISIONES_INDICIOS, {
    nav: TEXTOS_NAVEGACION,
    motivosRapidos: MOTIVOS_RAPIDOS,
    calificativos: CALIFICATIVOS_INDICIOS,
    ayuda: crearGuia(documento, guia).ayuda,
    // Motivo del rechazo (#1047): con el interruptor apagado no se pinta el grupo ni se envía nada.
    ...(motivoRechazoActivo ? { motivosRechazo: MOTIVOS_RECHAZO_INDICIOS, textosMotivo: TEXTOS_MOTIVO_RECHAZO } : {}),
  });
  const decision = crearControlDecision({
    vista: vistaDecision,
    pedir,
    municipio,
    candidato: tramo,
    huella: paquete.paquete.tramo_sha256,
    mis: validarMisDecisionesIndicios(jsonMis, municipio),
    coleccion: motivoRechazoActivo
      ? { ...COLECCION_INDICIOS, motivosRechazo: MOTIVOS_RECHAZO_INDICIOS, textosMotivoRechazo: TEXTOS_MOTIVO_RECHAZO }
      : COLECCION_INDICIOS,
  });
  // Comprobación de campo (#657): con el interruptor apagado no se pinta ni se pide nada.
  const campo = campoActivo
    ? await crearSeccionCampo({ documento, pedir, municipio, coleccion: "indicios", id: tramo, huella: paquete.paquete.tramo_sha256, ahora })
    : null;
  // Sin fichero (404) no hay sección; un fichero que no vale deja el error fijo y el resto igual.
  let cruces = null;
  if (crucesActivo && jsonCruces !== null) {
    const vistaCruces = crearVistaCruces(documento, TEXTOS_CRUCES, ENLACES_EXTERNOS_VALIDADOS ? TEXTOS_ENLACES_EXTERNOS : null, redIgnActivo ? TEXTOS_CRUCES_ORIGEN : null);
    const valido = validarCruces(jsonCruces, municipio);
    if (!valido.ok) {
      cruces = vistaCruces.seccionError();
    } else {
      const propios = crucesDelIndicio(valido.doc, paquete.paquete.indicio, { redIgn: redIgnActivo });
      if (propios.length > 0) cruces = vistaCruces.seccionFicha(propios);
    }
  }
  // Sección «Cruce de cauce» (#1010): sin fichero, o con uno que no vale, la ficha no pinta nada.
  const datosCauce = cauces?.estado === "ok" ? cauces.cauces.get(tramo) : undefined;
  const cruceCauce = datosCauce ? crearVistaCauces(documento, TEXTOS_CRUCE_CAUCE).seccionFicha(datosCauce) : null;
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
    cruces,
    cruceCauce,
    volver: enlaceVolver(busqueda, { municipio, pestana: "indicios", id: tramo }),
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
