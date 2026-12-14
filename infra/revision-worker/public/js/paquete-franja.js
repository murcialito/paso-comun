// Paquete de evidencia de un indicio de franja → modelo de la ficha (historia #774, ADR 0135 §3 y
// §5). Módulo puro: sin DOM, sin la librería de mapas, sin red y sin globales del navegador.
//
// La fuente es `paquete_franja@1` y su índice `indice_paquetes_franjas@1` (#771), leídos de
// ficheros internos. Aquí no se mide ni se reproyecta nada: la geometría ya viene en EPSG:4326.
// Toda validación devuelve `{ ok: false }` sin motivo: los mensajes de error de la página son
// fijos y nunca repiten un valor leído.

import { TEXTOS, TEXTOS_FRANJAS } from "./config.js";
import { enlacesExternos } from "./enlaces-externos.js";
import { esUrlImagenAdmitida, limites, numeroTexto } from "./paquete.js";

export const ESQUEMA_PAQUETE_FRANJA = "paquete_franja@1";
export const ESQUEMA_INDICE_FRANJAS = "indice_paquetes_franjas@1";
export const METODO_IMAGENES_REVISION = "imagenes_revision@1";

// Señales con puerta de licencia abierta (`queue_signals()` de `domain/strip_package.py`) y forma
// de la pieza (`PIECE_ID_RE` de `domain/strip_review.py`): un test las compara con el dominio y con
// `colecciones.js` del Worker.
export const SENALES_FRANJA = Object.freeze(["estrechamiento_via_pecuaria", "parcela_en_franja"]);
export const PIEZA_FRANJA_RE = /^[0-9A-Z]{7}(?:,[0-9]+)?(?:-[0-9]+)?$/;
export const FRANJA_ID_RE = new RegExp(`^(${SENALES_FRANJA.join("|")})/([0-9A-Z]{7}(?:,[0-9]+)?(?:-[0-9]+)?)$`);
// Historia #784 (ADR 0138 §5): el trozo retirado por #416 es `retirado/<pieza>/<k>`, con `k` de 1 a
// 9999; un test lo compara con `WITHDRAWN_STRIP_ID_RE` del dominio y con `colecciones.js`.
export const ESQUEMA_PAQUETE_RETIRADO = "paquete_trozo_retirado@1";
export const ORIGEN_RETIRADO = "retirado";
export const RETIRADO_ID_RE = /^retirado\/([0-9A-Z]{7}(?:,[0-9]+)?(?:-[0-9]+)?)\/([1-9][0-9]{0,3})$/;

export const esIdRetirado = (id) => typeof id === "string" && RETIRADO_ID_RE.test(id);

// `{ tipo: "franja", senal, pieza }`, `{ tipo: "retirado", pieza, trozo }` o `null`.
export function analizarIdFranja(id) {
  if (typeof id !== "string") return null;
  const f = FRANJA_ID_RE.exec(id);
  if (f !== null) return { tipo: "franja", senal: f[1], pieza: f[2] };
  const r = RETIRADO_ID_RE.exec(id);
  if (r !== null) return { tipo: ORIGEN_RETIRADO, pieza: r[1], trozo: Number(r[2]) };
  return null;
}

// Claves de primer nivel de `paquete_franja@1` (lista blanca `STRIP_PACKAGE_KEYS`): un test las
// cruza con el dominio; una clave nueva rompe el test hasta que se pinte.
export const CLAVES_PAQUETE_FRANJA = Object.freeze([
  "esquema",
  "municipio",
  "franja_id",
  "senal",
  "pieza",
  "nombre",
  "tipo",
  "metodo",
  "estado_revision",
  "confianza",
  "confianza_texto",
  "fraccion",
  "fraccion_afectada",
  "evidencia",
  "franja_sha256",
  "procedencia",
  "geometria",
  "imagenes_revision",
]);

