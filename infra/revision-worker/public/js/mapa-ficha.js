// Mapa de la ficha del candidato (historia #394, ADR 0086). La librería de mapas (`L`) y el
// documento se inyectan; ningún contenido se pasa como HTML: el tooltip de una vía es un nodo
// construido con textContent y cada atribución se escapa antes de añadirla (lección de #85).
//
//   crearMapaFicha(L, contenedor, modeloMapa, { fondos, fondoInicial, documento, textos,
//                                               capasTeselas, alFallarTesela }) -> { ponerFondo, mostrarCapa }
//
// `capasTeselas` (historia #1004): capas WMS superpuestas, apagadas hasta que se marcan.

import { estilo, estiloTrazado } from "./estilos-capas.js";

// El control de atribución de Leaflet inserta su contenido como HTML: se escapa cada texto.
export function escaparTexto(texto) {
  return String(texto)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

const CLAVE_CAPA = Object.freeze({
  vias_pecuarias: "viasPecuarias",
  camino_actual: "caminoActual",
});

const esPoligono = (g) => g?.type === "Polygon" || g?.type === "MultiPolygon";

const coleccion = (elementos) => ({
  type: "FeatureCollection",
  features: elementos.map((e, i) => ({ type: "Feature", id: i, properties: {}, geometry: e.geometria })),
});

// Camino asfaltado: no tiene clave en estilos-capas.js y no se edita la copia. Se parte del
// estilo del camino actual, más grueso y discontinuo; el color lo pone `.pc-ficha-asfaltado` en
// ficha.css con tokens.
export function estiloAsfaltado(tema = "claro") {
  const { halo, linea } = estilo("caminoActual", "normal", tema);
  return {
    halo: { ...halo, weight: 9, fill: false },
    linea: { ...linea, weight: 5, dashArray: "8 6", lineCap: "butt", fill: false, className: "pc-ficha-asfaltado" },
  };
}

// Pieza de contexto (historia #784): la pieza de la franja en trazo fino bajo el trozo retirado, que
// se pinta encima con el estilo del candidato. Se parte del estilo de las vías pecuarias.
export function estiloPieza(tema = "claro") {
  const { halo, linea } = estilo("viasPecuarias", "normal", tema);
  return {
    halo: { ...halo, weight: 4.5, fill: false },
    linea: { ...linea, weight: 1.5, opacity: 0.95, fillOpacity: 0.08, className: "pc-ficha-pieza" },
  };
}

export function crearMapaFicha(L, contenedor, modelo, opciones) {
  const { fondos = [], fondoInicial, documento, textos, alFallarTesela, tema = "claro", capasTeselas = [] } = opciones;

  const mapa = L.map(contenedor, { attributionControl: false, zoomControl: true });
  const control = L.control.attribution({ prefix: false, position: "bottomright" });
  control.addTo(mapa);

  // --- fondos -------------------------------------------------------------------------
  const teselas = new Map();
  const capaTeselas = (url, fondo, clase, zIndex) => {
    const capa = L.tileLayer(url, {
      minZoom: fondo.minZoom,
      maxZoom: fondo.maxZoom,
      tileSize: 256,
      crossOrigin: false,
      className: `pc-fondo pc-fondo--${clase}`,
      zIndex,
    });
    capa.on("tileerror", () => {
      if (typeof alFallarTesela === "function") alFallarTesela();
    });
    return capa;
  };
  for (const fondo of fondos) {
    const capas = [capaTeselas(fondo.url, fondo, fondo.id, 1)];
    if (fondo.rotulos) capas.push(capaTeselas(fondo.rotulos, fondo, "rotulos", 2));
    teselas.set(fondo.id, { fondo, capas });
  }

  // --- atribuciones: las del fondo y la procedencia de cada capa con datos (CA1) --------
  const deCapas = [];
  if (modelo.tramo.atribucion) deCapas.push(modelo.tramo.atribucion);
  for (const c of modelo.capas) {
    if (c.sinDatos === null && c.elementos.length && c.atribucion) deCapas.push(c.atribucion);
  }
  let puestas = [];
  let deFondo = [];
  // Capas WMS superpuestas (#1004): se crean apagadas; no se pide ninguna tesela hasta marcarlas.
  const wms = new Map();
  for (const c of capasTeselas) {
    const capa = L.tileLayer.wms(c.url, {
      layers: c.capas,
      version: c.version,
      format: "image/png",
      transparent: true,
      tileSize: 256,
      opacity: c.opacidad ?? 1,
      crossOrigin: false,
      className: `pc-capa-wms pc-capa-wms--${c.id}`,
      zIndex: 3,
    });
    capa.on("tileerror", () => {
      if (typeof alFallarTesela === "function") alFallarTesela();
    });
    wms.set(c.id, { capa, atribucion: c.atribucion, activa: false });
  }
  const deWms = () => [...wms.values()].filter((w) => w.activa).map((w) => w.atribucion);
  const repintarAtribuciones = () => ponerAtribuciones([...deFondo, ...deCapas, ...deWms()]);
  function ponerAtribuciones(lista) {
    for (const t of puestas) control.removeAttribution(t);
    puestas = [...new Set(lista)].map(escaparTexto);
    for (const t of puestas) control.addAttribution(t);
  }

  let fondoActual = null;
  function ponerFondo(id) {
    const nuevo = teselas.get(id);
    if (!nuevo || fondoActual === id) return;
    if (fondoActual !== null) for (const capa of teselas.get(fondoActual).capas) mapa.removeLayer(capa);
    deFondo = nuevo.fondo.atribuciones;
    repintarAtribuciones();
    for (const capa of nuevo.capas) capa.addTo(mapa);
    fondoActual = id;
  }

  // --- capas ----------------------------------------------------------------------------
  const grupos = new Map();
  function anadir(id, elementos, estilos, tooltip = null) {
    if (!elementos.length) return;
    const datos = coleccion(elementos);
    const halo = L.geoJSON(datos, { interactive: false, style: (f) => estilos(f, "halo") });
    const linea = L.geoJSON(datos, {
      style: (f) => estilos(f, "linea"),
      onEachFeature: (feature, capa) => {
        if (tooltip) capa.bindTooltip(() => tooltip(elementos[feature.id]), { sticky: true });
      },
    });
    const grupo = L.layerGroup([halo, linea]);
    grupo.addTo(mapa);
    grupos.set(id, grupo);
  }

  const porClave = (clave) => (f, parte) => estiloTrazado(clave, "normal", tema, esPoligono(f.geometry))[parte];

  const vias = modelo.capas.find((c) => c.id === "vias_pecuarias");
  const actual = modelo.capas.find((c) => c.id === "camino_actual");
  const asfaltado = modelo.capas.find((c) => c.id === "camino_asfaltado");

  // Tooltip de una vía pecuaria: nombre, tipo y anchura legal, como nodo (nunca una cadena).
  const tooltipVia = (e) => {
    const nodo = documento.createElement("div");
    nodo.className = "pc-ficha-tooltip";
    for (const texto of [e.nombre ?? "—", e.tipo, e.anchura === null ? null : textos.anchuraLegal + e.anchura]) {
      if (texto === null || texto === undefined) continue;
      const linea = documento.createElement("p");
      linea.textContent = texto;
      nodo.appendChild(linea);
    }
    return nodo;
  };

  if (vias?.sinDatos === null) anadir("vias_pecuarias", vias.elementos, porClave(CLAVE_CAPA.vias_pecuarias), tooltipVia);
  if (actual?.sinDatos === null) anadir("camino_actual", actual.elementos, porClave(CLAVE_CAPA.camino_actual));
  if (asfaltado?.sinDatos === null) {
    const e = estiloAsfaltado(tema);
    anadir("camino_asfaltado", asfaltado.elementos, (_f, parte) => ({ ...e[parte] }));
  }
  if (modelo.pieza) {
    const e = estiloPieza(tema);
    anadir("pieza", [{ geometria: modelo.pieza.geometria }], (_f, parte) => ({ ...e[parte] }));
  }
  if (modelo.zonas.sinDatos === null) {
    anadir("zonas", modelo.zonas.elementos, (f, parte) => {
      const nivel = modelo.zonas.elementos[f.id].nivel;
      return estiloTrazado(nivel, "normal", tema, esPoligono(f.geometry))[parte];
    });
  }
  anadir("tramo", [{ geometria: modelo.tramo.geometria }], porClave("candidato"));

  function mostrarCapa(id, visible) {
    const teselaWms = wms.get(id);
    if (teselaWms) {
      teselaWms.activa = Boolean(visible);
      if (visible && !mapa.hasLayer(teselaWms.capa)) teselaWms.capa.addTo(mapa);
      if (!visible && mapa.hasLayer(teselaWms.capa)) mapa.removeLayer(teselaWms.capa);
      repintarAtribuciones();
      return;
    }
    const grupo = grupos.get(id);
    if (!grupo) return;
    if (visible && !mapa.hasLayer(grupo)) grupo.addTo(mapa);
    if (!visible && mapa.hasLayer(grupo)) mapa.removeLayer(grupo);
  }

  // La atribución del fondo se pone antes de pedir ninguna tesela.
  ponerFondo(teselas.has(fondoInicial) ? fondoInicial : fondos[0]?.id);
  if (modelo.limites) mapa.fitBounds(modelo.limites, { padding: [32, 32], maxZoom: 18 });

  return { mapa, ponerFondo, mostrarCapa, capas: () => [...grupos.keys()] };
}
