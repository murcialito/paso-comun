// Flujo de la página de la ficha de la franja (historia #774, ADR 0135 §5), con todo inyectado: el
// documento, `pedir`, la búsqueda de la URL y la librería de mapas. El composition root real es
// `ficha-franja.js`.
//
// Orden: parámetros → (solo si valen) paquete, índice y decisiones propias → esquema, ids, lista
// blanca y huella contra el índice → pintar. Cualquier fallo: mensaje fijo, nada más. Es ciega:
// solo pide `GET /api/franjas/mis-decisiones`. El id lleva «,» a veces: va codificado en la URL de
// la página y en la ruta del paquete.

import { validarMisDecisionesFranjas } from "./cola-franjas.js";
import { DECISIONES_INDICIOS } from "./decision.js";
import { ENLACES_EXTERNOS_VALIDADOS, FONDO_INICIAL, FONDOS, RUTA_PAQUETES_FRANJAS, TEXTOS, TEXTOS_ENLACES_EXTERNOS, TEXTOS_FRANJAS, TEXTOS_NAVEGACION } from "./config.js";
import { crearMapaFicha } from "./mapa-ficha.js";
import { crearControlDecision, RUTA_DECISIONES_FRANJAS, rutaMiNotaFranja, rutaMisDecisionesFranjas } from "./pagina-decision.js";
import { pedirJson } from "./pagina-ficha.js";
import {
  enlaceColaFranjas,
  entradaDelIndiceFranjas,
  modeloFichaFranja,
  rutaIndiceFranjas,
  rutaPaqueteFranja,
  validarIndiceFranjas,
  validarPaqueteFranja,
  validarParametrosFranja,
} from "./paquete-franja.js";
import { crearVistaDecision } from "./vista-decision.js";
import { crearVistaFichaFranja } from "./vista-ficha-franja.js";

export const COLECCION_FRANJAS = Object.freeze({
  ruta: RUTA_DECISIONES_FRANJAS,
  admitidas: DECISIONES_INDICIOS,
  campoId: "franja_id",
  campoHuella: "franja_sha256",
  rutaNota: rutaMiNotaFranja,
  esquemaNota: "mi_nota_franja@1",
});

export async function arrancarFichaFranja({ documento, pedir, busqueda, L = null, abiertas = true, tema = "claro" }) {
  const raiz = documento.getElementById("ficha");
  const vista = crearVistaFichaFranja(documento, TEXTOS, TEXTOS_FRANJAS, ENLACES_EXTERNOS_VALIDADOS ? TEXTOS_ENLACES_EXTERNOS : null);
  const error = () => {
    vista.pintarError(raiz);
    return { estado: "error" };
  };

  const parametros = validarParametrosFranja(busqueda);
  if (!parametros.ok) return error();
  const { municipio, id } = parametros;

  vista.pintarCargando(raiz);
  const [json, jsonIndice, jsonMis] = await Promise.all([
    pedirJson(pedir, rutaPaqueteFranja(RUTA_PAQUETES_FRANJAS, municipio, id)),
    pedirJson(pedir, rutaIndiceFranjas(RUTA_PAQUETES_FRANJAS, municipio)),
    pedirJson(pedir, rutaMisDecisionesFranjas(municipio)),
  ]);
  const paquete = validarPaqueteFranja(json, { municipio, id });
  if (!paquete.ok) return error();
  const indice = validarIndiceFranjas(jsonIndice, municipio);
  if (!indice.ok) return error();
  const entrada = entradaDelIndiceFranjas(indice.indice, id, paquete.paquete.franja_sha256);
  if (entrada === null) return error();

  const modelo = modeloFichaFranja(paquete.paquete, entrada);
  // Tu decisión: la huella enviada es la del paquete abierto, no la del índice de ahora.
  const vistaDecision = crearVistaDecision(documento, TEXTOS, DECISIONES_INDICIOS, { nav: TEXTOS_NAVEGACION });
  const decision = crearControlDecision({
    vista: vistaDecision,
    pedir,
    municipio,
    candidato: id,
    huella: paquete.paquete.franja_sha256,
    mis: validarMisDecisionesFranjas(jsonMis, municipio),
    coleccion: COLECCION_FRANJAS,
  });
  let mapa = null;
  const pintada = vista.pintarFicha(raiz, modelo, {
    fondos: FONDOS,
    fondoInicial: FONDO_INICIAL,
    abiertas,
    alCambiarFondo: (fondo) => mapa?.ponerFondo(fondo),
    decision: vistaDecision.raiz,
    volver: enlaceColaFranjas(municipio),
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
  return { estado: "ficha", modelo, mapa, decision, vistaDecision };
}