const MUNICIPIO_RE = /^[0-9]{5}$/;
const SHA256_RE = /^[0-9a-f]{64}$/;
const BANDAS = Object.freeze(["alta", "media", "baja"]);
const TIPOS_GEOMETRIA = new Set(["LineString", "MultiLineString", "Polygon", "MultiPolygon"]);

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const esTexto = (x) => typeof x === "string";
const esTextoNoVacio = (x) => typeof x === "string" && x.trim() !== "";
const esNumero = (x) => typeof x === "number" && Number.isFinite(x);
const esFraccion = (x) => esNumero(x) && x >= 0 && x <= 1;
const esLista = Array.isArray;
const listaDe = (x, f) => esLista(x) && x.every(f);

// --- Parámetros de la URL ---------------------------------------------------------------------

export const validarMunicipioFranjas = (texto) => typeof texto === "string" && MUNICIPIO_RE.test(texto);

// `busqueda` es `location.search`: `?municipio=<ine>&id=<señal>/<pieza>`. Nada se pide si no vale.
export function validarParametrosFranja(busqueda) {
  let parametros;
  try {
    parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  } catch {
    return { ok: false };
  }
  const municipios = parametros.getAll("municipio");
  const ids = parametros.getAll("id");
  if (municipios.length !== 1 || ids.length !== 1) return { ok: false };
  const [municipio] = municipios;
  const [id] = ids;
  const partes = analizarIdFranja(id);
  if (!MUNICIPIO_RE.test(municipio) || partes === null) return { ok: false };
  // Sin `tipo`: la forma de una franja es la de #774; la del trozo retirado lleva `trozo`.
  const { tipo, ...resto } = partes;
  return { ok: true, municipio, id, ...resto };
}

// La pieza lleva «,» (y puede llevar «-»): se codifica en la ruta; las barras entre señal y pieza
// (o entre `retirado`, pieza y ordinal) no.
export const rutaPaqueteFranja = (base, municipio, id) => {
  const partes = analizarIdFranja(id);
  if (partes.tipo === ORIGEN_RETIRADO) {
    return `${base}${municipio}/retirado/${encodeURIComponent(partes.pieza)}/${partes.trozo}.json`;
  }
  return `${base}${municipio}/${partes.senal}/${encodeURIComponent(partes.pieza)}.json`;
};
export const rutaIndiceFranjas = (base, municipio) => `${base}${municipio}/indice.json`;

export function enlaceFichaFranja(municipio, id) {
  return `/ficha-franja?${new URLSearchParams({ municipio, id }).toString()}`;
}
export const enlaceColaFranjas = (municipio) => `/franjas?${new URLSearchParams({ municipio }).toString()}`;

// --- Validación del índice y del paquete -------------------------------------------------------

export function validarIndiceFranjas(json, municipio) {
  try {
    if (!esObjeto(json) || json.esquema !== ESQUEMA_INDICE_FRANJAS || json.municipio !== municipio) return { ok: false };
    const valido = listaDe(json.franjas, (c) => {
      if (!esObjeto(c) || !esTexto(c.franja_id)) return false;
      const partes = analizarIdFranja(c.franja_id);
      if (partes === null) return false;
      // Las entradas de franja no llevan `origen` ni `motivo`; las de trozo retirado, sí (#784).
      const retirado = partes.tipo === ORIGEN_RETIRADO;
      if (retirado ? c.origen !== ORIGEN_RETIRADO || !esTextoNoVacio(c.motivo) : c.origen !== undefined || c.motivo !== undefined) {
        return false;
      }
      return (
        (retirado ? SENALES_FRANJA.includes(c.senal) : c.senal === partes.senal) &&
        c.pieza === partes.pieza &&
        esTexto(c.nombre) &&
        BANDAS.includes(c.confianza) &&
        esFraccion(c.fraccion_afectada) &&
        esTexto(c.franja_sha256) &&
        SHA256_RE.test(c.franja_sha256) &&
        c.fichero === `${c.franja_id}.json`
      );
    });
    if (!valido) return { ok: false };
    const ids = json.franjas.map((c) => c.franja_id);
    if (new Set(ids).size !== ids.length) return { ok: false };
    return { ok: true, indice: json };
  } catch {
    return { ok: false };
  }
}

