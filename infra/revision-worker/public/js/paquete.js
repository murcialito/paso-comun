// Paquete de evidencia → modelo de la ficha (historia #394, ADR 0086). Módulo puro: sin DOM, sin
// la librería de mapas, sin red y sin globales del navegador.
//
// La única fuente es `paquete@2` y su índice `indice_paquetes@1` (ADR 0080). Aquí no se mide ni
// se reproyecta nada: las cifras métricas ya vienen medidas en EPSG:25830 y la geometría en
// EPSG:4326. La única excepción es `zonaSuperaTramo` (#930, ADR 0163): una medida aproximada en
// metros locales para decidir si se pinta un texto fijo interno, que nunca enseña la medida. Toda validación devuelve `{ ok: false }` sin motivo: los mensajes de error de la
// página son fijos y nunca repiten un valor leído (CA9).

import { CORTES_CONFIANZA, ROTULOS_SENAL, TEXTOS } from "./config.js";
import { MAX_NOTA } from "./decision.js";
import { enlacesExternos } from "./enlaces-externos.js";

export const ESQUEMA_PAQUETE = "paquete@2";
export const ESQUEMA_INDICE = "indice_paquetes@1";

// Hosts de las imágenes que se cargan: exactamente el `img-src` de la CSP del Worker
// (src/respuestas.js) sin 'self'. Un test lo compara (CA10).
export const HOSTS_IMAGEN = Object.freeze(["www.ign.es", "idem.comunidad.madrid", "ovc.catastro.meh.es"]);

// Claves de cabecera del paquete, siempre visibles arriba.
export const CABECERA = Object.freeze([
  "esquema",
  "aviso",
  "municipio",
  "candidate_id",
  "candidate_sha256",
  "metodo",
]);

// Orden de la ficha (CA7): con CABECERA, todas las claves de primer nivel de `paquete@2`. Un
// test lo cruza con PACKAGE_KEYS del dominio: un bloque nuevo rompe el test hasta pintarlo.
export const SECCIONES = Object.freeze([
  "condiciones",
  "confianza",
  "tramo",
  "capas",
  "imagenes",
  "parcelas_camino",
  "senales",
  "evidencia",
  "discrepancias",
  "medicion",
  "convergencia",
  "parcelas_franja",
  "prioridad",
  "desaparicion",
  "conexiones",
  "hojas_renovacion",
]);

// Claves opcionales de primer nivel (#840, ADR 0158): un paquete antiguo sin ellas vale y un bloque
// mal formado no hace fallar la ficha (solo deja sin sus controles). No son secciones de la ficha.
export const CLAVES_OPCIONALES_PAQUETE = Object.freeze(["nota_propuesta"]);
export const METODO_NOTA_PROPUESTA = "nota_propuesta@1";

export const CAPAS = Object.freeze(["vias_pecuarias", "camino_actual", "camino_asfaltado"]);

const BLOQUES = Object.freeze([
  "discrepancias",
  "imagenes",
  "medicion",
  "convergencia",
  "parcelas_franja",
  "prioridad",
  "desaparicion",
  "conexiones",
  "hojas_renovacion",
]);

const MUNICIPIO_RE = /^[0-9]{5}$/;
const CANDIDATO_RE = /^[0-9a-f]{16}$/;
const SHA256_RE = /^[0-9a-f]{64}$/;
const TIPOS_GEOMETRIA = new Set(["Point", "LineString", "MultiLineString", "Polygon", "MultiPolygon"]);

const esObjeto = (x) => x !== null && typeof x === "object" && !Array.isArray(x);
const esTexto = (x) => typeof x === "string";
const esTextoNoVacio = (x) => typeof x === "string" && x.trim() !== "";
const esNumero = (x) => typeof x === "number" && Number.isFinite(x);
const esEntero = (x) => Number.isInteger(x);
const esLista = Array.isArray;
const listaDe = (x, f) => esLista(x) && x.every(f);
const textoONulo = (x) => x === null || esTexto(x);

// --- Parámetros de la URL ---------------------------------------------------------------

// `busqueda` es `location.search` (con o sin «?»). Nada se pide si esto no vale (CA9).
export function validarParametros(busqueda) {
  let parametros;
  try {
    parametros = new URLSearchParams(typeof busqueda === "string" ? busqueda : "");
  } catch {
    return { ok: false };
  }
  const municipios = parametros.getAll("municipio");
  const candidatos = parametros.getAll("candidato");
  if (municipios.length !== 1 || candidatos.length !== 1) return { ok: false };
  const [municipio] = municipios;
  const [candidato] = candidatos;
  if (!MUNICIPIO_RE.test(municipio) || !CANDIDATO_RE.test(candidato)) return { ok: false };
  return { ok: true, municipio, candidato };
}

export function rutaPaquete(base, municipio, candidato) {
  return `${base}${municipio}/${candidato}.json`;
}

export function rutaIndice(base, municipio) {
  return `${base}${municipio}/indice.json`;
}

export function enlaceFicha(municipio, candidato) {
  const parametros = new URLSearchParams({ municipio, candidato });
  return `/ficha?${parametros.toString()}`;
}

// --- Validación del paquete y del índice -------------------------------------------------

function geometriaValida(g) {
  return esObjeto(g) && TIPOS_GEOMETRIA.has(g.type) && esLista(g.coordinates);
}

// Un bloque es `{estado: "sin_datos", motivo}` o un objeto `{estado: "con_datos", …}`.
function bloqueValido(b, conDatos = () => true) {
  if (!esObjeto(b)) return false;
  if (b.estado === "sin_datos") return esTextoNoVacio(b.motivo);
  if (b.estado === "con_datos") return conDatos(b);
  return false;
}

