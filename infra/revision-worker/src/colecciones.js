// Colecciones revisables del backoffice (historia #564, ADR de #513 §5; ADR 0089).
//
// Una colección reúne todo lo que distingue a los candidatos de los indicios en la API de
// decisiones: el prefijo de R2, la forma del identificador, el índice desplegado, los nombres de
// los campos, las decisiones admitidas y los esquemas. Las reglas puras de `decisiones.js` y las
// rutas de `api.js` reciben la colección; las de candidatos responden byte a byte como antes.
// Los dos prefijos de R2 no se solapan: `decisiones/` y `decisiones-indicios/` (la barra los
// separa), de modo que ninguna lista de una colección ve los objetos de la otra.

export const DECISIONES_CANDIDATOS = Object.freeze(["aprobado", "rechazado", "dudoso"]);
export const DECISIONES_INDICIOS = Object.freeze(["aprobado", "rechazado"]);
export const CALIFICATIVOS_INDICIOS = Object.freeze(["estrechamiento_requiere_deslinde"]);

// Motivos por los que un elemento no sale en la exportación, en este orden.
export const MOTIVOS = Object.freeze([
  "dudoso",
  "una_sola_decision",
  "disputa_sin_desempate",
  "huella_caducada",
  "fuera_del_indice",
  "inconsistente",
]);
export const MOTIVOS_INDICIOS = Object.freeze([
  "una_sola_decision",
  "disputa_sin_desempate",
  "huella_caducada",
  "fuera_del_indice",
  "inconsistente",
]);

const ALIAS_CLAVE = "[A-Za-z0-9-]{1,39}";
const MOMENTO_CLAVE = "[0-9]{8}T[0-9]{6}Z";

export const ID_CANDIDATO_RE = /^[0-9a-f]{16}$/;
// Literal de la historia #564 (CA6): 16 hexadecimales y, opcional, el sufijo `-N` (N >= 1).
export const TRAMO_ID_RE = /^[0-9a-f]{16}(-[1-9][0-9]*)?$/;

export const CANDIDATOS = Object.freeze({
  nombre: "candidatos",
  prefijo: "decisiones",
  idRe: ID_CANDIDATO_RE,
  claveRe: new RegExp(
    `^decisiones/([0-9]{5})/([0-9a-f]{16})/(${ALIAS_CLAVE})/(${MOMENTO_CLAVE})-([0-9a-f]{16})\\.json$`,
  ),
  rutaIndice: (ine) => `/paquetes/${ine}/indice.json`,
  esquemaIndice: "indice_paquetes@1",
  listaIndice: "candidatos",
  campoId: "candidate_id",
  campoHuella: "candidate_sha256",
  decisiones: DECISIONES_CANDIDATOS,
  clavesCuerpo: Object.freeze(["candidate_id", "candidate_sha256", "decision", "municipio", "nota"]),
  esquemaDecision: "decision@1",
  esquemaMis: "mis_decisiones@1",
  esquemaNota: "mi_nota@1",
  esquemaExportacion: "exportacion@1",
  resumenConDecisiones: "candidatos_con_decisiones",
  resumenExportados: "candidatos_exportados",
  motivos: MOTIVOS,
});

export const INDICIOS = Object.freeze({
  nombre: "indicios",
  prefijo: "decisiones-indicios",
  idRe: TRAMO_ID_RE,
  claveRe: new RegExp(
    `^decisiones-indicios/([0-9]{5})/([0-9a-f]{16}(?:-[1-9][0-9]*)?)/(${ALIAS_CLAVE})/(${MOMENTO_CLAVE})-([0-9a-f]{16})\\.json$`,
  ),
  rutaIndice: (ine) => `/paquetes-indicios/${ine}/indice.json`,
  esquemaIndice: "indice_paquetes_indicios@1",
  listaIndice: "indicios",
  campoId: "tramo_id",
  campoHuella: "tramo_sha256",
  decisiones: DECISIONES_INDICIOS,
  clavesCuerpo: Object.freeze(["calificativos", "decision", "municipio", "nota", "tramo_id", "tramo_sha256"]),
  esquemaDecision: "decision_indicio@1",
  esquemaMis: "mis_decisiones_indicios@1",
  esquemaNota: "mi_nota_indicio@1",
  esquemaExportacion: "exportacion_indicios@1",
  resumenConDecisiones: "tramos_con_decisiones",
  resumenExportados: "tramos_exportados",
  motivos: MOTIVOS_INDICIOS,
  // Historia #759 (ADR 0133 §6): las entradas de un tramo unido por fuente de contraste traen
  // `origenes` = [{tramo_id, tramo_sha256}] con la huella de cada origen antes de unir.
  campoOrigenes: "origenes",
  // Historia #760 (ADR 0134 §7): calificativos cerrados de una aprobación de indicio. Copia de
  // `INDICIO_QUALIFIERS` de `domain/indicio_review.py` (un test las compara).
  calificativos: CALIFICATIVOS_INDICIOS,
});
