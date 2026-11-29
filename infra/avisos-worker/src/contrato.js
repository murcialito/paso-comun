// Contrato `aviso@1` del envío de un aviso con foto (historia #368, ADR 0073).
//
// Es la fuente única del contrato: el formulario del visor (#369), el dominio (#367) y la
// herramienta de moderación (#370) lo leen de aquí. Ningún valor recibido se repite hacia
// fuera: `validarAviso` solo dice si el envío vale, nunca por qué no.

export const ALFABETO_CODIGO = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
export const CODIGO_RE = /^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$/;

export const CONTRATO = Object.freeze({
  version: "aviso@1",
  obligatorias: Object.freeze([
    "contrato",
    "municipio",
    "capa",
    "trail_public_id",
    "sentido",
    "mes_visita",
    "mayor_14",
    "turnstile",
  ]),
  opcionales: Object.freeze(["correo", "punto"]),
  capas: Object.freeze(["discrepancias", "candidatos"]),
  sentidos: Object.freeze(["confirma", "desmiente", "no_concluyente"]),
  municipio_re: "^[0-9]{5}$",
  trail_public_id_re: "^[0-9a-f]{16}(-[1-9][0-9]*)?$",
  mes_re: "^[0-9]{4}-(0[1-9]|1[0-2])$",
  mes_minimo: "2000-01",
  margen_mes_horas: 14,
  turnstile_max: 2048,
  correo_max: 254,
  correo_re: "^[^\\s@]{1,64}@[^\\s@]+\\.[^\\s@]+$",
  punto: Object.freeze({ lon_min: -19, lon_max: 5, lat_min: 27, lat_max: 44.5, decimales: 6 }),
  partes: Object.freeze({ aviso: 1, foto_min: 1, foto_max: 2 }),
  tope_aviso_bytes: 4096,
  tope_foto_bytes: 1_000_000,
  lado_max_px: 1600,
  codigo_alfabeto: ALFABETO_CODIGO,
  codigo_re: CODIGO_RE.source,
});

const MUNICIPIO_RE = new RegExp(CONTRATO.municipio_re);
const TRAIL_RE = new RegExp(CONTRATO.trail_public_id_re);
const MES_RE = new RegExp(CONTRATO.mes_re);
const CORREO_RE = new RegExp(CONTRATO.correo_re);
const ASCII_IMPRIMIBLE_RE = /^[\x21-\x7e]+$/;
const PERMITIDAS = new Set([...CONTRATO.obligatorias, ...CONTRATO.opcionales]);

const NO = Object.freeze({ ok: false });

function esObjetoPlano(valor) {
  return (
    typeof valor === "object" &&
    valor !== null &&
    !Array.isArray(valor) &&
    Object.getPrototypeOf(valor) === Object.prototype
  );
}

function mesMaximo(ahora) {
  const limite = new Date(ahora.getTime() + CONTRATO.margen_mes_horas * 3_600_000);
  const mes = String(limite.getUTCMonth() + 1).padStart(2, "0");
  return `${limite.getUTCFullYear()}-${mes}`;
}

function redondear(valor) {
  const factor = 10 ** CONTRATO.punto.decimales;
  return Math.round(valor * factor) / factor;
}

function puntoValido(punto) {
  if (!Array.isArray(punto) || punto.length !== 2) return false;
  const [lon, lat] = punto;
  if (typeof lon !== "number" || typeof lat !== "number") return false;
  if (!Number.isFinite(lon) || !Number.isFinite(lat)) return false;
  const p = CONTRATO.punto;
  return lon >= p.lon_min && lon <= p.lon_max && lat >= p.lat_min && lat <= p.lat_max;
}

function correoValido(correo) {
  return (
    typeof correo === "string" &&
    correo.length <= CONTRATO.correo_max &&
    ASCII_IMPRIMIBLE_RE.test(correo) &&
    CORREO_RE.test(correo)
  );
}

// `objeto` es el JSON ya leído de la parte `aviso`; `ahora`, el reloj inyectado.
// Devuelve `{ok: true, aviso, turnstile, correo}` o `{ok: false}` sin motivo.
export function validarAviso(objeto, ahora) {
  if (!esObjetoPlano(objeto)) return NO;
  const claves = Object.keys(objeto);
  if (claves.some((clave) => !PERMITIDAS.has(clave))) return NO;
  if (CONTRATO.obligatorias.some((clave) => !Object.hasOwn(objeto, clave))) return NO;
  const o = objeto;
  if (o.contrato !== CONTRATO.version) return NO;
  if (typeof o.municipio !== "string" || !MUNICIPIO_RE.test(o.municipio)) return NO;
  if (!CONTRATO.capas.includes(o.capa)) return NO;
  if (typeof o.trail_public_id !== "string" || !TRAIL_RE.test(o.trail_public_id)) return NO;
  if (!CONTRATO.sentidos.includes(o.sentido)) return NO;
  if (typeof o.mes_visita !== "string" || !MES_RE.test(o.mes_visita)) return NO;
  if (o.mes_visita < CONTRATO.mes_minimo || o.mes_visita > mesMaximo(ahora)) return NO;
  if (o.mayor_14 !== true) return NO;
  if (typeof o.turnstile !== "string") return NO;
  if (o.turnstile.length < 1 || o.turnstile.length > CONTRATO.turnstile_max) return NO;
  if (Object.hasOwn(o, "correo") && !correoValido(o.correo)) return NO;
  if (Object.hasOwn(o, "punto") && !puntoValido(o.punto)) return NO;
  const aviso = Object.freeze({
    contrato: o.contrato,
    municipio: o.municipio,
    capa: o.capa,
    trail_public_id: o.trail_public_id,
    sentido: o.sentido,
    mes_visita: o.mes_visita,
    mayor_14: true,
    punto: Object.hasOwn(o, "punto") ? [redondear(o.punto[0]), redondear(o.punto[1])] : null,
  });
  return {
    ok: true,
    aviso,
    turnstile: o.turnstile,
    correo: Object.hasOwn(o, "correo") ? o.correo : null,
  };
}

// Código de aviso: 12 caracteres Crockford base32 en tres grupos (60 bits). `aleatorio(n)`
// devuelve n bytes; `byte & 31` no tiene sesgo porque 32 divide a 256.
export function generarCodigo(aleatorio) {
  const bytes = aleatorio(12);
  let texto = "";
  for (let i = 0; i < 12; i += 1) {
    if (i === 4 || i === 8) texto += "-";
    texto += ALFABETO_CODIGO[bytes[i] & 31];
  }
  return texto;
}