function capaValida(capa, conAnchura) {
  return bloqueValido(
    capa,
    (c) =>
      esObjeto(c.procedencia) &&
      listaDe(
        c.elementos,
        (e) => esObjeto(e) && geometriaValida(e.geometria) && (!conAnchura || bloqueValido(e.anchura_legal)),
      ),
  );
}

const CONTENIDO = Object.freeze({
  discrepancias: (b) =>
    listaDe(b.registros, (r) => esObjeto(r) && esTexto(r.tipo) && esTexto(r.descripcion) && esNumero(r.confianza)),
  imagenes: (b) =>
    listaDe(
      b.ventanas,
      (v) =>
        esObjeto(v) &&
        esEntero(v.ancho_px) &&
        esEntero(v.alto_px) &&
        esLista(v.trazo_px) &&
        listaDe(v.imagenes, esObjeto) &&
        listaDe(v.omitidas, esObjeto),
    ),
  medicion: (b) => listaDe(b.texto, esTexto),
  convergencia: (b) => esTexto(b.titulo) && listaDe(b.filas, esObjeto),
  parcelas_franja: (b) =>
    esTexto(b.titulo) &&
    esTexto(b.coincidencia) &&
    listaDe(b.piezas, (x) => esObjeto(x) && esObjeto(x.catastro) && esObjeto(x.sigpac)),
  prioridad: (b) => esEntero(b.puntuacion) && listaDe(b.pesos, esObjeto),
  desaparicion: (b) => esTexto(b.texto) && esObjeto(b.visible) && esObjeto(b.no_visible),
  conexiones: (b) => listaDe(b.elementos, esObjeto),
  hojas_renovacion: () => true,
});

// CA9: esquema, identificadores que casan con la URL y cada bloque `con_datos` o `sin_datos`.
export function validarPaquete(json, { municipio, candidato }) {
  try {
    if (!esObjeto(json)) return { ok: false };
    const claves = Object.keys(json)
      .filter((c) => !CLAVES_OPCIONALES_PAQUETE.includes(c))
      .sort();
    const esperadas = [...CABECERA, ...SECCIONES].sort();
    if (claves.length !== esperadas.length || claves.some((c, i) => c !== esperadas[i])) return { ok: false };
    if (json.esquema !== ESQUEMA_PAQUETE) return { ok: false };
    if (json.municipio !== municipio || json.candidate_id !== candidato) return { ok: false };
    if (!esTexto(json.candidate_sha256) || !SHA256_RE.test(json.candidate_sha256)) return { ok: false };
    if (!esTextoNoVacio(json.aviso) || !esTexto(json.metodo)) return { ok: false };
    if (!esObjeto(json.tramo) || !geometriaValida(json.tramo.geometria) || !esObjeto(json.tramo.procedencia)) {
      return { ok: false };
    }
    if (!listaDe(json.condiciones, esTexto) || !esNumero(json.confianza)) return { ok: false };
    if (!listaDe(json.evidencia, esObjeto) || !listaDe(json.senales, esObjeto)) return { ok: false };
    if (!esObjeto(json.capas)) return { ok: false };
    for (const id of CAPAS) {
      if (!capaValida(json.capas[id], id === "vias_pecuarias")) return { ok: false };
    }
    const parcelas = json.parcelas_camino;
    if (!esObjeto(parcelas) || !listaDe(parcelas.wms, esObjeto) || !bloqueValido(parcelas.historia)) {
      return { ok: false };
    }
    for (const id of BLOQUES) {
      if (!bloqueValido(json[id], CONTENIDO[id])) return { ok: false };
    }
    return { ok: true, paquete: json };
  } catch {
    return { ok: false };
  }
}

// Texto de nota propuesto (#840, ADR 0158): `{aprobado, rechazado}` o `null` si falta, no es un
// objeto, el método no es `nota_propuesta@1` o algún texto está vacío o pasa de `MAX_NOTA`. Solo
// lee el paquete ya descargado: igual para toda revisora (ADR 0089).
export function notaPropuesta(paquete) {
  try {
    const bloque = esObjeto(paquete) ? paquete.nota_propuesta : undefined;
    if (!esObjeto(bloque) || bloque.metodo !== METODO_NOTA_PROPUESTA) return null;
    const vale = (t) => esTextoNoVacio(t) && t.length <= MAX_NOTA;
    if (!vale(bloque.aprobado) || !vale(bloque.rechazado)) return null;
    return { aprobado: bloque.aprobado, rechazado: bloque.rechazado };
  } catch {
    return null;
  }
}

export function validarIndice(json, municipio) {
  try {
    if (!esObjeto(json) || json.esquema !== ESQUEMA_INDICE || json.municipio !== municipio) return { ok: false };
    const valido = listaDe(
      json.candidatos,
      (c) =>
        esObjeto(c) &&
        esTexto(c.candidate_id) &&
        CANDIDATO_RE.test(c.candidate_id) &&
        esTexto(c.candidate_sha256) &&
        SHA256_RE.test(c.candidate_sha256) &&
        c.fichero === `${c.candidate_id}.json` &&
        (c.puntuacion === null || esEntero(c.puntuacion)) &&
        textoONulo(c.sin_prioridad) &&
        esNumero(c.confianza) &&
        esNumero(c.longitud_m) &&
        listaDe(c.condiciones, esTexto),
    );
    if (!valido) return { ok: false };
    const ids = json.candidatos.map((c) => c.candidate_id);
    if (new Set(ids).size !== ids.length) return { ok: false };
    return { ok: true, indice: json };
  } catch {
    return { ok: false };
  }
}

