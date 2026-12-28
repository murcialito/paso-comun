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

import { CANDIDATOS, DECISIONES_CANDIDATOS, INDICIOS, MOTIVOS } from "./colecciones.js";
import { ALIAS_RE } from "./revisoras.js";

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
  let motivo;
  if (Object.hasOwn(obj, "motivo")) {
    motivo = motivoRechazoValido(obj.motivo, obj.decision, coleccion);
    if (motivo === null) return null;
  }
  return {
    municipio: obj.municipio,
    id: obj[campoId],
    sha: obj[campoHuella],
    decision: obj.decision,
    nota: Object.hasOwn(obj, "nota") ? obj.nota : undefined,
    calificativos,
    motivo,
  };
}

// Motivo de rechazo (historia #1047): un texto de la lista cerrada de la colección (`motivosRechazo`;
// solo la de indicios la tiene) y solo con «rechazado». Devuelve el motivo o `null`. Nunca texto libre.
export function motivoRechazoValido(motivo, decision, coleccion = CANDIDATOS) {
  const cerrada = coleccion.motivosRechazo;
  if (!Array.isArray(cerrada) || decision !== "rechazado") return null;
  return typeof motivo === "string" && cerrada.includes(motivo) ? motivo : null;
}

// Cuerpo de `POST /api/indicios/decisiones-grupo` (historia #1025): como `validarCuerpo`, con
// `tramos` = lista de exactamente dos `{tramo_id, tramo_sha256}` distintos en lugar de un solo
// tramo. Devuelve `{municipio, decision, nota, calificativos, tramos: [{id, sha}, {id, sha}]}` o `null`.
export function validarCuerpoGrupo(obj, coleccion = INDICIOS) {
  if (obj === null || typeof obj !== "object" || Array.isArray(obj)) return null;
  const permitidas = coleccion.clavesCuerpoGrupo;
  if (permitidas === undefined || !Object.keys(obj).every((c) => permitidas.includes(c))) return null;
  for (const c of ["municipio", "decision", "tramos"]) {
    if (!Object.hasOwn(obj, c)) return null;
  }
  if (!esIne(obj.municipio)) return null;
  if (typeof obj.decision !== "string" || !coleccion.decisiones.includes(obj.decision)) return null;
  if (Object.hasOwn(obj, "nota") && typeof obj.nota !== "string") return null;
  const { campoId, campoHuella } = coleccion;
  if (!Array.isArray(obj.tramos) || obj.tramos.length !== 2) return null;
  const tramos = [];
  for (const t of obj.tramos) {
    if (t === null || typeof t !== "object" || Array.isArray(t)) return null;
    const k = Object.keys(t);
    if (k.length !== 2 || !k.includes(campoId) || !k.includes(campoHuella)) return null;
    if (typeof t[campoId] !== "string" || !coleccion.idRe.test(t[campoId]) || !esHuella(t[campoHuella])) return null;
    tramos.push({ id: t[campoId], sha: t[campoHuella] });
  }
  if (tramos[0].id === tramos[1].id) return null;
  let calificativos;
  if (Object.hasOwn(obj, "calificativos")) {
    calificativos = calificativosValidos(obj.calificativos, obj.decision, coleccion);
    if (calificativos === null) return null;
  }
  return {
    municipio: obj.municipio,
    decision: obj.decision,
    nota: Object.hasOwn(obj, "nota") ? obj.nota : undefined,
    calificativos,
    tramos,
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
  let motivo;
  if (meta.motivo !== undefined) {
    // #1047: un metadato `motivo` roto o fuera de la lista descarta la entrada, como los calificativos.
    motivo = motivoRechazoValido(meta.motivo, meta.decision, coleccion);
    if (motivo === null) return null;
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
  if (motivo !== undefined) entrada.motivo = motivo;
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
      (tercera.nota || tercera.trasladada === true);
    return valida ? { salen: lista, modalidad: "desempate" } : { motivo: "inconsistente" };
  }
  return { motivo: "inconsistente" };
}

export { enDisputa };

// --- Decisiones trasladadas (historia #943, ADR 0164) ------------------------------------------
//
// `curated/` lleva decisiones de un elemento viejo al actual (ADR 0148). El armado deja las copias
// ya resueltas en `public/traslados/<colección>/<ine>.json` (`traslados_backoffice@1`); aquí solo se
// validan (lista blanca exacta) y se mezclan con las directas de R2. No hay notas: la nota se queda
// en R2, en la decisión raíz (`origen`).

export const MAX_TRASLADOS = 2_000_000;
export const ESQUEMA_TRASLADOS = "traslados_backoffice@1";
// `FieldResult` de `domain/field_check.py` y `MES_RE` de `campo.js` (un test las compara).
const RESULTADOS_TRASLADO = Object.freeze(["comprobado_en_campo", "no_comprobable"]);
const MES_TRASLADO_RE = /^20[0-9]{2}-(0[1-9]|1[0-2])$/;
const INSTANTE_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$/;

const esObjeto = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const soloClaves = (obj, obligatorias, opcionales = []) =>
  Object.keys(obj).every((k) => obligatorias.includes(k) || opcionales.includes(k)) &&
  obligatorias.every((k) => Object.hasOwn(obj, k));

function instanteValido(t) {
  if (typeof t !== "string" || !INSTANTE_RE.test(t)) return false;
  const ms = Date.parse(t);
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0, 19) + "Z" === t;
}

