// Flujo de «Comprobación de campo» (historia #657, ADR 0123 §5), con la vista y `pedir` inyectados.
// `pedir(ruta, init)` envuelve la red en el composition root (`ficha.js`, `ficha-indicio.js`).
//
// Nunca se repite la nota ni nada recibido: ante un error sale un texto fijo de `TEXTOS_CAMPO`. No
// se pide ni se pinta ningún registro ajeno: solo el último propio de este elemento, con su
// resultado y su mes (nunca la nota ni las fotos guardadas).

import { TEXTOS_CAMPO } from "./config.js";
import {
  claveDeElemento,
  claveDeErrorCampo,
  fechaDeHoy,
  prepararComprobacion,
  RUTA_CAMPO,
  rutaMisRegistrosCampo,
  validarMisRegistrosCampo,
} from "./campo.js";
import { crearVistaCampo } from "./vista-campo.js";

async function jsonDe(respuesta) {
  try {
    return await respuesta.json();
  } catch {
    return null;
  }
}

// JSON de una ruta propia; `null` si no carga (404, red, JSON roto).
async function leerJson(pedir, ruta) {
  try {
    const respuesta = await pedir(ruta);
    return respuesta && respuesta.ok ? await jsonDe(respuesta) : null;
  } catch {
    return null;
  }
}

// Pide lo propio (`mis-registros`) y arma la sección. Devuelve `{raiz, control}`.
// `ahora` da la fecha del navegador (por defecto, hoy).
export async function crearSeccionCampo({ documento, pedir, municipio, coleccion, id, huella, ahora = () => new Date() }) {
  const mis = validarMisRegistrosCampo(await leerJson(pedir, rutaMisRegistrosCampo(municipio)), municipio);
  const vista = crearVistaCampo(documento, TEXTOS_CAMPO, { hoy: fechaDeHoy(ahora()) });
  const estado = {
    propia: mis?.get(claveDeElemento(coleccion, id)) ?? null,
    lecturaFallida: mis === null,
    enviando: false,
    mensaje: null,
  };
  const pintar = () => vista.actualizar(estado);

  async function guardar() {
    if (estado.enviando) return { estado: "enviando" };
    const dia = vista.leerFecha();
    // Desfase del navegador en ese día a las 12:00 (el horario de verano cuenta).
    const [a, m, d] = dia.split("-").map(Number);
    const minutosAlEste = -new Date(a, m - 1, d, 12, 0, 0).getTimezoneOffset();
    const preparada = prepararComprobacion({
      resultado: vista.leerResultado(),
      fecha: dia,
      nota: vista.leerNota(),
      fotos: vista.leerFotos(),
      municipio,
      coleccion,
      id,
      huella,
      minutosAlEste,
    });
    if (!preparada.ok) {
      estado.mensaje = { tipo: "error", texto: TEXTOS_CAMPO[preparada.motivo] };
      pintar();
      return { estado: "no_enviada", motivo: preparada.motivo };
    }
    estado.enviando = true;
    estado.mensaje = { tipo: "info", texto: TEXTOS_CAMPO.guardando };
    pintar();
    let respuesta = null;
    try {
      respuesta = await pedir(RUTA_CAMPO, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(preparada.peticion),
      });
    } catch {
      respuesta = null;
    }
    estado.enviando = false;
    if (!respuesta) {
      estado.mensaje = { tipo: "error", texto: TEXTOS_CAMPO.error_red };
      pintar();
      return { estado: "error", clave: "error_red" };
    }
    const cuerpo = await jsonDe(respuesta);
    if (respuesta.status === 201 && cuerpo !== null && typeof cuerpo.registro_id === "string") {
      const { resultado, comprobado_en: comprobado } = preparada.peticion;
      estado.propia = { resultado, mes: comprobado.slice(0, 7), vigente: true };
      estado.lecturaFallida = false;
      estado.mensaje = { tipo: "ok", texto: `${TEXTOS_CAMPO.registrada}${TEXTOS_CAMPO[`resultado_${resultado}`]}` };
      vista.limpiar();
      pintar();
      return { estado: "registrada", resultado };
    }
    const clave = claveDeErrorCampo(respuesta.status, typeof cuerpo?.error === "string" ? cuerpo.error : null);
    estado.mensaje = { tipo: "error", texto: TEXTOS_CAMPO[clave] };
    pintar();
    return { estado: "error", clave };
  }

  vista.boton.addEventListener("click", () => guardar());
  vista.campoNota.addEventListener("input", () => vista.contarNota(vista.leerNota().length));
  pintar();
  return { raiz: vista.raiz, vista, control: { guardar } };
}