// La entrada del índice del candidato, solo si su huella es la misma que la del paquete.
export function entradaDelIndice(indice, candidato, sha256) {
  const entrada = indice?.candidatos?.find((c) => c.candidate_id === candidato) ?? null;
  if (entrada === null || entrada.candidate_sha256 !== sha256) return null;
  return entrada;
}

// --- Imágenes -----------------------------------------------------------------------------

// CA10: solo `https:` y un host de HOSTS_IMAGEN, sin credenciales ni puerto propio.
export function esUrlImagenAdmitida(url) {
  if (!esTexto(url)) return false;
  let u;
  try {
    u = new URL(url);
  } catch {
    return false;
  }
  return u.protocol === "https:" && HOSTS_IMAGEN.includes(u.hostname) && u.port === "" && u.username === "" && u.password === "";
}

const imagen = (url) => (esUrlImagenAdmitida(url) ? { url, admitida: true } : { url: null, admitida: false });

// --- Formato (es-ES) -----------------------------------------------------------------------

const FORMATO_DOS = new Intl.NumberFormat("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const FORMATO_METROS = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 0 });
const FORMATO_PORCIENTO = new Intl.NumberFormat("es-ES", { style: "percent", maximumFractionDigits: 1 });
const FORMATO_NUMERO = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 3 });

export function confianzaTexto(x) {
  return esNumero(x) ? FORMATO_DOS.format(x) : "—";
}

export function metrosTexto(x) {
  return esNumero(x) ? `${FORMATO_METROS.format(x)} m` : "—";
}

export function fraccionTexto(x) {
  return esNumero(x) ? FORMATO_PORCIENTO.format(x) : "—";
}

export function numeroTexto(x) {
  return esNumero(x) ? FORMATO_NUMERO.format(x) : esTexto(x) ? x : "—";
}

// Una medida `{nombre, valor, unidad}`: «m» en metros, «fraccion» en %.
export function medidaTexto(m) {
  if (!esObjeto(m)) return { nombre: "—", valor: "—" };
  const nombre = esTexto(m.nombre) ? m.nombre : "—";
  let valor;
  if (m.unidad === "m") valor = metrosTexto(m.valor);
  else if (m.unidad === "fraccion") valor = fraccionTexto(m.valor);
  else valor = `${numeroTexto(m.valor)}${esTextoNoVacio(m.unidad) ? " " + m.unidad : ""}`;
  return { nombre, valor };
}

export const sinDatosTexto = (motivo) => TEXTOS.sinDatos + (esTexto(motivo) ? motivo : "");

// `null` si el bloque trae datos; si no, «Sin datos: <motivo>» tal cual (CA8).
function sinDatos(bloque) {
  return bloque?.estado === "con_datos" ? null : sinDatosTexto(bloque?.motivo);
}

// --- Geometría (solo para encuadrar; sin medidas) ------------------------------------------

export function limites(geometria) {
  let oeste = Infinity;
  let sur = Infinity;
  let este = -Infinity;
  let norte = -Infinity;
  const recorrer = (c) => {
    if (!esLista(c)) return;
    if (c.length >= 2 && esNumero(c[0]) && esNumero(c[1])) {
      oeste = Math.min(oeste, c[0]);
      este = Math.max(este, c[0]);
      sur = Math.min(sur, c[1]);
      norte = Math.max(norte, c[1]);
      return;
    }
    for (const x of c) recorrer(x);
  };
  recorrer(geometria?.coordinates);
  if (!Number.isFinite(oeste)) return null;
  return [
    [sur, oeste],
    [norte, este],
  ];
}

export function nivelConfianza(x) {
  if (!esNumero(x) || x < CORTES_CONFIANZA.media) return "indicioBaja";
  return x < CORTES_CONFIANZA.alta ? "indicioMedia" : "indicioAlta";
}

// --- Procedencias -----------------------------------------------------------------------------

function procedenciaModelo(p) {
  if (!esObjeto(p)) return null;
  const url = esTexto(p.url) ? p.url : "";
  return {
    fuente: esTexto(p.fuente) ? p.fuente : "—",
    url,
    enlace: /^https:\/\/\S+$/.test(url),
    fecha: esTexto(p.fecha_descarga) ? p.fecha_descarga : "—",
    licencia: esTexto(p.licencia) ? p.licencia : null,
    cita: esTexto(p.cita) ? p.cita : null,
    aviso: esTexto(p.aviso) ? p.aviso : null,
  };
}

// Texto de atribución de una capa en el mapa: fuente, licencia y, si deriva de Catastro, cita.
export function atribucionDe(p) {
  const m = procedenciaModelo(p);
  if (m === null) return null;
  return [m.fuente, m.licencia, m.cita].filter((x) => esTextoNoVacio(x)).join(" · ");
}

