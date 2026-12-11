// Paquete de evidencia de un indicio → modelo de la ficha (historia #567, ADR 0107). Módulo puro:
// sin DOM, sin la librería de mapas, sin red y sin globales del navegador.
//
// La única fuente es `paquete_indicio@1` y su índice `indice_paquetes_indicios@1` (#563). Aquí no
// se mide ni se reproyecta nada: la geometría ya viene en EPSG:4326 y los km del tramo en el
// paquete. Toda validación devuelve `{ ok: false }` sin motivo: los mensajes de error de la
// página son fijos y nunca repiten un valor leído.

import { GUIA_VALIDADA, TEXTOS, TEXTOS_GUIA, TEXTOS_INDICIOS } from "./config.js";
import { enlacesExternos } from "./enlaces-externos.js";
import { atribucionDe, esUrlImagenAdmitida, limites, metrosTexto, numeroTexto } from "./paquete.js";

export const ESQUEMA_PAQUETE_INDICIO = "paquete_indicio@1";
export const ESQUEMA_INDICE_INDICIOS = "indice_paquetes_indicios@1";
export const METODO_HUELLA_INDICIO = "huella_indicio@1";

// Claves de primer nivel de `paquete_indicio@1` (lista blanca de `INDICIO_PACKAGE_KEYS`): un test
// las cruza con el dominio; una clave nueva rompe el test hasta que se pinte.
export const CLAVES_PAQUETE_INDICIO = Object.freeze([
  "esquema",
  "municipio",
  "nombre_municipio",
  "tramo_id",
  "indicio",
  "tramo_sha256",
  "metodo_huella",
  "aviso",
  "atribucion",
  "procedencia",
  "geometria",
  "propiedades",
  "entorno",
  "imagenes_revision",
]);

// Claves opcionales del paquete (historia #760, ADR 0134 §3): un paquete antiguo sin ellas vale.
export const CLAVES_OPCIONALES_INDICIO = Object.freeze(["imagenes_revision"]);
export const METODO_IMAGENES_REVISION = "imagenes_revision@1";

export const CAPAS_ENTORNO = Object.freeze(["vias_pecuarias", "camino_actual"]);

const MUNICIPIO_RE = /^[0-9]{5}$/;
export const TRAMO_RE = /^[0-9a-f]{16}(-[1-9][0-9]*)?$/;
const SHA256_RE = /^[0-9a-f]{64}$/;
const TIPOS_GEOMETRIA = new Set(["LineString", "MultiLineString", "Polygon", "MultiPolygon"]);

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const esTexto = (x) => typeof x === "string";
const esTextoNoVacio = (x) => typeof x === "string" && x.trim() !== "";
const esNumero = (x) => typeof x === "number" && Number.isFinite(x);
const esLista = Array.isArray;
const listaDe = (x, f) => esLista(x) && x.every(f);
const textoONulo = (x) => x === null || esTexto(x);
const numeroONulo = (x) => x === null || esNumero(x);

// --- Parámetros de la URL ---------------------------------------------------------------------

// `busqueda` es `location.search`. Nada se pide si esto no vale.
export function validarParametrosIndicio(busqueda) {
  let parametros;
  try {
    parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  } catch {
    return { ok: false };
  }
  const municipios = parametros.getAll("municipio");
  const tramos = parametros.getAll("tramo");
  if (municipios.length !== 1 || tramos.length !== 1) return { ok: false };
  const [municipio] = municipios;
  const [tramo] = tramos;
  if (!MUNICIPIO_RE.test(municipio) || !TRAMO_RE.test(tramo)) return { ok: false };
  return { ok: true, municipio, tramo };
}

export const rutaPaqueteIndicio = (base, municipio, tramo) => `${base}${municipio}/${tramo}.json`;
export const rutaIndiceIndicios = (base, municipio) => `${base}${municipio}/indice.json`;

export function enlaceFichaIndicio(municipio, tramo) {
  const parametros = new URLSearchParams({ municipio, tramo });
  return `/ficha-indicio?${parametros.toString()}`;
}

// --- Validación del índice y del paquete -------------------------------------------------------