function origenValido(o, col) {
  return (
    esObjeto(o) &&
    soloClaves(o, ["id", "sha"]) &&
    typeof o.id === "string" &&
    col.idRe.test(o.id) &&
    esHuella(o.sha)
  );
}

const aliasValido = (a) => typeof a === "string" && ALIAS_RE.test(a);

// Valida el fichero de traslados de una colección y un municipio. Devuelve
// `{decisiones: Map<id, Map<persona, virtual>>, campo: Map<"colección|id", Map<persona, virtual>>,
// raices: Set<clave>}` o `null` si algo no vale (se ignora entero). Una `virtual` tiene la forma de
// `entradaDe` más `trasladada: true` y `origen`. Las claves de `raices` son `id|persona|instante`
// para una decisión y `campo|colección|id|persona|instante` para una comprobación de campo.
export function validarTraslados(doc, col, ine) {
  if (!esObjeto(doc) || !soloClaves(doc, ["esquema", "municipio", "coleccion"], ["decisiones", "campo"])) return null;
  if (doc.esquema !== ESQUEMA_TRASLADOS || doc.municipio !== ine || doc.coleccion !== col.nombre) return null;
  const decisiones = new Map();
  const campo = new Map();
  const raices = new Set();
  if (Object.hasOwn(doc, "decisiones")) {
    if (!Array.isArray(doc.decisiones)) return null;
    for (const d of doc.decisiones) {
      if (!esObjeto(d) || !soloClaves(d, ["id", "sha", "revisora", "decision", "decidido_en", "origen"], ["calificativos"])) {
        return null;
      }
      if (typeof d.id !== "string" || !col.idRe.test(d.id) || !esHuella(d.sha) || !aliasValido(d.revisora)) return null;
      if (d.decision !== "aprobado" && d.decision !== "rechazado") return null;
      if (!col.decisiones.includes(d.decision) || !instanteValido(d.decidido_en) || !origenValido(d.origen, col)) return null;
      let calificativos;
      if (Object.hasOwn(d, "calificativos")) {
        calificativos = calificativosValidos(d.calificativos, d.decision, col);
        if (calificativos === null) return null;
      }
      const persona = d.revisora.toLowerCase();
      let personas = decisiones.get(d.id);
      if (personas === undefined) {
        personas = new Map();
        decisiones.set(d.id, personas);
      }
      if (personas.has(persona)) return null;
      const virtual = {
        municipio: ine,
        candidato: d.id,
        alias: d.revisora,
        decidido_en: d.decidido_en,
        decision_id: "",
        decision: d.decision,
        sha: d.sha,
        nota: false,
        clave: null,
        trasladada: true,
        origen: { id: d.origen.id, sha: d.origen.sha },
      };
      if (calificativos !== undefined) virtual.calificativos = calificativos;
      personas.set(persona, virtual);
      raices.add(`${d.origen.id}|${persona}|${d.decidido_en}`);
    }
  }
  if (Object.hasOwn(doc, "campo")) {
    if (!Array.isArray(doc.campo)) return null;
    for (const c of doc.campo) {
      if (!esObjeto(c) || !soloClaves(c, ["id", "sha", "revisora", "resultado", "mes", "registrado_en", "origen"])) return null;
      if (typeof c.id !== "string" || !col.idRe.test(c.id) || !esHuella(c.sha) || !aliasValido(c.revisora)) return null;
      if (!RESULTADOS_TRASLADO.includes(c.resultado) || typeof c.mes !== "string" || !MES_TRASLADO_RE.test(c.mes)) return null;
      if (!instanteValido(c.registrado_en) || !origenValido(c.origen, col)) return null;
      const persona = c.revisora.toLowerCase();
      const clave = `${col.nombre}|${c.id}`;
      let personas = campo.get(clave);
      if (personas === undefined) {
        personas = new Map();
        campo.set(clave, personas);
      }
      if (personas.has(persona)) return null;
      personas.set(persona, {
        municipio: ine,
        coleccion: col.nombre,
        id: c.id,
        alias: c.revisora,
        registrado_en: c.registrado_en,
        registro_id: "",
        resultado: c.resultado,
        sha: c.sha,
        mes: c.mes,
        fotos: 0,
        trasladada: true,
        origen: { id: c.origen.id, sha: c.origen.sha },
      });
      raices.add(`campo|${col.nombre}|${c.origen.id}|${persona}|${c.registrado_en}`);
    }
  }
  return { decisiones, campo, raices };
}