// Agrupa las procedencias por fuente, licencia, cita y aviso: una fuente consultada por teselas
// (Catastro, cientos de peticiones) sale una vez, con sus fechas y todas sus URL (ninguna se pierde).
export function agruparProcedencias(lista) {
  const grupos = new Map();
  for (const m of lista) {
    if (m === null) continue;
    const clave = JSON.stringify([m.fuente, m.licencia, m.cita, m.aviso]);
    let g = grupos.get(clave);
    if (!g) {
      g = { fuente: m.fuente, licencia: m.licencia, cita: m.cita, aviso: m.aviso, fechas: [], urls: [] };
      grupos.set(clave, g);
    }
    if (!g.fechas.includes(m.fecha)) g.fechas.push(m.fecha);
    if (!g.urls.some((u) => u.url === m.url)) g.urls.push({ url: m.url, enlace: m.enlace });
  }
  return [...grupos.values()].map((g) => {
    const fechas = g.fechas.filter((f) => f !== "—").sort();
    const fecha = fechas.length === 0 ? "—" : fechas.length === 1 ? fechas[0] : `${fechas[0]} – ${fechas[fechas.length - 1]}`;
    return { fuente: g.fuente, licencia: g.licencia, cita: g.cita, aviso: g.aviso, fecha, urls: g.urls.filter((u) => u.url) };
  });
}

function todasLasProcedencias(paquete) {
  const encontradas = [];
  const recorrer = (x) => {
    if (esLista(x)) {
      for (const y of x) recorrer(y);
    } else if (esObjeto(x)) {
      if (esTexto(x.fuente) && esTexto(x.url) && esTexto(x.fecha_descarga) && "redistribucion" in x) {
        encontradas.push(x);
      }
      for (const y of Object.values(x)) recorrer(y);
    }
  };
  recorrer(paquete);
  return agruparProcedencias(encontradas.map(procedenciaModelo));
}

// --- Modelo de la ficha ----------------------------------------------------------------------

function capaModelo(id, capa) {
  const base = { id, titulo: TEXTOS.capas[id], sinDatos: sinDatos(capa), elementos: [], atribucion: null };
  if (base.sinDatos !== null) return base;
  base.atribucion = atribucionDe(capa.procedencia);
  base.elementos = capa.elementos.map((e) => {
    const elemento = {
      geometria: e.geometria,
      nombre: esTexto(e.nombre) ? e.nombre : null,
      tipo: esTexto(e.tipo) ? e.tipo : null,
      anchura: null,
    };
    if (id === "vias_pecuarias") {
      const a = e.anchura_legal;
      elemento.anchura =
        a?.estado === "con_datos"
          ? esTextoNoVacio(a.texto)
            ? a.texto
            : sinDatosTexto(a.motivo)
          : sinDatosTexto(a?.motivo);
    }
    return elemento;
  });
  return base;
}

function mapaModelo(p) {
  const zonas = { sinDatos: sinDatos(p.discrepancias), elementos: [] };
  if (zonas.sinDatos === null) {
    zonas.elementos = p.discrepancias.registros
      .filter((r) => geometriaValida(r.zona))
      .map((r) => ({ geometria: r.zona, nivel: nivelConfianza(r.confianza) }));
  }
  return {
    tramo: {
      geometria: p.tramo.geometria,
      atribucion: atribucionDe(p.tramo.procedencia),
      fuente: esTexto(p.tramo.fuente) ? p.tramo.fuente : "—",
    },
    capas: CAPAS.map((id) => capaModelo(id, p.capas[id])),
    zonas,
    limites: limites(p.tramo.geometria),
    enlaces: enlacesExternos(p.tramo.geometria),
  };
}

const resolucionTexto = (x) => (esNumero(x) ? TEXTOS.metrosPorPixel.replace("{n}", numeroTexto(x)) : null);

function imagenesModelo(b) {
  const m = { sinDatos: sinDatos(b), ventanas: [] };
  if (m.sinDatos !== null) return m;
  m.ventanas = b.ventanas.map((v) => ({
    ancho: v.ancho_px,
    alto: v.alto_px,
    trazo: v.trazo_px.filter((parte) => listaDe(parte, (pt) => esLista(pt) && esNumero(pt[0]) && esNumero(pt[1]))),
    imagenes: v.imagenes.map((i) => ({
      ...imagen(i.url),
      periodo: esTexto(i.periodo) ? i.periodo : "—",
      franja: esTexto(i.franja) ? i.franja : "—",
      resolucion: resolucionTexto(i.resolucion_m),
      atribucion: esTexto(i.atribucion) ? i.atribucion : "",
      aviso: esTexto(i.aviso_fuente) ? i.aviso_fuente : null,
      alt: esTexto(i.texto_alternativo) ? i.texto_alternativo : "",
    })),
    omitidas: v.omitidas.map((o) => ({
      franja: esTexto(o.franja) ? o.franja : "—",
      texto: esTexto(o.texto) ? o.texto : "",
    })),
  }));
  return m;
}

function parcelasModelo(b) {
  return {
    imagenes: b.wms.map((w) => ({ ...imagen(w.url), fecha: esTexto(w.fecha) ? w.fecha : TEXTOS.actual })),
    cita: esTexto(b.cita) ? b.cita : "",
    aviso: esTexto(b.aviso) ? b.aviso : "",
    historia: b.historia?.estado === "con_datos" ? null : sinDatosTexto(b.historia?.motivo),
  };
}

function senalesModelo(p) {
  return p.senales.map((s) => ({
    codigo: esTexto(s.senal) ? s.senal : "—",
    rotulo: Object.hasOwn(ROTULOS_SENAL, s.senal) ? ROTULOS_SENAL[s.senal] : null,
    version: esEntero(s.version) ? String(s.version) : "—",
    apoya: esTexto(s.apoya) ? s.apoya : "—",
    fraccionApoyo: fraccionTexto(s.fraccion_apoyo),
    fraccionSinDato: fraccionTexto(s.fraccion_sin_dato),
    procedencias: agruparProcedencias((esLista(s.procedencia) ? s.procedencia : []).map(procedenciaModelo)),
  }));
}

