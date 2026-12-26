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
export const CALIFICATIVOS_INDICIOS = Object.freeze(["estrechamiento_requiere_deslinde", "desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"]);
// Historia #839 (ADR 0156): calificativos informativos de un rechazo de tramo a verificar. Copia
// de `CANDIDATE_QUALIFIERS` de `domain/candidate_review.py` (un test las compara).
export const CALIFICATIVOS_CANDIDATOS = Object.freeze(["desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"]);

// Historia #1047: motivo de lista cerrada de un rechazo de indicio (clave opcional `motivo`, solo con
// «rechazado»; nunca texto libre). Copia de `INDICIO_REJECTION_REASONS` de
// `domain/indicio_review.py` (un test las compara); cada motivo nuevo exige una historia.
export const MOTIVOS_RECHAZO_INDICIOS = Object.freeze([
  "cruce_de_cauce",
  "via_o_carretera",
  "camino_desplazado",
  "tramos_solapados",
  "trozo_corto_o_artefacto",
  "zona_edificada_o_urbana",
  "trazado_no_coincide",
  "otro",
]);
// Interruptor del Worker (#1047): con `true`, un rechazo de indicio sin `motivo` se rechaza con 422
// `motivo_obligatorio`. Apagado, el motivo se acepta si viene y no se exige. Solo se enciende con la
// marca `INDICIO_REJECTION_REASON_TEXT_VALIDATION` del fundador, a la par de `CONFIG.motivoRechazo`
// de `public/js/config.js`; un test comprueba que las tres cosas van juntas.
export const EXIGIR_MOTIVO_RECHAZO_INDICIOS = true;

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

// Historia #773 (ADR 0135 §4): `<señal con puerta abierta>/<pieza>`. Las señales son las de
// `queue_signals()` de `domain/strip_package.py` (un test de pytest las compara; CA6) y la pieza
// la de `PIECE_ID_RE` de `domain/strip_review.py`: `CD_VP`, con «,n» y «-k» opcionales.
export const SENALES_FRANJA = Object.freeze(["estrechamiento_via_pecuaria", "parcela_en_franja"]);
const PIEZA_FRANJA = "[0-9A-Z]{7}(?:,[0-9]+)?(?:-[0-9]+)?";
const ID_FRANJA_SENAL = `(?:${SENALES_FRANJA.join("|")})/${PIEZA_FRANJA}`;
export const STRIP_ID_RE = new RegExp(`^${ID_FRANJA_SENAL}$`);

// Historia #784 (ADR 0138 §5): un trozo retirado por #416 es un elemento más de la colección,
// `retirado/<pieza>/<k>` con `k` de 1 a 9999 (el ordinal entre los trozos de la pieza). El prefijo
// `retirado` no es el nombre de una señal, así que los dos tipos no se confunden. Un test de
// pytest compara esta expresión con `WITHDRAWN_STRIP_ID_RE` de `domain/strip_package.py`.
export const PREFIJO_RETIRADO = "retirado";
const ID_RETIRADO = `${PREFIJO_RETIRADO}/${PIEZA_FRANJA}/[1-9][0-9]{0,3}`;
export const WITHDRAWN_STRIP_ID_RE = new RegExp(`^${ID_RETIRADO}$`);
const ID_FRANJA = `(?:${ID_FRANJA_SENAL}|${ID_RETIRADO})`;
export const STRIP_ITEM_ID_RE = new RegExp(`^${ID_FRANJA}$`);

export const CANDIDATOS = Object.freeze({
  nombre: "candidatos",
  prefijo: "decisiones",
  idRe: ID_CANDIDATO_RE,
  claveRe: new RegExp(
    `^decisiones/([0-9]{5})/([0-9a-f]{16})/(${ALIAS_CLAVE})/(${MOMENTO_CLAVE})-([0-9a-f]{16})\\.json$`,
  ),
  rutaIndice: (ine) => `/paquetes/${ine}/indice.json`,
  // Historia #943 (ADR 0164): copias que `curated/` lleva a cada elemento actual.
  rutaTraslados: (ine) => `/traslados/candidatos/${ine}.json`,
  esquemaIndice: "indice_paquetes@1",
  listaIndice: "candidatos",
  campoId: "candidate_id",
  campoHuella: "candidate_sha256",
  decisiones: DECISIONES_CANDIDATOS,
  clavesCuerpo: Object.freeze(["calificativos", "candidate_id", "candidate_sha256", "decision", "municipio", "nota"]),
  // Historia #839 (ADR 0156): las decisiones nuevas son `decision@2` (`decision@1` más
  // `calificativos` opcional); `mi-nota` lee las dos.
  esquemaDecision: "decision@2",
  esquemasDecisionLeidos: Object.freeze(["decision@1", "decision@2"]),
  esquemaMis: "mis_decisiones@1",
  esquemaNota: "mi_nota@1",
  esquemaExportacion: "exportacion@1",
  resumenConDecisiones: "candidatos_con_decisiones",
  resumenExportados: "candidatos_exportados",
  motivos: MOTIVOS,
  // Historia #839 (ADR 0156): calificativos informativos, solo con «rechazado».
  calificativos: CALIFICATIVOS_CANDIDATOS,
  decisionCalificable: "rechazado",
});

