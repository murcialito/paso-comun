// Cruces de cauce del backoffice (historia #1010, hija C de #1006). Módulo puro: sin DOM, sin red y
// sin globales del navegador. La única fuente es `cruces_cauce_backoffice@1`
// (`<ine>/cauces.json`, lo produce la hija B). Aquí no se mide nada: fracción y metros ya vienen
// calculados. Toda validación devuelve `{ ok: false }` sin motivo: los mensajes son fijos.

import { TRAMO_RE } from "./paquete-indicio.js";

export const ESQUEMA_CAUCES = "cruces_cauce_backoffice@1";
export const NOMBRE_FICHERO_CAUCES = "cauces.json";

// Listas blancas exactas en todos los niveles: una clave nueva hace que el documento no valga.
export const CLAVES_CAUCES = Object.freeze({
  documento: Object.freeze(["esquema", "municipio", "metodo", "umbrales", "capa", "tramos"]),
  umbrales: Object.freeze(["fraccion_minima", "metros_minimos", "validados"]),
  capa: Object.freeze(["sha256", "fecha_descarga"]),
  tramo: Object.freeze(["tramo_id", "fraccion", "metros_dentro", "longitud_m", "cauce"]),
});

const SHA_RE = /^[0-9a-f]{64}$/;
const FECHA_RE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;
const CAUCE_MAXIMO = 120;

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const esTexto = (x) => typeof x === "string";
const esNumero = (x) => typeof x === "number" && Number.isFinite(x);
const mismasClaves = (obj, claves) => {
  const propias = Object.keys(obj);
  return propias.length === claves.length && claves.every((c) => Object.hasOwn(obj, c));
};
const dosDecimales = (x) => Math.abs(x * 100 - Math.round(x * 100)) < 1e-9;

export const rutaCauces = (base, municipio) => `${base}${municipio}/${NOMBRE_FICHERO_CAUCES}`;

function tramoValido(t) {
  return (
    esObjeto(t) &&
    mismasClaves(t, CLAVES_CAUCES.tramo) &&
    esTexto(t.tramo_id) &&
    TRAMO_RE.test(t.tramo_id) &&
    esNumero(t.fraccion) &&
    t.fraccion >= 0 &&
    t.fraccion <= 1 &&
    dosDecimales(t.fraccion) &&
    Number.isInteger(t.metros_dentro) &&
    t.metros_dentro >= 0 &&
    Number.isInteger(t.longitud_m) &&
    t.longitud_m >= 0 &&
    t.metros_dentro <= t.longitud_m &&
    (t.cauce === null || (esTexto(t.cauce) && t.cauce.length >= 1 && t.cauce.length <= CAUCE_MAXIMO))
  );
}

// `{ ok: true, doc }` si el documento cumple la lista blanca y es del municipio pedido; `{ ok: false }` si no.
export function validarCauces(json, municipio) {
  try {
    if (!esObjeto(json) || !mismasClaves(json, CLAVES_CAUCES.documento)) return { ok: false };
    if (json.esquema !== ESQUEMA_CAUCES || json.municipio !== municipio) return { ok: false };
    if (!esTexto(json.metodo) || json.metodo === "") return { ok: false };
    const u = json.umbrales;
    if (!esObjeto(u) || !mismasClaves(u, CLAVES_CAUCES.umbrales)) return { ok: false };
    if (!esNumero(u.fraccion_minima) || !esNumero(u.metros_minimos) || typeof u.validados !== "boolean") return { ok: false };
    const c = json.capa;
    if (!esObjeto(c) || !mismasClaves(c, CLAVES_CAUCES.capa)) return { ok: false };
    if (!esTexto(c.sha256) || !SHA_RE.test(c.sha256) || !esTexto(c.fecha_descarga) || !FECHA_RE.test(c.fecha_descarga)) return { ok: false };
    if (!Array.isArray(json.tramos) || json.tramos.length === 0 || !json.tramos.every(tramoValido)) return { ok: false };
    if (new Set(json.tramos.map((t) => t.tramo_id)).size !== json.tramos.length) return { ok: false };
    return { ok: true, doc: json };
  } catch {
    return { ok: false };
  }
}

// Mapa tramo_id → datos, para la partición de la cola y la sección de la ficha.
export function tramosCruceCauce(doc) {
  return new Map(
    doc.tramos.map((t) => [t.tramo_id, { fraccion: t.fraccion, metrosDentro: t.metros_dentro, longitudM: t.longitud_m, cauce: t.cauce }]),
  );
}

// Pide `cauces.json`. `ausente` (404 o sin respuesta): sin señal y sin error. `invalido`: el
// fichero llegó pero no vale o es de otro municipio, o la petición falló de otro modo.
export async function cargarCauces(pedir, base, municipio) {
  let respuesta;
  try {
    respuesta = await pedir(rutaCauces(base, municipio));
  } catch {
    return { estado: "invalido", cauces: null };
  }
  if (!respuesta || respuesta.status === 404) return { estado: "ausente", cauces: null };
  if (!respuesta.ok) return { estado: "invalido", cauces: null };
  let json;
  try {
    json = await respuesta.json();
  } catch {
    return { estado: "invalido", cauces: null };
  }
  const v = validarCauces(json, municipio);
  return v.ok ? { estado: "ok", cauces: tramosCruceCauce(v.doc) } : { estado: "invalido", cauces: null };
}
