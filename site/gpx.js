// GPX de un solo tramo, generado en el navegador (historia #412). Módulo puro: sin DOM, sin red, sin
// reloj (la fecha entra por parámetro). Parte de lo ya publicado en `site/datos/<capa>/<ine>.geojson`
// y de su `.procedencia.json`; nunca de Catastro ni de nada interno. Sigue el kit de campo de #213
// (`src/parcel_intel/adapters/kit_campo/formats.py`): mismo aviso, mismo creador, misma lista blanca.
//
// Cualquier fallo es un `ErrorGpx` con un código cerrado y un mensaje genérico: nunca repite el
// valor que lo provocó (una propiedad, un nombre, una referencia).

// Literales aprobados en #213 (`KIT_NOTICE`, `CREATOR`); un test los compara con el adapter de Python.
export const GPX_CREADOR = "Paso Común";
export const GPX_AVISO =
  "Tramos y trazados por comprobar sobre el terreno; no son un dictamen ni un deslinde.";

// Propiedades admitidas por capa (espejo de `ALLOWED_PROPERTIES` en `domain/kit_campo.py`). Solo
// las de `PROPIEDADES_EN_GPX` llegan al fichero; el resto se admite y se descarta.
const FICHA = ["etiqueta", "texto", "aviso", "confianza", "evidencia", "aviso_omision"];
export const PROPIEDADES_PERMITIDAS = Object.freeze({
  vias_pecuarias: Object.freeze(["nombre", "tipo", "fecha_dato", "procedencia"]),
  camino_actual: Object.freeze(["nombre", "tipo", "fecha_dato", "procedencia"]),
  // `estado_juridico` (#399) e `imagenes_comparacion` (#456) se admiten y no se exportan;
  // también `indicio`, `ids_anteriores` y `tramo` (#459).
  discrepancias: Object.freeze([
    ...FICHA,
    "criterio",
    "descripcion_criterio",
    "tipo",
    "convergencia",
    "estado_juridico",
    "imagenes_comparacion",
    "indicio",
    "ids_anteriores",
    "tramo",
    "planeamiento", // #403: se admite y no se exporta
    "revision", // #735, ADR 0129: se admite y no se exporta
    "campo", // #735, ADR 0129: se admite y no se exporta
    "informativo", // #825, ADR 0145: se admite y no se exporta
    "union", // #759, ADR 0133: se admite y no se exporta
    "resto_union", // #930, ADR 0163: se admite y no se exporta
    "recorrido", // #880, ADR 0155: se admite y no se exporta
  ]),
  candidatos: Object.freeze([
    ...FICHA,
    "imagenes_comparacion",
    "convergencia",
    "desaparicion",
    "revision",
    "recorrido", // #879, ADR 0155: se admite y no se exporta
  ]),
});

const TITULO_CAPA = Object.freeze({
  vias_pecuarias: "Vías pecuarias",
  camino_actual: "Camino actual",
  discrepancias: "Tramos por comprobar",
  candidatos: "Tramos por comprobar revisados por una persona",
});
const NOMBRE_DEFECTO = Object.freeze({
  vias_pecuarias: "Vía pecuaria (sin nombre)",
  camino_actual: "Camino actual (sin nombre)",
  discrepancias: "Tramo por comprobar",
  candidatos: "Tramo por comprobar",
});
const CONFIANZAS = new Set(["baja", "media", "alta"]);

// Partes de una clave de titularidad o de referencia catastral (`_FORBIDDEN_KEY_PARTS` de Python).
const CLAVES_VETADAS = ["titular", "propiet", "duen", "owner", "catastr", "refcat", "nif"];
// Forma de una referencia catastral (`CADASTRAL_REFERENCE_RE` de Python).
const REFERENCIA_CATASTRAL =
  /\b\d{5}[A-Z]\d{8}(?:\d{4}[A-Z]{2})?\b|\b\d{7}[A-Z]{2}\d{4}[A-Z](?:\d{4}[A-Z]{2})?\b/;