// --- Zona de discrepancia más allá del tramo (#930, ADR 0163) -------------------------------

const RADIO_TIERRA_M = 6371008.8;
const PASO_ZONA_M = 5;

// Partes (listas de [lon, lat]) de una geometría GeoJSON de línea o de polígono.
function partesDe(geometria) {
  const c = geometria?.coordinates;
  if (!esLista(c)) return [];
  const esPunto = (x) => esLista(x) && x.length >= 2 && esNumero(x[0]) && esNumero(x[1]);
  const partes = [];
  const recorrer = (x) => {
    if (!esLista(x) || x.length === 0) return;
    if (esPunto(x[0])) {
      partes.push(x.filter(esPunto));
      return;
    }
    for (const y of x) recorrer(y);
  };
  recorrer(c);
  return partes.filter((p) => p.length > 0);
}

// Supera si algún punto de la zona (vértices densificados a <= 5 m) cae a `umbralM` o más antes
// del inicio o después del fin del tramo, a lo largo de la prolongación de su primer o último
// segmento, y su punto más cercano del tramo es ese extremo. Metros locales: lon·cos(lat0)·R y
// lat·R (basta para un umbral de 10 m en un texto interno). Pura; nunca devuelve la medida.
export function zonaSuperaTramo(lineaTramo, zona, umbralM = 10) {
  const tramo = partesDe(lineaTramo).flat();
  if (tramo.length < 2) return false;
  const lat0 = (tramo[0][1] * Math.PI) / 180;
  const k = (Math.PI / 180) * RADIO_TIERRA_M;
  const xy = ([lon, lat]) => [lon * Math.cos(lat0) * k, lat * k];
  const t = tramo.map(xy);
  const segmentos = t.slice(1).map((b, i) => [t[i], b]);
  const cercano = (q) => {
    let mejor = { d: Infinity, punto: null };
    for (const [a, b] of segmentos) {
      const dx = b[0] - a[0];
      const dy = b[1] - a[1];
      const l2 = dx * dx + dy * dy;
      const u = l2 > 0 ? Math.max(0, Math.min(1, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / l2)) : 0;
      const p = [a[0] + u * dx, a[1] + u * dy];
      const d = Math.hypot(q[0] - p[0], q[1] - p[1]);
      if (d < mejor.d) mejor = { d, punto: p };
    }
    return mejor;
  };
  const extremos = [
    { punto: t[0], hacia: t[1] },
    { punto: t[t.length - 1], hacia: t[t.length - 2] },
  ];
  const supera = (q) => {
    const { d } = cercano(q);
    for (const e of extremos) {
      const dx = e.punto[0] - e.hacia[0];
      const dy = e.punto[1] - e.hacia[1];
      const l = Math.hypot(dx, dy);
      if (l === 0) continue;
      const fuera = ((q[0] - e.punto[0]) * dx + (q[1] - e.punto[1]) * dy) / l;
      const alExtremo = Math.hypot(q[0] - e.punto[0], q[1] - e.punto[1]);
      if (fuera >= umbralM && alExtremo <= d + 1e-6) return true;
    }
    return false;
  };
  for (const parte of partesDe(zona)) {
    const z = parte.map(xy);
    for (let i = 0; i < z.length; i += 1) {
      if (supera(z[i])) return true;
      if (i + 1 < z.length) {
        const [a, b] = [z[i], z[i + 1]];
        const n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / PASO_ZONA_M);
        for (let j = 1; j < n; j += 1) {
          if (supera([a[0] + ((b[0] - a[0]) * j) / n, a[1] + ((b[1] - a[1]) * j) / n])) return true;
        }
      }
    }
  }
  return false;
}

function discrepanciasModelo(b, lineaTramo = null) {
  const m = { sinDatos: sinDatos(b), registros: [], zonaSigue: false };
  if (m.sinDatos !== null) return m;
  m.zonaSigue = b.registros.some((r) => geometriaValida(r.zona) && zonaSuperaTramo(lineaTramo, r.zona));
  m.registros = b.registros.map((r) => {
    const c = esObjeto(r.contraparte) ? r.contraparte : {};
    const fuente = esTexto(c.fuente) ? c.fuente : "—";
    return {
      tipo: r.tipo,
      descripcion: r.descripcion,
      confianza: confianzaTexto(r.confianza),
      evidencia: (esLista(r.evidencia) ? r.evidencia : []).map(medidaTexto),
      contraparte: esTexto(c.fecha_dato) ? `${fuente} (${c.fecha_dato})` : fuente,
      zonaOmitida: esTexto(r.zona_omitida) ? r.zona_omitida : null,
    };
  });
  return m;
}

const CIFRAS_MEDICION = Object.freeze([
  ["fecha", "fecha"],
  ["conjunto", "conjunto"],
  ["metodo", "método"],
  ["casos_en_ambito", "casos en el ámbito"],
  ["casos_evaluables", "casos evaluables"],
  ["casos_senalados", "casos señalados"],
  ["candidatos_evaluables", "tramos evaluables"],
  ["candidatos_que_casan", "tramos que casan con un caso"],
  ["cobertura", "cobertura"],
  ["precision_cota_inferior", "precisión (cota inferior)"],
]);

function medicionModelo(b) {
  const m = { sinDatos: sinDatos(b), cifras: [], texto: [] };
  if (m.sinDatos !== null) return m;
  m.cifras = CIFRAS_MEDICION.filter(([clave]) => clave in b).map(([clave, rotulo]) => ({
    rotulo,
    valor: numeroTexto(b[clave]),
  }));
  m.texto = [...b.texto];
  return m;
}