export function validarIndiceIndicios(json, municipio) {
  try {
    if (!esObjeto(json) || json.esquema !== ESQUEMA_INDICE_INDICIOS || json.municipio !== municipio) {
      return { ok: false };
    }
    if (!esTexto(json.nombre_municipio)) return { ok: false };
    const valido = listaDe(
      json.indicios,
      (c) =>
        esObjeto(c) &&
        esTexto(c.tramo_id) &&
        TRAMO_RE.test(c.tramo_id) &&
        esTexto(c.indicio) &&
        TRAMO_RE.test(c.indicio) &&
        esTexto(c.tramo_sha256) &&
        SHA256_RE.test(c.tramo_sha256) &&
        c.fichero === `${c.tramo_id}.json` &&
        esTexto(c.tipo) &&
        esTexto(c.confianza) &&
        textoONulo(c.estado_tramo) &&
        textoONulo(c.via) &&
        numeroONulo(c.km_inicio) &&
        numeroONulo(c.km_fin) &&
        numeroONulo(c.longitud_m) &&
        (c.muy_corto === null || typeof c.muy_corto === "boolean") &&
        textoONulo(c.rotulo),
    );
    if (!valido) return { ok: false };
    const ids = json.indicios.map((c) => c.tramo_id);
    if (new Set(ids).size !== ids.length) return { ok: false };
    return { ok: true, indice: json };
  } catch {
    return { ok: false };
  }
}

// La entrada del índice del tramo, solo si su huella es la misma que la del paquete.
export function entradaDelIndiceIndicios(indice, tramo, sha256) {
  const entrada = indice?.indicios?.find((c) => c.tramo_id === tramo) ?? null;
  if (entrada === null || entrada.tramo_sha256 !== sha256) return null;
  return entrada;
}

const geometriaValida = (g) => esObjeto(g) && TIPOS_GEOMETRIA.has(g.type) && esLista(g.coordinates);

function entornoValido(bloque) {
  if (!esObjeto(bloque)) return false;
  if (bloque.estado === "sin_datos") return esTextoNoVacio(bloque.motivo);
  if (bloque.estado !== "con_datos") return false;
  return (
    esTexto(bloque.fuente) &&
    esTexto(bloque.licencia) &&
    listaDe(bloque.atribucion, esTexto) &&
    esTexto(bloque.aviso) &&
    listaDe(bloque.features, (f) => esObjeto(f) && geometriaValida(f.geometria) && esObjeto(f.propiedades))
  );
}

function propiedadesValidas(p) {
  return (
    esObjeto(p) &&
    esTexto(p.tipo) &&
    esTextoNoVacio(p.etiqueta) &&
    esTexto(p.texto) &&
    esTexto(p.aviso) &&
    esTexto(p.confianza) &&
    listaDe(p.evidencia, esObjeto) &&
    esTexto(p.criterio) &&
    esObjeto(p.convergencia) &&
    listaDe(p.convergencia.filas, esObjeto) &&
    esObjeto(p.imagenes_comparacion) &&
    listaDe(p.imagenes_comparacion.ventanas ?? [], esObjeto) &&
    esObjeto(p.tramo) &&
    esTexto(p.tramo.estado) &&
    (p.estado_juridico === undefined || listaDe(p.estado_juridico, esObjeto))
  );
}

// Bloque `imagenes_revision@1` (#760): la misma forma de ventanas que `imagenes_comparacion`, con
// su método y `recortado`. Las URL se filtran después con `esUrlImagenAdmitida`, como siempre.
function imagenesRevisionValidas(b) {
  return (
    esObjeto(b) &&
    b.metodo === METODO_IMAGENES_REVISION &&
    typeof b.recortado === "boolean" &&
    listaDe(b.ventanas, (v) => esObjeto(v) && esNumero(v.ancho_px) && esNumero(v.alto_px) && listaDe(v.imagenes, esObjeto))
  );
}

