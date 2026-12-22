// Cruces con infraestructura del backoffice (historia #747, hija de #737). Módulo puro: sin DOM,
// sin red y sin globales del navegador.
//
// La única fuente es `cruces_backoffice@2` (`<ine>/cruces.json`, lo coloca el armado de #746). Aquí
// no se mide ni se reproyecta nada: los km y los metros ya vienen en metros enteros y el punto en
// EPSG:4326 (lon, lat). Toda validación devuelve `{ ok: false }` sin motivo: los mensajes de error
// son fijos y nunca repiten un valor leído.

import { enlacesExternos } from "./enlaces-externos.js";
import { enlaceFichaIndicio, TRAMO_RE } from "./paquete-indicio.js";

export const ESQUEMA_CRUCES = "cruces_backoffice@2";
export const NOMBRE_FICHERO_CRUCES = "cruces.json";

// Listas cerradas de claves (lista blanca de `indicio_crossings_problems` de #746): una clave nueva
// hace que el documento no valga hasta que se pinte.
export const CLAVES_CRUCES = Object.freeze({
  documento: Object.freeze(["esquema", "municipio", "nombre_municipio", "regla", "cruces"]),
  regla: Object.freeze(["metodo", "umbral_m", "umbral_red_ign_m", "clases_planeamiento"]),
  cruce: Object.freeze(["indicio", "origen", "via", "km", "metros", "punto", "tramos"]),
});

// Lista cerrada de orígenes (#852). Un origen desconocido hace que el documento no valga.
export const ORIGENES_CRUCES = Object.freeze(["planeamiento", "red_ign"]);

const MUNICIPIO_RE = /^[0-9]{5}$/;

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const esTexto = (x) => typeof x === "string";
const esNumero = (x) => typeof x === "number" && Number.isFinite(x);
const esEntero = (x) => Number.isInteger(x);
const mismasClaves = (obj, claves) => {
  const propias = Object.keys(obj);
  return propias.length === claves.length && claves.every((c) => Object.hasOwn(obj, c));
};

export const rutaCruces = (base, municipio) => `${base}${municipio}/${NOMBRE_FICHERO_CRUCES}`;

// Enlace a la página de cruces del municipio (la página es `cruces.html`).
export function enlacePaginaCruces(municipio) {
  return `/cruces?${new URLSearchParams({ municipio }).toString()}`;
}

// `busqueda` es `location.search`. Nada se pide si esto no vale.
export function validarParametrosCruces(busqueda) {
  let parametros;
  try {
    parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  } catch {
    return { ok: false };
  }
  const municipios = parametros.getAll("municipio");
  if (municipios.length !== 1 || !MUNICIPIO_RE.test(municipios[0])) return { ok: false };
  return { ok: true, municipio: municipios[0] };
}

function kmValido(km) {
  return (
    Array.isArray(km) &&
    km.every((par) => Array.isArray(par) && par.length === 2 && esEntero(par[0]) && esEntero(par[1]) && par[0] >= 0 && par[0] < par[1])
  );
}

function cruceValido(c) {
  return (
    esObjeto(c) &&
    mismasClaves(c, CLAVES_CRUCES.cruce) &&
    esTexto(c.indicio) &&
    TRAMO_RE.test(c.indicio) &&
    ORIGENES_CRUCES.includes(c.origen) &&
    (c.via === null || esTexto(c.via)) &&
    kmValido(c.km) &&
    esEntero(c.metros) &&
    c.metros >= 1 &&
    Array.isArray(c.punto) &&
    c.punto.length === 2 &&
    c.punto.every(esNumero) &&
    Array.isArray(c.tramos) &&
    c.tramos.every((t) => esTexto(t) && TRAMO_RE.test(t))
  );
}

