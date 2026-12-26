// Flujo de «Tu decisión» (historia #464, ADR 0089), con la vista y `pedir` inyectados.
// `pedir(ruta, init)` envuelve la red en el composition root (`ficha.js`).
//
// Nunca se repite la nota ni nada recibido: ante un error sale un texto fijo de `TEXTOS.errores`.
// No se pide ni se pinta ninguna decisión ajena: solo las propias y, si la API las da a quien
// puede desempatar, las dos de la disputa.

import { TEXTOS, TEXTOS_NAVEGACION } from "./config.js";
import { claveDeError, notaConMotivo, prepararDecision, textoDeError } from "./decision.js";

export const RUTA_DECISIONES = "/api/decisiones";
export const rutaMisDecisiones = (municipio) => `/api/mis-decisiones?municipio=${municipio}`;

// Historia #567: la misma pareja para los indicios, con su colección propia de la API (ADR 0107 §5).
export const RUTA_DECISIONES_INDICIOS = "/api/indicios/decisiones";
export const rutaMisDecisionesIndicios = (municipio) => `/api/indicios/mis-decisiones?municipio=${municipio}`;

// Historia #774 (ADR 0135 §4): la tercera pareja, la de los indicios de franja; el id lleva barra y
// puede llevar coma, así que la nota se pide con el id codificado.
export const RUTA_DECISIONES_FRANJAS = "/api/franjas/decisiones";
export const rutaMisDecisionesFranjas = (municipio) => `/api/franjas/mis-decisiones?municipio=${municipio}`;
export const rutaMiNotaFranja = (municipio, id) => `/api/franjas/mi-nota?${new URLSearchParams({ municipio, franja_id: id })}`;

// Historia #760 (CA8, CA9): la nota propia de la última decisión, una por caso.
export const rutaMiNota = (municipio, id) => `/api/mi-nota?${new URLSearchParams({ municipio, candidate_id: id })}`;
export const rutaMiNotaIndicio = (municipio, id) => `/api/indicios/mi-nota?${new URLSearchParams({ municipio, tramo_id: id })}`;

// `{ nota, anterior }` si la respuesta es la de este caso y trae nota; `null` en cualquier otro caso
// (sin nota, sin decisión, esquema o ids que no casan). Nunca se pinta nada que no valide.
export function motivoDe(json, { esquema, municipio, campoId, campoHuella, id, huella }) {
  if (json === null || typeof json !== "object" || Array.isArray(json)) return null;
  if (json.esquema !== esquema || json.municipio !== municipio || json[campoId] !== id) return null;
  if (typeof json.nota !== "string" || json.nota.trim() === "") return null;
  if (typeof json[campoHuella] !== "string") return null;
  return { nota: json.nota, anterior: json[campoHuella] !== huella };
}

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
  const {
    ruta = RUTA_DECISIONES,
    admitidas,
    campoId = "candidate_id",
    campoHuella = "candidate_sha256",
    rutaNota = rutaMiNota,
    esquemaNota = "mi_nota@1",
    calificable = "aprobado",
    motivosRechazo = null,
    textosMotivoRechazo = null,
  } = coleccion;
  const propia = mis?.propias.get(candidato) ?? null;
  const disputa = mis?.disputas?.get(candidato) ?? null;
  const estado = {
    propia,
    cerrado: mis?.cerrados.has(candidato) === true && propia === null && disputa === null,
    disputa,
    enviando: false,
    mensaje: mis === null ? { tipo: "error", texto: TEXTOS.errorDecisiones } : null,
    motivo: null,
  };
  const pintar = () => vista.actualizar(estado);

  async function decidir(decision) {
    if (estado.enviando) return { estado: "enviando" };
    const preparada = prepararDecision({
      decision,
      nota: vista.leerNota(),
      calificativos: vista.leerCalificativos?.() ?? [],
      municipio,
      candidato,
      huella,
      desempate: disputa !== null,
      admitidas,
      campoId,
      campoHuella,
      calificable,
      motivosRechazo,
      motivoRechazo: vista.leerMotivoRechazo?.() ?? null,
    });
    if (!preparada.ok) {
      // `motivoObligatorio` (#1047) es un texto de la lista aprobada: `textosMotivoRechazo.obligatorio`.
      const fijo = preparada.motivo === "motivoObligatorio" ? textosMotivoRechazo?.obligatorio : undefined;
      estado.mensaje = { tipo: "error", texto: fijo ?? TEXTOS[preparada.motivo] ?? TEXTOS_NAVEGACION[preparada.motivo] ?? TEXTOS.errores.general };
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
      const enviados = preparada.peticion.calificativos ?? [];
      estado.propia = { decision, decidido_en: cuerpo.decidido_en, vigente: true, calificativos: enviados };
      estado.motivo = preparada.peticion.nota ? { nota: preparada.peticion.nota, anterior: false } : null;
      estado.mensaje = { tipo: "ok", texto: TEXTOS.decisionRegistrada + TEXTOS.estadosCortos[decision] };
      vista.limpiarNota();
      vista.limpiarCalificativos?.();
      vista.limpiarMotivoRechazo?.();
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
  // Motivos rápidos (#848): solo rellenan la nota; confirmar es el botón de siempre.
  // Texto propuesto (#840, ADR 0158): igual que un motivo; un motivo o un texto propuesto sin tocar
  // se sustituyen, un texto propio se conserva y el nuevo va en otra línea.
  const textosMotivo = Object.keys(vista.botonesMotivo ?? {}).map((id) => vista.textoMotivo(id));
  const textosPropuestos = Object.keys(vista.botonesPropuesta ?? {}).map((id) => vista.textoPropuesto(id));
  const sustituibles = [...textosMotivo, ...textosPropuestos];
  function rellenar(texto, foco) {
    if (estado.enviando) return;
    const nueva = notaConMotivo(vista.leerNota(), texto, sustituibles);
    if (nueva === null) {
      estado.mensaje = { tipo: "error", texto: TEXTOS.notaLarga };
      pintar();
      return;
    }
    estado.mensaje = null;
    vista.ponerNota(nueva, foco);
    pintar();
  }
  for (const [id, boton] of Object.entries(vista.botonesMotivo ?? {})) {
    boton.addEventListener("click", () => rellenar(vista.textoMotivo(id), "rechazado"));
  }
  for (const [id, boton] of Object.entries(vista.botonesPropuesta ?? {})) {
    boton.addEventListener("click", () => rellenar(vista.textoPropuesto(id), id));
  }
  vista.campoNota.addEventListener("input", () => vista.contarNota(vista.leerNota().length));
  pintar();

  // Tu motivo (#760, CA8): solo si hay decisión propia. Un fallo no rompe la ficha: no sale nada.
  async function cargarMotivo() {
    if (propia === null) return null;
    let json = null;
    try {
      const respuesta = await pedir(rutaNota(municipio, candidato));
      json = respuesta?.ok ? await respuesta.json() : null;
    } catch {
      json = null;
    }
    const motivo = motivoDe(json, { esquema: esquemaNota, municipio, campoId, campoHuella, id: candidato, huella });
    // Una decisión registrada mientras tanto manda sobre la leída.
    if (motivo !== null && estado.propia === propia) {
      estado.motivo = motivo;
      pintar();
    }
    return motivo;
  }
  const motivo = cargarMotivo();
  return { decidir, motivo };
}
