// Comparación de vuelos (historia #864, ADR 0161; desde #1126, ADR 0181, en la ficha de un tramo):
// cortina entre un vuelo antiguo y la ortofoto actual.
// Lógica pura: sin DOM, sin imports y sin globales. La importa solo app.js, que la inyecta en el
// controlador (`vuelosDeCortina`, `modeloCortina`), en la vista de la tarjeta (textos de la línea y
// del deslizador) y en el mapa (`posicionAClip`).
//
// Los vuelos salen de la tabla `recorrido` de la colección del municipio (ADR 0155), ya validada
// por el sink: aquí solo se aceptan los del WMS histórico del IGN cuya `plantilla_url` tiene
// exactamente los parámetros del `GetMap` que escribe el sink, con la capa en un patrón cerrado. La
// cortina no compone otra URL que la del propio servidor y esa capa (Leaflet añade el encuadre de
// cada tesela en EPSG:3857, que el servidor declara). Los vuelos de la IDEM (1975 y 1991) no entran:
// su WMS responde en EPSG:3857 pero no lo declara en su `GetCapabilities` (REGISTRY.md, #864);
// siguen en el reproductor de #862.

// Servidor de las teselas de la cortina: el WMS histórico del IGN (lista blanca del ADR 0155). Como
// en el reproductor, la URL no se escribe aquí: sale de la plantilla validada (CA10; test de #85 CA1).
const PREFIJO_CORTINA = /^https:\/\/www\.ign\.es\/wms\/pnoa-historico\?/;
// Nombres de capa del WMS histórico que publica la serie (domain/comparison_image.py, `FLIGHTS`).
const CAPA_WMS = /^(?:AMS_\d{4}-\d{4}|Interministerial_\d{4}-\d{4}|Nacional_\d{4}-\d{4}|SIGPAC|OLISTAT|PNOA\d{4})$/;
// Periodo de un vuelo («1956-1957», «2009»): es también el valor de `vuelo=` en el enlace.
export const PERIODO = /^\d{4}(?:-\d{4})?$/;
// Parámetros exactos de la plantilla del sink (adapters/comparison_windows/router.py), sin `layers`.
const PARAMETROS = Object.freeze({
  bbox: "{encuadre}",
  crs: "EPSG:25830",
  format: "image/jpeg",
  height: "{alto}",
  request: "GetMap",
  service: "WMS",
  styles: "",
  version: "1.3.0",
  width: "{ancho}",
});
// Ninguna anotación por vuelo (ADR 0155 §7): si aparece, la tabla no se usa.
const CLAVES_VETADAS = ["estado", "nota", "notas", "usuario", "fecha", "huella"];
const PREFIJO_DERIVADA = "Obra derivada de ";

const objeto = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const cadena = (v) => typeof v === "string" && v.trim() !== "";

// La atribución literal del SCNE de un vuelo: la del recorrido sin «Obra derivada de » (las teselas
// de la cortina se muestran tal cual, no son una obra derivada). `null` si no lleva ese prefijo
// exacto o si no queda nada detrás.
export function atribucionLiteral(atribucion) {
  if (typeof atribucion !== "string" || !atribucion.startsWith(PREFIJO_DERIVADA)) return null;
  const resto = atribucion.slice(PREFIJO_DERIVADA.length);
  return resto.trim() === "" || resto !== resto.trim() ? null : resto;
}

// La capa (`layers`) de una plantilla del WMS histórico del IGN, o `null` si la plantilla no es
// exactamente la del sink: mismo servidor, los diez parámetros y ninguno más, cada uno una vez.
export function capaDePlantilla(plantilla) {
  if (typeof plantilla !== "string" || !PREFIJO_CORTINA.test(plantilla) || plantilla.includes("#")) return null;
  const vistos = new Map();
  for (const par of plantilla.slice(plantilla.indexOf("?") + 1).split("&")) {
    const i = par.indexOf("=");
    if (i <= 0) return null;
    const clave = par.slice(0, i);
    let valor;
    try {
      valor = decodeURIComponent(par.slice(i + 1));
    } catch {
      return null;
    }
    if (vistos.has(clave)) return null;
    vistos.set(clave, valor);
  }
  if (vistos.size !== Object.keys(PARAMETROS).length + 1) return null;
  for (const [clave, valor] of Object.entries(PARAMETROS)) if (vistos.get(clave) !== valor) return null;
  const capa = vistos.get("layers");
  return typeof capa === "string" && CAPA_WMS.test(capa) ? capa : null;
}