// La entrada del índice de la franja, solo si su huella es la misma que la del paquete.
export function entradaDelIndiceFranjas(indice, id, sha256) {
  const entrada = indice?.franjas?.find((c) => c.franja_id === id) ?? null;
  if (entrada === null || entrada.franja_sha256 !== sha256) return null;
  return entrada;
}

export const geometriaValida = (g) => esObjeto(g) && TIPOS_GEOMETRIA.has(g.type) && esLista(g.coordinates);

export function procedenciaValida(p) {
  return (
    esObjeto(p) &&
    esTexto(p.fuente) &&
    esTexto(p.url) &&
    esTexto(p.fecha_descarga) &&
    (p.licencia === null || esTexto(p.licencia)) &&
    esTexto(p.redistribucion)
  );
}

export function imagenesRevisionValidas(b) {
  return (
    esObjeto(b) &&
    b.metodo === METODO_IMAGENES_REVISION &&
    typeof b.recortado === "boolean" &&
    listaDe(b.ventanas, (v) => esObjeto(v) && esNumero(v.ancho_px) && esNumero(v.alto_px) && listaDe(v.imagenes, esObjeto))
  );
}

// `{ ok: true, paquete }` o `{ ok: false }`, sin motivo (nunca se repite un valor leído).
export function validarPaqueteFranja(json, { municipio, id }) {
  try {
    if (!esObjeto(json)) return { ok: false };
    if (!Object.keys(json).every((k) => CLAVES_PAQUETE_FRANJA.includes(k))) return { ok: false };
    const partes = FRANJA_ID_RE.exec(id);
    if (partes === null) return { ok: false };
    if (json.esquema !== ESQUEMA_PAQUETE_FRANJA || json.municipio !== municipio || json.franja_id !== id) return { ok: false };
    if (json.senal !== partes[1] || json.pieza !== partes[2]) return { ok: false };
    if (!esTextoNoVacio(json.nombre) || !esTexto(json.tipo) || !esTexto(json.metodo)) return { ok: false };
    if (!esTexto(json.franja_sha256) || !SHA256_RE.test(json.franja_sha256)) return { ok: false };
    if (!BANDAS.includes(json.confianza) || !esTexto(json.confianza_texto)) return { ok: false };
    if (!esFraccion(json.fraccion) || !esFraccion(json.fraccion_afectada)) return { ok: false };
    if (!esTextoNoVacio(json.evidencia) || !esTexto(json.estado_revision)) return { ok: false };
    if (!esObjeto(json.procedencia) || !listaDe(json.procedencia.senal, procedenciaValida) || !procedenciaValida(json.procedencia.capa)) {
      return { ok: false };
    }
    if (!geometriaValida(json.geometria)) return { ok: false };
    if (json.imagenes_revision !== undefined && !imagenesRevisionValidas(json.imagenes_revision)) return { ok: false };
    return { ok: true, paquete: json };
  } catch {
    return { ok: false };
  }
}

// --- Modelo de la ficha ------------------------------------------------------------------------

// Fracción como porcentaje entero, medio hacia arriba (`format_percentage` de
// `domain/published_strip.py`); «menos del 1 %» si sale 0.
export function porcentajeTexto(fraccion) {
  const n = Math.round(Number((fraccion * 100).toFixed(6)));
  return n === 0 ? TEXTOS_FRANJAS.menos_de_uno : TEXTOS_FRANJAS.porcentaje.replace("{n}", String(n));
}