function convergenciaModelo(b) {
  const m = { sinDatos: sinDatos(b) };
  if (m.sinDatos !== null) return m;
  return {
    sinDatos: null,
    titulo: b.titulo,
    aviso: esTexto(b.aviso) ? b.aviso : "",
    metodo: esTexto(b.metodo) ? b.metodo : "",
    criterio: esTexto(b.criterio) ? b.criterio : "",
    imagenes: esTexto(b.imagenes) ? b.imagenes : null,
    filas: b.filas.map((f) => ({
      rotulo: esTexto(f.rotulo) ? f.rotulo : "—",
      valor: esTexto(f.valor) ? f.valor : "",
      texto: esTexto(f.texto) ? f.texto : "",
      anio: esTexto(f.anio) ? f.anio : null,
      fechaConsulta: esTexto(f.fecha_consulta) ? f.fecha_consulta : null,
      enlaces: (esLista(f.enlaces) ? f.enlaces : []).filter(esTexto).map((url) => ({
        url,
        enlace: /^https:\/\/\S+$/.test(url),
      })),
      atribucion: (esLista(f.atribucion) ? f.atribucion : []).filter(esTexto),
    })),
  };
}

function lecturaFranja(l, claveFraccion) {
  return {
    valor: esTexto(l.valor) ? l.valor : "—",
    confianza: esTexto(l.confianza) ? l.confianza : null,
    fraccion: esNumero(l[claveFraccion]) ? numeroTexto(l[claveFraccion]) : null,
    motivo: esTexto(l.motivo) ? l.motivo : null,
  };
}

function parcelasFranjaModelo(b) {
  const m = { sinDatos: sinDatos(b) };
  if (m.sinDatos !== null) return m;
  return {
    sinDatos: null,
    titulo: b.titulo,
    coincidencia: b.coincidencia,
    aviso: esTexto(b.aviso) ? b.aviso : "",
    metodo: esTexto(b.metodo) ? b.metodo : "",
    piezas: b.piezas.map((x) => ({
      via: esTexto(x.via) ? x.via : "—",
      codigo: esTexto(x.codigo_via) ? x.codigo_via : "—",
      coincidencia: esTexto(x.coincidencia) ? x.coincidencia : "—",
      catastro: lecturaFranja(x.catastro, "fraccion_nucleo"),
      sigpac: lecturaFranja(x.sigpac, "fraccion_agricola"),
    })),
  };
}

function prioridadModelo(b) {
  const m = { sinDatos: sinDatos(b) };
  if (m.sinDatos !== null) return m;
  return {
    sinDatos: null,
    resultado: esTexto(b.resultado) ? b.resultado : "—",
    puntuacion: String(b.puntuacion),
    descripcion: esTexto(b.descripcion) ? b.descripcion : "",
    pesos: b.pesos.map((p) => ({
      clave: esTexto(p.clave) ? p.clave : "—",
      peso: numeroTexto(p.peso),
      veces: numeroTexto(p.veces),
    })),
  };
}

function extremo(rotulo, e) {
  return {
    rotulo,
    periodo: esTexto(e.periodo) ? e.periodo : "—",
    franja: esTexto(e.franja) ? e.franja : "—",
    atribucion: esTexto(e.atribucion) ? e.atribucion : "",
    imagenes: (esLista(e.urls) ? e.urls : []).map(imagen),
  };
}

function desaparicionModelo(b) {
  const m = { sinDatos: sinDatos(b) };
  if (m.sinDatos !== null) return m;
  return {
    sinDatos: null,
    texto: b.texto,
    extremos: [extremo(TEXTOS.visible, b.visible), extremo(TEXTOS.noVisible, b.no_visible)],
  };
}

function conexionesModelo(b) {
  const m = { sinDatos: sinDatos(b), elementos: [] };
  if (m.sinDatos !== null) return m;
  m.elementos = b.elementos.map((e) => ({
    tipo: esTexto(e.tipo) ? e.tipo : "—",
    descripcion: esTexto(e.descripcion) ? e.descripcion : "",
  }));
  return m;
}

// --- Resumen en lenguaje llano (historia #510) --------------------------------------------------
//
// Plantillas puras: mismo paquete, mismo texto; sin LLM, sin red y sin reloj. El esquema lo aprobó
// el fundador el 2026-12-05 (issue #510); la redacción final de los fragmentos está PENDIENTE de su
// visto bueno (ver VALIDACION_RESUMEN). Fijados por huella: cambiar uno cambia la huella y un test
// falla hasta que haya un visto bueno nuevo. El resumen
// nunca dice cuántas revisoras han votado ni qué han votado. Las claves de FRASES_CONDICION son las
// de `CONDITION_ORDER` del dominio (un test las cruza).

export const FRASES_CONDICION = Object.freeze({
  no_se_distingue: "el camino que registra hoy el IGN no sigue la vía",
  dentro_de_cierre: "según Catastro, el trozo cae dentro de parcelas que no son camino",
});