// `{ ok: true, paquete }` o `{ ok: false }`, sin motivo (nunca se repite un valor leído).
export function validarPaqueteIndicio(json, { municipio, tramo }) {
  try {
    if (!esObjeto(json)) return { ok: false };
    const claves = Object.keys(json);
    const obligatorias = CLAVES_PAQUETE_INDICIO.filter((k) => !CLAVES_OPCIONALES_INDICIO.includes(k));
    if (!obligatorias.every((k) => claves.includes(k)) || !claves.every((k) => CLAVES_PAQUETE_INDICIO.includes(k))) {
      return { ok: false };
    }
    if (json.imagenes_revision !== undefined && !imagenesRevisionValidas(json.imagenes_revision)) return { ok: false };
    if (json.esquema !== ESQUEMA_PAQUETE_INDICIO || json.metodo_huella !== METODO_HUELLA_INDICIO) return { ok: false };
    if (json.municipio !== municipio || json.tramo_id !== tramo) return { ok: false };
    if (!esTexto(json.nombre_municipio) || !esTexto(json.indicio) || !TRAMO_RE.test(json.indicio)) return { ok: false };
    if (!esTexto(json.tramo_sha256) || !SHA256_RE.test(json.tramo_sha256)) return { ok: false };
    if (!esTextoNoVacio(json.aviso) || !listaDe(json.atribucion, esTexto) || !esObjeto(json.procedencia)) {
      return { ok: false };
    }
    if (!geometriaValida(json.geometria) || !propiedadesValidas(json.propiedades)) return { ok: false };
    if (!esObjeto(json.entorno) || !CAPAS_ENTORNO.every((c) => entornoValido(json.entorno[c]))) return { ok: false };
    if (Object.keys(json.entorno).length !== CAPAS_ENTORNO.length) return { ok: false };
    return { ok: true, paquete: json };
  } catch {
    return { ok: false };
  }
}

// --- Modelo de la ficha ------------------------------------------------------------------------

const enlaceHttps = (url) => esTexto(url) && /^https:\/\/\S+$/.test(url);
const textoDe = (x) => (esTexto(x) ? x : "—");
const anioTexto = (x) => (esTexto(x) || esNumero(x) ? String(x) : "—");

function tramoModelo(p) {
  const t = p.propiedades.tramo;
  const conEje = t.estado === "con_eje";
  return {
    conEje,
    rotulo: esTexto(t.rotulo) ? t.rotulo : null,
    aviso: esTexto(t.aviso) ? t.aviso : null,
    via: esTexto(t.via) ? t.via : null,
    km: conEje && esNumero(t.km_inicio) && esNumero(t.km_fin) ? `${numeroTexto(t.km_inicio)}–${numeroTexto(t.km_fin)}` : null,
    longitud: conEje && esNumero(t.longitud_m) ? metrosTexto(t.longitud_m) : null,
    muyCorto: t.muy_corto === true,
    motivo: esTexto(t.motivo) ? t.motivo : null,
    detalle: esTexto(t.detalle) ? t.detalle : null,
  };
}

function evidenciaModelo(lista) {
  return lista.map((e) => ({
    papel: textoDe(e.papel),
    fuente: textoDe(e.fuente),
    anio: anioTexto(e.anio),
    origen: textoDe(e.origen),
    url: esTexto(e.url) ? e.url : "",
    enlace: enlaceHttps(e.url),
    fecha: textoDe(e.fecha_descarga),
    licencia: esTexto(e.licencia) ? e.licencia : TEXTOS.sinLicencia,
    atribucion: esTexto(e.atribucion) ? e.atribucion : null,
  }));
}

function convergenciaModelo(c) {
  return {
    titulo: esTexto(c.titulo) ? c.titulo : TEXTOS_INDICIOS.seccion_convergencia,
    filas: c.filas.map((f) => ({
      rotulo: textoDe(f.rotulo),
      valor: textoDe(f.valor),
      texto: textoDe(f.texto),
      anio: esTexto(f.anio) || esNumero(f.anio) ? String(f.anio) : null,
      fechaConsulta: esTexto(f.fecha_consulta) ? f.fecha_consulta : null,
      enlaces: (esLista(f.enlaces) ? f.enlaces.filter(esTexto) : []).map((url) => ({ url, enlace: enlaceHttps(url) })),
      atribucion: esLista(f.atribucion) ? f.atribucion.filter(esTexto) : [],
    })),
    aviso: esTexto(c.aviso) ? c.aviso : null,
    metodo: textoDe(c.metodo),
    criterio: textoDe(c.criterio),
  };
}

function estadoJuridicoModelo(lista) {
  if (!esLista(lista) || lista.length === 0) return null;
  return lista.map((e) => ({
    via: esTexto(e.via) ? e.via : null,
    estado: textoDe(e.estado),
    texto: textoDe(e.texto),
    actos: (esLista(e.actos) ? e.actos : []).filter(esObjeto).map((a) => ({
      tipo: textoDe(a.tipo),
      fecha: anioTexto(a.fecha),
      cita: textoDe(a.cita),
      url: esTexto(a.url) ? a.url : "",
      enlace: enlaceHttps(a.url),
    })),
  }));
}

const imagen = (url) => (esUrlImagenAdmitida(url) ? { url, admitida: true } : { url: null, admitida: false });