const textoDe = (x) => (esTexto(x) ? x : "—");
const enlaceHttps = (url) => esTexto(url) && /^https:\/\/\S+$/.test(url);
const imagen = (url) => (esUrlImagenAdmitida(url) ? { url, admitida: true } : { url: null, admitida: false });

export function procedenciaModelo(p, rotulo) {
  return {
    rotulo,
    fuente: textoDe(p.fuente),
    url: textoDe(p.url),
    enlace: enlaceHttps(p.url),
    fecha: textoDe(p.fecha_descarga),
    licencia: esTexto(p.licencia) ? p.licencia : TEXTOS.sinLicencia,
    redistribucion: textoDe(p.redistribucion),
  };
}

export function imagenesModelo(revision) {
  if (!esObjeto(revision) || revision.ventanas.length === 0) return { ventanas: [], revision: null };
  const ventanas = revision.ventanas.map((v) => ({
    ancho: v.ancho_px,
    alto: v.alto_px,
    trazo: (esLista(v.trazo_px) ? v.trazo_px : []).filter((parte) =>
      listaDe(parte, (pt) => esLista(pt) && esNumero(pt[0]) && esNumero(pt[1])),
    ),
    imagenes: (esLista(v.imagenes) ? v.imagenes : []).map((i) => ({
      ...imagen(i.url),
      periodo: textoDe(i.periodo),
      franja: textoDe(i.franja),
      resolucion: esNumero(i.resolucion_m) ? TEXTOS.metrosPorPixel.replace("{n}", numeroTexto(i.resolucion_m)) : null,
      atribucion: esTexto(i.atribucion) ? i.atribucion : "",
      aviso: esTexto(i.aviso_fuente) ? i.aviso_fuente : null,
      alt: esTexto(i.texto_alternativo) ? i.texto_alternativo : "",
    })),
    omitidas: (esLista(v.omitidas) ? v.omitidas : []).map((o) => ({ franja: textoDe(o?.franja), texto: textoDe(o?.texto) })),
  }));
  return {
    ventanas,
    revision: {
      aviso: TEXTOS_FRANJAS.aviso_imagenes,
      recortado: revision.recortado === true ? TEXTOS_FRANJAS.imagenes_recortadas : null,
    },
  };
}

function mapaModelo(p) {
  const capa = p.procedencia.capa;
  return {
    tramo: {
      geometria: p.geometria,
      atribucion: [capa.fuente, capa.licencia].filter(esTextoNoVacio).join(" · ") || null,
      fuente: textoDe(capa.fuente),
    },
    // La pieza va sola: el paquete de una franja no lleva capas de entorno ni zonas de Catastro.
    capas: [],
    zonas: { sinDatos: TEXTOS.sinDatos, elementos: [] },
    limites: limites(p.geometria),
    enlaces: enlacesExternos(p.geometria),
  };
}

// `entrada` es la del índice (ya casada por huella).
export function modeloFichaFranja(paquete, entrada) {
  const p = paquete;
  return {
    cabecera: {
      municipio: p.municipio,
      id: p.franja_id,
      senal: p.senal,
      pieza: p.pieza,
      huella: p.franja_sha256,
      huellaCorta: p.franja_sha256.slice(0, 12),
      metodo: p.metodo,
    },
    resumen: {
      nombre: p.nombre,
      tipo: p.tipo,
      confianza: p.confianza_texto,
      fraccion: porcentajeTexto(p.fraccion),
      afectada: porcentajeTexto(p.fraccion_afectada),
      afectadaIndice: entrada === null ? null : porcentajeTexto(entrada.fraccion_afectada),
      // El texto aprobado de #538, tal cual, solo con textContent.
      evidencia: p.evidencia,
    },
    procedencia: [...p.procedencia.senal.map((s) => procedenciaModelo(s, "senal")), procedenciaModelo(p.procedencia.capa, "capa")],
    imagenes: imagenesModelo(p.imagenes_revision),
    mapa: mapaModelo(p),
  };
}
