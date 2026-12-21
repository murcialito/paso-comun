// Reglas puras de las decisiones del backoffice (historia #463, ADR 0078 §4 y §5, ADR 0089).
//
// Sin E/S: validación del cuerpo y de la nota, claves de R2 y resolución de la doble revisión
// (la tabla de `domain/candidate_review.py`, #237). Las constantes repiten las de Python y un
// test las compara con ellas. Ningún mensaje repite un valor rechazado.

export const MAX_NOTA = 500;
// Idénticas, carácter a carácter, a `CADASTRAL_REFERENCE_RE` y `PARCEL_LOCATOR_RE`.
export const REFERENCIA_RE =
  /\b\d{5}[A-Z]\d{8}(?:\d{4}[A-Z]{2})?\b|\b\d{7}[A-Z]{2}\d{4}[A-Z](?:\d{4}[A-Z]{2})?\b/;
export const LOCALIZADOR_RE = /[?&](?:poligono|polígono|parcela|refcat)=/i;
// `BANNED_WORDS` de `domain/public_card.py`.
export const PALABRAS_VETADAS = Object.freeze([
  "ilegal",
  "ilegalidad",
  "usurpación",
  "usurpado",
  "delito",
  "invasión",
  "apropiación",
  "propietario",
  "dueño",
  "titular",
]);
// `GITHUB_USER_RE` de `domain/human_review.py` (aquí con anclas).
export { ALIAS_RE } from "./revisoras.js";
// `CANDIDATE_TIEBREAKERS` de `domain/candidate_review.py`, en minúsculas.
export const DESEMPATADORES = Object.freeze(["murcialito"]);

import { CANDIDATOS, DECISIONES_CANDIDATOS, MOTIVOS } from "./colecciones.js";

export const DECISIONES = DECISIONES_CANDIDATOS;
export const MAX_CUERPO = 4096;
export const CLAVES_CUERPO = CANDIDATOS.clavesCuerpo;
export { MOTIVOS };

const INE_RE = /^[0-9]{5}$/;
const SHA_RE = /^[0-9a-f]{64}$/;

export const esIne = (v) => typeof v === "string" && INE_RE.test(v);
export const esCandidato = (v) => typeof v === "string" && CANDIDATOS.idRe.test(v);
export const esHuella = (v) => typeof v === "string" && SHA_RE.test(v);

function normalizar(texto) {
  return texto.toLowerCase().normalize("NFD").replace(/\p{Mn}/gu, "");
}

// `null` si la nota vale; si no, un código fijo (nunca el texto ni la palabra).
export function notaProblema(nota) {
  if (typeof nota !== "string" || nota.trim() === "") return "vacia";
  if (nota.length > MAX_NOTA) return "larga";
  if (REFERENCIA_RE.test(nota) || LOCALIZADOR_RE.test(nota)) return "referencia";
  const pajar = normalizar(nota);
  if (PALABRAS_VETADAS.some((p) => pajar.includes(normalizar(p)))) return "vetada";
  return null;
}

export const esDesempatadora = (revisora) =>
  revisora.roles.includes("desempate") && DESEMPATADORES.includes(revisora.alias.toLowerCase());

export const puedeDecidir = (revisora) =>
  revisora.roles.includes("revisora") || revisora.roles.includes("desempate");

// Valida el objeto JSON de un POST de la colección. Devuelve el valor limpio, con `id` y `sha`
// genéricos (el identificador y la huella de la colección), o `null`.
export function validarCuerpo(obj, coleccion = CANDIDATOS) {
  if (obj === null || typeof obj !== "object" || Array.isArray(obj)) return null;
  const { campoId, campoHuella } = coleccion;
  const claves = Object.keys(obj);
  if (!claves.every((c) => coleccion.clavesCuerpo.includes(c))) return null;
  for (const c of ["municipio", campoId, campoHuella, "decision"]) {
    if (!Object.hasOwn(obj, c)) return null;
  }
  if (!esIne(obj.municipio) || typeof obj[campoId] !== "string" || !coleccion.idRe.test(obj[campoId])) return null;
  if (!esHuella(obj[campoHuella])) return null;
  if (typeof obj.decision !== "string" || !coleccion.decisiones.includes(obj.decision)) return null;
  if (Object.hasOwn(obj, "nota") && typeof obj.nota !== "string") return null;
  let calificativos;
  if (Object.hasOwn(obj, "calificativos")) {
    calificativos = calificativosValidos(obj.calificativos, obj.decision, coleccion);
    if (calificativos === null) return null;
  }
  return {
    municipio: obj.municipio,
    id: obj[campoId],
    sha: obj[campoHuella],
    decision: obj.decision,
    nota: Object.hasOwn(obj, "nota") ? obj.nota : undefined,
    calificativos,
  };
}

// Calificativos de una decisión (historia #760, ADR 0134 §7; #839, ADR 0156): lista de 1 a
// `coleccion.calificativos.length` textos de la lista cerrada, sin repetidos y solo con
// `coleccion.decisionCalificable` (indicios: `aprobado`; tramos: `rechazado`; franjas: ninguna).
// Devuelve la lista en el orden de la lista cerrada, o `null`.
export function calificativosValidos(lista, decision, coleccion = CANDIDATOS) {
  const cerrada = coleccion.calificativos;
  if (!Array.isArray(cerrada) || !Array.isArray(lista) || decision !== coleccion.decisionCalificable) return null;
  if (lista.length < 1 || lista.length > cerrada.length) return null;
  if (!lista.every((c) => typeof c === "string" && cerrada.includes(c))) return null;
  if (new Set(lista).size !== lista.length) return null;
  return cerrada.filter((c) => lista.includes(c));
}

