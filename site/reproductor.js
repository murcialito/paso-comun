// Recorrido por los vuelos de un tramo (historia #862, ADR 0157). Lógica pura: sin DOM ni imports.
// La importa solo app.js, que la inyecta en el controlador (`fichaRecorrido`) y en el reproductor
// de vista-reproductor.js (ritmo, corte visual y textos de cada paso). Lee el bloque público
// `recorrido` del ADR 0155: la tabla de vuelos de la colección y las ventanas de cada tramo,
// alineadas con `imagenes_comparacion`. Copia lo publicado; no calcula estados ni compara imágenes.

// Servidores de la lista blanca del ADR 0155: el WMS histórico del IGN y la IDEM.
const SERVIDOR_RECORRIDO = /^https:\/\/(?:www\.ign\.es\/wms\/pnoa-historico\?|idem\.comunidad\.madrid\/)/;
// Cuatro enteros separados por «%2C» (min_x, min_y, max_x, max_y en EPSG:25830).
const ENCUADRE = /^\d{1,8}%2C\d{1,8}%2C\d{1,8}%2C\d{1,8}$/;
const HUECOS = ["{encuadre}", "{ancho}", "{alto}"];
// Ninguna anotación por vuelo ni por ventana (ADR 0155 §7): si aparece, no hay reproductor.
const CLAVES_VETADAS = ["estado", "nota", "notas", "usuario", "fecha", "huella"];
// Año a partir del cual empieza la serie reciente (PNOA): el corte visual va justo antes.
export const ANIO_SERIE_RECIENTE = 2004;

const cadena = (v) => typeof v === "string" && v.trim() !== "";
const objeto = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const positivo = (n) => typeof n === "number" && Number.isFinite(n) && n > 0;
const conVetada = (o) => CLAVES_VETADAS.some((k) => Object.hasOwn(o, k));
const punto = (p) => Array.isArray(p) && p.length === 2 && p.every((n) => typeof n === "number" && Number.isFinite(n));

// Año con que empieza un periodo («1956-1957» → 1956; «2017» → 2017); NaN si no empieza por año.
export function anioDeInicio(periodo) {
  const m = typeof periodo === "string" ? /^(\d{4})/.exec(periodo) : null;
  return m ? Number(m[1]) : Number.NaN;
}

function vueloValido(v) {
  if (!objeto(v) || conVetada(v)) return null;
  if (!cadena(v.periodo) || !positivo(v.resolucion_m) || !cadena(v.texto_alternativo)) return null;
  if (typeof v.atribucion !== "string" || !v.atribucion.startsWith("Obra derivada de ")) return null;
  const plantilla = v.plantilla_url;
  if (typeof plantilla !== "string" || !SERVIDOR_RECORRIDO.test(plantilla)) return null;
  if (!HUECOS.every((h) => plantilla.includes(h))) return null;
  if (v.aviso_fuente !== undefined && !cadena(v.aviso_fuente)) return null;
  return {
    periodo: v.periodo,
    anio: anioDeInicio(v.periodo),
    resolucionM: v.resolucion_m,
    atribucion: v.atribucion,
    alt: v.texto_alternativo,
    aviso: v.aviso_fuente ?? "",
    plantilla,
  };
}

// Trazo de la ventana de `imagenes_comparacion` en puntos de `polyline`, como la ficha.
function partesDelTrazo(trazo) {
  return (Array.isArray(trazo) ? trazo : [])
    .filter((parte) => Array.isArray(parte) && parte.length >= 2 && parte.every(punto))
    .map((parte) => parte.map(([x, y]) => `${x},${y}`).join(" "));
}

const indicesValidos = (lista, n) =>
  Array.isArray(lista) &&
  lista.length > 0 &&
  lista.every((i, k) => Number.isInteger(i) && i >= 0 && i < n && (k === 0 || i > lista[k - 1]));