// Entre la entrada directa de R2 y la copia trasladada de una persona gana la más reciente; en
// empate, la directa si es vigente (`sha` = huella del índice) y si no, la copia (la raíz de una
// copia sobre el mismo id lleva su mismo instante: ADR 0148 §4).
export function efectiva(directa, copia, sha, instante = (e) => e.decidido_en) {
  if (copia === undefined) return directa;
  if (directa === undefined) return copia;
  const d = instante(directa);
  const c = instante(copia);
  if (c > d) return copia;
  if (d > c) return directa;
  return directa.sha === sha ? directa : copia;
}

// `personas`: Map<persona, entrada> de R2 (o `undefined`); `virtuales`: Map<persona, virtual> (o
// `undefined`). Devuelve un Map<persona, entrada> con la efectiva de cada persona. Sin copias,
// devuelve `personas` tal cual.
export function conTraslados(personas, virtuales, sha) {
  if (virtuales === undefined || virtuales.size === 0) return personas;
  const salida = new Map(personas ?? []);
  for (const [persona, copia] of virtuales) salida.set(persona, efectiva(personas?.get(persona), copia, sha));
  return salida;
}

// --- Mapa de traslados de una tanda en revisión (historia #1045, ADR 0175 sobre el ADR 0164) -----
//
// Una tanda en `revision` no tiene `curated/`: llega solo el mapa de pares `traslados_tanda@1`
// (`domain/tanda_transfer.py`, #1043) en `public/traslados/tanda/<ine>.json` y las copias se
// construyen aquí, al leer, con las decisiones de R2 sobre el id de origen. Las constantes repiten
// las de Python y un test las compara.