export class ErrorGpx extends Error {
  // `codigo`: "capa" | "propiedad" | "titularidad" | "procedencia" | "geometria" | "vacia" | "fecha".
  constructor(codigo) {
    super("No se ha podido generar el GPX de este tramo.");
    this.name = "ErrorGpx";
    this.codigo = codigo;
  }
}

const normalizar = (t) => t.normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase();

// Hay una clave de titularidad o catastral (también anidada) o un valor con forma de referencia.
function hayTitularidad(valor) {
  if (typeof valor === "string") return REFERENCIA_CATASTRAL.test(valor);
  if (Array.isArray(valor)) return valor.some(hayTitularidad);
  if (valor !== null && typeof valor === "object") {
    return Object.entries(valor).some(
      ([clave, interior]) =>
        CLAVES_VETADAS.some((parte) => normalizar(clave).includes(parte)) || hayTitularidad(interior),
    );
  }
  return false;
}

// Escapa el texto de un nodo o de un atributo XML y quita lo que XML 1.0 no admite (controles).
export function escaparXml(valor) {
  return String(valor)
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]/g, "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&apos;");
}

const texto = (propiedades, clave) => {
  const v = propiedades[clave];
  return typeof v === "string" && v.trim() !== "" ? v.trim() : null;
};
const lista = (v) => (Array.isArray(v) ? v : typeof v === "string" ? [v] : []);

// La procedencia del `.procedencia.json` (ya cargado) o `null` si no sirve: sin objeto, sin fuente,
// licencia o atribución, o con una redistribución distinta de `publicable` (CA4).
export function procedenciaUtil(json) {
  if (json === null || typeof json !== "object" || Array.isArray(json)) return null;
  if (json.redistribucion !== "publicable") return null;
  const fuente = typeof json.fuente === "string" ? json.fuente.trim() : "";
  const licencia = typeof json.licencia === "string" ? json.licencia.trim() : "";
  const atribucion = lista(json.atribucion)
    .filter((a) => typeof a === "string" && a.trim() !== "")
    .map((a) => a.trim());
  if (fuente === "" || licencia === "" || atribucion.length === 0) return null;
  return { fuente, licencia, atribucion };
}

// Las líneas de la geometría (EPSG:4326, [lon, lat]); un anillo de polígono es un segmento más,
// como en el kit. Lanza `geometria` si algo no es un par finito en rango, `vacia` si no hay líneas.
export function segmentosDe(geometria) {
  if (geometria === null || typeof geometria !== "object") throw new ErrorGpx("vacia");
  const { type, coordinates } = geometria;
  let lineas;
  if (type === "LineString") lineas = [coordinates];
  else if (type === "MultiLineString" || type === "Polygon") lineas = coordinates;
  else if (type === "MultiPolygon") lineas = Array.isArray(coordinates) ? coordinates.flat(1) : null;
  else throw new ErrorGpx("geometria");
  if (!Array.isArray(lineas)) throw new ErrorGpx("geometria");
  const segmentos = [];
  for (const linea of lineas) {
    if (!Array.isArray(linea)) throw new ErrorGpx("geometria");
    if (linea.length === 0) continue;
    for (const p of linea) {
      const valido =
        Array.isArray(p) &&
        p.length >= 2 &&
        Number.isFinite(p[0]) &&
        Number.isFinite(p[1]) &&
        Math.abs(p[0]) <= 180 &&
        Math.abs(p[1]) <= 90;
      if (!valido) throw new ErrorGpx("geometria");
    }
    segmentos.push(linea);
  }
  if (segmentos.length === 0) throw new ErrorGpx("vacia");
  return segmentos;
}

