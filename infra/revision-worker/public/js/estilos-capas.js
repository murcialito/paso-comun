// Estilos de capa del sistema de diseño Paso Común (historia #165, ADR 0046).
//
// Módulo puro: sin DOM, sin la librería de mapas y sin globales. Los valores y la aritmética son
// los de `docs/design-system/site/js/estilos-capas.js` (un test los compara con el original).
// Cada capa se dibuja dos veces: un halo oscuro debajo y la línea encima, para que se lea sobre
// la ortofoto. La diferencia entre capas nunca depende solo del color: también grosor y patrón.

export const CLAVES = Object.freeze([
  "viasPecuarias",
  "caminoActual",
  "trazadoHistorico",
  "indicioBaja",
  "indicioMedia",
  "indicioAlta",
  "indicioSinConfirmar",
  "indicioInformativo",
  "candidato",
  "montesUtilidadPublica",
  "servidumbreCauces",
  "planeamiento",
  "nomenclatorNgbe",
]);

const ESTADOS = Object.freeze(["normal", "hover", "seleccionado"]);
const TEMAS = Object.freeze(["claro", "oscuro"]);

function congelar(objeto) {
  for (const valor of Object.values(objeto)) {
    if (valor !== null && typeof valor === "object") congelar(valor);
  }
  return Object.freeze(objeto);
}

const claro = {
  // Vías pecuarias: banda ancha continua (cartografía informativa, no deslinde).
  viasPecuarias: { color: "#e69f00", weight: 6, opacity: 0.9, dashArray: null, lineCap: "butt", halo: { color: "#1b1408", extra: 3, opacity: 0.55 } },
  // Camino actual (IGN, sin asfaltar): línea fina continua, clara.
  caminoActual: { color: "#fdf3c4", weight: 2.5, opacity: 1, dashArray: null, lineCap: "round", halo: { color: "#1b1b17", extra: 3, opacity: 0.75 } },
  // Trazado histórico (planimetrías): discontinua.
  trazadoHistorico: { color: "#e3a6d0", weight: 3, opacity: 1, dashArray: "10 7", lineCap: "butt", halo: { color: "#2a1424", extra: 3, opacity: 0.6 } },
  // Tramos por comprobar (indicios): punteado; la confianza sube con el tamaño y la densidad del
  // punto. Color neutro desde #1108: es estado, no alarma. Desde #1126, punto claro con contorno
  // grafito: se lee sobre el azul de la vía pecuaria (claro y oscuro), la ortofoto y el mapa.
  indicioBaja: { color: "#f5f5f5", weight: 5, opacity: 0.85, dashArray: "1 12", lineCap: "round", halo: { color: "#24272a", extra: 3, opacity: 0.9, dashArray: "1 12" } },
  indicioMedia: { color: "#f5f5f5", weight: 7, opacity: 0.95, dashArray: "1 11", lineCap: "round", halo: { color: "#24272a", extra: 3, opacity: 0.9, dashArray: "1 11" } },
  indicioAlta: { color: "#f5f5f5", weight: 9, opacity: 1, dashArray: "1 10", lineCap: "round", halo: { color: "#24272a", extra: 3, opacity: 0.9, dashArray: "1 10" } },
  // Indicio revisado a mano «sin confirmar» (historia #736): no desaparece, pero se lee distinto de
  // los tres de confianza (punteado azul) y del atenuado de #478 (el mismo estilo, más fino):
  // gris, raya corta discontinua de cabo recto y menos opacidad. No es parte del sistema de diseño.
  indicioSinConfirmar: { color: "#8a9096", weight: 5, opacity: 0.8, dashArray: "9 6", lineCap: "butt", halo: { color: "#15181b", extra: 3, opacity: 0.6, dashArray: "9 6" } },
  // Tramos revisados (historia #171): raya y punto, en el mismo neutro que los indicios (#1108);
  // se distingue por patrón. No es parte del sistema de diseño original (docs/design-system).
  // Historia #825: capa informativa (prioridad baja); menos enfática que `indicioBaja` y distinta
  // de `indicioSinConfirmar`. Valor inicial a revisar con el fundador (ADR 0145).
  indicioInformativo: { color: "#9db8a4", weight: 3, opacity: 0.75, dashArray: "2 8", lineCap: "round", halo: { color: "#17201a", extra: 3, opacity: 0.45, dashArray: "2 8" } },
  candidato: { color: "#f5f5f5", weight: 4, opacity: 1, dashArray: "14 6 2 6", lineCap: "butt", halo: { color: "#24272a", extra: 3, opacity: 0.9, dashArray: "14 6 2 6" } },
  // Montes de utilidad pública (historia #226): capa de contexto, no indicio. Contorno verde fino y
  // continuo con relleno tenue y halo discreto; sin punteado.
  montesUtilidadPublica: { color: "#3c8d4f", weight: 2, opacity: 0.95, dashArray: null, lineCap: "round", halo: { color: "#0f1f13", extra: 2, opacity: 0.4 } },
  // Zona de servidumbre aproximada de los cauces (historia #355): contexto, la más fina de todas.
  // Gris azulado apagado, continuo, con relleno tenue; ni punteado ni raya.
  servidumbreCauces: { color: "#5b7f95", weight: 1.5, opacity: 0.9, dashArray: null, lineCap: "round", halo: { color: "#101a20", extra: 2, opacity: 0.35 } },
  // Planeamiento (historia #402): contexto, contorno neutro gris violáceo, continuo, de grosor propio y
  // relleno muy tenue; ni punteado ni raya.
  planeamiento: { color: "#7a6a99", weight: 3, opacity: 0.85, dashArray: null, lineCap: "round", halo: { color: "#1a1524", extra: 2, opacity: 0.3 } },
  // Puntos del NGBE (historia #633): contexto, círculo pequeño azul verdoso apagado con relleno propio.
  nomenclatorNgbe: { color: "#1d6f8a", weight: 1.5, opacity: 0.95, dashArray: null, lineCap: "round", halo: { color: "#0d1b20", extra: 2, opacity: 0.4 } },
};