export const TEXTOS_RESUMEN = Object.freeze({
  sinDato: "sin dato",
  viaUna: "Indicio a verificar: por aquí debería pasar {vias}.",
  viaVarias: "Indicio a verificar: vía: sin dato; vías posibles: {vias}.",
  viaNinguna: "Indicio a verificar: vía: sin dato.",
  via: "{nombre} ({tipo}; anchura legal: {anchura})",
  trozo: "En este trozo de {longitud}, {condiciones}.",
  longitudSinDato: "longitud sin dato",
  condicionesSinDato: "sin dato de las condiciones",
  apoya: "Apoya: {lista}.",
  falta: "Falta: {lista}.",
  ningunaFuente: "ninguna fuente",
  ningunaSinDato: "ninguna fuente sin dato",
  catastroApoya: "Catastro ({fraccion} de la franja de {via})",
  catastroApoyaSinCifra: "Catastro (indicio en la franja de {via})",
  sigpacApoya: "SIGPAC ({fraccion} de la franja de {via})",
  sigpacApoyaSinCifra: "SIGPAC (indicio en la franja de {via})",
  catastroFalta: "Catastro ({motivo})",
  sigpacFalta: "SIGPAC ({motivo})",
  franjaFalta: "Parcelas en la franja: {motivo}",
  convergenciaFalta: "Convergencia de fuentes: {motivo}",
  filaFalta: "{rotulo} ({motivo})",
  fila: "{rotulo}: {valor}",
  ortofotos: "Ortofotos ({periodos})",
  ortofotoFalta: "Ortofoto {franja} ({motivo})",
  ortofotosFalta: "Ortofotos: {motivo}",
  compara: "Compara {antiguo} con {reciente}: ¿se ve un camino en {antiguo}? ¿Se ve en {reciente}? ¿Hay algo que cruce la vía (linde, valla, cultivo)?",
  sinImagenes: "No hay imágenes para comparar en este caso.",
});

// Marca de validación (como LEGAL_STATUS_TEXT_VALIDATION, ADR 0088): la huella es el SHA-256 de
// `textoCanonicoResumen()`. El módulo no la calcula (es puro y sin `crypto`); la comprueba un test.
//
// Alcance real de la aprobación: el fundador dijo «Si pls» (issue #510, 2026-12-05) a la propuesta
// del refinador, es decir, al ESQUEMA (qué es el caso, qué apoya y qué falta, qué mirar) y a las
// frases que esa propuesta trae literales. Los fragmentos derivados (Catastro/SIGPAC/ortofotos,
// «vías posibles», etc.) no los vio tal cual: `textos_aprobados_por` es null hasta que dé un visto
// bueno explícito sobre la lista final; entonces se rellena y se anota la fecha.
export const VALIDACION_RESUMEN = Object.freeze({
  esquema_aprobado_por: "fundador",
  esquema_fecha: "2026-12-05",
  textos_aprobados_por: null,
  textos_fecha: null,
  huella: "3838c093b7428dc8442c21548a38d64d86670eb9724f0b7491288c9f37dac840",
});

