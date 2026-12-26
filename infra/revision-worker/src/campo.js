// Reglas puras del registro privado de comprobaciones de campo (historia #656, ADR 0123 §4).
//
// Sin E/S: validación del cuerpo, barrera de la nota y de los nombres de foto, fecha y mes,
// clave de R2 y lectura de los objetos de la lista. Reutiliza la forma del id, el índice y el
// campo de huella de `colecciones.js` y las barreras de referencia, localizador y palabras
// vetadas de `decisiones.js`. Las constantes nuevas repiten las de Python (`domain/field_check.py`
// y `domain/archive_citation.py`) y un test las compara. Ningún código repite un valor rechazado.

import { CANDIDATOS, INDICIOS } from "./colecciones.js";
import { LOCALIZADOR_RE, PALABRAS_VETADAS, REFERENCIA_RE, efectiva, esHuella, esIne } from "./decisiones.js";

export const MAX_NOTA_CAMPO = 1000;
export const MAX_FOTOS = 10;
export const PREFIJO_CAMPO = "campo";
export const RESULTADOS = Object.freeze(["comprobado_en_campo", "no_comprobable"]);
export const COLECCIONES_CAMPO = Object.freeze({ candidatos: CANDIDATOS, indicios: INDICIOS });
// `FIELD_NOTE_MARKERS` de `domain/field_check.py`.
export const MARCAS_PERSONA_CAMPO = Object.freeze([
  "don",
  "doña",
  "sr.",
  "sra.",
  "señor",
  "señora",
  "herederos",
  "hermanos",
  "s.l.",
  "s.a.",
  "sociedad",
  "polígono",
]);
// `TAX_ID_RE` de `domain/evidence_package.py`.
export const DNI_RE = /\b[0-9]{8}[A-Z]\b|\b[XYZ][0-9]{7}[A-Z]\b|\b[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-J]\b/;
// `_EMAIL_RE` y `_COMPANY_RE` de `domain/archive_citation.py`.
export const CORREO_RE = /[^\s@]+@[^\s@]+\.[^\s@]+/;
export const SOCIEDAD_RE = /(?<![\w.])(?:S\.L\.U\.|S\.L\.|S\.A\.|SL|SA)(?!\w)/;
// `PHOTO_NAME_RE` de `domain/field_check.py`.
export const FOTO_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(jpe?g|png|heic)$/i;
export const MES_RE = /^20[0-9]{2}-(0[1-9]|1[0-2])$/;

export const CLAVES_CUERPO_CAMPO = Object.freeze([
  "municipio",
  "coleccion",
  "id",
  "huella",
  "resultado",
  "comprobado_en",
  "nota",
  "fotos",
]);

const FECHA_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(Z|[+-]\d{2}:\d{2})$/;
const INICIO_MS = Date.UTC(2026, 0, 1);
const DIA_MS = 24 * 3600 * 1000;
const ALIAS_CLAVE = "[A-Za-z0-9-]{1,39}";
const MOMENTO_CLAVE = "[0-9]{8}T[0-9]{6}Z";
const CLAVE_RE = new RegExp(
  `^${PREFIJO_CAMPO}/([0-9]{5})/(candidatos|indicios)/([0-9a-f]{16}(?:-[1-9][0-9]*)?)/(${ALIAS_CLAVE})/(${MOMENTO_CLAVE})-([0-9a-f]{16})\\.json$`,
);

function normalizar(texto) {
  return texto.toLowerCase().normalize("NFD").replace(/\p{Mn}/gu, "");
}

