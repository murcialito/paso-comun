// Flujo de «Tu decisión» (historia #464, ADR 0089), con la vista y `pedir` inyectados.
// `pedir(ruta, init)` envuelve la red en el composition root (`ficha.js`).
//
// Nunca se repite la nota ni nada recibido: ante un error sale un texto fijo de `TEXTOS.errores`.
// No se pide ni se pinta ninguna decisión ajena: solo las propias y, si la API las da a quien
// puede desempatar, las dos de la disputa.

import { TEXTOS } from "./config.js";
import { claveDeError, prepararDecision, textoDeError } from "./decision.js";

export const RUTA_DECISIONES = "/api/decisiones";
export const rutaMisDecisiones = (municipio) => `/api/mis-decisiones?municipio=${municipio}`;

// Historia #567: la misma pareja para los indicios, con su colección propia de la API (ADR 0107 §5).
export const RUTA_DECISIONES_INDICIOS = "/api/indicios/decisiones";
export const rutaMisDecisionesIndicios = (municipio) => `/api/indicios/mis-decisiones?municipio=${municipio}`;

async function jsonDe(respuesta) {
  try {
    return await respuesta.json();
  } catch {
    return null;
  }
}

// `mis`: lo que devuelve `validarMisDecisiones` o `null` (no se pudo leer).
//
// `coleccion` (historia #567) elige la ruta de la API, los campos del cuerpo y las decisiones
// admitidas; por defecto, la de los candidatos, sin cambios.
export function crearControlDecision({ vista, pedir, municipio, candidato, huella, mis, coleccion = {} }) {
  const { ruta = RUTA_DECISIONES, admitidas, campoId, campoHuella } = coleccion;
  const propia = mis?.propias.get(candidato) ?? null;
  const disputa = mis?.disputas?.get(candidato) ?? null;
  const estado = {
    propia,
    cerrado: mis?.cerrados.has(candidato) === true && propia === null && disputa === null,
    disputa,
    enviando: false,
    mensaje: mis === null ? { tipo: "error", texto: TEXTOS.errorDecisiones } : null,
  };
  const pintar = () => vista.actualizar(estado);

  async function decidir(decision) {
    if (estado.enviando) return { estado: "enviando" };
    const preparada = prepararDecision({
      decision,
      nota: vista.leerNota(),
      municipio,
      candidato,
      huella,
      desempate: disputa !== null,
      admitidas,
      campoId,
      campoHuella,
    });
    if (!preparada.ok) {
      estado.mensaje = { tipo: "error", texto: TEXTOS[preparada.motivo] ?? TEXTOS.errores.general };
      pintar();
      return { estado: "no_enviada", motivo: preparada.motivo };
    }
    estado.enviando = true;
    estado.mensaje = { tipo: "info", texto: TEXTOS.enviando };
    pintar();
    let respuesta = null;
    try {
      respuesta = await pedir(ruta, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(preparada.peticion),
      });
    } catch {
      respuesta = null;
    }
    estado.enviando = false;
    if (!respuesta) {
      estado.mensaje = { tipo: "error", texto: textoDeError("red") };
      pintar();
      return { estado: "error", clave: "red" };
    }
    const cuerpo = await jsonDe(respuesta);
    if (respuesta.status === 201 && cuerpo !== null && typeof cuerpo.decidido_en === "string") {
      estado.propia = { decision, decidido_en: cuerpo.decidido_en, vigente: true };
      estado.mensaje = { tipo: "ok", texto: TEXTOS.decisionRegistrada + TEXTOS.estadosCortos[decision] };
      vista.limpiarNota();
      pintar();
      return { estado: "registrada", decision, decidido_en: cuerpo.decidido_en };
    }
    const clave = claveDeError(respuesta.status, typeof cuerpo?.error === "string" ? cuerpo.error : null);
    estado.mensaje = { tipo: "error", texto: textoDeError(clave) };
    pintar();
    return { estado: "error", clave };
  }

  for (const [id, boton] of Object.entries(vista.botones)) {
    boton.addEventListener("click", () => decidir(id));
  }
  vista.campoNota.addEventListener("input", () => vista.contarNota(vista.leerNota().length));
  pintar();
  return { decidir };
}