// Modo oscuro: la ortofoto se atenúa por CSS; las líneas suben un punto de luminosidad.
const oscuro = JSON.parse(JSON.stringify(claro));
oscuro.viasPecuarias.color = "#f2b33d";
oscuro.caminoActual.color = "#fff6d6";
oscuro.trazadoHistorico.color = "#edb9dd";
oscuro.indicioSinConfirmar.color = "#b9c0c6";
oscuro.indicioInformativo.color = "#c4dccb";
oscuro.montesUtilidadPublica.color = "#6fc185";
oscuro.servidumbreCauces.color = "#9dbfd3";
oscuro.planeamiento.color = "#b9aad6";
oscuro.nomenclatorNgbe.color = "#6cc1dc";

export const BASE = congelar({
  claro,
  oscuro,
  seleccionHalo: { claro: "#ffffff", oscuro: "#e8ebe8" },
});

// Paletas de los modos (historia #856, ADR 0154). Sustituciones parciales por clave sobre `BASE`:
// solo `color`, `opacity`, `halo.color` y `halo.opacity`, nunca el patrón ni el grosor, para que la
// diferencia entre capas siga sin depender solo del color. `base` es `BASE` tal cual.
// «hiloRoto» (modo Caminos): el camino (vía pecuaria) es el único color, en azul; los tramos por
// comprobar van en el neutro de `BASE` con su punteado de siempre (historia #1108: sin rojo,
// bermellón, naranja ni ámbar; test de tono).
const hiloRoto = (tema) => ({
  viasPecuarias: { color: tema === "claro" ? "#0072b2" : "#56b4e9", halo: { color: "#0b1e2c" } },
});
// «hiloFino» (modo Historia, historia #864): los colores de `hiloRoto` sobre una imagen que hay que
// poder leer. Lo fino lo da `TRAZO`.
export const PALETAS = congelar({
  base: { claro: {}, oscuro: {} },
  hiloRoto: { claro: hiloRoto("claro"), oscuro: hiloRoto("oscuro") },
  hiloFino: { claro: hiloRoto("claro"), oscuro: hiloRoto("oscuro") },
});

// Historia #864 (ADR 0161, enmienda del ADR 0154): trazo de una paleta. Un factor de grosor común a
// todas las claves (de la línea y del halo), así que la diferencia de grosor entre capas se conserva,
// y otro del relleno de los polígonos. El patrón no cambia nunca. Las paletas sin entrada, igual.
export const TRAZO = congelar({
  hiloFino: { grosor: 0.6, relleno: 0.4 },
});

const CAMPOS_PALETA = Object.freeze(["color", "opacity"]);
// La entrada de `BASE` de una clave con la paleta aplicada (copia; `BASE` no cambia).
function basePaleta(clave, tema, paleta) {
  if (!Object.hasOwn(PALETAS, paleta)) throw new Error(`Paleta desconocida: ${paleta}`);
  const b = BASE[tema][clave];
  const s = PALETAS[paleta][tema][clave];
  const t = Object.hasOwn(TRAZO, paleta) ? TRAZO[paleta] : null;
  if (s === undefined && t === null) return b;
  const r = { ...b, halo: { ...b.halo } };
  if (t !== null) {
    r.weight = redondear(b.weight * t.grosor);
    r.halo.extra = redondear(b.halo.extra * t.grosor);
  }
  if (s === undefined) return r;
  for (const campo of CAMPOS_PALETA) if (s[campo] !== undefined) r[campo] = s[campo];
  for (const campo of CAMPOS_PALETA) if (s.halo?.[campo] !== undefined) r.halo[campo] = s.halo[campo];
  return r;
}