export function textoCanonicoResumen() {
  const ordenado = (o) => Object.fromEntries(Object.entries(o).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
  return JSON.stringify({ condiciones: ordenado(FRASES_CONDICION), textos: ordenado(TEXTOS_RESUMEN) });
}

const T = TEXTOS_RESUMEN;
const rellenar = (plantilla, valores) => plantilla.replace(/\{(\w+)\}/g, (_, k) => valores[k]);
const unicos = (xs) => [...new Set(xs)];
const lista = (xs, vacio) => (xs.length === 0 ? vacio : xs.join("; "));

function viasDelResumen(paquete) {
  const capa = paquete.capas.vias_pecuarias;
  if (capa?.estado !== "con_datos") return [];
  const vistas = new Set();
  const vias = [];
  for (const e of capa.elementos) {
    if (e.papel !== "via" || !esTextoNoVacio(e.nombre)) continue;
    const anchura =
      e.anchura_legal?.estado === "con_datos" && esTextoNoVacio(e.anchura_legal.texto) ? e.anchura_legal.texto : T.sinDato;
    const texto = rellenar(T.via, { nombre: e.nombre, tipo: esTextoNoVacio(e.tipo) ? e.tipo : T.sinDato, anchura });
    if (!vistas.has(texto)) {
      vistas.add(texto);
      vias.push(texto);
    }
  }
  return vias;
}

function lecturaResumen(l, nombreVia, claves, { apoya, falta }) {
  const { claveFraccion, textoApoya, textoApoyaSinCifra, textoFalta } = claves;
  if (!esObjeto(l)) return;
  if (l.valor === "indicio") {
    apoya.push(
      esNumero(l[claveFraccion])
        ? rellenar(textoApoya, { fraccion: fraccionTexto(l[claveFraccion]), via: nombreVia })
        : rellenar(textoApoyaSinCifra, { via: nombreVia }),
    );
  } else if (l.valor === "sin_indicio") {
    // «sin indicio» no se resume: queda en la ficha completa.
  } else {
    const motivo = esTextoNoVacio(l.motivo) ? l.motivo : esTextoNoVacio(l.valor) ? l.valor.replaceAll("_", " ") : T.sinDato;
    falta.push(rellenar(textoFalta, { motivo }));
  }
}

function fuentesDelResumen(p) {
  const acumulado = { apoya: [], falta: [] };
  const { apoya, falta } = acumulado;
  const motivo = (b) => (esTextoNoVacio(b?.motivo) ? b.motivo : T.sinDato);

  const c = p.convergencia;
  if (c.estado === "con_datos") {
    for (const f of c.filas) {
      const rotulo = esTextoNoVacio(f.rotulo) ? f.rotulo : T.sinDato;
      const texto = esTextoNoVacio(f.texto) ? f.texto.toLowerCase() : T.sinDato;
      if (f.valor === "aparece" || f.valor === "no_aparece") apoya.push(rellenar(T.fila, { rotulo, valor: texto }));
      else falta.push(rellenar(T.filaFalta, { rotulo, motivo: texto }));
    }
  } else {
    falta.push(rellenar(T.convergenciaFalta, { motivo: motivo(c) }));
  }

  const f = p.parcelas_franja;
  if (f.estado === "con_datos") {
    for (const x of f.piezas) {
      const via = esTextoNoVacio(x.via) ? x.via : T.sinDato;
      lecturaResumen(x.catastro, via, {
        claveFraccion: "fraccion_nucleo",
        textoApoya: T.catastroApoya,
        textoApoyaSinCifra: T.catastroApoyaSinCifra,
        textoFalta: T.catastroFalta,
      }, acumulado);
      lecturaResumen(x.sigpac, via, {
        claveFraccion: "fraccion_agricola",
        textoApoya: T.sigpacApoya,
        textoApoyaSinCifra: T.sigpacApoyaSinCifra,
        textoFalta: T.sigpacFalta,
      }, acumulado);
    }
  } else {
    falta.push(rellenar(T.franjaFalta, { motivo: motivo(f) }));
  }

  const i = p.imagenes;
  const anios = [];
  if (i.estado === "con_datos") {
    for (const v of i.ventanas) {
      for (const im of v.imagenes) if (esTextoNoVacio(im.periodo)) anios.push(im.periodo);
      for (const o of v.omitidas) {
        falta.push(
          rellenar(T.ortofotoFalta, {
            franja: esTextoNoVacio(o.franja) ? o.franja : T.sinDato,
            motivo: esTextoNoVacio(o.texto) ? o.texto : T.sinDato,
          }),
        );
      }
    }
    if (anios.length === 0) falta.push(rellenar(T.ortofotosFalta, { motivo: T.sinDato }));
  } else {
    falta.push(rellenar(T.ortofotosFalta, { motivo: motivo(i) }));
  }
  const periodos = unicos(anios).sort((a, b) => parseInt(a, 10) - parseInt(b, 10) || (a < b ? -1 : a > b ? 1 : 0));
  if (periodos.length > 0) apoya.push(rellenar(T.ortofotos, { periodos: periodos.join(", ") }));

  acumulado.falta = unicos(falta);
  acumulado.apoya = unicos(apoya);
  acumulado.periodos = periodos;
  return acumulado;
}

// Plantilla del caso «candidato» (paquete@2). Los indicios (#503, #567) añadirán la suya a
// PLANTILLAS_RESUMEN; un tipo desconocido no tiene resumen.
function resumenCandidato(p, entrada) {
  const vias = viasDelResumen(p);
  const intro = vias.length === 0 ? T.viaNinguna : rellenar(vias.length === 1 ? T.viaUna : T.viaVarias, { vias: vias.join("; ") });
  const condiciones = unicos(p.condiciones.filter((c) => Object.hasOwn(FRASES_CONDICION, c)).map((c) => FRASES_CONDICION[c]));
  const trozo = rellenar(T.trozo, {
    longitud: esNumero(entrada?.longitud_m) ? metrosTexto(entrada.longitud_m) : T.longitudSinDato,
    condiciones: condiciones.length === 0 ? T.condicionesSinDato : condiciones.join(" y "),
  });
  const f = fuentesDelResumen(p);
  let mirar;
  if (f.periodos.length < 2) mirar = T.sinImagenes;
  else mirar = rellenar(T.compara, { antiguo: f.periodos[0], reciente: f.periodos.at(-1) });
  return {
    tipo: "candidato",
    queEs: `${intro} ${trozo}`,
    apoya: rellenar(T.apoya, { lista: lista(f.apoya, T.ningunaFuente) }),
    falta: rellenar(T.falta, { lista: lista(f.falta, T.ningunaSinDato) }),
    mirar,
  };
}

export const PLANTILLAS_RESUMEN = Object.freeze({ candidato: resumenCandidato });

export function resumenCaso(tipo, paquete, entrada) {
  if (!Object.hasOwn(PLANTILLAS_RESUMEN, tipo)) return null;
  return PLANTILLAS_RESUMEN[tipo](paquete, entrada);
}

// `entrada` es la del índice (CA9): de ella sale la longitud, que nunca se mide aquí.
export function modeloFicha(paquete, entrada) {
  const p = paquete;
  return {
    cabecera: {
      aviso: p.aviso,
      municipio: p.municipio,
      candidato: p.candidate_id,
      huella: p.candidate_sha256,
      huellaCorta: p.candidate_sha256.slice(0, 12),
      metodo: p.metodo,
    },
    resumen: {
      condiciones: [...p.condiciones],
      confianza: confianzaTexto(p.confianza),
      longitud: metrosTexto(entrada?.longitud_m),
      caso: resumenCaso("candidato", p, entrada),
    },
    mapa: mapaModelo(p),
    imagenes: imagenesModelo(p.imagenes),
    parcelas: parcelasModelo(p.parcelas_camino),
    senales: senalesModelo(p),
    evidencia: p.evidencia.map(medidaTexto),
    discrepancias: discrepanciasModelo(p.discrepancias, p.tramo.geometria),
    medicion: medicionModelo(p.medicion),
    convergencia: convergenciaModelo(p.convergencia),
    parcelasFranja: parcelasFranjaModelo(p.parcelas_franja),
    prioridad: prioridadModelo(p.prioridad),
    desaparicion: desaparicionModelo(p.desaparicion),
    conexiones: conexionesModelo(p.conexiones),
    hojas: { sinDatos: sinDatos(p.hojas_renovacion) },
    procedencias: todasLasProcedencias(p),
  };
}
