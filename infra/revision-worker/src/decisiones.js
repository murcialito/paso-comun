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

export const DECISIONES = Object.freeze(["aprobado", "rechazado", "dudoso"]);
export const MAX_CUERPO = 4096;
export const CLAVES_CUERPO = Object.freeze([
  "candidate_id",
  "candidate_sha256",
  "decision",
  "municipio",
  "nota",
]);

const INE_RE = /^[0-9]{5}$/;
const ID_RE = /^[0-9a-f]{16}$/;
const SHA_RE = /^[0-9a-f]{64}$/;
const CLAVE_RE = /^decisiones\/([0-9]{5})\/([0-9a-f]{16})\/([A-Za-z0-9-]{1,39})\/([0-9]{8}T[0-9]{6}Z)-([0-9a-f]{16})\.json$/;

export const esIne = (v) => typeof v === "string" && INE_RE.test(v);
export const esCandidato = (v) => typeof v === "string" && ID_RE.test(v);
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

// Valida el objeto JSON de un POST. Devuelve el valor limpio o `null`.
export function validarCuerpo(obj) {
  if (obj === null || typeof obj !== "object" || Array.isArray(obj)) return null;
  const claves = Object.keys(obj);
  if (!claves.every((c) => CLAVES_CUERPO.includes(c))) return null;
  for (const c of ["municipio", "candidate_id", "candidate_sha256", "decision"]) {
    if (!Object.hasOwn(obj, c)) return null;
  }
  if (!esIne(obj.municipio) || !esCandidato(obj.candidate_id) || !esHuella(obj.candidate_sha256)) return null;
  if (typeof obj.decision !== "string" || !DECISIONES.includes(obj.decision)) return null;
  if (Object.hasOwn(obj, "nota") && typeof obj.nota !== "string") return null;
  return {
    municipio: obj.municipio,
    candidate_id: obj.candidate_id,
    candidate_sha256: obj.candidate_sha256,
    decision: obj.decision,
    nota: Object.hasOwn(obj, "nota") ? obj.nota : undefined,
  };
}

// --- Tiempo y claves --------------------------------------------------------------------------

export function momento(ms) {
  const iso = new Date(ms).toISOString().slice(0, 19) + "Z";
  return { iso, compacto: iso.replace(/[-:]/g, "") };
}

const aIso = (c) =>
  `${c.slice(0, 4)}-${c.slice(4, 6)}-${c.slice(6, 8)}T${c.slice(9, 11)}:${c.slice(11, 13)}:${c.slice(13, 15)}Z`;

export function claveDecision({ municipio, candidato, alias, compacto, decisionId }) {
  return `decisiones/${municipio}/${candidato}/${alias}/${compacto}-${decisionId}.json`;
}

// Objeto de la lista de R2 → entrada, o `null` si la clave o los metadatos no son de una decisión.
export function entradaDe(objeto) {
  const m = typeof objeto?.key === "string" ? CLAVE_RE.exec(objeto.key) : null;
  const meta = objeto?.customMetadata;
  if (m === null || meta === undefined || meta === null) return null;
  if (!DECISIONES.includes(meta.decision) || !esHuella(meta.sha)) return null;
  return {
    municipio: m[1],
    candidato: m[2],
    alias: m[3],
    decidido_en: aIso(m[4]),
    decision_id: m[5],
    decision: meta.decision,
    sha: meta.sha,
    nota: meta.nota === "1",
  };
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

// Motivos por los que un candidato no sale en la exportación.
export const MOTIVOS = Object.freeze([
  "dudoso",
  "una_sola_decision",
  "disputa_sin_desempate",
  "huella_caducada",
  "fuera_del_indice",
  "inconsistente",
]);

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