function imagenesModelo(b) {
  const ventanas = (esLista(b.ventanas) ? b.ventanas : []).map((v) => ({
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
    aviso: esTexto(b.aviso) ? b.aviso : null,
    ventanas,
    noDisponible: esTexto(b.no_disponible) ? b.no_disponible : null,
    revision: null,
  };
}

// CA10/CA11 de #760: las imágenes de revisión solo se usan si la ficha publicada no trae ninguna
// ventana y el interruptor de la guía está encendido; si no, el modelo es exactamente el de antes.
function imagenesDeLaFicha(props, revision, usarRevision) {
  const publicadas = imagenesModelo(props.imagenes_comparacion);
  if (!usarRevision || publicadas.ventanas.length > 0 || !esObjeto(revision) || revision.ventanas.length === 0) {
    return publicadas;
  }
  const generadas = imagenesModelo({ ventanas: revision.ventanas });
  return {
    ...generadas,
    revision: {
      aviso: TEXTOS_GUIA.aviso_imagenes_revision,
      recortado: revision.recortado === true ? TEXTOS_GUIA.imagenes_recortadas : null,
    },
  };
}

const TITULO_CAPA = Object.freeze({
  vias_pecuarias: () => TEXTOS_INDICIOS.capa_vias_pecuarias,
  camino_actual: () => TEXTOS_INDICIOS.capa_camino_actual,
});

// Capa del entorno con la forma que espera `crearMapaFicha` (el mismo mapa que el del candidato).
function capaEntorno(id, bloque) {
  const base = { id, titulo: TITULO_CAPA[id](), sinDatos: null, elementos: [], atribucion: null };
  if (bloque.estado === "sin_datos") return { ...base, sinDatos: TEXTOS.sinDatos + bloque.motivo };
  base.atribucion = atribucionDe({ fuente: bloque.fuente, licencia: bloque.licencia, aviso: bloque.aviso });
  base.elementos = bloque.features.map((f) => ({
    geometria: f.geometria,
    nombre: esTexto(f.propiedades.nombre) ? f.propiedades.nombre : null,
    tipo: esTexto(f.propiedades.tipo) ? f.propiedades.tipo : null,
    anchura: null,
  }));
  return base;
}

function mapaModelo(p) {
  const capas = CAPAS_ENTORNO.map((id) => capaEntorno(id, p.entorno[id]));
  return {
    tramo: {
      geometria: p.geometria,
      atribucion: p.atribucion.length ? p.atribucion.join("; ") : null,
      fuente: esTexto(p.procedencia.fuente) ? p.procedencia.fuente : "—",
    },
    capas,
    // Sin zonas de Catastro: el paquete de un indicio solo lleva lo publicado.
    zonas: { sinDatos: TEXTOS.sinDatos, elementos: [] },
    limites: limites(p.geometria),
    enlaces: enlacesExternos(p.geometria),
  };
}

// `entrada` es la del índice (ya casada por huella). `imagenesRevision` (#760) sigue al
// interruptor `GUIA_VALIDADA`; los tests lo pasan explícito.
export function modeloFichaIndicio(paquete, entrada, { imagenesRevision = GUIA_VALIDADA } = {}) {
  const p = paquete;
  const props = p.propiedades;
  return {
    cabecera: {
      aviso: p.aviso,
      municipio: p.municipio,
      nombreMunicipio: p.nombre_municipio,
      tramo: p.tramo_id,
      indicio: p.indicio,
      huella: p.tramo_sha256,
      huellaCorta: p.tramo_sha256.slice(0, 12),
      metodo: p.metodo_huella,
    },
    ficha: {
      etiqueta: props.etiqueta,
      texto: props.texto,
      confianza: props.confianza,
      criterio: props.criterio,
      descripcionCriterio: esTexto(props.descripcion_criterio) ? props.descripcion_criterio : null,
      avisoOmision: esTexto(props.aviso_omision) ? props.aviso_omision : null,
      aviso: props.aviso,
      evidencia: evidenciaModelo(props.evidencia),
    },
    tramo: { ...tramoModelo(p), longitudIndice: entrada?.longitud_m ?? null },
    convergencia: convergenciaModelo(props.convergencia),
    estadoJuridico: estadoJuridicoModelo(props.estado_juridico),
    imagenes: imagenesDeLaFicha(props, p.imagenes_revision, imagenesRevision),
    mapa: mapaModelo(p),
    atribucion: [...p.atribucion],
  };
}
