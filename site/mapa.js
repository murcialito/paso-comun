// ÚNICO módulo del sitio que usa la librería de mapas (historia #85, ADR 0037; rediseño #185,
// ADR 0051).
//
// Leaflet 1.9.4 se carga antes como script clásico (`vendor/leaflet/leaflet.js`) y deja su
// global. Cambiar a MapLibre GL es reescribir este fichero con la misma interfaz:
//
//   crearMapa(contenedor, { fondos, fondoInicial, encuadreInicial, alFallarTesela, tema,
//                           alPulsarFondo, relleno, animar }) -> Mapa
//   Mapa.ponerFondo(id)                                  // uno de `fondos`
//   Mapa.anadirCapa(id, geojson, { clave | claveDe, orden, alPulsar, atenuar })
//   Mapa.reestilar(capaId, atenuar)   // #478: cambia qué rasgos van atenuados sin recrear la capa
//        // clave: una de CLAVES; claveDe(propiedades) -> clave; alPulsar(propiedades, idRasgo)
//   Mapa.seleccionar(capaId, idRasgo) -> boolean         // resalta un trazado; false si no está
//   Mapa.deseleccionar()
//   Mapa.encuadrarRasgo(capaId, idRasgo)
//   Mapa.resaltarVia(capaId, [idRasgo], { encuadrar }) -> boolean  // #405: resalta y encuadra varios; quitarResaltadoVia()
//   Mapa.ponerCobertura(geojson, { etiqueta, zoomEtiqueta, alPulsarMunicipio, alPulsarEtiqueta })
//   Mapa.resaltarMunicipio(ine | null)
//   Mapa.ponerTema("claro" | "oscuro")
//   Mapa.ponerPaleta(id)              // #856: una clave de PALETAS; repinta sin recrear capas
//   Mapa.ponerEtiquetas({ capaId: texto })  // #856: rótulo fijo y pulsable (#974), desde `etiquetasZoomMin`
//                                           // #866: texto o función (propiedades del rasgo) -> texto
//   Mapa.quitarCapa(id)
//   Mapa.mostrarCapa(id, visible)
//   Mapa.encuadrar([oeste, sur, este, norte])           // lon/lat EPSG:4326
//   Mapa.ponerAtribuciones(textos, entidades)           // lista completa, en texto plano; entidades (#1126)
//   Mapa.encuadreActual() -> [oeste, sur, este, norte] | null   // lo que se ve ahora (#407)
//   Mapa.zoomActual() -> number | null                            // zoom del mapa (#878)
//   (opción `alTerminarMovimiento()`: se llama al terminar cada movimiento o zoom, #407)
//   Mapa.pedirPunto(alPulsar)       // un clic devuelve [lon, lat] y sale del modo (#369)
//   Mapa.cancelarPunto()            // sale del modo punto sin llamar a nada (Escape, en app.js)
//   Mapa.ponerMarcaPunto([lon, lat] | null)
//   Mapa.geometriaDe(capaId, idRasgo) -> geometría GeoJSON | null
//   Mapa.ponerCortina({ servidor, capaWms, limites, zoomMinimo, alFallar })  // #864: vuelo WMS a la izquierda
//   Mapa.moverCortina(fraccion)     // 0..1 de lo que no tapan los paneles; sin argumento, recoloca
//   Mapa.quitarCortina()            // quita la capa y cancela sus teselas
//
// Sin popups: al pulsar un trazado se llama a `alPulsar` y la ficha la pinta la vista en su
// panel (historia #185).

import { CLAVES, COBERTURA, RADIO_PUNTO, estiloFranjaRecorrer, estiloTrazado, factorZoom } from "./estilos-capas.js";

// Zoom desde el que se piden los rótulos de la ortofoto (historia #864).
// Historia #971: esperas (ms) antes de cada reintento de una tesela de la cortina; el número de
// reintentos es su longitud.
export const ESPERAS_REINTENTO_TESELA = [600, 1800];
const ROTULOS_ZOOM_MINIMO = 7;
// Historia #1135: niveles cuyas teselas de rótulos traen nombres dibujados dos veces (en el propio
// servicio; REGISTRY.md «IGNBaseOrto»). No se piden: se escalan las del nivel inferior más cercano.
const NIVELES_ROTULOS_DUPLICADOS = [14];
// Historia #1127: desde este zoom los tramos se ven solos y sus puntos se quitan.
export const ZOOM_SIN_PUNTOS = 14;
const ESTILO_PUNTO = Object.freeze({ radius: 6, color: "#24272a", weight: 3, opacity: 1, fillColor: "#f5f5f5", fillOpacity: 1 });
// Marca del punto de un aviso: el estilo del tramo seleccionado, en círculo (historia #369).
const CLAVE_MARCA_PUNTO = "candidato";

const esPoligono = (feature) =>
  ["Polygon", "MultiPolygon"].includes(feature?.geometry?.type);

const esPunto = (feature) => feature?.geometry?.type === "Point";

// Historia #633: un punto se pinta como círculo (sin icono de imagen); el halo es otro círculo
// debajo, más grande. `radio` es el del estado normal.
const radioPunto = (estado) => RADIO_PUNTO[estado] ?? RADIO_PUNTO.normal;
const pointToLayerDe = (pane, halo) => (_feature, latlng) =>
  L.circleMarker(latlng, { pane, radius: radioPunto("normal") + (halo ? 2 : 0), interactive: !halo });

