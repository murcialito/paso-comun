// Mapa de los casos de un municipio (historia #760, CA2 y CA7, ADR 0134 §4). La librería de mapas
// (`L`) y el documento se inyectan. Un marcador por caso con centro: su forma, su símbolo y su
// `title` dicen el estado propio (no solo el color). El icono es un nodo construido con
// textContent (nunca una cadena HTML) y cada atribución se escapa (lección de #85). Sin popups:
// elegir un caso avisa a la página (`alElegir`), que pinta su resumen al lado del mapa.
//
//   crearMapaMunicipio(L, contenedor, { casos, fondos, fondoInicial, documento, zona, sel,
//                                       alElegir, alMover }) -> { mapa, elegir, ponerFondo }

import { escaparTexto } from "./mapa-ficha.js";

// Símbolo de cada estado propio, en texto: se ve sin color y lo lee el `title`.
export const SIMBOLOS = Object.freeze({
  pendiente: "•",
  aprobado: "✓",
  rechazado: "✕",
  dudoso: "?",
  caducada: "↻",
  completo: "■",
  en_disputa: "!",
  sin_datos: "·",
});

export function nodoSimbolo(documento, estado) {
  const nodo = documento.createElement("span");
  nodo.className = "pc-marca__simbolo";
  nodo.setAttribute("aria-hidden", "true");
  nodo.textContent = SIMBOLOS[estado] ?? SIMBOLOS.sin_datos;
  return nodo;
}

const TAM = 28;
const TAM_SEL = 36;

export function crearMapaMunicipio(L, contenedor, opciones) {
  const { casos, fondos = [], fondoInicial, documento, zona = null, sel = null, alElegir, alMover } = opciones;
  const mapa = L.map(contenedor, { attributionControl: false, zoomControl: true });
  const control = L.control.attribution({ prefix: false, position: "bottomright" });
  control.addTo(mapa);

  // --- fondos, con su atribución puesta antes de pedir ninguna tesela ----------------------
  const teselas = new Map();
  for (const fondo of fondos) {
    const capas = [fondo.url, ...(fondo.rotulos ? [fondo.rotulos] : [])].map((url, i) =>
      L.tileLayer(url, {
        minZoom: fondo.minZoom,
        maxZoom: fondo.maxZoom,
        tileSize: 256,
        crossOrigin: false,
        className: `pc-fondo pc-fondo--${i === 0 ? fondo.id : "rotulos"}`,
        zIndex: i + 1,
      }),
    );
    teselas.set(fondo.id, { fondo, capas });
  }
  let fondoActual = null;
  let puestas = [];
  function ponerFondo(id) {
    const nuevo = teselas.get(id);
    if (!nuevo || fondoActual === id) return;
    if (fondoActual !== null) for (const capa of teselas.get(fondoActual).capas) mapa.removeLayer(capa);
    for (const t of puestas) control.removeAttribution(t);
    puestas = [...new Set(nuevo.fondo.atribuciones)].map(escaparTexto);
    for (const t of puestas) control.addAttribution(t);
    for (const capa of nuevo.capas) capa.addTo(mapa);
    fondoActual = id;
  }

  // --- marcadores --------------------------------------------------------------------------
  const marcadores = new Map();
  const icono = (caso, elegido) => {
    const t = elegido ? TAM_SEL : TAM;
    return L.divIcon({
      className: `pc-marca pc-marca--${caso.estado}${elegido ? " pc-marca--sel" : ""}`,
      html: nodoSimbolo(documento, caso.estado),
      iconSize: [t, t],
      iconAnchor: [t / 2, t / 2],
    });
  };
  let elegido = null;
  function elegir(id) {
    if (!marcadores.has(id)) return null;
    if (elegido !== null && elegido !== id) {
      const previo = marcadores.get(elegido);
      previo.marcador.setIcon(icono(previo.caso, false));
    }
    const { marcador, caso } = marcadores.get(id);
    marcador.setIcon(icono(caso, true));
    elegido = id;
    alElegir?.(caso);
    return caso;
  }
  for (const caso of casos) {
    if (caso.centro === null) continue;
    const marcador = L.marker([caso.centro.lat, caso.centro.lon], {
      icon: icono(caso, false),
      title: `${caso.titulo} — ${caso.estadoTexto}`,
      alt: `${caso.titulo} — ${caso.estadoTexto}`,
      keyboard: true,
      riseOnHover: true,
    });
    marcador.on("click", () => elegir(caso.id));
    marcador.addTo(mapa);
    marcadores.set(caso.id, { marcador, caso });
  }

  ponerFondo(teselas.has(fondoInicial) ? fondoInicial : fondos[0]?.id);
  if (zona !== null) mapa.setView([zona.lat, zona.lon], zona.zoom);
  else {
    const puntos = [...marcadores.values()].map(({ caso }) => [caso.centro.lat, caso.centro.lon]);
    if (puntos.length) mapa.fitBounds(puntos, { padding: [40, 40], maxZoom: 15 });
  }
  if (sel !== null) elegir(sel);
  mapa.on("moveend", () => {
    const c = mapa.getCenter();
    alMover?.({ lat: c.lat, lon: c.lng, zoom: mapa.getZoom() });
  });

  return { mapa, elegir, ponerFondo, marcadores: () => [...marcadores.keys()] };
}