export const INDICIOS = Object.freeze({
  nombre: "indicios",
  prefijo: "decisiones-indicios",
  idRe: TRAMO_ID_RE,
  claveRe: new RegExp(
    `^decisiones-indicios/([0-9]{5})/([0-9a-f]{16}(?:-[1-9][0-9]*)?)/(${ALIAS_CLAVE})/(${MOMENTO_CLAVE})-([0-9a-f]{16})\\.json$`,
  ),
  rutaIndice: (ine) => `/paquetes-indicios/${ine}/indice.json`,
  rutaTraslados: (ine) => `/traslados/indicios/${ine}.json`,
  // Historia #1045 (ADR 0175): mapa de pares de una tanda en revisión (`traslados_tanda@1`); solo
  // lo lee el Worker, y solo si no hay `traslados_backoffice@1` del municipio.
  rutaTrasladosTanda: (ine) => `/traslados/tanda/${ine}.json`,
  // Historia #1025 (ADR de #1018): `grupos.json` junto al índice (pares de tramos que se revisan
  // juntos) y el cuerpo de `POST /api/indicios/decisiones-grupo`.
  rutaGrupos: (ine) => `/paquetes-indicios/${ine}/grupos.json`,
  clavesCuerpoGrupo: Object.freeze(["calificativos", "decision", "municipio", "nota", "tramos"]),
  esquemaIndice: "indice_paquetes_indicios@1",
  listaIndice: "indicios",
  campoId: "tramo_id",
  campoHuella: "tramo_sha256",
  decisiones: DECISIONES_INDICIOS,
  clavesCuerpo: Object.freeze(["calificativos", "decision", "motivo", "municipio", "nota", "tramo_id", "tramo_sha256"]),
  esquemaDecision: "decision_indicio@1",
  esquemasDecisionLeidos: Object.freeze(["decision_indicio@1"]),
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
  decisionCalificable: "aprobado",
  // Historia #1047: motivo de lista cerrada, solo con «rechazado»; obligatorio con el interruptor.
  motivosRechazo: MOTIVOS_RECHAZO_INDICIOS,
});

// Historia #773 (ADR 0135 §4): indicios de franja. Mismas reglas que `indicios`, sin calificativos
// ni orígenes. El id lleva una barra (`<señal>/<pieza>`): la clave de R2 es
// `decisiones-franjas/<ine>/<señal>/<pieza>/<alias>/<momento>-<hash16>.json`; el de un trozo
// retirado lleva dos (`retirado/<pieza>/<k>`, #784).
export const FRANJAS = Object.freeze({
  nombre: "franjas",
  prefijo: "decisiones-franjas",
  idRe: STRIP_ITEM_ID_RE,
  claveRe: new RegExp(
    `^decisiones-franjas/([0-9]{5})/(${ID_FRANJA})/(${ALIAS_CLAVE})/(${MOMENTO_CLAVE})-([0-9a-f]{16})\\.json$`,
  ),
  rutaIndice: (ine) => `/paquetes-franjas/${ine}/indice.json`,
  esquemaIndice: "indice_paquetes_franjas@1",
  listaIndice: "franjas",
  campoId: "franja_id",
  campoHuella: "franja_sha256",
  decisiones: DECISIONES_INDICIOS,
  clavesCuerpo: Object.freeze(["decision", "franja_id", "franja_sha256", "municipio", "nota"]),
  esquemaDecision: "decision_franja@1",
  esquemasDecisionLeidos: Object.freeze(["decision_franja@1"]),
  esquemaMis: "mis_decisiones_franjas@1",
  esquemaNota: "mi_nota_franja@1",
  esquemaExportacion: "exportacion_franjas@1",
  resumenConDecisiones: "franjas_con_decisiones",
  resumenExportados: "franjas_exportadas",
  motivos: MOTIVOS_INDICIOS,
});
