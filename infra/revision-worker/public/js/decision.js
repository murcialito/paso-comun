// Decisión de la ficha (historia #464, ADR 0089). Puro: sin DOM ni red.
//
// Valida antes de enviar lo que no exige conocer las reglas de contenido de la nota (obligatoria
// para rechazar y desempatar, tope de 500, sin enviar vacía). La comprobación de contenido
// (referencias de parcela, palabras vetadas) es solo del Worker: aquí no se copia su lista.

import { TEXTOS } from "./config.js";

export const MAX_NOTA = 500;
export const DECISIONES = Object.freeze(["aprobado", "rechazado", "dudoso"]);
// Historia #567: los indicios solo se aprueban o se rechazan (sin «dudoso»).
export const DECISIONES_INDICIOS = Object.freeze(["aprobado", "rechazado"]);

// Nota que se enviaría: sin espacios sobrantes; `null` si queda vacía.
export function notaLimpia(texto) {
  const t = typeof texto === "string" ? texto.trim() : "";
  return t === "" ? null : t;
}

// `{ok: true, peticion}` o `{ok: false, motivo}` (motivo = clave de TEXTOS: notaObligatoria,
// notaLarga). `desempate`: la persona decide una disputa, y la nota es obligatoria también al
// aprobar. «Dudoso» no exige nota.
//
// Historia #567: `admitidas`, `campoId` y `campoHuella` parametrizan la colección (candidatos por
// defecto; indicios: `tramo_id` y `tramo_sha256`).
export function prepararDecision({
  decision,
  nota,
  municipio,
  candidato,
  huella,
  desempate = false,
  admitidas = DECISIONES,
  campoId = "candidate_id",
  campoHuella = "candidate_sha256",
  calificativos = [],
  calificable = "aprobado",
  motivosRechazo = null,
  motivoRechazo = null,
}) {
  if (!admitidas.includes(decision)) return { ok: false, motivo: "general" };
  // #760 (CA20): un calificativo de indicio solo acompaña a una aprobación; #839: uno de tramo, solo
  // a un rechazo (`calificable`). El Worker también lo exige.
  if (calificativos.length > 0 && decision !== calificable) {
    return { ok: false, motivo: calificable === "aprobado" ? "calificativo_con_rechazo" : "calificativo_sin_rechazo" };
  }
  const limpia = notaLimpia(nota);
  if (limpia !== null && limpia.length > MAX_NOTA) return { ok: false, motivo: "notaLarga" };
  const exige = decision === "rechazado" || (desempate && decision !== "dudoso");
  if (exige && limpia === null) return { ok: false, motivo: "notaObligatoria" };
  // #1047: con la lista de motivos (solo indicios y con el interruptor), rechazar exige uno de ella.
  // Un motivo marcado al aprobar no se envía (el Worker solo lo admite con «rechazado»).
  const conMotivo = Array.isArray(motivosRechazo) && decision === "rechazado";
  if (conMotivo && (typeof motivoRechazo !== "string" || !motivosRechazo.includes(motivoRechazo))) {
    return { ok: false, motivo: "motivoObligatorio" };
  }
  const peticion = {
    municipio,
    [campoId]: candidato,
    [campoHuella]: huella,
    decision,
  };
  if (limpia !== null) peticion.nota = limpia;
  if (calificativos.length > 0) peticion.calificativos = [...calificativos];
  if (conMotivo) peticion.motivo = motivoRechazo;
  return { ok: true, peticion };
}

// Clave de `TEXTOS.errores` para una respuesta de error de la API. Nunca repite lo recibido: el
// texto es siempre uno fijo (CA3 y CA4 de #464).
export function claveDeError(estado, codigo) {
  if (estado === 403) return "sin_permiso";
  if (estado === 409 && codigo === "huella_caducada") return "huella_caducada";
  if (estado === 409 && codigo === "revision_completa") return "revision_completa";
  if (estado === 409 && codigo === "conflicto") return "conflicto";
  if (estado === 422 && codigo === "nota_no_valida") return "nota_no_valida";
  return "general";
}

export const textoDeError = (clave) => TEXTOS.errores[clave] ?? TEXTOS.errores.general;

// «2026-12-01T10:05:30Z» → «2026-12-01 10:05 UTC»; algo distinto se devuelve tal cual.
export function horaTexto(iso) {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}):\d{2}Z$/.exec(typeof iso === "string" ? iso : "");
  return m === null ? String(iso) : `${m[1]} ${m[2]} UTC`;
}

export const contadorTexto = (n) => TEXTOS.notaContador.replace("{n}", String(n));

// Nota que resulta de pulsar un motivo rápido (#848): vacía o ya un motivo rápido → lo sustituye;
// con texto propio → lo añade en una línea nueva. `null` si pasaría de `MAX_NOTA` (no cambia nada).
export function notaConMotivo(actual, motivo, motivos = []) {
  const limpia = notaLimpia(actual);
  const nueva = limpia === null || motivos.includes(limpia) ? motivo : `${limpia}\n${motivo}`;
  return nueva.length > MAX_NOTA ? null : nueva;
}