// Vuelos que la cortina puede ofrecer, en el orden de la tabla (cronológico):
// `[{ periodo, servidor, capa, atribucion, alt }]` (`servidor`: la plantilla hasta el «?»). Los de otro servidor (la IDEM) se saltan. Estricta con los
// del IGN: una tabla con claves vetadas, un vuelo del IGN mal formado o dos periodos iguales dan `[]`.
export function vuelosDeCortina(recorrido) {
  if (!objeto(recorrido) || !Array.isArray(recorrido.vuelos)) return [];
  if (CLAVES_VETADAS.some((k) => Object.hasOwn(recorrido, k))) return [];
  const vuelos = [];
  for (const v of recorrido.vuelos) {
    if (!objeto(v) || CLAVES_VETADAS.some((k) => Object.hasOwn(v, k))) return [];
    if (typeof v.plantilla_url !== "string" || !PREFIJO_CORTINA.test(v.plantilla_url)) continue;
    const capa = capaDePlantilla(v.plantilla_url);
    const atribucion = atribucionLiteral(v.atribucion);
    if (capa === null || atribucion === null || !cadena(v.periodo) || !PERIODO.test(v.periodo) || !cadena(v.texto_alternativo)) {
      return [];
    }
    if (vuelos.some((w) => w.periodo === v.periodo)) return [];
    const servidor = v.plantilla_url.slice(0, v.plantilla_url.indexOf("?"));
    vuelos.push({ periodo: v.periodo, servidor, capa, atribucion, alt: v.texto_alternativo });
  }
  return vuelos;
}

// El vuelo de la izquierda: el pedido si está en la lista; si no, el más antiguo con cobertura (el
// primero de la tabla). `null` sin vuelos.
export function vueloInicial(vuelos, pedido = null) {
  if (!Array.isArray(vuelos) || vuelos.length === 0) return null;
  return vuelos.find((v) => v.periodo === pedido) ?? vuelos[0];
}

// Posición en píxeles del contenedor del mapa de la línea de la cortina: la fracción `fraccion`
// (0 a 1; otra cosa vale 0,5) de la parte del mapa que no tapan los paneles (`relleno`).
export function posicionAClip(fraccion, ancho, relleno = {}) {
  const izquierda = Number.isFinite(relleno.izquierda) ? Math.max(0, relleno.izquierda) : 0;
  const derecha = Number.isFinite(relleno.derecha) ? Math.max(0, relleno.derecha) : 0;
  const f = Number.isFinite(fraccion) ? Math.min(1, Math.max(0, fraccion)) : 0.5;
  const util = Math.max(0, (Number.isFinite(ancho) ? ancho : 0) - izquierda - derecha);
  return Math.round((izquierda + f * util) * 10) / 10;
}

const rellenar = (plantilla, valores) =>
  Object.entries(valores).reduce((t, [k, v]) => t.replaceAll(`{${k}}`, String(v)), plantilla);

// Línea de la tarjeta: qué vuelo es la izquierda (la derecha es siempre la ortofoto actual).
export function lineaDeCortina(textos, periodo) {
  return rellenar(textos.linea, { periodo });
}

// Valor del deslizador para el lector de pantalla: «50 % con 1956-1957».
export function valorDeCortina(textos, porcentaje, periodo) {
  return rellenar(textos.valor, { p: Math.round(porcentaje), periodo });
}

// Modelo de la tarjeta de la comparación (puro). Solo existe con la ficha de un tramo con
// recorrido abierta (ADR 0181), así que el botón del reproductor siempre está activo. `tabla`:
// `undefined` mientras se carga el fichero del municipio, `null` si no tiene `recorrido`; `zoom` y
// `zoomMinimo`: el del mapa y el de la cortina; `pedido`: el periodo elegido (o del enlace).
// `estado`: «cargando», «sinVuelos» (sin municipio o sin vuelos del IGN aptos para la cortina: los de
// la IDEM siguen en el reproductor), «lejos» (falta zoom) o «lista».
export function modeloCortina({ municipio, tabla, zoom, zoomMinimo, pedido = null, textos }) {
  const base = { vuelos: [], vuelo: null, linea: null };
  if (municipio !== true) return { ...base, estado: "sinVuelos", mensaje: textos.sinVuelos };
  if (tabla === undefined) return { ...base, estado: "cargando", mensaje: textos.cargando };
  const vuelos = vuelosDeCortina(tabla);
  if (vuelos.length === 0) return { ...base, estado: "sinVuelos", mensaje: textos.sinVuelos };
  const vuelo = vueloInicial(vuelos, pedido);
  // Sin zoom suficiente no hay cortina: la línea no diría la verdad, solo queda el selector.
  if (Number.isFinite(zoomMinimo) && !(Number.isFinite(zoom) && zoom >= zoomMinimo)) {
    return { ...base, vuelos, vuelo, estado: "lejos", mensaje: textos.lejos };
  }
  return { ...base, vuelos, vuelo, linea: lineaDeCortina(textos, vuelo.periodo), estado: "lista", mensaje: null };
}
