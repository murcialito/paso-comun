// Comprobación de campo de la ficha (historia #657, ADR 0123 §5). Puro: sin DOM ni red.
//
// Valida antes de enviar solo lo que no exige conocer las reglas de contenido: resultado elegido,
// fecha real, tope de la nota y forma de los nombres de foto. El contenido de la nota y de los
// nombres lo decide solo el Worker (`422 nota_no_valida`, `422 fotos_no_validas`); aquí no se copia
// su lista de palabras (lección de #464). Los motivos son claves de `TEXTOS_CAMPO`.

export const RUTA_CAMPO = "/api/campo/registros";
export const rutaMisRegistrosCampo = (municipio) => `/api/campo/mis-registros?municipio=${municipio}`;

export const MAX_NOTA_CAMPO = 1000;
export const MAX_FOTOS = 10;
export const RESULTADOS_CAMPO = Object.freeze(["comprobado_en_campo", "no_comprobable"]);
export const COLECCIONES = Object.freeze(["candidatos", "indicios"]);
// Mismo patrón que `PHOTO_NAME_RE` de `domain/field_check.py` (lo repite `src/campo.js` del Worker).
export const FOTO_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.(jpe?g|png|heic)$/i;
const FECHA_RE = /^(\d{4})-(\d{2})-(\d{2})$/;
const MES_RE = /^20[0-9]{2}-(0[1-9]|1[0-2])$/;

const dos = (n) => String(n).padStart(2, "0");

// Día de hoy del navegador, «AAAA-MM-DD» (con los componentes locales, no los UTC).
export function fechaDeHoy(ahora) {
  return `${ahora.getFullYear()}-${dos(ahora.getMonth() + 1)}-${dos(ahora.getDate())}`;
}

// `{a, m, d}` si es un día real del calendario; `null` si no.
export function leerDia(texto) {
  const r = typeof texto === "string" ? FECHA_RE.exec(texto) : null;
  if (r === null) return null;
  const [a, m, d] = r.slice(1).map(Number);
  const f = new Date(Date.UTC(a, m - 1, d));
  if (f.getUTCFullYear() !== a || f.getUTCMonth() !== m - 1 || f.getUTCDate() !== d) return null;
  return { a, m, d };
}

// Desfase de la zona en minutos al este de UTC (como `-getTimezoneOffset()`) → «+01:00», «Z».
export function desfaseTexto(minutosAlEste) {
  if (minutosAlEste === 0) return "Z";
  const abs = Math.abs(minutosAlEste);
  return `${minutosAlEste < 0 ? "-" : "+"}${dos(Math.floor(abs / 60))}:${dos(abs % 60)}`;
}

// `comprobado_en` de la API: el día a las 12:00:00 con el desfase del navegador. `null` si el día
// no es real.
export function comprobadoEn(dia, minutosAlEste) {
  const f = leerDia(dia);
  if (f === null) return null;
  return `${dia}T12:00:00${desfaseTexto(minutosAlEste)}`;
}

// Nombres de foto de un cuadro de texto: uno por línea, sin espacios ni líneas vacías.
export function leerFotos(texto) {
  return String(texto ?? "")
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l !== "");
}

// `{ok: true, peticion}` (el cuerpo cerrado de la API) o `{ok: false, motivo}` (clave de
// `TEXTOS_CAMPO`: falta_resultado, fecha_no_valida, nota_larga, fotos_muchas, fotos_nombre).
export function prepararComprobacion({
  resultado,
  fecha,
  nota,
  fotos,
  municipio,
  coleccion,
  id,
  huella,
  minutosAlEste,
}) {
  if (!RESULTADOS_CAMPO.includes(resultado)) return { ok: false, motivo: "falta_resultado" };
  const comprobado = comprobadoEn(fecha, minutosAlEste);
  if (comprobado === null) return { ok: false, motivo: "fecha_no_valida" };
  const textoNota = typeof nota === "string" ? nota.trim() : "";
  if (textoNota.length > MAX_NOTA_CAMPO) return { ok: false, motivo: "nota_larga" };
  const nombres = leerFotos(fotos);
  if (nombres.length > MAX_FOTOS) return { ok: false, motivo: "fotos_muchas" };
  if (!nombres.every((n) => FOTO_RE.test(n))) return { ok: false, motivo: "fotos_nombre" };
  const peticion = { municipio, coleccion, id, huella, resultado, comprobado_en: comprobado };
  if (textoNota !== "") peticion.nota = textoNota;
  if (nombres.length > 0) peticion.fotos = nombres;
  return { ok: true, peticion };
}

// Clave de `TEXTOS_CAMPO` para una respuesta de error de la API. Nunca repite lo recibido: el
// texto es siempre uno fijo por código.
export function claveDeErrorCampo(estado, codigo) {
  if (estado === 403) return "error_sin_permiso";
  if (estado === 409 && codigo === "huella_caducada") return "error_huella_caducada";
  if (estado === 409 && codigo === "conflicto") return "error_conflicto";
  if (estado === 422 && codigo === "nota_no_valida") return "error_nota_no_valida";
  if (estado === 422 && codigo === "fotos_no_validas") return "error_fotos_no_validas";
  if (estado === 422 && codigo === "fecha_no_valida") return "error_fecha_no_valida";
  return "error_general";
}

export const claveDeElemento = (coleccion, id) => `${coleccion}\u0000${id}`;

// `mis_registros_campo@1` → `Map` de «colección + id» a `{resultado, mes, vigente}`, o `null` si no
// se pudo leer o no tiene la forma esperada. Solo se leen esos tres campos: nunca nota ni fotos.
export function validarMisRegistrosCampo(json, municipio) {
  if (json === null || typeof json !== "object" || Array.isArray(json)) return null;
  if (json.esquema !== "mis_registros_campo@1" || json.municipio !== municipio) return null;
  if (!Array.isArray(json.registros)) return null;
  const mapa = new Map();
  for (const r of json.registros) {
    if (r === null || typeof r !== "object") return null;
    if (!COLECCIONES.includes(r.coleccion) || typeof r.id !== "string") return null;
    if (!RESULTADOS_CAMPO.includes(r.resultado)) return null;
    if (typeof r.mes !== "string" || !MES_RE.test(r.mes)) return null;
    if (typeof r.vigente !== "boolean") return null;
    mapa.set(claveDeElemento(r.coleccion, r.id), { resultado: r.resultado, mes: r.mes, vigente: r.vigente });
  }
  return mapa;
}
