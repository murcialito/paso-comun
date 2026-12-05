// Contrato `aviso_uso@1` del aviso de uso «aquí se pasaba» (historia #498, ADR 0098).
//
// Fuente única del contrato: el formulario (#499) y la moderación (#500) lo leen de aquí. Todos
// los campos son cerrados: ni texto libre, ni punto, ni coordenadas. Como `validarAviso`,
// `validarAvisoUso` solo dice si el envío vale, nunca por qué no, y el aviso que devuelve se
// reconstruye con valores validados (no se copia lo recibido).

import { CONTRATO } from "./contrato.js";

// Avisos de uso por origen, tramo y día. Valor inicial no validado; es una constante y no una
// variable de `[vars]` para no tocar `wrangler.toml` (ADR 0098).
export const LIMITE_USO_TRAMO_DIA = 1;

export const CONTRATO_USO = Object.freeze({
  version: "aviso_uso@1",
  obligatorias: Object.freeze([
    "contrato",
    "municipio",
    "capa",
    "trail_public_id",
    "decada_desde",
    "decada_hasta",
    "modo",
    "estado_actual",
    "fotos",
    "mayor_14",
    "consentimiento_cita",
    "turnstile",
  ]),
  opcionales: Object.freeze(["correo"]),
  capas: CONTRATO.capas,
  municipio_re: CONTRATO.municipio_re,
  trail_public_id_re: CONTRATO.trail_public_id_re,
  decada_minima: 1900,
  margen_decada_horas: CONTRATO.margen_mes_horas,
  modos: Object.freeze(["a_pie", "bici", "caballo", "ganado", "vehiculo"]),
  modo_max: 5,
  estados: Object.freeze(["valla", "cancela", "cartel", "cultivo", "nada", "no_se"]),
  estados_solos: Object.freeze(["nada", "no_se"]),
  estado_max: 4,
  roles_foto: Object.freeze(["antes", "ahora"]),
  turnstile_max: CONTRATO.turnstile_max,
  correo_max: CONTRATO.correo_max,
  correo_re: CONTRATO.correo_re,
  partes: Object.freeze({ aviso: 1, foto_min: 0, foto_max: 2 }),
  tope_aviso_bytes: CONTRATO.tope_aviso_bytes,
  tope_foto_bytes: CONTRATO.tope_foto_bytes,
  lado_max_px: CONTRATO.lado_max_px,
  limite_tramo_dia: LIMITE_USO_TRAMO_DIA,
});

const MUNICIPIO_RE = new RegExp(CONTRATO_USO.municipio_re);
const TRAIL_RE = new RegExp(CONTRATO_USO.trail_public_id_re);
const CORREO_RE = new RegExp(CONTRATO_USO.correo_re);
const ASCII_IMPRIMIBLE_RE = /^[\x21-\x7e]+$/;
const PERMITIDAS = new Set([...CONTRATO_USO.obligatorias, ...CONTRATO_USO.opcionales]);

const NO = Object.freeze({ ok: false });

function esObjetoPlano(valor) {
  return (
    typeof valor === "object" &&
    valor !== null &&
    !Array.isArray(valor) &&
    Object.getPrototypeOf(valor) === Object.prototype
  );
}

// Década actual con el mismo margen de 14 h que el mes de visita de `aviso@1`.
export function decadaActual(ahora) {
  const limite = new Date(ahora.getTime() + CONTRATO_USO.margen_decada_horas * 3_600_000);
  return Math.floor(limite.getUTCFullYear() / 10) * 10;
}

function decadaValida(valor, ahora) {
  return (
    Number.isInteger(valor) &&
    valor % 10 === 0 &&
    valor >= CONTRATO_USO.decada_minima &&
    valor <= decadaActual(ahora)
  );
}

// Lista de 1 a `maximo` valores distintos de `cerrados`, devuelta en el orden de `cerrados`; o
// `null` si no vale.
function listaCerrada(valor, cerrados, maximo) {
  if (!Array.isArray(valor) || valor.length < 1 || valor.length > maximo) return null;
  if (valor.some((v) => typeof v !== "string" || !cerrados.includes(v))) return null;
  if (new Set(valor).size !== valor.length) return null;
  return cerrados.filter((v) => valor.includes(v));
}

function correoValido(correo) {
  return (
    typeof correo === "string" &&
    correo.length <= CONTRATO_USO.correo_max &&
    ASCII_IMPRIMIBLE_RE.test(correo) &&
    CORREO_RE.test(correo)
  );
}

// `objeto` es el JSON ya leído de la parte `aviso`; `ahora`, el reloj inyectado.
// Devuelve `{ok: true, aviso, turnstile, correo}` o `{ok: false}` sin motivo. `aviso.fotos` es
// la lista de roles, en el orden de las partes `foto` del cuerpo.
export function validarAvisoUso(objeto, ahora) {
  if (!esObjetoPlano(objeto)) return NO;
  const claves = Object.keys(objeto);
  if (claves.some((clave) => !PERMITIDAS.has(clave))) return NO;
  if (CONTRATO_USO.obligatorias.some((clave) => !Object.hasOwn(objeto, clave))) return NO;
  const o = objeto;
  if (o.contrato !== CONTRATO_USO.version) return NO;
  if (typeof o.municipio !== "string" || !MUNICIPIO_RE.test(o.municipio)) return NO;
  if (!CONTRATO_USO.capas.includes(o.capa)) return NO;
  if (typeof o.trail_public_id !== "string" || !TRAIL_RE.test(o.trail_public_id)) return NO;
  if (!decadaValida(o.decada_desde, ahora) || !decadaValida(o.decada_hasta, ahora)) return NO;
  if (o.decada_desde > o.decada_hasta) return NO;
  const modo = listaCerrada(o.modo, CONTRATO_USO.modos, CONTRATO_USO.modo_max);
  if (modo === null) return NO;
  const estado = listaCerrada(o.estado_actual, CONTRATO_USO.estados, CONTRATO_USO.estado_max);
  if (estado === null) return NO;
  if (estado.length > 1 && estado.some((e) => CONTRATO_USO.estados_solos.includes(e))) return NO;
  if (!Array.isArray(o.fotos) || o.fotos.length > CONTRATO_USO.partes.foto_max) return NO;
  if (o.fotos.some((rol) => typeof rol !== "string" || !CONTRATO_USO.roles_foto.includes(rol))) {
    return NO;
  }
  if (o.mayor_14 !== true) return NO;
  if (typeof o.consentimiento_cita !== "boolean") return NO;
  if (typeof o.turnstile !== "string") return NO;
  if (o.turnstile.length < 1 || o.turnstile.length > CONTRATO_USO.turnstile_max) return NO;
  if (Object.hasOwn(o, "correo") && !correoValido(o.correo)) return NO;
  const aviso = Object.freeze({
    contrato: CONTRATO_USO.version,
    municipio: o.municipio,
    capa: o.capa,
    trail_public_id: o.trail_public_id,
    decada_desde: o.decada_desde,
    decada_hasta: o.decada_hasta,
    modo: Object.freeze(modo),
    estado_actual: Object.freeze(estado),
    fotos: Object.freeze([...o.fotos]),
    mayor_14: true,
    consentimiento_cita: o.consentimiento_cita,
  });
  return {
    ok: true,
    aviso,
    turnstile: o.turnstile,
    correo: Object.hasOwn(o, "correo") ? o.correo : null,
  };
}