// --- Tiempo y claves --------------------------------------------------------------------------

export function momento(ms) {
  const iso = new Date(ms).toISOString().slice(0, 19) + "Z";
  return { iso, compacto: iso.replace(/[-:]/g, "") };
}

const aIso = (c) =>
  `${c.slice(0, 4)}-${c.slice(4, 6)}-${c.slice(6, 8)}T${c.slice(9, 11)}:${c.slice(11, 13)}:${c.slice(13, 15)}Z`;

export function claveDecision({ municipio, candidato, alias, compacto, decisionId }, coleccion = CANDIDATOS) {
  return `${coleccion.prefijo}/${municipio}/${candidato}/${alias}/${compacto}-${decisionId}.json`;
}

// Objeto de la lista de R2 → entrada, o `null` si la clave o los metadatos no son de una decisión.
export function entradaDe(objeto, coleccion = CANDIDATOS) {
  const m = typeof objeto?.key === "string" ? coleccion.claveRe.exec(objeto.key) : null;
  const meta = objeto?.customMetadata;
  if (m === null || meta === undefined || meta === null) return null;
  if (!coleccion.decisiones.includes(meta.decision) || !esHuella(meta.sha)) return null;
  let calificativos;
  if (meta.calificativos !== undefined) {
    // #760: «a,b» en los metadatos; inválido → la entrada se descarta como un metadato roto.
    calificativos =
      typeof meta.calificativos === "string"
        ? calificativosValidos(meta.calificativos.split(","), meta.decision, coleccion)
        : null;
    if (calificativos === null) return null;
  }
  const entrada = {
    municipio: m[1],
    candidato: m[2],
    alias: m[3],
    decidido_en: aIso(m[4]),
    decision_id: m[5],
    decision: meta.decision,
    sha: meta.sha,
    nota: meta.nota === "1",
    clave: objeto.key,
  };
  if (calificativos !== undefined) entrada.calificativos = calificativos;
  return entrada;
}

const clavePersona = (e) => e.alias.toLowerCase();
const ordenTiempo = (a, b) => {
  const x = a.decidido_en + "-" + a.decision_id;
  const y = b.decidido_en + "-" + b.decision_id;
  return x < y ? -1 : x > y ? 1 : 0;
};
const ordenDecision = (a, b) =>
  a.decidido_en < b.decidido_en ? -1 : a.decidido_en > b.decidido_en ? 1 : clavePersona(a) < clavePersona(b) ? -1 : clavePersona(a) > clavePersona(b) ? 1 : 0;

// Por candidato, la última decisión de cada persona (por `decidido_en` y clave).
// Devuelve Map<candidato, Map<persona, entrada>>.
export function ultimasPorPersona(entradas) {
  const porCandidato = new Map();
  for (const e of entradas) {
    let personas = porCandidato.get(e.candidato);
    if (personas === undefined) {
      personas = new Map();
      porCandidato.set(e.candidato, personas);
    }
    const previa = personas.get(clavePersona(e));
    if (previa === undefined || ordenTiempo(previa, e) < 0) personas.set(clavePersona(e), e);
  }
  return porCandidato;
}

// Las decisiones decisivas (no «dudoso») de un candidato, en orden de resolución.
export function decisivas(personas) {
  return [...(personas?.values() ?? [])].filter((e) => e.decision !== "dudoso").sort(ordenDecision);
}

const enDisputa = (lista) => lista.length === 2 && lista[0].decision !== lista[1].decision;

// Puerta de una decisión nueva de `revisora` sobre un candidato, con las decisivas VIGENTES
// de las demás personas. `{cerrado, desempate}`.
export function puerta(otras, revisora) {
  if (otras.length >= 3) return { cerrado: true, desempate: false };
  if (otras.length === 2) {
    if (enDisputa(otras) && esDesempatadora(revisora)) return { cerrado: false, desempate: true };
    return { cerrado: true, desempate: false };
  }
  return { cerrado: false, desempate: false };
}

export function otrasVigentes(personas, revisora, sha) {
  const yo = revisora.alias.toLowerCase();
  return decisivas(personas).filter((e) => clavePersona(e) !== yo && e.sha === sha);
}

// Resuelve un candidato para la exportación: `{salen: [entradas], modalidad}` o `{motivo}`.
// `sha` es la huella del índice desplegado (o `undefined` si el candidato ya no está).
export function resolverExportacion(personas, sha, doble) {
  const lista = decisivas(personas);
  if (lista.length === 0) {
    const hayDudoso = [...personas.values()].some((e) => e.decision === "dudoso");
    return hayDudoso ? { motivo: "dudoso" } : { motivo: null };
  }
  if (sha === undefined) return { motivo: "fuera_del_indice" };
  if (lista.some((e) => e.sha !== sha)) return { motivo: "huella_caducada" };
  if (lista.length === 1) {
    return doble ? { motivo: "una_sola_decision" } : { salen: lista, modalidad: "simple" };
  }
  if (lista.length === 2) {
    return enDisputa(lista) ? { motivo: "disputa_sin_desempate" } : { salen: lista, modalidad: "doble" };
  }
  if (lista.length === 3) {
    const [primera, segunda, tercera] = lista;
    const valida =
      primera.decision !== segunda.decision &&
      tercera.decidido_en > segunda.decidido_en &&
      DESEMPATADORES.includes(clavePersona(tercera)) &&
      tercera.nota;
    return valida ? { salen: lista, modalidad: "desempate" } : { motivo: "inconsistente" };
  }
  return { motivo: "inconsistente" };
}

export { enDisputa };