export const ESQUEMA_TRASLADOS_TANDA = "traslados_tanda@1";
export const MAX_TRASLADOS_TANDA = 2_000_000; // TANDA_TRANSFER_MAX_BYTES
export const MAX_CADENA_TANDA = 8; // TANDA_TRANSFER_MAX_CHAIN
export const MAX_ELEMENTOS_TANDA = 20_000; // TANDA_TRANSFER_MAX_ITEMS
export const METODO_TRASLADO_TANDA = "traslado_revision@1"; // TRANSFER_METHOD
// `TANDA_NO_TRANSFER_REASONS`: los de `NO_TRANSFER_REASONS` sin `no_vigente`.
export const MOTIVOS_SIN_TRASLADO_TANDA = Object.freeze([
  "ambiguo_varios_destinos",
  "ambiguo_varios_origenes",
  "sin_pareja",
  "solape_insuficiente",
  "tipo_distinto",
  "via_distinta",
  "tramo_no_significativo",
  "cubierto_por_red_ign",
  "retirado_por_cruce",
]);
const TANDA_RE = /^[a-z0-9][a-z0-9-]{0,63}$/;
const CRITERIO_RE = /^[A-Za-z0-9_.@ +-]{1,120}$/;

const refValida = (r, idRe) =>
  esObjeto(r) && soloClaves(r, ["tramo_id", "tramo_sha256"]) && typeof r.tramo_id === "string" && idRe.test(r.tramo_id) && esHuella(r.tramo_sha256);
const fraccion = (n) => typeof n === "number" && Number.isFinite(n) && n >= 0 && n <= 1;

// Lista blanca exacta y coherencia con el índice desplegado (`huellas`: Map<id, sha>). Devuelve
// `{pares: Map<destinoId, {sha, origenes: [{id, sha}]}>}` o `null` (se ignora entero). Refleja
// `tanda_transfer_problems` y `tanda_transfer_index_problems`.
export function validarTrasladosTanda(doc, ine, huellas) {
  const claves = ["esquema", "metodo", "municipio", "tanda", "criterio_origen", "criterio_destino", "umbral", "pares", "sin_traslado"];
  if (!esObjeto(doc) || !soloClaves(doc, claves)) return null;
  if (doc.esquema !== ESQUEMA_TRASLADOS_TANDA || doc.metodo !== METODO_TRASLADO_TANDA || doc.municipio !== ine) return null;
  if (typeof doc.tanda !== "string" || !TANDA_RE.test(doc.tanda)) return null;
  for (const k of ["criterio_origen", "criterio_destino"]) {
    if (typeof doc[k] !== "string" || !CRITERIO_RE.test(doc[k])) return null;
  }
  if (!fraccion(doc.umbral)) return null;
  if (!Array.isArray(doc.pares) || doc.pares.length > MAX_ELEMENTOS_TANDA) return null;
  if (!Array.isArray(doc.sin_traslado) || doc.sin_traslado.length > MAX_ELEMENTOS_TANDA) return null;
  const idRe = INDICIOS.idRe;
  const pares = new Map();
  const origenes = new Set();
  for (const p of doc.pares) {
    if (!esObjeto(p) || !soloClaves(p, ["destino", "origenes", "solape"]) || !fraccion(p.solape)) return null;
    if (!refValida(p.destino, idRe)) return null;
    const destino = p.destino.tramo_id;
    if (huellas.get(destino) !== p.destino.tramo_sha256 || pares.has(destino)) return null;
    if (!Array.isArray(p.origenes) || p.origenes.length < 1 || p.origenes.length > MAX_CADENA_TANDA) return null;
    const lista = [];
    for (const o of p.origenes) {
      if (!refValida(o, idRe)) return null;
      const id = o.tramo_id;
      if (origenes.has(id)) return null;
      origenes.add(id);
      // Un origen solo puede seguir en el índice si es su propio destino (mismo id, otra huella).
      if (huellas.has(id) && id !== destino) return null;
      if (huellas.get(id) === o.tramo_sha256) return null;
      lista.push({ id, sha: o.tramo_sha256 });
    }
    pares.set(destino, { sha: p.destino.tramo_sha256, origenes: lista });
  }
  for (const s of doc.sin_traslado) {
    if (!esObjeto(s) || !soloClaves(s, ["tramo_id", "motivo"])) return null;
    if (typeof s.tramo_id !== "string" || !idRe.test(s.tramo_id) || !MOTIVOS_SIN_TRASLADO_TANDA.includes(s.motivo)) return null;
    if (origenes.has(s.tramo_id)) return null;
    origenes.add(s.tramo_id);
  }
  return { pares };
}