// Nombre y descripción del tramo, solo desde la lista blanca de su capa (como `_describe_*` de #213).
function describir(capaId, propiedades) {
  if (capaId === "vias_pecuarias" || capaId === "camino_actual") {
    const partes = [`${TITULO_CAPA[capaId]}.`, GPX_AVISO];
    const fecha = texto(propiedades, "fecha_dato");
    if (fecha !== null) partes.push(`Fecha del dato: ${fecha}.`);
    return { nombre: texto(propiedades, "nombre") ?? NOMBRE_DEFECTO[capaId], descripcion: partes.join("\n") };
  }
  const etiqueta = texto(propiedades, "etiqueta");
  const cuerpo = texto(propiedades, "texto");
  const aviso = texto(propiedades, "aviso");
  const confianza = propiedades.confianza;
  if (etiqueta === null || cuerpo === null || aviso === null || !CONFIANZAS.has(confianza)) {
    throw new ErrorGpx("propiedad");
  }
  const partes = [cuerpo, `Confianza: ${confianza}.`, aviso];
  const omision = texto(propiedades, "aviso_omision");
  if (omision !== null) partes.push(omision);
  return { nombre: etiqueta, descripcion: partes.join("\n") };
}

// Parte del nombre del fichero sacada de un dato: solo letras, cifras, «-» y «_».
const segura = (valor, maximo = 64) => {
  const limpio = String(valor).replace(/[^A-Za-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, maximo);
  return limpio === "" ? "tramo" : limpio;
};

export function nombreFichero(capaId, municipio, id) {
  return `paso-comun_${segura(capaId, 32)}_${segura(municipio, 5)}_${segura(id)}.gpx`;
}

const FECHA = /^\d{4}-\d{2}-\d{2}$/;
const punto = (n) => n.toFixed(6);

// Validaciones comunes a un tramo y a una vía entera: capa, fecha, procedencia y la feature (lista
// blanca de propiedades, sin titularidad, con líneas). Devuelve lo que necesita quien monta el fichero.
function comprobarFecha(fecha) {
  if (typeof fecha !== "string" || !FECHA.test(fecha)) throw new ErrorGpx("fecha");
}
function comprobarProcedencia(procedencia) {
  const util = procedenciaUtil(procedencia);
  if (util === null) throw new ErrorGpx("procedencia");
  return util;
}
function comprobarFeature(capaId, feature) {
  if (!Object.hasOwn(PROPIEDADES_PERMITIDAS, capaId)) throw new ErrorGpx("capa");
  const propiedades = feature?.properties;
  if (propiedades === null || typeof propiedades !== "object" || Array.isArray(propiedades)) {
    throw new ErrorGpx("propiedad");
  }
  if (hayTitularidad(propiedades)) throw new ErrorGpx("titularidad");
  const permitidas = PROPIEDADES_PERMITIDAS[capaId];
  if (Object.keys(propiedades).some((k) => !permitidas.includes(k))) throw new ErrorGpx("propiedad");
  return { propiedades, segmentos: segmentosDe(feature.geometry) };
}
const lineaProcedencia = (capaId, util) =>
  `${TITULO_CAPA[capaId]}: fuente ${util.fuente}; licencia ${util.licencia}; atribución: ${util.atribucion.join(" | ")}`;

// Monta el documento. `procedencias`: líneas ya sin repetir; `descripcion` sin la atribución.
function ensamblar({ capaId, nombre, descripcion, atribuciones, segmentos, fecha, lineas }) {
  const titulo = `Paso Común — ${TITULO_CAPA[capaId]} — ${nombre}`;
  const meta = [GPX_AVISO, `Generado el ${fecha}.`, ...lineas].join("\n");
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    `<gpx version="1.1" creator="${escaparXml(GPX_CREADOR)}" xmlns="http://www.topografix.com/GPX/1/1">`,
    " <metadata>",
    `  <name>${escaparXml(titulo)}</name>`,
    `  <desc>${escaparXml(meta)}</desc>`,
    `  <copyright author="${escaparXml(GPX_CREADOR)}">`,
    `   <year>${escaparXml(fecha.slice(0, 4))}</year>`,
    "  </copyright>",
    `  <time>${escaparXml(fecha)}T00:00:00Z</time>`,
    " </metadata>",
    " <trk>",
    `  <name>${escaparXml(nombre)}</name>`,
    `  <desc>${escaparXml(`${descripcion}\nAtribución: ${atribuciones.join(" | ")}`)}</desc>`,
    `  <type>${escaparXml(capaId)}</type>`,
    ...segmentos.flatMap((s) => [
      "  <trkseg>",
      ...s.map((p) => `   <trkpt lat="${punto(p[1])}" lon="${punto(p[0])}" />`),
      "  </trkseg>",
    ]),
    " </trk>",
    "</gpx>",
    "",
  ].join("\n");
}