// El control de atribución de Leaflet inserta su contenido como HTML: se escapa cada texto
// para que llegue como texto plano.
export function escaparTexto(texto) {
  return String(texto)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

// Anillos exteriores de los polígonos de una colección (para los huecos del velo).
export function anillosExteriores(geojson) {
  const anillos = [];
  for (const feature of geojson?.features ?? []) {
    const g = feature?.geometry;
    if (g?.type === "Polygon" && Array.isArray(g.coordinates?.[0])) anillos.push(g.coordinates[0]);
    if (g?.type === "MultiPolygon") {
      for (const poligono of g.coordinates ?? []) {
        if (Array.isArray(poligono?.[0])) anillos.push(poligono[0]);
      }
    }
  }
  return anillos;
}

// Velo: el mundo (en Web Mercator) con un hueco por municipio cubierto.
export function veloCobertura(geojson) {
  const mundo = [[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]];
  return {
    type: "Feature",
    properties: {},
    geometry: { type: "Polygon", coordinates: [mundo, ...anillosExteriores(geojson)] },
  };
}

// Ancho mínimo (px) del trazo invisible que recibe el clic o el toque de un rasgo atenuado (#478).
const DIANA_MIN = 10;
// Historia #1108: ancho mínimo de la diana de las capas pulsables, cómodo para el dedo.
const DIANA_TOQUE = 16;

// Botón «Fuentes» (#884): pliega y despliega el control de atribución. Los textos de atribución
// no cambian; solo se muestran tras un toque en pantallas estrechas. Usa `L` aquí (ADR 0037).
// Historia #1126 (CA9): delante del botón, una línea con las entidades de las capas visibles y del
// fondo («IGN · Comunidad de Madrid · Paso Común»), que se pone con `textContent`.
function crearBotonFuentes(L, mapa, atribucion) {
  const Boton = L.Control?.extend?.({
    options: { position: "bottomright" },
    onAdd() {
      const div = L.DomUtil.create("div", "pc-atrib-control");
      const entidades = L.DomUtil.create("span", "pc-atrib-entidades", div);
      const boton = L.DomUtil.create("button", "pc-atrib-boton", div);
      boton.type = "button";
      boton.setAttribute("aria-expanded", "false");
      const icono = L.DomUtil.create("span", "", boton);
      icono.setAttribute("aria-hidden", "true");
      icono.textContent = "ⓘ";
      boton.append(" Fuentes");
      L.DomEvent?.disableClickPropagation?.(div);
      return div;
    },
  });
  if (!Boton) return { vincular() {}, ponerEntidades() {} };
  const control = new Boton();
  control.addTo(mapa);
  return {
    ponerEntidades(lista) {
      const zona = control.getContainer?.()?.querySelector?.(".pc-atrib-entidades");
      if (zona) zona.textContent = Array.isArray(lista) ? lista.join(" · ") : "";
    },
    vincular() {
      const caja = atribucion.getContainer?.();
      const boton = control.getContainer?.()?.querySelector?.("button");
      if (!caja || !boton) return;
      caja.id = "pc-atribucion";
      boton.setAttribute("aria-controls", "pc-atribucion");
      const poner = (abierta) => {
        caja.classList.toggle("pc-atrib--plegada", !abierta);
        boton.setAttribute("aria-expanded", String(abierta));
      };
      poner(false);
      boton.addEventListener("click", () => poner(boton.getAttribute("aria-expanded") !== "true"));
      mapa.on("click movestart", () => poner(false));
      caja.addEventListener("keydown", (e) => { if (e.key === "Escape") { poner(false); boton.focus(); } });
      boton.addEventListener("keydown", (e) => { if (e.key === "Escape") poner(false); });
    },
  };
}

export function crearMapa(contenedor, opciones) {
  const L = globalThis.L;
  if (!L) throw new Error("La librería de mapas no está cargada");
  const {
    fondos,
    fondoInicial,
    encuadreInicial,
    alFallarTesela,
    tema: temaInicial = "claro",
    alPulsarFondo,
    alTerminarMovimiento,
    // Historia #1150: `(suelta)` cuando la vista deja de seguir a la posición o vuelve a seguirla.
    alSoltarPosicion,
    relleno = () => ({ arriba: 0, derecha: 0, abajo: 0, izquierda: 0 }),
    animar = true,
    // Historia #856: zoom desde el que se ven los rótulos de `ponerEtiquetas`.
    etiquetasZoomMin = 15,
    // Historia #1108: diana ancha e invisible en las capas pulsables (la pide app.js).
    dianaPulsables = false,
    // Historia #864: `posicionAClip(fraccion, ancho, relleno)` de cortina.js (la inyecta app.js).
    posicionCortina = (f, ancho, r) => r.izquierda + f * (ancho - r.izquierda - r.derecha),
  } = opciones;

  const mapa = L.map(contenedor, {
    attributionControl: false,
    zoomControl: false,
    zoomAnimation: animar,
    fadeAnimation: animar,
    markerZoomAnimation: animar,
  });
  L.control?.zoom?.({ position: "bottomright" })?.addTo(mapa);
  // Historia #884: en pantallas estrechas la atribución sale plegada tras el botón «Fuentes»
  // (el CSS solo pliega bajo 900 px; en escritorio el botón no se ve y el texto sigue a la vista).
  // Se añade antes el botón: en la esquina inferior Leaflet apila lo último encima, y así el texto
  // desplegado queda sobre el botón.
  const control = L.control.attribution({ prefix: false, position: "bottomright" });
  const botonFuentes = crearBotonFuentes(L, mapa, control);
  control.addTo(mapa);
  botonFuentes.vincular();
  // Modo punto (historia #369): el siguiente clic, sobre el fondo o sobre un trazado, da el punto.
  let alPulsarPunto = null;
  const elementoMapa = () => mapa.getContainer?.() ?? null;
  // Devuelve si el modo punto estaba activo.
  function salirDelModoPunto() {
    const activo = alPulsarPunto !== null;
    alPulsarPunto = null;
    elementoMapa()?.classList?.remove("pc-mapa--punto");
    return activo;
  }
  function entregarPunto(evento) {
    const destino = alPulsarPunto;
    salirDelModoPunto();
    const lat = evento?.latlng?.lat;
    const lon = evento?.latlng?.lng;
    if (Number.isFinite(lon) && Number.isFinite(lat)) destino([lon, lat]);
  }
  mapa.on?.("click", (evento) => {
    if (alPulsarPunto !== null) entregarPunto(evento);
    else if (typeof alPulsarFondo === "function") alPulsarFondo();
  });

  // Historia #407: un solo aviso al terminar de moverse (no en cada evento intermedio).
  if (typeof alTerminarMovimiento === "function") mapa.on?.("moveend", () => alTerminarMovimiento());

  // Encuadre visible como [oeste, sur, este, norte] (EPSG:4326), o null si aún no hay vista.
  function encuadreActual() {
    const b = mapa.getBounds?.();
    if (!b || typeof b.getWest !== "function") return null;
    const caja = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
    return caja.every((n) => Number.isFinite(n)) ? caja : null;
  }

  // Zoom actual (historia #878), o null si el mapa aún no lo sabe.
  function zoomActual() {
    const z = mapa.getZoom?.();
    return Number.isFinite(z) ? z : null;
  }

  const opcionesEncuadre = () => {
    const r = relleno();
    return {
      paddingTopLeft: [r.izquierda + 16, r.arriba + 16],
      paddingBottomRight: [r.derecha + 16, r.abajo + 16],
      animate: animar,
    };
  };

  // --- fondos ---------------------------------------------------------------------------
  // Cada fondo es una o dos capas de teselas: la imagen y, si la tiene, sus rótulos encima
  // (siempre por debajo de los trazados, que van en panes propios).
  const teselas = new Map();
  let fondoActual = null;
  const capaTeselas = (url, fondo, clase, zIndex) => {
    const capa = L.tileLayer(url, {
      minZoom: fondo.minZoom,
      maxZoom: fondo.maxZoom,
      tileSize: 256,
      crossOrigin: false,
      className: `pc-fondo pc-fondo--${clase}`,
      zIndex,
    });
    // Un fallo de tesela no toca las capas vectoriales: solo se avisa (CA10 de #85). #864: los
    // rótulos no cuentan: el IGN no sirve teselas de rótulos sobre el mar a poco zoom y la base
    // (la imagen) sigue a la vista; el modo Historia entra con la ortofoto también en España.
    if (clase !== "rotulos") {
      capa.on("tileerror", () => {
        if (typeof alFallarTesela === "function") alFallarTesela();
      });
    }
    return capa;
  };
  // Una sola capa que salta esos niveles: así Leaflet conserva las teselas anteriores mientras
  // carga las nuevas y no quedan huecos al cambiar de zoom (con dos capas sí los habría).
  // `_clampZoom` es interno de Leaflet (vendorizado, versión fija): es lo que usa `maxNativeZoom`.
  const saltarNivelesDuplicados = (capa) => {
    const ajustar = capa._clampZoom;
    capa._clampZoom = function (zoom) {
      let nivel = ajustar ? ajustar.call(this, zoom) : zoom;
      while (NIVELES_ROTULOS_DUPLICADOS.includes(nivel)) nivel -= 1;
      return nivel;
    };
    return capa;
  };
  for (const fondo of fondos) {
    const capas = [capaTeselas(fondo.url, fondo, fondo.id, 1)];
    // #864: a zoom 5 y 6 el IGN responde 400 (XML) a las teselas de rótulos del borde de la vista de
    // España (mar, Francia, África) y el navegador las bloquea; los rótulos se piden desde el 7
    // (medido el 2026-12-22, REGISTRY.md). La imagen de la ortofoto no cambia.
    if (fondo.rotulos) {
      const minZoom = Math.max(ROTULOS_ZOOM_MINIMO, fondo.minZoom ?? 0);
      capas.push(saltarNivelesDuplicados(capaTeselas(fondo.rotulos, { ...fondo, minZoom }, "rotulos", 2)));
    }
    teselas.set(fondo.id, capas);
  }

  function ponerFondo(id) {
    const nuevas = teselas.get(id);
    if (!nuevas) throw new Error(`Fondo desconocido: ${id}`);
    if (fondoActual === id) return;
    if (fondoActual !== null) for (const capa of teselas.get(fondoActual)) mapa.removeLayer(capa);
    for (const capa of nuevas) capa.addTo(mapa);
    fondoActual = id;
  }

  // --- cortina del modo Historia (historia #864, ADR 0161) -----------------------------------
  // Una sola capa WMS a la vez, encima de la ortofoto y de sus rótulos (a la izquierda se ve solo el
  // vuelo), recortada con `clip-path` hasta la línea. El recorte se expresa en coordenadas de capa
  // (las del contenedor de la capa) y se rehace en cada movimiento, zoom o cambio de tamaño. La
  // línea es un elemento del contenedor del mapa, debajo de los controles y de los avisos.
  let cortina = null; // { capa, linea }
  let fraccionCortina = 0.5;
  function recortarCortina() {
    if (cortina === null) return;
    const tam = mapa.getSize();
    const x = posicionCortina(fraccionCortina, tam.x, relleno());
    const nw = mapa.containerPointToLayerPoint([0, 0]);
    const se = mapa.containerPointToLayerPoint([tam.x, tam.y]);
    const cx = nw.x + x;
    const contenedor = cortina.capa.getContainer?.();
    if (contenedor) {
      contenedor.style.clipPath = `polygon(${nw.x}px ${nw.y}px, ${cx}px ${nw.y}px, ${cx}px ${se.y}px, ${nw.x}px ${se.y}px)`;
    }
    cortina.linea.style.left = `${x}px`;
  }
  mapa.on?.("move zoom zoomend viewreset resize", recortarCortina);
  function quitarCortina() {
    if (cortina === null) return;
    mapa.removeLayer(cortina.capa); // Leaflet cancela las teselas pendientes
    cortina.linea.remove();
    cortina = null;
  }
  function ponerCortina({ servidor, capaWms, limites, zoomMinimo, alFallar }) {
    quitarCortina();
    const [oeste, sur, este, norte] = limites;
    const capa = L.tileLayer.wms(servidor, {
      layers: capaWms,
      styles: "",
      format: "image/jpeg",
      transparent: false,
      version: "1.3.0",
      tileSize: 256,
      crossOrigin: false,
      minZoom: zoomMinimo,
      maxZoom: 19,
      // Solo el rectángulo del municipio: fuera de él no se pide nada (ADR 0161).
      bounds: L.latLngBounds([sur, oeste], [norte, este]),
      className: "pc-fondo pc-fondo--ortofoto pc-fondo--cortina",
      zIndex: 3,
    });
    const linea = L.DomUtil.create("div", "pc-cortina-linea", mapa.getContainer());
    linea.setAttribute("aria-hidden", "true");
    cortina = { capa, linea };
    capa.on("add", recortarCortina);
    // Historia #912: el fallo de la cortina es suyo, no «mapa base no disponible»; una capa ya
    // quitada no avisa.
    // Historia #971: una tesela que falla se reintenta de forma acotada y con espera creciente;
    // si sigue fallando, no se tapa (se ve la ortofoto actual debajo, como siempre) y solo
    // entonces se avisa. Los reintentos de una capa quitada se cancelan.
    const temporizadores = new Set();
    capa.on("tileerror", (e) => {
      if (cortina?.capa !== capa) return;
      const tesela = e?.tile;
      if (tesela && typeof tesela.getAttribute === "function") {
        const hechos = Number(tesela.dataset?.pcReintentos || 0);
        if (hechos < ESPERAS_REINTENTO_TESELA.length) {
          if (tesela.dataset) tesela.dataset.pcReintentos = String(hechos + 1);
          const id = setTimeout(() => {
            temporizadores.delete(id);
            if (cortina?.capa !== capa) return;
            const src = tesela.getAttribute("src");
            if (src) tesela.setAttribute("src", src);
          }, ESPERAS_REINTENTO_TESELA[hechos]);
          temporizadores.add(id);
          return;
        }
      }
      if (typeof alFallar === "function") alFallar();
    });
    capa.on("remove", () => {
      for (const id of temporizadores) clearTimeout(id);
      temporizadores.clear();
    });
    capa.addTo(mapa);
    recortarCortina();
  }
  function moverCortina(fraccion) {
    if (Number.isFinite(fraccion)) fraccionCortina = Math.min(1, Math.max(0, fraccion));
    recortarCortina();
  }

  // --- atribuciones ---------------------------------------------------------------------
  let atribucionesActuales = [];
  function ponerAtribuciones(textos, entidades = []) {
    for (const texto of atribucionesActuales) control.removeAttribution(texto);
    atribucionesActuales = textos.map(escaparTexto);
    for (const texto of atribucionesActuales) control.addAttribution(texto);
    botonFuentes.ponerEntidades(entidades); // #1126: línea compacta en móvil
  }

  // --- capas de trazados ----------------------------------------------------------------
  const capas = new Map();
  let tema = temaInicial;
  let paleta = "base"; // historia #856: paleta del modo activo (`PALETAS` de estilos-capas.js)
  let seleccionado = null; // selección única de todo el mapa

  // Modo recorrer (historia #409): la capa de vías pecuarias se pinta con el estilo de franja y una
  // vía (por id de mapa) destacada. Solo afecta al estado «normal»; hover y selección mandan.
  let recorrerCapa = null;
  let recorrerDestacada = null;
  let recorrerRecorte = null; // función (geometría, zonas) -> geometría recortada o null; la entrega recorrer.js
  let recorrerZonas = null; // zonas de planeamiento excluidas (#411): la franja se dibuja sin ellas

  // #1108: el grosor depende del zoom; antes del primer encuadre no hay zoom (grosor de cerca).
  const zoomDeMapa = () => (typeof mapa.getZoom === "function" ? (mapa.getZoom() ?? null) : null);
  let zoomPintado = null;

  function pintar(trazado, estado) {
    trazado.estado = estado;
    const enRecorrer = estado === "normal" && recorrerCapa !== null && trazado.capaId === recorrerCapa;
    const estilos = enRecorrer
      ? estiloFranjaRecorrer(trazado.id !== null && trazado.id === recorrerDestacada, tema, trazado.poligono, paleta, zoomDeMapa())
      : estiloTrazado(trazado.clave, estado, tema, trazado.poligono || trazado.punto, trazado.atenuado === true, paleta, zoomDeMapa());
    trazado.halo.setStyle(estilos.halo);
    trazado.linea.setStyle(estilos.linea);
    if (trazado.punto && typeof trazado.linea.setRadius === "function") {
      trazado.linea.setRadius(radioPunto(estado));
      trazado.halo.setRadius?.(radioPunto(estado) + 2);
    }
  }

  function deseleccionar() {
    if (seleccionado === null) return;
    const anterior = seleccionado;
    seleccionado = null;
    pintar(anterior, "normal");
  }

  function marcar(trazado) {
    if (seleccionado && seleccionado !== trazado) pintar(seleccionado, "normal");
    seleccionado = trazado;
    pintar(trazado, "seleccionado");
    trazado.halo.bringToFront();
    trazado.linea.bringToFront();
  }

  function quitarCapa(id) {
    const capa = capas.get(id);
    if (!capa) return;
    if (seleccionado && seleccionado.capaId === id) seleccionado = null;
    if (mapa.hasLayer(capa.grupo)) mapa.removeLayer(capa.grupo);
    capas.delete(id);
  }

  // `atenuar` (historia #478): función opcional (feature -> boolean). Los rasgos para los que da
  // `true` se dibujan atenuados en estado normal; `reestilar` la cambia sin recrear la capa.
  // Como el trazo atenuado es más fino, estas capas llevan una «diana» invisible (el ancho del trazo
  // normal con su halo, mínimo `DIANA_MIN`) que recibe el clic y el toque: el área pulsable no baja.
  function anadirCapa(id, geojson, { clave, claveDe, orden = 0, alPulsar, atenuar }) {
    if ((clave === undefined) === (claveDe === undefined)) {
      throw new Error("anadirCapa necesita exactamente uno de «clave» o «claveDe»");
    }
    if (clave !== undefined && !CLAVES.includes(clave)) {
      throw new Error(`Clave de estilo desconocida: ${clave}`);
    }
    quitarCapa(id);
    const claveDeFeature = (feature) => clave ?? claveDe(feature.properties ?? {});
    // Un pane por capa: el apilado no depende del orden en que terminan de cargar (CA8 de #165).
    const pane = "pc-capa-" + id;
    const elemento = mapa.getPane(pane) ?? mapa.createPane(pane);
    elemento.style.zIndex = String(400 + orden);

    const halos = new Map();
    const enlaces = new Map(); // feature -> enlazar(capa pulsable)
    const trazados = [];
    const conAtenuado = typeof atenuar === "function";
    // #1108: de lejos el trazo es fino; con `dianaPulsables`, toda capa pulsable lleva diana.
    const conDiana = conAtenuado || (dianaPulsables && typeof alPulsar === "function");
    const atenuadoDe = (feature) => conAtenuado && atenuar(feature) === true;
    const porId = new Map();
    const capaHalo = L.geoJSON(geojson, {
      pane,
      interactive: false,
      pointToLayer: pointToLayerDe(pane, true),
      style: (feature) =>
        estiloTrazado(claveDeFeature(feature), "normal", tema, esPoligono(feature) || esPunto(feature), atenuadoDe(feature), paleta, zoomDeMapa()).halo,
      onEachFeature: (feature, layer) => halos.set(feature, layer),
    });
    // Un feature `Multi*` es un único layer: una sola selección para todas sus partes.
    const capaLinea = L.geoJSON(geojson, {
      pane,
      pointToLayer: pointToLayerDe(pane, false),
      style: (feature) =>
        estiloTrazado(claveDeFeature(feature), "normal", tema, esPoligono(feature) || esPunto(feature), atenuadoDe(feature), paleta, zoomDeMapa()).linea,
      onEachFeature: (feature, layer) => {
        const trazado = {
          capaId: id,
          id: feature.id === undefined || feature.id === null ? null : String(feature.id),
          clave: claveDeFeature(feature),
          poligono: esPoligono(feature),
          punto: esPunto(feature),
          geometria: feature.geometry ?? null,
          propiedades: feature.properties ?? {}, // #866: el rótulo con confianza la lee
          estado: "normal",
          atenuado: atenuadoDe(feature),
          halo: halos.get(feature),
          linea: layer,
        };
        trazados.push(trazado);
        if (trazado.id !== null) porId.set(trazado.id, trazado);
        const enlazar = (capaPulsable) => {
          capaPulsable.on("mouseover", () => {
            if (seleccionado !== trazado) pintar(trazado, "hover");
          });
          capaPulsable.on("mouseout", () => {
            if (seleccionado !== trazado) pintar(trazado, "normal");
          });
          capaPulsable.on("click", (evento) => {
            // Que el clic no llegue al mapa (que cerraría la ficha recién abierta).
            if (evento && L.DomEvent?.stopPropagation) L.DomEvent.stopPropagation(evento);
            pulsar(evento);
          });
        };
        // #974: lo mismo al pulsar la línea que su rótulo (ficha, selección, enlace o punto pedido).
        const pulsar = (evento) => {
          if (alPulsarPunto !== null) {
            entregarPunto(evento);
            return;
          }
          marcar(trazado);
          if (typeof alPulsar === "function") alPulsar(feature.properties ?? {}, trazado.id);
        };
        trazado.pulsar = pulsar;
        enlazar(layer);
        enlaces.set(feature, enlazar);
      },
    });
    // Diana: trazo transparente (opacity 0 sigue recibiendo eventos en SVG) encima de la línea.
    const capaDiana = conDiana
      ? L.geoJSON(geojson, {
          pane,
          filter: (feature) => !esPunto(feature),
          style: (feature) => {
            const { halo } = estiloTrazado(claveDeFeature(feature), "normal", tema, esPoligono(feature));
            return { color: "#000000", weight: Math.max(halo.weight, dianaPulsables ? DIANA_TOQUE : DIANA_MIN), opacity: 0, fill: false, lineCap: "round", lineJoin: "round" };
          },
          onEachFeature: (feature, layer) => enlaces.get(feature)?.(layer),
        })
      : null;
    const grupo = L.layerGroup(capaDiana ? [capaHalo, capaLinea, capaDiana] : [capaHalo, capaLinea]);
    capas.set(id, { grupo, trazados, porId });
    grupo.addTo(mapa);
    actualizarEtiquetas();
    if (recorrerCapa === id) {
      recortarTrazados(id);
      for (const trazado of trazados) pintar(trazado, trazado.estado);
    }
  }

  // Coordenadas GeoJSON -> `[lat, lon]` anidadas como espera Leaflet (anillos o polígonos de anillos).
  const aLatLng = (c) => (typeof c[0] === "number" ? [c[1], c[0]] : c.map(aLatLng));
  const latLngsDe = (geometria) => (geometria?.coordinates ? aLatLng(geometria.coordinates) : null);

  // Historia #411: con zonas excluidas, cada franja de la capa de recorrer se dibuja solo fuera de
  // ellas (el recorte es de la capa de dibujo; los datos y la geometría original no se tocan). Sin
  // zonas, o fuera del modo, cada trazado recupera su geometría original.
  function recortarTrazados(capaId) {
    for (const trazado of capas.get(capaId)?.trazados ?? []) {
      const recorte = recorrerZonas !== null && typeof recorrerRecorte === "function" && capaId === recorrerCapa ? recorrerRecorte(trazado.geometria, recorrerZonas) : null;
      if ((trazado.recorte ?? null) === recorte) continue;
      const destino = latLngsDe(recorte ?? trazado.geometria);
      if (destino === null || typeof trazado.linea.setLatLngs !== "function") continue;
      trazado.recorte = recorte;
      trazado.linea.setLatLngs(destino);
      trazado.halo?.setLatLngs?.(destino);
    }
  }

  // Historia #478: cambia qué rasgos se ven atenuados sin recrear la capa (ni tocar la selección,
  // el orden de dibujo o los datos): solo repinta los trazados cuyo atenuado cambia.
  function reestilar(capaId, atenuar) {
    const capa = capas.get(capaId);
    if (!capa) return;
    for (const trazado of capa.trazados) {
      const nuevo = typeof atenuar === "function" && atenuar({ id: trazado.id, geometry: trazado.geometria }) === true;
      if (nuevo === trazado.atenuado) continue;
      trazado.atenuado = nuevo;
      pintar(trazado, trazado.estado);
    }
    actualizarEtiquetas();
  }

  // Activa (`capaId`) o desactiva (`null`) el estilo de franja de recorrer; al desactivar todo
  // vuelve exactamente al estilo normal y no queda ningún resalte.
  function ponerEstiloRecorrer(capaId) {
    const anterior = recorrerCapa;
    recorrerCapa = capaId ?? null;
    recorrerDestacada = null;
    if (recorrerCapa === null) {
      recorrerZonas = null;
      recorrerRecorte = null;
    }
    for (const id of new Set([anterior, recorrerCapa])) {
      if (id === null) continue;
      recortarTrazados(id);
      for (const trazado of capas.get(id)?.trazados ?? []) pintar(trazado, trazado.estado);
    }
  }

  // Historia #411: zonas de planeamiento excluidas (de `zonasExcluidas`) o `null`. La franja de
  // recorrer se dibuja sin ellas; no cambia la capa normal.
  function ponerZonasRecorrer(zonas, recortar) {
    recorrerRecorte = typeof recortar === "function" ? recortar : null;
    recorrerZonas = Array.isArray(zonas) && zonas.length > 0 ? zonas : null;
    if (recorrerCapa !== null) recortarTrazados(recorrerCapa);
  }

  // Destaca una vía por su id de mapa (o ninguna con `null`); solo repinta lo que cambia.
  function destacarViaRecorrer(idRasgo) {
    const nuevo = idRasgo === null || idRasgo === undefined ? null : String(idRasgo);
    if (nuevo === recorrerDestacada) return;
    const anterior = recorrerDestacada;
    recorrerDestacada = nuevo;
    if (recorrerCapa === null) return;
    for (const id of [anterior, nuevo]) {
      const trazado = id === null ? null : trazadoDe(recorrerCapa, id);
      if (trazado) pintar(trazado, trazado.estado);
    }
  }

  const trazadoDe = (capaId, idRasgo) => capas.get(capaId)?.porId.get(String(idRasgo)) ?? null;

  function seleccionar(capaId, idRasgo) {
    const trazado = trazadoDe(capaId, idRasgo);
    if (!trazado) return false;
    marcar(trazado);
    return true;
  }

  function encuadrarRasgo(capaId, idRasgo) {
    const trazado = trazadoDe(capaId, idRasgo);
    if (!trazado) return;
    miraOtraCosa();
    if (trazado.punto && typeof trazado.linea.getLatLng === "function") {
      mapa.setView(trazado.linea.getLatLng(), 17);
      return;
    }
    if (typeof trazado.linea.getBounds !== "function") return;
    mapa.fitBounds(trazado.linea.getBounds(), { ...opcionesEncuadre(), maxZoom: 17 });
  }

  // --- vía entera (historia #405) -------------------------------------------------------
  // Resalta, con el estilo de «seleccionado», las geometrías de varios trazados de una capa (los
  // trozos de una vía, de cualquier municipio) y encuadra su unión. Una capa encima de las
  // existentes: no toca la selección ni los datos. Devuelve false si no hay nada que resaltar.
  let viaResaltada = null;

  function quitarResaltadoVia() {
    if (viaResaltada === null) return;
    if (mapa.hasLayer(viaResaltada)) mapa.removeLayer(viaResaltada);
    viaResaltada = null;
  }

  // `encuadrar: false` (#865): resalta sin mover el mapa (un enlace de Ruta con un tramo ya encuadrado).
  function resaltarVia(capaId, ids, { encuadrar = true } = {}) {
    quitarResaltadoVia();
    const trazados = ids.map((id) => trazadoDe(capaId, id)).filter((t) => t !== null && t.geometria);
    if (trazados.length === 0) return false;
    const pane = "pc-capa-" + capaId;
    const unidos = L.geoJSON(
      {
        type: "FeatureCollection",
        features: trazados.map((t) => ({ type: "Feature", properties: {}, geometry: t.geometria })),
      },
      {
        pane,
        interactive: false,
        style: () => estiloTrazado(trazados[0].clave, "seleccionado", tema, trazados[0].poligono, false, paleta, zoomDeMapa()).linea,
      },
    );
    viaResaltada = unidos;
    mapa.addLayer(unidos);
    if (encuadrar) {
      miraOtraCosa();
      mapa.fitBounds(unidos.getBounds(), { ...opcionesEncuadre(), maxZoom: 17 });
    }
    return true;
  }

  // --- punto de un aviso (historia #369) ------------------------------------------------
  function pedirPunto(alPulsar) {
    if (typeof alPulsar !== "function") return;
    alPulsarPunto = alPulsar;
    elementoMapa()?.classList?.add("pc-mapa--punto");
  }

  let marcaPunto = null;
  function estiloMarca() {
    const { linea } = estiloTrazado(CLAVE_MARCA_PUNTO, "seleccionado", tema, false, false, paleta);
    return { radius: 9, color: linea.color, weight: 3, opacity: 1, fillColor: linea.color, fillOpacity: 0.35 };
  }
  function ponerMarcaPunto(lonlat) {
    if (marcaPunto !== null && mapa.hasLayer(marcaPunto)) mapa.removeLayer(marcaPunto);
    marcaPunto = null;
    if (!Array.isArray(lonlat) || typeof L.circleMarker !== "function") return;
    const pane = "pc-aviso-punto";
    const elemento = mapa.getPane(pane) ?? mapa.createPane(pane);
    elemento.style.zIndex = "650";
    marcaPunto = L.circleMarker([lonlat[1], lonlat[0]], { ...estiloMarca(), pane, interactive: false });
    marcaPunto.addTo(mapa);
  }

  // --- puntos de los tramos (historia #1127) --------------------------------------------
  // Con el mapa lejos, un tramo de pocos píxeles no se ve: en su punto medio va un punto claro con
  // contorno grafito, de tamaño fijo y sin color de alerta. Desaparece al acercar.
  let puntosTramos = null; // grupo dibujado
  let datosPuntos = { lista: [], alPulsar: null, firma: "" };
  function dibujarPuntos() {
    if (puntosTramos !== null && mapa.hasLayer(puntosTramos)) mapa.removeLayer(puntosTramos);
    puntosTramos = null;
    const zoom = zoomDeMapa();
    if (datosPuntos.lista.length === 0 || (zoom !== null && zoom >= ZOOM_SIN_PUNTOS)) return;
    if (typeof L.circleMarker !== "function") return;
    const pane = "pc-puntos";
    const elemento = mapa.getPane(pane) ?? mapa.createPane(pane);
    elemento.style.zIndex = "640";
    const marcas = [];
    for (const punto of datosPuntos.lista) {
      const latlng = [punto.lonlat[1], punto.lonlat[0]];
      const marca = L.circleMarker(latlng, { ...ESTILO_PUNTO, pane, interactive: false });
      const diana = L.circleMarker(latlng, { pane, radius: 14, stroke: false, fillOpacity: 0, className: "pc-punto-tramo" });
      diana.on("click", (evento) => {
        if (evento && L.DomEvent?.stopPropagation) L.DomEvent.stopPropagation(evento);
        datosPuntos.alPulsar?.(punto);
      });
      marcas.push(marca, diana);
    }
    puntosTramos = L.layerGroup(marcas);
    puntosTramos.addTo(mapa);
  }
  function ponerPuntosTramos(lista, alPulsar = null) {
    const firma = lista.map((p) => p.clave).join("|");
    datosPuntos = { lista, alPulsar, firma: datosPuntos.firma };
    if (firma === datosPuntos.firma) return;
    datosPuntos.firma = firma;
    dibujarPuntos();
  }
  // --- posición de la persona (historia #408) -------------------------------------------
  // Capa propia: un punto y el círculo de la precisión declarada. No toca las demás capas.
  let posicion = null; // { punto, circulo }
  let movidoAMano = false; // la persona movió el mapa: no se recentra por su cuenta
  const COLOR_POSICION = "#1a5fb4";
  let donde = null; // última posición, [lat, lon]
  function soltarVista(suelta) {
    if (movidoAMano === suelta) return;
    movidoAMano = suelta;
    alSoltarPosicion?.(suelta);
  }
  mapa.on?.("dragstart", () => miraOtraCosa());

  function quitarPosicion() {
    if (posicion === null) return;
    for (const capa of [posicion.punto, posicion.circulo]) {
      if (capa && mapa.hasLayer(capa)) mapa.removeLayer(capa);
    }
    posicion = null;
    donde = null;
    soltarVista(false);
  }

  // A la vista de verdad (#1147), no solo dentro del mapa: tampoco bajo los paneles.
  function encuadrarPosicion() {
    if (donde === null || typeof mapa.getBounds !== "function") return;
    if (typeof mapa.panInside === "function") {
      const r = relleno();
      mapa.panInside(donde, { paddingTopLeft: [r.izquierda + 24, r.arriba + 24], paddingBottomRight: [r.derecha + 24, r.abajo + 24] });
    } else if (!mapa.getBounds().contains(donde)) mapa.panTo(donde);
  }

  // «Volver a mi posición» (#1150): se olvida lo que se estaba mirando y se sigue de nuevo.
  function volverAPosicion() {
    if (posicion === null) return;
    soltarVista(false);
    encuadrarPosicion();
  }

  // `lonlat` [lon, lat]; `precisionM` radio del círculo (o null). La vista sigue a la posición
  // (historia #1150) mientras quede fuera de lo visible y nadie esté mirando otra cosa.
  function ponerPosicion(lonlat, precisionM) {
    if (!Array.isArray(lonlat) || typeof L.circleMarker !== "function") return;
    const latlng = [lonlat[1], lonlat[0]];
    if (posicion === null) {
      const pane = "pc-posicion";
      const elemento = mapa.getPane(pane) ?? mapa.createPane(pane);
      elemento.style.zIndex = "660";
      const circulo =
        typeof L.circle === "function" && typeof precisionM === "number"
          ? L.circle(latlng, {
              radius: precisionM,
              pane,
              interactive: false,
              color: COLOR_POSICION,
              weight: 1,
              opacity: 0.8,
              fillColor: COLOR_POSICION,
              fillOpacity: 0.15,
            })
          : null;
      const punto = L.circleMarker(latlng, {
        radius: 8,
        pane,
        interactive: false,
        color: "#ffffff",
        weight: 3,
        opacity: 1,
        fillColor: COLOR_POSICION,
        fillOpacity: 1,
      });
      circulo?.addTo(mapa);
      punto.addTo(mapa);
      posicion = { punto, circulo };
    } else {
      posicion.punto.setLatLng(latlng);
      if (posicion.circulo !== null) {
        posicion.circulo.setLatLng(latlng);
        if (typeof precisionM === "number") posicion.circulo.setRadius(precisionM);
      }
    }
    donde = latlng;
    if (!movidoAMano) encuadrarPosicion();
  }

  // Quien mira otra cosa a propósito (un tramo, un extremo, la vía entera) no es devuelto a su posición.
  function miraOtraCosa() {
    if (posicion !== null) soltarVista(true);
  }

  // --- extremo de una vía (historia #1150) ----------------------------------------------
  // Un punto rotulado («km 0») en un extremo del trazado; el eje no se dibuja.
  let extremo = null;
  function quitarExtremo() {
    if (extremo !== null && mapa.hasLayer(extremo)) mapa.removeLayer(extremo);
    extremo = null;
  }
  function ponerExtremo(lonlat, rotulo) {
    quitarExtremo();
    if (typeof L.circleMarker !== "function") return;
    const latlng = [lonlat[1], lonlat[0]];
    const pane = "pc-puntos";
    const elemento = mapa.getPane(pane) ?? mapa.createPane(pane);
    elemento.style.zIndex = "640";
    extremo = L.circleMarker(latlng, { pane, radius: 8, color: "#23211d", weight: 3, opacity: 1, fillColor: "#ffffff", fillOpacity: 1, interactive: false });
    const nodo = L.DomUtil?.create?.("span", "pc-etiqueta-indicio__texto");
    if (nodo) nodo.textContent = rotulo;
    extremo.bindTooltip?.(nodo ?? escaparTexto(rotulo), { permanent: true, direction: "bottom", offset: [0, 8], className: "pc-etiqueta-extremo" });
    extremo.addTo(mapa);
    miraOtraCosa();
    mapa.fitBounds?.(L.latLngBounds ? L.latLngBounds([latlng, latlng]) : [latlng, latlng], { ...opcionesEncuadre(), maxZoom: 16 });
  }

  const geometriaDe = (capaId, idRasgo) => trazadoDe(capaId, idRasgo)?.geometria ?? null;

  // Historia #856: la paleta del modo. Repinta como `ponerTema`, sin recrear capas ni tocar la
  // selección; una paleta desconocida da error en `estiloTrazado` antes de cambiar nada.
  function ponerPaleta(nueva) {
    estiloTrazado("viasPecuarias", "normal", tema, false, false, nueva);
    paleta = nueva;
    ponerTema(tema);
  }

  // --- rótulos de los indicios (historia #856) ------------------------------------------
  // `{ capaId: texto }`: un rótulo fijo y no interactivo sobre cada rasgo de esas capas, solo desde
  // `etiquetasZoomMin` y no en los atenuados (vecinos). El texto entra como nodo con `textContent`
  // (nunca HTML). Como el rótulo va en el rasgo, desaparece con su capa al apagarla.
  let etiquetas = new Map();
  function contenidoEtiqueta(texto) {
    const nodo = L.DomUtil?.create?.("span", "pc-etiqueta-indicio__texto");
    if (!nodo) return escaparTexto(texto);
    nodo.textContent = texto;
    return nodo;
  }
  // #974: el rótulo es un botón: pulsarlo, o Intro/Espacio con el foco, hace lo mismo que pulsar su
  // línea. Su nombre accesible es el texto del rótulo y, si se conoce, el del tramo. El clic no llega
  // al mapa (ni lo deselecciona ni lo arrastra). Se arma al abrirse el tooltip (puede abrirse luego).
  function armarRotulo(trazado, texto) {
    const poner = (nodo) => {
      if (!nodo?.setAttribute || nodo.dataset?.pcRotulo === "1") return;
      nodo.dataset.pcRotulo = "1";
      const nombre = trazado.propiedades?.tramo?.rotulo;
      nodo.setAttribute("role", "button");
      nodo.setAttribute("tabindex", "0");
      nodo.setAttribute("aria-label", typeof nombre === "string" && nombre !== "" ? `${texto}: ${nombre}` : texto);
      L.DomEvent?.disableClickPropagation?.(nodo);
      const activar = (evento) => {
        const punto = alPulsarPunto !== null && evento ? { latlng: mapa.mouseEventToLatLng?.(evento) } : evento;
        trazado.pulsar(punto);
      };
      nodo.addEventListener("click", (evento) => {
        evento.stopPropagation();
        activar(evento);
      });
      nodo.addEventListener("keydown", (evento) => {
        if (evento.key !== "Enter" && evento.key !== " ") return;
        evento.preventDefault();
        evento.stopPropagation();
        activar(null);
      });
    };
    poner(trazado.linea.getTooltip?.()?.getElement?.());
    trazado.linea.on?.("tooltipopen", (evento) => poner(evento.tooltip?.getElement?.()));
  }
  // Separación mínima (px) entre dos rótulos: un tramo partido en trozos cortos daría rótulos
  // apilados; se rotula el primero y se omiten los que caerían encima.
  const ETIQUETA_SEPARACION = { x: 150, y: 40 };
  function actualizarEtiquetas() {
    const zoom = typeof mapa.getZoom === "function" ? mapa.getZoom() : 0;
    const proyectar = typeof mapa.latLngToContainerPoint === "function";
    const colocados = [];
    for (const [capaId, capa] of capas) {
      const rotulo = etiquetas.get(capaId) ?? null;
      const ver = rotulo !== null && zoom >= etiquetasZoomMin && mapa.hasLayer(capa.grupo);
      for (const trazado of capa.trazados) {
        // #866: el rótulo puede ser una función de las propiedades del rasgo (confianza en palabras).
        const texto = typeof rotulo === "function" ? rotulo(trazado.propiedades ?? {}) : rotulo;
        let quiere = ver && !trazado.atenuado && typeof texto === "string" && texto !== "";
        if (quiere && proyectar) {
          const centro = trazado.linea.getBounds?.()?.getCenter?.();
          const punto = centro ? mapa.latLngToContainerPoint(centro) : null;
          if (punto) {
            const choca = colocados.some(
              (p) => Math.abs(p.x - punto.x) < ETIQUETA_SEPARACION.x && Math.abs(p.y - punto.y) < ETIQUETA_SEPARACION.y,
            );
            if (choca) quiere = false;
            else colocados.push(punto);
          }
        }
        if (quiere && trazado.etiqueta !== texto) {
          if (trazado.etiqueta) trazado.linea.unbindTooltip?.();
          trazado.linea.bindTooltip?.(contenidoEtiqueta(texto), {
            permanent: true,
            interactive: true,
            direction: "top",
            className: "pc-etiqueta-indicio",
          });
          trazado.etiqueta = texto;
          armarRotulo(trazado, texto);
        } else if (!quiere && trazado.etiqueta) {
          trazado.linea.unbindTooltip?.();
          trazado.etiqueta = null;
        }
      }
    }
  }
  function ponerEtiquetas(porCapa) {
    etiquetas = new Map(
      Object.entries(porCapa ?? {}).filter(([, texto]) => (typeof texto === "string" && texto !== "") || typeof texto === "function"),
    );
    actualizarEtiquetas();
  }
  mapa.on?.("zoomend", () => {
    repintarPorZoom();
    actualizarEtiquetas();
    dibujarPuntos(); // #1127
  });

  // #1108: repinta los trazados (y la vía resaltada) cuando el zoom cambia su grosor.
  function repintarPorZoom() {
    const factor = factorZoom(zoomDeMapa());
    if (factor === zoomPintado) return;
    zoomPintado = factor;
    for (const { trazados } of capas.values()) {
      for (const trazado of trazados) pintar(trazado, trazado.estado);
    }
    viaResaltada?.setStyle?.(viaResaltada.options.style);
  }

  function ponerTema(nuevo) {
    tema = nuevo;
    marcaPunto?.setStyle?.(estiloMarca());
    for (const { trazados } of capas.values()) {
      for (const trazado of trazados) pintar(trazado, trazado.estado);
    }
    pintarCobertura();
  }

  function mostrarCapa(id, visible) {
    const capa = capas.get(id);
    if (!capa) return;
    const presente = mapa.hasLayer(capa.grupo);
    if (visible && !presente) mapa.addLayer(capa.grupo);
    if (!visible && presente) {
      if (seleccionado && seleccionado.capaId === id) deseleccionar();
      mapa.removeLayer(capa.grupo);
    }
    if (visible !== presente) actualizarEtiquetas(); // #856: libera o reserva el sitio de sus rótulos
  }

  function encuadrar([oeste, sur, este, norte]) {
    miraOtraCosa();
    mapa.fitBounds(
      [
        [sur, oeste],
        [norte, este],
      ],
      opcionesEncuadre(),
    );
  }

  // --- cobertura ------------------------------------------------------------------------
  const cobertura = { velo: null, halo: null, bordes: new Map(), etiqueta: null, activo: null };

  function pintarCobertura() {
    const c = COBERTURA[tema];
    cobertura.velo?.setStyle({ stroke: false, fill: true, fillColor: c.velo.color, fillOpacity: c.velo.opacity });
    cobertura.halo?.setStyle({ color: c.halo.color, weight: c.halo.weight, opacity: c.halo.opacity, fill: false });
    for (const [ine, capa] of cobertura.bordes) {
      const estilo = ine === cobertura.activo ? c.activo : c.borde;
      capa.setStyle({ color: estilo.color, weight: estilo.weight, opacity: estilo.opacity, fill: true, fillOpacity: 0 });
    }
  }

  function quitarCobertura() {
    for (const capa of [cobertura.velo, cobertura.halo, cobertura.capaBordes, cobertura.etiqueta]) {
      if (capa && mapa.hasLayer(capa)) mapa.removeLayer(capa);
    }
    if (cobertura.alZoom) mapa.off?.("zoomend", cobertura.alZoom);
    Object.assign(cobertura, { velo: null, halo: null, capaBordes: null, etiqueta: null, alZoom: null });
    cobertura.bordes.clear();
  }

  function ponerCobertura(geojson, { etiqueta, zoomEtiqueta = 9, alPulsarMunicipio, alPulsarEtiqueta } = {}) {
    quitarCobertura(); // idempotente: llamarla dos veces no duplica el velo
    for (const nombre of ["pc-cobertura-velo", "pc-cobertura"]) {
      const pane = mapa.getPane(nombre) ?? mapa.createPane(nombre);
      pane.style.zIndex = nombre === "pc-cobertura-velo" ? "350" : "390";
    }
    cobertura.velo = L.geoJSON(veloCobertura(geojson), { pane: "pc-cobertura-velo", interactive: false });
    cobertura.halo = L.geoJSON(geojson, { pane: "pc-cobertura", interactive: false });
    const bordes = L.geoJSON(geojson, {
      pane: "pc-cobertura",
      onEachFeature: (feature, layer) => {
        const ine = String(feature?.properties?.ine ?? feature?.id ?? "");
        cobertura.bordes.set(ine, layer);
        layer.on("click", (evento) => {
          if (evento && L.DomEvent?.stopPropagation) L.DomEvent.stopPropagation(evento);
          if (typeof alPulsarMunicipio === "function") alPulsarMunicipio(ine);
        });
      },
    });
    cobertura.capaBordes = bordes;
    for (const capa of [cobertura.velo, cobertura.halo, bordes]) capa.addTo(mapa);
    pintarCobertura();

    if (etiqueta && L.marker && L.divIcon) {
      const anillos = anillosExteriores(geojson).flat();
      if (anillos.length > 0) {
        const lons = anillos.map((p) => p[0]);
        const lats = anillos.map((p) => p[1]);
        const centro = [(Math.min(...lats) + Math.max(...lats)) / 2, (Math.min(...lons) + Math.max(...lons)) / 2];
        cobertura.etiqueta = L.marker(centro, {
          icon: L.divIcon({ html: etiqueta, className: "pc-hito", iconSize: null }),
          keyboard: true,
          title: etiqueta.textContent,
          alt: etiqueta.textContent,
        });
        cobertura.etiqueta.on("click", (evento) => {
          if (evento && L.DomEvent?.stopPropagation) L.DomEvent.stopPropagation(evento);
          if (typeof alPulsarEtiqueta === "function") alPulsarEtiqueta();
        });
        const actualizar = () => {
          const ver = mapa.getZoom() < zoomEtiqueta;
          const presente = mapa.hasLayer(cobertura.etiqueta);
          if (ver && !presente) mapa.addLayer(cobertura.etiqueta);
          if (!ver && presente) mapa.removeLayer(cobertura.etiqueta);
        };
        cobertura.alZoom = actualizar;
        mapa.on("zoomend", actualizar);
        actualizar();
      }
    }
  }

  function resaltarMunicipio(ine) {
    cobertura.activo = ine;
    pintarCobertura();
  }

  // --- arranque -------------------------------------------------------------------------
  // La atribución del fondo se pone antes de pedir ninguna tesela (CA4 de #85).
  const inicial = fondos.find((f) => f.id === fondoInicial) ?? fondos[0];
  ponerAtribuciones([...(inicial.atribuciones ?? [])]);
  if (encuadreInicial) encuadrar(encuadreInicial);
  ponerFondo(inicial.id);
  return {
    anadirCapa,
    reestilar,
    ponerTema,
    ponerPaleta,
    ponerEtiquetas,
    quitarCapa,
    mostrarCapa,
    encuadrar,
    encuadreActual,
    zoomActual,
    encuadrarRasgo,
    resaltarVia,
    quitarResaltadoVia,
    ponerAtribuciones,
    ponerFondo,
    seleccionar,
    deseleccionar,
    ponerCobertura,
    resaltarMunicipio,
    pedirPunto,
    cancelarPunto: salirDelModoPunto,
    ponerMarcaPunto,
    ponerPosicion,
    volverAPosicion,
    ponerExtremo,
    quitarExtremo,
    ponerPuntosTramos,
    quitarPosicion,
    ponerEstiloRecorrer,
    ponerZonasRecorrer,
    destacarViaRecorrer,
    geometriaDe,
    ponerCortina,
    moverCortina,
    quitarCortina,
  };
}