// La última de varias entradas de una persona: la de `instante` mayor; en empate, la posterior de
// la lista (el origen más reciente).
function ultimaDe(candidatas, instante) {
  let mejor;
  for (const c of candidatas) if (mejor === undefined || instante(c.entrada) >= instante(mejor.entrada)) mejor = c;
  return mejor;
}

// Copias con la forma de `validarTraslados`: `{decisiones, campo, raices}`. `decisionesPorId`:
// Map<id, Map<persona, entrada>> (`ultimasPorPersona` de R2); `campoPorId`: Map<"indicios|id",
// Map<persona, registro>> o `undefined`. Por par y por persona, primero se elige la última entrada
// entre los orígenes y después se acepta: viaja un rechazo, o una aprobación con la huella del
// origen en el mapa (ADR 0148 §3); `dudoso` no. Una aprobación caducada más reciente impide que
// viaje un rechazo anterior de la misma persona.
export function copiasDeTanda(mapa, ine, decisionesPorId, campoPorId) {
  const decisiones = new Map();
  const campo = new Map();
  const raices = new Set();
  for (const [destino, par] of mapa.pares) {
    const porPersona = new Map();
    for (const origen of par.origenes) {
      for (const [persona, entrada] of decisionesPorId.get(origen.id) ?? []) {
        const lista = porPersona.get(persona) ?? [];
        lista.push({ entrada, origen });
        porPersona.set(persona, lista);
      }
    }
    for (const [persona, candidatas] of porPersona) {
      const { entrada: e, origen } = ultimaDe(candidatas, (x) => x.decidido_en);
      const viaja = e.decision === "rechazado" || (e.decision === "aprobado" && e.sha === origen.sha);
      if (!viaja) continue;
      const virtual = {
        municipio: ine,
        candidato: destino,
        alias: e.alias,
        decidido_en: e.decidido_en,
        decision_id: "",
        decision: e.decision,
        sha: par.sha,
        nota: false,
        clave: null,
        trasladada: true,
        // Historia #1078: `deTanda` y `origen.decision_id` son internos (la exportación con
        // `raices_tanda=1` emite la raíz); ninguna respuesta al navegador los serializa.
        deTanda: true,
        origen: { id: origen.id, sha: e.sha, decision_id: e.decision_id },
      };
      if (e.calificativos !== undefined) virtual.calificativos = e.calificativos;
      if (e.motivo !== undefined) virtual.motivo = e.motivo;
      let personas = decisiones.get(destino);
      if (personas === undefined) {
        personas = new Map();
        decisiones.set(destino, personas);
      }
      personas.set(persona, virtual);
      raices.add(`${origen.id}|${persona}|${e.decidido_en}`);
    }
    if (campoPorId === undefined) continue;
    const campoPersona = new Map();
    for (const origen of par.origenes) {
      for (const [persona, registro] of campoPorId.get(`indicios|${origen.id}`) ?? []) {
        const lista = campoPersona.get(persona) ?? [];
        lista.push({ entrada: registro, origen });
        campoPersona.set(persona, lista);
      }
    }
    for (const [persona, candidatas] of campoPersona) {
      const { entrada: r, origen } = ultimaDe(candidatas, (x) => x.registrado_en);
      if (r.sha !== origen.sha) continue;
      const clave = `indicios|${destino}`;
      let personas = campo.get(clave);
      if (personas === undefined) {
        personas = new Map();
        campo.set(clave, personas);
      }
      personas.set(persona, {
        municipio: ine,
        coleccion: "indicios",
        id: destino,
        alias: r.alias,
        registrado_en: r.registrado_en,
        registro_id: "",
        resultado: r.resultado,
        sha: par.sha,
        mes: r.mes,
        fotos: 0,
        trasladada: true,
        deTanda: true,
        origen: { id: origen.id, sha: r.sha, registro_id: r.registro_id },
      });
      raices.add(`campo|indicios|${origen.id}|${persona}|${r.registrado_en}`);
    }
  }
  return { decisiones, campo, raices };
}