// Recorrido de un tramo listo para el reproductor, o `null` (no se ofrece; la ficha queda como antes).
// `propiedades`: las del tramo; `coleccion`: las `properties` de su FeatureCollection; `config`: la
// del visor (avisos aprobados de las imágenes de los indicios). Estricto (CA6): basta un fallo.
// Devuelve `{ vuelos, ventanas: [{ ancho, alto, partes, pasos: [{ vuelo, url }] }], aviso, tipoCierre }`.
export function fichaRecorrido(propiedades, coleccion, config) {
  const tabla = coleccion?.recorrido;
  if (!objeto(tabla) || conVetada(tabla) || !Array.isArray(tabla.vuelos) || tabla.vuelos.length === 0) return null;
  const vuelos = tabla.vuelos.map(vueloValido);
  if (vuelos.some((v) => v === null)) return null;
  const crudo = propiedades?.recorrido;
  if (!Array.isArray(crudo) || crudo.length === 0) return null;
  const imagenes = propiedades?.imagenes_comparacion;
  let ventanasImagen;
  let aviso = "";
  let tipoCierre;
  if (Array.isArray(imagenes)) {
    // Tramo a verificar: `imagenes_comparacion` es la lista de ventanas (ADR 0049).
    ventanasImagen = imagenes;
    tipoCierre = "tramo";
  } else if (objeto(imagenes)) {
    // Indicio: objeto con el aviso aprobado (literal, lección de #456) y 0 o 1 ventana.
    const aprobados = [config?.textos?.avisoImagenesLimitadas, config?.textos?.revisionIndicios?.avisoImagenes];
    if (!cadena(imagenes.aviso) || !aprobados.includes(imagenes.aviso)) return null;
    if (!Array.isArray(imagenes.ventanas) || crudo.length !== 1) return null;
    ventanasImagen = imagenes.ventanas;
    aviso = imagenes.aviso;
    tipoCierre = "indicio";
  } else {
    return null;
  }
  const ventanas = [];
  for (const [k, w] of crudo.entries()) {
    if (!objeto(w) || conVetada(w) || typeof w.encuadre !== "string" || !ENCUADRE.test(w.encuadre)) return null;
    if (!indicesValidos(w.vuelos, vuelos.length)) return null;
    const base = ventanasImagen[k];
    if (!objeto(base) || !positivo(base.ancho_px) || !positivo(base.alto_px)) return null;
    const pasos = w.vuelos.map((i) => ({
      vuelo: i,
      // Solo la plantilla rellenada: el visor no compone parámetros del GetMap.
      url: vuelos[i].plantilla
        .replaceAll("{encuadre}", w.encuadre)
        .replaceAll("{ancho}", String(base.ancho_px))
        .replaceAll("{alto}", String(base.alto_px)),
    }));
    if (!pasos.every((p) => SERVIDOR_RECORRIDO.test(p.url) && !/[{}]/.test(p.url))) return null;
    ventanas.push({ ancho: base.ancho_px, alto: base.alto_px, partes: partesDelTrazo(base.trazo_px), pasos });
  }
  return {
    vuelos: vuelos.map(({ plantilla: _p, ...resto }) => resto),
    ventanas,
    aviso,
    tipoCierre,
  };
}

// Periodos de los pasos de una ventana, en su orden (el de la tabla, cronológico).
export function pasosDeVentana(recorrido, k) {
  const ventana = recorrido?.ventanas?.[k];
  if (!ventana) return [];
  return ventana.pasos.map((p) => ({ ...p, ...recorrido.vuelos[p.vuelo] }));
}

// Ritmo por defecto (CONFIG.recorrido lo puede cambiar): valores iniciales del refinamiento.
export const RITMO = Object.freeze({
  pausaBaseMs: 900,
  porAnioMs: 120,
  topeMs: 2200,
  primeroMs: 1800,
  ultimoMs: 3500,
});

// Pausa del paso `i` de una lista de periodos (CA4): el primero y el último tienen la suya; los
// demás, la base más un tanto por año transcurrido desde el vuelo anterior, con tope. Pura: solo
// depende de los años, nunca de un estado por vuelo.
export function pausaDelPaso(periodos, i, ritmo = RITMO) {
  const n = Array.isArray(periodos) ? periodos.length : 0;
  if (n === 0 || !Number.isInteger(i) || i < 0 || i >= n) return 0;
  if (i === n - 1) return ritmo.ultimoMs;
  if (i === 0) return ritmo.primeroMs;
  const salto = anioDeInicio(periodos[i]) - anioDeInicio(periodos[i - 1]);
  const anios = Number.isFinite(salto) && salto > 0 ? salto : 0;
  return Math.min(ritmo.topeMs, ritmo.pausaBaseMs + ritmo.porAnioMs * anios);
}

// Índice del primer paso de la serie reciente (año de inicio ≥ 2004) si hay pasos antiguos antes;
// -1 si no hay corte (todo antiguo, todo reciente o sin años).
export function corteVisual(periodos) {
  if (!Array.isArray(periodos)) return -1;
  const i = periodos.findIndex((p) => anioDeInicio(p) >= ANIO_SERIE_RECIENTE);
  return i > 0 && periodos.slice(0, i).every((p) => anioDeInicio(p) < ANIO_SERIE_RECIENTE) ? i : -1;
}

// Número con coma decimal y sin ceros de relleno (0.25 → «0,25»).
const numeroEs = (n) => String(Number(n.toFixed(3))).replace(".", ",");
const rellenar = (plantilla, valores) =>
  Object.entries(valores).reduce((t, [k, v]) => t.replaceAll(`{${k}}`, String(v)), plantilla);

// Textos de un paso: la línea de la tarjeta y el valor del deslizador para el lector de pantalla.
export function textoDePaso(textos, paso, i, n) {
  return {
    linea: rellenar(textos.lineaVuelo, { n: i + 1, N: n, r: numeroEs(paso.resolucionM) }),
    valor: rellenar(textos.valorDeslizador, { periodo: paso.periodo, n: i + 1, N: n }),
  };
}

export function textoDeParte(textos, k, n) {
  return rellenar(textos.parte, { k: k + 1, n });
}

export function textoPausado(textos, periodo) {
  return rellenar(textos.pausado, { periodo });
}