// GPX 1.1 de un tramo. `entrada`: `{ capaId, municipio, id, feature, procedencia, fecha }`.
// `procedencia` es la ya cargada del `.procedencia.json` (se vuelve a validar aquí), `fecha` un
// «AAAA-MM-DD» que pone quien llama. Devuelve `{ xml, nombre }` o lanza `ErrorGpx`.
export function crearGpx({ capaId, municipio, id, feature, procedencia, fecha }) {
  if (!Object.hasOwn(PROPIEDADES_PERMITIDAS, capaId)) throw new ErrorGpx("capa");
  comprobarFecha(fecha);
  const util = comprobarProcedencia(procedencia);
  const { propiedades, segmentos } = comprobarFeature(capaId, feature);
  const { nombre, descripcion } = describir(capaId, propiedades);
  const xml = ensamblar({
    capaId,
    nombre,
    descripcion,
    atribuciones: util.atribucion,
    segmentos,
    fecha,
    lineas: [lineaProcedencia(capaId, util)],
  });
  return { xml, nombre: nombreFichero(capaId, municipio, id) };
}

// GPX 1.1 de una vía pecuaria entera (historia #413): una sola `trk` con el nombre de la vía y un
// `trkseg` por anillo de cada trozo, en el orden recibido y con las coordenadas tal cual (no se unen,
// simplifican ni inventan). `via`: `{ id, nombre }`; `trozos`: `[{ municipio, feature }]` ya ordenados;
// `procedencias`: `municipio -> .procedencia.json`; `continuacion`: el texto aprobado o `null`.
export function crearGpxVia({ via, trozos, procedencias, continuacion = null, fecha }) {
  const capaId = "vias_pecuarias";
  comprobarFecha(fecha);
  if (via === null || typeof via !== "object") throw new ErrorGpx("propiedad");
  if (!Array.isArray(trozos) || trozos.length === 0) throw new ErrorGpx("vacia");
  const utiles = new Map();
  const segmentos = [];
  for (const { municipio, feature } of trozos) {
    if (!utiles.has(municipio)) {
      const procedencia = procedencias instanceof Map ? procedencias.get(municipio) : procedencias?.[municipio];
      utiles.set(municipio, comprobarProcedencia(procedencia ?? null));
    }
    const { propiedades, segmentos: lineas } = comprobarFeature(capaId, feature);
    describir(capaId, propiedades);
    segmentos.push(...lineas);
  }
  const nombre = texto(via, "nombre") ?? NOMBRE_DEFECTO[capaId];
  const partes = [`${TITULO_CAPA[capaId]}.`, GPX_AVISO];
  if (typeof continuacion === "string" && continuacion.trim() !== "") partes.push(continuacion.trim());
  const lineas = [...new Set([...utiles.values()].map((u) => lineaProcedencia(capaId, u)))];
  const atribuciones = [...new Set([...utiles.values()].flatMap((u) => u.atribucion))];
  const xml = ensamblar({ capaId, nombre, descripcion: partes.join("\n"), atribuciones, segmentos, fecha, lineas });
  return { xml, nombre: `paso-comun_${segura(capaId, 32)}_via_${segura(via.id)}.gpx` };
}