const escapar = (t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const MARCAS_RE = MARCAS_PERSONA_CAMPO.map(
  (m) => new RegExp(`(?<![\\p{L}\\p{N}])${escapar(normalizar(m))}(?![\\p{L}\\p{N}])`, "u"),
);

// Barrera común a la nota y a cada nombre de foto: `null` o un código fijo (nunca el texto).
function barrera(texto) {
  if (REFERENCIA_RE.test(texto) || LOCALIZADOR_RE.test(texto)) return "referencia";
  const pajar = normalizar(texto);
  if (PALABRAS_VETADAS.some((p) => pajar.includes(normalizar(p)))) return "vetada";
  if (DNI_RE.test(texto)) return "dni";
  if (CORREO_RE.test(texto)) return "correo";
  if (SOCIEDAD_RE.test(texto)) return "sociedad";
  if (MARCAS_RE.some((r) => r.test(pajar))) return "marca";
  return null;
}

export function notaCampoProblema(nota) {
  if (typeof nota !== "string" || nota.trim() === "") return "vacia";
  if (nota.length > MAX_NOTA_CAMPO) return "larga";
  return barrera(nota);
}

export function fotosProblema(fotos) {
  if (!Array.isArray(fotos) || fotos.length < 1 || fotos.length > MAX_FOTOS) return "lista";
  for (const f of fotos) {
    if (typeof f !== "string" || !FOTO_RE.test(f)) return "nombre";
    if (barrera(f) !== null) return "barrera";
  }
  return null;
}

const diasDelMes = (a, m) => new Date(Date.UTC(a, m, 0)).getUTCDate();

// Interpreta `comprobado_en`. `null` si no tiene la forma; `{mes, utcMs}` si la tiene y es una
// fecha real; `{mes: null}` si tiene la forma pero no es una fecha real (fecha no válida).
export function leerFecha(texto) {
  if (typeof texto !== "string") return null;
  const m = FECHA_RE.exec(texto);
  if (m === null) return null;
  const [a, mes, d, h, mi, s] = m.slice(1, 7).map(Number);
  let desfase = 0;
  let real = mes >= 1 && mes <= 12 && d >= 1 && d <= diasDelMes(a, mes) && h < 24 && mi < 60 && s < 60;
  if (m[7] !== "Z") {
    const sh = Number(m[7].slice(1, 3));
    const sm = Number(m[7].slice(4, 6));
    if (sh > 23 || sm > 59) real = false;
    desfase = (m[7][0] === "-" ? -1 : 1) * (sh * 60 + sm) * 60000;
  }
  if (!real) return { mes: null, utcMs: NaN };
  return { mes: texto.slice(0, 7), utcMs: Date.UTC(a, mes - 1, d, h, mi, s) - desfase };
}

// Valida el cuerpo. `{error}` con el código fijo de la API, o `{valor}` limpio.
export function validarCuerpoCampo(obj, ahoraMs) {
  const malo = { error: "peticion_no_valida" };
  if (obj === null || typeof obj !== "object" || Array.isArray(obj)) return malo;
  if (!Object.keys(obj).every((c) => CLAVES_CUERPO_CAMPO.includes(c))) return malo;
  for (const c of ["municipio", "coleccion", "id", "huella", "resultado", "comprobado_en"]) {
    if (!Object.hasOwn(obj, c)) return malo;
  }
  if (!esIne(obj.municipio)) return malo;
  if (typeof obj.coleccion !== "string" || !Object.hasOwn(COLECCIONES_CAMPO, obj.coleccion)) return malo;
  if (typeof obj.id !== "string" || !COLECCIONES_CAMPO[obj.coleccion].idRe.test(obj.id)) return malo;
  if (!esHuella(obj.huella)) return malo;
  if (typeof obj.resultado !== "string" || !RESULTADOS.includes(obj.resultado)) return malo;
  const fecha = leerFecha(obj.comprobado_en);
  if (fecha === null) return malo;
  if (Object.hasOwn(obj, "nota") && typeof obj.nota !== "string") return malo;
  if (fecha.mes === null || fecha.utcMs < INICIO_MS || fecha.utcMs > ahoraMs + DIA_MS) {
    return { error: "fecha_no_valida" };
  }
  const tieneNota = Object.hasOwn(obj, "nota");
  if (tieneNota && notaCampoProblema(obj.nota) !== null) return { error: "nota_no_valida" };
  const tieneFotos = Object.hasOwn(obj, "fotos");
  if (tieneFotos && fotosProblema(obj.fotos) !== null) return { error: "fotos_no_validas" };
  return {
    valor: {
      municipio: obj.municipio,
      coleccion: obj.coleccion,
      id: obj.id,
      sha: obj.huella,
      resultado: obj.resultado,
      comprobado_en: obj.comprobado_en,
      mes: fecha.mes,
      nota: tieneNota ? obj.nota : undefined,
      fotos: tieneFotos ? obj.fotos : undefined,
    },
  };
}

export function claveCampo({ municipio, coleccion, id, alias, compacto, registroId }) {
  return `${PREFIJO_CAMPO}/${municipio}/${coleccion}/${id}/${alias}/${compacto}-${registroId}.json`;
}

const aIso = (c) =>
  `${c.slice(0, 4)}-${c.slice(4, 6)}-${c.slice(6, 8)}T${c.slice(9, 11)}:${c.slice(11, 13)}:${c.slice(13, 15)}Z`;

// Objeto de la lista de R2 → entrada, o `null` si la clave o los metadatos no son de un registro.
export function entradaCampoDe(objeto) {
  const m = typeof objeto?.key === "string" ? CLAVE_RE.exec(objeto.key) : null;
  const meta = objeto?.customMetadata;
  if (m === null || meta === undefined || meta === null) return null;
  if (!COLECCIONES_CAMPO[m[2]].idRe.test(m[3])) return null;
  if (!RESULTADOS.includes(meta.resultado) || !esHuella(meta.sha)) return null;
  if (typeof meta.mes !== "string" || !MES_RE.test(meta.mes)) return null;
  if (typeof meta.fotos !== "string" || !/^[0-9]{1,2}$/.test(meta.fotos)) return null;
  return {
    municipio: m[1],
    coleccion: m[2],
    id: m[3],
    alias: m[4],
    registrado_en: aIso(m[5]),
    registro_id: m[6],
    resultado: meta.resultado,
    sha: meta.sha,
    mes: meta.mes,
    fotos: Number(meta.fotos),
  };
}

const persona = (e) => e.alias.toLowerCase();
const orden = (a, b) => {
  const x = a.registrado_en + "-" + a.registro_id;
  const y = b.registrado_en + "-" + b.registro_id;
  return x < y ? -1 : x > y ? 1 : 0;
};
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

// El último registro por (revisora, colección, id), sin distinguir mayúsculas del alias.
// Con `soloPersona` (alias en minúsculas), solo los de esa persona. Salen ordenados por
// colección, id y alias.
export function ultimosPorPersonaYElemento(entradas, soloPersona) {
  const mapa = new Map();
  for (const e of entradas) {
    if (soloPersona !== undefined && persona(e) !== soloPersona) continue;
    const k = `${persona(e)}\u0000${e.coleccion}\u0000${e.id}`;
    const previo = mapa.get(k);
    if (previo === undefined || orden(previo, e) < 0) mapa.set(k, e);
  }
  return [...mapa.values()].sort(
    (a, b) => cmp(a.coleccion, b.coleccion) || cmp(a.id, b.id) || cmp(persona(a), persona(b)),
  );
}

// Historia #943 (ADR 0164): mezcla las comprobaciones propias de R2 (`directos`, ya la última por
// elemento) con las copias trasladadas de la misma persona. `trasladosPor`: lista de `campo` de
// `validarTraslados` (Map<"colección|id", Map<persona, virtual>>) y sus `raices`; `shaDe(coleccion,
// id)`: la huella del índice. Gana la más reciente por `registrado_en`; en empate, la directa si es
// vigente y si no, la copia. La raíz de una copia no se lista. Sin copias, devuelve `directos`.
export function conTrasladosCampo(directos, trasladosPor, persona, shaDe) {
  const copias = new Map();
  const raices = new Set();
  for (const t of trasladosPor) {
    for (const r of t.raices) raices.add(r);
    for (const [clave, personas] of t.campo) {
      const c = personas.get(persona);
      if (c !== undefined) copias.set(clave, c);
    }
  }
  if (copias.size === 0) return directos;
  const mapa = new Map();
  for (const e of directos) {
    const clave = `${e.coleccion}|${e.id}`;
    const esRaiz = raices.has(`campo|${e.coleccion}|${e.id}|${persona}|${e.registrado_en}`);
    if (esRaiz && !copias.has(clave)) continue;
    mapa.set(clave, e);
  }
  for (const [clave, copia] of copias) {
    mapa.set(clave, efectiva(mapa.get(clave), copia, shaDe(copia.coleccion, copia.id), (e) => e.registrado_en));
  }
  return [...mapa.values()].sort(
    (a, b) => cmp(a.coleccion, b.coleccion) || cmp(a.id, b.id) || cmp(persona_(a), persona_(b)),
  );
}
const persona_ = (e) => e.alias.toLowerCase();

// Historia #944 (ADR 0164): para la exportación, quita de `directos` (la última por persona y
// elemento, de todas las personas) las que una copia trasladada de la misma persona sobre el mismo
// elemento sustituye como efectiva: ya están en `curated/` por el traslado. La raíz de una copia
// sobre otro id (el de origen) se queda y cuenta como hoy. Sin copias, devuelve `directos`.
export function sinSustituidasPorCopia(directos, trasladosPor, shaDe) {
  const copias = new Map();
  for (const t of trasladosPor) {
    for (const [clave, personas] of t.campo) {
      for (const [p, c] of personas) copias.set(`${p}\u0000${clave}`, c);
    }
  }
  if (copias.size === 0) return directos;
  return directos.filter((e) => {
    const copia = copias.get(`${persona_(e)}\u0000${e.coleccion}|${e.id}`);
    if (copia === undefined) return true;
    return efectiva(e, copia, shaDe(e.coleccion, e.id), (x) => x.registrado_en) !== copia;
  });
}

// Historia #1078: las copias de tanda (`deTanda`) que son la efectiva de su persona y elemento
// frente a la última directa. Para emitir sus raíces con `raices_tanda=1`. `[[copia, directa]]`.
export function copiasDeTandaEfectivas(directos, trasladosPor, shaDe) {
  const porClave = new Map();
  for (const e of directos) porClave.set(`${persona_(e)}\u0000${e.coleccion}|${e.id}`, e);
  const salen = [];
  for (const t of trasladosPor) {
    for (const [clave, personas] of t.campo) {
      for (const [p, c] of personas) {
        if (c.deTanda !== true) continue;
        const e = porClave.get(`${p}\u0000${clave}`);
        if (e === undefined || efectiva(e, c, shaDe(c.coleccion, c.id), (x) => x.registrado_en) === c) salen.push(c);
      }
    }
  }
  return salen;
}