// `{ ok: true, doc }` si el documento tiene el esquema, las claves cerradas, el municipio pedido y
// los ids con su forma; `{ ok: false }` si no.
export function validarCruces(json, municipio) {
  try {
    if (!esObjeto(json) || !mismasClaves(json, CLAVES_CRUCES.documento)) return { ok: false };
    if (json.esquema !== ESQUEMA_CRUCES || json.municipio !== municipio) return { ok: false };
    if (!esTexto(json.nombre_municipio)) return { ok: false };
    const r = json.regla;
    if (!esObjeto(r) || !mismasClaves(r, CLAVES_CRUCES.regla)) return { ok: false };
    if (!esTexto(r.metodo) || !esNumero(r.umbral_m) || !esNumero(r.umbral_red_ign_m) || !Array.isArray(r.clases_planeamiento) || !r.clases_planeamiento.every(esTexto)) {
      return { ok: false };
    }
    if (!Array.isArray(json.cruces) || !json.cruces.every(cruceValido)) return { ok: false };
    return { ok: true, doc: json };
  } catch {
    return { ok: false };
  }
}

// --- Texto de km (como `km_text` de `domain/published_stretches.py`) --------------------------

function kmDe(metros, decimales) {
  const paso = 10 ** (3 - decimales);
  const unidades = Math.floor((metros + Math.floor(paso / 2)) / paso);
  const escala = 10 ** decimales;
  return `${Math.floor(unidades / escala)},${String(unidades % escala).padStart(decimales, "0")}`;
}

// Km de inicio y de fin con 1 decimal; si coinciden, 2; si siguen coincidiendo, 3.
export function kmTexto(inicioM, finM) {
  for (const decimales of [1, 2]) {
    const a = kmDe(inicioM, decimales);
    const b = kmDe(finM, decimales);
    if (a !== b) return `${a}–${b}`;
  }
  return `${kmDe(inicioM, 3)}–${kmDe(finM, 3)}`;
}

const FORMATO_METROS = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 0 });
const metrosTexto = (m) => `${FORMATO_METROS.format(m)} m`;

// Un cruce del documento → lo que se pinta. Los enlaces externos salen del `punto` (lon, lat).
function modeloCruce(c, municipio) {
  const [lon, lat] = c.punto;
  return {
    indicio: c.indicio,
    origen: c.origen,
    via: c.via,
    km: c.km.length === 0 ? null : c.km.map(([a, b]) => kmTexto(a, b)).join(" · "),
    inicioKm: c.km.length === 0 ? null : c.km[0][0],
    metros: metrosTexto(c.metros),
    // Un Polygon de un solo vértice: `puntoMedio` da el propio punto (los enlaces no usan otro dato).
    enlaces: enlacesExternos({ type: "Polygon", coordinates: [[[lon, lat]]] }),
    tramos: c.tramos.map((t) => ({ tramo: t, enlace: enlaceFichaIndicio(municipio, t) })),
    retiradoEntero: c.tramos.length === 0,
  };
}

// Con `redIgn` apagado (el valor que se entrega) los cruces `red_ign` se quitan antes de pintar o
// contar: lo que sale es lo de antes de #852.
const visibles = (doc, redIgn) => doc.cruces.filter((c) => redIgn || c.origen !== "red_ign");

// Cruces de un indicio, ordenados por km de inicio (los sin eje, al final; el empate respeta el
// orden del documento).
export function crucesDelIndicio(doc, indicio, { redIgn = false } = {}) {
  const propios = visibles(doc, redIgn)
    .map((c, i) => ({ c, i }))
    .filter(({ c }) => c.indicio === indicio);
  const clave = ({ c }) => (c.km.length === 0 ? Infinity : c.km[0][0]);
  propios.sort((a, b) => clave(a) - clave(b) || a.i - b.i);
  return propios.map(({ c }) => modeloCruce(c, doc.municipio));
}

// Todos los cruces del municipio, en el orden del documento, con el enlace a la ficha de cada tramo.
export function modeloCruces(doc, { redIgn = false } = {}) {
  return {
    municipio: doc.municipio,
    nombreMunicipio: doc.nombre_municipio,
    cruces: visibles(doc, redIgn).map((c) => modeloCruce(c, doc.municipio)),
  };
}