// Opacidad del relleno de los polígonos (decisión de producto de #165, ADR 0046).
export const RELLENO = congelar({
  viasPecuarias: 0.15,
  montesUtilidadPublica: 0.12,
  servidumbreCauces: 0.1,
  planeamiento: 0.05,
  nomenclatorNgbe: 0.6,
  indicioBaja: 0.1,
  indicioMedia: 0.1,
  indicioAlta: 0.1,
  indicioSinConfirmar: 0.06,
  indicioInformativo: 0.05,
});

// Radio de los puntos por estado (historia #633, primera capa de puntos del visor).
export const RADIO_PUNTO = congelar({ normal: 5, hover: 6, seleccionado: 7 });

// Atenuado de los rasgos de los municipios vecinos (historia #478): factores sobre el estilo normal,
// por tema. Valores iniciales NO validados, a revisar con el fundador con las capturas. Solo afecta
// al estado «normal»: hover y seleccionado mantienen su estilo (la ficha abierta se ve como siempre).
export const ATENUADO = congelar({
  claro: { grosor: 0.6, opacidad: 0.5, haloOpacidad: 0.4 },
  oscuro: { grosor: 0.6, opacidad: 0.55, haloOpacidad: 0.45 },
});

const redondear = (n) => Math.round(n * 100) / 100;

// Grosor según el zoom (historia #1108): los grosores de `BASE` son los de cerca; de lejos todo se
// afina para que se vea el mapa de fondo. Interpolación lineal entre [zoom, factor]. La zona de
// toque no depende de esto (diana de mapa.js).
export const GROSOR_ZOOM = congelar([
  [9, 0.3],
  [11, 0.4],
  [13, 0.65],
  [15, 1],
]);
const LINEA_MIN = 1;
const HALO_MIN = 1.5;

// Factor de grosor a un zoom; 1 si no se conoce el zoom.
export function factorZoom(zoom) {
  if (!Number.isFinite(zoom)) return 1;
  const [primero] = GROSOR_ZOOM;
  if (zoom <= primero[0]) return primero[1];
  for (let i = 1; i < GROSOR_ZOOM.length; i += 1) {
    const [z0, f0] = GROSOR_ZOOM[i - 1];
    const [z1, f1] = GROSOR_ZOOM[i];
    if (zoom <= z1) return redondear(f0 + ((f1 - f0) * (zoom - z0)) / (z1 - z0));
  }
  return GROSOR_ZOOM[GROSOR_ZOOM.length - 1][1];
}

function aZoom(b, zoom) {
  const f = factorZoom(zoom);
  if (f === 1) return b;
  const weight = redondear(Math.max(Math.min(LINEA_MIN, b.weight), b.weight * f));
  const extra = redondear(Math.max(Math.min(HALO_MIN, b.halo.extra), b.halo.extra * f));
  return { ...b, weight, halo: { ...b.halo, extra } };
}

// Devuelve { halo, linea } nuevos en cada llamada. Error si clave, estado o tema no existen.
// `atenuado` (#478): línea y halo más finos y translúcidos; la diferencia entre capas (patrón y
// grosor relativo) se conserva porque el factor es el mismo para todas.
// `paleta` (#856): una clave de `PALETAS`, aplicada antes del atenuado; error si no existe.
export function estilo(clave, estado = "normal", tema = "claro", atenuado = false, paleta = "base", zoom = null) {
  if (!TEMAS.includes(tema)) throw new Error(`Tema desconocido: ${tema}`);
  if (!ESTADOS.includes(estado)) throw new Error(`Estado desconocido: ${estado}`);
  if (!CLAVES.includes(clave)) throw new Error(`Capa desconocida: ${clave}`);
  const b = aZoom(basePaleta(clave, tema, paleta), zoom);
  const linea = { color: b.color, weight: b.weight, opacity: b.opacity, dashArray: b.dashArray, lineCap: b.lineCap, lineJoin: "round" };
  const halo = { color: b.halo.color, weight: b.weight + b.halo.extra, opacity: b.halo.opacity, dashArray: b.halo.dashArray || null, lineCap: b.lineCap, lineJoin: "round", interactive: false };
  if (atenuado === true && estado === "normal") {
    const f = ATENUADO[tema];
    linea.weight = redondear(b.weight * f.grosor);
    linea.opacity = redondear(b.opacity * f.opacidad);
    halo.weight = redondear(linea.weight + b.halo.extra * f.grosor);
    halo.opacity = redondear(b.halo.opacity * f.haloOpacidad);
  }
  if (estado === "hover") {
    linea.weight += 2;
    linea.opacity = 1;
    halo.weight += 2;
    halo.opacity = Math.min(1, halo.opacity + 0.15);
  } else if (estado === "seleccionado") {
    linea.weight += 2;
    linea.opacity = 1;
    halo.color = BASE.seleccionHalo[tema];
    halo.weight = linea.weight + 5;
    halo.opacity = 0.95;
  }
  return { halo, linea };
}

// ESTILOS[tema][clave][estado] -> { halo, linea }, precalculado.
export const ESTILOS = congelar(
  Object.fromEntries(
    TEMAS.map((t) => [
      t,
      Object.fromEntries(
        CLAVES.map((c) => [c, Object.fromEntries(ESTADOS.map((e) => [e, estilo(c, e, t)]))]),
      ),
    ]),
  ),
);

// Estilo de un trazado concreto. El halo es solo contorno; la línea de un polígono lleva además
// un relleno tenue del color de la línea si la capa tiene `RELLENO` (CA7).
export function estiloTrazado(clave, estado, tema, poligono, atenuado = false, paleta = "base", zoom = null) {
  const { halo, linea } = estilo(clave, estado, tema, atenuado, paleta, zoom);
  halo.fill = false;
  // #864: una paleta con `TRAZO` aclara también el relleno de los polígonos.
  const factor = Object.hasOwn(TRAZO, paleta) ? TRAZO[paleta].relleno : 1;
  const relleno = Object.hasOwn(RELLENO, clave) ? redondear(RELLENO[clave] * factor) : null;
  if (poligono && relleno !== null) {
    linea.fill = true;
    linea.fillColor = linea.color;
    linea.fillOpacity = estado === "normal" ? relleno : relleno + 0.1;
  } else {
    linea.fill = false;
  }
  return { halo, linea };
}

// Franja de las vías pecuarias en modo recorrer (historia #409): relleno y borde más visibles que
// el estilo normal para leerse a pleno sol; la vía más cercana a la posición, aún más. Valores
// iniciales, no validados. El relleno usa `evenodd` para respetar huecos y multipolígonos. No
// depende de ningún dato de anchura: es la misma geometría ya publicada.
export const RECORRER = congelar({
  claro: {
    general: { fillOpacity: 0.3, weight: 8, opacity: 1 },
    cercana: { fillOpacity: 0.5, weight: 11, opacity: 1, color: "#ffe14d" },
  },
  oscuro: {
    general: { fillOpacity: 0.35, weight: 8, opacity: 1 },
    cercana: { fillOpacity: 0.55, weight: 11, opacity: 1, color: "#fff0a8" },
  },
});

// { halo, linea } de un trazado de vía pecuaria con el modo recorrer activo (`destacada`: la más
// cercana). Parte del estilo normal de la capa y solo cambia relleno, grosor y, si está
// destacada, color. Los demás estados (hover, seleccionado) siguen mandando sobre este.
export function estiloFranjaRecorrer(destacada, tema, poligono = true, paleta = "base", zoom = null) {
  const { halo, linea } = estiloTrazado("viasPecuarias", "normal", tema, poligono, false, paleta, zoom);
  const r = RECORRER[tema][destacada ? "cercana" : "general"];
  const grosor = redondear(r.weight * factorZoom(zoom));
  linea.weight = grosor;
  linea.opacity = r.opacity;
  if (r.color !== undefined) linea.color = r.color;
  halo.weight = grosor + 3;
  if (poligono) {
    linea.fill = true;
    linea.fillColor = r.color ?? linea.color;
    linea.fillOpacity = r.fillOpacity;
    linea.fillRule = "evenodd";
  }
  return { halo, linea };
}

// El tema forzado por la persona gana; si no, manda la preferencia del sistema.
export function temaDe(forzado, prefiereOscuro) {
  if (forzado === "claro" || forzado === "oscuro") return forzado;
  return prefiereOscuro ? "oscuro" : "claro";
}

// Cobertura (historia #185): velo gris sobre lo que aún no tiene datos y contorno de cada
// municipio cubierto, con un halo claro para que se lea sobre el mapa y la ortofoto. No es
// una capa de trazados: no entra en CLAVES ni en el sistema de diseño original de #165.
export const COBERTURA = congelar({
  claro: {
    velo: { color: "#2e3430", opacity: 0.22 },
    borde: { color: "#2f6b3f", weight: 2.5, opacity: 1 },
    halo: { color: "#ffffff", weight: 4, opacity: 0.45 },
    activo: { color: "#2f6b3f", weight: 3.5, opacity: 1 },
  },
  oscuro: {
    velo: { color: "#000000", opacity: 0.28 },
    borde: { color: "#7cc290", weight: 2.5, opacity: 1 },
    halo: { color: "#151816", weight: 4, opacity: 0.45 },
    activo: { color: "#95d0a6", weight: 3.5, opacity: 1 },
  },
});
