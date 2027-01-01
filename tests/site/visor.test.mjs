// Tests de módulo del visor (historia #85). Se lanzan desde pytest (tests/site/nodo.py) con
// `node --test`, sin dependencias. Variables de entorno:
//   VISOR_DIR       copia de los módulos de site/ (con package.json "type": "module")
//   VISOR_FIXTURES  tests/fixtures/visor/datos (sintéticas)
//   VISOR_DISENO    docs/design-system/site/js/estilos-capas.js (original, historia #165)
// Los nombres empiezan por "CA<n>:" o "unidad:" para poder filtrarlos con --test-name-pattern.

import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";

const VISOR_DIR = process.env.VISOR_DIR;
const FIXTURES = process.env.VISOR_FIXTURES;
const DATOS = process.env.VISOR_DATOS; // site/datos publicado (historia #95)
const DISENO = process.env.VISOR_DISENO;
const REFCAT = new RegExp(process.env.VISOR_REFCAT_RE ?? "(?!)"); // CADASTRAL_REFERENCE_RE de #94
if (!VISOR_DIR || !FIXTURES) throw new Error("faltan VISOR_DIR o VISOR_FIXTURES");

const importar = (nombre) => import(pathToFileURL(join(VISOR_DIR, nombre)).href);
const { CONFIG } = await importar("config.js");
const controladorMod = await importar("controlador.js");
const { ampliarBbox, municipiosEnZona, crearControlador, validarIndice, validarIndiceKit, validarInventario, tamanoLegible, fichaDe, atribucionesVisibles, unirAtribuciones, filtrarMunicipios, normalizar } = controladorMod;
const { crearMapa, escaparTexto, ESPERAS_REINTENTO_TESELA } = await importar("mapa.js");
const estilosMod = await importar("estilos-capas.js");
const { crearVista } = await importar("vista.js");
const { leerEnlace, escribirEnlace, normalizarEnlace } = await importar("enlace.js");
const { fichaIndicio } = controladorMod;

const VIAS = CONFIG.capas.find((c) => c.id === "vias_pecuarias");
// Historia #185: las atribuciones del mapa base son las del fondo activo. Con un municipio
// abierto el fondo es la ortofoto, y la cobertura está dibujada.
const MAPA = CONFIG.fondos.find((f) => f.id === "mapa");
const ORTO = CONFIG.fondos.find((f) => f.id === "ortofoto");
const BASE_MUNICIPIO = [...ORTO.atribuciones, CONFIG.cobertura.atribucion];
const CAMINO = CONFIG.capas.find((c) => c.id === "camino_actual");
const INDICE = JSON.parse(await readFile(join(FIXTURES, "indice.json"), "utf8"));
const [A, B, C, D] = INDICE.municipios;

// --- dobles -----------------------------------------------------------------------------

// Historia #406: las vías pecuarias se cargan de todos los municipios al arrancar, así que el
// fichero que falta en la fixture (vías de C, el 404 sintético de #85 CA9) daría un error en
// todos los tests. Por defecto, C sirve una colección vacía; `cargarJsonConViasDeCRotas` es el 404.
const VIAS_DE_C = "vias_pecuarias/99003.geojson";
const coleccionVaciaDeC = () => ({ type: "FeatureCollection", features: [] });

async function cargarJsonFixture(ruta) {
  if (ruta.endsWith(VIAS_DE_C)) return coleccionVaciaDeC();
  return cargarJsonConViasDeCRotas(ruta);
}

async function cargarJsonConViasDeCRotas(ruta) {
  const relativa = ruta.replace(/^datos\//, "");
  let texto;
  try {
    texto = await readFile(join(FIXTURES, relativa), "utf8");
  } catch {
    throw new Error(`HTTP 404 en ${ruta}`);
  }
  return JSON.parse(texto); // JSON inválido → SyntaxError, como Response.json()
}

function crearMapaDoble() {
  const r = { anadidas: [], quitadas: [], mostradas: [], encuadres: [], atribuciones: [] };
  const presentes = new Map();
  return {
    r,
    presentes,
    anadirCapa(id, geojson, opciones) {
      r.anadidas.push({ id, geojson, opciones });
      presentes.set(id, true);
    },
    quitarCapa(id) {
      r.quitadas.push(id);
      presentes.delete(id);
    },
    // Historia #478: el doble guarda la última función de atenuado de cada capa.
    reestilar(id, atenuar) {
      r.reestiladas = [...(r.reestiladas ?? []), { id, atenuar }];
    },
    mostrarCapa(id, visible) {
      r.mostradas.push([id, visible]);
      if (presentes.has(id)) presentes.set(id, visible);
    },
    encuadrar(bbox) {
      r.encuadres.push(bbox);
    },
    ponerAtribuciones(textos) {
      r.atribuciones.push([...textos]);
    },
    // Historia #185: fondo, selección, encuadre de un trazado y cobertura.
    ponerFondo(id) {
      r.fondos = [...(r.fondos ?? []), id];
    },
    seleccionar(capaId, id) {
      r.selecciones = [...(r.selecciones ?? []), [capaId, id]];
      return true;
    },
    deseleccionar() {
      r.deselecciones = (r.deselecciones ?? 0) + 1;
    },
    encuadrarRasgo(capaId, id) {
      r.encuadresRasgo = [...(r.encuadresRasgo ?? []), [capaId, id]];
    },
    ponerCobertura(geojson, opciones) {
      r.cobertura = { geojson, opciones };
    },
    resaltarMunicipio(ine) {
      r.resaltados = [...(r.resaltados ?? []), ine];
    },
    // Historia #405: la vía entera resaltada.
    resaltarVia(capaId, ids) {
      r.vias = [...(r.vias ?? []), [capaId, [...ids]]];
      return true;
    },
    quitarResaltadoVia() {
      r.viasQuitadas = (r.viasQuitadas ?? 0) + 1;
    },
  };
}

function crearVistaDoble() {
  const v = {
    municipios: null,
    seleccionado: null,
    estados: {},
    mensaje: "",
    mensajes: [],
    avisoBase: "",
    ponerMunicipios(lista) {
      v.municipios = lista;
    },
    seleccionarMunicipio(ine) {
      v.seleccionado = ine;
    },
    ponerEstadoCapa(id, estado) {
      v.estados[id] = estado;
    },
    resumenes: {},
    ponerResumenCapa(id, resumen) {
      v.resumenes[id] = resumen;
    },
    mostrarMensaje(texto) {
      v.mensaje = texto;
      v.mensajes.push(texto);
    },
    limpiarMensaje() {
      v.mensaje = "";
    },
    mostrarAvisoBase(texto) {
      v.avisoBase = texto;
    },
    nodoFicha(ficha) {
      return { nodo: ficha };
    },
    nodoFichaIndicio(ficha) {
      return { nodo: ficha };
    },
    // Historia #185: la ficha va a un panel; el doble guarda el modelo abierto.
    fichas: [],
    ficha: null,
    abrirFicha(modelo) {
      v.ficha = modelo;
      v.fichas.push(modelo);
    },
    cerrarFicha() {
      v.ficha = null;
    },
    recuentos: {},
    ponerRecuentoCapa(id, n) {
      v.recuentos[id] = n;
    },
    kit: null,
    ponerKit(modelo) {
      v.kit = modelo;
    },
    marcadas: {},
    marcarCapa(id, visible) {
      v.marcadas[id] = visible;
    },
    ponerFondo(id) {
      v.fondo = id;
    },
    ponerResumenCobertura(texto) {
      v.resumenCobertura = texto;
    },
    nodoEtiquetaHito(texto) {
      return { etiqueta: texto };
    },
    atribuciones: [],
    ponerAtribuciones(lista) {
      v.atribuciones.push([...lista]);
    },
  };
  return v;
}

// Desde #185 el visor abre en la vista de España; los tests que parten de un municipio
// abierto eligen el primero del índice, como hacía antes `iniciar()`.
// Historia #878: la carga por zona solo pide las capas encendidas. Las pruebas anteriores a #878
// asumen que las apagadas (p. ej. indicios) también se cargan y comprueban su estado interno, así
// que usan esta copia de la config; las pruebas de #878 usan `CONFIG` tal cual.
const CONFIG_HEREDADA = Object.freeze({
  ...CONFIG,
  zona: Object.freeze({ ...CONFIG.zona, soloEncendidas: false, zoomMinimo: null, maxMunicipios: Infinity }),
});

async function iniciado(cargarJson = cargarJsonFixture, config = CONFIG_HEREDADA) {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson, vista, config });
  await ctl.iniciar();
  if (ctl.estado.municipios.length > 0) await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  return { mapa, vista, ctl };
}

// Pulsa el trazado `i` de la capa `id` en el doble del mapa: abre su ficha en la vista doble.
function pulsar(mapa, id, i = 0) {
  const anadida = mapa.r.anadidas.filter((a) => a.id === id).at(-1);
  const feature = anadida.geojson.features[i];
  anadida.opciones.alPulsar(feature.properties ?? {}, feature.id === undefined ? null : String(feature.id));
}

const ultima = (xs) => xs[xs.length - 1];
const anadidasDesde = (mapa, desde) => mapa.r.anadidas.slice(desde);

// Documento falso para vista.js: prohíbe innerHTML.
class ElementoFalso {
  constructor(tag) {
    this.tagName = tag;
    this.children = [];
    this.texto = "";
    this.dataset = {};
    this.value = "";
    this.className = "";
  }
  set textContent(valor) {
    this.texto = String(valor);
    this.children = [];
  }
  get textContent() {
    return this.texto + this.children.map((c) => c.textContent).join("");
  }
  set innerHTML(_valor) {
    throw new Error("innerHTML prohibido en el visor");
  }
  set outerHTML(_valor) {
    throw new Error("outerHTML prohibido en el visor");
  }
  insertAdjacentHTML() {
    throw new Error("insertAdjacentHTML prohibido en el visor");
  }
  setAttribute(nombre, valor) {
    this.atributos = { ...(this.atributos ?? {}), [nombre]: String(valor) };
  }
  getAttribute(nombre) {
    return this.atributos?.[nombre] ?? null;
  }
  removeAttribute(nombre) {
    if (this.atributos) delete this.atributos[nombre];
  }
  // Historia #864: la tarjeta del modo Historia muestra y oculta con `toggleAttribute`.
  toggleAttribute(nombre, poner) {
    if (poner) this.setAttribute(nombre, "");
    else this.removeAttribute(nombre);
    return Boolean(poner);
  }
  addEventListener(tipo, f) {
    this.oyentes = { ...(this.oyentes ?? {}), [tipo]: f };
  }
  disparar(tipo) {
    this.oyentes?.[tipo]?.();
  }
  appendChild(hijo) {
    this.children.push(hijo);
    return hijo;
  }
  replaceChildren(...hijos) {
    this.children = hijos;
    this.texto = "";
  }
}

function documentoFalso() {
  const elementos = {};
  const capas = ["vias_pecuarias", "camino_actual", "montes_utilidad_publica", "servidumbre_cauces", "planeamiento", "nomenclator_ngbe", "discrepancias", "discrepancias_informativas", "candidatos"];
  for (const id of [
    "mensaje", "aviso-base", "resumen-candidatos", "kit-campo", "kit-cuerpo", "ambito-inventario", "conoce-resumen",
    // Historia #185: buscador, ámbito, ficha en panel, hoja móvil y aviso flotante.
    "buscar", "sugerencias", "ambito-nombre", "ambito-resumen", "ver-espana", "plegar",
    "ficha", "ficha-tipo", "ficha-titulo", "ficha-cuerpo", "ficha-ampliar", "aviso-flotante",
    "fondo-mapa", "fondo-ortofoto", "panel-atribucion", "ficha-atribucion",
    "ficha-aviso-corto",
    ...capas.flatMap((c) => [`estado-${c}`, `recuento-${c}`, `capa-${c}`]),
  ]) {
    elementos[id] = new ElementoFalso("div");
  }
  return {
    elementos,
    getElementById: (id) => elementos[id] ?? null,
    createElement: (tag) => new ElementoFalso(tag),
    createElementNS: (ns, tag) => {
      const e = new ElementoFalso(tag);
      e.espacio = ns;
      return e;
    },
  };
}

// L falso para mapa.js: registra llamadas.
function instalarLFalso() {
  const reg = { mapas: [], tiles: [], geojsons: [], grupos: [], panes: {}, controles: [] };
  class Capa {
    constructor(tipo, datos, opciones) {
      Object.assign(this, { tipo, datos, opciones, eventos: {}, popups: [], subcapas: [] });
    }
    on(evento, fn) {
      this.eventos[evento] = fn;
      return this;
    }
    addTo(mapa) {
      mapa.addLayer(this);
      return this;
    }
    setStyle(estilo) {
      this.estilos = [...(this.estilos ?? []), estilo];
      return this;
    }
    getBounds() {
      return { union: (this.datos?.features ?? []).map((f) => f.geometry) };
    }
  }
  globalThis.L = {
    DomEvent: { stopPropagation() {} },
    marker(centro, opciones) {
      const capa = new Capa("marker", centro, opciones);
      reg.marcadores = [...(reg.marcadores ?? []), capa];
      return capa;
    },
    divIcon(opciones) {
      return { divIcon: opciones };
    },
    map(contenedor, opciones) {
      const presentes = new Set();
      const m = {
        contenedor,
        opciones,
        presentes,
        vistas: [],
        encuadres: [],
        eventos: {},
        zoom: null, // sin zoom: grosor de cerca (#1108); cada test fija el que necesite
        on(evento, fn) {
          m.eventos[evento] = fn;
          return m;
        },
        getZoom: () => m.zoom,
        setView(centro, zoom) {
          m.vistas.push([centro, zoom]);
          return m;
        },
        addLayer(capa) {
          presentes.add(capa);
          return m;
        },
        removeLayer(capa) {
          presentes.delete(capa);
          return m;
        },
        hasLayer: (capa) => presentes.has(capa),
        getPane: (nombre) => reg.panes[nombre],
        createPane(nombre) {
          reg.panes[nombre] = { style: {} };
          return reg.panes[nombre];
        },
        fitBounds(b, opcionesEncuadre) {
          m.encuadres.push(b);
          m.opcionesEncuadres = [...(m.opcionesEncuadres ?? []), opcionesEncuadre];
          return m;
        },
      };
      reg.mapas.push(m);
      return m;
    },
    control: {
      zoom(opciones) {
        return { opciones, addTo() { return this; } };
      },
      attribution(opciones) {
        const c = {
          opciones,
          textos: [],
          addTo(mapa) {
            c.mapa = mapa;
            return c;
          },
          addAttribution(t) {
            c.textos.push(t);
            return c;
          },
          removeAttribution(t) {
            const i = c.textos.indexOf(t);
            if (i >= 0) c.textos.splice(i, 1);
            return c;
          },
        };
        reg.controles.push(c);
        return c;
      },
    },
    tileLayer(url, opciones) {
      const capa = new Capa("tile", url, opciones);
      reg.tiles.push(capa);
      return capa;
    },
    layerGroup(capas) {
      const grupo = new Capa("grupo", null, {});
      grupo.capas = capas;
      reg.grupos.push(grupo);
      return grupo;
    },
    geoJSON(geojson, opciones) {
      const capa = new Capa("geojson", geojson, opciones);
      // Un Feature suelto (el velo de la cobertura, #185) es una colección de uno.
      const features = geojson.type === "Feature" ? [geojson] : geojson.features;
      for (const feature of features) {
        const sub = {
          feature,
          popups: [],
          eventos: {},
          estilos: [],
          frentes: 0,
          estiloInicial: opciones.style ? opciones.style(feature) : null,
          bindPopup(contenido) {
            sub.popups.push(contenido);
            return sub;
          },
          on(evento, fn) {
            sub.eventos[evento] = fn;
            return sub;
          },
          disparar(evento) {
            sub.eventos[evento]?.({});
          },
          setStyle(estilo) {
            sub.estilos.push(estilo);
            return sub;
          },
          latlngs: [], // historia #411: llamadas a setLatLngs
          setLatLngs(valor) {
            sub.latlngs.push(valor);
            return sub;
          },
          bringToFront() {
            sub.frentes += 1;
            return sub;
          },
          getBounds() {
            return { rasgo: feature.id };
          },
          get ultimoEstilo() {
            return sub.estilos.length ? sub.estilos[sub.estilos.length - 1] : sub.estiloInicial;
          },
        };
        opciones.onEachFeature?.(feature, sub);
        capa.subcapas.push(sub);
      }
      reg.geojsons.push(capa);
      return capa;
    },
  };
  return reg;
}

function mapaReal(opciones = {}) {
  const reg = instalarLFalso();
  const fallos = [];
  const mapa = crearMapa("contenedor", {
    fondos: CONFIG.fondos,
    fondoInicial: CONFIG.fondoInicial,
    encuadreInicial: CONFIG.espana,
    alFallarTesela: () => fallos.push(true),
    ...opciones,
  });
  return { reg, mapa, fallos, m: reg.mapas[0], control: reg.controles[0] };
}

const leer = async (ruta) => JSON.parse(await readFile(join(FIXTURES, ruta), "utf8"));

// --- CA2 --------------------------------------------------------------------------------

test("CA2: el selector tiene exactamente los municipios del índice, en su orden", async () => {
  const { vista, mapa } = await iniciado();
  assert.deepEqual(
    vista.municipios,
    INDICE.municipios.map((m) => ({ ine: m.ine, nombre: m.nombre })),
  );
  assert.equal(vista.seleccionado, A.ine);
  assert.deepEqual(ultima(mapa.r.encuadres), A.bbox);
});

test("CA2: elegir un municipio encuadra su bbox", async () => {
  const { vista, mapa, ctl } = await iniciado();
  await ctl.elegirMunicipio(B.ine);
  assert.deepEqual(ultima(mapa.r.encuadres), B.bbox);
  assert.equal(vista.seleccionado, B.ine);
  await ctl.elegirMunicipio(D.ine);
  assert.deepEqual(ultima(mapa.r.encuadres), D.bbox);
});

test("CA2: mapa.js encuadra [oeste, sur, este, norte] como [[sur, oeste], [norte, este]]", () => {
  const { mapa, m } = mapaReal();
  mapa.encuadrar(A.bbox);
  const [oeste, sur, este, norte] = A.bbox;
  assert.deepEqual(ultima(m.encuadres), [
    [sur, oeste],
    [norte, este],
  ]);
});

test("CA2: vista.js llena las sugerencias del buscador con una opción por municipio, por textContent", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.ponerMunicipios(INDICE.municipios.map((m) => ({ ine: m.ine, nombre: m.nombre })));
  // Historia #185: el selector es un buscador (combobox) cuyas sugerencias son opciones ARIA.
  vista.mostrarSugerencias(INDICE.municipios.map((m) => ({ ine: m.ine, nombre: m.nombre })));
  const opciones = doc.elementos.sugerencias.children;
  assert.deepEqual(
    opciones.map((o) => [o.tagName, o.getAttribute("role"), o.dataset.ine, o.textContent]),
    INDICE.municipios.map((m) => ["li", "option", m.ine, m.nombre]),
  );
  assert.equal(doc.elementos.buscar.getAttribute("aria-expanded"), "true");
});

// --- CA3 --------------------------------------------------------------------------------

test("CA3: desactivar una capa solo la oculta a ella y no recarga ni quita la otra", async () => {
  const { mapa, ctl } = await iniciado();
  const anadidas = mapa.r.anadidas.length;
  const quitadas = mapa.r.quitadas.length;
  ctl.cambiarCapa("vias_pecuarias", false);
  assert.deepEqual(ultima(mapa.r.mostradas), ["vias_pecuarias", false]);
  assert.equal(mapa.presentes.get("vias_pecuarias"), false);
  assert.equal(mapa.presentes.get("camino_actual"), true);
  ctl.cambiarCapa("vias_pecuarias", true);
  assert.deepEqual(ultima(mapa.r.mostradas), ["vias_pecuarias", true]);
  assert.equal(mapa.presentes.get("vias_pecuarias"), true);
  assert.equal(mapa.r.anadidas.length, anadidas, "no se recarga ninguna capa");
  assert.equal(mapa.r.quitadas.length, quitadas, "no se quita ninguna capa");
});

test("CA3: la visibilidad elegida se conserva al cambiar de municipio", async () => {
  const { mapa, ctl } = await iniciado();
  ctl.cambiarCapa("camino_actual", false);
  await ctl.elegirMunicipio(B.ine);
  assert.equal(mapa.presentes.get("camino_actual"), false);
  assert.equal(mapa.presentes.get("vias_pecuarias"), true);
});

test("CA3: mapa.js mostrarCapa quita y repone solo esa capa", () => {
  const { mapa, reg, m } = mapaReal();
  mapa.anadirCapa("vias_pecuarias", { type: "FeatureCollection", features: [] }, {
    clave: "viasPecuarias",
    alPulsar: () => null,
  });
  mapa.anadirCapa("camino_actual", { type: "FeatureCollection", features: [] }, {
    clave: "caminoActual",
    alPulsar: () => null,
  });
  const [vias, camino] = reg.grupos;
  mapa.mostrarCapa("vias_pecuarias", false);
  assert.equal(m.hasLayer(vias), false);
  assert.equal(m.hasLayer(camino), true);
  mapa.mostrarCapa("vias_pecuarias", true);
  assert.equal(m.hasLayer(vias), true);
  assert.equal(m.hasLayer(camino), true);
  assert.equal(reg.grupos.length, 2, "no se crea ninguna capa nueva");
});

// --- CA4 --------------------------------------------------------------------------------

test("CA4: la atribución de una capa se ve solo mientras está activa; la base, siempre", async () => {
  const { mapa, ctl } = await iniciado();
  const base = [...BASE_MUNICIPIO];
  assert.deepEqual(ultima(mapa.r.atribuciones), [...base, VIAS.atribucion, CAMINO.atribucion]);
  ctl.cambiarCapa("vias_pecuarias", false);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...base, CAMINO.atribucion]);
  ctl.cambiarCapa("camino_actual", false);
  assert.deepEqual(ultima(mapa.r.atribuciones), base);
  ctl.cambiarCapa("vias_pecuarias", true);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...base, VIAS.atribucion]);
  // El fondo está siempre: el de la vista de España al arrancar, la ortofoto en un municipio.
  for (const lista of mapa.r.atribuciones) {
    const fondo = lista[0] === MAPA.atribuciones[0] ? MAPA : ORTO;
    assert.deepEqual(lista.slice(0, fondo.atribuciones.length), [...fondo.atribuciones], "el fondo está siempre");
  }
});

test("CA4: una capa que no carga no muestra su atribución", async () => {
  // Historia #406: las vías pecuarias son globales; si no carga ningún municipio, no hay atribución.
  const sinVias = async (ruta) => {
    if (ruta.includes("vias_pecuarias/")) throw new Error(`HTTP 404 en ${ruta}`);
    return cargarJsonFixture(ruta);
  };
  const { mapa, ctl } = await iniciado(sinVias);
  await ctl.elegirMunicipio(C.ine);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...BASE_MUNICIPIO, CAMINO.atribucion]);
});

test("CA4: mapa.js sustituye la lista entera de atribuciones, sin prefijo de Leaflet", () => {
  const { mapa, control, m } = mapaReal();
  assert.equal(m.opciones.attributionControl, false);
  assert.deepEqual(control.opciones, { prefix: false, position: "bottomright" });
  assert.equal(control.mapa, m);
  // Antes de pedir teselas ya está la atribución del fondo inicial (#185: el mapa gris).
  assert.deepEqual(control.textos, [...MAPA.atribuciones]);
  mapa.ponerAtribuciones([...BASE_MUNICIPIO, VIAS.atribucion]);
  assert.deepEqual(control.textos, [...BASE_MUNICIPIO, VIAS.atribucion]);
  mapa.ponerAtribuciones([...BASE_MUNICIPIO]);
  assert.deepEqual(control.textos, [...BASE_MUNICIPIO]);
});

test("CA4: mapa.js pasa las atribuciones como texto plano (escapado)", () => {
  const { mapa, control } = mapaReal();
  mapa.ponerAtribuciones(["<a href='x'>enlace</a> & más"]);
  assert.deepEqual(control.textos, ["&lt;a href=&#39;x&#39;&gt;enlace&lt;/a&gt; &amp; más"]);
  assert.equal(escaparTexto(VIAS.atribucion), VIAS.atribucion);
  assert.equal(escaparTexto(CAMINO.atribucion), CAMINO.atribucion);
});

// --- CA6 --------------------------------------------------------------------------------

const TRAMPA = {
  nombre: "<b>Cordel</b> de prueba",
  titular: "Persona Inventada S.L.",
  refcat: "99999A00100001",
  propietario: "Persona Inventada",
  tipo: "<b>Cordel</b>",
  descripcion: "tramo cortado ilegalmente",
  html: "<img src=x onerror=alert(1)>",
};

test("CA6: la ficha solo lleva título, fuente y, en vías pecuarias, el nombre", () => {
  assert.deepEqual(fichaDe(VIAS, TRAMPA), {
    titulo: VIAS.titulo,
    fuente: VIAS.fuente,
    nombre: TRAMPA.nombre,
  });
  // Historia #490: el camino actual lleva su `textoFicha` aprobado.
  assert.deepEqual(fichaDe(CAMINO, TRAMPA), { titulo: CAMINO.titulo, fuente: CAMINO.fuente, texto: CAMINO.textoFicha });
  assert.deepEqual(fichaDe(VIAS, { titular: "x" }), { titulo: VIAS.titulo, fuente: VIAS.fuente });
  assert.deepEqual(fichaDe(VIAS, null), { titulo: VIAS.titulo, fuente: VIAS.fuente });
  assert.deepEqual(fichaDe(VIAS, { nombre: 7 }), { titulo: VIAS.titulo, fuente: VIAS.fuente });
});

test("CA6: la ficha del controlador nunca lleva propietarios, refcat ni textos de corte", async () => {
  // Historia #185: sin popups; al pulsar, el controlador abre la ficha en el panel de la vista.
  const { mapa, vista } = await iniciado();
  for (const { id, opciones } of mapa.r.anadidas) {
    opciones.alPulsar(TRAMPA, null);
    const nodo = vista.ficha.ficha;
    const texto = JSON.stringify(vista.ficha);
    for (const prohibido of ["Persona Inventada", "99999A00100001", "cortado", "ilegal", "onerror"]) {
      assert.ok(!texto.includes(prohibido), `${id}: ${prohibido}`);
    }
    // Historia #490: el camino actual añade su `textoFicha` aprobado.
    const claves = { vias_pecuarias: ["fuente", "nombre", "titulo"], camino_actual: ["fuente", "texto", "titulo"] };
    assert.deepEqual(Object.keys(nodo).sort(), claves[id] ?? ["fuente", "titulo"]);
  }
  for (const capa of CONFIG.capas) {
    for (const texto of [capa.titulo, capa.fuente]) {
      assert.doesNotMatch(texto, /cort|ilegal|propiet|titular|catastr/i);
    }
  }
});

test("CA6: vista.js inserta la ficha como texto, nunca como HTML", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  // Historia #185: la ficha de una vía pecuaria va al panel (nombre en el título).
  vista.abrirFicha({ tipo: "trazado", capaId: "vias_pecuarias", id: null, nombreCapa: VIAS.nombre, ficha: fichaDe(VIAS, TRAMPA), atribucion: VIAS.atribucion }); // innerHTML lanzaría
  const nodo = panelDe(doc);
  assert.ok(nodo.textContent.includes("<b>Cordel</b> de prueba"), "el marcado queda como texto");
  assert.ok(nodo.textContent.includes(VIAS.titulo));
  assert.ok(nodo.textContent.includes(VIAS.fuente));
  for (const prohibido of ["Persona Inventada", "99999A00100001", "cortado"]) {
    assert.ok(!nodo.textContent.includes(prohibido));
  }
});

test("CA6: mapa.js no abre popups: al pulsar llama a alPulsar con las propiedades y el id", () => {
  // Historia #185: la ficha va en un panel; mapa.js no inserta ningún contenido propio.
  const { mapa, reg } = mapaReal();
  const recibidas = [];
  mapa.anadirCapa("vias_pecuarias", {
    type: "FeatureCollection",
    features: [{ type: "Feature", id: "abc", properties: TRAMPA, geometry: null }],
  }, {
    clave: "viasPecuarias",
    alPulsar: (props, id) => recibidas.push([props, id]),
  });
  const sub = reg.geojsons[1].subcapas[0]; // [0] es el halo
  assert.equal(sub.popups.length, 0, "sin bindPopup");
  sub.disparar("click");
  assert.deepEqual(recibidas, [[TRAMPA, "abc"]]);
});

// --- CA9 --------------------------------------------------------------------------------

test("CA9: una capa con 404 da un error que nombra capa y municipio; la otra se dibuja", async () => {
  // Historia #406: la capa de vías es global; el 404 de las de C es un error parcial y se ven las demás.
  const { mapa, vista, ctl } = await iniciado(cargarJsonConViasDeCRotas);
  const desde = mapa.r.anadidas.length;
  await ctl.elegirMunicipio(C.ine);
  assert.ok(vista.mensaje.includes(VIAS.titulo), vista.mensaje);
  assert.ok(vista.mensaje.includes(C.nombre), vista.mensaje);
  assert.equal(vista.estados.vias_pecuarias, "error_parcial");
  assert.equal(vista.estados.camino_actual, "ok");
  assert.deepEqual(anadidasDesde(mapa, desde).map((a) => a.id), ["camino_actual"]);
});

test("CA9: un JSON inválido da error de esa capa; la otra se dibuja", async () => {
  const { mapa, vista, ctl } = await iniciado();
  const desde = mapa.r.anadidas.length;
  await ctl.elegirMunicipio(D.ine);
  assert.ok(vista.mensaje.includes(CAMINO.titulo), vista.mensaje);
  assert.ok(vista.mensaje.includes(D.nombre), vista.mensaje);
  assert.equal(vista.estados.camino_actual, "error");
  assert.equal(vista.estados.vias_pecuarias, "ok");
  // Las vías ya estaban cargadas (#406): elegir D solo recarga el camino actual, que falla.
  assert.deepEqual(anadidasDesde(mapa, desde).map((a) => a.id), []);
});

test("CA9: elegir otro municipio funciona y borra el mensaje", async () => {
  const { mapa, vista, ctl } = await iniciado();
  await ctl.elegirMunicipio(D.ine);
  assert.notEqual(vista.mensaje, "");
  const desde = mapa.r.anadidas.length;
  await ctl.elegirMunicipio(A.ine);
  assert.equal(vista.mensaje, "");
  assert.deepEqual(anadidasDesde(mapa, desde).map((a) => a.id).sort(), ["camino_actual"]);
  assert.equal(vista.estados.vias_pecuarias, "ok");
});

test("CA9: un JSON válido que no es FeatureCollection es fallo, no vacío", async () => {
  const cargar = async (ruta) =>
    ruta.endsWith("indice.json") ? INDICE : ruta.includes("vias_pecuarias") ? { type: "Feature" } : cargarJsonFixture(ruta);
  const { vista } = await iniciado(cargar);
  assert.equal(vista.estados.vias_pecuarias, "error");
  assert.ok(vista.mensaje.includes(VIAS.titulo));
});

test("CA9: vista.js escribe el mensaje en su región y lo limpia", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.mostrarMensaje("No se pudo cargar la capa «X» de Y.");
  assert.equal(doc.elementos.mensaje.textContent, "No se pudo cargar la capa «X» de Y.");
  vista.limpiarMensaje();
  assert.equal(doc.elementos.mensaje.textContent, "");
  vista.ponerEstadoCapa("vias_pecuarias", "error");
  assert.equal(doc.elementos["estado-vias_pecuarias"].textContent, CONFIG.textos.errorCapa);
});

// --- CA10 -------------------------------------------------------------------------------

test("CA10: el mapa base usa la URL de config.js y un fallo de tesela no quita capas", () => {
  const { mapa, reg, m, fallos } = mapaReal();
  // Historia #185: un fondo por entrada de config.js (con sus rótulos si los tiene); arranca el
  // de la vista de España.
  assert.deepEqual(reg.tiles.map((t) => t.datos), CONFIG.fondos.flatMap((f) => (f.rotulos ? [f.url, f.rotulos] : [f.url])));
  const base = reg.tiles.find((t) => t.datos === MAPA.url);
  assert.ok(m.hasLayer(base));
  assert.ok(!m.hasLayer(reg.tiles.find((t) => t.datos === ORTO.url)));
  assert.equal(base.opciones.maxZoom, 19);
  assert.equal(base.opciones.minZoom, 5);
  assert.equal(base.opciones.crossOrigin, false);
  mapa.anadirCapa("vias_pecuarias", { type: "FeatureCollection", features: [] }, {
    clave: "viasPecuarias",
    alPulsar: () => null,
  });
  const presentesAntes = new Set(m.presentes);
  base.eventos.tileerror({});
  base.eventos.tileerror({});
  assert.equal(fallos.length, 2);
  assert.deepEqual(m.presentes, presentesAntes);
  assert.ok(m.hasLayer(reg.grupos[0]));
});

test("CA10: el controlador avisa una vez del mapa base caído sin tocar las capas", async () => {
  const { mapa, vista, ctl } = await iniciado();
  const r = JSON.stringify(mapa.r);
  ctl.falloTesela();
  ctl.falloTesela();
  assert.equal(vista.avisoBase, CONFIG.textos.mapaBaseNoDisponible);
  assert.equal(JSON.stringify(mapa.r), r, "ninguna llamada al mapa");
  assert.equal(vista.mensaje, "", "no se confunde con el error de capa");
});

// --- CA13 -------------------------------------------------------------------------------

test("CA13: una capa vacía no es error, indica «sin trazados» y su interruptor funciona", async () => {
  // Historia #406: las vías son globales; «vacía» es que ningún municipio tiene trazados.
  const todasVacias = async (ruta) =>
    ruta.includes("vias_pecuarias/") ? coleccionVaciaDeC() : cargarJsonFixture(ruta);
  const { mapa, vista, ctl } = await iniciado(todasVacias);
  await ctl.elegirMunicipio(B.ine);
  assert.equal(vista.mensaje, "");
  assert.equal(vista.estados.vias_pecuarias, "vacia");
  assert.equal(vista.estados.camino_actual, "ok");
  ctl.cambiarCapa("vias_pecuarias", false);
  assert.deepEqual(ultima(mapa.r.mostradas), ["vias_pecuarias", false]);
  ctl.cambiarCapa("vias_pecuarias", true);
  assert.deepEqual(ultima(mapa.r.mostradas), ["vias_pecuarias", true]);
});

test("CA13: una capa que el índice no lista se trata como vacía, sin error", async () => {
  const indice = { municipios: [{ ...A, capas: { camino_actual: A.capas.camino_actual } }] };
  const cargar = async (ruta) => (ruta.endsWith("indice.json") ? indice : cargarJsonFixture(ruta));
  const { vista, ctl, mapa } = await iniciado(cargar);
  assert.equal(vista.mensaje, "");
  assert.equal(vista.estados.vias_pecuarias, "vacia");
  ctl.cambiarCapa("vias_pecuarias", false); // no falla aunque no esté en el mapa
  assert.deepEqual(mapa.r.anadidas.map((a) => a.id), ["camino_actual"]);
});

test("CA13: vista.js muestra «sin trazados de esta capa en el municipio»", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.ponerEstadoCapa("vias_pecuarias", "vacia");
  assert.equal(
    doc.elementos["estado-vias_pecuarias"].textContent,
    "sin trazados de esta capa en el municipio",
  );
  vista.ponerEstadoCapa("vias_pecuarias", "ok");
  assert.equal(doc.elementos["estado-vias_pecuarias"].textContent, "");
});

// --- CA14 -------------------------------------------------------------------------------

test("CA14: un MultiPolygon y un MultiLineString de 2 partes llegan enteros al mapa", async () => {
  const { mapa } = await iniciado();
  const vias = mapa.r.anadidas.find((a) => a.id === "vias_pecuarias").geojson;
  const camino = mapa.r.anadidas.find((a) => a.id === "camino_actual").geojson;
  const multiPol = vias.features.find((f) => f.geometry.type === "MultiPolygon");
  const multiLin = camino.features.find((f) => f.geometry.type === "MultiLineString");
  assert.equal(multiPol.geometry.coordinates.length, 2);
  assert.equal(multiLin.geometry.coordinates.length, 2);
  // Historia #406: la capa de vías junta todos los municipios, con el `ine` en el id del mapa.
  const esperadas = [];
  for (const m of [A, B, D]) {
    for (const f of (await leer(m.capas.vias_pecuarias)).features) esperadas.push({ ...f, id: `${m.ine}:${f.id}` });
  }
  assert.deepEqual(vias.features, esperadas);
  // Historia #407: el camino actual es por zona; con A elegido (sus vecinos no entran) son los suyos.
  const deA = await leer(A.capas.camino_actual);
  assert.deepEqual(camino.features, deA.features.map((f) => ({ ...f, id: `${A.ine}:${f.id}` })));
});

test("CA14: mapa.js da una única ficha por trazado multiparte, igual en todas sus partes", async () => {
  const { mapa, reg } = mapaReal();
  const vias = await leer(A.capas.vias_pecuarias);
  const fichas = [];
  mapa.anadirCapa("vias_pecuarias", vias, {
    clave: "viasPecuarias",
    alPulsar: (props) => fichas.push(fichaDe(VIAS, props)),
  });
  const capa = reg.geojsons[1]; // [0] es el halo, [1] la línea
  assert.equal(capa.datos, vias, "el GeoJSON llega sin trocear");
  assert.equal(capa.subcapas.length, vias.features.length, "una capa por trazado");
  const multi = capa.subcapas.find((s) => s.feature.geometry.type === "MultiPolygon");
  // Historia #185: sin popups; un solo layer y un solo clic para todas las partes.
  assert.equal(multi.popups.length, 0);
  multi.disparar("click");
  assert.deepEqual(fichas, [{
    titulo: VIAS.titulo,
    fuente: VIAS.fuente,
    nombre: "Vereda sintética multiparte",
  }]);
});

// --- unidades ---------------------------------------------------------------------------

test("unidad: validarIndice conserva el orden y rechaza formas inválidas", () => {
  assert.deepEqual(validarIndice(INDICE).map((m) => m.ine), ["99001", "99002", "99003", "99004"]);
  const malos = [
    null,
    {},
    { municipios: {} },
    { municipios: [{ ...A, ine: "28" }] },
    { municipios: [A, A] },
    { municipios: [{ ...A, nombre: "" }] },
    { municipios: [{ ...A, bbox: [1, 2, 3] }] },
    { municipios: [{ ...A, bbox: [-3.3, 40.0, -3.4, 40.1] }] },
    { municipios: [{ ...A, capas: { vias_pecuarias: "https://otro.host/x.geojson" } }] },
    { municipios: [{ ...A, capas: { vias_pecuarias: "../x.geojson" } }] },
    { municipios: [{ ...A, capas: { vias_pecuarias: "/x.geojson" } }] },
  ];
  for (const malo of malos) assert.throws(() => validarIndice(malo), JSON.stringify(malo));
});

test("unidad: un índice que no carga muestra un error y no deja el selector a medias", async () => {
  const cargar = async () => {
    throw new Error("HTTP 404");
  };
  const { vista, mapa } = await iniciado(cargar);
  assert.equal(vista.mensaje, CONFIG.textos.errorIndice);
  assert.equal(vista.municipios, null);
  // Solo el fondo de la vista de España: sin cobertura ni capas.
  assert.deepEqual(mapa.r.atribuciones, [[...MAPA.atribuciones]]);
});

test("unidad: una elección antigua que termina tarde no pisa la más reciente", async () => {
  const esperas = [];
  const cargar = (ruta) => {
    if (ruta.endsWith("indice.json")) return Promise.resolve(INDICE);
    if (ruta.endsWith("cobertura.geojson")) return cargarJsonFixture(ruta); // #185
    if (ruta.includes("vias_pecuarias/")) return cargarJsonFixture(ruta); // global (#406)
    if (ruta.endsWith("vias.json")) return cargarJsonFixture(ruta); // global (#405)
    if (ruta.endsWith("inventario.json")) return cargarJsonFixture(ruta); // global (#238)
    return new Promise((resolve, reject) => {
      esperas.push(() => cargarJsonFixture(ruta).then(resolve, reject));
    });
  };
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  // Desde #185 `iniciar()` abre España; el enlace `?municipio=` hace que elija A.
  const inicio = ctl.iniciar({ municipio: A.ine }); // sus cargas quedan pendientes
  // Se espera a que A haya pedido sus dos capas (antes van el índice y la cobertura).
  // Por tiempo y no por vueltas: la cobertura se lee de disco y en CI tarda más.
  const limite = Date.now() + 2000;
  while (esperas.length < 1 && Date.now() < limite) await new Promise((r) => setTimeout(r, 5));
  assert.equal(esperas.length, 1, "A pide solo su camino actual: las vías son globales (#406)");
  const deA = esperas.splice(0);
  const eleccionC = ctl.elegirMunicipio(C.ine);
  await new Promise((r) => setImmediate(r));
  for (const soltar of esperas.splice(0)) soltar();
  await eleccionC;
  for (const soltar of deA) soltar();
  await inicio;
  const porMunicipio = mapa.r.anadidas.filter((a) => a.id !== "vias_pecuarias");
  // Historia #407: la capa por zona es una colección de rasgos con el `ine` en el id del mapa.
  const ines = new Set(porMunicipio.flatMap((a) => a.geojson.features.map((f) => String(f.id).split(":")[0])));
  assert.deepEqual([...ines], ["99003"]);
  assert.equal(ctl.estado.actual, C.ine);
});

test("unidad: atribucionesVisibles exige capa cargada y visible", () => {
  const estado = {
    fondo: "ortofoto",
    cobertura: false,
    capas: {
      vias_pecuarias: { cargada: true, visible: false },
      camino_actual: { cargada: false, visible: true },
    },
  };
  assert.deepEqual(atribucionesVisibles(CONFIG, estado), [...ORTO.atribuciones]);
  // Historia #185: con la cobertura dibujada se añade su atribución; el fondo manda la base.
  assert.deepEqual(
    atribucionesVisibles(CONFIG, { ...estado, fondo: "mapa", cobertura: true }),
    [...MAPA.atribuciones, CONFIG.cobertura.atribucion],
  );
});

test("unidad: crearMapa falla con un mensaje claro si la librería no está cargada", () => {
  delete globalThis.L;
  assert.throws(() => crearMapa("x", { fondos: CONFIG.fondos }), /no está cargada/);
});

// --- historia #95: indicios de discrepancia ---------------------------------------------
// Los nombres empiezan por "H95 CA<n>:" para filtrarlos desde tests/acceptance/test_historia_95.py.

const INDICIOS = CONFIG.capas.find((c) => c.id === "discrepancias");
const RUTA_IND = "discrepancias/99001.geojson";
const AVISO = CONFIG.textos.avisoIndicio;

const propsIndicio = (extra = {}) => ({
  tipo: "AUSENTE_EN_FUENTE",
  etiqueta: "Trazado en una fuente y no en otra",
  texto: "Por comprobar: texto sintético.",
  aviso: AVISO,
  confianza: "media",
  evidencia: [
    {
      papel: "sujeto",
      fuente: "fuente sintética A",
      anio: 1956,
      origen: "sintetico",
      url: "https://ejemplo.invalid/a",
      fecha_descarga: "2026-11-26",
      licencia: "CC BY 4.0 sintética",
      atribucion: "Atribución sintética A",
    },
    {
      papel: "contraparte",
      fuente: "fuente sintética B",
      anio: null,
      origen: "sintetico",
      url: "http://ejemplo.invalid/b",
      fecha_descarga: "2026-11-25",
      licencia: "CC BY 4.0 sintética B",
      atribucion: "Atribución sintética B",
    },
  ],
  criterio: "criterio_sintetico v3",
  descripcion_criterio: "Descripción sintética del criterio.",
  aviso_omision: null,
  ...extra,
});

const coleccion = (...props) => ({
  type: "FeatureCollection",
  features: props.map((p, i) => ({
    type: "Feature",
    properties: p,
    geometry:
      i % 2 === 0
        ? { type: "LineString", coordinates: [[-3.4, 40.08], [-3.39, 40.09]] }
        : { type: "Polygon", coordinates: [[[-3.4, 40.08], [-3.39, 40.08], [-3.39, 40.09], [-3.4, 40.08]]] },
  })),
});

function indiceConIndicios(sinIndicios = false) {
  return {
    municipios: INDICE.municipios.map((m, i) =>
      i === 0 && !sinIndicios ? { ...m, capas: { ...m.capas, discrepancias: RUTA_IND } } : m,
    ),
  };
}

function cargadorIndicios(respuestaIndicios, sinIndicios = false) {
  const llamadas = [];
  const cargar = async (ruta) => {
    llamadas.push(ruta);
    if (ruta.endsWith("indice.json")) return indiceConIndicios(sinIndicios);
    if (ruta.endsWith(RUTA_IND)) {
      if (respuestaIndicios instanceof Error) throw respuestaIndicios;
      return respuestaIndicios;
    }
    return cargarJsonFixture(ruta);
  };
  return { cargar, llamadas };
}

const hijos = (nodo) => nodo.children.flatMap((h) => [h, ...hijos(h)]);
// #1108: el enlace de la invitación («contacto/») no sale de los datos.
const enlaces = (nodo) => hijos(nodo).filter((h) => h.tagName === "a" && h.atributos?.href !== "contacto/");

// Historia #185: la ficha se pinta en un panel; su texto es el de la cabecera (tipo y título,
// con la etiqueta) y el del cuerpo. `panelDe` los junta en un nodo para leerlos en orden.
function panelDe(doc) {
  const panel = new ElementoFalso("aside");
  panel.children = ["ficha-tipo", "ficha-titulo", "ficha-cuerpo"].map((id) => doc.elementos[id]);
  return panel;
}

function nodoDe(propiedades, comparacion = null, revision = null) {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.abrirFicha({
    tipo: "indicio",
    capaId: "discrepancias",
    id: null,
    nombreCapa: "Tramo por comprobar",
    ficha: fichaIndicio(propiedades, CONFIG),
    comparacion,
    revision,
  });
  return panelDe(doc);
}

test("H95 CA1: la capa de indicios se carga del índice y se dibuja con estilo distinto", async () => {
  const { cargar, llamadas } = cargadorIndicios(coleccion(propsIndicio()));
  const { mapa, vista } = await iniciado(cargar);
  assert.ok(llamadas.includes(CONFIG.datos + RUTA_IND));
  const dibujada = mapa.r.anadidas.find((a) => a.id === "discrepancias");
  assert.ok(dibujada, "se dibuja");
  assert.equal(INDICIOS.titulo, "Tramos por comprobar"); // #1108
  // Historia #165: el estilo ya no es un objeto plano sino una clave del sistema de diseño.
  // Los indicios usan claves `indicio*`, distintas de las de las otras dos capas, y punteadas.
  const clavesIndicio = Object.values(INDICIOS.estilo.claves);
  assert.deepEqual(clavesIndicio, ["indicioBaja", "indicioMedia", "indicioAlta"]);
  for (const otra of [VIAS, CAMINO]) {
    assert.ok(!clavesIndicio.includes(otra.estilo.clave));
  }
  for (const clave of clavesIndicio) {
    assert.ok(estilosMod.estilo(clave).linea.dashArray, "trazo punteado");
  }
  assert.equal(typeof dibujada.opciones.claveDe, "function");
  // La ficha de un indicio pulsado es la de indicios, no la genérica (#185: va al panel).
  dibujada.opciones.alPulsar(propsIndicio(), "0123456789abcdef");
  assert.equal(vista.ficha.tipo, "indicio");
  assert.equal(vista.ficha.ficha.disponible, true);
});

test("H95 CA2: nace apagada, sin atribución; al marcar y desmarcar aparece y desaparece", async () => {
  const { cargar } = cargadorIndicios(coleccion(propsIndicio()));
  const { mapa, ctl } = await iniciado(cargar);
  const base = [...BASE_MUNICIPIO];
  assert.equal(mapa.presentes.get("discrepancias"), false);
  assert.equal(mapa.presentes.get("vias_pecuarias"), true);
  assert.equal(mapa.presentes.get("camino_actual"), true);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...base, VIAS.atribucion, CAMINO.atribucion]);
  ctl.cambiarCapa("discrepancias", true);
  assert.equal(mapa.presentes.get("discrepancias"), true);
  assert.deepEqual(ultima(mapa.r.atribuciones), [
    ...base,
    VIAS.atribucion,
    CAMINO.atribucion,
    INDICIOS.atribucion,
  ]);
  ctl.cambiarCapa("discrepancias", false);
  assert.equal(mapa.presentes.get("discrepancias"), false);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...base, VIAS.atribucion, CAMINO.atribucion]);
});

test("H95 CA3: un municipio sin la capa en el índice dice «sin indicios publicados», sin error", async () => {
  const { cargar, llamadas } = cargadorIndicios(coleccion(), true);
  const { mapa, vista } = await iniciado(cargar);
  assert.equal(vista.estados.discrepancias, "sin_indicios");
  assert.equal(vista.mensaje, "");
  assert.ok(!llamadas.some((r) => r.includes("discrepancias")));
  assert.deepEqual(mapa.r.anadidas.map((a) => a.id).sort(), ["camino_actual", "vias_pecuarias"]);
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerEstadoCapa("discrepancias", "sin_indicios");
  assert.equal(doc.elementos["estado-discrepancias"].textContent, "sin tramos por comprobar publicados");
});

test("H95 CA4: un fichero que falla o no es FeatureCollection da error de esa capa; las otras se dibujan", async () => {
  for (const respuesta of [new Error("HTTP 404"), { type: "Feature" }, null]) {
    const { cargar } = cargadorIndicios(respuesta);
    const { mapa, vista } = await iniciado(cargar);
    assert.equal(vista.estados.discrepancias, "error");
    assert.ok(vista.mensaje.includes(INDICIOS.titulo), vista.mensaje);
    assert.deepEqual(mapa.r.anadidas.map((a) => a.id).sort(), ["camino_actual", "vias_pecuarias"]);
  }
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerEstadoCapa("discrepancias", "error");
  assert.equal(doc.elementos["estado-discrepancias"].textContent, "no se pudo cargar");
});

test("H95 CA5: la ficha va en orden: etiqueta, texto, confianza, aviso y fuentes", () => {
  const t = nodoDe(propsIndicio()).textContent;
  const orden = [
    "Trazado en una fuente y no en otra",
    "confianza media",
    "Por comprobar: texto sintético.",
    AVISO,
    "fuente sintética A",
  ].map((s) => t.indexOf(s));
  assert.ok(orden.every((i) => i >= 0), JSON.stringify(orden));
  assert.deepEqual(orden, [...orden].sort((a, b) => a - b));
  for (const nivel of ["baja", "media", "alta"]) {
    assert.ok(nodoDe(propsIndicio({ confianza: nivel })).textContent.includes(`confianza ${nivel}`));
  }
});

test("H95 CA6: cada fuente con papel, nombre, año, fecha, licencia, atribución y enlace https", () => {
  const nodo = nodoDe(propsIndicio());
  const t = nodo.textContent;
  for (const s of [
    "sujeto: fuente sintética A (1956)",
    "contraparte: fuente sintética B (año no declarado)",
    "2026-11-26",
    "2026-11-25",
    "CC BY 4.0 sintética",
    "Atribución sintética A",
    "Atribución sintética B",
  ]) {
    assert.ok(t.includes(s), s);
  }
  const a = enlaces(nodo);
  assert.equal(a.length, 1, "solo la URL https es un enlace");
  assert.equal(a[0].atributos.href, "https://ejemplo.invalid/a");
  assert.equal(a[0].atributos.rel, "noopener noreferrer");
  assert.ok(t.includes("http://ejemplo.invalid/b"), "la URL no https se muestra como texto");
  for (const url of ["javascript:alert(1)", "//otro.host/x", "HTTPS://x", ""]) {
    const n = nodoDe(propsIndicio({ evidencia: [{ ...propsIndicio().evidencia[0], url }] }));
    assert.equal(enlaces(n).length, 0, url);
  }
});

test("H95 CA7: criterio con versión, su descripción y el aviso de omisión si existe", () => {
  const t = nodoDe(propsIndicio()).textContent;
  assert.ok(t.includes("criterio_sintetico v3"));
  assert.ok(t.includes("Descripción sintética del criterio."));
  const con = nodoDe(propsIndicio({ aviso_omision: "Se omitió una fuente sintética." })).textContent;
  assert.ok(con.includes("Se omitió una fuente sintética."));
  assert.ok(!t.includes("omitió"), "con null no se muestra");
});

test("H95 CA8: el aviso siempre está; sin aviso en la feature se usa el fijo; forma rota solo aviso", () => {
  assert.ok(nodoDe(propsIndicio()).textContent.includes(AVISO));
  assert.equal(fichaIndicio(propsIndicio({ aviso: undefined }), CONFIG).aviso, AVISO);
  assert.equal(fichaIndicio(propsIndicio({ aviso: "  " }), CONFIG).aviso, AVISO);
  const rotas = [
    {},
    null,
    undefined,
    "texto",
    propsIndicio({ texto: undefined }),
    propsIndicio({ evidencia: "no-lista" }),
    propsIndicio({ evidencia: null }),
  ];
  for (const rota of rotas) {
    const nodo = nodoDe(rota);
    assert.ok(nodo.textContent.includes(AVISO), JSON.stringify(rota));
    assert.ok(nodo.textContent.includes("ficha no disponible"), JSON.stringify(rota));
    assert.ok(!nodo.textContent.includes("fuente sintética"));
  }
  assert.doesNotThrow(() => nodoDe(propsIndicio({ evidencia: [null, 3, "x", {}] })));
});

test("H95 CA9: el marcado HTML de los datos se ve como texto y nada usa innerHTML", () => {
  const html = "<img src=x onerror=alert(1)>";
  const nodo = nodoDe(
    propsIndicio({
      etiqueta: html,
      texto: `texto ${html}`,
      evidencia: [{ ...propsIndicio().evidencia[0], fuente: html, atribucion: html, url: html }],
    }),
  ); // el documento falso lanza si algo toca innerHTML/outerHTML/insertAdjacentHTML
  assert.ok(nodo.textContent.includes(html));
  assert.equal(enlaces(nodo).length, 0);
  assert.ok(!hijos(nodo).some((h) => h.tagName === "img"));
});

test("H95 CA10: las fichas del GeoJSON real no llevan refcat ni propiedades fuera de la lista blanca", async () => {
  const real = JSON.parse(await readFile(join(DATOS, "discrepancias", "28043.geojson"), "utf8"));
  assert.ok(real.features.length > 0);
  for (const f of real.features) {
    const trampa = { ...f.properties, titular: "Persona Inventada", refcat: "99999A00100001", id: "x" };
    const ficha = fichaIndicio(trampa, CONFIG);
    const t = nodoDe(trampa).textContent;
    assert.ok(!REFCAT.test(t), t);
    assert.ok(!t.includes("Persona Inventada") && !t.includes("99999A00100001"));
    assert.ok(!JSON.stringify(ficha).includes("Persona Inventada"));
    // `planeamiento` es opcional: solo si el indicio cruza planeamiento (#403, ADR 0124).
    assert.deepEqual(Object.keys(ficha).filter((k) => k !== "planeamiento").sort(), [
      "aviso",
      "avisoOmision",
      "confianza",
      "criterio",
      "descripcionCriterio",
      "disponible",
      "etiqueta",
      "evidencia",
      "texto",
    ]);
    assert.ok(t.includes(f.properties.texto) && t.includes(f.properties.aviso));
  }
  assert.ok(REFCAT.test("99999A00100001"), "el patrón de refcat no está vacío");
});

test("H95 CA12: al cambiar de municipio los indicios del anterior se quitan y manda la última petición", async () => {
  const { cargar } = cargadorIndicios(coleccion(propsIndicio()));
  const { mapa, ctl } = await iniciado(cargar);
  assert.equal(mapa.presentes.has("discrepancias"), true);
  await ctl.elegirMunicipio(B.ine);
  assert.equal(mapa.presentes.has("discrepancias"), false);
  assert.ok(mapa.r.quitadas.includes("discrepancias"));

  const esperas = [];
  const lenta = (ruta) => {
    if (ruta.endsWith("indice.json")) return Promise.resolve(indiceConIndicios());
    if (ruta.endsWith(RUTA_IND)) {
      return new Promise((resolve) => esperas.push(() => resolve(coleccion(propsIndicio()))));
    }
    return cargarJsonFixture(ruta);
  };
  const m = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl2 = crearControlador({ mapa: m, cargarJson: lenta, vista, config: CONFIG_HEREDADA });
  const inicio = ctl2.iniciar();
  await new Promise((r) => setImmediate(r));
  await ctl2.elegirMunicipio(B.ine);
  for (const soltar of esperas.splice(0)) soltar();
  await inicio;
  assert.ok(!m.r.anadidas.some((a) => a.id === "discrepancias"), "el indicio tardío no se mezcla");
});

test("H95 CA13: cada atribución del sidecar publicado sale en alguna ficha o en la capa", async () => {
  const real = JSON.parse(await readFile(join(DATOS, "discrepancias", "28043.geojson"), "utf8"));
  const sidecar = JSON.parse(
    await readFile(join(DATOS, "discrepancias", "28043.geojson.procedencia.json"), "utf8"),
  );
  // La ficha como la arma `modeloFicha` para un indicio: también la tabla de convergencia (#248) y
  // las imágenes (#459), que llevan atribuciones propias (p. ej. el aviso legal de la IDEM).
  const notas = controladorMod.notasComparacion(real.properties);
  const fichaReal = (p) => {
    const doc = documentoFalso();
    crearVista(doc, CONFIG.textos).abrirFicha({
      tipo: "indicio", capaId: "discrepancias", id: null, nombreCapa: "Tramo por comprobar",
      ficha: fichaIndicio(p, CONFIG),
      comparacion: controladorMod.fichaImagenesIndicio(p, notas, CONFIG),
      convergencia: controladorMod.fichaConvergencia(p),
      desaparicion: controladorMod.fichaDesaparicion(p),
      revision: null,
    });
    return panelDe(doc).textContent;
  };
  // El recorrido por los vuelos (#862) pinta la atribución de cada paso en su pie: un vuelo que
  // solo sale en el recorrido de algún indicio (p. ej. OLISTAT 1997-1999 en la pasada @4) también
  // queda a la vista. Se toman los pasos tal como los arma `fichaRecorrido`.
  const { fichaRecorrido: recorridoDe, pasosDeVentana: pasosDe } = await importar("reproductor.js");
  const delRecorrido = real.features.flatMap((f) => {
    const rec = recorridoDe(f.properties, real.properties, CONFIG);
    return rec === null ? [] : rec.ventanas.flatMap((_, k) => pasosDe(rec, k).map((p) => p.atribucion));
  });
  const visible = [INDICIOS.atribucion, ...real.features.map((f) => fichaReal(f.properties)), ...delRecorrido];
  assert.ok(sidecar.atribucion.length > 0);
  for (const a of sidecar.atribucion) {
    assert.ok(visible.some((t) => t.includes(a)), a);
  }
  assert.equal(sidecar.aviso, AVISO);
});

test("unidad: visibleInicial manda; sin él una capa nace encendida", async () => {
  const { ctl } = await iniciado();
  assert.equal(ctl.estado.capas.discrepancias.visible, false);
  assert.equal(ctl.estado.capas.vias_pecuarias.visible, true);
  assert.equal(ctl.estado.capas.camino_actual.visible, true);
});

// --- Historia #165: estilos de capa del sistema de diseño -------------------------------------

const { BASE, ESTILOS, CLAVES, RELLENO, estilo, estiloTrazado, temaDe } = estilosMod;
const ESTADOS = ["normal", "hover", "seleccionado"];
const TEMAS = ["claro", "oscuro"];
const plano = (x) => JSON.parse(JSON.stringify(x)); // quita el prototipo de otro contexto de vm

async function cargarOriginalDiseno() {
  const vm = await import("node:vm");
  const codigo = await readFile(DISENO, "utf8");
  const ventana = {};
  // `document` falso: el original solo lo lee en temaActual(), que aquí no se llama.
  vm.runInNewContext(codigo, { window: ventana, document: {} });
  return ventana.PasoComunEstilos;
}

const lineaDe = (coords) => ({ type: "LineString", coordinates: coords });
const cuadro = {
  type: "Polygon",
  coordinates: [[[-3.4, 40.08], [-3.39, 40.08], [-3.39, 40.09], [-3.4, 40.08]]],
};
const feat = (geometry, properties = {}) => ({ type: "Feature", properties, geometry });
const coleccionDe = (...features) => ({ type: "FeatureCollection", features });
const SEGMENTO = [[-3.4, 40.08], [-3.39, 40.09]];

// Capa dibujada con el L falso: devuelve el halo y la línea de cada trazado.
function dibujar(mapa, reg, id, geojson, opciones) {
  const desde = reg.geojsons.length;
  mapa.anadirCapa(id, geojson, { alPulsar: () => null, ...opciones });
  const [capaHalo, capaLinea] = reg.geojsons.slice(desde);
  return capaLinea.subcapas.map((linea, i) => ({ linea, halo: capaHalo.subcapas[i] }));
}

test("H165 CA1: estilo() es idéntico al del sistema de diseño en todas las combinaciones", async () => {
  const original = await cargarOriginalDiseno();
  // #171 añade la clave `candidato`, que no existe en el sistema de diseño original: se compara
  // todo lo que el original define y se comprueba que `candidato` es lo único añadido.
  // #226 añade también `montesUtilidadPublica`.
  const PROPIAS = ["indicioSinConfirmar", "indicioInformativo", "candidato", "montesUtilidadPublica", "servidumbreCauces", "planeamiento", "nomenclatorNgbe"];
  const sinPropia = (o) => Object.fromEntries(Object.entries(plano(o)).filter(([k]) => !PROPIAS.includes(k)));
  const sinCandidato = (porTema) => Object.fromEntries(Object.entries(plano(porTema)).map(([t, v]) => [t, typeof v === "object" ? sinPropia(v) : v]));
  assert.deepEqual(sinCandidato(BASE), plano(original.BASE));
  assert.deepEqual(sinCandidato(ESTILOS), plano(original.ESTILOS));
  assert.deepEqual([...CLAVES].filter((c) => !(c in original.BASE.claro)), ["indicioSinConfirmar", "indicioInformativo", "candidato", "montesUtilidadPublica", "servidumbreCauces", "planeamiento", "nomenclatorNgbe"]);
  for (const clave of ["viasPecuarias", "caminoActual", "trazadoHistorico", "indicioBaja", "indicioMedia", "indicioAlta"]) {
    for (const e of ESTADOS) {
      for (const t of TEMAS) {
        assert.deepEqual(plano(estilo(clave, e, t)), plano(original.estilo(clave, e, t)), `${clave} ${e} ${t}`);
      }
    }
  }
  assert.throws(() => estilo("noExiste", "normal", "claro"), Error);
  assert.throws(() => estilo("viasPecuarias", "noExiste", "claro"), Error);
  assert.throws(() => estilo("viasPecuarias", "normal", "noExiste"), Error);
});

test("H165 CA2: las familias se distinguen por trazo y los indicios crecen con la confianza", () => {
  const n = (clave) => estilo(clave, "normal", "claro").linea;
  const familias = ["viasPecuarias", "caminoActual", "trazadoHistorico", "indicioMedia"].map((c) => {
    const { weight, dashArray } = n(c);
    return JSON.stringify([weight, dashArray]);
  });
  assert.equal(new Set(familias).size, 4, "pares (weight, dashArray) distintos dos a dos");
  assert.equal(n("viasPecuarias").dashArray, null);
  assert.equal(n("caminoActual").dashArray, null);
  assert.ok(n("viasPecuarias").weight > n("caminoActual").weight, "banda ancha frente a línea fina");
  const hueco = (c) => Number(n(c).dashArray.split(" ")[1]);
  const [baja, media, alta] = ["indicioBaja", "indicioMedia", "indicioAlta"];
  assert.ok(n(baja).weight < n(media).weight && n(media).weight < n(alta).weight);
  assert.ok(n(baja).opacity < n(media).opacity && n(media).opacity < n(alta).opacity);
  assert.ok(hueco(baja) > hueco(media) && hueco(media) > hueco(alta));
});

test("H165 CA3: hover engorda y conserva el halo; seleccionar pinta el halo de selección", () => {
  for (const t of TEMAS) {
    const normal = estilo("caminoActual", "normal", t);
    const hover = estilo("caminoActual", "hover", t);
    const sel = estilo("caminoActual", "seleccionado", t);
    assert.ok(hover.linea.weight > normal.linea.weight && hover.halo.weight > normal.halo.weight);
    assert.equal(hover.halo.color, normal.halo.color);
    assert.equal(sel.halo.color, BASE.seleccionHalo[t]);
    assert.ok(sel.linea.weight > normal.linea.weight);
  }
  assert.equal(BASE.seleccionHalo.claro, "#ffffff");
  assert.equal(BASE.seleccionHalo.oscuro, "#e8ebe8");
});

test("H165 CA3: una sola selección en todo el mapa; mouseout no la suelta y cerrar la ficha sí", () => {
  const { mapa, reg } = mapaReal();
  const [a] = dibujar(mapa, reg, "vias_pecuarias", coleccionDe(feat(lineaDe(SEGMENTO))), { clave: "viasPecuarias", orden: 10 });
  const [b] = dibujar(mapa, reg, "camino_actual", coleccionDe(feat(lineaDe(SEGMENTO))), { clave: "caminoActual", orden: 30 });
  const sel = (clave) => estiloTrazado(clave, "seleccionado", "claro", false);
  const nor = (clave) => estiloTrazado(clave, "normal", "claro", false);

  a.linea.disparar("mouseover");
  assert.deepEqual(a.linea.ultimoEstilo, estiloTrazado("viasPecuarias", "hover", "claro", false).linea);
  assert.equal(a.halo.ultimoEstilo.color, nor("viasPecuarias").halo.color, "el halo conserva su color");
  a.linea.disparar("mouseout");
  assert.deepEqual(a.linea.ultimoEstilo, nor("viasPecuarias").linea);

  a.linea.disparar("click");
  assert.deepEqual(a.linea.ultimoEstilo, sel("viasPecuarias").linea);
  assert.equal(a.halo.ultimoEstilo.color, BASE.seleccionHalo.claro);
  assert.equal(a.halo.frentes, 1);
  assert.equal(a.linea.frentes, 1);

  b.linea.disparar("click");
  assert.deepEqual(b.linea.ultimoEstilo, sel("caminoActual").linea);
  assert.deepEqual(a.linea.ultimoEstilo, nor("viasPecuarias").linea, "A vuelve a normal");
  assert.deepEqual(a.halo.ultimoEstilo, nor("viasPecuarias").halo);

  b.linea.disparar("mouseover");
  b.linea.disparar("mouseout");
  assert.deepEqual(b.linea.ultimoEstilo, sel("caminoActual").linea, "mouseout no la suelta");
  // Historia #185: sin popups; cerrar la ficha llama a `deseleccionar`, que suelta la selección.
  mapa.deseleccionar();
  assert.deepEqual(b.linea.ultimoEstilo, nor("caminoActual").linea);
  assert.deepEqual(b.halo.ultimoEstilo, nor("caminoActual").halo);
});

// `propsIndicio` trae una confianza por defecto: aquí se quita para probar la propiedad ausente.
function sinConfianza(extra) {
  const props = propsIndicio(extra);
  if (!("confianza" in extra)) delete props.confianza;
  return props;
}

function indiciosConConfianzas() {
  const confianzas = [{ confianza: "baja" }, { confianza: "media" }, { confianza: "alta" }, { confianza: null }, { confianza: "ALTA" }, {}];
  return coleccionDe(...confianzas.map((c, i) => feat(i % 2 === 0 ? lineaDe(SEGMENTO) : cuadro, sinConfianza(c))));
}

test("H165 CA4: cada capa usa su clave, con halo debajo y línea encima en el mismo pane", async () => {
  const reg = instalarLFalso();
  const mapa = crearMapa("contenedor", { fondos: CONFIG.fondos, tema: "claro" });
  const { cargar } = cargadorIndicios(indiciosConConfianzas());
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar({ municipio: INDICE.municipios[0].ine });
  // Historia #185: antes de las capas, la cobertura dibuja tres GeoJSON (velo, halo y bordes).
  const trazados = reg.geojsons.filter((g) => !String(g.opciones.pane).startsWith("pc-cobertura"));
  // Historia #478: las dos capas por zona llevan además una diana invisible (área pulsable).
  assert.equal(trazados.length, 8, "tres capas, dos dibujos cada una y una diana en las dos de zona");
  // Historia #407: las capas por zona terminan de cargar en cualquier orden; se toman por pane.
  const dePane = (id) => trazados.filter((g) => g.opciones.pane === `pc-capa-${id}`);
  const [viasH, viasL] = dePane("vias_pecuarias");
  const [camH, camL] = dePane("camino_actual");
  const [indH, indL] = dePane("discrepancias");

  for (const [halo, linea] of [[viasH, viasL], [camH, camL], [indH, indL]]) {
    assert.equal(halo.opciones.interactive, false);
    assert.notEqual(linea.opciones.interactive, false);
    assert.equal(halo.opciones.pane, linea.opciones.pane, "mismo pane");
    assert.ok(reg.geojsons.indexOf(halo) < reg.geojsons.indexOf(linea), "el halo se añade antes");
    assert.equal(halo.subcapas.length, linea.subcapas.length);
  }
  const poli = (f) => ["Polygon", "MultiPolygon"].includes(f.geometry?.type);
  for (const s of viasL.subcapas) {
    assert.deepEqual(s.estiloInicial, estiloTrazado("viasPecuarias", "normal", "claro", poli(s.feature)).linea);
  }
  for (const s of camL.subcapas) {
    assert.deepEqual(s.estiloInicial, estiloTrazado("caminoActual", "normal", "claro", poli(s.feature)).linea);
  }
  const esperadas = ["indicioBaja", "indicioMedia", "indicioAlta", "indicioBaja", "indicioBaja", "indicioBaja"];
  indL.subcapas.forEach((s, i) => {
    assert.deepEqual(s.estiloInicial, estiloTrazado(esperadas[i], "normal", "claro", poli(s.feature)).linea, `indicio ${i}`);
  });
  // Pulsar sigue mostrando la ficha: un nodo construido con textContent, no una cadena HTML.
  // Historia #185: en el panel de la ficha, no en un popup.
  assert.equal(indL.subcapas[0].popups.length, 0);
  indL.subcapas[0].disparar("click");
  const cuerpo = doc.elementos["ficha-cuerpo"];
  assert.equal(cuerpo.children.length, 1);
  assert.ok(cuerpo.children[0].children.length > 0);
  assert.equal(doc.elementos.ficha.getAttribute("hidden"), null, "el panel se abre");
  viasL.subcapas[0].disparar("click");
  assert.equal(typeof doc.elementos["ficha-cuerpo"].children[0], "object");
});

test("H165 CA4: anadirCapa exige exactamente una clave válida o claveDe", () => {
  const { mapa } = mapaReal();
  const vacio = coleccionDe();
  assert.throws(() => mapa.anadirCapa("x", vacio, { alPulsar: () => null }), Error);
  assert.throws(() => mapa.anadirCapa("x", vacio, { clave: "viasPecuarias", claveDe: () => "caminoActual", alPulsar: () => null }), Error);
  assert.throws(() => mapa.anadirCapa("x", vacio, { clave: "noExiste", alPulsar: () => null }), Error);
});

test("H165 CA4: opcionesDeEstilo traduce config.js; confianza desconocida da indicioBaja", () => {
  const { opcionesDeEstilo } = controladorMod;
  assert.deepEqual(opcionesDeEstilo(VIAS), { clave: "viasPecuarias" });
  assert.deepEqual(opcionesDeEstilo(CAMINO), { clave: "caminoActual" });
  const { claveDe } = opcionesDeEstilo(INDICIOS);
  assert.equal(claveDe({ confianza: "baja" }), "indicioBaja");
  assert.equal(claveDe({ confianza: "media" }), "indicioMedia");
  assert.equal(claveDe({ confianza: "alta" }), "indicioAlta");
  for (const raro of [{ confianza: null }, { confianza: "ALTA" }, {}, null, undefined, { confianza: "__proto__" }, { confianza: "toString" }]) {
    assert.equal(claveDe(raro), "indicioBaja", JSON.stringify(raro));
  }
});

test("H165 CA6: el módulo exporta lo acordado, congelado, y estilo() devuelve copias", () => {
  assert.deepEqual([...CLAVES], ["viasPecuarias", "caminoActual", "trazadoHistorico", "indicioBaja", "indicioMedia", "indicioAlta", "indicioSinConfirmar", "indicioInformativo", "candidato", "montesUtilidadPublica", "servidumbreCauces", "planeamiento", "nomenclatorNgbe"]);
  for (const nombre of ["BASE", "ESTILOS", "CLAVES", "RELLENO", "estilo", "estiloTrazado", "temaDe"]) {
    assert.ok(nombre in estilosMod, nombre);
  }
  const congelado = (o) => Object.isFrozen(o) && Object.values(o).every((v) => v === null || typeof v !== "object" || congelado(v));
  assert.ok(congelado(BASE), "BASE congelado en profundidad");
  assert.deepEqual({ ...RELLENO }, { viasPecuarias: 0.15, montesUtilidadPublica: 0.12, servidumbreCauces: 0.1, planeamiento: 0.05, nomenclatorNgbe: 0.6, indicioBaja: 0.1, indicioMedia: 0.1, indicioAlta: 0.1, indicioSinConfirmar: 0.06, indicioInformativo: 0.05 });
  for (const clave of CLAVES) assert.ok(ESTILOS.claro[clave].normal.linea && ESTILOS.oscuro[clave].seleccionado.halo, clave);
  const primero = estilo("indicioAlta", "hover", "oscuro");
  primero.linea.weight = 999;
  primero.halo.color = "rojo";
  const segundo = estilo("indicioAlta", "hover", "oscuro");
  assert.notEqual(segundo.linea.weight, 999);
  assert.notEqual(segundo.halo.color, "rojo");
  assert.equal(BASE.oscuro.indicioAlta.weight, 9);
});

test("H165 CA7: un polígono lleva halo sin relleno y línea con relleno tenue; las líneas, sin relleno", () => {
  const { mapa, reg } = mapaReal();
  const multi = { type: "MultiPolygon", coordinates: [cuadro.coordinates, cuadro.coordinates] };
  const multiLinea = { type: "MultiLineString", coordinates: [SEGMENTO, [[-3.3, 40.08], [-3.29, 40.09]]] };
  const trazados = dibujar(mapa, reg, "vias_pecuarias", coleccionDe(feat(cuadro), feat(multi), feat(lineaDe(SEGMENTO)), feat(multiLinea)), { clave: "viasPecuarias", orden: 10 });
  const [pol, mpol, lin, mlin] = trazados;
  for (const t of [pol, mpol]) {
    const normal = t.linea.ultimoEstilo;
    assert.equal(t.halo.ultimoEstilo.fill, false);
    assert.equal(normal.fill, true);
    assert.equal(normal.fillColor, normal.color);
    assert.equal(normal.fillOpacity, RELLENO.viasPecuarias);
    t.linea.disparar("mouseover");
    assert.equal(t.linea.ultimoEstilo.fillOpacity, RELLENO.viasPecuarias + 0.1);
    assert.equal(t.halo.ultimoEstilo.fill, false);
    t.linea.disparar("mouseout");
    t.linea.disparar("click");
    assert.equal(t.linea.ultimoEstilo.fillOpacity, RELLENO.viasPecuarias + 0.1);
    assert.equal(t.linea.ultimoEstilo.fill, true);
    assert.equal(t.halo.ultimoEstilo.fill, false);
  }
  for (const t of [lin, mlin]) {
    assert.equal(t.linea.ultimoEstilo.fill, false);
    assert.equal(t.halo.ultimoEstilo.fill, false);
  }
  // Un MultiPolygon de dos partes es un solo trazado: un clic y una selección (#185: sin popup).
  assert.equal(typeof mpol.linea.eventos.click, "function");
  assert.equal(mpol.linea.popups.length, 0);
  assert.equal(trazados.length, 4);
  mpol.linea.disparar("click");
  pol.linea.disparar("click");
  assert.equal(mpol.linea.ultimoEstilo.fillOpacity, RELLENO.viasPecuarias, "la anterior vuelve a normal");
  // Indicios de la misma forma.
  const ind = dibujar(mapa, reg, "discrepancias", coleccionDe(feat(cuadro, { confianza: "alta" })), { claveDe: () => "indicioAlta", orden: 40 });
  assert.equal(ind[0].linea.ultimoEstilo.fillOpacity, RELLENO.indicioAlta);
  assert.equal(ind[0].halo.ultimoEstilo.fill, false);
  // Una clave sin relleno (camino actual) nunca rellena.
  assert.equal(estiloTrazado("caminoActual", "normal", "claro", true).linea.fill, false);
});

test("H165 CA8: cada capa tiene su pane con zIndex 400 + orden, sea cual sea el orden de carga", () => {
  const { mapa, reg } = mapaReal();
  dibujar(mapa, reg, "camino_actual", coleccionDe(), { clave: "caminoActual", orden: 30 });
  dibujar(mapa, reg, "vias_pecuarias", coleccionDe(), { clave: "viasPecuarias", orden: 10 });
  dibujar(mapa, reg, "discrepancias", coleccionDe(), { claveDe: () => "indicioBaja", orden: 40 });
  const z = (id) => Number(reg.panes["pc-capa-" + id].style.zIndex);
  assert.equal(reg.panes["pc-capa-vias_pecuarias"].style.zIndex, "410");
  assert.equal(z("camino_actual"), 430);
  assert.equal(z("discrepancias"), 440);
  assert.ok(z("vias_pecuarias") < z("camino_actual") && z("camino_actual") < z("discrepancias"));
  for (const capa of reg.geojsons) assert.ok(capa.opciones.pane.startsWith("pc-capa-"));
  assert.deepEqual(CONFIG.capas.map((c) => [c.id, c.orden]), [["vias_pecuarias", 10], ["camino_actual", 30], ["montes_utilidad_publica", 20], ["servidumbre_cauces", 5], ["planeamiento", 6], ["nomenclator_ngbe", 35], ["discrepancias", 40], ["discrepancias_informativas", 38], ["candidatos", 50]]);
  // Volver a dibujar una capa reutiliza su pane.
  const antes = reg.panes["pc-capa-camino_actual"];
  dibujar(mapa, reg, "camino_actual", coleccionDe(), { clave: "caminoActual", orden: 30 });
  assert.equal(reg.panes["pc-capa-camino_actual"], antes);
});

test("H165 CA9: quitar una capa suelta la selección; ponerTema reestila todo y conserva la selección", () => {
  const { mapa, reg } = mapaReal();
  const [a] = dibujar(mapa, reg, "vias_pecuarias", coleccionDe(feat(cuadro)), { clave: "viasPecuarias", orden: 10 });
  a.linea.disparar("click");
  mapa.quitarCapa("vias_pecuarias");
  const llamadas = a.linea.estilos.length + a.halo.estilos.length;
  const [b] = dibujar(mapa, reg, "vias_pecuarias", coleccionDe(feat(cuadro)), { clave: "viasPecuarias", orden: 10 });
  b.linea.disparar("click");
  assert.equal(a.linea.estilos.length + a.halo.estilos.length, llamadas, "no se restaura el trazado quitado");
  assert.deepEqual(b.linea.ultimoEstilo, estiloTrazado("viasPecuarias", "seleccionado", "claro", true).linea);

  const [c] = dibujar(mapa, reg, "camino_actual", coleccionDe(feat(lineaDe(SEGMENTO))), { clave: "caminoActual", orden: 30 });
  mapa.ponerTema("oscuro");
  assert.deepEqual(b.linea.ultimoEstilo, estiloTrazado("viasPecuarias", "seleccionado", "oscuro", true).linea, "sigue seleccionado");
  assert.equal(b.halo.ultimoEstilo.color, BASE.seleccionHalo.oscuro);
  assert.deepEqual(c.linea.ultimoEstilo, estiloTrazado("caminoActual", "normal", "oscuro", false).linea);
  assert.deepEqual(c.halo.ultimoEstilo, estiloTrazado("caminoActual", "normal", "oscuro", false).halo);
  // Una capa añadida después usa el tema vigente.
  const [d] = dibujar(mapa, reg, "discrepancias", coleccionDe(feat(cuadro, { confianza: "media" })), { claveDe: () => "indicioMedia", orden: 40 });
  assert.equal(d.linea.ultimoEstilo.color, BASE.oscuro.indicioMedia.color);
});

test("H165 CA10: temaDe — el forzado gana; si no, la preferencia del sistema", () => {
  assert.equal(temaDe("claro", true), "claro");
  assert.equal(temaDe("oscuro", false), "oscuro");
  assert.equal(temaDe(null, true), "oscuro");
  assert.equal(temaDe(undefined, false), "claro");
  assert.equal(temaDe("otro", true), "oscuro");
  assert.equal(temaDe("", false), "claro");
});

test("H165 CA10: crearMapa recibe el tema inicial", () => {
  const { mapa, reg } = mapaReal({ tema: "oscuro" });
  const [t] = dibujar(mapa, reg, "camino_actual", coleccionDe(feat(lineaDe(SEGMENTO))), { clave: "caminoActual" });
  assert.equal(t.linea.ultimoEstilo.color, BASE.oscuro.caminoActual.color);
});

test("H165 CA11: config.js sin colores y con claves del sistema de diseño", () => {
  assert.ok(!/#[0-9a-fA-F]{6}\b/.test(JSON.stringify(CONFIG.capas)));
  for (const capa of CONFIG.capas) {
    assert.equal(typeof capa.orden, "number");
    const e = capa.estilo;
    const nombradas = e.clave !== undefined ? [e.clave] : [...Object.values(e.claves), e.defecto];
    for (const clave of nombradas) assert.ok(CLAVES.includes(clave), clave);
  }
});

// --- Historia #166: estados de capa en el panel ------------------------------------------

test("H166 CA4: en carga, una barra aria-hidden y el texto; textContent es el de config.js", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.ponerEstadoCapa("vias_pecuarias", "cargando");
  const el = doc.elementos["estado-vias_pecuarias"];
  assert.equal(el.dataset.estado, "cargando");
  assert.equal(el.textContent, CONFIG.textos.cargando);
  assert.equal(el.textContent, "cargando…");
  assert.equal(el.children.length, 2);
  const [barra, texto] = el.children;
  assert.equal(barra.className, "pc-progreso");
  assert.equal(barra.atributos["aria-hidden"], "true");
  assert.equal(barra.children.length, 1);
  assert.equal(barra.children[0].tagName, "i");
  assert.equal(texto.tagName, "span");
});

test("H166 CA4: vacía y error llevan solo el texto, sin barra, y el estado anterior se limpia", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.ponerEstadoCapa("vias_pecuarias", "cargando");
  vista.ponerEstadoCapa("vias_pecuarias", "vacia");
  const el = doc.elementos["estado-vias_pecuarias"];
  assert.equal(el.dataset.estado, "vacia");
  assert.equal(el.textContent, CONFIG.textos.sinTrazados);
  assert.ok(el.children.every((c) => c.className !== "pc-progreso"));
  vista.ponerEstadoCapa("vias_pecuarias", "error");
  assert.equal(el.dataset.estado, "error");
  assert.equal(el.textContent, CONFIG.textos.errorCapa);
  assert.equal(el.children.length, 1);
  vista.ponerEstadoCapa("discrepancias", "sin_indicios");
  assert.equal(doc.elementos["estado-discrepancias"].textContent, CONFIG.textos.sinIndicios);
  vista.ponerEstadoCapa("vias_pecuarias", "ok");
  assert.equal(el.textContent, "");
  assert.equal(el.children.length, 0);
  assert.equal(el.dataset.estado, "ok");
});

test("H166 CA4: el error de una capa deja las otras dibujadas y en ok", async () => {
  const cargar = async (ruta) =>
    ruta.endsWith("indice.json") ? INDICE : ruta.includes("vias_pecuarias") ? { type: "Feature" } : cargarJsonFixture(ruta);
  const { mapa, vista } = await iniciado(cargar);
  assert.equal(vista.estados.vias_pecuarias, "error");
  assert.equal(vista.estados.camino_actual, "ok");
  assert.ok(mapa.r.anadidas.some((a) => a.id === "camino_actual"));
  assert.ok(!mapa.r.anadidas.some((a) => a.id === "vias_pecuarias"));
});

// --- Historia #171: tramos a verificar (capa `candidatos`) ------------------------------------
// Nombres «H171 CA<n>:». Fixture sintética generada con el sink de #170 (tests/fixtures/site).

const CANDIDATOS = CONFIG.capas.find((c) => c.id === "candidatos");
const RUTA_CAND = "candidatos/99001.geojson";
const PUBLICADO = JSON.parse(await readFile(process.env.VISOR_CANDIDATOS, "utf8"));
const copia = (x) => JSON.parse(JSON.stringify(x));
const TODAS = ["camino_actual", "vias_pecuarias"];

function cargadorCandidatos(respuesta, { enIndice = true } = {}) {
  const llamadas = [];
  const cargar = async (ruta) => {
    llamadas.push(ruta);
    if (ruta.endsWith("indice.json")) {
      return {
        municipios: INDICE.municipios.map((m, i) =>
          i === 0 && enIndice ? { ...m, capas: { ...m.capas, candidatos: RUTA_CAND } } : m,
        ),
      };
    }
    if (ruta.endsWith(RUTA_CAND)) {
      if (respuesta instanceof Error) throw respuesta;
      return respuesta;
    }
    return cargarJsonFixture(ruta);
  };
  return { cargar, llamadas };
}

const nodoCand = (propiedades) => nodoDe(propiedades);

test("H171 CA1: la capa está en el panel con su título, apagada, y su atribución solo si activa y cargada", async () => {
  assert.equal(CANDIDATOS.titulo, "Tramos por comprobar revisados por una persona");
  assert.equal(CANDIDATOS.visibleInicial, false);
  const { cargar, llamadas } = cargadorCandidatos(copia(PUBLICADO));
  const { mapa, ctl } = await iniciado(cargar);
  assert.ok(llamadas.includes(CONFIG.datos + RUTA_CAND));
  assert.equal(mapa.presentes.get("candidatos"), false, "dibujada pero apagada");
  const base = [...BASE_MUNICIPIO, VIAS.atribucion, CAMINO.atribucion];
  assert.deepEqual(ultima(mapa.r.atribuciones), base);
  ctl.cambiarCapa("candidatos", true);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...base, CANDIDATOS.atribucion]);
  ctl.cambiarCapa("candidatos", false);
  assert.deepEqual(ultima(mapa.r.atribuciones), base);
  // Activa pero sin cargar (municipio sin la capa): no aporta atribución.
  const sin = cargadorCandidatos(copia(PUBLICADO), { enIndice: false });
  const r = await iniciado(sin.cargar);
  r.ctl.cambiarCapa("candidatos", true);
  assert.deepEqual(ultima(r.mapa.r.atribuciones), base);
});

test("H171 CA2: la ficha muestra etiqueta, texto, aviso, confianza y fuentes; nada fuera de la lista blanca", async () => {
  const { cargar } = cargadorCandidatos(copia(PUBLICADO));
  const { mapa, vista } = await iniciado(cargar);
  const dibujada = mapa.r.anadidas.find((a) => a.id === "candidatos");
  assert.deepEqual(
    dibujada.geojson.features.map((f) => f.geometry.type),
    ["LineString", "MultiLineString", "LineString"],
  );
  assert.equal(dibujada.opciones.clave, "candidato");
  assert.equal(dibujada.opciones.orden, 50);
  for (const f of PUBLICADO.features) {
    const trampa = { ...f.properties, id: f.id, titular: "Persona Inventada", refcat: "99999A00100001" };
    dibujada.opciones.alPulsar(trampa, f.id);
    const ficha = vista.ficha.ficha; // #185: el modelo que el controlador manda al panel
    assert.equal(ficha.disponible, true);
    const t = nodoCand(trampa).textContent;
    const p = f.properties;
    const orden = [p.etiqueta, `confianza ${p.confianza}`, p.texto, p.aviso, `${p.evidencia[0].papel}: ${p.evidencia[0].fuente}`].map((s) => t.indexOf(s));
    assert.ok(orden.every((i) => i >= 0), JSON.stringify(orden));
    assert.deepEqual(orden, [...orden].sort((a, b) => a - b));
    for (const e of p.evidencia) {
      for (const s of [e.papel, e.fuente, e.fecha_descarga, e.licencia, e.atribucion]) assert.ok(t.includes(s), s);
      assert.ok(t.includes("año no declarado"), "anio null");
    }
    assert.ok(t.includes("Dirección General del Catastro"), "el Catastro va atribuido");
    for (const prohibido of [f.id, "Persona Inventada", "99999A00100001", "Criterio:"]) {
      assert.ok(!t.includes(prohibido), prohibido);
    }
    assert.ok(!JSON.stringify(ficha).includes(f.id));
    assert.deepEqual(Object.keys(ficha).sort(), [
      "aviso", "avisoOmision", "confianza", "criterio", "descripcionCriterio",
      "disponible", "etiqueta", "evidencia", "texto",
    ]);
    const a = enlaces(nodoCand(trampa));
    assert.equal(a.length, p.evidencia.length, "las URL https son enlaces");
  }
  // Sin aviso en el feature se usa el fijo de config.js.
  const { aviso: _quitado, ...sinAviso } = PUBLICADO.features[0].properties;
  assert.equal(fichaIndicio(sinAviso, CONFIG).aviso, CONFIG.textos.avisoIndicio);
  // Una URL no https no es enlace.
  const ev = { ...PUBLICADO.features[0].properties.evidencia[0], url: "http://ejemplo.invalid/x" };
  assert.equal(enlaces(nodoCand({ ...PUBLICADO.features[0].properties, evidencia: [ev] })).length, 0);
});

test("H171 CA3: el resumen muestra las cuatro frases y «revisado a mano» tal cual, en orden", async () => {
  const { cargar } = cargadorCandidatos(copia(PUBLICADO));
  const { vista } = await iniciado(cargar);
  assert.deepEqual(vista.resumenes.candidatos, {
    frases: PUBLICADO.properties.medicion.texto,
    revisadoAMano: PUBLICADO.properties.revisado_a_mano,
  });
  // Una fixture con frases distintas se ve igual: el visor no recalcula nada.
  const otro = copia(PUBLICADO);
  otro.properties.medicion.texto = ["Uno <b>x</b>.", "Dos 99 %.", "Tres.", "Cuatro 1/1."];
  otro.properties.medicion.cobertura = "0 %"; // cifras que NO deben usarse
  otro.properties.revisado_a_mano = "Marca distinta.";
  const r = await iniciado(cargadorCandidatos(otro).cargar);
  assert.deepEqual(r.vista.resumenes.candidatos, { frases: otro.properties.medicion.texto, revisadoAMano: "Marca distinta." });
  // La vista real las pone con textContent y en orden.
  const doc = documentoFalso();
  const vista2 = crearVista(doc, CONFIG.textos);
  vista2.ponerResumenCapa("candidatos", r.vista.resumenes.candidatos);
  const cont = doc.elementos["resumen-candidatos"];
  // #185 (feedback del fundador): la marca va a la vista y las cuatro frases, en orden, en un
  // plegable «Cómo se ha medido».
  const [marca, plegable] = cont.children;
  assert.equal(marca.tagName, "p");
  assert.equal(marca.textContent, "Marca distinta.");
  assert.equal(plegable.tagName, "details");
  assert.equal(plegable.children[0].textContent, CONFIG.textos.comoSeMide);
  const frases = plegable.children.slice(1);
  assert.deepEqual(frases.map((c) => c.textContent), otro.properties.medicion.texto);
  assert.ok(frases.every((c) => c.tagName === "p"));
  vista2.ponerResumenCapa("candidatos", null);
  assert.equal(cont.children.length, 0);
});

test("H171 CA4: fichero roto o sin medición da error de esa capa, sin tramos y sin resumen; las demás siguen", async () => {
  const sinMedicion = copia(PUBLICADO);
  delete sinMedicion.properties.medicion;
  const treintas = copia(PUBLICADO);
  treintas.properties.medicion.texto = treintas.properties.medicion.texto.slice(0, 3);
  const vacia = copia(PUBLICADO);
  vacia.properties.medicion.texto[2] = "  ";
  const sinMarca = copia(PUBLICADO);
  sinMarca.properties.revisado_a_mano = "";
  const sinProps = copia(PUBLICADO);
  delete sinProps.properties;
  const noCadena = copia(PUBLICADO);
  noCadena.properties.medicion.texto[0] = 4;
  const rotas = [new Error("HTTP 404"), { type: "Feature" }, null, sinMedicion, treintas, vacia, sinMarca, sinProps, noCadena];
  for (const respuesta of rotas) {
    const { mapa, vista } = await iniciado(cargadorCandidatos(respuesta).cargar);
    assert.equal(vista.estados.candidatos, "error");
    assert.ok(vista.mensaje.includes(CANDIDATOS.titulo), vista.mensaje);
    assert.equal(vista.resumenes.candidatos ?? null, null, "sin resumen");
    assert.deepEqual(mapa.r.anadidas.map((a) => a.id).sort(), TODAS, "ningún tramo");
  }
  assert.throws(() => resumenMedicionDe({}), /medición/);
});

const resumenMedicionDe = controladorMod.resumenMedicion;

test("H171 CA5: un municipio sin la capa en el índice dice «sin tramos a verificar publicados», sin error ni petición", async () => {
  const { cargar, llamadas } = cargadorCandidatos(copia(PUBLICADO), { enIndice: false });
  const { mapa, vista } = await iniciado(cargar);
  assert.equal(vista.estados.candidatos, "sin_candidatos");
  assert.equal(vista.mensaje, "");
  assert.ok(!llamadas.some((r) => r.includes("candidatos")));
  assert.deepEqual(mapa.r.anadidas.map((a) => a.id).sort(), TODAS);
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerEstadoCapa("candidatos", "sin_candidatos");
  assert.equal(doc.elementos["estado-candidatos"].textContent, "sin tramos revisados por una persona publicados");
  assert.equal(CONFIG.textos.sinCandidatos, "sin tramos revisados por una persona publicados");
});

test("H171 CA6: un fichero con cero tramos muestra el mismo estado vacío y no muestra el resumen", async () => {
  const vacio = copia(PUBLICADO);
  vacio.features = [];
  const { mapa, vista } = await iniciado(cargadorCandidatos(vacio).cargar);
  assert.equal(vista.estados.candidatos, "sin_candidatos");
  assert.equal(vista.mensaje, "");
  assert.equal(vista.resumenes.candidatos, null);
  assert.ok(!mapa.r.anadidas.some((a) => a.id === "candidatos"));
});

test("H171: al cambiar de municipio se quita la capa y el resumen", async () => {
  const { cargar } = cargadorCandidatos(copia(PUBLICADO));
  const { mapa, vista, ctl } = await iniciado(cargar);
  assert.ok(vista.resumenes.candidatos);
  await ctl.elegirMunicipio(B.ine);
  assert.equal(vista.resumenes.candidatos, null);
  assert.equal(mapa.presentes.has("candidatos"), false);
  assert.equal(vista.estados.candidatos, "sin_candidatos");
});

test("H171 CA7: la clave candidato se distingue de las demás, con tema oscuro, halo y orden por encima de los indicios", () => {
  assert.ok(CLAVES.includes("candidato"));
  assert.equal(CANDIDATOS.estilo.clave, "candidato");
  const n = (clave, tema = "claro") => estilo(clave, "normal", tema);
  const mio = n("candidato");
  const otras = ["viasPecuarias", "caminoActual", "indicioBaja", "indicioMedia", "indicioAlta"];
  for (const clave of otras) {
    const o = n(clave);
    assert.ok(o.linea.dashArray !== mio.linea.dashArray, clave); // #1108: el patrón, no el color
  }
  assert.ok(mio.linea.dashArray, "con patrón, no solo color");
    assert.ok(mio.halo.weight > mio.linea.weight && mio.halo.opacity > 0);
  assert.equal(mio.halo.dashArray, mio.linea.dashArray);
  assert.ok(CANDIDATOS.orden > INDICIOS.orden);
  const { mapa, reg } = mapaReal();
  dibujar(mapa, reg, "discrepancias", coleccionDe(), { clave: "indicioBaja", orden: INDICIOS.orden });
  dibujar(mapa, reg, "candidatos", copia(PUBLICADO), { clave: "candidato", orden: CANDIDATOS.orden });
  assert.ok(Number(reg.panes["pc-capa-candidatos"].style.zIndex) > Number(reg.panes["pc-capa-discrepancias"].style.zIndex));
});

test("H171 CA7: MultiLineString es un solo trazado con un único clic", () => {
  const { mapa, reg } = mapaReal();
  const trazados = dibujar(mapa, reg, "candidatos", copia(PUBLICADO), { clave: "candidato", orden: 50 });
  assert.equal(trazados.length, 3);
  assert.equal(typeof trazados[1].linea.eventos.click, "function");
  assert.equal(trazados[1].linea.popups.length, 0);
  assert.equal(trazados[1].linea.ultimoEstilo.fill, false);
});

test("H171 CA8: ningún texto del visor ni de la fixture lleva palabras vetadas ni referencias catastrales", () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0, "la lista de palabras vetadas no está vacía");
  const textos = [
    CANDIDATOS.titulo, CANDIDATOS.fuente, CANDIDATOS.atribucion, CONFIG.textos.sinCandidatos,
    ...Object.values(PUBLICADO.properties).filter((v) => typeof v === "string"),
    ...PUBLICADO.properties.medicion.texto, ...PUBLICADO.properties.atribucion,
    ...PUBLICADO.features.map((f) => nodoCand(f.properties).textContent),
  ];
  for (const t of textos) {
    assert.ok(!REFCAT.test(t), t);
    for (const palabra of vetadas) assert.ok(!t.toLowerCase().includes(palabra), `${palabra}: ${t}`);
  }
});

// --- Historia #178: imágenes de comparación en la ficha (nombres «H178 CA<n>:») -------------

const PUBLICADO_IMG = JSON.parse(await readFile(process.env.VISOR_CANDIDATOS_IMG, "utf8"));
const CON_IMG = PUBLICADO_IMG.features[0].properties;
const SIN_IMG = PUBLICADO_IMG.features[1].properties;
const NOTAS = PUBLICADO_IMG.properties.comparacion;

// Ficha tal como la arma el controlador al pulsar un tramo del fichero publicado.
async function fichaPulsada(publicado, propiedades) {
  const { cargar } = cargadorCandidatos(copia(publicado));
  const mapa = crearMapaDoble();
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar({ municipio: INDICE.municipios[0].ine });
  const dibujada = mapa.r.anadidas.find((a) => a.id === "candidatos");
  // Historia #185: la ficha se pinta en el panel; se devuelve su cuerpo.
  dibujada.opciones.alPulsar(propiedades, null);
  return doc.elementos["ficha-cuerpo"];
}
const porTag = (nodo, tag) => hijos(nodo).filter((h) => h.tagName === tag);
const porClase = (nodo, clase) => hijos(nodo).filter((h) => h.className === clase);

test("H178 CA1: imágenes en orden cronológico con periodo, atribución, lazy y URL publicada", async () => {
  // Se desordenan en la entrada para comprobar el orden cronológico.
  const props = copia(CON_IMG);
  props.imagenes_comparacion[0].imagenes.reverse();
  const ficha = await fichaPulsada(PUBLICADO_IMG, props);
  const imgs = porTag(ficha, "img");
  assert.equal(imgs.length, 2);
  assert.deepEqual(
    imgs.map((i) => i.atributos.src),
    CON_IMG.imagenes_comparacion[0].imagenes.map((i) => i.url),
  );
  for (const i of imgs) assert.equal(i.atributos.loading, "lazy");
  const texto = ficha.textContent;
  for (const i of CON_IMG.imagenes_comparacion[0].imagenes) {
    assert.ok(texto.includes(i.periodo), i.periodo);
    assert.ok(texto.includes(i.atribucion), i.atribucion);
    assert.ok(i.atribucion.startsWith("Obra derivada de "));
  }
  assert.ok(texto.indexOf("1997-1999") < texto.indexOf("2023"));
  assert.equal(imgs[0].atributos.alt, "Ortofoto de 1997-1999 con el tramo por comprobar marcado");
});

test("H178 CA2: el trazo es un svg con viewBox y una polyline por parte, con createElementNS; se oculta con un control", async () => {
  const ficha = await fichaPulsada(PUBLICADO_IMG, copia(CON_IMG));
  // #185: la ficha también lleva la muestra de la confianza (otro svg); se cuentan los trazos.
  const svgs = porTag(ficha, "svg").filter((n) => n.atributos?.class === "pc-comparacion__trazo");
  assert.equal(svgs.length, 2);
  const [v] = CON_IMG.imagenes_comparacion;
  for (const svg of svgs) {
    assert.equal(svg.espacio, "http://www.w3.org/2000/svg");
    assert.equal(svg.atributos.viewBox, `0 0 ${v.ancho_px} ${v.alto_px}`);
    const lineas = porTag(svg, "polyline");
    assert.equal(lineas.length, v.trazo_px.length);
    assert.equal(lineas[0].espacio, "http://www.w3.org/2000/svg");
    assert.equal(lineas[0].atributos.points, "120,320 520,320");
    assert.equal(lineas[1].atributos.points, "520,330 560,400");
  }
  const [control] = porTag(ficha, "button").filter((b) => b.atributos?.["aria-pressed"] !== undefined);
  assert.equal(control.atributos.type, "button");
  assert.equal(control.atributos["aria-pressed"], "true");
  assert.ok(control.textContent.length > 0, "tiene nombre accesible");
  control.disparar("click");
  assert.equal(control.atributos["aria-pressed"], "false");
  for (const svg of svgs) assert.equal(svg.atributos.hidden, "");
  control.disparar("click");
  for (const svg of svgs) assert.equal(svg.atributos.hidden, undefined);
});

test("H178 CA2: el documento falso prohíbe innerHTML y la vista no lo usa", async () => {
  const fuente = await readFile(join(VISOR_DIR, "vista.js"), "utf8");
  assert.ok(!/innerHTML|outerHTML|insertAdjacentHTML/.test(fuente.replace(/\/\/.*$/gm, "")));
  assert.ok(fuente.includes("createElementNS"));
});

test("H178 CA3: una imagen que falla dice «imagen no disponible», conserva la atribución y el resto de la ficha", async () => {
  const ficha = await fichaPulsada(PUBLICADO_IMG, copia(CON_IMG));
  const [primera] = porTag(ficha, "img");
  primera.disparar("error");
  const lienzos = porClase(ficha, "pc-comparacion__lienzo");
  assert.equal(lienzos[0].textContent, NOTAS.no_disponible);
  assert.equal(porTag(lienzos[0], "img").length, 0);
  assert.equal(porTag(lienzos[1], "img").length, 1, "la otra imagen sigue");
  const [figura] = porClase(ficha, "pc-comparacion__imagen");
  assert.ok(figura.textContent.includes(CON_IMG.imagenes_comparacion[0].imagenes[0].atribucion));
  assert.ok(ficha.textContent.includes(CON_IMG.texto), "el resto de la ficha sigue");
  assert.ok(ficha.textContent.includes(CON_IMG.aviso));
});

test("H178 CA3: una URL que no es https no se carga y se dice no disponible", async () => {
  const props = copia(CON_IMG);
  props.imagenes_comparacion[0].imagenes[0].url = "javascript:alert(1)";
  const ficha = await fichaPulsada(PUBLICADO_IMG, props);
  assert.equal(porTag(ficha, "img").length, 1);
  assert.ok(ficha.textContent.includes(NOTAS.no_disponible));
});

test("H178 CA4: huecos, franjas omitidas y nota de quién sirve las imágenes, con el texto publicado", async () => {
  const ficha = await fichaPulsada(PUBLICADO_IMG, copia(CON_IMG));
  const texto = ficha.textContent;
  assert.ok(texto.includes(NOTAS.huecos[0].texto));
  assert.ok(texto.includes("sin cobertura de ese vuelo"));
  assert.ok(texto.includes(CON_IMG.imagenes_comparacion[0].omitidas[0].franja));
  assert.ok(texto.includes(NOTAS.servidas_por));
  // Sin recomponer: un texto distinto en el fichero se ve igual.
  const otro = copia(PUBLICADO_IMG);
  otro.properties.comparacion.huecos[0].texto = "Texto de hueco distinto.";
  const props = copia(otro.features[0].properties);
  props.imagenes_comparacion[0].omitidas[0].texto = "Omitida distinta.";
  const f2 = await fichaPulsada(otro, props);
  assert.ok(f2.textContent.includes("Texto de hueco distinto."));
  assert.ok(f2.textContent.includes("Omitida distinta."));
});

test("H178 CA5: un tramo sin imagenes_comparacion, o con un campo roto, se ve como antes y sin error", async () => {
  // #185: se compara el cuerpo de la ficha (la cabecera lleva la etiqueta en los dos casos).
  const cuerpoDe = (props) => nodoDe(props, null, CONFIG.textos.marcasRevision[props.revision] ?? null).children[2];
  const antes = cuerpoDe(SIN_IMG).textContent;
  const ficha = await fichaPulsada(PUBLICADO_IMG, copia(SIN_IMG));
  assert.equal(ficha.textContent, antes);
  assert.equal(porTag(ficha, "img").length, 0);
  assert.equal(porTag(ficha, "button").filter((b) => b.atributos?.["aria-pressed"] !== undefined).length, 0);
  // Un fichero anterior a #172 (sin bloque `comparacion`) tampoco da error.
  const viejo = copia(PUBLICADO);
  assert.equal((await fichaPulsada(viejo, copia(viejo.features[0].properties))).textContent, cuerpoDe(viejo.features[0].properties).textContent);
  for (const roto of [null, {}, "x", [], [null], [{}], [{ ancho_px: 0, alto_px: 5, imagenes: [] }]]) {
    const p = { ...copia(SIN_IMG), imagenes_comparacion: roto };
    assert.equal((await fichaPulsada(PUBLICADO_IMG, p)).textContent, antes);
  }
});

test("H178 CA6: ningún texto nuevo del visor ni del fichero lleva palabras vetadas ni referencias catastrales", async () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  const ficha = await fichaPulsada(PUBLICADO_IMG, copia(CON_IMG));
  const textos = [
    CONFIG.textos.tituloComparacion, CONFIG.textos.mostrarTrazo, CONFIG.textos.imagenNoDisponible,
    ficha.textContent, JSON.stringify(PUBLICADO_IMG.properties.comparacion),
    JSON.stringify(CON_IMG.imagenes_comparacion),
  ];
  for (const t of textos) {
    assert.ok(!REFCAT.test(t), t);
    for (const palabra of vetadas) assert.ok(!t.toLowerCase().includes(palabra), `${palabra}: ${t}`);
  }
});

// --- Historia #208: vuelos de la Comunidad de Madrid en la ficha (nombres «H208 CA<n>:») -----

const PUBLICADO_IDEM = JSON.parse(await readFile(process.env.VISOR_CANDIDATOS_IDEM, "utf8"));
const CON_IDEM = PUBLICADO_IDEM.features[0].properties;
const NOTAS_IDEM = PUBLICADO_IDEM.properties.comparacion;
const AVISO_IDEM = "Cartografía de carácter informativo, sin valor vinculante en procedimientos administrativos.";
const ES_IDEM = (imagen) => imagen.franja === "1975" || imagen.franja === "1991";

test("H208 CA5: la ficha cuenta los dos huecos de la serie con el texto publicado", async () => {
  const ficha = await fichaPulsada(PUBLICADO_IDEM, copia(CON_IDEM));
  assert.equal(NOTAS_IDEM.huecos.length, 2);
  for (const hueco of NOTAS_IDEM.huecos) assert.ok(ficha.textContent.includes(hueco.texto), hueco.texto);
  assert.ok(ficha.textContent.includes("De 1958 a 1974:"));
  assert.ok(ficha.textContent.includes("De 1976 a 1990:"));
  assert.ok(!ficha.textContent.includes("1957 a 1997"));
});

test("H208 CA8: cada imagen de Madrid lleva su año, su atribución literal, el aviso de la IDEM y el trazo", async () => {
  const ficha = await fichaPulsada(PUBLICADO_IDEM, copia(CON_IDEM));
  const figuras = porClase(ficha, "pc-comparacion__imagen");
  const imagenes = CON_IDEM.imagenes_comparacion.flatMap((v) => v.imagenes);
  assert.equal(figuras.length, imagenes.length);
  assert.equal(imagenes.filter(ES_IDEM).length, 3, "1975 y 1991 en la primera ventana, 1975 en la segunda");
  for (const [i, imagen] of imagenes.entries()) {
    const figura = figuras[i];
    const [img] = porTag(figura, "img");
    assert.equal(img.atributos.src, imagen.url);
    const [pie] = porTag(figura, "figcaption");
    const parrafos = porTag(pie, "p").map((n) => n.textContent);
    assert.equal(parrafos[0], imagen.periodo);
    assert.equal(parrafos[1], imagen.atribucion);
    const trazos = porTag(figura, "svg").filter((n) => n.atributos?.class === "pc-comparacion__trazo");
    assert.equal(trazos.length, 1, "trazo superpuesto");
    if (ES_IDEM(imagen)) {
      assert.equal(imagen.aviso_fuente, AVISO_IDEM);
      assert.deepEqual(parrafos, [imagen.periodo, imagen.atribucion, AVISO_IDEM]);
      assert.ok(imagen.atribucion.startsWith("Obra derivada de Información geográfica de la Comunidad de Madrid."));
      assert.equal(porTag(pie, "p")[2].className, "ficha-nota");
    } else {
      assert.equal(parrafos.length, 2, "las del IGN no llevan aviso");
    }
  }
  // Quién sirve las imágenes: el IGN y la Comunidad de Madrid, no este sitio.
  assert.ok(ficha.textContent.includes(NOTAS_IDEM.servidas_por));
  assert.ok(NOTAS_IDEM.servidas_por.includes("Comunidad de Madrid"));
  assert.ok(NOTAS_IDEM.servidas_por.includes("este sitio no aloja ninguna"));
  // La segunda ventana dice que 1991 no tiene cobertura.
  assert.ok(ficha.textContent.includes("1991: sin cobertura de ese vuelo"));
});

test("H208 CA8: si el servidor de Madrid no responde, «Imagen no disponible» con atribución y aviso", async () => {
  const ficha = await fichaPulsada(PUBLICADO_IDEM, copia(CON_IDEM));
  const figuras = porClase(ficha, "pc-comparacion__imagen");
  const indice = CON_IDEM.imagenes_comparacion[0].imagenes.findIndex((i) => i.franja === "1975");
  const figura = figuras[indice];
  porTag(figura, "img")[0].disparar("error");
  const [lienzo] = porClase(figura, "pc-comparacion__lienzo");
  assert.equal(lienzo.textContent, NOTAS_IDEM.no_disponible);
  assert.equal(NOTAS_IDEM.no_disponible, "Imagen no disponible");
  assert.ok(figura.textContent.includes(CON_IDEM.imagenes_comparacion[0].imagenes[indice].atribucion));
  assert.ok(figura.textContent.includes(AVISO_IDEM));
  assert.equal(porTag(figuras[indice + 1], "img").length, 1, "las demás siguen");
});

test("H208 CA8: el aviso de la fuente va como texto y uno roto no pinta nada", async () => {
  const props = copia(CON_IDEM);
  const [primera] = props.imagenes_comparacion;
  const indice = primera.imagenes.findIndex((i) => i.franja === "1975");
  primera.imagenes[indice].aviso_fuente = "<b>aviso</b> de prueba";
  const otra = primera.imagenes.findIndex((i) => i.franja === "1991");
  primera.imagenes[otra].aviso_fuente = { no: "es texto" };
  const ficha = await fichaPulsada(PUBLICADO_IDEM, props);
  const figuras = porClase(ficha, "pc-comparacion__imagen");
  const pie = (i) => porTag(porTag(figuras[i], "figcaption")[0], "p");
  assert.equal(pie(indice)[2].textContent, "<b>aviso</b> de prueba", "el marcado queda como texto");
  assert.equal(porTag(figuras[indice], "b").length, 0);
  assert.equal(pie(otra).length, 2, "un aviso que no es texto no se pinta");
});

// --- Historia #185: rediseño del visor ------------------------------------------------------

const ID_A = "0123456789abcdef";
const ID_B = "fedcba9876543210";
const conIds = (col, ...ids) => ({ ...col, features: col.features.map((f, i) => ({ ...f, id: ids[i] })) });

test("H185 CA1: al arrancar sin enlace se ve España con el fondo gris, la cobertura y su resumen", async () => {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargarJsonFixture, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar();
  assert.equal(ctl.estado.actual, null);
  assert.deepEqual(ultima(mapa.r.encuadres), CONFIG.espana);
  assert.equal(ultima(mapa.r.fondos), "mapa");
  // Historia #406: solo la capa global de vías pecuarias, sin municipio elegido.
  assert.deepEqual(mapa.r.anadidas.map((a) => a.id), ["vias_pecuarias"]);
  assert.equal(mapa.r.cobertura.geojson.features.length, INDICE.municipios.length);
  assert.deepEqual(mapa.r.cobertura.opciones.etiqueta, { etiqueta: `Hoy hay datos de ${INDICE.municipios.length} municipios` });
  assert.equal(vista.resumenCobertura, CONFIG.textos.resumenCobertura.replace("{n}", String(INDICE.municipios.length)));
  for (const capa of CONFIG.capas) {
    assert.equal(vista.estados[capa.id], capa.ambito === "global" ? "ok" : "sin_municipio");
  }
  assert.deepEqual(ultima(mapa.r.atribuciones), [...MAPA.atribuciones, CONFIG.cobertura.atribucion, VIAS.atribucion]);
});

test("H185 CA1: si la cobertura no carga, el visor sigue y lo dice sin error de capa", async () => {
  const cargar = (ruta) => (ruta.endsWith("cobertura.geojson") ? Promise.reject(new Error("404")) : cargarJsonFixture(ruta));
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar();
  assert.equal(vista.avisoBase, CONFIG.textos.errorCobertura);
  assert.equal(mapa.r.cobertura, undefined);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...MAPA.atribuciones, VIAS.atribucion]);
  await ctl.elegirMunicipio(A.ine);
  assert.ok(mapa.r.anadidas.some((a) => a.id === "vias_pecuarias"));
});

test("H185 CA2: pulsar un municipio cubierto o la etiqueta del hito lo abre o lo encuadra", async () => {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargarJsonFixture, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar();
  mapa.r.cobertura.opciones.alPulsarEtiqueta();
  const cajas = INDICE.municipios.map((m) => m.bbox);
  assert.deepEqual(ultima(mapa.r.encuadres), [
    Math.min(...cajas.map((b) => b[0])), Math.min(...cajas.map((b) => b[1])),
    Math.max(...cajas.map((b) => b[2])), Math.max(...cajas.map((b) => b[3])),
  ]);
  assert.equal(ctl.estado.actual, null, "la etiqueta no abre ningún municipio");
  await mapa.r.cobertura.opciones.alPulsarMunicipio(B.ine);
  assert.equal(ctl.estado.actual, B.ine);
  assert.deepEqual(ultima(mapa.r.encuadres), B.bbox);
  assert.equal(ultima(mapa.r.resaltados), B.ine);
  assert.equal(vista.seleccionado, B.ine);
});

test("H185 CA2: al entrar en un municipio pasa a ortofoto salvo que la persona haya elegido fondo", async () => {
  const { mapa, ctl } = await iniciado();
  assert.equal(ultima(mapa.r.fondos), "ortofoto");
  ctl.verEspana();
  assert.equal(ultima(mapa.r.fondos), "mapa");
  assert.deepEqual(ultima(mapa.r.encuadres), CONFIG.espana);
  assert.equal(mapa.r.anadidas.filter((a) => a.id === "vias_pecuarias").length, 1);
  assert.equal(ultima(mapa.r.resaltados), null);
  ctl.cambiarFondo("mapa");
  await ctl.elegirMunicipio(B.ine);
  assert.equal(ultima(mapa.r.fondos), "mapa", "la elección de la persona manda");
  assert.equal(ctl.estado.fondo, "mapa");
});

test("H185 CA2: el buscador encuentra sin tildes ni mayúsculas y solo municipios con datos", () => {
  const lista = [{ ine: "28052", nombre: "Chinchón" }, { ine: "28043", nombre: "Colmenar de Oreja" }, { ine: "28013", nombre: "Aranjuez" }];
  assert.equal(normalizar("  ChInChÓn "), "chinchon");
  assert.deepEqual(filtrarMunicipios(lista, "chin").map((m) => m.ine), ["28052"]);
  assert.deepEqual(filtrarMunicipios(lista, "OREJA").map((m) => m.ine), ["28043"]);
  assert.deepEqual(filtrarMunicipios(lista, "c").map((m) => m.ine), ["28052", "28043"], "primero los que empiezan");
  assert.deepEqual(filtrarMunicipios(lista, "").map((m) => m.ine), ["28052", "28043", "28013"]);
  assert.deepEqual(filtrarMunicipios(lista, "Madrid"), []);
});

test("H185 CA2: el buscador es un combobox accesible: flechas, Intro, Escape y aviso sin cobertura", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const elegidos = [];
  vista.conectar({ alElegirMunicipio: (ine) => elegidos.push(ine) });
  const lista = INDICE.municipios.map((m) => ({ ine: m.ine, nombre: m.nombre }));
  vista.mostrarSugerencias(lista);
  const tecla = (key) => vista.teclaBuscador({ key, preventDefault() {} });
  tecla("ArrowDown");
  tecla("ArrowDown");
  assert.equal(doc.elementos.buscar.getAttribute("aria-activedescendant"), `sugerencia-${B.ine}`);
  assert.equal(doc.elementos.sugerencias.children[1].getAttribute("aria-selected"), "true");
  tecla("Enter");
  assert.deepEqual(elegidos, [B.ine]);
  assert.equal(doc.elementos.buscar.value, B.nombre);
  assert.equal(doc.elementos.buscar.getAttribute("aria-expanded"), "false");
  assert.equal(doc.elementos.sugerencias.getAttribute("hidden"), "");
  vista.mostrarSugerencias([], "Aún sin cobertura.");
  assert.equal(doc.elementos.sugerencias.children[0].textContent, "Aún sin cobertura.");
  assert.equal(doc.elementos.sugerencias.children[0].getAttribute("role"), "presentation");
  tecla("Escape");
  assert.equal(doc.elementos.sugerencias.children.length, 0);
});

test("H185 CA3: pulsar un indicio abre su ficha en el panel; cerrarla suelta la selección y el enlace", async () => {
  const enlaces = [];
  const { cargar } = cargadorIndicios(conIds(coleccion(propsIndicio(), propsIndicio({ confianza: "alta" })), ID_A, ID_B));
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA, alCambiarEnlace: (e) => enlaces.push(e) });
  await ctl.iniciar({ municipio: A.ine });
  pulsar(mapa, "discrepancias", 1);
  assert.equal(vista.ficha.tipo, "indicio");
  assert.equal(vista.ficha.nombreCapa, INDICIOS.nombre);
  assert.equal(vista.ficha.ficha.confianza, "confianza alta");
  assert.deepEqual(ultima(enlaces), { municipio: A.ine, tramo: ID_B });
  ctl.cerrarFicha();
  assert.equal(vista.ficha, null);
  assert.equal(mapa.r.deselecciones, 1);
  assert.deepEqual(ultima(enlaces), { municipio: A.ine, tramo: null });
  // Una vía pecuaria abre su ficha corta (sin `vias.json` en la fixture) y, desde #405, el enlace
  // lleva el id de su trozo.
  pulsar(mapa, "vias_pecuarias", 0);
  assert.equal(vista.ficha.tipo, "trazado");
  assert.equal(vista.ficha.atribucion, VIAS.atribucion);
  assert.deepEqual(ultima(enlaces), { municipio: A.ine, tramo: "via-sintetica-1" });
  // Apagar la capa del trazado abierto cierra su ficha.
  ctl.cambiarCapa("vias_pecuarias", false);
  assert.equal(vista.ficha, null);
});

test("H185 CA3: la ficha pone primero el resumen; el aviso completo, las fuentes y el criterio se pliegan", () => {
  const panel = nodoDe(propsIndicio());
  const [tipo, titulo, cuerpo] = panel.children;
  assert.equal(tipo.textContent, "Tramo por comprobar");
  assert.equal(titulo.textContent, "Trazado en una fuente y no en otra");
  const ficha = cuerpo.children[0];
  const etiquetas = ficha.children.map((n) => n.tagName);
  const plegables = ficha.children.filter((n) => n.tagName === "details");
  // #1128 (enmienda del ADR 0051 §7): el aviso completo va en «Por qué lo marcamos».
  assert.deepEqual(plegables.map((d) => d.children[0].textContent), [CONFIG.textos.fichaNiveles.porQue, `${CONFIG.textos.fuentes} (2)`, CONFIG.textos.comoSeCalcula]);
  const aviso = plegables[0].children.find((n) => n.className === "ficha-aviso");
  assert.equal(aviso.textContent, AVISO);
  assert.ok(etiquetas.indexOf("details") > ficha.children.findIndex((n) => n.className === "ficha-texto"));
  // Las URL https son enlaces con texto corto; la URL entera queda en href y title.
  const [enlace] = enlaces(ficha);
  assert.equal(enlace.textContent, CONFIG.textos.abrirConsulta);
  assert.equal(enlace.atributos.href, "https://ejemplo.invalid/a");
  assert.equal(enlace.atributos.title, "https://ejemplo.invalid/a");
  assert.equal(enlace.atributos.rel, "noopener noreferrer");
  // Ficha no disponible: el aviso sigue, sin plegables.
  const rota = nodoDe({}).children[2].children[0];
  assert.ok(rota.textContent.includes(AVISO));
  assert.equal(rota.children.filter((n) => n.tagName === "details").length, 0);
});

test("H185 CA3: los botones de la ficha acercan y copian el enlace; ampliar cambia aria-expanded", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const llamadas = [];
  vista.conectar({ alAcercar: () => llamadas.push("acercar"), alCopiarEnlace: () => llamadas.push("copiar") });
  vista.abrirFicha({ tipo: "indicio", capaId: "discrepancias", id: ID_A, nombreCapa: "Tramo por comprobar", ficha: fichaIndicio(propsIndicio(), CONFIG), comparacion: null });
  const botones = hijos(doc.elementos["ficha-cuerpo"]).filter((h) => h.tagName === "button");
  assert.deepEqual(botones.map((b) => b.textContent), [CONFIG.textos.acercar, CONFIG.textos.copiarEnlace]);
  for (const b of botones) b.disparar("click");
  assert.deepEqual(llamadas, ["acercar", "copiar"]);
  vista.ampliarFicha(true);
  assert.equal(doc.elementos["ficha-ampliar"].getAttribute("aria-expanded"), "true");
  vista.cerrarFicha();
  assert.equal(doc.elementos.ficha.getAttribute("hidden"), "");
  assert.equal(doc.elementos["ficha-cuerpo"].children.length, 0);
});

test("H185 CA4: el enlace se lee y se escribe con municipio y tramo validados", () => {
  assert.deepEqual(leerEnlace("?municipio=28043&tramo=4bb7d47423d242f7"), { municipio: "28043", tramo: "4bb7d47423d242f7", modo: null });
  assert.deepEqual(leerEnlace(""), { municipio: null, tramo: null, modo: null });
  assert.deepEqual(leerEnlace("?municipio=2804"), { municipio: null, tramo: null, modo: null });
  assert.deepEqual(leerEnlace("?tramo=4bb7d47423d242f7"), { municipio: null, tramo: null, modo: null }, "tramo sin municipio no vale");
  assert.deepEqual(leerEnlace("?municipio=28043&tramo=<script>"), { municipio: "28043", tramo: null, modo: null });
  assert.equal(escribirEnlace({ municipio: "28043", tramo: "4bb7d47423d242f7" }), "?municipio=28043&tramo=4bb7d47423d242f7");
  assert.equal(escribirEnlace({ municipio: "28043", tramo: null }), "?municipio=28043");
  assert.equal(escribirEnlace({ municipio: null, tramo: "4bb7d47423d242f7" }), "");
  assert.equal(escribirEnlace(), "");
});

test("H185 CA4: un enlace con tramo abre el municipio, enciende su capa, lo selecciona y abre la ficha", async () => {
  const { cargar } = cargadorIndicios(conIds(coleccion(propsIndicio(), propsIndicio({ confianza: "alta" })), ID_A, ID_B));
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar({ municipio: A.ine, tramo: ID_B });
  assert.equal(ctl.estado.actual, A.ine);
  assert.equal(ctl.estado.capas.discrepancias.visible, true, "la capa nace apagada pero el enlace la enciende");
  assert.equal(vista.marcadas.discrepancias, true);
  // Historia #407: el id del mapa lleva el municipio; la ficha, el id del fichero y el `ine`.
  assert.deepEqual(ultima(mapa.r.selecciones), ["discrepancias", `${A.ine}:${ID_B}`]);
  assert.deepEqual(ultima(mapa.r.encuadresRasgo), ["discrepancias", `${A.ine}:${ID_B}`]);
  assert.equal(vista.ficha.id, ID_B);
  assert.equal(vista.ficha.municipio, A.ine);
  assert.equal(vista.ficha.ficha.confianza, "confianza alta");
});

test("H185 CA4: un tramo que ya no está abre el municipio y lo dice; un municipio desconocido abre España", async () => {
  const { cargar } = cargadorIndicios(conIds(coleccion(propsIndicio()), ID_A));
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar({ municipio: A.ine, tramo: ID_B });
  assert.equal(ctl.estado.actual, A.ine);
  assert.equal(vista.ficha, null);
  assert.equal(vista.mensaje, CONFIG.textos.tramoNoPublicado);
  assert.equal(ctl.estado.capas.discrepancias.visible, false, "no se enciende nada");
  const otro = crearControlador({ mapa: crearMapaDoble(), cargarJson: cargarJsonFixture, vista: crearVistaDoble(), config: CONFIG_HEREDADA });
  await otro.iniciar({ municipio: "99999" });
  assert.equal(otro.estado.actual, null);
});

test("H185: mapa.js dibuja el velo con un hueco por municipio, sus bordes y la etiqueta solo a escala pequeña", async () => {
  const { mapa, reg, m } = mapaReal();
  const cobertura = await leer("cobertura.geojson");
  const pulsados = [];
  mapa.ponerCobertura(cobertura, { etiqueta: { textContent: "Hoy hay datos" }, zoomEtiqueta: 9, alPulsarMunicipio: (ine) => pulsados.push(ine), alPulsarEtiqueta: () => pulsados.push("hito") });
  const [velo, halo, bordes] = reg.geojsons;
  assert.equal(velo.opciones.pane, "pc-cobertura-velo");
  assert.equal(velo.opciones.interactive, false);
  assert.equal(velo.datos.geometry.coordinates.length, 1 + cobertura.features.length, "mundo + un hueco por municipio");
  assert.equal(reg.panes["pc-cobertura-velo"].style.zIndex, "350");
  assert.ok(Number(reg.panes["pc-cobertura"].style.zIndex) < 400, "por debajo de las capas de trazados");
  assert.equal(halo.opciones.interactive, false);
  bordes.subcapas[1].disparar("click");
  assert.deepEqual(pulsados, [B.ine]);
  const [etiqueta] = reg.marcadores;
  assert.ok(m.hasLayer(etiqueta), "zoom 6 < 9: se ve la etiqueta");
  m.zoom = 12;
  m.eventos.zoomend();
  assert.ok(!m.hasLayer(etiqueta), "acercado: los contornos bastan");
  etiqueta.eventos.click({});
  assert.deepEqual(pulsados, [B.ine, "hito"]);
});

test("H185: ponerCobertura dos veces no duplica el velo, los bordes ni la etiqueta", async () => {
  const { mapa, reg, m } = mapaReal();
  const cobertura = await leer("cobertura.geojson");
  mapa.ponerCobertura(cobertura, { etiqueta: { textContent: "Hoy hay datos" } });
  const [geojsons, marcadores] = [reg.geojsons.length, reg.marcadores.length];
  const primeras = [...reg.geojsons, ...reg.marcadores];
  mapa.ponerCobertura(cobertura, { etiqueta: { textContent: "Hoy hay datos" } });
  for (const capa of primeras) assert.ok(!m.hasLayer(capa), "las capas anteriores se quitan");
  const nuevas = [...reg.geojsons.slice(geojsons), ...reg.marcadores.slice(marcadores)];
  assert.equal(nuevas.filter((capa) => m.hasLayer(capa)).length, 4, "velo, halo, bordes y etiqueta, una vez");
});

test("H185: mapa.js cambia de fondo sin duplicar teselas y selecciona un trazado por id", () => {
  const { mapa, reg, m } = mapaReal();
  const [gris, orto, rotulos] = reg.tiles;
  assert.equal(rotulos.datos, ORTO.rotulos);
  assert.ok(rotulos.opciones.className.includes("pc-fondo--rotulos"));
  assert.ok(rotulos.opciones.zIndex > orto.opciones.zIndex, "los rótulos, encima de la ortofoto");
  mapa.ponerFondo("ortofoto");
  assert.ok(m.hasLayer(orto) && m.hasLayer(rotulos) && !m.hasLayer(gris));
  mapa.ponerFondo("ortofoto");
  mapa.ponerFondo("mapa");
  assert.ok(m.hasLayer(gris) && !m.hasLayer(orto) && !m.hasLayer(rotulos));
  assert.throws(() => mapa.ponerFondo("satelite"), /Fondo desconocido/);
  const [t] = dibujar(mapa, reg, "discrepancias", coleccionDe({ ...feat(lineaDe(SEGMENTO)), id: ID_A }), { claveDe: () => "indicioAlta", orden: 40 });
  assert.equal(mapa.seleccionar("discrepancias", ID_B), false);
  assert.equal(mapa.seleccionar("discrepancias", ID_A), true);
  assert.equal(t.halo.ultimoEstilo.color, BASE.seleccionHalo.claro);
  mapa.encuadrarRasgo("discrepancias", ID_A);
  assert.deepEqual(ultima(m.encuadres), { rasgo: ID_A });
  mapa.deseleccionar();
  assert.deepEqual(t.linea.ultimoEstilo, estiloTrazado("indicioAlta", "normal", "claro", false).linea);
});

test("H185 CA5: ningún texto nuevo del visor lleva palabras vetadas ni referencias catastrales", () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  const textos = Object.values(CONFIG.textos).filter((t) => typeof t === "string");
  // Historia #825: la capa informativa no tiene `nombre` (la ficha usa su título) y lleva `nota`.
  textos.push(...CONFIG.capas.map((c) => c.nombre ?? c.titulo), ...CONFIG.capas.filter((c) => c.nota).map((c) => c.nota), ...CONFIG.fondos.map((f) => f.titulo));
  for (const t of textos) {
    for (const v of vetadas) assert.ok(!normalizar(t).includes(normalizar(v)), `${v} en «${t}»`);
    assert.doesNotMatch(t, REFCAT);
  }
});

test("H185 CA5: en móvil las hojas repiten en su pie las mismas atribuciones que el mapa", async () => {
  const { mapa, vista, ctl } = await iniciado();
  assert.deepEqual(ultima(vista.atribuciones), ultima(mapa.r.atribuciones));
  ctl.cambiarCapa("vias_pecuarias", false);
  assert.deepEqual(ultima(vista.atribuciones), ultima(mapa.r.atribuciones));
  assert.ok(ultima(vista.atribuciones).includes("IGNBaseOrto CC BY 4.0 scne.es"), "los rótulos sobre la ortofoto");
  const doc = documentoFalso();
  // Historia #1126 (CA9): una línea con las entidades y «Fuentes»; el texto literal, plegado debajo.
  crearVista(doc, CONFIG.textos).ponerAtribuciones(["A <b>", "B"], ["T1", "T2"]);
  for (const id of ["panel-atribucion", "ficha-atribucion"]) {
    const [linea, literal] = doc.elementos[id].children;
    assert.equal(literal.textContent, "A <b> · B", "texto plano");
    assert.equal(linea.children[0].textContent, "T1 · T2");
  }
});

test("H185: ponerCobertura es idempotente: llamarla dos veces no duplica el velo ni la etiqueta", async () => {
  const { mapa, reg, m } = mapaReal();
  const cobertura = await leer("cobertura.geojson");
  mapa.ponerCobertura(cobertura, { etiqueta: { textContent: "Hoy hay datos" } });
  m.off = () => m;
  mapa.ponerCobertura(cobertura, { etiqueta: { textContent: "Hoy hay datos" } });
  const velos = reg.geojsons.filter((g) => g.opciones.pane === "pc-cobertura-velo");
  assert.equal(velos.length, 2);
  assert.ok(!m.hasLayer(velos[0]) && m.hasLayer(velos[1]));
  assert.equal(reg.marcadores.filter((e) => m.hasLayer(e)).length, 1);
});

// --- Historia #223: kit de campo, enlaces de descarga ---------------------------------------

const KIT_A = A.ine;
const kitIndice = (municipios) => ({ aviso: "x", municipios });
const kitEntrada = (ine, extra = {}) => ({
  ine,
  capas: ["vias_pecuarias", "discrepancias"],
  capas_no_publicadas: ["camino_actual"],
  ficheros: {
    gpx: { ruta: `${ine}/tramos.gpx`, bytes: 12600 },
    kml: { ruta: `${ine}/tramos.kml`, bytes: 800 },
  },
  ...extra,
});
const conKit = (kit) => async (ruta) => {
  if (ruta === CONFIG.kit.indice) {
    if (kit instanceof Error) throw kit;
    return kit;
  }
  return cargarJsonFixture(ruta);
};
// Historia #602: el kit solo se pide con `kit.publicado`; estos tests lo prueban encendido.
const CONFIG_KIT = Object.freeze({ ...CONFIG, kit: Object.freeze({ ...CONFIG.kit, publicado: true }) });
const iniciadoKit = (cargarJson) => iniciado(cargarJson, CONFIG_KIT);
const texto223 = (nodo) => nodo.textContent;
const enlaces223 = (nodo) => {
  const salida = [];
  const recoger = (n) => {
    if (n.tagName === "a") salida.push(n);
    for (const h of n.children ?? []) recoger(h);
  };
  recoger(nodo);
  return salida;
};

test("H223 CA1: el municipio con kit muestra un enlace por fichero con download, ruta y tamaño legible", async () => {
  const { vista } = await iniciadoKit(conKit(kitIndice([kitEntrada(KIT_A)])));
  const kit = vista.kit;
  assert.ok(kit, "hay sección");
  assert.equal(kit.municipio, A.nombre);
  assert.deepEqual(kit.enlaces.map((e) => e.rotulo), ["Descargar GPX (12,3 KB)", "Descargar KML (800 bytes)"]);
  assert.deepEqual(kit.enlaces.map((e) => e.href), [`datos/kit/${KIT_A}/tramos.gpx`, `datos/kit/${KIT_A}/tramos.kml`]);
  // La vista real los pinta como <a href download>.
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerKit(kit);
  const links = enlaces223(doc.elementos["kit-cuerpo"]);
  assert.equal(links.length, 2);
  for (const [i, a] of links.entries()) {
    assert.equal(a.getAttribute("href"), kit.enlaces[i].href);
    assert.ok(a.getAttribute("download"), "atributo download");
    assert.equal(a.textContent, kit.enlaces[i].rotulo);
  }
  assert.equal(doc.elementos["kit-campo"].getAttribute("hidden"), null);
});

test("H223 CA2: un municipio sin entrada en el índice del kit no muestra sección ni error", async () => {
  const { vista, ctl } = await iniciadoKit(conKit(kitIndice([kitEntrada(B.ine)])));
  assert.equal(vista.kit, null);
  assert.equal(vista.mensaje, "");
  assert.equal(vista.mensajes.length, 0);
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerKit(null);
  assert.equal(doc.elementos["kit-campo"].getAttribute("hidden"), "");
  assert.equal(enlaces223(doc.elementos["kit-cuerpo"]).length, 0);
  await ctl.elegirMunicipio(B.ine);
  assert.ok(vista.kit);
});

test("H223 CA3: sin índice del kit (404), con JSON roto o inválido el visor funciona igual, sin enlaces ni error visible", async () => {
  for (const kit of [new Error("HTTP 404 en datos/kit/indice.json"), new SyntaxError("JSON"), { municipios: "no" }, null, []]) {
    const { vista, mapa, ctl } = await iniciadoKit(conKit(kit));
    assert.equal(vista.kit, null);
    assert.equal(vista.mensajes.length, 0, "ningún error al usuario");
    assert.equal(vista.avisoBase, "");
    assert.ok(ctl.estado.municipios.length > 0);
    assert.ok(mapa.r.anadidas.length > 0, "las capas se dibujan igual");
  }
});

test("H223 CA4: rutas no seguras, claves fuera de la lista blanca e ine repetido se descartan", () => {
  const malas = ["/abs/tramos.gpx", "../tramos.gpx", "a/../b.gpx", "https://x.es/t.gpx", "a\\b.gpx", "", 3, null];
  const ficheros = {
    gpx: { ruta: `${KIT_A}/tramos.gpx`, bytes: 10 },
    kml: { ruta: "/abs", bytes: 10 },
    zip: { ruta: `${KIT_A}/tramos.zip`, bytes: 10 },
    __proto__x: { ruta: `${KIT_A}/x`, bytes: 10 },
    qfield: { ruta: `${KIT_A}/q.zip`, bytes: -1 },
  };
  const kit = validarIndiceKit(kitIndice([
    kitEntrada(KIT_A, { ficheros }),
    kitEntrada(KIT_A, { ficheros: { gpx: { ruta: "otra/tramos.gpx", bytes: 1 } } }), // ine repetido
    kitEntrada("1234"), // ine no válido
    kitEntrada(B.ine, { ficheros: Object.fromEntries(malas.map((r, i) => [i === 0 ? "gpx" : `x${i}`, { ruta: r, bytes: 1 }])) }),
  ]), CONFIG);
  assert.deepEqual([...kit.keys()], [KIT_A]);
  assert.deepEqual(kit.get(KIT_A).ficheros, [{ clave: "gpx", ruta: `${KIT_A}/tramos.gpx`, bytes: 10 }]);
  for (const ruta of malas) {
    const k = validarIndiceKit(kitIndice([kitEntrada(KIT_A, { ficheros: { gpx: { ruta, bytes: 1 } } })]), CONFIG);
    assert.equal(k.size, 0, String(ruta));
  }
  assert.throws(() => validarIndiceKit({}, CONFIG));
});

test("H223 CA5: la clave qfield da un tercer enlace; sin ella no aparece", async () => {
  const con = kitEntrada(KIT_A);
  con.ficheros.qfield = { ruta: `${KIT_A}/proyecto.zip`, bytes: 5000 };
  const { vista } = await iniciadoKit(conKit(kitIndice([con])));
  assert.deepEqual(vista.kit.enlaces.map((e) => e.clave), ["gpx", "kml", "qfield"]);
  assert.equal(vista.kit.enlaces[2].rotulo, "Descargar proyecto de campo (QField)");
  const { vista: sin } = await iniciadoKit(conKit(kitIndice([kitEntrada(KIT_A)])));
  assert.ok(!sin.kit.enlaces.some((e) => e.clave === "qfield"));
});

test("H223 CA6: el aviso de uso aprobado, el de indicio, las capas incluidas y las «sin publicar»", async () => {
  const aprobado =
    "**Kit de campo de {municipio}.** Descarga los tramos publicados para llevarlos al campo. Lo que recojas se queda en tu dispositivo: este kit no envía nada a ningún sitio. Si haces fotos o notas, no fotografíes ni nombres a nadie, y evita matrículas y rostros: pueden identificar a personas. Los tramos están por comprobar: no son un dictamen.";
  assert.equal(`**${CONFIG.textos.kitAvisoTitulo}** ${CONFIG.textos.kitAvisoCuerpo}`, aprobado);
  const { vista } = await iniciadoKit(conKit(kitIndice([kitEntrada(KIT_A)])));
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerKit(vista.kit);
  const t = texto223(doc.elementos["kit-cuerpo"]);
  assert.ok(t.includes(aprobado.replace("**Kit de campo de {municipio}.**", `Kit de campo de ${A.nombre}.`)));
  assert.ok(t.includes(CONFIG.textos.avisoIndicio));
  assert.ok(t.includes("Incluye: Vías pecuarias, Tramos por comprobar."));
  assert.ok(t.includes("Sin publicar: Camino actual."));
  assert.ok(!/falta|error|no se pudo|todavía/i.test(t.replace(aprobado.replace("**Kit de campo de {municipio}.**", `Kit de campo de ${A.nombre}.`), "")));
});

test("H223 CA7: cambiar de municipio refleja solo el actual y al volver a España desaparece", async () => {
  const { vista, ctl } = await iniciadoKit(conKit(kitIndice([kitEntrada(KIT_A), kitEntrada(B.ine)])));
  assert.equal(vista.kit.municipio, A.nombre);
  assert.ok(vista.kit.enlaces[0].href.includes(KIT_A));
  await ctl.elegirMunicipio(B.ine);
  assert.equal(vista.kit.municipio, B.nombre);
  assert.ok(vista.kit.enlaces.every((e) => e.href.includes(B.ine) && !e.href.includes(KIT_A)));
  await ctl.elegirMunicipio(C.ine); // sin kit
  assert.equal(vista.kit, null);
  await ctl.elegirMunicipio(A.ine);
  assert.ok(vista.kit);
  ctl.verEspana();
  assert.equal(vista.kit, null);
});

test("H223: el índice del kit se pide una sola vez, en el arranque, a la ruta de config", async () => {
  const pedidas = [];
  const base = conKit(kitIndice([kitEntrada(KIT_A)]));
  await iniciadoKit(async (ruta) => {
    pedidas.push(ruta);
    return base(ruta);
  });
  assert.equal(pedidas.filter((r) => r === "datos/kit/indice.json").length, 1);
});

test("unidad: tamanoLegible", () => {
  assert.equal(tamanoLegible(0), "0 bytes");
  assert.equal(tamanoLegible(1023), "1023 bytes");
  assert.equal(tamanoLegible(1024), "1,0 KB");
  assert.equal(tamanoLegible(1024 * 1024 * 1.5), "1,5 MB");
});

test("H223 CA8: la sección no usa innerHTML y los textos nuevos no llevan palabras vetadas ni referencias catastrales", async () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  const { vista } = await iniciadoKit(conKit(kitIndice([kitEntrada(KIT_A)])));
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerKit(vista.kit); // innerHTML lanzaría
  const t = texto223(doc.elementos["kit-cuerpo"]) + JSON.stringify(CONFIG.kit);
  assert.ok(!REFCAT.test(t));
  for (const palabra of vetadas) {
    // El aviso de uso aprobado por el fundador queda fuera: es el texto literal.
    const sin = t.replace(CONFIG.textos.kitAvisoCuerpo, "").replace(CONFIG.textos.avisoIndicio, "");
    assert.ok(!sin.toLowerCase().includes(palabra), palabra);
  }
});

// --- Historia #248: tabla de convergencia en la ficha (nombres «H248 CA<n>:») ---------------
// Fixture SINTÉTICA (forma de #246/#315, textos inventados); además se usa el fichero
// publicado sintético de #208, que ya lleva `convergencia`.

const CONV = {
  titulo: "Qué fuentes muestran este trazado (sintético)",
  filas: [
    {
      fuente: "fuente_a", rotulo: "Fuente sintética A", tipo_evidencia: "trazado", valor: "aparece",
      texto: "Aparece", anio: "2024", fecha_consulta: "2026-11-26", enlaces: [],
      atribucion: ["Atribución sintética A", "Segunda atribución A"],
    },
    {
      fuente: "fuente_b", rotulo: "Fuente sintética B", tipo_evidencia: "trazado", valor: "sin_cobertura",
      texto: "Sin cobertura", anio: null, fecha_consulta: null, enlaces: [], atribucion: [],
    },
    {
      fuente: "orto", rotulo: "Ortofoto sintética", tipo_evidencia: "ortofoto", valor: "imagen_disponible",
      texto: "Imagen disponible", anio: "1956–1957", fecha_consulta: "2026-11-27",
      enlaces: ["https://ejemplo.invalid/uno", "javascript:alert(1)", "http://ejemplo.invalid/dos"],
      atribucion: ["Obra derivada de sintética"],
    },
  ],
  imagenes: null,
  aviso: "Aviso sintético de la tabla.",
  metodo: "método interno sintético",
  criterio: "criterio interno sintético",
  id_interno: "no debe salir",
};

const PUBLICADO_CONV = JSON.parse(await readFile(process.env.VISOR_CANDIDATOS_IDEM, "utf8"));

function fichaConConv(convergencia, extra = {}) {
  const props = { ...propsIndicio(), ...extra };
  if (convergencia !== undefined) props.convergencia = convergencia;
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.abrirFicha({
    tipo: "indicio", capaId: "discrepancias", id: null, nombreCapa: "Tramo por comprobar",
    ficha: fichaIndicio(props, CONFIG), comparacion: null,
    convergencia: controladorMod.fichaConvergencia(props),
  });
  return doc.elementos["ficha-cuerpo"];
}

test("H248 CA1: título, una fila por entrada en el orden del fichero y el aviso bajo la tabla", () => {
  const cuerpo = fichaConConv(copia(CONV));
  const [tabla] = porTag(cuerpo, "table");
  assert.equal(porTag(tabla, "caption")[0].textContent, CONV.titulo);
  const filas = porTag(tabla, "tr");
  assert.deepEqual(filas.map((f) => porTag(f, "th")[0].textContent), CONV.filas.map((f) => f.rotulo));
  assert.ok(filas[0].textContent.includes("Aparece") && filas[0].textContent.includes("2024"));
  assert.ok(filas[1].textContent.includes("Sin cobertura"));
  const t = cuerpo.textContent;
  assert.ok(t.indexOf("Fuente sintética A") < t.indexOf("Fuente sintética B"));
  assert.ok(t.indexOf("Fuente sintética B") < t.indexOf(CONV.aviso));
  const bloque = porClase(cuerpo, "pc-convergencia")[0];
  assert.equal(bloque.children.at(-1).textContent, CONV.aviso, "el aviso va el último, bajo la tabla");
  // La tabla va tras el aviso de la ficha, antes de las fuentes, en «Por qué lo marcamos» (#1128).
  assert.ok(t.indexOf(AVISO) < t.indexOf(CONV.titulo));
  assert.ok(t.indexOf(CONV.titulo) < t.indexOf("Fuentes ("));
  const [porQue] = porClase(cuerpo, "pc-detalle pc-porque");
  assert.ok(porQue.children.includes(bloque));
});

test("H248 CA1: la fixture publicada con `convergencia` se ve entera, fila a fila", () => {
  const props = copia(PUBLICADO_CONV.features[0].properties);
  const cuerpo = fichaConConv(props.convergencia, props);
  const filas = porTag(porTag(cuerpo, "table")[0], "tr");
  assert.equal(filas.length, props.convergencia.filas.length);
  assert.deepEqual(filas.map((f) => porTag(f, "th")[0].textContent), props.convergencia.filas.map((f) => f.rotulo));
  assert.ok(cuerpo.textContent.includes(props.convergencia.aviso));
});

test("H248 CA2: los enlaces seguros son externos con noopener noreferrer y los demás se omiten", () => {
  const cuerpo = fichaConConv(copia(CONV));
  const [fila] = porTag(cuerpo, "tr").filter((f) => f.textContent.includes("Ortofoto sintética"));
  const a = enlaces(fila);
  assert.equal(a.length, 1);
  assert.equal(a[0].atributos.href, "https://ejemplo.invalid/uno");
  assert.equal(a[0].atributos.rel, "noopener noreferrer");
  assert.equal(a[0].atributos.target, "_blank");
  assert.ok(fila.textContent.includes("Imagen disponible"), "la fila sigue entera");
});

test("H248 CA3: «Imagen no disponible» se muestra tal cual y no falla", () => {
  const conv = copia(CONV);
  conv.filas = conv.filas.slice(0, 2);
  conv.imagenes = "Imagen no disponible";
  const cuerpo = fichaConConv(conv);
  const notas = porClase(cuerpo, "ficha-nota").filter((n) => n.textContent === "Imagen no disponible");
  assert.equal(notas.length, 1);
  assert.equal(porTag(cuerpo, "table").length, 1);
});

test("H248 CA4: sin `convergencia` o con forma inesperada no hay bloque y el resto queda igual", () => {
  const sin = fichaConConv(undefined).textContent;
  const rotos = [
    null, "x", 5, [], {}, { titulo: "t", aviso: "a", filas: "no" }, { titulo: "t", aviso: "a", filas: [] },
    { titulo: "t", aviso: "a", filas: [null, 3, {}, { rotulo: "x" }] }, { titulo: "t", filas: [CONV.filas[0]] },
    { filas: [CONV.filas[0]], aviso: "a" },
  ];
  for (const roto of rotos) {
    const cuerpo = fichaConConv(roto);
    assert.equal(porTag(cuerpo, "table").length, 0, JSON.stringify(roto));
    assert.equal(cuerpo.textContent, sin);
  }
  assert.equal(controladorMod.fichaConvergencia(undefined), null);
  assert.equal(controladorMod.fichaConvergencia(null), null);
});

test("H248 CA4: una fila inválida se descarta y las demás se ven", () => {
  const conv = copia(CONV);
  conv.filas.splice(1, 0, null, { rotulo: "" });
  assert.equal(porTag(fichaConConv(conv), "tr").length, 3);
});

test("H248 CA5: cada atribución y la fecha de consulta tal cual; nada de HTML ni valores recalculados", () => {
  const conv = copia(CONV);
  conv.filas[0].atribucion = ["<b>Atribución</b> & «tal cual»", "Segunda atribución A"];
  conv.filas[0].texto = "Texto <i>raro</i>";
  const cuerpo = fichaConConv(conv); // innerHTML lanzaría
  const filas = porTag(cuerpo, "tr");
  assert.ok(filas[0].textContent.includes("<b>Atribución</b> & «tal cual»"));
  assert.ok(filas[0].textContent.includes("Segunda atribución A"));
  assert.ok(filas[0].textContent.includes("Consultada el 2026-11-26"));
  assert.ok(filas[0].textContent.includes("Texto <i>raro</i>"));
  assert.ok(!filas[1].textContent.includes("Consultada"));
  // El orden es el del fichero, aunque no tenga sentido.
  const orden = copia(CONV);
  orden.filas.reverse();
  assert.deepEqual(porTag(fichaConConv(orden), "th").map((h) => h.textContent), orden.filas.map((x) => x.rotulo));
});

test("H248 CA6: solo se copian las claves de la lista blanca", () => {
  const conv = copia(CONV);
  conv.filas[0].referencia = "0000000VK0000N0001AA";
  conv.filas[0].fuente = "clave_interna_fuente";
  const modelo = controladorMod.fichaConvergencia({ convergencia: conv });
  assert.deepEqual(Object.keys(modelo).sort(), ["aviso", "filas", "imagenes", "titulo"]);
  for (const f of modelo.filas) {
    assert.deepEqual(Object.keys(f).sort(), ["anio", "atribucion", "enlaces", "fechaConsulta", "rotulo", "texto"]);
  }
  const t = fichaConConv(conv).textContent;
  for (const prohibido of ["no debe salir", "método interno", "criterio interno", "clave_interna_fuente", "0000000VK0000N0001AA"]) {
    assert.ok(!t.includes(prohibido), prohibido);
  }
  const props = copia(PUBLICADO_CONV.features[0].properties);
  assert.ok(!REFCAT.test(fichaConConv(props.convergencia, props).textContent));
});

test("H248 CA7: tabla semántica con caption y th scope=row, sin anchura fija ni desborde", async () => {
  const cuerpo = fichaConConv(copia(CONV));
  const ths = porTag(porTag(cuerpo, "table")[0], "th");
  assert.equal(ths.length, 3);
  for (const th of ths) assert.equal(th.atributos.scope, "row");
  assert.equal(porTag(cuerpo, "caption").length, 1);
});

test("H248: el controlador añade `convergencia` al modelo de la ficha al pulsar un tramo", async () => {
  const props = copia(PUBLICADO_CONV.features[0].properties);
  assert.equal(porTag(await fichaPulsada(copia(PUBLICADO_CONV), props), "table").length, 1);
  delete props.convergencia;
  assert.equal(porTag(await fichaPulsada(copia(PUBLICADO_CONV), props), "table").length, 0);
});

// --- Historia #254: intervalo de desaparición en la ficha (nombres «H254 CA<n>:») -------------
// Fixture sintética derivada de la de #178 (tests/fixtures/site/candidatos_desaparicion_28043):
// el tramo 0 lleva el bloque `desaparicion` de #253 y el 1 no lo lleva.

const PUBLICADO_DES = JSON.parse(await readFile(process.env.VISOR_CANDIDATOS_DESAPARICION, "utf8"));
const CON_DES = PUBLICADO_DES.features[0].properties;
const DESAP = CON_DES.desaparicion;
const sinBloque = (props) => {
  const c = copia(props);
  delete c.desaparicion;
  return c;
};
const seccionDes = (ficha) => hijos(ficha).find((n) => n.className === "pc-desaparicion");

test("H254 CA1: con bloque, la ficha muestra el texto, periodo y atribución por extremo, enlaces por URL y el aviso", async () => {
  const ficha = await fichaPulsada(PUBLICADO_DES, copia(CON_DES));
  const sec = seccionDes(ficha);
  assert.ok(sec, "hay sección de desaparición");
  assert.equal(porClase(sec, "ficha-texto")[0].textContent, DESAP.texto);
  const extremos = hijos(sec).filter((n) => n.className === "pc-desaparicion__extremo");
  assert.equal(extremos.length, 2);
  for (const [extremo, datos] of [[extremos[0], DESAP.visible], [extremos[1], DESAP.no_visible]]) {
    assert.equal(porClase(extremo, "pc-desaparicion__periodo")[0].textContent, datos.periodo);
    assert.ok(extremo.textContent.includes(datos.atribucion));
    const links = enlaces(extremo);
    assert.deepEqual(links.map((a) => a.atributos.href), datos.urls);
    for (const a of links) {
      assert.equal(a.textContent, datos.periodo, "el enlace se llama como su periodo");
      assert.equal(a.atributos.rel, "noopener noreferrer");
      assert.equal(a.atributos.target, "_blank");
    }
  }
  assert.ok(ficha.textContent.includes(AVISO), "el aviso de #169 sigue visible");
});

test("H254 CA1: el bloque no quita ni cambia las imágenes de comparación", async () => {
  const con = await fichaPulsada(PUBLICADO_DES, copia(CON_DES));
  const sin = await fichaPulsada(PUBLICADO_DES, sinBloque(CON_DES));
  assert.ok(porTag(con, "img").length > 0, "la fixture trae imágenes");
  assert.equal(porTag(con, "img").length, porTag(sin, "img").length);
  const comparacion = (f) => hijos(f).filter((n) => String(n.className).split(" ").includes("pc-comparacion"));
  assert.equal(comparacion(con).length, 1);
  assert.equal(comparacion(con).length, comparacion(sin).length);
  assert.equal(
    porTag(con, "figure").map((f) => f.textContent).join("|"),
    porTag(sin, "figure").map((f) => f.textContent).join("|"),
  );
  // El bloque va antes de las imágenes en la ficha.
  const t = con.textContent;
  assert.ok(t.indexOf(DESAP.texto) < t.indexOf("Imágenes de comparación"));
});

test("H254 CA2: sin bloque o con bloque mal formado, la ficha es idéntica a la de antes", async () => {
  const antes = (await fichaPulsada(PUBLICADO_DES, sinBloque(CON_DES))).textContent;
  const malformados = [
    null, "x", 5, [], {},
    { ...copia(DESAP), texto: "" },
    { ...copia(DESAP), texto: "   " },
    { ...copia(DESAP), desde_ano: "1997" },
    { ...copia(DESAP), hasta_ano: 2023.5 },
    { ...copia(DESAP), desde_ano: 2030 },
    { ...copia(DESAP), visible: { ...DESAP.visible, periodo: "" } },
    { ...copia(DESAP), no_visible: { ...DESAP.no_visible, atribucion: "" } },
    { ...copia(DESAP), visible: { ...DESAP.visible, urls: ["http://ejemplo.invalid/x"] } },
    { ...copia(DESAP), no_visible: { ...DESAP.no_visible, urls: [] } },
    { ...copia(DESAP), visible: null },
  ];
  for (const roto of malformados) {
    const props = { ...sinBloque(CON_DES), desaparicion: copia(roto) };
    const ficha = await fichaPulsada(PUBLICADO_DES, props);
    assert.equal(ficha.textContent, antes, JSON.stringify(roto));
    assert.equal(seccionDes(ficha), undefined, JSON.stringify(roto));
  }
  const sinNada = await fichaPulsada(PUBLICADO_DES, copia(PUBLICADO_DES.features[1].properties));
  assert.equal(seccionDes(sinNada), undefined);
  assert.equal(controladorMod.fichaDesaparicion(sinBloque(CON_DES)), null);
  assert.equal(controladorMod.fichaDesaparicion(null), null);
});

test("H254 CA2: una URL http se omite y un extremo sin ninguna URL https invalida el bloque", () => {
  const mixto = controladorMod.fichaDesaparicion({
    desaparicion: { ...copia(DESAP), visible: { ...DESAP.visible, urls: ["http://x.invalid/a", DESAP.visible.urls[0]] } },
  });
  assert.deepEqual(mixto.visible.urls, DESAP.visible.urls);
  assert.equal(
    controladorMod.fichaDesaparicion({
      desaparicion: { ...copia(DESAP), visible: { ...DESAP.visible, urls: ["javascript:alert(1)"] } },
    }),
    null,
  );
});

test("H254 CA3: el texto de la sección sale solo del fichero y ninguna imagen se carga desde ella", async () => {
  const ficha = await fichaPulsada(PUBLICADO_DES, copia(CON_DES));
  const sec = seccionDes(ficha);
  const permitidos = new Set([
    DESAP.texto,
    DESAP.visible.periodo,
    DESAP.visible.atribucion,
    DESAP.no_visible.periodo,
    DESAP.no_visible.atribucion,
  ]);
  const textos = hijos(sec).filter((n) => n.tagName === "p" || n.tagName === "a");
  assert.ok(textos.length >= 6);
  for (const n of textos) assert.ok(permitidos.has(n.textContent), n.textContent);
  assert.equal(porTag(sec, "img").length, 0);
  assert.equal(porTag(sec, "button").length, 0);
});

test("H254: el controlador añade `desaparicion` al modelo de la ficha solo si el bloque es válido", async () => {
  const con = await fichaPulsada(PUBLICADO_DES, copia(CON_DES));
  assert.ok(seccionDes(con));
  const roto = { ...copia(CON_DES), desaparicion: { ...copia(DESAP), texto: "" } };
  assert.equal(seccionDes(await fichaPulsada(PUBLICADO_DES, roto)), undefined);
});

// --- Historia #226: montes de utilidad pública (capa de contexto) -----------------------------
// Nombres «H226 CA<n>:». Fixture sintética en tests/fixtures/visor/montes.

const MONTES = CONFIG.capas.find((c) => c.id === "montes_utilidad_publica");
const RUTA_MONTES = "montes_utilidad_publica/99001.geojson";
const MONTES_JSON = JSON.parse(await readFile(join(FIXTURES, "..", "montes", "99001.geojson"), "utf8"));

function cargadorMontes({ enIndice = true } = {}) {
  const llamadas = [];
  const cargar = async (ruta) => {
    llamadas.push(ruta);
    if (ruta.endsWith("indice.json")) {
      return {
        municipios: INDICE.municipios.map((m, i) =>
          i === 0 && enIndice ? { ...m, capas: { ...m.capas, montes_utilidad_publica: RUTA_MONTES } } : m,
        ),
      };
    }
    if (ruta.endsWith(RUTA_MONTES)) return JSON.parse(JSON.stringify(MONTES_JSON));
    return cargarJsonFixture(ruta);
  };
  return { cargar, llamadas };
}

async function iniciarMontes(opciones) {
  const { cargar, llamadas } = cargadorMontes(opciones);
  const disponibilidad = [];
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  vista.ponerCapaDisponible = (id, ok) => disponibilidad.push([id, ok]);
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar();
  return { mapa, vista, ctl, llamadas, disponibilidad };
}

test("H226 CA1: la capa se ofrece apagada y solo carga el fichero del municipio visible", async () => {
  assert.equal(MONTES.visibleInicial, false);
  assert.equal(MONTES.titulo, "Montes de utilidad pública (catálogo)");
  assert.equal(MONTES.tipo, "poligono");
  const { mapa, vista, ctl, llamadas, disponibilidad } = await iniciarMontes();
  // #355: la capa de servidumbre también usa `ocultarSiAusente`; aquí solo importa la de montes.
  assert.deepEqual(disponibilidad.filter(([id]) => id === "montes_utilidad_publica"), [["montes_utilidad_publica", true]]);
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  assert.deepEqual(llamadas.filter((r) => r.includes("montes_utilidad_publica")), [CONFIG.datos + RUTA_MONTES]);
  assert.equal(mapa.presentes.get("montes_utilidad_publica"), false, "dibujada pero apagada");
  assert.equal(mapa.r.anadidas.find((a) => a.id === "montes_utilidad_publica").opciones.clave, "montesUtilidadPublica");
  // Otro municipio sin la capa: no se pide ningún fichero de montes.
  llamadas.length = 0;
  await ctl.elegirMunicipio(ctl.estado.municipios[1].ine);
  assert.deepEqual(llamadas.filter((r) => r.includes("montes_utilidad_publica")), []);
  assert.equal(vista.estados.montes_utilidad_publica, "vacia");
});

test("H226 CA2: la ficha muestra nombre, número de catálogo y atribución, y nada de titularidad", async () => {
  const { mapa, vista, ctl } = await iniciarMontes();
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  const dibujada = mapa.r.anadidas.find((a) => a.id === "montes_utilidad_publica");
  const trampa = { ...MONTES_JSON.features[0].properties, titular: "Persona Inventada", refcat: "99999A00100001" };
  dibujada.opciones.alPulsar(trampa, null);
  const modelo = vista.ficha;
  assert.equal(modelo.ficha.nombre, "Monte sintético A");
  assert.equal(modelo.ficha.codigo, "182");
  assert.equal(modelo.atribucion, "CC BY 4.0 Comunidad de Madrid");
  assert.deepEqual(Object.keys(modelo.ficha).sort(), ["codigo", "fuente", "nombre", "titulo"]);
  assert.ok(!JSON.stringify(modelo).includes("Persona Inventada"));
  // La vista real lo pinta como texto.
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).abrirFicha(modelo);
  const t = panelDe(doc).textContent;
  for (const s of ["Monte sintético A", "Número de catálogo: 182", "CC BY 4.0 Comunidad de Madrid"]) {
    assert.ok(t.includes(s), s);
  }
  for (const prohibido of ["Persona Inventada", "99999A00100001", "titular", "propiet"]) {
    assert.ok(!t.includes(prohibido), prohibido);
  }
  assert.equal(fichaDe(MONTES, { nombre: "X", codigo_monte: { a: 1 } }).codigo, undefined);
  assert.equal(fichaDe(MONTES, { codigo_monte: 37 }).codigo, "37");
});

test("H226 CA3: la atribución sale en el pie solo con la capa activa y cargada", async () => {
  const { mapa, ctl } = await iniciarMontes();
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  const base = [...BASE_MUNICIPIO, VIAS.atribucion, CAMINO.atribucion];
  assert.deepEqual(ultima(mapa.r.atribuciones), base);
  ctl.cambiarCapa("montes_utilidad_publica", true);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...base, MONTES.atribucion]);
  ctl.cambiarCapa("montes_utilidad_publica", false);
  assert.deepEqual(ultima(mapa.r.atribuciones), base);
});

test("H226 CA4: un índice sin la capa funciona igual y no ofrece el interruptor", async () => {
  const { vista, ctl, llamadas, disponibilidad } = await iniciarMontes({ enIndice: false });
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  assert.deepEqual(disponibilidad.filter(([id]) => id === "montes_utilidad_publica"), [["montes_utilidad_publica", false]]);
  assert.ok(!llamadas.some((r) => r.includes("montes_utilidad_publica") && !r.endsWith("indice.json")));
  assert.equal(vista.estados.vias_pecuarias, "ok");
  assert.equal(vista.estados.camino_actual, "ok");
  assert.deepEqual(CONFIG.capas.filter((c) => c.ocultarSiAusente).map((c) => c.id), ["montes_utilidad_publica", "servidumbre_cauces", "planeamiento", "nomenclator_ngbe"]);
});

test("H226 CA5: etiqueta y nota sin palabras vetadas ni afirmación sobre el régimen de paso", () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  assert.equal(MONTES.nota, "Capa de contexto. Consulta la normativa aplicable en cada caso");
  const textos = [MONTES.titulo, MONTES.nota, MONTES.nombre, MONTES.kitNombre, MONTES.fuente, MONTES.atribucion, CONFIG.textos.codigoCatalogo];
  const regimen = /(libre tr[aá]nsito|paso (libre|permitido|prohibido)|se puede (pasar|transitar)|prohib|permit|obligatori)/i;
  for (const t of textos) {
    assert.ok(!REFCAT.test(t), t);
    assert.doesNotMatch(t, regimen);
    for (const palabra of vetadas) assert.ok(!t.toLowerCase().includes(palabra), `${palabra}: ${t}`);
  }
});

test("H226 CA6: la capa activa se dibuja con relleno tenue y contorno propio, sin halo de indicio", () => {
  const { CLAVES: claves, RELLENO: relleno, estiloTrazado: et, ESTILOS: est } = estilosMod;
  assert.ok(claves.includes("montesUtilidadPublica"));
  assert.ok(relleno.montesUtilidadPublica > 0 && relleno.montesUtilidadPublica <= 0.2);
  for (const tema of ["claro", "oscuro"]) {
    const { linea } = et("montesUtilidadPublica", "normal", tema, true);
    assert.equal(linea.fill, true);
    assert.equal(linea.fillOpacity, relleno.montesUtilidadPublica);
    assert.equal(linea.dashArray, null, "ni punteado ni raya: no es un indicio");
    for (const otra of ["viasPecuarias", "caminoActual", "indicioMedia", "candidato"]) {
      assert.notEqual(linea.color, est[tema][otra].normal.linea.color, `${tema}: color distinto de ${otra}`);
    }
    assert.ok(est[tema].montesUtilidadPublica.normal.halo.opacity <= 0.5, "halo discreto");
  }
});

// --- Historia #355: zona de servidumbre aproximada de los cauces (capa de contexto) ----------
// Nombres «H355 CA<n>:». Fixture sintética en tests/fixtures/visor/servidumbre.

const SERV = CONFIG.capas.find((c) => c.id === "servidumbre_cauces");
const RUTA_SERV = "servidumbre_cauces/99001.geojson";
const SERV_JSON = JSON.parse(await readFile(join(FIXTURES, "..", "servidumbre", "99001.geojson"), "utf8"));

async function iniciarServidumbre({ enIndice = true } = {}) {
  const llamadas = [];
  const cargar = async (ruta) => {
    llamadas.push(ruta);
    if (ruta.endsWith("indice.json")) {
      return {
        municipios: INDICE.municipios.map((m, i) =>
          i === 0 && enIndice ? { ...m, capas: { ...m.capas, servidumbre_cauces: RUTA_SERV } } : m,
        ),
      };
    }
    if (ruta.endsWith(RUTA_SERV)) return JSON.parse(JSON.stringify(SERV_JSON));
    return cargarJsonFixture(ruta);
  };
  const disponibilidad = [];
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  vista.ponerCapaDisponible = (id, ok) => disponibilidad.push([id, ok]);
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar();
  return { mapa, vista, ctl, llamadas, disponibilidad };
}

test("H355 CA1: la capa se ofrece apagada y solo carga el fichero del municipio visible", async () => {
  assert.equal(SERV.visibleInicial, false);
  assert.equal(SERV.titulo, "Zona de servidumbre aproximada de los cauces");
  assert.equal(SERV.nota, "Capa de contexto. Es una aproximación, no un deslinde");
  assert.equal(SERV.tipo, "poligono");
  const { mapa, vista, ctl, llamadas, disponibilidad } = await iniciarServidumbre();
  assert.deepEqual(disponibilidad, [["montes_utilidad_publica", false], ["servidumbre_cauces", true], ["planeamiento", false], ["nomenclator_ngbe", false]]);
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  assert.deepEqual(llamadas.filter((r) => r.includes("servidumbre_cauces")), [CONFIG.datos + RUTA_SERV]);
  assert.equal(mapa.presentes.get("servidumbre_cauces"), false, "dibujada pero apagada");
  assert.equal(mapa.r.anadidas.find((a) => a.id === "servidumbre_cauces").opciones.clave, "servidumbreCauces");
  llamadas.length = 0;
  await ctl.elegirMunicipio(ctl.estado.municipios[1].ine);
  assert.deepEqual(llamadas.filter((r) => r.includes("servidumbre_cauces")), []);
  assert.equal(vista.estados.servidumbre_cauces, "vacia");
  // Sin la capa en el índice: sin interruptor y el visor funciona igual.
  const sin = await iniciarServidumbre({ enIndice: false });
  assert.deepEqual(sin.disponibilidad, [["montes_utilidad_publica", false], ["servidumbre_cauces", false], ["planeamiento", false], ["nomenclator_ngbe", false]]);
  await sin.ctl.elegirMunicipio(sin.ctl.estado.municipios[0].ine);
  assert.ok(!sin.llamadas.some((r) => r.includes("servidumbre_cauces") && !r.endsWith("indice.json")));
  assert.equal(sin.vista.estados.vias_pecuarias, "ok");
});

test("H355 CA2: la ficha muestra el texto aprobado, el nombre, la fuente y la atribución, y nada más", async () => {
  const { mapa, vista, ctl } = await iniciarServidumbre();
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  const dibujada = mapa.r.anadidas.find((a) => a.id === "servidumbre_cauces");
  // El texto de config.js es el publicado (y, por el test de Python, el del dominio).
  for (const f of SERV_JSON.features) assert.equal(f.properties.ficha, SERV.textoFicha);
  const trampa = { ...SERV_JSON.features[0].properties, titular: "Persona Inventada", refcat: "99999A00100001" };
  dibujada.opciones.alPulsar(trampa, null);
  const modelo = vista.ficha;
  assert.equal(modelo.ficha.texto, SERV.textoFicha);
  assert.equal(modelo.ficha.nombre, "Arroyo sintético");
  assert.equal(modelo.atribucion, SERV.atribucion);
  assert.deepEqual(Object.keys(modelo.ficha).sort(), ["fuente", "nombre", "texto", "titulo"]);
  assert.ok(!JSON.stringify(modelo).includes("Persona Inventada"));
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).abrirFicha(modelo);
  const t = panelDe(doc).textContent;
  for (const s of [SERV.textoFicha, "Arroyo sintético", SERV.fuente, SERV.atribucion]) assert.ok(t.includes(s), s);
  for (const prohibido of ["Persona Inventada", "99999A00100001", "ancho_max", "anchura", "5"]) {
    assert.ok(!t.includes(prohibido), prohibido);
  }
  // Sin nombre de cauce, la ficha sale igual con el texto aprobado.
  const sinNombre = fichaDe(SERV, SERV_JSON.features[1].properties);
  assert.equal(sinNombre.nombre, undefined);
  assert.equal(sinNombre.texto, SERV.textoFicha);
  // Una capa sin `textoFicha` no añade `texto`.
  assert.equal(fichaDe(MONTES, { nombre: "X" }).texto, undefined);
});

test("H355 CA3: la atribución sale en el pie solo con la capa activa y cargada", async () => {
  assert.equal(SERV.atribucion, "Obra derivada de IGR_HIDROGRAFIA v1 2023 CC-BY 4.0 scne.es");
  const { mapa, ctl } = await iniciarServidumbre();
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  const base = [...BASE_MUNICIPIO, VIAS.atribucion, CAMINO.atribucion];
  assert.deepEqual(ultima(mapa.r.atribuciones), base);
  ctl.cambiarCapa("servidumbre_cauces", true);
  assert.deepEqual(ultima(mapa.r.atribuciones), [...base, SERV.atribucion]);
  ctl.cambiarCapa("servidumbre_cauces", false);
  assert.deepEqual(ultima(mapa.r.atribuciones), base);
});

test("H355 CA4: estilo continuo, el más fino, relleno tenue, color propio y debajo de todas", () => {
  const { CLAVES: claves, RELLENO: relleno, estiloTrazado: et, ESTILOS: est } = estilosMod;
  assert.ok(claves.includes("servidumbreCauces"));
  assert.equal(relleno.servidumbreCauces, 0.1);
  for (const tema of ["claro", "oscuro"]) {
    const { linea } = et("servidumbreCauces", "normal", tema, true);
    assert.equal(linea.fill, true);
    assert.equal(linea.fillOpacity, 0.1);
    assert.equal(linea.dashArray, null, "continua");
    assert.equal(est[tema].servidumbreCauces.normal.halo.dashArray, null);
    for (const otra of claves.filter((c) => c !== "servidumbreCauces" && c !== "nomenclatorNgbe")) {
      const o = est[tema][otra].normal.linea;
      assert.notEqual(linea.color, o.color, `${tema}: color distinto de ${otra}`);
      assert.ok(linea.weight < o.weight, `${tema}: más fina que ${otra}`);
    }
    // Se diferencia de montes, vías e indicios por grosor o patrón, no solo por color.
    for (const otra of ["montesUtilidadPublica", "viasPecuarias", "indicioBaja", "indicioMedia", "indicioAlta"]) {
      const o = est[tema][otra].normal.linea;
      assert.ok(o.weight !== linea.weight || o.dashArray !== linea.dashArray, otra);
    }
  }
  assert.equal(estilosMod.BASE.claro.servidumbreCauces.color, "#5b7f95");
  assert.equal(estilosMod.BASE.oscuro.servidumbreCauces.color, "#9dbfd3");
  assert.ok(CONFIG.capas.filter((c) => c.id !== "servidumbre_cauces").every((c) => SERV.orden < c.orden));
});

test("H355 CA5: ningún texto de la capa contiene «paso», «derecho» ni «corte» ni palabras vetadas", () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  const textos = [SERV.titulo, SERV.nota, SERV.nombre, SERV.kitNombre, SERV.fuente, SERV.atribucion, SERV.textoFicha];
  for (const t of textos) {
    assert.ok(!REFCAT.test(t), t);
    for (const palabra of ["paso", "derecho", "corte", ...vetadas]) {
      assert.ok(!t.toLowerCase().includes(palabra), `${palabra}: ${t}`);
    }
  }
});

test("H355 CA7: el kit de campo no nombra la capa de servidumbre", async () => {
  const { vista } = await iniciadoKit(conKit(kitIndice([kitEntrada(KIT_A)])));
  const nombres = [...vista.kit.capas, ...vista.kit.capasNoPublicadas];
  assert.ok(!nombres.includes(SERV.kitNombre));
  assert.ok(!nombres.some((n) => /servidumbre/i.test(n)));
});

// --- Historia #244: marca de revisión por tramo --------------------------------------------

const MARCAS_244 = {
  simple: "Revisión simple: aprobado por una persona.",
  doble: "Doble revisión: aprobado por dos personas de forma independiente.",
  desempate: "Revisión con desempate: dos revisoras discreparon y una tercera decidió.",
};

test("H244 CA8: la ficha muestra la marca aprobada de cada modalidad, con textContent", async () => {
  assert.deepEqual({ ...CONFIG.textos.marcasRevision }, MARCAS_244);
  const publicado = copia(PUBLICADO);
  const modos = ["simple", "doble", "desempate"];
  publicado.features.forEach((f, i) => {
    f.properties.revision = modos[i];
  });
  const { cargar } = cargadorCandidatos(publicado);
  const { mapa, vista } = await iniciado(cargar);
  const dibujada = mapa.r.anadidas.find((a) => a.id === "candidatos");
  assert.equal(dibujada.geojson.features.length, 3);
  publicado.features.forEach((f, i) => {
    dibujada.opciones.alPulsar(f.properties, f.id);
    assert.equal(vista.ficha.revision, MARCAS_244[modos[i]]);
    // La vista real la pinta como texto, nunca como HTML.
    const doc = documentoFalso();
    crearVista(doc, CONFIG.textos).abrirFicha({
      tipo: "candidato",
      capaId: "candidatos",
      id: f.id,
      nombreCapa: "Tramos",
      ficha: fichaIndicio(f.properties, CONFIG),
      comparacion: null,
      revision: "<b>x</b> " + MARCAS_244[modos[i]],
    });
    assert.ok(panelDe(doc).textContent.includes("<b>x</b> " + MARCAS_244[modos[i]]));
  });
});

test("H244 CA8: sin modalidad o con un valor desconocido el tramo no se pinta y se registra", async () => {
  const publicado = copia(PUBLICADO);
  delete publicado.features[0].properties.revision;
  publicado.features[1].properties.revision = "triple";
  publicado.features[2].properties.revision = ["simple"];
  const { cargar } = cargadorCandidatos(publicado);
  const original = console.error;
  const registrados = [];
  console.error = (...args) => registrados.push(args.join(" "));
  try {
    const { mapa, vista } = await iniciado(cargar);
    const dibujada = mapa.r.anadidas.find((a) => a.id === "candidatos");
    assert.ok(!dibujada || dibujada.geojson.features.length === 0, "ningún tramo se pinta");
    assert.notEqual(vista.estados.candidatos, "ok");
  } finally {
    console.error = original;
  }
  assert.equal(registrados.length, 3);
  assert.ok(registrados.every((r) => !r.includes("triple")), "no repite el valor rechazado");
});

test("H244 CA9: el visor muestra la frase de colección tal cual, sin «una persona»", async () => {
  const { cargar } = cargadorCandidatos(copia(PUBLICADO));
  const { vista } = await iniciado(cargar);
  assert.equal(
    vista.resumenes.candidatos.revisadoAMano,
    "Revisado por personas: cada tramo publicado lo han aprobado una o dos personas tras mirarlo; la marca de cada tramo dice cuántas.",
  );
});

// --- historia #369: formulario de aviso con foto -----------------------------------------
// Los nombres empiezan por "H369 CA<n>:" para filtrarlos desde tests/acceptance/test_historia_369.py.
// VISOR_WORKER: copia de infra/avisos-worker/src/{contrato,jpeg}.js; VISOR_PLANTILLAS y VISOR_MESES:
// las de `domain/notice.py`; VISOR_AVISOS_FIXTURES: tests/fixtures/avisos (JPEG de cámara sintéticos).

const avisosMod = await importar("avisos.js");
const { crearFormularioAviso } = await importar("vista-avisos.js");
const configMod = await importar("config.js");
const WORKER = process.env.VISOR_WORKER;
const { CONTRATO, validarAviso } = await import(pathToFileURL(join(WORKER, "contrato.js")).href);
const { inspeccionarJpeg } = await import(pathToFileURL(join(WORKER, "jpeg.js")).href);
const AVISOS = CONFIG.avisos;
const TXT = AVISOS.textos;
const CAMARA = new Uint8Array(await readFile(join(process.env.VISOR_AVISOS_FIXTURES, "camara.jpg")));
const CAMARA_PROG = new Uint8Array(
  await readFile(join(process.env.VISOR_AVISOS_FIXTURES, "camara-progresiva.jpg")),
);
const ID_AVISO = "0123456789abcdef";

// Marcadores de los segmentos de un JPEG (fuera de la entropía), en orden.
function marcadores(bytes) {
  const lista = [];
  let i = 2;
  while (i < bytes.length) {
    while (bytes[i] === 0xff && bytes[i + 1] === 0xff) i += 1;
    const m = bytes[i + 1];
    lista.push(m);
    if (m === 0xd9) break;
    const largo = (bytes[i + 2] << 8) | bytes[i + 3];
    i += 2 + largo;
    if (m === 0xda) {
      while (i < bytes.length - 1 && !(bytes[i] === 0xff && bytes[i + 1] !== 0 && !(bytes[i + 1] >= 0xd0 && bytes[i + 1] <= 0xd7))) i += 1;
    }
  }
  return lista;
}
const METADATOS = (m) => (m >= 0xe1 && m <= 0xef) || m === 0xfe;

// JPEG estructurales (no decodificables), como los de infra/avisos-worker/test/jpeg-sintetico.mjs.
function seg(marcador, cuerpo) {
  const largo = cuerpo.length + 2;
  return [0xff, marcador, largo >> 8, largo & 0xff, ...cuerpo];
}
const ascii = (t) => [...t].map((c) => c.charCodeAt(0));
const APP0_OK = seg(0xe0, [...ascii("JFIF\0"), 1, 1, 0, 0, 1, 0, 1, 0, 0]);
const APP0_MINI = seg(0xe0, [...ascii("JFIF\0"), 1, 1, 0, 0, 1, 0, 1, 1, 1, 9, 9, 9]);
const EXIF_GPS = seg(0xe1, [...ascii("Exif\0\0MM"), 0, 0x2a, ...ascii("GPS40N20W")]);
const XMP = seg(0xe1, ascii("http:" + "//ns.adobe.com/xap/1.0/\0<x/>"));
const ICC = seg(0xe2, [...ascii("ICC_PROFILE\0"), 1, 1]);
const IPTC = seg(0xed, ascii("Photoshop 3.0\x008BIM"));
const COMENTARIO = seg(0xfe, ascii("comentario"));
const DQT = seg(0xdb, [0, ...new Array(64).fill(1)]);
const DHT = seg(0xc4, [0, 1, ...new Array(15).fill(0), 0]);
const sofDe = (m, ancho, alto) => seg(m, [8, alto >> 8, alto & 0xff, ancho >> 8, ancho & 0xff, 1, 1, 0x11, 0]);
const SOS = seg(0xda, [1, 1, 0, 0, 0x3f, 0]);
const ENTROPIA = [1, 2, 0xff, 0x00, 3, 0xff, 0xd0, 4, 5];
function jpegSintetico({ antes = [APP0_OK], sof = 0xc0, ancho = 1200, alto = 900, entre = null, tras = [] } = {}) {
  const partes = [0xff, 0xd8, ...antes.flat(), ...DQT, ...sofDe(sof, ancho, alto), ...DHT, ...SOS, ...ENTROPIA];
  if (entre) partes.push(...entre, ...DHT, ...SOS, ...ENTROPIA);
  partes.push(0xff, 0xd9, ...tras);
  return Uint8Array.from(partes);
}

// Entorno falso de `prepararFoto`: el original es un Proxy que falla si se lee cualquier cosa.
function originalIntocable() {
  return new Proxy({}, {
    get(_o, clave) {
      throw new Error(`se ha leído ${String(clave)} del fichero original`);
    },
  });
}
function entornoFalso({ ancho = 4032, alto = 3024, salida = () => CAMARA, fallaDecodificar = false } = {}) {
  const r = { decodificados: [], codificaciones: [], liberadas: 0 };
  return {
    r,
    async decodificar(original) {
      r.decodificados.push(original);
      if (fallaDecodificar) throw new Error("no decodifica");
      return { ancho, alto, dibujable: { imagen: true }, liberar: () => (r.liberadas += 1) };
    },
    async codificar(dibujable, a, b, calidad) {
      r.codificaciones.push({ dibujable, ancho: a, alto: b, calidad });
      return salida(calidad);
    },
  };
}

// Controlador con el interruptor encendido o apagado y un municipio con indicios (con id).
async function iniciadoConAvisos(abiertos, coleccionIndicios = conIds(coleccion(propsIndicio(), propsIndicio()), ID_A, "no-es-un-id")) {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const { cargar } = cargadorIndicios(coleccionIndicios);
  const cambios = [];
  const ctl = crearControlador({
    mapa,
    cargarJson: cargar,
    vista,
    config: CONFIG_HEREDADA,
    avisos: { abiertos, avisable: avisosMod.avisable, alCambiarFicha: () => cambios.push(true) },
  });
  await ctl.iniciar();
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  ctl.cambiarCapa("discrepancias", true);
  return { mapa, vista, ctl, cambios };
}

function documentoAvisos() {
  const doc = documentoFalso();
  return doc;
}
const MODELO_FORM = Object.freeze({
  meses: avisosMod.mesesDeVisita(new Date(2026, 10, 29), AVISOS.meses),
  plantillas: AVISOS.plantillas,
  nombresMes: AVISOS.meses,
  responsable: "Asociación de prueba",
  informacionCompleta: "privacidad.html",
});
function formularioAbierto(acciones = {}) {
  const doc = documentoAvisos();
  const llamadas = [];
  const registrar = (nombre) => (...args) => llamadas.push([nombre, ...args]);
  const form = crearFormularioAviso(doc, TXT, {
    alElegirFotos: registrar("fotos"),
    alQuitarFoto: registrar("quitarFoto"),
    alPedirPunto: registrar("punto"),
    alQuitarPunto: registrar("quitarPunto"),
    alEnviar: registrar("enviar"),
    alGuardar: registrar("guardar"), // historia #541
    alVolver: registrar("volver"),
    alCopiarCodigo: registrar("copiar"),
    ...acciones,
  });
  form.mostrar(MODELO_FORM);
  const cuerpo = doc.elementos["ficha-cuerpo"];
  return { doc, form, cuerpo, llamadas, todos: () => hijos(cuerpo) };
}
const porAtributo = (nodos, nombre, valor) => nodos.filter((n) => n.getAttribute?.(nombre) === valor);
const conId = (nodos, id) => porAtributo(nodos, "id", id)[0];

// --- CA1 -----------------------------------------------------------------------------------

test("H369 CA1: con el interruptor encendido, la ficha de un indicio publicado es avisable y la de un trazado no", async () => {
  const { mapa, vista } = await iniciadoConAvisos(true);
  pulsar(mapa, "discrepancias", 0);
  assert.equal(vista.ficha.avisable, true);
  pulsar(mapa, "discrepancias", 1); // id que no es un id público: no avisable
  assert.equal(vista.ficha.avisable, false);
  pulsar(mapa, "vias_pecuarias", 0);
  assert.equal(vista.ficha.tipo, "trazado");
  assert.notEqual(vista.ficha.avisable, true);
});

test("H369 CA1: «Enviar un aviso» abre el formulario con el id público del tramo; lo no publicado no se abre", async () => {
  const { mapa, vista, ctl } = await iniciadoConAvisos(true);
  pulsar(mapa, "discrepancias", 0);
  const destino = ctl.abrirAviso();
  assert.equal(destino.trailId, ID_A);
  assert.equal(destino.capa, "discrepancias");
  assert.equal(destino.municipio, ctl.estado.actual);
  assert.equal(destino.geometria.type, "LineString");
  // El tramo desaparece de lo publicado (otra carga): ya no se abre y se dice.
  ctl.estado.datos.discrepancias = { type: "FeatureCollection", features: [] };
  assert.equal(ctl.abrirAviso(), null);
  assert.equal(vista.mensaje, CONFIG.textos.tramoNoPublicado);
  // Un id que no es público tampoco.
  ctl.estado.datos.discrepancias = conIds(coleccion(propsIndicio(), propsIndicio()), ID_A, "no-es-un-id");
  pulsar(mapa, "discrepancias", 1);
  assert.equal(ctl.abrirAviso(), null);
  assert.throws(() => avisosMod.construirAviso({ municipio: "28043", capa: "vias_pecuarias", trailId: ID_A, sentido: "confirma", mes: "2026-11", mayor14: true, turnstile: "t" }));
});

test("H369 CA1: la vista pinta «Enviar un aviso» solo si es avisable y el botón llama a la acción", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, { ...CONFIG.textos, enviarAviso: TXT.boton });
  let pulsado = 0;
  vista.conectar({ alAvisar: () => (pulsado += 1) });
  const modelo = { tipo: "indicio", capaId: "discrepancias", id: ID_A, nombreCapa: "Indicio", ficha: fichaIndicio(propsIndicio(), CONFIG), comparacion: null };
  vista.abrirFicha({ ...modelo, avisable: true });
  const boton = hijos(doc.elementos["ficha-cuerpo"]).find((h) => h.tagName === "button" && h.textContent === TXT.boton);
  assert.ok(boton, "hay botón");
  assert.equal(boton.getAttribute("type"), "button");
  boton.disparar("click");
  assert.equal(pulsado, 1);
  vista.abrirFicha({ ...modelo, avisable: false });
  assert.ok(!hijos(doc.elementos["ficha-cuerpo"]).some((h) => h.textContent === TXT.boton));
});

test("H369 CA1: volver a la ficha la repinta igual y avisa al formulario al cambiar o cerrar la ficha", async () => {
  const { mapa, vista, ctl, cambios } = await iniciadoConAvisos(true);
  pulsar(mapa, "discrepancias", 0);
  const antes = cambios.length;
  ctl.cerrarAviso();
  assert.equal(vista.ficha.id, ID_A);
  assert.equal(vista.ficha.avisable, true);
  ctl.cerrarFicha();
  assert.ok(cambios.length > antes);
});

// --- CA2 -----------------------------------------------------------------------------------

test("H369 CA2: una foto vertical de 3024×4032 se codifica a 1200×1600 y una de 800×600 no se amplía", () => {
  assert.deepEqual(avisosMod.medidasDestino(3024, 4032), { ancho: 1200, alto: 1600 });
  assert.deepEqual(avisosMod.medidasDestino(4032, 3024), { ancho: 1600, alto: 1200 });
  assert.deepEqual(avisosMod.medidasDestino(800, 600), { ancho: 800, alto: 600 });
  assert.deepEqual(avisosMod.medidasDestino(1600, 1600), { ancho: 1600, alto: 1600 });
  assert.deepEqual(avisosMod.medidasDestino(10000, 3), { ancho: 1600, alto: 1 });
});

test("H369 CA2: prepararFoto no lee el original, aplica las medidas de la imagen ya orientada y quita los metadatos", async () => {
  // El decodificador del navegador ya aplica la orientación 6: la foto de 4032×3024 sale vertical.
  const entorno = entornoFalso({ ancho: 3024, alto: 4032 });
  const original = originalIntocable();
  const r = await avisosMod.prepararFoto(original, entorno);
  assert.equal(r.ok, true);
  assert.equal(entorno.r.decodificados[0], original, "el original solo va al decodificador");
  assert.deepEqual(
    entorno.r.codificaciones.map((c) => [c.ancho, c.alto, c.calidad]),
    [[1200, 1600, 0.85]],
  );
  assert.equal(entorno.r.liberadas, 1);
  const lista = marcadores(r.bytes);
  assert.ok(!lista.some(METADATOS), lista.map((m) => m.toString(16)).join(" "));
  assert.deepEqual(inspeccionarJpeg(r.bytes), { ok: true, ancho: 320, alto: 240 });
  const texto = Buffer.from(r.bytes).toString("latin1");
  for (const huella of ["Exif", "GPS", "xap", "ICC_PROFILE", "Photoshop", "Camara de prueba", "comentario"]) {
    assert.ok(!texto.includes(huella), huella);
  }
});

test("H369 CA2: el filtro quita EXIF con GPS, XMP, ICC, IPTC, COM y el APP0 con miniatura; la salida pasa inspeccionarJpeg", () => {
  const entrada = jpegSintetico({ antes: [APP0_MINI, EXIF_GPS, XMP, ICC, IPTC, COMENTARIO] });
  assert.equal(inspeccionarJpeg(entrada).ok, false, "el Worker la rechazaría tal cual");
  const limpio = avisosMod.limpiarJpeg(entrada);
  assert.ok(limpio instanceof Uint8Array);
  assert.deepEqual(marcadores(limpio), [0xdb, 0xc0, 0xc4, 0xda, 0xd9]);
  assert.deepEqual(inspeccionarJpeg(limpio), { ok: true, ancho: 1200, alto: 900 });
  assert.ok(!Buffer.from(limpio).toString("latin1").includes("GPS40N20W"));
  // Una salida ya limpia no cambia.
  const ya = jpegSintetico();
  assert.deepEqual(avisosMod.limpiarJpeg(ya), ya);
});

test("H369 CA2: un progresivo con un APPn entre barridos lo pierde; la entropía (RST y FF 00) se copia tal cual", () => {
  const entrada = jpegSintetico({ sof: 0xc2, entre: EXIF_GPS });
  const limpio = avisosMod.limpiarJpeg(entrada);
  assert.deepEqual(marcadores(limpio), [0xe0, 0xdb, 0xc2, 0xc4, 0xda, 0xc4, 0xda, 0xd9]);
  assert.equal(inspeccionarJpeg(limpio).ok, true);
  assert.equal(limpio.length, entrada.length - EXIF_GPS.length);
});

test("H369 CA2: SOF3, más de 1600 px, bytes tras el EOI o un JPEG roto", () => {
  assert.equal(avisosMod.limpiarJpeg(jpegSintetico({ sof: 0xc3 })), null);
  assert.equal(avisosMod.limpiarJpeg(jpegSintetico({ ancho: 1601 })), null);
  assert.equal(avisosMod.limpiarJpeg(Uint8Array.from([0x89, 0x50, 0x4e, 0x47])), null);
  assert.equal(avisosMod.limpiarJpeg(jpegSintetico().subarray(0, 40)), null);
  assert.equal(avisosMod.limpiarJpeg("no son bytes"), null);
  const conCola = avisosMod.limpiarJpeg(jpegSintetico({ tras: [1, 2, 3] }));
  assert.deepEqual(conCola, jpegSintetico(), "lo que sigue al EOI no se copia");
});

test("H369 CA2: los JPEG de cámara sintéticos (baseline y progresivo) salen sin metadatos y pasan el Worker", () => {
  for (const foto of [CAMARA, CAMARA_PROG]) {
    assert.ok(marcadores(foto).some(METADATOS), "la fixture trae metadatos");
    const limpio = avisosMod.limpiarJpeg(foto);
    assert.ok(!marcadores(limpio).some(METADATOS));
    assert.equal(marcadores(limpio)[0], 0xe0, "conserva el APP0 JFIF admitido");
    assert.deepEqual(inspeccionarJpeg(limpio), { ok: true, ancho: 320, alto: 240 });
  }
});

test("H369 CA2: escalera de calidades 0,85 → 0,75 → 0,6 y rechazo si no cabe en 1.000.000 bytes", async () => {
  const grande = jpegSintetico();
  const enorme = new Uint8Array(1_100_000);
  enorme.set(grande.subarray(0, grande.length - 2));
  // Rellena de entropía «válida» y cierra con EOI: un JPEG limpio de más de 1 MB.
  for (let i = grande.length - 2; i < enorme.length - 2; i += 1) enorme[i] = 7;
  enorme.set([0xff, 0xd9], enorme.length - 2);
  assert.ok(avisosMod.limpiarJpeg(enorme).length > 1_000_000);

  const siempre = entornoFalso({ salida: () => enorme });
  const r = await avisosMod.prepararFoto(originalIntocable(), siempre);
  assert.deepEqual(r, { ok: false, motivo: "demasiado_grande" });
  assert.deepEqual(siempre.r.codificaciones.map((c) => c.calidad), [0.85, 0.75, 0.6]);
  assert.equal(siempre.r.liberadas, 1);

  const ala2 = entornoFalso({ salida: (calidad) => (calidad === 0.85 ? enorme : CAMARA) });
  const r2 = await avisosMod.prepararFoto(originalIntocable(), ala2);
  assert.equal(r2.ok, true);
  assert.deepEqual(ala2.r.codificaciones.map((c) => c.calidad), [0.85, 0.75]);
});

test("H369 CA2: una foto que no se decodifica, no se codifica o no es admisible se rechaza y se libera", async () => {
  const noDecodifica = entornoFalso({ fallaDecodificar: true });
  assert.deepEqual(await avisosMod.prepararFoto(originalIntocable(), noDecodifica), { ok: false, motivo: "no_decodificable" });
  const sof3 = entornoFalso({ salida: () => jpegSintetico({ sof: 0xc3 }) });
  assert.deepEqual(await avisosMod.prepararFoto(originalIntocable(), sof3), { ok: false, motivo: "no_admisible" });
  assert.equal(sof3.r.liberadas, 1);
  const lanza = entornoFalso({ salida: () => { throw new Error("toBlob"); } });
  assert.deepEqual(await avisosMod.prepararFoto(originalIntocable(), lanza), { ok: false, motivo: "no_codificable" });
  assert.equal(lanza.r.liberadas, 1);
  const cero = entornoFalso({ ancho: 0, alto: 0 });
  assert.equal((await avisosMod.prepararFoto(originalIntocable(), cero)).ok, false);
  assert.equal(cero.r.liberadas, 1);
});

// --- CA3 -----------------------------------------------------------------------------------

test("H369 CA3: el formulario pide sentido, mes, fotos, punto, correo y edad, sin texto libre", () => {
  const { todos } = formularioAbierto();
  const nodos = todos();
  const radios = porAtributo(nodos, "type", "radio");
  assert.deepEqual(radios.map((r) => r.getAttribute("value")), ["desmiente", "confirma", "no_concluyente"]);
  assert.ok(nodos.some((n) => n.tagName === "fieldset") && nodos.some((n) => n.tagName === "legend"));
  const mes = conId(nodos, "aviso-mes");
  assert.equal(mes.tagName, "select");
  const fotos = conId(nodos, "aviso-fotos");
  assert.equal(fotos.getAttribute("type"), "file");
  assert.equal(fotos.getAttribute("accept"), "image/*");
  assert.equal(fotos.getAttribute("multiple"), "");
  assert.equal(conId(nodos, "aviso-punto").tagName, "button");
  assert.equal(conId(nodos, "aviso-correo").getAttribute("type"), "email");
  assert.equal(conId(nodos, "aviso-mayor14").getAttribute("type"), "checkbox");
  // Sin texto libre: ni textarea ni input de texto.
  assert.ok(!nodos.some((n) => n.tagName === "textarea"));
  const tipos = nodos.filter((n) => n.tagName === "input").map((n) => n.getAttribute("type")).sort();
  assert.deepEqual(tipos, ["checkbox", "email", "file", "radio", "radio", "radio"]);
});

test("H369 CA3: el mes va sin día, del actual hacia atrás 24 meses, con el rótulo «noviembre de 2026»", () => {
  const meses = avisosMod.mesesDeVisita(new Date(2026, 10, 29, 23, 30), AVISOS.meses);
  assert.equal(meses.length, 24);
  assert.deepEqual(meses[0], { valor: "2026-11", rotulo: "noviembre de 2026" });
  assert.deepEqual(meses[10], { valor: "2026-01", rotulo: "enero de 2026" });
  assert.deepEqual(meses[11], { valor: "2025-12", rotulo: "diciembre de 2025" });
  assert.equal(meses.at(-1).valor, "2024-12");
  assert.ok(meses.every((m) => /^\d{4}-\d{2}$/.test(m.valor)));
  assert.equal(avisosMod.mesesDeVisita(new Date(2000, 2, 1), AVISOS.meses).length, 3, "nunca antes de 2000-01");
  const { todos } = formularioAbierto();
  const opciones = todos().filter((n) => n.tagName === "option");
  assert.equal(opciones.length, 24);
  assert.equal(opciones[0].textContent, "noviembre de 2026");
});

test("H369 CA3: la plantilla pública del sentido elegido se ve y sigue al mes", () => {
  const { todos } = formularioAbierto();
  const nodos = todos();
  const plantilla = () => nodos.find((n) => n.className === "ficha-texto" && n.getAttribute("aria-live") === "polite");
  assert.equal(plantilla().textContent, "");
  const confirma = conId(nodos, "aviso-sentido-confirma");
  confirma.checked = true;
  confirma.disparar("change");
  assert.equal(plantilla().textContent, AVISOS.plantillas.confirma.replace("{mes_anyo}", "noviembre de 2026"));
  const mes = conId(nodos, "aviso-mes");
  mes.value = "2025-03";
  mes.disparar("change");
  assert.equal(plantilla().textContent, AVISOS.plantillas.confirma.replace("{mes_anyo}", "marzo de 2025"));
  assert.ok(nodos.some((n) => n.textContent === TXT.plantillaPrevia));
});

test("H369 CA3: validarFormulario exige sentido, mes, 1–2 fotos y la casilla de 14 años; correo y punto opcionales", () => {
  const bien = { sentido: "desmiente", mes_visita: "2026-11", fotos: 1, mayor_14: true, correo: "", punto: null };
  assert.deepEqual(avisosMod.validarFormulario(bien, TXT), { ok: true });
  assert.deepEqual(avisosMod.validarFormulario({ ...bien, fotos: 2, correo: "a@b.es", punto: [-3.4, 40.1] }, TXT), { ok: true });
  const mal = avisosMod.validarFormulario({ sentido: "libre", mes_visita: "2026-11-29", fotos: 3, mayor_14: false, correo: "sin arroba", punto: [10, 10] }, TXT);
  assert.equal(mal.ok, false);
  assert.deepEqual(mal.errores.map((e) => e.campo), ["sentido", "mes_visita", "fotos", "punto", "correo", "mayor_14"]);
  assert.deepEqual(avisosMod.validarFormulario({ ...bien, fotos: 0 }, TXT).errores, [{ campo: "fotos", texto: TXT.errorFotos }]);
  assert.equal(avisosMod.validarFormulario({ ...bien, correo: `${"a".repeat(250)}@b.es` }, TXT).ok, false);
});

test("H369 CA3: el punto se admite a 50 m del tramo como mucho; dentro de un polígono cuenta como 0 m", () => {
  const linea = { type: "LineString", coordinates: [[-3.4, 40.0], [-3.39, 40.0]] };
  const grado = 111_195; // metros por grado de latitud
  assert.ok(Math.abs(avisosMod.distanciaATramoM([-3.395, 40.0 + 30 / grado], linea) - 30) < 0.5);
  assert.equal(avisosMod.puntoAdmitido([-3.395, 40.0 + 49 / grado], linea), true);
  assert.equal(avisosMod.puntoAdmitido([-3.395, 40.0 + 51 / grado], linea), false);
  assert.equal(avisosMod.puntoAdmitido([-3.38, 40.0], linea), false, "más allá del extremo");
  const multi = { type: "MultiLineString", coordinates: [[[0, 0], [0.001, 0]], linea.coordinates] };
  assert.equal(avisosMod.puntoAdmitido([-3.395, 40.0], multi), true);
  const cuadrado = [[-3.4, 40.0], [-3.39, 40.0], [-3.39, 40.01], [-3.4, 40.01], [-3.4, 40.0]];
  assert.equal(avisosMod.distanciaATramoM([-3.395, 40.005], { type: "Polygon", coordinates: [cuadrado] }), 0);
  const hueco = [[-3.397, 40.003], [-3.393, 40.003], [-3.393, 40.007], [-3.397, 40.007], [-3.397, 40.003]];
  assert.ok(avisosMod.distanciaATramoM([-3.395, 40.005], { type: "Polygon", coordinates: [cuadrado, hueco] }) > 100);
  assert.equal(avisosMod.distanciaATramoM([-3.395, 40.005], { type: "MultiPolygon", coordinates: [[cuadrado]] }), 0);
  assert.equal(avisosMod.puntoAdmitido([-3.4, 40.0], { type: "Point", coordinates: [-3.4, 40.0] }), false);
  assert.equal(avisosMod.puntoAdmitido([-3.4, 40.0], null), false);
  assert.equal(avisosMod.puntoAdmitido([Number.NaN, 40.0], linea), false);
});

test("H369 CA3: mapa.js en modo punto da [lon, lat] al pulsar el fondo o un trazado, sin abrir ficha ni cerrarla", () => {
  const fondo = [];
  const { reg, mapa, m } = mapaReal({ alPulsarFondo: () => fondo.push(true) });
  const fichas = [];
  mapa.anadirCapa("discrepancias", conIds(coleccion(propsIndicio()), ID_A), { clave: "candidato", alPulsar: (p, id) => fichas.push(id) });
  assert.equal(mapa.geometriaDe("discrepancias", ID_A).type, "LineString");
  assert.equal(mapa.geometriaDe("discrepancias", "otro"), null);
  const puntos = [];
  mapa.pedirPunto((p) => puntos.push(p));
  m.eventos.click({ latlng: { lat: 40.085, lng: -3.395 } });
  assert.deepEqual(puntos, [[-3.395, 40.085]]);
  assert.equal(fondo.length, 0, "el clic del punto no cierra la ficha");
  m.eventos.click({ latlng: { lat: 40, lng: -3 } });
  assert.equal(fondo.length, 1, "fuera del modo, el clic vuelve a ser del fondo");
  mapa.pedirPunto((p) => puntos.push(p));
  const linea = reg.geojsons.at(-1).subcapas[0];
  linea.eventos.click({ latlng: { lat: 40.08, lng: -3.4 } });
  assert.deepEqual(puntos.at(-1), [-3.4, 40.08]);
  assert.equal(fichas.length, 0, "en modo punto el trazado no abre su ficha");
  mapa.pedirPunto((p) => puntos.push(p));
  assert.equal(mapa.cancelarPunto(), true);
  assert.equal(mapa.cancelarPunto(), false);
  m.eventos.click({ latlng: { lat: 40, lng: -3 } });
  assert.equal(puntos.length, 2);
});

test("H369 CA3: mapa.js pone y quita la marca circular del punto, sin icono externo", () => {
  const { reg, mapa, m } = mapaReal();
  const circulos = [];
  globalThis.L.circleMarker = (latlng, opciones) => {
    const c = { latlng, opciones, addTo(x) { x.addLayer(c); return c; }, setStyle(e) { c.estilo = e; } };
    circulos.push(c);
    return c;
  };
  mapa.ponerMarcaPunto([-3.395, 40.085]);
  assert.deepEqual(circulos[0].latlng, [40.085, -3.395]);
  assert.equal(circulos[0].opciones.interactive, false);
  assert.ok(m.hasLayer(circulos[0]));
  assert.equal(circulos[0].opciones.color, estilosMod.estiloTrazado("candidato", "seleccionado", "claro", false).linea.color);
  mapa.ponerMarcaPunto(null);
  assert.ok(!m.hasLayer(circulos[0]));
  assert.ok(reg.panes["pc-aviso-punto"]);
});

// --- CA4 -----------------------------------------------------------------------------------

test("H369 CA4: junto al formulario, la información por capas, los plazos, el aviso de no dictamen y la cesión CC0", () => {
  const { todos, cuerpo } = formularioAbierto();
  const texto = cuerpo.textContent;
  assert.ok(texto.includes("Responsable: Asociación de prueba."));
  assert.ok(texto.includes("Finalidad:"));
  assert.ok(texto.includes("art. 15 a 22 del RGPD"));
  assert.ok(texto.includes("3 meses") && texto.includes("7 días") && texto.includes("120 días"));
  assert.ok(texto.includes("no es un dictamen ni una acusación"));
  assert.ok(texto.includes("CC0") && texto.includes("no lleva tu nombre"));
  assert.ok(texto.includes("Turnstile"));
  const enlace = todos().find((n) => n.tagName === "a");
  assert.equal(enlace.getAttribute("href"), "privacidad.html");
  assert.equal(enlace.textContent, TXT.capasEnlace);
  assert.ok(todos().some((n) => n.tagName === "details"));
  assert.ok(!texto.toLowerCase().includes("denuncia"));
  // Una ruta no relativa no se enlaza.
  const doc = documentoFalso();
  crearFormularioAviso(doc, TXT, {}).mostrar({ ...MODELO_FORM, informacionCompleta: "javascript:alert(1)" });
  assert.ok(!hijos(doc.elementos["ficha-cuerpo"]).some((n) => n.tagName === "a"));
});

// --- CA5 -----------------------------------------------------------------------------------

test("H369 CA5: un 201 con código muestra el código, cómo pedir el borrado y que nada se publica sin moderación", () => {
  assert.deepEqual(avisosMod.interpretarRespuesta(201, { codigo: "0A1B-2C3D-4E5F" }), { ok: true, codigo: "0A1B-2C3D-4E5F" });
  const { form, cuerpo, llamadas } = formularioAbierto();
  form.mostrarExito("0A1B-2C3D-4E5F");
  const texto = cuerpo.textContent;
  assert.ok(texto.includes("Tu código es 0A1B-2C3D-4E5F."));
  assert.ok(texto.includes("pedir que se borre tu aviso"));
  assert.ok(texto.includes("Nada se publica sin que lo revise una persona"));
  assert.ok(texto.includes("no se guarda en este dispositivo"));
  const codigo = hijos(cuerpo).find((n) => n.tagName === "code");
  assert.equal(codigo.textContent, "0A1B-2C3D-4E5F");
  assert.equal(codigo.className, "pc-codigo");
  const botones = hijos(cuerpo).filter((n) => n.tagName === "button");
  botones.find((b) => b.textContent === TXT.copiarCodigo).disparar("click");
  assert.deepEqual(llamadas.at(-1), ["copiar", "0A1B-2C3D-4E5F"]);
  botones.find((b) => b.textContent === TXT.volver).disparar("click");
  assert.deepEqual(llamadas.at(-1), ["volver"]);
});

// --- CA6 -----------------------------------------------------------------------------------

test("H369 CA6: cualquier otra respuesta es «no disponible»", () => {
  for (const [estado, cuerpo] of [
    [400, { error: "fuera_de_contrato" }],
    [403, { error: "verificacion_fallida" }],
    [429, { error: "limite_diario" }],
    [503, { error: "no_disponible" }],
    [201, {}],
    [201, { codigo: "0A1B-2C3D-4E5I" }],
    [201, { codigo: "abcd-efgh-jkmn" }],
    [200, { codigo: "0A1B-2C3D-4E5F" }],
    [201, null],
    [201, "0A1B-2C3D-4E5F"],
  ]) {
    assert.deepEqual(avisosMod.interpretarRespuesta(estado, cuerpo), { ok: false }, `${estado}`);
  }
});

test("H369 CA6: el fallo muestra el mismo mensaje, sin ofrecer el correo, y conserva lo rellenado", () => {
  const { form, cuerpo, todos } = formularioAbierto();
  const nodos = todos();
  conId(nodos, "aviso-sentido-confirma").checked = true;
  conId(nodos, "aviso-correo").value = "persona@ejemplo.es";
  form.ponerFoto(0, "blob:foto-1");
  form.mostrarEnviando();
  const enviar = nodos.find((n) => n.getAttribute("type") === "submit");
  assert.equal(enviar.getAttribute("disabled"), "");
  form.mostrarNoDisponible();
  assert.equal(enviar.getAttribute("disabled"), null);
  const estado = nodos.find((n) => n.className === "pc-envio__estado");
  assert.equal(estado.textContent, TXT.noDisponible);
  assert.equal(TXT.noDisponible, "El envío no está disponible ahora mismo. Puedes intentarlo más tarde.");
  assert.ok(!/@|correo|mailto/i.test(TXT.noDisponible));
  // El formulario sigue ahí, con lo rellenado y la foto preparada.
  assert.ok(hijos(cuerpo).includes(conId(nodos, "aviso-correo")));
  assert.equal(conId(nodos, "aviso-correo").value, "persona@ejemplo.es");
  assert.equal(conId(nodos, "aviso-sentido-confirma").checked, true);
  assert.ok(hijos(cuerpo).some((n) => n.tagName === "img" && n.getAttribute("src") === "blob:foto-1"));
});

// --- CA7 -----------------------------------------------------------------------------------

test("H369 CA7: con el interruptor apagado (por defecto) ninguna ficha es avisable ni lleva el botón", async () => {
  assert.equal(configMod.AVISOS_ABIERTOS, false);
  assert.equal(configMod.AVISOS_TEXTOS_VALIDACION, null);
  const { mapa, vista } = await iniciadoConAvisos(false);
  pulsar(mapa, "discrepancias", 0);
  assert.equal(vista.ficha.avisable, false);
  // Sin `avisos` inyectado (los tests anteriores), igual.
  const sin = await iniciado(cargadorIndicios(conIds(coleccion(propsIndicio()), ID_A)).cargar);
  sin.ctl.cambiarCapa("discrepancias", true);
  pulsar(sin.mapa, "discrepancias", 0);
  assert.equal(sin.vista.ficha.avisable, false);
  assert.equal(sin.ctl.abrirAviso(), null);
  // La vista de la ficha, con su modelo, no pinta el botón.
  const doc = documentoFalso();
  const v = crearVista(doc, { ...CONFIG.textos, enviarAviso: TXT.boton });
  v.abrirFicha(vista.ficha);
  assert.ok(!hijos(doc.elementos["ficha-cuerpo"]).some((h) => h.textContent === TXT.boton));
});

// --- CA8 -----------------------------------------------------------------------------------

test("H369 CA8: cada control tiene etiqueta y los errores van por aria-describedby, aria-invalid, un resumen role=alert y el foco", () => {
  const enfocados = [];
  const { form, todos } = formularioAbierto();
  const nodos = todos();
  for (const n of nodos) n.focus = () => enfocados.push(n.getAttribute("id"));
  const etiquetas = nodos.filter((n) => n.tagName === "label").map((n) => n.getAttribute("for"));
  for (const control of nodos.filter((n) => ["input", "select"].includes(n.tagName))) {
    assert.ok(etiquetas.includes(control.getAttribute("id")), control.getAttribute("id"));
  }
  const describidos = nodos.filter((n) => n.getAttribute("aria-describedby"));
  assert.ok(describidos.length >= 6);
  for (const d of describidos) {
    for (const id of d.getAttribute("aria-describedby").split(" ")) assert.ok(conId(nodos, id), id);
  }
  form.mostrarErrores([
    { campo: "fotos", texto: TXT.errorFotos },
    { campo: "mayor_14", texto: TXT.errorEdad },
  ]);
  assert.equal(conId(nodos, "aviso-fotos").getAttribute("aria-invalid"), "true");
  assert.equal(conId(nodos, "aviso-mayor14").getAttribute("aria-invalid"), "true");
  assert.equal(conId(nodos, "aviso-correo").getAttribute("aria-invalid"), null);
  assert.equal(conId(nodos, "aviso-error-fotos").textContent, TXT.errorFotos);
  assert.equal(conId(nodos, "aviso-error-fotos").getAttribute("hidden"), null);
  const resumen = nodos.find((n) => n.getAttribute("role") === "alert");
  assert.ok(resumen.textContent.includes(TXT.errorEdad));
  assert.equal(enfocados.at(-1), "aviso-fotos", "el foco va al primer campo con error");
  form.mostrarErrores([]);
  assert.equal(conId(nodos, "aviso-fotos").getAttribute("aria-invalid"), null);
  assert.equal(resumen.getAttribute("hidden"), "");
  const estado = nodos.find((n) => n.className === "pc-envio__estado");
  assert.equal(estado.getAttribute("aria-live"), "polite");
});

test("H369 CA8: enviar recoge solo sentido, mes, correo y edad (fotos y punto los lleva app.js)", () => {
  const { todos, llamadas } = formularioAbierto();
  const nodos = todos();
  conId(nodos, "aviso-sentido-no_concluyente").checked = true;
  conId(nodos, "aviso-mayor14").checked = true;
  const formulario = nodos.find((n) => n.tagName === "form");
  let prevenido = false;
  formulario.oyentes.submit({ preventDefault: () => (prevenido = true) });
  assert.ok(prevenido);
  assert.deepEqual(llamadas.at(-1), ["enviar", { sentido: "no_concluyente", mes_visita: "2026-11", correo: "", mayor_14: true }]);
  // Elegir fotos pasa la lista y vacía el selector (el nombre del fichero no se lee aquí).
  const fotos = conId(nodos, "aviso-fotos");
  fotos.files = ["f1", "f2"];
  fotos.value = "C:\\fakepath\\x.jpg";
  fotos.disparar("change");
  assert.deepEqual(llamadas.at(-1), ["fotos", ["f1", "f2"]]);
  assert.equal(fotos.value, "");
});

// --- CA9 -----------------------------------------------------------------------------------

test("H369 CA9: el JSON del aviso lleva solo las claves de aviso@1; correo y punto se omiten si no se dan", () => {
  const base = { municipio: "28043", capa: "candidatos", trailId: ID_A, sentido: "confirma", mes: "2026-11", mayor14: true, turnstile: "token" };
  const minimo = JSON.parse(avisosMod.construirAviso(base));
  assert.deepEqual(Object.keys(minimo), ["contrato", "municipio", "capa", "trail_public_id", "sentido", "mes_visita", "mayor_14", "turnstile"]);
  assert.equal(minimo.contrato, "aviso@1");
  const vacios = JSON.parse(avisosMod.construirAviso({ ...base, correo: "  ", punto: null }));
  assert.ok(!("correo" in vacios) && !("punto" in vacios));
  const completo = JSON.parse(avisosMod.construirAviso({ ...base, correo: " a@b.es ", punto: [-3.123456789, 40.987654321] }));
  assert.deepEqual(Object.keys(completo).sort(), [...CONTRATO.obligatorias, ...CONTRATO.opcionales].sort());
  assert.equal(completo.correo, "a@b.es");
  assert.deepEqual(completo.punto, [-3.123457, 40.987654]);
  assert.ok(Object.values(completo).every((v) => v !== null));
  // Lo acepta el validador del Worker, con y sin las opcionales.
  assert.equal(validarAviso(completo, new Date()).ok, true);
  assert.equal(validarAviso(minimo, new Date()).ok, true);
  assert.throws(() => avisosMod.construirAviso({ ...base, turnstile: "x".repeat(2049) }));
  assert.throws(() => avisosMod.construirAviso({ ...base, mes: "2026-13" }));
  assert.throws(() => avisosMod.construirAviso({ ...base, mayor14: false }));
  assert.throws(() => avisosMod.construirAviso({ ...base, correo: "no" }));
  assert.equal(avisosMod.bytesUtf8("añ€😀"), 1 + 2 + 3 + 4);
});

test("H369 CA9: un aviso que pasa de 4.096 bytes en UTF-8 se rechaza antes de enviarlo", () => {
  const base = { municipio: "28043", capa: "candidatos", trailId: ID_A, sentido: "confirma", mes: "2026-11", mayor14: true };
  assert.ok(avisosMod.construirAviso({ ...base, turnstile: "t".repeat(2048), correo: `${"a".repeat(64)}@${"b".repeat(180)}.es` }));
  // Con un contrato que admitiera más, el tope seguiría mandando (bytesUtf8 de un JSON grande).
  assert.ok(avisosMod.bytesUtf8(JSON.stringify({ x: "ñ".repeat(2100) })) > CONTRATO.tope_aviso_bytes);
});

// --- CA12 ----------------------------------------------------------------------------------

test("H369 CA12: las constantes del contrato que usa el visor son las de contrato.js", () => {
  const visor = avisosMod.CONTRATO_VISOR;
  for (const clave of Object.keys(visor)) {
    assert.deepEqual(plano(visor[clave]), plano(CONTRATO[clave]), clave);
  }
  for (const clave of ["version", "obligatorias", "opcionales", "capas", "sentidos", "municipio_re", "trail_public_id_re", "mes_re", "correo_re", "correo_max", "turnstile_max", "punto", "partes", "tope_aviso_bytes", "tope_foto_bytes", "lado_max_px", "codigo_re"]) {
    assert.ok(Object.hasOwn(visor, clave), clave);
  }
  assert.equal(avisosMod.CODIGO_RE.source, CONTRATO.codigo_re);
});

test("H369 CA12: las plantillas y los meses del visor son copia literal del dominio", () => {
  assert.deepEqual(plano(AVISOS.plantillas), JSON.parse(process.env.VISOR_PLANTILLAS));
  assert.deepEqual(plano(AVISOS.meses), JSON.parse(process.env.VISOR_MESES));
  assert.equal(
    avisosMod.textoPlantilla("desmiente", "2026-03", AVISOS.plantillas, AVISOS.meses),
    JSON.parse(process.env.VISOR_PLANTILLAS).desmiente.replace("{mes_anyo}", "marzo de 2026"),
  );
  assert.equal(avisosMod.textoPlantilla("libre", "2026-03", AVISOS.plantillas, AVISOS.meses), "");
  assert.equal(avisosMod.textoPlantilla("confirma", "", AVISOS.plantillas, AVISOS.meses), "");
});

test("H369 CA12: toda foto que sale de prepararFoto pasa inspeccionarJpeg del Worker", async () => {
  const salidas = [CAMARA, CAMARA_PROG, jpegSintetico({ antes: [APP0_MINI, EXIF_GPS, ICC] }), jpegSintetico({ sof: 0xc2, entre: XMP }), jpegSintetico({ sof: 0xc1, antes: [] })];
  for (const salida of salidas) {
    const r = await avisosMod.prepararFoto(originalIntocable(), entornoFalso({ salida: () => salida }));
    assert.equal(r.ok, true);
    assert.equal(inspeccionarJpeg(r.bytes).ok, true);
  }
});

// --- unidades ------------------------------------------------------------------------------

test("unidad: avisable exige capa de indicios o tramos, id público y municipio", () => {
  assert.equal(avisosMod.avisable("candidatos", ID_A, "28043"), true);
  assert.equal(avisosMod.avisable("discrepancias", `${ID_A}-2`, "28043"), true);
  assert.equal(avisosMod.avisable("vias_pecuarias", ID_A, "28043"), false);
  assert.equal(avisosMod.avisable("candidatos", ID_A.toUpperCase(), "28043"), false);
  assert.equal(avisosMod.avisable("candidatos", `${ID_A}-0`, "28043"), false);
  assert.equal(avisosMod.avisable("candidatos", ID_A, null), false);
  assert.equal(avisosMod.avisable("candidatos", null, "28043"), false);
});

test("unidad: el formulario muestra y quita las fotos preparadas y el punto", () => {
  const { form, cuerpo, llamadas } = formularioAbierto();
  form.ponerFoto(0, "blob:a");
  form.ponerFoto(1, "blob:b");
  let imgs = hijos(cuerpo).filter((n) => n.tagName === "img");
  assert.deepEqual(imgs.map((i) => i.getAttribute("alt")), ["Foto 1, ya preparada para el envío", "Foto 2, ya preparada para el envío"]);
  hijos(cuerpo).find((n) => n.tagName === "button" && n.textContent === "Quitar la foto 2").disparar("click");
  assert.deepEqual(llamadas.at(-1), ["quitarFoto", 1]);
  form.ponerFoto(1, null);
  imgs = hijos(cuerpo).filter((n) => n.tagName === "img");
  assert.equal(imgs.length, 1);
  const quitar = hijos(cuerpo).find((n) => n.tagName === "button" && n.textContent === TXT.puntoQuitar);
  assert.equal(quitar.getAttribute("hidden"), "");
  form.pidiendoPunto(true);
  assert.ok(cuerpo.textContent.includes(TXT.puntoInstrucciones));
  form.ponerPunto([-3.4, 40.1]);
  assert.equal(quitar.getAttribute("hidden"), null);
  assert.ok(cuerpo.textContent.includes(TXT.puntoMarcado));
  quitar.disparar("click");
  assert.deepEqual(llamadas.at(-1), ["quitarPunto"]);
  form.ponerPunto(null);
  assert.equal(quitar.getAttribute("hidden"), "");
  form.cerrar();
  form.ponerFoto(0, "blob:c"); // sin formulario abierto no hace nada
  assert.ok(form.contenedorVerificacion() === null);
});

// --- historia #406: vías pecuarias de todos los municipios, siempre cargadas ------------------
// Los nombres empiezan por "H406 CA<n>:" para filtrarlos desde tests/acceptance/test_historia_406.py.

const pedidasVias = [];
const cargadorVias = (extra = {}) => async (ruta) => {
  if (ruta.includes("vias_pecuarias/")) {
    pedidasVias.push(ruta);
    const fichero = ruta.split("/").at(-1);
    if (extra[fichero]) return extra[fichero](ruta);
  }
  return cargarJsonFixture(ruta);
};
const nuevoControlador = (cargarJson) => {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  return { mapa, vista, ctl: crearControlador({ mapa, cargarJson, vista, config: CONFIG_HEREDADA }) };
};
const deVias = (mapa) => mapa.r.anadidas.filter((a) => a.id === "vias_pecuarias");

test("H406 CA1: al iniciar se cargan y dibujan una vez las vías de todos los municipios, antes de elegir ninguno", async () => {
  for (const arranque of [{}, { municipio: B.ine }]) {
    pedidasVias.length = 0;
    const { mapa, ctl } = nuevoControlador(cargadorVias());
    await ctl.iniciar(arranque);
    assert.equal(deVias(mapa).length, 1, "una sola vez");
    assert.equal(pedidasVias.length, INDICE.municipios.length, "un fichero por municipio, una vez");
    assert.equal(mapa.r.anadidas[0].id, "vias_pecuarias", "antes que cualquier capa por municipio");
    assert.equal(deVias(mapa)[0].geojson.features.length, 3);
  }
  // Sin municipio elegido ya están dibujadas.
  const { mapa, ctl } = nuevoControlador(cargadorVias());
  await ctl.iniciar();
  assert.equal(ctl.estado.actual, null);
  assert.equal(deVias(mapa).length, 1);
});

test("H406 CA2: cambiar de municipio o volver a España no quita ni vuelve a pedir las vías; las demás capas sí", async () => {
  pedidasVias.length = 0;
  const { mapa, ctl } = nuevoControlador(cargadorVias());
  await ctl.iniciar({ municipio: A.ine });
  await ctl.elegirMunicipio(B.ine);
  ctl.verEspana();
  await ctl.elegirMunicipio(C.ine); // el camino actual de D es un JSON roto en la fixture
  assert.ok(!mapa.r.quitadas.includes("vias_pecuarias"));
  assert.equal(deVias(mapa).length, 1);
  assert.equal(pedidasVias.length, INDICE.municipios.length);
  assert.equal(mapa.presentes.get("vias_pecuarias"), true);
  for (const capa of CONFIG.capas.filter((c) => c.ambito !== "global")) {
    assert.ok(mapa.r.quitadas.includes(capa.id), `se quita ${capa.id}`);
  }
  assert.equal(mapa.r.anadidas.filter((a) => a.id === "camino_actual").length, 3, "el camino actual se recarga");
});

test("H406 CA3: una vía en la linde se dibuja continua: los ids repetidos entre municipios no se pisan", async () => {
  const deA = await leer(A.capas.vias_pecuarias);
  const copiaDeA = () => deA;
  const { mapa, ctl } = nuevoControlador(cargadorVias({ "99002.geojson": copiaDeA }));
  await ctl.iniciar();
  const ids = deVias(mapa)[0].geojson.features.map((f) => f.id);
  assert.equal(new Set(ids).size, ids.length, "ids únicos en el mapa");
  assert.equal(ids.length, 2 + 2 + 1, "las dos copias de A y la de D");
  // Se ven con cualquiera de los dos municipios elegidos y con ninguno.
  for (const ine of [A.ine, B.ine]) {
    await ctl.elegirMunicipio(ine);
    assert.equal(deVias(mapa).length, 1);
    assert.equal(mapa.presentes.get("vias_pecuarias"), true);
  }
});

test("H406 CA4: la ficha del tramo es la de hoy y el municipio es un dato del tramo, sin mostrarlo", async () => {
  const { mapa, vista, ctl } = nuevoControlador(cargadorVias());
  await ctl.iniciar({ municipio: A.ine });
  const pos = deVias(mapa)[0].geojson.features.findIndex((f) => f.id === "99004:via-sintetica-3");
  assert.ok(pos >= 0);
  pulsar(mapa, "vias_pecuarias", pos);
  assert.equal(vista.ficha.tipo, "trazado");
  assert.equal(vista.ficha.id, "via-sintetica-3", "el id del fichero publicado");
  assert.equal(vista.ficha.municipio, D.ine);
  assert.equal(vista.ficha.atribucion, VIAS.atribucion);
  assert.deepEqual(vista.ficha.ficha, { titulo: VIAS.titulo, fuente: VIAS.fuente, nombre: "Colada sintética" });
});

test("H406 CA5: el interruptor actúa sobre todas las vías; el recuento es el total; la atribución sigue la regla", async () => {
  const { mapa, vista, ctl } = nuevoControlador(cargadorVias());
  await ctl.iniciar();
  assert.equal(vista.recuentos.vias_pecuarias, 3);
  assert.ok(ultima(mapa.r.atribuciones).includes(VIAS.atribucion));
  ctl.cambiarCapa("vias_pecuarias", false);
  assert.deepEqual(ultima(mapa.r.mostradas), ["vias_pecuarias", false]);
  assert.ok(!ultima(mapa.r.atribuciones).includes(VIAS.atribucion));
  ctl.cambiarCapa("vias_pecuarias", true);
  assert.deepEqual(ultima(mapa.r.mostradas), ["vias_pecuarias", true]);
  assert.ok(ultima(mapa.r.atribuciones).includes(VIAS.atribucion));
  await ctl.elegirMunicipio(B.ine);
  assert.equal(vista.recuentos.vias_pecuarias, 3, "el recuento no depende del municipio elegido");
  assert.equal(deVias(mapa).length, 1);
});

test("H406 CA6: si falla un municipio se muestran las demás vías, se nombra el municipio y el estado es de error parcial", async () => {
  const rota = () => Promise.reject(new Error("HTTP 500"));
  const { mapa, vista, ctl } = nuevoControlador(cargadorVias({ "99002.geojson": rota }));
  await ctl.iniciar();
  assert.equal(deVias(mapa)[0].geojson.features.length, 3, "las de los demás");
  assert.ok(vista.mensaje.includes(B.nombre), vista.mensaje);
  assert.ok(vista.mensaje.includes(VIAS.titulo), vista.mensaje);
  assert.equal(vista.estados.vias_pecuarias, "error_parcial");
  assert.equal(ctl.estado.capas.vias_pecuarias.cargada, true);
  await ctl.elegirMunicipio(A.ine);
  assert.ok(vista.mensaje.includes(B.nombre), "el fallo no se oculta al elegir municipio");
  // Si fallan todos, es un error de la capa y no se dibuja nada.
  const todas = { "99001.geojson": rota, "99002.geojson": rota, "99003.geojson": rota, "99004.geojson": rota };
  const sin = nuevoControlador(cargadorVias(todas));
  await sin.ctl.iniciar();
  assert.equal(sin.vista.estados.vias_pecuarias, "error");
  assert.equal(deVias(sin.mapa).length, 0);
  assert.equal(sin.ctl.estado.capas.vias_pecuarias.cargada, false);
  // El estado parcial tiene su texto en la vista.
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerEstadoCapa("vias_pecuarias", "error_parcial");
  assert.equal(doc.elementos["estado-vias_pecuarias"].textContent, CONFIG.textos.errorCapaParcial);
});

test("H406 CA7: ?municipio=&tramo= sigue abriendo ese municipio y ese tramo, con las vías ya cargadas", async () => {
  const { cargar } = cargadorIndicios(conIds(coleccion(propsIndicio(), propsIndicio({ confianza: "alta" })), ID_A, ID_B));
  const { mapa, vista, ctl } = nuevoControlador(cargar);
  await ctl.iniciar({ municipio: A.ine, tramo: ID_B });
  assert.equal(ctl.estado.actual, A.ine);
  assert.deepEqual(ultima(mapa.r.selecciones), ["discrepancias", `${A.ine}:${ID_B}`]);
  assert.equal(vista.ficha.ficha.confianza, "confianza alta");
  assert.equal(deVias(mapa).length, 1);
  assert.equal(ctl.estado.capas.vias_pecuarias.cargada, true);
});

test("H406: la capa global se marca en la config", () => {
  assert.equal(VIAS.ambito, "global");
  assert.deepEqual(CONFIG.capas.filter((c) => c.ambito === "global").map((c) => c.id), ["vias_pecuarias"]);
});

// --- Historia #407: camino actual e indicios por zona -----------------------------------------
// Índice sintético con cuatro municipios en fila: M1 y M2 se tocan en la linde; M3 está lejos y M4,
// más aún. Los ids de rasgo se repiten adrede entre municipios (`t1`, `t2`), como en las lindes.
const Z = (n) => `9000${n}`;
const INDICE_Z = {
  municipios: [
    [0, 1],
    [1, 2],
    [5, 6],
    [9, 10],
  ].map(([oeste, este], i) => ({
    ine: Z(i + 1),
    nombre: `Zona ${i + 1}`,
    bbox: [oeste, 0, este, 1],
    capas: {
      camino_actual: `camino_actual/${Z(i + 1)}.geojson`,
      discrepancias: `discrepancias/${Z(i + 1)}.geojson`,
    },
  })),
};
const lineaZ = (id, x) => ({
  type: "Feature",
  id,
  properties: { nombre: `tramo ${id}` },
  geometry: { type: "LineString", coordinates: [[x, 0.5], [x + 0.1, 0.5]] },
});
const sinPrefijo = (ruta) => ruta.replace(/^datos\//, "");

// Cargador de la zona: cuenta lo pedido, hace fallar rutas y retiene otras hasta soltarlas.
function cargadorZona({ fallan = [], retenidas = [] } = {}) {
  const pedidas = [];
  const fallos = new Set(fallan);
  const esperas = new Map();
  const soltar = {};
  for (const ruta of retenidas) {
    esperas.set(ruta, new Promise((r) => { soltar[ruta] = r; }));
  }
  const cargar = async (ruta) => {
    const rel = sinPrefijo(ruta);
    if (rel.startsWith("kit/")) return { municipios: [] };
    if (rel === "indice.json") return INDICE_Z;
    if (rel === "cobertura.geojson") return { type: "FeatureCollection", features: [] };
    pedidas.push(rel);
    if (esperas.has(rel)) await esperas.get(rel);
    if (fallos.has(rel)) throw new Error("HTTP 500");
    const ine = rel.match(/(\d{5})\.geojson$/)[1];
    const x = Number(ine.slice(-1)) * 0.01;
    if (rel.startsWith("discrepancias/")) {
      return { type: "FeatureCollection", features: [{ ...lineaZ("t1", x), properties: propsIndicio() }] };
    }
    return { type: "FeatureCollection", features: [lineaZ("t1", x), lineaZ("t2", x + 0.2)] };
  };
  return { cargar, pedidas, soltar };
}

function controladorZona(opciones = {}) {
  const carga = cargadorZona(opciones);
  const mapa = crearMapaDoble();
  let encuadre = null;
  mapa.encuadreActual = () => encuadre;
  const vista = crearVistaDoble();
  const temporizadores = [];
  const reloj = {
    poner: (fn, ms) => {
      temporizadores.push({ fn, ms });
      return temporizadores.length;
    },
    quitar: (id) => {
      temporizadores[id - 1] = null;
    },
  };
  const enlaces = [];
  const ctl = crearControlador({
    mapa,
    cargarJson: carga.cargar,
    vista,
    config: CONFIG_HEREDADA,
    reloj,
    alCambiarEnlace: (e) => enlaces.push(e),
  });
  return {
    ...carga,
    mapa,
    vista,
    ctl,
    enlaces,
    temporizadores,
    mover: (caja) => {
      encuadre = caja;
      ctl.alTerminarMovimiento();
    },
    // Dispara los temporizadores vivos y espera a que terminen las cargas.
    async vencer() {
      for (const t of temporizadores.filter(Boolean)) t.fn();
      await new Promise((r) => setTimeout(r, 10));
    },
  };
}
const peticiones = (z, capa) => z.pedidas.filter((r) => r.startsWith(`${capa}/`));
const dibujada = (mapa, id) => mapa.r.anadidas.filter((a) => a.id === id).at(-1)?.geojson;
const inesDe = (geojson) => [...new Set(geojson.features.map((f) => String(f.id).split(":")[0]))];
const rutaZ = (capa, n) => `${capa}/${Z(n)}.geojson`;
const mensajeErrorCapaDe = (capa, municipio) => `No se pudo cargar la capa «${capa.titulo}» de ${municipio.nombre}.`;
const esperarUnPoco = () => new Promise((r) => setTimeout(r, 10));

test("H407: las capas de zona están marcadas en la config y las demás no cambian", () => {
  // Historia #825: la capa informativa es por zona y se alimenta del fichero de indicios.
  assert.deepEqual(CONFIG.capas.filter((c) => c.ambito === "zona").map((c) => c.id), ["camino_actual", "discrepancias", "discrepancias_informativas"]);
  assert.equal(CONFIG.zona.margen, 0.1);
});

test("H407: ampliarBbox y municipiosEnZona son puras y cuentan el borde", () => {
  assert.deepEqual(ampliarBbox([0, 0, 10, 20], 0.1), [-1, -2, 11, 22]);
  assert.deepEqual(municipiosEnZona(INDICE_Z.municipios, [0.2, 0.2, 0.8, 0.8]).map((m) => m.ine), [Z(1)]);
  assert.deepEqual(municipiosEnZona(INDICE_Z.municipios, [0.5, 0, 1, 1]).map((m) => m.ine), [Z(1), Z(2)]);
  assert.deepEqual(municipiosEnZona(INDICE_Z.municipios, [2.5, 0, 4, 1]).map((m) => m.ine), []);
  // El 10 % del ancho (1,9 → 0,19 por lado) alcanza el oeste de M3 (5) con 4,9 pero no con 4,6.
  assert.deepEqual(municipiosEnZona(INDICE_Z.municipios, [3, 0, 4.6, 1], 0.1).map((m) => m.ine), []);
  assert.deepEqual(municipiosEnZona(INDICE_Z.municipios, [3, 0, 4.9, 1], 0.1).map((m) => m.ine), [Z(3)]);
});

test("H407 CA1: al elegir un municipio se cargan sus capas por zona y las de los vecinos que entran, y solo esas", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  for (const capa of ["camino_actual", "discrepancias"]) {
    assert.deepEqual(peticiones(z, capa).sort(), [rutaZ(capa, 1), rutaZ(capa, 2)]);
    assert.deepEqual(inesDe(dibujada(z.mapa, capa)), [Z(1), Z(2)]);
  }
  assert.equal(z.ctl.estado.capas.camino_actual.cargada, true);
});

test("H407 CA1: en un movimiento se cargan los municipios del encuadre ampliado un 10 %", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  z.pedidas.length = 0;
  await z.ctl.cargarZona([3, 0, 4.6, 1]);
  assert.deepEqual(z.pedidas, []);
  await z.ctl.cargarZona([3, 0, 4.9, 1]);
  assert.deepEqual(z.pedidas.sort(), [rutaZ("camino_actual", 3), rutaZ("discrepancias", 3)]);
});

test("H407 CA2: un municipio que entra se carga una vez y se dibuja continuo con los ya cargados", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  z.mover([0.5, 0, 5.5, 1]);
  await z.vencer();
  assert.deepEqual(peticiones(z, "camino_actual").sort(), [1, 2, 3].map((n) => rutaZ("camino_actual", n)));
  assert.deepEqual(inesDe(dibujada(z.mapa, "camino_actual")), [Z(1), Z(2), Z(3)]);
  assert.equal(dibujada(z.mapa, "camino_actual").features.length, 6);
});

test("H407 CA2: varios movimientos seguidos dan una sola carga, con el retardo de la config", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  z.mover([0, 0, 1, 1]);
  z.mover([0, 0, 2, 1]);
  z.mover([0.5, 0, 5.5, 1]);
  assert.equal(z.temporizadores.filter(Boolean).length, 1, "los anteriores se cancelan");
  assert.equal(z.temporizadores.at(-1).ms, CONFIG.zona.retardoMs);
  z.pedidas.length = 0;
  await z.vencer();
  assert.equal(peticiones(z, "camino_actual").length, 1, "solo M3 es nuevo");
});

test("H407 CA2: sin municipio elegido, mover el mapa no carga nada", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  z.pedidas.length = 0;
  z.mover([0, 0, 10, 1]);
  await z.vencer();
  assert.deepEqual(z.pedidas, []);
});

test("H407 CA3: un municipio ya cargado que sigue o vuelve a entrar no se vuelve a pedir", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  await z.ctl.cargarZona([0.5, 0, 5.5, 1]);
  const antes = z.pedidas.length;
  await z.ctl.cargarZona([0.5, 0, 5.5, 1]);
  await z.ctl.cargarZona([5, 0, 6, 1]); // M2 sale de pantalla pero sigue conservado (vecino del elegido)
  await z.ctl.cargarZona([0.5, 0, 5.5, 1]); // y vuelve a entrar
  assert.equal(z.pedidas.length, antes);
  await z.ctl.elegirMunicipio(Z(2)); // el vecino ya cargado tampoco pide nada
  assert.equal(z.pedidas.length, antes);
});

test("H407 CA3: una carga en curso no se duplica y una elección posterior la anula", async () => {
  const z = controladorZona({ retenidas: [rutaZ("camino_actual", 2)] });
  await z.ctl.iniciar();
  const eleccion = z.ctl.elegirMunicipio(Z(1)); // queda esperando a M2
  await esperarUnPoco();
  const pidiendo = z.ctl.cargarZona([0, 0, 2, 1]);
  await esperarUnPoco();
  assert.equal(peticiones(z, "camino_actual").filter((r) => r.includes(Z(2))).length, 1, "no se duplica");
  await z.ctl.elegirMunicipio(Z(4)); // lejos: lo de M1 y M2 ya no interesa
  z.soltar[rutaZ("camino_actual", 2)]();
  await Promise.all([eleccion, pidiendo]);
  assert.deepEqual(inesDe(dibujada(z.mapa, "camino_actual")), [Z(4)]);
  assert.equal(z.ctl.estado.actual, Z(4));
  assert.ok(![...z.ctl.estado.zonaCargada.keys()].some((k) => k.endsWith(Z(2))), "lo anulado no se guarda");
});

test("H407 CA4: lo que sale de pantalla lejos del elegido se libera; el elegido y sus vecinos no", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  await z.ctl.cargarZona([4.5, 0, 9.5, 1]); // entran M3 y M4
  assert.deepEqual(inesDe(dibujada(z.mapa, "camino_actual")), [Z(1), Z(2), Z(3), Z(4)]);
  await z.ctl.cargarZona([0, 0, 1, 1]);
  assert.deepEqual(inesDe(dibujada(z.mapa, "camino_actual")), [Z(1), Z(2)], "M3 y M4 liberados");
  assert.equal(z.vista.recuentos.camino_actual, 2, "#478: solo los del elegido");
  z.pedidas.length = 0;
  await z.ctl.cargarZona([4.5, 0, 5.5, 1]); // se había liberado: se pide otra vez
  assert.deepEqual(peticiones(z, "camino_actual"), [rutaZ("camino_actual", 3)]);
});

test("H407 CA4: el municipio elegido no se quita aunque la vista esté en otro sitio", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  await z.ctl.cargarZona([5, 0, 6, 1]);
  assert.deepEqual(inesDe(dibujada(z.mapa, "camino_actual")), [Z(1), Z(2), Z(3)]);
});

test("H407 CA5: la ficha de un tramo de un vecino es la de hoy y lleva el municipio de origen; el recuento es el del elegido (#478)", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  const capa = z.mapa.r.anadidas.filter((a) => a.id === "camino_actual").at(-1);
  const delVecino = capa.geojson.features.find((f) => f.id === `${Z(2)}:t2`);
  capa.opciones.alPulsar(delVecino.properties, delVecino.id);
  assert.equal(z.vista.ficha.tipo, "trazado");
  assert.equal(z.vista.ficha.id, "t2");
  assert.equal(z.vista.ficha.municipio, Z(2));
  assert.equal(z.vista.ficha.ficha.titulo, CAMINO.titulo);
  assert.equal(z.vista.recuentos.camino_actual, 2, "#478: solo los del elegido, no los 4 cargados");
  assert.equal(z.vista.recuentos.discrepancias, 1);
  await z.ctl.cargarZona([0.5, 0, 5.5, 1]);
  assert.equal(z.vista.recuentos.camino_actual, 2, "cargar más vecinos no cambia el recuento");
  assert.deepEqual(ultima(z.mapa.r.selecciones), ["camino_actual", `${Z(2)}:t2`], "la ficha abierta sigue marcada");
});

test("H407 CA5: la ficha de un indicio de un vecino lleva su id y su municipio de origen", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  const capa = z.mapa.r.anadidas.filter((a) => a.id === "discrepancias").at(-1);
  const delVecino = capa.geojson.features.find((f) => f.id === `${Z(2)}:t1`);
  capa.opciones.alPulsar(delVecino.properties, delVecino.id);
  assert.equal(z.vista.ficha.tipo, "indicio");
  assert.equal(z.vista.ficha.id, "t1");
  assert.equal(z.vista.ficha.municipio, Z(2));
});

test("H407 CA6: el enlace señala un único municipio; con un tramo propio, el elegido", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  const capa = z.mapa.r.anadidas.filter((a) => a.id === "discrepancias").at(-1);
  const propio = capa.geojson.features.find((f) => f.id === `${Z(1)}:t1`);
  capa.opciones.alPulsar(propio.properties, propio.id);
  assert.deepEqual(ultima(z.enlaces), { municipio: Z(1), tramo: "t1" });
});

test("H972 CA1: un tramo de un vecino entra en el enlace con el municipio del tramo", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  const capa = z.mapa.r.anadidas.filter((a) => a.id === "discrepancias").at(-1);
  const vecino = capa.geojson.features.find((f) => f.id === `${Z(2)}:t1`);
  capa.opciones.alPulsar(vecino.properties, vecino.id);
  assert.deepEqual(ultima(z.enlaces), { municipio: Z(2), tramo: "t1" });
});

test("H972 CA2: el enlace del tramo vecino abre el mismo municipio y el mismo tramo con su ficha", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  const capa = z.mapa.r.anadidas.filter((a) => a.id === "discrepancias").at(-1);
  const vecino = capa.geojson.features.find((f) => f.id === `${Z(2)}:t1`);
  capa.opciones.alPulsar(vecino.properties, vecino.id);
  const { municipio, tramo } = ultima(z.enlaces);
  const nueva = controladorZona();
  await nueva.ctl.iniciar({ municipio, tramo });
  assert.equal(nueva.ctl.estado.actual, Z(2));
  assert.deepEqual(ultima(nueva.mapa.r.selecciones), ["discrepancias", `${Z(2)}:t1`]);
  assert.equal(nueva.vista.ficha.municipio, Z(2));
});

test("H407 CA6: ?municipio=&tramo= abre el municipio y el tramo del elegido, no el homónimo de un vecino", async () => {
  const z = controladorZona();
  await z.ctl.iniciar({ municipio: Z(2), tramo: "t1" });
  assert.equal(z.ctl.estado.actual, Z(2));
  assert.deepEqual(ultima(z.mapa.r.selecciones), ["discrepancias", `${Z(2)}:t1`]);
  assert.equal(z.vista.ficha.municipio, Z(2));
  assert.deepEqual(ultima(z.enlaces), { municipio: Z(2), tramo: "t1" });
});

test("H407 CA7: si falla la capa de un vecino se dibujan las demás y se avisa con municipio y capa; se reintenta al volver a entrar", async () => {
  const z = controladorZona({ fallan: [rutaZ("camino_actual", 2)] });
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  assert.ok(inesDe(dibujada(z.mapa, "camino_actual")).includes(Z(1)));
  assert.equal(z.pedidas.some((r) => r.includes(Z(3))), false);
  assert.deepEqual(inesDe(dibujada(z.mapa, "discrepancias")), [Z(1), Z(2)]);
  assert.ok(z.vista.mensaje.includes(mensajeErrorCapaDe(CAMINO, INDICE_Z.municipios[1])), z.vista.mensaje);
  assert.equal(z.vista.estados.camino_actual, "error_parcial");
  z.pedidas.length = 0;
  await z.ctl.cargarZona([0, 0, 2, 1]); // sigue en pantalla: no se reintenta
  assert.deepEqual(z.pedidas, []);
  await z.ctl.cargarZona([5, 0, 6, 1]); // sale de pantalla...
  z.pedidas.length = 0;
  await z.ctl.cargarZona([0, 0, 2, 1]); // ...y vuelve a entrar: se reintenta
  assert.deepEqual(peticiones(z, "camino_actual"), [rutaZ("camino_actual", 2)]);
});

test("H407 CA7: un fallo de zona sigue avisado tras elegir otro municipio y no se pierde el de capas por municipio", async () => {
  const z = controladorZona({ fallan: [rutaZ("camino_actual", 2)] });
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  await z.ctl.elegirMunicipio(Z(2)); // elegir explícitamente reintenta; sigue fallando
  assert.ok(z.vista.mensaje.includes("Zona 2"));
  assert.equal(z.vista.estados.camino_actual, "error_parcial");
});

test("H407 CA8: el municipio elegido se resalta y ningún tramo vecino se oculta", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  assert.equal(ultima(z.mapa.r.resaltados), Z(1));
  const ids = dibujada(z.mapa, "camino_actual").features.map((f) => f.id);
  assert.ok(ids.some((id) => id.startsWith(`${Z(1)}:`)) && ids.some((id) => id.startsWith(`${Z(2)}:`)));
  assert.equal(z.mapa.presentes.get("camino_actual"), true);
});

test("H407: volver a España quita las capas por zona y anula lo que carga", async () => {
  const z = controladorZona({ retenidas: [rutaZ("camino_actual", 2)] });
  await z.ctl.iniciar();
  const eleccion = z.ctl.elegirMunicipio(Z(1));
  await esperarUnPoco();
  z.ctl.verEspana();
  z.soltar[rutaZ("camino_actual", 2)]();
  await eleccion;
  assert.equal(z.ctl.estado.capas.camino_actual.cargada, false);
  assert.equal(z.mapa.presentes.has("camino_actual"), false);
  assert.equal(z.vista.estados.camino_actual, "sin_municipio");
  assert.equal(z.ctl.estado.zonaCargada.size, 0);
});

test("H407: mapa.js avisa una vez por movimiento terminado y da el encuadre visible", () => {
  let avisos = 0;
  const { m } = mapaReal({ alTerminarMovimiento: () => (avisos += 1) });
  assert.equal(typeof m.eventos.moveend, "function");
  m.eventos.moveend();
  assert.equal(avisos, 1);
  const { mapa, m: otro } = mapaReal();
  assert.equal(mapa.encuadreActual(), null, "sin vista todavía");
  otro.getBounds = () => ({ getWest: () => -3.5, getSouth: () => 40, getEast: () => -3.3, getNorth: () => 40.2 });
  assert.deepEqual(mapa.encuadreActual(), [-3.5, 40, -3.3, 40.2]);
});

// --- Historia #408: modo recorrer ---------------------------------------------------------
// Fixtures sintéticas en EPSG:4326 alrededor de (-3.40, 40.10). Los metros se pasan a grados con
// la misma proyección plana que usa el visor; la tolerancia de 1 m se cumple de sobra.
const recorrerMod = await importar("recorrer.js");
const { distanciaAVias, dentroDelAmbito, mensajeRecorrer, evaluarPosicion, crearRecorrido } = recorrerMod;
const RC = CONFIG.recorrer;
const LAT0 = 40.1005;
const M_LAT = 111_320;
const mLon = (lat) => M_LAT * Math.cos((lat * Math.PI) / 180);
const dLon = (m, lat = LAT0) => m / mLon(lat);
const dLat = (m) => m / M_LAT;
const caja = (oeste, sur, este, norte) => [[[oeste, sur], [este, sur], [este, norte], [oeste, norte], [oeste, sur]]];
const VIA_A_ESTE = -3.4;
const viaA = {
  type: "Feature",
  id: "28043:1",
  properties: { nombre: "Cañada Real Galiana" },
  geometry: { type: "Polygon", coordinates: caja(-3.401, 40.1, VIA_A_ESTE, 40.101) },
};
const viaB = {
  type: "Feature",
  id: "28043:2",
  properties: { nombre: "Vereda del Pozo" },
  geometry: { type: "Polygon", coordinates: caja(VIA_A_ESTE + dLon(45), 40.1, VIA_A_ESTE + dLon(130), 40.101) },
};
const COLECCION_VIAS = { type: "FeatureCollection", features: [viaA, viaB] };
const MUNICIPIOS_R = [{ ine: "28043", nombre: "X", bbox: [-3.5, 40.0, -3.3, 40.2] }];
const UMBRALES = { cercaM: RC.cercaM, margenAmbitoM: RC.margenAmbitoM };
const TEXTOS_R = { ...RC.textos, precisionBajaM: RC.precisionBajaM };
const posicion = (lon, lat, accuracy = 10) => ({ coords: { longitude: lon, latitude: lat, accuracy } });
const textosVistaR = { ...CONFIG.textos, recorrerBoton: RC.textos.boton, recorrerBotonActivo: RC.textos.botonActivo };

function geolocalizacionDoble() {
  const g = {
    llamadasWatch: 0,
    opciones: null,
    ok: null,
    error: null,
    clears: [],
    watchPosition(ok, error, opciones) {
      g.llamadasWatch += 1;
      g.ok = ok;
      g.error = error;
      g.opciones = opciones;
      return 41;
    },
    clearWatch(id) {
      g.clears.push(id);
    },
  };
  return g;
}

function recorridoDoble({ geo = geolocalizacionDoble(), vias = () => COLECCION_VIAS, geolocalizacion = geo } = {}) {
  const mapa = {
    posiciones: [],
    quitadas: 0,
    ponerPosicion: (lonlat, precision, centrar) => mapa.posiciones.push({ lonlat, precision, centrar }),
    quitarPosicion: () => (mapa.quitadas += 1),
    estilo: [], // historia #409: llamadas a ponerEstiloRecorrer y destacarViaRecorrer
    destacadas: [],
    ponerEstiloRecorrer: (capaId) => mapa.estilo.push(capaId),
    destacarViaRecorrer: (id) => mapa.destacadas.push(id),
  };
  const vista = {
    estado: [],
    mensajes: [],
    ponerRecorrer: (e) => vista.estado.push(e),
    mostrarRecorrer: (t) => vista.mensajes.push(t),
  };
  const r = crearRecorrido({ geolocalizacion, vias, municipios: () => MUNICIPIOS_R, mapa, vista, config: RC });
  return { geo, mapa, vista, r, ultimoMensaje: () => vista.mensajes.at(-1) };
}

function documentoRecorrer() {
  const doc = documentoFalso();
  doc.elementos.recorrer = new ElementoFalso("button");
  doc.elementos["recorrer-mensaje"] = new ElementoFalso("p");
  return doc;
}

test("H408 CA1: «Recorrer» llama a watchPosition una vez, muestra la búsqueda y cambia el botón", () => {
  const d = recorridoDoble();
  d.r.alternar();
  assert.equal(d.geo.llamadasWatch, 1);
  assert.equal(d.geo.opciones.enableHighAccuracy, true);
  assert.equal(d.ultimoMensaje(), "Buscando tu posición…");
  assert.deepEqual(d.vista.estado.at(-1), { activo: true, disponible: true });
  d.r.iniciar(); // pulsar otra vez estando activo no abre un segundo seguimiento
  assert.equal(d.geo.llamadasWatch, 1);
  const doc = documentoRecorrer();
  const vista = crearVista(doc, textosVistaR);
  vista.ponerRecorrer({ activo: true, disponible: true });
  // Historia #1126: «Seguir mi posición», para no confundirlo con la pestaña Recorre.
  assert.equal(doc.elementos.recorrer.textContent, "Dejar de seguir");
  assert.equal(doc.elementos.recorrer.getAttribute("aria-pressed"), "true");
  vista.ponerRecorrer({ activo: false, disponible: true });
  assert.equal(doc.elementos.recorrer.textContent, "Seguir mi posición");
});

test("H408 CA2: a 15 m de una vía, el mensaje nombra la más cercana", () => {
  const d = recorridoDoble();
  d.r.alternar();
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0));
  assert.equal(d.ultimoMensaje(), "Estás a 15 m de la Cañada Real Galiana.");
  // A 10 m de B y a 35 m de A: gana B.
  d.geo.ok(posicion(VIA_A_ESTE + dLon(35), LAT0));
  assert.equal(d.ultimoMensaje(), "Estás a 10 m de la Vereda del Pozo.");
});

test("H408 CA3: dentro de la geometría de una vía, «dentro de la franja»; con líneas, distancia < 1 m", () => {
  const d = recorridoDoble();
  d.r.alternar();
  d.geo.ok(posicion(VIA_A_ESTE - dLon(40), LAT0));
  assert.equal(d.ultimoMensaje(), "Estás dentro de la franja de la Cañada Real Galiana.");
  const linea = {
    type: "FeatureCollection",
    features: [{ type: "Feature", properties: { nombre: "Cordel L" }, geometry: { type: "LineString", coordinates: [[-3.41, LAT0], [-3.39, LAT0]] } }],
  };
  const medida = distanciaAVias([-3.4, LAT0 + dLat(0.5)], linea);
  assert.ok(medida.distancia < 1 && medida.dentro === false);
});

test("H408 CA4: a más de 100 m de toda vía pero dentro del ámbito, «lejos de cualquier vía»", () => {
  const d = recorridoDoble();
  d.r.alternar();
  d.geo.ok(posicion(-3.35, LAT0));
  assert.equal(d.ultimoMensaje(), "Estás lejos de cualquier vía pecuaria del mapa.");
  const cerca = evaluarPosicion({ punto: [-3.401 - dLon(99), LAT0], precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES);
  assert.equal(cerca.estado, "cerca");
  const lejos = evaluarPosicion({ punto: [-3.401 - dLon(105), LAT0], precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES);
  assert.equal(lejos.estado, "lejos");
});

test("H408 CA5: fuera del bbox de los municipios (más 500 m), «fuera de la zona» y sin distancia", () => {
  const d = recorridoDoble();
  d.r.alternar();
  d.geo.ok(posicion(-3.0, 40.1));
  assert.equal(d.ultimoMensaje(), "Estás fuera de la zona con datos del visor.");
  assert.equal(dentroDelAmbito([-3.5 - dLon(400, 40.1), 40.1], MUNICIPIOS_R, 500), true);
  assert.equal(dentroDelAmbito([-3.5 - dLon(600, 40.1), 40.1], MUNICIPIOS_R, 500), false);
  const r = evaluarPosicion({ punto: [-3.0, 40.1], precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES);
  assert.deepEqual(r, { estado: "fuera", precision: 5 });
});

test("H408 CA6: permiso denegado, mensaje de permiso, modo desactivado y se puede volver a pulsar", () => {
  const d = recorridoDoble();
  d.r.alternar();
  assert.doesNotThrow(() => d.geo.error({ code: 1 }));
  assert.equal(d.ultimoMensaje(), "Para ver tu posición, permite el acceso a la ubicación en el navegador.");
  assert.equal(d.r.estaActivo(), false);
  assert.deepEqual(d.vista.estado.at(-1), { activo: false, disponible: true });
  d.r.alternar();
  assert.equal(d.geo.llamadasWatch, 2);
  assert.equal(d.r.estaActivo(), true);
});

test("H408 CA6: un permiso denegado de forma síncrona no deja el modo activo", () => {
  const geo = geolocalizacionDoble();
  geo.watchPosition = (ok, error) => {
    error({ code: 1 });
    return 9;
  };
  const d = recorridoDoble({ geo });
  assert.doesNotThrow(() => d.r.alternar());
  assert.equal(d.r.estaActivo(), false);
  assert.equal(d.ultimoMensaje(), "Para ver tu posición, permite el acceso a la ubicación en el navegador.");
  assert.deepEqual(geo.clears, [9]);
});

test("H408 CA7: sin navigator.geolocation, botón desactivado, mensaje y sin errores", () => {
  const d = recorridoDoble({ geolocalizacion: null });
  assert.deepEqual(d.vista.estado.at(-1), { activo: false, disponible: false });
  assert.equal(d.ultimoMensaje(), "Este dispositivo no permite obtener la ubicación.");
  assert.doesNotThrow(() => d.r.alternar());
  assert.equal(d.r.estaActivo(), false);
  const doc = documentoRecorrer();
  crearVista(doc, textosVistaR).ponerRecorrer({ activo: false, disponible: false });
  assert.equal(doc.elementos.recorrer.getAttribute("disabled"), "");
});

test("H408 CA8: posición no disponible y tiempo agotado dan un mensaje y el seguimiento continúa", () => {
  const d = recorridoDoble();
  d.r.alternar();
  assert.doesNotThrow(() => d.geo.error({ code: 2 }));
  assert.match(d.ultimoMensaje(), /No se puede obtener tu posición/);
  assert.equal(d.r.estaActivo(), true);
  assert.doesNotThrow(() => d.geo.error({ code: 3 }));
  assert.match(d.ultimoMensaje(), /Tardamos en obtener tu posición/);
  assert.equal(d.r.estaActivo(), true);
  assert.deepEqual(d.geo.clears, []);
  assert.doesNotThrow(() => d.geo.error(undefined));
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0));
  assert.equal(d.ultimoMensaje(), "Estás a 15 m de la Cañada Real Galiana.");
});

test("H408 CA9: «Dejar de recorrer» llama a clearWatch con el id, quita todo y no procesa más posiciones", () => {
  const d = recorridoDoble();
  d.r.alternar();
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0));
  const antes = d.mapa.posiciones.length;
  d.r.alternar();
  assert.deepEqual(d.geo.clears, [41]);
  assert.equal(d.mapa.quitadas, 1);
  assert.equal(d.ultimoMensaje(), "");
  assert.equal(d.r.estaActivo(), false);
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0)); // llegada tardía
  assert.equal(d.mapa.posiciones.length, antes);
  assert.equal(d.ultimoMensaje(), "");
});

test("H408 CA10: punto y círculo de la precisión; precisión baja en el mensaje; sin recentrar a mano", () => {
  const d = recorridoDoble();
  d.r.alternar();
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0, 20));
  assert.equal(d.mapa.posiciones.at(-1).precision, 20);
  assert.equal(d.ultimoMensaje(), "Estás a 15 m de la Cañada Real Galiana.");
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0, 80));
  assert.equal(d.ultimoMensaje(), "Estás a 15 m de la Cañada Real Galiana. Precisión baja (±80 m).");
  assert.equal(d.mapa.posiciones[0].centrar, true);
  assert.equal(d.mapa.posiciones[1].centrar, false);

  const { reg, mapa, m } = mapaReal();
  class Marca {
    constructor(tipo, latlng, opciones) {
      Object.assign(this, { tipo, latlng, opciones });
    }
    addTo(mp) {
      mp.addLayer(this);
      return this;
    }
    setLatLng(l) {
      this.latlng = l;
      return this;
    }
    setRadius(r) {
      this.opciones = { ...this.opciones, radius: r };
      return this;
    }
  }
  globalThis.L.circleMarker = (l, o) => new Marca("punto", l, o);
  globalThis.L.circle = (l, o) => new Marca("circulo", l, o);
  m.getBounds = () => ({ contains: () => false });
  m.panTo = (l) => {
    m.centradoEn = l;
  };
  mapa.ponerPosicion([-3.4, 40.1], 20, true);
  const dibujadas = [...m.presentes].filter((c) => c instanceof Marca);
  assert.deepEqual(dibujadas.map((c) => c.tipo).sort(), ["circulo", "punto"]);
  assert.equal(dibujadas.find((c) => c.tipo === "circulo").opciones.radius, 20);
  assert.deepEqual(m.centradoEn, [40.1, -3.4]);
  m.centradoEn = null;
  m.eventos.dragstart(); // la persona mueve el mapa a mano
  mapa.ponerPosicion([-3.41, 40.1], 20, true);
  assert.equal(m.centradoEn, null, "no se recentra tras mover el mapa");
  mapa.quitarPosicion();
  assert.equal([...m.presentes].filter((c) => c instanceof Marca).length, 0);
  assert.notEqual(reg.panes["pc-posicion"], undefined);
});

test("H408 CA11: ninguna API de red, almacenamiento, historial o cookie recibe la posición", () => {
  const llamadas = [];
  const espia = (nombre) => (...args) => llamadas.push([nombre, args]);
  const guardados = {};
  const poner = (nombre, valor) => {
    guardados[nombre] = Object.getOwnPropertyDescriptor(globalThis, nombre);
    Object.defineProperty(globalThis, nombre, { value: valor, configurable: true, writable: true });
  };
  const almacen = (n) =>
    new Proxy({}, {
      get: (_, p) => espia(`${n}.${String(p)}`),
      set: () => {
        llamadas.push([`${n}.set`]);
        return true;
      },
    });
  poner("fetch", espia("fetch"));
  poner("XMLHttpRequest", function XHR() {
    llamadas.push(["XMLHttpRequest"]);
  });
  poner("navigator", { sendBeacon: espia("sendBeacon") });
  poner("localStorage", almacen("localStorage"));
  poner("sessionStorage", almacen("sessionStorage"));
  poner("history", { pushState: espia("pushState"), replaceState: espia("replaceState") });
  poner("document", {
    get cookie() {
      llamadas.push(["cookie.get"]);
      return "";
    },
    set cookie(_v) {
      llamadas.push(["cookie.set"]);
    },
  });
  try {
    const doc = documentoRecorrer();
    const vista = crearVista(doc, textosVistaR);
    const d = recorridoDoble();
    const r = crearRecorrido({ geolocalizacion: d.geo, vias: () => COLECCION_VIAS, municipios: () => MUNICIPIOS_R, mapa: d.mapa, vista, config: RC });
    r.alternar();
    for (let i = 0; i < 4; i += 1) d.geo.ok(posicion(VIA_A_ESTE + dLon(15 + i), LAT0, 12));
    r.alternar();
    assert.deepEqual(llamadas, []);
  } finally {
    for (const [nombre, descriptor] of Object.entries(guardados)) {
      if (descriptor) Object.defineProperty(globalThis, nombre, descriptor);
      else delete globalThis[nombre];
    }
  }
});

test("H408 CA11: la posición y la distancia solo aparecen en el mensaje y el mapa", () => {
  const doc = documentoRecorrer();
  const vista = crearVista(doc, textosVistaR);
  const d = recorridoDoble();
  const r = crearRecorrido({ geolocalizacion: d.geo, vias: () => COLECCION_VIAS, municipios: () => MUNICIPIOS_R, mapa: d.mapa, vista, config: RC });
  r.alternar();
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0, 12));
  assert.equal(doc.elementos["recorrer-mensaje"].textContent, "Estás a 15 m de la Cañada Real Galiana.");
  for (const [id, e] of Object.entries(doc.elementos)) {
    if (id === "recorrer-mensaje") continue;
    assert.doesNotMatch(JSON.stringify([e.textContent, e.atributos ?? {}, e.dataset]), /15 m|-3\.4|40\.10/, id);
  }
  const fuente = readFileSync(join(VISOR_DIR, "recorrer.js"), "utf8");
  for (const prohibido of ["fetch", "XMLHttpRequest", "sendBeacon", "localStorage", "sessionStorage", "pushState", "replaceState", "cookie", "document", "alCambiarEnlace", "console."]) {
    assert.ok(!fuente.includes(prohibido), `recorrer.js no debe mencionar ${prohibido}`);
  }
});

test("H408 CA12: distancias punto-línea, punto-polígono (dentro y fuera), huecos y multipolígonos", () => {
  const lineaFc = (coords) => ({ type: "FeatureCollection", features: [{ type: "Feature", properties: { nombre: "L" }, geometry: { type: "LineString", coordinates: coords } }] });
  const l = distanciaAVias([-3.4, LAT0 + dLat(30)], lineaFc([[-3.41, LAT0], [-3.39, LAT0]]));
  assert.ok(Math.abs(l.distancia - 30) < 1 && !l.dentro);
  const e = distanciaAVias([-3.39 + dLon(40), LAT0], lineaFc([[-3.41, LAT0], [-3.39, LAT0]]));
  assert.ok(Math.abs(e.distancia - 40) < 1, "más allá del extremo: distancia al extremo");
  const dentro = distanciaAVias([-3.4005, LAT0], COLECCION_VIAS);
  assert.deepEqual([dentro.dentro, dentro.distancia], [true, 0]);
  const fuera = distanciaAVias([VIA_A_ESTE + dLon(15), LAT0], { features: [viaA] });
  assert.ok(Math.abs(fuera.distancia - 15) < 1 && !fuera.dentro);
  // Polígono con hueco: dentro del hueco está fuera, a la distancia del borde del hueco.
  const hueco = {
    type: "Feature",
    properties: { nombre: "H" },
    geometry: { type: "Polygon", coordinates: [...caja(-3.4, 40.1, -3.39, 40.102), ...caja(-3.396, 40.1005, -3.394, 40.1015)] },
  };
  const centro = distanciaAVias([-3.395, 40.101], { features: [hueco] });
  assert.equal(centro.dentro, false);
  assert.ok(Math.abs(centro.distancia - 0.0005 * M_LAT) < 1);
  assert.equal(distanciaAVias([-3.3985, 40.1005], { features: [hueco] }).dentro, true);
  // Multipolígono: gana el trozo más cercano.
  const multi = { type: "Feature", properties: { nombre: "M" }, geometry: { type: "MultiPolygon", coordinates: [caja(-3.3, 40.0, -3.29, 40.01), caja(-3.4, 40.1, -3.399, 40.101)] } };
  const m = distanciaAVias([-3.399 + dLon(12), LAT0], { features: [multi] });
  assert.ok(Math.abs(m.distancia - 12) < 1);
  // Capa vacía o ausente: ninguna vía propuesta y mensaje de «lejos».
  assert.equal(distanciaAVias([-3.4, LAT0], { features: [] }), null);
  assert.equal(distanciaAVias([-3.4, LAT0], null), null);
  const vacia = evaluarPosicion({ punto: [-3.4, LAT0], precision: 5 }, [{ features: [] }], MUNICIPIOS_R, UMBRALES);
  assert.equal(mensajeRecorrer(vacia, TEXTOS_R), "Estás lejos de cualquier vía pecuaria del mapa.");
  const sin = evaluarPosicion({ punto: [VIA_A_ESTE + dLon(20), LAT0], precision: 5 }, [{ features: [{ ...viaA, properties: {} }] }], MUNICIPIOS_R, UMBRALES);
  assert.equal(mensajeRecorrer(sin, TEXTOS_R), "Estás a 20 m de la vía pecuaria.");
});

test("H408 CA13: la distancia solo mira las vías pecuarias cargadas; nunca otras capas", async () => {
  const { ctl } = await iniciado();
  const vias = ctl.estado.datos.vias_pecuarias;
  assert.ok(vias.features.length > 0);
  // #1147: el controlador sabe si se sigue y qué vía está cerca, pero nunca toca la posición.
  assert.doesNotMatch(readFileSync(join(VISOR_DIR, "controlador.js"), "utf8"), /recorrer\.js|geolocation|watchPosition|latitude|longitude|coords/);
  const consultadas = [];
  const d = recorridoDoble({
    vias: () => {
      consultadas.push("vias_pecuarias");
      return vias;
    },
  });
  d.r.alternar();
  d.geo.ok(posicion(-3.4, LAT0));
  assert.deepEqual([...new Set(consultadas)], ["vias_pecuarias"]);
  const sinCargar = recorridoDoble({ vias: () => null });
  sinCargar.r.alternar();
  sinCargar.geo.ok(posicion(-3.4, LAT0));
  assert.equal(sinCargar.ultimoMensaje(), "Las vías pecuarias aún se están cargando.");
});

test("H408 CA14: el modo recorrer no añade URLs ni `connect-src`", () => {
  const html = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "index.html"), "utf8");
  assert.ok(!/connect-src|Content-Security-Policy/i.test(html));
  assert.doesNotMatch(readFileSync(join(VISOR_DIR, "recorrer.js"), "utf8"), /https?:\/\//);
  assert.doesNotMatch(JSON.stringify(RC), /https?:\/\//);
});

test("H408 unidad: redondeo de metros y mensaje de precisión", () => {
  assert.equal(recorrerMod.redondearMetros(0.2), 1);
  assert.equal(recorrerMod.redondearMetros(14.6), 15);
  assert.equal(recorrerMod.redondearMetros(102.4), 100);
  assert.equal(recorrerMod.redondearMetros(103), 105);
  assert.equal(mensajeRecorrer({ estado: "buscando" }, TEXTOS_R), "Buscando tu posición…");
  assert.equal(mensajeRecorrer({ estado: "lejos", precision: 51 }, TEXTOS_R), "Estás lejos de cualquier vía pecuaria del mapa. Precisión baja (±51 m).");
  assert.equal(mensajeRecorrer({ estado: "lejos", precision: 50 }, TEXTOS_R), "Estás lejos de cualquier vía pecuaria del mapa.");
});

// --- Historia #412: GPX de un tramo, generado en el navegador -------------------------------------
const gpxMod = await importar("gpx.js");
const { crearGpx, procedenciaUtil, escaparXml, nombreFichero, segmentosDe, ErrorGpx } = gpxMod;
const PROC_412 = {
  atribucion: "CC BY 4.0 Comunidad de Madrid",
  fecha_descarga: "2026-11-26",
  fuente: "idem",
  licencia: "CC BY 4.0 Comunidad de Madrid",
  redistribucion: "publicable",
};
const FECHA_412 = "2026-11-30";
const LINEA_412 = { type: "LineString", coordinates: [[-3.4, 40.1], [-3.39, 40.11]] };
const via412 = (propiedades = {}, geometry = LINEA_412) => ({
  type: "Feature",
  id: "via-1",
  properties: { nombre: "Cañada Real", tipo: "Cañada", fecha_dato: "2026-11-26", procedencia: { fuente: "idem" }, ...propiedades },
  geometry,
});
const generar412 = (feature, extra = {}) =>
  crearGpx({ capaId: "vias_pecuarias", municipio: "28043", id: "via-1", feature, procedencia: PROC_412, fecha: FECHA_412, ...extra });
const codigo412 = (f) => {
  try {
    f();
  } catch (e) {
    assert.ok(e instanceof ErrorGpx, String(e));
    return e;
  }
  assert.fail("debía lanzar ErrorGpx");
};

// Controlador con `gpx` inyectado: cuenta las peticiones y las entregas.
async function iniciado412({ procedencia = PROC_412, sinProcedencia = false } = {}) {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  vista.gpxVisible = false;
  vista.ponerGpx = (v) => {
    vista.gpxVisible = v;
  };
  const pedidas = [];
  const entregas = [];
  const cargarJson = async (ruta) => {
    pedidas.push(ruta);
    if (ruta.endsWith(".procedencia.json")) {
      if (sinProcedencia) throw new Error("HTTP 404");
      return procedencia;
    }
    return cargarJsonFixture(ruta);
  };
  const ctl = crearControlador({
    mapa,
    cargarJson,
    vista,
    config: CONFIG_HEREDADA,
    gpx: { crear: crearGpx, procedenciaUtil, hoy: () => FECHA_412, entregar: (n, x) => entregas.push({ n, x }) },
  });
  await ctl.iniciar();
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  return { mapa, vista, ctl, pedidas, entregas };
}
const asentar412 = () => new Promise((r) => setTimeout(r, 5));

test("H412 CA1: «Descargar GPX» entrega un GPX 1.1 con trk/trkseg/trkpt y sin peticiones nuevas", async () => {
  const { mapa, vista, ctl, pedidas, entregas } = await iniciado412();
  pulsar(mapa, "vias_pecuarias", 0);
  await asentar412();
  assert.equal(vista.gpxVisible, true);
  const antes = pedidas.length;
  assert.equal(ctl.descargarGpx(), true);
  assert.equal(pedidas.length, antes, "pulsar el botón no pide nada");
  assert.equal(entregas.length, 1);
  const { x, n } = entregas[0];
  assert.match(x, /^<\?xml version="1.0" encoding="UTF-8"\?>\n<gpx version="1.1" /);
  assert.match(x, /<trk>[\s\S]*<trkseg>\s*<trkpt lat="\d+\.\d{6}" lon="-\d+\.\d{6}" \/>/);
  assert.match(n, /^paso-comun_vias_pecuarias_99001_[A-Za-z0-9_-]+\.gpx$/);
  for (const capa of CONFIG.gpx.capas) assert.ok(Object.hasOwn(gpxMod.PROPIEDADES_PERMITIDAS, capa), capa);
});

test("H412 CA2: metadata lleva nombre, creador, aviso literal, fecha y fuente, licencia y atribución", () => {
  const { xml } = generar412(via412());
  const meta = xml.slice(xml.indexOf("<metadata>"), xml.indexOf("</metadata>"));
  assert.match(meta, /<name>Paso Común — Vías pecuarias — Cañada Real<\/name>/);
  assert.match(xml, /creator="Paso Común"/);
  assert.ok(meta.includes("no son un dictamen ni un deslinde"));
  assert.ok(meta.includes(gpxMod.GPX_AVISO));
  assert.ok(meta.includes("<time>2026-11-30T00:00:00Z</time>"));
  assert.ok(meta.includes("Generado el 2026-11-30"));
  assert.ok(meta.includes("fuente idem; licencia CC BY 4.0 Comunidad de Madrid; atribución: CC BY 4.0 Comunidad de Madrid"));
  assert.equal(CONFIG.gpx.textos.aviso, gpxMod.GPX_AVISO);
});

test("H412 CA3: una propiedad fuera de la lista blanca o de titularidad no genera nada ni se repite", async () => {
  for (const extra of [{ secreto_xyz: "valor-raro" }, { titular: "valor-raro" }, { nombre: "Ref 12345A12345678" }]) {
    const e = codigo412(() => generar412(via412(extra)));
    assert.ok(["propiedad", "titularidad"].includes(e.codigo));
    assert.ok(!e.message.includes("raro") && !e.message.includes("12345"));
  }
  codigo412(() => generar412(via412({ procedencia: { propietario: "x" } })));
  // En el controlador: el fallo es genérico y no se entrega nada.
  const { mapa, vista, ctl, entregas } = await iniciado412();
  pulsar(mapa, "vias_pecuarias", 0);
  await asentar412();
  const primera = ctl.estado.datos.vias_pecuarias.features[0];
  primera.properties = { ...primera.properties, owner_secreto: "valor-raro" };
  assert.equal(ctl.descargarGpx(), false);
  assert.equal(entregas.length, 0);
  assert.equal(vista.mensaje, CONFIG.gpx.textos.fallo);
  assert.ok(!vista.mensaje.includes("raro"));
});

test("H412 CA4: sin procedencia o no redistribuible, el botón no aparece", async () => {
  assert.equal(procedenciaUtil({ ...PROC_412, redistribucion: "solo_uso_interno" }), null);
  assert.equal(procedenciaUtil({ ...PROC_412, licencia: "" }), null);
  assert.equal(procedenciaUtil(null), null);
  assert.equal(procedenciaUtil({ ...PROC_412, atribucion: ["A", "B"] }).atribucion.length, 2);
  codigo412(() => generar412(via412(), { procedencia: { ...PROC_412, redistribucion: "solo_uso_interno" } }));
  for (const opciones of [{ sinProcedencia: true }, { procedencia: { ...PROC_412, redistribucion: "solo_uso_interno" } }]) {
    const { mapa, vista } = await iniciado412(opciones);
    pulsar(mapa, "vias_pecuarias", 0);
    await asentar412();
    assert.equal(vista.gpxVisible, false);
  }
});

test("H412 CA5: una línea por trkseg; sin geometría no se descarga y se avisa", async () => {
  const multi = { type: "MultiLineString", coordinates: [[[-3.4, 40.1], [-3.39, 40.1]], [[-3.38, 40.1], [-3.37, 40.1]]] };
  assert.equal((generar412(via412({}, multi)).xml.match(/<trkseg>/g) ?? []).length, 2);
  const poligono = { type: "Polygon", coordinates: [[[-3.4, 40.1], [-3.39, 40.1], [-3.39, 40.11], [-3.4, 40.1]]] };
  assert.equal((generar412(via412({}, poligono)).xml.match(/<trkseg>/g) ?? []).length, 1);
  for (const vacia of [null, { type: "LineString", coordinates: [] }, { type: "MultiLineString", coordinates: [[]] }]) {
    assert.equal(codigo412(() => generar412(via412({}, vacia))).codigo, "vacia");
  }
  assert.equal(codigo412(() => segmentosDe({ type: "LineString", coordinates: [[200, 0], [1, 1]] })).codigo, "geometria");
  assert.equal(codigo412(() => segmentosDe({ type: "Point", coordinates: [1, 1] })).codigo, "geometria");
  const { mapa, vista, ctl, entregas } = await iniciado412();
  pulsar(mapa, "vias_pecuarias", 0);
  await asentar412();
  ctl.estado.datos.vias_pecuarias.features[0].geometry = { type: "LineString", coordinates: [] };
  assert.equal(ctl.descargarGpx(), false);
  assert.equal(entregas.length, 0);
  assert.equal(vista.mensaje, CONFIG.gpx.textos.vacio);
});

test("H412 CA6: el nombre del fichero es seguro y el XML escapa todo texto", () => {
  assert.equal(nombreFichero("vias_pecuarias", "28043", "../a b/<x>"), "paso-comun_vias_pecuarias_28043_a-b-x.gpx");
  assert.equal(nombreFichero("camino_actual", "28043", "///"), "paso-comun_camino_actual_28043_tramo.gpx");
  assert.equal(escaparXml(`<a href="x">&'\u0001`), "&lt;a href=&quot;x&quot;&gt;&amp;&apos;");
  const { xml } = generar412(via412({ nombre: `Vía <b>"&'` }));
  assert.ok(xml.includes("Vía &lt;b&gt;&quot;&amp;&apos;"));
  assert.ok(!xml.includes("<b>"));
});

test("H412 CA7: botón accesible junto al aviso, sin innerHTML, con el objetivo táctil de .pc-boton", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, { ...CONFIG.textos, gpxBoton: CONFIG.gpx.textos.boton, gpxAviso: CONFIG.gpx.textos.aviso });
  const pulsaciones = [];
  vista.conectar({ alDescargarGpx: () => pulsaciones.push(1) });
  vista.abrirFicha({ tipo: "trazado", capaId: "vias_pecuarias", id: "x", nombreCapa: "Vía", ficha: { titulo: "T", fuente: "F", nombre: "N" }, atribucion: "A" });
  const bloque = hijos(doc.elementos["ficha-cuerpo"]).find((n) => n.className === "pc-ficha__gpx");
  assert.equal(bloque.getAttribute("hidden"), "", "oculto hasta que el controlador lo muestra");
  vista.ponerGpx(true);
  assert.equal(bloque.getAttribute("hidden"), null);
  const [boton, aviso] = bloque.children;
  assert.equal(boton.tagName, "button");
  assert.equal(boton.getAttribute("type"), "button");
  assert.equal(boton.textContent, "Descargar GPX");
  assert.equal(boton.getAttribute("aria-describedby"), aviso.getAttribute("id"));
  assert.ok(aviso.textContent.includes("no son un dictamen ni un deslinde"));
  boton.disparar("click");
  assert.equal(pulsaciones.length, 1);
  vista.ponerGpx(false);
  assert.equal(bloque.getAttribute("hidden"), "");
});

test("H412 CA8: con la misma fecha, el GPX sale idéntico byte a byte", () => {
  const a = generar412(via412());
  const b = generar412(via412());
  assert.equal(a.xml, b.xml);
  assert.notEqual(generar412(via412(), { fecha: "2026-12-01" }).xml, a.xml);
  codigo412(() => generar412(via412(), { fecha: "30/11/2026" }));
});

test("H412 unidad: indicios y tramos usan solo su ficha; capas fuera de la lista no se generan", () => {
  const indicio = {
    type: "Feature",
    id: "4bb7d47423d242f7",
    properties: { etiqueta: "Trazado en una fuente y no en otra", texto: "Texto.", aviso: "Esto no es un dictamen.", confianza: "alta", criterio: "c", descripcion_criterio: "d", evidencia: [{ fuente: "idem", url: "https://x.test/?bbox=1" }], tipo: "t" },
    geometry: LINEA_412,
  };
  const { xml } = generar412(indicio, { capaId: "discrepancias" });
  assert.ok(xml.includes("Confianza: alta."));
  assert.ok(xml.includes("<name>Trazado en una fuente y no en otra</name>"));
  codigo412(() => generar412(indicio, { capaId: "montes_utilidad_publica" }));
  codigo412(() => generar412({ ...indicio, properties: { ...indicio.properties, confianza: "x" } }, { capaId: "discrepancias" }));
});

test("H456 CA8: el GPX de un indicio admite imagenes_comparacion y estado_juridico y no los exporta", () => {
  const base = {
    type: "Feature",
    id: "4bb7d47423d242f7",
    properties: { etiqueta: "Trazado en una fuente y no en otra", texto: "Texto.", aviso: "Esto no es un dictamen.", confianza: "alta", criterio: "c", descripcion_criterio: "d", evidencia: [{ fuente: "idem", url: "https://x.test/?bbox=1" }], tipo: "t" },
    geometry: LINEA_412,
  };
  const bloque = {
    aviso: "Este tramo no ha sido revisado por una persona. Las imágenes MARCA456AVISO.",
    ventanas: [
      {
        ancho_px: 448,
        alto_px: 448,
        trazo_px: [[[10.5, 20.5], [30.5, 40.5]]],
        imagenes: [{ url: "https://www.ign.es/wms/pnoa-historico?LAYERS=AMS_1956-1957", franja: "1956-1957", periodo: "1956-1957", resolucion_m: 0.5, atribucion: "Obra derivada de Orto-AMS MARCA456", texto_alternativo: "Ortofoto de 1956-1957 con el tramo por comprobar marcado" }],
        omitidas: [{ franja: "reciente", texto: "sin cobertura de ese vuelo" }],
      },
    ],
    no_disponible: null,
  };
  const con = { ...base, properties: { ...base.properties, imagenes_comparacion: bloque, estado_juridico: [{ via: "v", estado: "sin_datos", texto: "MARCA456 estado", actos: [] }] } };
  const sin = generar412(base, { capaId: "discrepancias" });
  const conBloque = generar412(con, { capaId: "discrepancias" });
  assert.equal(conBloque.xml, sin.xml);
  for (const marca of ["MARCA456", "pnoa-historico", "MARCA456AVISO", "trazo_px"]) {
    assert.ok(!conBloque.xml.includes(marca), marca);
  }
});

test("H459 CA13: el GPX de un tramo admite indicio, ids_anteriores y tramo y no los exporta", () => {
  const base = {
    type: "Feature",
    id: "1111111111111111",
    properties: { etiqueta: "Cobertura parcial entre fuentes", texto: "Texto.", aviso: "Esto no es un dictamen.", confianza: "alta", criterio: "c", descripcion_criterio: "d", evidencia: [{ fuente: "idem", url: "https://x.test/?bbox=1" }], tipo: "t" },
    geometry: LINEA_412,
  };
  const tramo = {
    estado: "con_eje",
    via: "vp-2804303",
    km_inicio: 3.2,
    km_fin: 3.9,
    longitud_m: 700,
    muy_corto: false,
    rotulo: "km 3,2–3,9 · Cobertura parcial entre fuentes · MARCA459",
    aviso: "Los km MARCA459 son orientativos.",
  };
  const con = { ...base, properties: { ...base.properties, indicio: "0123456789abcdef", ids_anteriores: ["0123456789abcdef"], tramo } };
  const sin = generar412(base, { capaId: "discrepancias" });
  const conBloque = generar412(con, { capaId: "discrepancias" });
  assert.equal(conBloque.xml, sin.xml);
  for (const marca of ["MARCA459", "ids_anteriores", "0123456789abcdef", "vp-2804303"]) {
    assert.ok(!conBloque.xml.includes(marca), marca);
  }
  // Ninguna otra clave nueva pasa.
  const otra = { ...base, properties: { ...base.properties, km: 3 } };
  assert.throws(() => generar412(otra, { capaId: "discrepancias" }));
});

// --- Historia #410: aviso de seguridad y respeto del modo recorrer ------------------------
const avisoMod = await importar("recorrer-aviso.js");
const { crearAvisoRecorrer, AVISO_RECORRER_TEXTOS, AVISO_RECORRER_ROTULOS, CLAVE_VISTO } = avisoMod;
const SITE_DIR = join(FIXTURES, "..", "..", "..", "..", "site");
const HTML_VISOR = readFileSync(join(SITE_DIR, "index.html"), "utf8");

function almacenDoble({ falla = false } = {}) {
  const a = {
    datos: {},
    getItem: (k) => {
      if (falla) throw new Error("bloqueado");
      return a.datos[k] ?? null;
    },
    setItem: (k, v) => {
      if (falla) throw new Error("bloqueado");
      a.datos[k] = String(v);
    },
  };
  return a;
}

function avisoDoble({ almacen = almacenDoble(), puede = false } = {}) {
  const vista = {
    abiertas: [],
    cierres: 0,
    mostrarAvisoRecorrer: (m) => vista.abiertas.push(m),
    ocultarAvisoRecorrer: () => (vista.cierres += 1),
  };
  const enviados = [];
  const a = crearAvisoRecorrer({ almacen: () => almacen, vista, puedeAvisar: () => puede, abrirAviso: () => enviados.push("abrir") });
  return { a, vista, almacen, enviados };
}

test("H410 CA1: la primera vez se muestra el aviso y la ubicación no se pide hasta «Entendido»", () => {
  const d = avisoDoble();
  const geo = geolocalizacionDoble();
  const r = recorridoDoble({ geo }).r;
  d.a.antesDeRecorrer(() => r.iniciar());
  assert.equal(d.vista.abiertas.length, 1);
  assert.equal(geo.llamadasWatch, 0, "sin «Entendido» no hay llamada a la geolocalización");
  d.a.cerrar(); // cerrar sin entender tampoco la pide ni guarda «visto»
  assert.equal(geo.llamadasWatch, 0);
  assert.equal(d.a.visto(), false);
  d.a.antesDeRecorrer(() => r.iniciar());
  d.a.entender();
  assert.equal(geo.llamadasWatch, 1);
  assert.equal(d.almacen.datos[CLAVE_VISTO], "1");
  // Aperturas siguientes (otra instancia, como en una sesión nueva): el aviso no sale solo.
  const d2 = avisoDoble({ almacen: d.almacen });
  const geo2 = geolocalizacionDoble();
  d2.a.antesDeRecorrer(() => recorridoDoble({ geo: geo2 }).r.iniciar());
  assert.equal(d2.vista.abiertas.length, 0);
  assert.equal(geo2.llamadasWatch, 1, "la ubicación se pide por la acción de pulsar «Recorrer»");
});

test("H410 CA2: el control «Aviso de respeto» está siempre visible, con etiqueta, y gestiona el foco", () => {
  assert.match(HTML_VISOR, /id="recorrer-aviso-control"[^>]*>Aviso de respeto</);
  assert.equal(AVISO_RECORRER_ROTULOS.control, "Aviso de respeto");
  assert.match(HTML_VISOR, /id="recorrer-aviso"[^>]*role="dialog"[^>]*aria-modal="true"[^>]*aria-labelledby="recorrer-aviso-titulo"/);
  assert.match(HTML_VISOR, /<button type="button"[^>]*id="recorrer-aviso-cerrar"[^>]*aria-label=/);
  const d = avisoDoble();
  d.a.antesDeRecorrer(() => {});
  d.a.entender();
  d.a.abrir(); // releerlo no marca nada ni activa nada
  assert.equal(d.vista.abiertas.length, 2);
  // Vista: foco al título al abrir y de vuelta al control al cerrar; Tab circula dentro.
  const doc = documentoFalso();
  const ids = ["recorrer-aviso", "recorrer-aviso-titulo", "recorrer-aviso-cuerpo", "recorrer-aviso-enlace", "recorrer-aviso-entendido", "recorrer-aviso-cerrar", "recorrer-aviso-control"];
  const enfocados = [];
  for (const id of ids) {
    const e = new ElementoFalso(id.endsWith("titulo") ? "h2" : "button");
    e.focus = () => {
      enfocados.push(id);
      doc.activeElement = e;
    };
    doc.elementos[id] = e;
  }
  doc.elementos["recorrer-aviso"].setAttribute("hidden", "");
  doc.elementos["recorrer-aviso-enlace"].setAttribute("hidden", "");
  doc.activeElement = doc.elementos["recorrer-aviso-control"];
  const vista = crearVista(doc, textosVistaR);
  vista.mostrarAvisoRecorrer({ ...AVISO_RECORRER_TEXTOS, conEnlace: false, rotulos: AVISO_RECORRER_ROTULOS });
  assert.equal(doc.elementos["recorrer-aviso"].getAttribute("hidden"), null);
  assert.equal(enfocados.at(-1), "recorrer-aviso-titulo");
  assert.equal(doc.elementos["recorrer-aviso-cuerpo"].children.length, 3);
  let prevenido = 0;
  const tab = (shiftKey) => vista.teclaAvisoRecorrer({ key: "Tab", shiftKey, preventDefault: () => (prevenido += 1) });
  doc.activeElement = doc.elementos["recorrer-aviso-entendido"];
  tab(false);
  assert.equal(enfocados.at(-1), "recorrer-aviso-cerrar", "Tab desde el último vuelve al primero");
  tab(true);
  assert.equal(enfocados.at(-1), "recorrer-aviso-entendido");
  assert.equal(prevenido, 2);
  vista.ocultarAvisoRecorrer();
  assert.equal(doc.elementos["recorrer-aviso"].getAttribute("hidden"), "");
  assert.equal(enfocados.at(-1), "recorrer-aviso-control");
});

test("H410 CA3: el texto es el aprobado y no contiene palabras vetadas ni «denuncia»", () => {
  assert.equal(AVISO_RECORRER_TEXTOS.titulo, "Antes de salir");
  assert.deepEqual([...AVISO_RECORRER_TEXTOS.parrafos], [
    "Que un trazado figure en el mapa no da permiso para entrar en una finca. Si hay una puerta, una valla o un cercado, no los abras ni los saltes.",
    "Si parece que no se puede pasar, anota dónde y cuándo y haz una foto desde donde puedas estar. No discutas con nadie.",
    "El mapa es orientativo: lo que ves está por comprobar, y tu posición puede fallar varios metros.",
  ]);
  assert.equal(AVISO_RECORRER_TEXTOS.enlaceAviso, "¿No has podido pasar? Envía un aviso");
  assert.match(avisoMod.AVISO_RECORRER_VALIDACION.fecha, /^\d{4}-\d{2}-\d{2}$/);
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  const norm = (t) => t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
  const todo = norm(JSON.stringify([AVISO_RECORRER_TEXTOS, AVISO_RECORRER_ROTULOS]));
  for (const palabra of [...vetadas, "denuncia"]) {
    assert.ok(!todo.includes(norm(palabra)), `palabra vetada: ${palabra}`);
  }
});

test("H410 CA4: con avisos cerrados el aviso no lleva enlace ni botón de avisos", () => {
  assert.equal(CONFIG.avisos.receptor, null);
  const d = avisoDoble({ puede: false });
  d.a.abrir();
  assert.equal(d.vista.abiertas[0].conEnlace, false);
  d.a.enviarAviso();
  assert.deepEqual(d.enviados, [], "sin enlace, no hay camino al formulario");
  const doc = documentoFalso();
  for (const id of ["recorrer-aviso", "recorrer-aviso-titulo", "recorrer-aviso-cuerpo", "recorrer-aviso-enlace", "recorrer-aviso-entendido", "recorrer-aviso-cerrar"]) {
    doc.elementos[id] = new ElementoFalso("div");
  }
  crearVista(doc, textosVistaR).mostrarAvisoRecorrer({ ...AVISO_RECORRER_TEXTOS, conEnlace: false, rotulos: AVISO_RECORRER_ROTULOS });
  assert.equal(doc.elementos["recorrer-aviso-enlace"].getAttribute("hidden"), "");
  assert.match(HTML_VISOR, /id="recorrer-aviso-enlace"[^>]*hidden/, "oculto en el marcado");
});

test("H410 CA5: con avisos abiertos y un tramo publicado elegido, el aviso enlaza con el formulario", async () => {
  const d = avisoDoble({ puede: true });
  d.a.abrir();
  assert.equal(d.vista.abiertas[0].conEnlace, true);
  d.a.enviarAviso();
  assert.deepEqual(d.enviados, ["abrir"]);
  assert.equal(d.a.estaAbierto(), false, "el aviso se cierra al ir al formulario");
  // Sin tramo avisable (no publicado o sin selección), no hay enlace.
  const sin = avisoDoble({ puede: false });
  sin.a.abrir();
  assert.equal(sin.vista.abiertas[0].conEnlace, false);
  // El controlador solo dice «sí» con un tramo publicado y avisable seleccionado.
  const { ctl } = await iniciado();
  assert.equal(ctl.puedeAvisar(), false, "sin selección y con avisos cerrados");
});

test("H410 CA6: el aviso cabe en 360 px y usa tokens, tamaño táctil y reduce movimiento", () => {
  const css = readFileSync(join(SITE_DIR, "estilo.css"), "utf8");
  const bloque = css.slice(css.indexOf("/* --- Aviso de seguridad y respeto del modo recorrer"));
  assert.match(bloque, /\.pc-recorrer-aviso__caja \{[^}]*width: min\(32rem, 100%\)[^}]*max-height: 100%[^}]*overflow-y: auto/);
  assert.match(bloque, /padding-right: calc\(var\(--tap\)/, "deja sitio al control de cerrar");
  assert.match(bloque, /\.pc-recorrer-aviso__cerrar \{[^}]*position: absolute/);
  assert.match(bloque, /overflow-wrap: anywhere/);
  assert.doesNotMatch(bloque.replace(/\/\*.*?\*\//g, ""), /#[0-9a-fA-F]{3,6}\b|rgba?\(/, "colores solo con tokens");
  assert.doesNotMatch(bloque, /transition|animation/, "sin movimiento propio");
  assert.match(css, /prefers-reduced-motion: reduce/);
  assert.match(css, /\.pc-boton \{[^}]*min-height: var\(--tap\)/);
});

test("H410 CA7: solo guarda un booleano «visto», tolera un almacenamiento bloqueado y no usa la red", () => {
  const bloqueado = avisoDoble({ almacen: almacenDoble({ falla: true }) });
  const geo = geolocalizacionDoble();
  const r = recorridoDoble({ geo }).r;
  assert.doesNotThrow(() => bloqueado.a.antesDeRecorrer(() => r.iniciar()));
  assert.equal(bloqueado.vista.abiertas.length, 1, "el aviso se muestra igual");
  assert.doesNotThrow(() => bloqueado.a.entender());
  assert.equal(geo.llamadasWatch, 1, "y se puede seguir");
  const sinAlmacen = crearAvisoRecorrer({
    almacen: () => {
      throw new Error("sin acceso");
    },
    vista: bloqueado.vista,
  });
  assert.doesNotThrow(() => sinAlmacen.antesDeRecorrer(() => {}));
  // Solo se escribe una clave y su valor es «1».
  const d = avisoDoble();
  d.a.antesDeRecorrer(() => {});
  d.a.entender();
  assert.deepEqual(d.almacen.datos, { [CLAVE_VISTO]: "1" });
  const fuente = readFileSync(join(VISOR_DIR, "recorrer-aviso.js"), "utf8");
  for (const prohibido of ["fetch", "XMLHttpRequest", "sendBeacon", "geolocation", "watchPosition", "document", "sessionStorage", "cookie", "console.", "navigator"]) {
    assert.ok(!fuente.includes(prohibido), `recorrer-aviso.js no debe mencionar ${prohibido}`);
  }
  assert.doesNotMatch(fuente, /https?:\/\//);
});


// --- historia #405: ficha de la vía entera ------------------------------------------------
const FICHA_VIA = CONFIG.fichaVia;
const { fichaVia, validarVias } = controladorMod;
const VIAS405 = JSON.parse(await readFile(join(FIXTURES, "..", "vias405.json"), "utf8"));
const NOMBRES405 = [A, D].map((m) => ({ ine: m.ine, nombre: m.nombre }));

// `vias`: el contenido de vias.json, o "404" / "roto" para que falle la petición.
function cargadorVias405(vias = VIAS405, peticiones = []) {
  return async (ruta) => {
    peticiones.push(ruta);
    if (ruta.endsWith("vias.json")) {
      if (vias === "404") throw new Error("HTTP 404 en vias.json");
      if (vias === "roto") throw new SyntaxError("JSON roto");
      return vias;
    }
    return cargarJsonFixture(ruta);
  };
}

async function iniciado405(vias = VIAS405, opciones = {}) {
  const peticiones = [];
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const enlaces = [];
  const ctl = crearControlador({
    mapa,
    cargarJson: cargadorVias405(vias, peticiones),
    vista,
    config: CONFIG_HEREDADA,
    alCambiarEnlace: (e) => enlaces.push(e),
  });
  await ctl.iniciar({ municipio: A.ine, ...opciones });
  return { mapa, vista, ctl, enlaces, peticiones };
}

test("H405 CA1: la ficha de un trozo muestra la vía entera: nombre, tipo, municipios y longitud", async () => {
  const d = await iniciado405();
  pulsar(d.mapa, "vias_pecuarias", 0);
  assert.equal(d.vista.ficha.tipo, "via");
  const via = d.vista.ficha.via;
  assert.equal(via.nombre, "Cordel sintético de prueba");
  assert.equal(via.tipo, "Cordel");
  assert.equal(via.recorre, "Recorre: Municipio sintético A, Municipio sintético D.");
  assert.equal(via.longitud, "Longitud total según la IDEM: 14.084 m (de toda la vía, no solo de la parte visible).");
  assert.equal(d.vista.ficha.id, "via-sintetica-1");
  assert.equal(d.vista.ficha.municipio, A.ine);
});

test("H405 CA1: con el vias.json publicado, vp-2801301 recorre Aranjuez y Colmenar de Oreja, en orden del índice", async () => {
  const vias = JSON.parse(await readFile(join(DATOS, "vias.json"), "utf8"));
  const indice = JSON.parse(await readFile(join(DATOS, "indice.json"), "utf8"));
  const validas = validarVias(vias, CONFIG);
  assert.notEqual(validas, null);
  const via = validas.porTrozo.get("28043|2801301");
  assert.equal(via.id, "vp-2801301");
  const ficha = fichaVia(via, indice.municipios, validas.aviso, CONFIG);
  assert.equal(ficha.recorre, "Recorre: Aranjuez, Colmenar de Oreja.");
  assert.match(ficha.longitud, /14\.084 m/);
  assert.equal(ficha.continuacion, null, "parte_en_ambito = 1");
});

test("H405 CA2: el municipio de una astilla no aparece en la lista", () => {
  const via = VIAS405.vias[0];
  assert.ok(via.trozos.some((t) => t.astilla && t.municipio === "99002"));
  const todos = [A, B, D].map((m) => ({ ine: m.ine, nombre: m.nombre }));
  const ficha = fichaVia(via, todos, VIAS405.aviso, CONFIG);
  assert.equal(ficha.recorre, "Recorre: Municipio sintético A, Municipio sintético D.");
  assert.ok(!ficha.recorre.includes(B.nombre));
  // Una vía solo con astillas no tiene municipios: no abre ficha de vía.
  assert.equal(fichaVia({ ...via, municipios: [] }, todos, VIAS405.aviso, CONFIG), null);
  assert.equal(fichaVia(null, todos, VIAS405.aviso, CONFIG), null);
  assert.equal(fichaVia({ ...via, municipios: ["00000"] }, todos, VIAS405.aviso, CONFIG), null);
});

test("H405 CA3: «continúa fuera de la zona con datos» solo por debajo del umbral y con el porcentaje", async () => {
  const d = await iniciado405();
  pulsar(d.mapa, "vias_pecuarias", 1); // vía B: parte_en_ambito 0,6
  assert.equal(d.vista.ficha.tipo, "via");
  assert.equal(d.vista.ficha.via.continuacion, "Esta vía continúa fuera de la zona con datos del visor (aquí se muestra el 60 % de su longitud).");
  pulsar(d.mapa, "vias_pecuarias", 0); // vía A: 1
  assert.equal(d.vista.ficha.via.continuacion, null);
  const via = VIAS405.vias[0];
  const con = (parte) => fichaVia({ ...via, parte_en_ambito: parte }, NOMBRES405, "x", CONFIG).continuacion;
  assert.equal(FICHA_VIA.umbralContinuacion, 0.98);
  assert.equal(con(0.98), null, "el umbral es exclusivo");
  assert.match(con(0.9799), /el 97 %/);
  assert.equal(con(1), null);
});

test("H405 CA4: anchura «sin dato», competencia y aviso siempre; ningún texto habla de fincas, propietarios ni cortes", async () => {
  const d = await iniciado405();
  for (const i of [0, 1]) {
    pulsar(d.mapa, "vias_pecuarias", i);
    const via = d.vista.ficha.via;
    assert.equal(via.anchura, "Anchura legal: sin dato.");
    assert.equal(via.competencia, "Las vías pecuarias son bienes de dominio público de las comunidades autónomas; en Madrid, de la Comunidad de Madrid. Los caminos municipales dependen del ayuntamiento.");
    assert.equal(via.aviso, "cartografía informativa, no deslinde");
    assert.equal(via.boton, "Ver entera");
  }
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  const norm = (t) => t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
  const todo = norm(JSON.stringify(FICHA_VIA.textos));
  for (const palabra of [...vetadas, "finca", "propietari", "corte", "cortad", "ilegal"]) {
    assert.ok(!todo.includes(norm(palabra)), `palabra vetada en los textos: ${palabra}`);
  }
  assert.match(FICHA_VIA.validacion, /^\d{4}-\d{2}-\d{2}$/);
});

test("H405 CA5: «Ver entera» resalta y encuadra los trozos no astilla de todos los municipios sin pedir nada más", async () => {
  const d = await iniciado405();
  pulsar(d.mapa, "vias_pecuarias", 0);
  const antes = d.peticiones.length;
  const elegido = d.ctl.estado.actual;
  assert.equal(d.ctl.verViaEntera(), true);
  assert.deepEqual(d.mapa.r.vias, [["vias_pecuarias", ["99001:via-sintetica-1", "99004:via-sintetica-3"]]]);
  assert.equal(d.ctl.estado.actual, elegido, "el municipio elegido no cambia");
  assert.equal(d.peticiones.length, antes, "ninguna petición nueva");
});

test("H405 CA5: mapa.js une las geometrías de los trozos, las pinta como seleccionadas y las quita", () => {
  const { reg, mapa, m } = mapaReal();
  const rasgo = (id) => ({ ...feat(lineaDe(SEGMENTO), {}), id });
  const geo = coleccionDe(rasgo("99001:a"), rasgo("99004:b"), rasgo("99004:c"));
  dibujar(mapa, reg, "vias_pecuarias", geo, { clave: "viasPecuarias" });
  const antes = reg.geojsons.length;
  assert.equal(mapa.resaltarVia("vias_pecuarias", ["99001:a", "99004:b"]), true);
  const unidas = reg.geojsons[antes];
  assert.equal(unidas.datos.features.length, 2, "solo los trozos pedidos");
  assert.ok(m.presentes.has(unidas));
  assert.equal(m.encuadres.at(-1).union.length, 2, "encuadra la unión");
  mapa.quitarResaltadoVia();
  assert.ok(!m.presentes.has(unidas));
  assert.equal(mapa.resaltarVia("vias_pecuarias", ["99009:no-existe"]), false);
});

test("H405 CA6: el enlace a un trozo abre su ficha de vía y el enlace escrito lleva el id del trozo", async () => {
  const d = await iniciado405(VIAS405, { tramo: "via-sintetica-2" });
  assert.equal(d.vista.ficha.tipo, "via");
  assert.equal(d.vista.ficha.via.nombre, "Vereda sintética multiparte");
  assert.deepEqual(d.mapa.r.selecciones.at(-1), ["vias_pecuarias", "99001:via-sintetica-2"]);
  assert.deepEqual(d.enlaces.at(-1), { municipio: A.ine, tramo: "via-sintetica-2" });
  assert.ok(!JSON.stringify(d.enlaces).includes("vp-"), "sin ids de vía");
  // Formato del enlace: los ids de trozo reales valen y los antiguos siguen valiendo.
  assert.equal(escribirEnlace({ municipio: "28043", tramo: "2801301" }), "?municipio=28043&tramo=2801301");
  assert.deepEqual(leerEnlace("?municipio=28052&tramo=2805203%2C1"), { municipio: "28052", tramo: "2805203,1", modo: null });
  assert.deepEqual(leerEnlace("?municipio=28043&tramo=280430A"), { municipio: "28043", tramo: "280430A", modo: null });
  assert.deepEqual(leerEnlace("?municipio=28043&tramo=4bb7d47423d242f7"), { municipio: "28043", tramo: "4bb7d47423d242f7", modo: null });
  assert.deepEqual(leerEnlace("?municipio=28043&tramo=<script>"), { municipio: "28043", tramo: null, modo: null });
});

test("H405 CA7: sin vias.json válido se abre la ficha del trazado con el aviso, sin excepciones", async () => {
  for (const vias of ["404", "roto", { ...VIAS405, metodo: "otro@1" }, null, []]) {
    const d = await iniciado405(vias);
    assert.doesNotThrow(() => pulsar(d.mapa, "vias_pecuarias", 0));
    assert.equal(d.vista.ficha.tipo, "trazado");
    assert.equal(d.vista.ficha.ficha.titulo, VIAS.titulo);
    assert.equal(d.vista.ficha.ficha.nombre, "Cordel sintético de prueba");
    assert.equal(d.vista.ficha.nota, "La ficha de la vía no está disponible ahora mismo.");
    assert.equal(d.ctl.verViaEntera(), false);
  }
});

test("H405 CA7: la vista pinta la nota en un párrafo y la ficha de vía con el botón «Ver entera»", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, { ...CONFIG.textos });
  const clics = [];
  vista.conectar({ alVerViaEntera: () => clics.push(true) });
  const ficha = fichaDe(VIAS, { nombre: "X" });
  vista.abrirFicha({ tipo: "trazado", nombreCapa: "Vía pecuaria", ficha, atribucion: VIAS.atribucion, nota: "aviso de prueba" });
  const cuerpo = doc.elementos["ficha-cuerpo"].children[0];
  assert.ok(hijos(cuerpo).some((n) => n.textContent === "aviso de prueba"));
  const modelo = fichaVia(VIAS405.vias[0], NOMBRES405, VIAS405.aviso, CONFIG);
  vista.abrirFicha({ tipo: "via", nombreCapa: "Vía pecuaria", ficha, atribucion: VIAS.atribucion, via: modelo });
  assert.equal(doc.elementos["ficha-titulo"].textContent, "Cordel sintético de prueba");
  const nodo = doc.elementos["ficha-cuerpo"].children[0];
  const textos = hijos(nodo).map((n) => n.textContent);
  for (const esperado of [modelo.recorre, modelo.longitud, modelo.anchura, modelo.competencia, modelo.aviso]) {
    assert.ok(textos.includes(esperado), esperado);
  }
  const boton = hijos(nodo).find((n) => n.tagName === "button" && n.textContent === "Ver entera");
  assert.ok(boton);
  assert.match(boton.className, /pc-boton/);
  boton.disparar("click");
  assert.deepEqual(clics, [true]);
});

test("H405 CA8: un trozo que no está en vias.json abre la ficha del trazado sin error ni aviso", async () => {
  const sinTrozo = { ...VIAS405, vias: VIAS405.vias.filter((v) => v.id !== "vp-sint-b") };
  const d = await iniciado405(sinTrozo);
  assert.doesNotThrow(() => pulsar(d.mapa, "vias_pecuarias", 1));
  assert.equal(d.vista.ficha.tipo, "trazado");
  assert.equal(d.vista.ficha.nota, undefined);
  assert.equal(d.ctl.verViaEntera(), false);
});

test("H405 CA9: al abrir otra ficha o cerrar, se quita el resaltado de la vía anterior", async () => {
  const d = await iniciado405();
  pulsar(d.mapa, "vias_pecuarias", 0);
  d.ctl.verViaEntera();
  assert.equal(d.mapa.r.viasQuitadas ?? 0, 0);
  pulsar(d.mapa, "vias_pecuarias", 1);
  assert.equal(d.mapa.r.viasQuitadas, 1);
  assert.equal(d.vista.ficha.via.nombre, "Vereda sintética multiparte");
  d.ctl.verViaEntera();
  d.ctl.cerrarFicha();
  assert.equal(d.mapa.r.viasQuitadas, 2);
  assert.equal(d.vista.ficha, null);
  // Sin vía resaltada, cerrar no toca el mapa.
  pulsar(d.mapa, "vias_pecuarias", 0);
  d.ctl.cerrarFicha();
  assert.equal(d.mapa.r.viasQuitadas, 2);
});

test("H405 CA10: los textos salen de config.js y los módulos no los repiten; el HTML no relaja la CSP", () => {
  for (const nombre of ["controlador.js", "vista.js", "mapa.js"]) {
    const codigo = readFileSync(join(VISOR_DIR, nombre), "utf8");
    for (const texto of Object.values(FICHA_VIA.textos)) {
      assert.ok(!codigo.includes(texto), `${nombre} repite un texto de config.js`);
    }
  }
  assert.doesNotMatch(HTML_VISOR, /unsafe-inline|unsafe-eval/);
});

// --- Historia #409: modo recorrer — franja resaltada y aviso de precisión -------------------
const { estiloFranjaRecorrer, RECORRER } = estilosMod;
const viaC = {
  type: "Feature",
  id: "28043:3",
  properties: { nombre: "Colada del Hueco" },
  geometry: {
    type: "MultiPolygon",
    coordinates: [
      [caja(-3.39, 40.1, -3.389, 40.101)[0], caja(-3.3897, 40.1003, -3.3893, 40.1007)[0]],
      caja(-3.388, 40.1, -3.387, 40.101),
    ],
  },
};
const COLECCION_409 = { type: "FeatureCollection", features: [viaA, viaB, viaC] };

function mapaConVias() {
  const { reg, mapa, m } = mapaReal();
  mapa.anadirCapa("vias_pecuarias", COLECCION_409, { clave: "viasPecuarias" });
  const lineas = reg.geojsons[1].subcapas; // [0] es el halo, [1] la línea
  const porId = (id) => lineas.find((s) => String(s.feature.id) === id);
  return { reg, mapa, m, lineas, porId };
}
const estiloActual = (sub) => sub.ultimoEstilo;

test("H409 CA1: con el modo activo las vías se dibujan como franja y la más cercana se distingue", () => {
  const { mapa, lineas, porId } = mapaConVias();
  const normal = { ...estiloActual(porId("28043:1")) };
  mapa.ponerEstiloRecorrer("vias_pecuarias");
  mapa.destacarViaRecorrer("28043:1");
  const cercana = estiloActual(porId("28043:1"));
  const general = estiloActual(porId("28043:2"));
  assert.ok(general.fillOpacity > normal.fillOpacity, "relleno más visible que el normal");
  assert.ok(general.weight > normal.weight, "borde más grueso que el normal");
  assert.ok(cercana.weight > general.weight && cercana.fillOpacity > general.fillOpacity);
  assert.notEqual(cercana.color, general.color);
  assert.deepEqual(general, estiloFranjaRecorrer(false, "claro", true).linea);
  assert.deepEqual(cercana, estiloFranjaRecorrer(true, "claro", true).linea);
  assert.equal(lineas.length, 3);
  for (const tema of ["claro", "oscuro"]) assert.ok(RECORRER[tema].cercana.weight > RECORRER[tema].general.weight);
});

test("H409 CA2: al cambiar de vía más cercana el resalte pasa a la nueva; lejos, ninguna", () => {
  const d = recorridoDoble();
  d.r.alternar();
  assert.deepEqual(d.mapa.estilo, ["vias_pecuarias"]);
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0)); // junto a la A
  assert.equal(d.mapa.destacadas.at(-1), "28043:1");
  d.geo.ok(posicion(VIA_A_ESTE + dLon(150), LAT0)); // junto a la B
  assert.equal(d.mapa.destacadas.at(-1), "28043:2");
  d.geo.ok(posicion(VIA_A_ESTE + dLon(900), LAT0)); // lejos (> 100 m)
  assert.equal(d.mapa.destacadas.at(-1), null);
  d.geo.ok(posicion(-3.0, 40.1)); // fuera del ámbito
  assert.equal(d.mapa.destacadas.at(-1), null);

  const { mapa, porId } = mapaConVias();
  mapa.ponerEstiloRecorrer("vias_pecuarias");
  mapa.destacarViaRecorrer("28043:1");
  mapa.destacarViaRecorrer("28043:2");
  assert.deepEqual(estiloActual(porId("28043:1")), estiloFranjaRecorrer(false, "claro", true).linea);
  assert.deepEqual(estiloActual(porId("28043:2")), estiloFranjaRecorrer(true, "claro", true).linea);
  mapa.destacarViaRecorrer(null);
  assert.deepEqual(estiloActual(porId("28043:2")), estiloFranjaRecorrer(false, "claro", true).linea);
});

test("H409 CA3: «Dejar de recorrer» o un permiso denegado devuelven todo al estilo normal", () => {
  const { mapa, lineas } = mapaConVias();
  const normales = lineas.map((s) => ({ ...estiloActual(s) }));
  mapa.ponerEstiloRecorrer("vias_pecuarias");
  mapa.destacarViaRecorrer("28043:2");
  mapa.ponerEstiloRecorrer(null);
  assert.deepEqual(lineas.map(estiloActual), normales);
  mapa.destacarViaRecorrer("28043:1"); // sin modo activo no pinta nada
  assert.deepEqual(lineas.map(estiloActual), normales);

  const d = recorridoDoble();
  d.r.alternar();
  d.r.alternar();
  assert.equal(d.mapa.estilo.at(-1), null);
  const e = recorridoDoble();
  e.r.alternar();
  e.geo.error({ code: 1 });
  assert.equal(e.mapa.estilo.at(-1), null);
  assert.equal(e.r.estaActivo(), false);
});

test("H409 CA4: el aviso de precisión está siempre en el panel, fijo y sin aria-live insistente", () => {
  const texto = CONFIG.recorrer.avisoPrecision.texto;
  assert.equal(
    texto,
    "La franja dibujada es la de la cartografía informativa de la Comunidad de Madrid (IDEM): no es un deslinde y puede no coincidir con el terreno. Un desvío aparente puede seguir dentro de la anchura legal de la vía.",
  );
  const p = HTML_VISOR.match(/<p[^>]*id="recorrer-precision"[^>]*>/)?.[0];
  assert.ok(p, "existe el párrafo del aviso");
  assert.match(p, /aria-live="off"/);
  const tarjeta = HTML_VISOR.slice(HTML_VISOR.indexOf("pc-recorrer__tarjeta"));
  assert.ok(tarjeta.indexOf("recorrer-precision") < tarjeta.indexOf("</div>"), "dentro de la tarjeta");
  const app = readFileSync(join(SITE_DIR, "app.js"), "utf8");
  assert.match(app, /recorrer-precision"\)\.textContent = CONFIG\.recorrer\.avisoPrecision\.texto/);
  const d = recorridoDoble();
  d.r.alternar();
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0));
  assert.ok(d.vista.mensajes.every((t) => !t.includes("deslinde")), "no pasa por el mensaje que cambia");
});

test("H409 CA5: el texto no lleva palabras vetadas ni «denuncia» y trae su visto bueno", () => {
  const { texto, validacion } = CONFIG.recorrer.avisoPrecision;
  assert.match(validacion.fecha, /^\d{4}-\d{2}-\d{2}$/);
  assert.match(validacion.comentario, /#\d+|issuecomment-\d+/);
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  const norm = (t) => t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
  for (const palabra of [...vetadas, "denuncia", "finca", "propietari", "corte", "cortad"]) {
    assert.ok(!norm(texto).includes(norm(palabra)), `palabra vetada: ${palabra}`);
  }
});

test("H409 CA6: ninguna cifra de anchura legal y el resalte no depende de la anchura", () => {
  const d = recorridoDoble();
  d.r.alternar();
  d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0));
  d.geo.ok(posicion(VIA_A_ESTE - dLon(5), LAT0));
  assert.ok(d.vista.mensajes.every((t) => !/anchura/i.test(t)));
  const texto = CONFIG.recorrer.avisoPrecision.texto;
  assert.equal(texto.match(/\d+\s*m\b/g), null, "el aviso no cita metros");
  assert.equal(texto.match(/anchura/gi).length, 1, "solo la palabra del texto aprobado");
  const { mapa, porId } = mapaConVias();
  mapa.ponerEstiloRecorrer("vias_pecuarias");
  mapa.destacarViaRecorrer("28043:3");
  assert.ok(estiloActual(porId("28043:3")).weight > 0, "las features no traen anchura y se resaltan igual");
});

test("H409 CA7: el resalte y el aviso no usan red, almacenamiento, cookies ni el enlace", () => {
  const llamadas = [];
  const espia = (n) => (...args) => llamadas.push([n, args]);
  const guardados = {};
  const poner = (nombre, valor) => {
    guardados[nombre] = Object.getOwnPropertyDescriptor(globalThis, nombre);
    Object.defineProperty(globalThis, nombre, { value: valor, configurable: true, writable: true });
  };
  const { mapa } = mapaConVias();
  const d = recorridoDoble();
  poner("fetch", espia("fetch"));
  poner("XMLHttpRequest", function XHR() {
    llamadas.push(["XMLHttpRequest"]);
  });
  poner("localStorage", new Proxy({}, { get: (_, p) => espia(`localStorage.${String(p)}`), set: () => (llamadas.push(["ls.set"]), true) }));
  poner("history", { pushState: espia("pushState"), replaceState: espia("replaceState") });
  try {
    const r = crearRecorrido({ geolocalizacion: d.geo, vias: () => COLECCION_409, municipios: () => MUNICIPIOS_R, mapa, vista: d.vista, config: RC });
    r.alternar();
    d.geo.ok(posicion(VIA_A_ESTE + dLon(15), LAT0));
    r.alternar();
  } finally {
    for (const [n, desc] of Object.entries(guardados)) {
      if (desc) Object.defineProperty(globalThis, n, desc);
      else delete globalThis[n];
    }
  }
  assert.deepEqual(llamadas, []);
  const codigo = readFileSync(join(SITE_DIR, "estilos-capas.js"), "utf8");
  assert.ok(!/fetch|localStorage|cookie|history/.test(codigo));
});

test("H409 CA8: MultiPolygon y huecos se resaltan enteros con relleno evenodd; la vía más cercana es la de #408", () => {
  const { mapa, porId } = mapaConVias();
  mapa.ponerEstiloRecorrer("vias_pecuarias");
  mapa.destacarViaRecorrer("28043:3");
  const e = estiloActual(porId("28043:3"));
  assert.equal(e.fillRule, "evenodd");
  assert.equal(e.fill, true);
  assert.equal(porId("28043:3").feature.geometry.coordinates.length, 2, "la geometría no se toca");
  const enHueco = [-3.3895, 40.1005];
  const via = distanciaAVias(enHueco, COLECCION_409);
  assert.equal(via.id, "28043:3");
  assert.equal(via.dentro, false);
  const d = recorridoDoble({ vias: () => COLECCION_409 });
  d.r.alternar();
  d.geo.ok(posicion(enHueco[0], enHueco[1]));
  assert.equal(d.mapa.destacadas.at(-1), via.id);
});

test("H409 CA9: la CSP del index.html no se relaja", () => {
  assert.doesNotMatch(HTML_VISOR, /unsafe-inline|unsafe-eval/);
});

test("H409 CA10: contraste del borde con su halo y sin animaciones nuevas", () => {
  const luz = (hex) => {
    const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const contraste = (a, b) => (Math.max(luz(a), luz(b)) + 0.05) / (Math.min(luz(a), luz(b)) + 0.05);
  for (const tema of ["claro", "oscuro"]) {
    for (const destacada of [false, true]) {
      const { halo, linea } = estiloFranjaRecorrer(destacada, tema, true);
      assert.ok(contraste(linea.color, halo.color) >= 3, `${tema} ${destacada}`);
    }
  }
  const css = readFileSync(join(SITE_DIR, "estilo.css"), "utf8");
  const i = css.indexOf(".pc-recorrer__precision");
  assert.doesNotMatch(css.slice(i, i + 80), /animation|transition/);
});

// --- Historia #413: GPX de la vía pecuaria entera --------------------------------------------
const { crearGpxVia } = gpxMod;
const PROC_413 = { ...PROC_412, atribucion: "CC BY 4.0 Comunidad de Madrid" };
const PROC_413_D = { ...PROC_412, fuente: "idem-d", atribucion: ["Otra atribución"] };
const anilloDe = (x, y) => ({ type: "Polygon", coordinates: [[[x, y], [x + 0.001, y], [x + 0.001, y + 0.001], [x, y]]] });
const trozo413 = (id, geometry, propiedades = {}) => ({
  type: "Feature",
  id,
  properties: { nombre: "Cordel", tipo: "Cordel", fecha_dato: null, procedencia: { fuente: "idem" }, ...propiedades },
  geometry,
});
const VIA_413 = { id: "vp-sint-a", nombre: 'Cordel <sintético> & "prueba"' };
const trozos413 = () => [
  { municipio: "99001", feature: trozo413("99001:via-sintetica-1", anilloDe(-3.4, 40.08)) },
  { municipio: "99004", feature: trozo413("99004:via-sintetica-3", anilloDe(-3.3, 40.06)) },
];
const procs413 = () => new Map([["99001", PROC_413], ["99004", PROC_413_D]]);
const generar413 = (extra = {}) =>
  crearGpxVia({ via: VIA_413, trozos: trozos413(), procedencias: procs413(), continuacion: null, fecha: FECHA_412, ...extra });

async function iniciado413({ procedencias = {}, vias = VIAS405 } = {}) {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  vista.viaVisible = false;
  vista.ponerGpx = () => {};
  vista.ponerGpxVia = (v) => {
    vista.viaVisible = v;
  };
  const pedidas = [];
  const entregas = [];
  const cargarJson = async (ruta) => {
    pedidas.push(ruta);
    const m = ruta.match(/vias_pecuarias\/(\d+)\.geojson\.procedencia\.json$/);
    if (m) {
      const p = procedencias[m[1]];
      if (p === undefined) return PROC_413;
      if (p === "404") throw new Error("HTTP 404");
      return p;
    }
    if (ruta.endsWith("vias.json")) return vias;
    return cargarJsonFixture(ruta);
  };
  const ctl = crearControlador({
    mapa,
    cargarJson,
    vista,
    config: CONFIG_HEREDADA,
    gpx: { crear: crearGpx, crearVia: crearGpxVia, procedenciaUtil, hoy: () => FECHA_412, entregar: (n, x) => entregas.push({ n, x }) },
  });
  await ctl.iniciar({ municipio: A.ine });
  return { mapa, vista, ctl, pedidas, entregas };
}

test("H413 CA1: una sola trk con el nombre de la vía y un trkseg por anillo, en orden y sin tocar las coordenadas", async () => {
  const { xml, nombre } = generar413();
  assert.equal((xml.match(/<trk>/g) ?? []).length, 1);
  assert.equal((xml.match(/<trkseg>/g) ?? []).length, 2);
  assert.ok(xml.includes("<name>Cordel &lt;sintético&gt; &amp; &quot;prueba&quot;</name>"));
  assert.ok(xml.indexOf('lat="40.080000" lon="-3.400000"') < xml.indexOf('lat="40.060000" lon="-3.300000"'));
  assert.equal(nombre, "paso-comun_vias_pecuarias_via_vp-sint-a.gpx");
  assert.equal(((generar413({ trozos: [trozos413()[0]] }).xml).match(/<trkpt /g) ?? []).length, 4, "sin añadir ni quitar puntos");
  // En el controlador: sin peticiones al pulsar y un solo fichero.
  const d = await iniciado413();
  pulsar(d.mapa, "vias_pecuarias", 0);
  await asentar412();
  assert.equal(d.vista.viaVisible, true);
  const antes = d.pedidas.length;
  assert.equal(d.ctl.descargarGpxVia(), true);
  assert.equal(d.pedidas.length, antes);
  assert.equal(d.entregas.length, 1);
  const x = d.entregas[0].x;
  assert.match(x, /^<\?xml version="1.0" encoding="UTF-8"\?>\n<gpx version="1.1" /);
  assert.equal((x.match(/<trk>/g) ?? []).length, 1);
  assert.ok(x.includes("<name>Cordel sintético de prueba</name>"));
  assert.equal(d.entregas[0].n, "paso-comun_vias_pecuarias_via_vp-sint-a.gpx");
});

test("H413 CA1: el orden es el de via.municipios y, dentro de cada municipio, por id", async () => {
  const via = { ...VIAS405.vias[0], municipios: ["99004", "99001"], trozos: [
    { astilla: false, id: "via-sintetica-1", municipio: "99001" },
    { astilla: false, id: "via-sintetica-3", municipio: "99004" },
    { astilla: true, id: "via-sintetica-9", municipio: "99002" },
  ] };
  const d = await iniciado413({ vias: { ...VIAS405, vias: [via, VIAS405.vias[1]] } });
  pulsar(d.mapa, "vias_pecuarias", 0);
  await asentar412();
  assert.equal(d.ctl.descargarGpxVia(), true);
  const geoms = d.ctl.estado.datos.vias_pecuarias.features;
  const primero = geoms.find((f) => String(f.id) === "99004:via-sintetica-3").geometry.coordinates[0][0];
  const segundo = geoms.find((f) => String(f.id) === "99001:via-sintetica-1").geometry.coordinates[0][0];
  const x = d.entregas[0].x;
  const pos = (p) => x.indexOf(`lat="${p[1].toFixed(6)}" lon="${p[0].toFixed(6)}"`);
  assert.ok(pos(primero) >= 0 && pos(segundo) >= 0);
  assert.ok(pos(primero) < pos(segundo), "99004 antes que 99001, como via.municipios");
});

test("H413 CA2: aviso, fecha y, por municipio, fuente, licencia y atribución sin repetir líneas idénticas", async () => {
  const { xml } = generar413();
  const meta = xml.slice(xml.indexOf("<metadata>"), xml.indexOf("</metadata>"));
  const trk = xml.slice(xml.indexOf("<trk>"));
  assert.ok(meta.includes(gpxMod.GPX_AVISO));
  assert.ok(trk.includes(gpxMod.GPX_AVISO));
  assert.ok(meta.includes("Generado el 2026-11-30") && meta.includes("<time>2026-11-30T00:00:00Z</time>"));
  assert.ok(meta.includes("fuente idem;"));
  assert.ok(meta.includes("fuente idem-d;"));
  const igual = generar413({ procedencias: new Map([["99001", PROC_413], ["99004", PROC_413]]) }).xml;
  const metaIgual = igual.slice(igual.indexOf("<metadata>"), igual.indexOf("</metadata>"));
  assert.equal(metaIgual.split("fuente idem;").length - 1, 1, "línea idéntica una sola vez");
  for (const mala of [null, { ...PROC_413, redistribucion: "solo_uso_interno" }]) {
    const e = codigo412(() => generar413({ procedencias: new Map([["99001", PROC_413], ["99004", mala]]) }));
    assert.equal(e.codigo, "procedencia");
  }
  for (const procedencias of [{ 99004: "404" }, { 99004: { ...PROC_413, redistribucion: "solo_uso_interno" } }, { 99004: { fuente: "x" } }]) {
    const d = await iniciado413({ procedencias });
    pulsar(d.mapa, "vias_pecuarias", 0);
    await asentar412();
    assert.equal(d.vista.viaVisible, false);
  }
});

test("H413 CA3: por debajo del umbral, la descripción de la trk lleva el texto de continuación con el porcentaje", async () => {
  const d = await iniciado413();
  pulsar(d.mapa, "vias_pecuarias", 1); // vía B: parte_en_ambito 0,6
  await asentar412();
  assert.equal(d.ctl.descargarGpxVia(), true);
  const texto = "Esta vía continúa fuera de la zona con datos del visor (aquí se muestra el 60 % de su longitud).";
  assert.ok(d.entregas[0].x.slice(d.entregas[0].x.indexOf("<trk>")).includes(texto));
  assert.equal(d.vista.ficha.via.continuacion, texto, "la ficha lo sigue mostrando");
  pulsar(d.mapa, "vias_pecuarias", 0); // vía A: cabe entera
  await asentar412();
  assert.equal(d.ctl.descargarGpxVia(), true);
  assert.ok(!d.entregas[1].x.includes("continúa fuera"));
  assert.ok(!generar413().xml.includes("continúa fuera"));
});

test("H413 CA4: lista blanca, titularidad, nombre seguro, XML escapado y misma salida byte a byte", () => {
  const malos = [{ secreto_xyz: "valor-raro" }, { titular: "valor-raro" }, { nombre: "Ref 12345A12345678" }];
  for (const extra of malos) {
    const t = trozos413();
    t[1].feature.properties = { ...t[1].feature.properties, ...extra };
    const e = codigo412(() => generar413({ trozos: t }));
    assert.ok(["propiedad", "titularidad"].includes(e.codigo));
    assert.ok(!e.message.includes("raro") && !e.message.includes("12345"));
  }
  const raro = crearGpxVia({ via: { id: "../a b/<x>", nombre: "N" }, trozos: trozos413(), procedencias: procs413(), fecha: FECHA_412 });
  assert.equal(raro.nombre, "paso-comun_vias_pecuarias_via_a-b-x.gpx");
  assert.match(raro.nombre, /^paso-comun_vias_pecuarias_via_[A-Za-z0-9_-]+\.gpx$/);
  assert.ok(!generar413().xml.includes("<sintético>"));
  assert.equal(generar413().xml, generar413().xml);
  assert.notEqual(generar413({ fecha: "2026-12-01" }).xml, generar413().xml);
  codigo412(() => generar413({ fecha: "30/11/2026" }));
  const codigoGpx = readFileSync(join(VISOR_DIR, "gpx.js"), "utf8");
  assert.doesNotMatch(codigoGpx, /\bfetch\s*\(|\bDate\b|XMLHttpRequest|\bdocument\b/);
});

test("H413 CA5: sin un trozo cargado o con geometría no válida no se entrega un fichero parcial", async () => {
  const d = await iniciado413();
  pulsar(d.mapa, "vias_pecuarias", 0);
  await asentar412();
  const datos = d.ctl.estado.datos.vias_pecuarias;
  const quitado = datos.features.find((f) => String(f.id) === "99004:via-sintetica-3");
  datos.features = datos.features.filter((f) => f !== quitado);
  assert.equal(d.ctl.descargarGpxVia(), false);
  assert.equal(d.entregas.length, 0);
  assert.equal(d.vista.mensaje, CONFIG.gpx.textos.falloVia);
  datos.features.push({ ...quitado, geometry: { type: "Polygon", coordinates: [[[500, 0], [1, 1]]] } });
  assert.equal(d.ctl.descargarGpxVia(), false);
  assert.equal(d.entregas.length, 0);
  assert.equal(codigo412(() => generar413({ trozos: [{ municipio: "99001", feature: trozo413("x", null) }] })).codigo, "vacia");
});

test("H413 CA6: dos botones distintos en la ficha de vía y solo uno en la del trazado", () => {
  const textos = { ...CONFIG.textos, gpxBoton: CONFIG.gpx.textos.boton, gpxBotonVia: CONFIG.gpx.textos.botonVia, gpxAviso: CONFIG.gpx.textos.aviso };
  const abrir = (tipo) => {
    const doc = documentoFalso();
    const vista = crearVista(doc, textos);
    const pulsaciones = [];
    vista.conectar({ alDescargarGpx: () => pulsaciones.push("tramo"), alDescargarGpxVia: () => pulsaciones.push("via") });
    const ficha = fichaDe(VIAS, { nombre: "X" });
    const base = { tipo, nombreCapa: "Vía pecuaria", ficha, atribucion: VIAS.atribucion };
    vista.abrirFicha(tipo === "via" ? { ...base, via: fichaVia(VIAS405.vias[0], NOMBRES405, VIAS405.aviso, CONFIG) } : base);
    const bloque = hijos(doc.elementos["ficha-cuerpo"]).find((n) => n.className === "pc-ficha__gpx");
    return { vista, bloque, pulsaciones };
  };
  const conVia = abrir("via");
  const botones = conVia.bloque.children.filter((n) => n.tagName === "button");
  assert.deepEqual(botones.map((b) => b.textContent), ["Descargar GPX", "Descargar GPX de la vía entera"]);
  assert.equal(botones[1].getAttribute("hidden"), "", "oculto hasta que el controlador lo muestra");
  conVia.vista.ponerGpxVia(true);
  assert.equal(botones[1].getAttribute("hidden"), null);
  botones[1].disparar("click");
  botones[0].disparar("click");
  assert.deepEqual(conVia.pulsaciones, ["via", "tramo"]);
  const sinVia = abrir("trazado");
  assert.deepEqual(sinVia.bloque.children.filter((n) => n.tagName === "button").map((b) => b.textContent), ["Descargar GPX"]);
  assert.doesNotThrow(() => sinVia.vista.ponerGpxVia(true));
});

test("H413 CA6: sin vias.json la ficha es la del trazado y no ofrece la vía entera", async () => {
  const d = await iniciado413({ vias: null });
  pulsar(d.mapa, "vias_pecuarias", 0);
  await asentar412();
  assert.equal(d.vista.ficha.tipo, "trazado");
  assert.equal(d.vista.viaVisible, false);
  assert.equal(d.ctl.descargarGpxVia(), false);
  assert.equal(d.entregas.length, 0);
});

test("H413 CA7: el rótulo sale de config.js y el tramo y la vía comparten validaciones", () => {
  assert.equal(CONFIG.gpx.textos.botonVia, "Descargar GPX de la vía entera");
  const codigoGpx = readFileSync(join(VISOR_DIR, "gpx.js"), "utf8");
  assert.equal((codigoGpx.match(/hayTitularidad\(propiedades\)/g) ?? []).length, 1, "una sola comprobación de titularidad");
  assert.ok(!readFileSync(join(VISOR_DIR, "vista.js"), "utf8").includes("Descargar GPX de la vía entera"));
});

// --- Historia #457: «antes y ahora» en la ficha del indicio (nombres «H457 CA<n>:») ----------

const AVISO_457 =
  "Este tramo no ha sido revisado por una persona. Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas que no se pueda pasar.";
const IMG_457 = (franja, periodo) => ({
  url: `https://www.ign.es/wms/pnoa-historico?layers=${franja}&request=GetMap`,
  franja,
  periodo,
  resolucion_m: 1.0,
  atribucion: `Obra derivada de Vuelo ${periodo} CC-BY 4.0 scne.es`,
  texto_alternativo: `Ortofoto de ${periodo} con el tramo por comprobar marcado`,
});
const BLOQUE_457 = () => ({
  aviso: AVISO_457,
  ventanas: [
    {
      ancho_px: 640,
      alto_px: 640,
      trazo_px: [[[120.0, 320.0], [520.0, 320.0]]],
      imagenes: [IMG_457("1956-1957", "1956-1957"), IMG_457("reciente", "2023")],
      omitidas: [],
    },
  ],
  no_disponible: null,
});

async function fichaIndicio457(bloque) {
  const props = { ...propsIndicio() };
  if (bloque !== undefined) props.imagenes_comparacion = bloque;
  const col = coleccion(props);
  col.properties = { ...(col.properties ?? {}), comparacion: copia(NOTAS) };
  const { cargar } = cargadorIndicios(col);
  const mapa = crearMapaDoble();
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar({ municipio: INDICE.municipios[0].ine });
  const dibujada = mapa.r.anadidas.find((a) => a.id === "discrepancias");
  dibujada.opciones.alPulsar(props, "0123456789abcdef");
  return doc.elementos["ficha-cuerpo"];
}

test("H457 CA1: la ficha del indicio con bloque muestra las dos épocas, el trazo, el año y la atribución", async () => {
  const ficha = await fichaIndicio457(BLOQUE_457());
  const imgs = porTag(ficha, "img");
  assert.equal(imgs.length, 2);
  const svgs = porTag(ficha, "svg").filter((n) => n.atributos?.class === "pc-comparacion__trazo");
  assert.equal(svgs.length, 2);
  const texto = ficha.textContent;
  assert.ok(texto.includes(CONFIG.textos.tituloComparacion));
  for (const p of ["1956-1957", "2023"]) {
    assert.ok(texto.includes(`Obra derivada de Vuelo ${p} CC-BY 4.0 scne.es`));
  }
  assert.ok(texto.indexOf("Vuelo 1956-1957") < texto.indexOf("Vuelo 2023"));
  for (const i of imgs) assert.ok(i.atributos.alt.startsWith("Ortofoto de"));
});

test("H457 CA2: el aviso literal aprobado va junto a las imágenes, fuera de su desplegable", async () => {
  const ficha = await fichaIndicio457(BLOQUE_457());
  const avisos = hijos(ficha).filter((n) => String(n.className).includes("pc-comparacion__aviso"));
  assert.equal(avisos.length, 1);
  assert.equal(avisos[0].textContent, AVISO_457);
  assert.equal(CONFIG.textos.avisoImagenesLimitadas, AVISO_457);
  // #1128: el aviso y las imágenes van en «Por qué lo marcamos»; el aviso, fuera del de las imágenes.
  const dentro = hijos(ficha).filter((n) => n.tagName === "details" && hijos(n).includes(avisos[0]));
  assert.deepEqual(dentro.map((d) => d.className), ["pc-detalle pc-porque"]);
  const [porQue] = dentro;
  const i = porQue.children.indexOf(avisos[0]);
  assert.ok(String(porQue.children[i + 1].className).includes("pc-comparacion"));
});

test("H457 CA3: una época omitida se declara en la ficha, no deja un hueco", async () => {
  const b = BLOQUE_457();
  b.ventanas[0].imagenes = [b.ventanas[0].imagenes[1]];
  b.ventanas[0].omitidas = [{ franja: "1956-1957", texto: "Sin cobertura de ese vuelo." }];
  const ficha = await fichaIndicio457(b);
  assert.equal(porTag(ficha, "img").length, 1);
  assert.ok(ficha.textContent.includes("1956-1957: Sin cobertura de ese vuelo."));
});

test("H457 CA4: sin bloque, o con uno que no valida, no hay sección ni error ni se pinta nada fuera de la lista blanca", async () => {
  const base = (await fichaIndicio457(undefined)).textContent;
  assert.ok(!base.includes(CONFIG.textos.tituloComparacion));
  const malos = [null, {}, "x", [], BLOQUE_457().ventanas];
  const mutar = (f) => {
    const b = BLOQUE_457();
    f(b);
    malos.push(b);
  };
  mutar((b) => { b.aviso = "otro texto"; });
  mutar((b) => { b.ventanas = []; });
  mutar((b) => { b.ventanas[0].imagenes[0].url = "https://ejemplo.org/x.png"; });
  mutar((b) => { b.ventanas[0].imagenes[0].url = "javascript:alert(1)"; });
  mutar((b) => { b.ventanas[0].imagenes[1].atribucion = "Cualquier cosa"; });
  mutar((b) => { b.ventanas[0].imagenes[0].franja = "1975"; });
  for (const m of malos) {
    const ficha = await fichaIndicio457(m);
    assert.equal(ficha.textContent, base);
    assert.equal(porTag(ficha, "img").length, 0);
  }
});

test("H457 CA5: la ficha de un tramo a verificar sigue igual: sin aviso de imágenes limitadas", async () => {
  const ficha = await fichaPulsada(PUBLICADO_IMG, copia(CON_IMG));
  assert.equal(porTag(ficha, "img").length, 2);
  assert.ok(!ficha.textContent.includes(AVISO_457));
  // Un tramo no admite el bloque de indicio (objeto) en lugar de su lista de ventanas.
  const p = { ...copia(SIN_IMG), imagenes_comparacion: BLOQUE_457() };
  assert.equal(porTag(await fichaPulsada(PUBLICADO_IMG, p), "img").length, 0);
});

test("H457 CA6: el texto nuevo no lleva palabras vetadas ni referencias catastrales", async () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  const ficha = await fichaIndicio457(BLOQUE_457());
  for (const t of [ficha.textContent, CONFIG.textos.avisoImagenesLimitadas]) {
    assert.ok(!REFCAT.test(t), t);
    for (const palabra of vetadas) assert.ok(!t.toLowerCase().includes(palabra), `${palabra}: ${t}`);
  }
});

// --- Historia #478: camino actual e indicios de los municipios vecinos, atenuados ---------------
const { ATENUADO } = estilosMod;
const CLAVES_ZONA_478 = ["caminoActual", "indicioBaja", "indicioMedia", "indicioAlta"];

test("H478 CA1: el estilo atenuado es más fino y más translúcido en línea y halo; sin la marca, igual que hoy", () => {
  for (const t of TEMAS) {
    for (const clave of CLAVES) {
      assert.deepEqual(plano(estilo(clave, "normal", t, false)), plano(ESTILOS[t][clave].normal), `${clave} ${t}: sin marca no cambia`);
      const n = estilo(clave, "normal", t);
      const a = estilo(clave, "normal", t, true);
      assert.ok(a.linea.weight < n.linea.weight && a.linea.opacity < n.linea.opacity, `${clave} ${t} línea`);
      assert.ok(a.halo.weight < n.halo.weight && a.halo.opacity < n.halo.opacity, `${clave} ${t} halo`);
      assert.ok(a.halo.weight > a.linea.weight, "el halo sigue rodeando la línea");
      assert.equal(a.linea.color, n.linea.color);
      assert.equal(a.linea.dashArray, n.linea.dashArray);
    }
  }
  assert.ok(Object.isFrozen(ATENUADO.claro) && Object.isFrozen(ATENUADO.oscuro));
});

test("H478 CA2: los indicios atenuados conservan su diferencia de confianza por patrón y grosor", () => {
  for (const t of TEMAS) {
    const [b, m, a] = ["indicioBaja", "indicioMedia", "indicioAlta"].map((c) => estilo(c, "normal", t, true));
    assert.ok(b.linea.weight < m.linea.weight && m.linea.weight < a.linea.weight, t);
    assert.equal(new Set([b, m, a].map((e) => e.linea.dashArray)).size, 3, "tres patrones distintos");
    assert.notEqual(estilo("caminoActual", "normal", t, true).linea.dashArray, b.linea.dashArray);
  }
});

test("H478 CA4: hover y seleccionado no se atenúan (la ficha abierta se ve como siempre)", () => {
  for (const t of TEMAS) {
    for (const clave of CLAVES_ZONA_478) {
      for (const e of ["hover", "seleccionado"]) {
        assert.deepEqual(plano(estilo(clave, e, t, true)), plano(estilo(clave, e, t)), `${clave} ${e} ${t}`);
      }
    }
  }
});

test("H478 CA5: el atenuado sigue siendo visible (opacidad mínima) y distinto del normal en los dos temas", () => {
  for (const t of TEMAS) {
    for (const clave of CLAVES_ZONA_478) {
      const a = estilo(clave, "normal", t, true);
      assert.ok(a.linea.opacity >= 0.4, `${clave} ${t}`);
      assert.ok(a.linea.weight >= 1.5, `${clave} ${t}`);
      assert.ok(estilo(clave, "normal", t).linea.opacity - a.linea.opacity >= 0.2, "diferencia perceptible");
    }
  }
});

test("H478 CA10: el estilo atenuado es idéntico en el espejo del sistema de diseño", async () => {
  const original = await cargarOriginalDiseno();
  for (const clave of ["viasPecuarias", "caminoActual", "trazadoHistorico", "indicioBaja", "indicioMedia", "indicioAlta"]) {
    for (const e of ESTADOS) {
      for (const t of TEMAS) {
        assert.deepEqual(plano(estilo(clave, e, t, true)), plano(original.estilo(clave, e, t, true)), `${clave} ${e} ${t}`);
      }
    }
  }
  assert.deepEqual(plano(ATENUADO), plano(original.ATENUADO));
});

const atenuadoPor = (z, capaId, idMapa) => {
  const entrada = z.mapa.r.anadidas.filter((a) => a.id === capaId).at(-1);
  return entrada.opciones.atenuar({ id: idMapa });
};

test("H478 CA1: camino actual e indicios: atenuados los de vecinos, normales los del elegido", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  for (const capa of ["camino_actual", "discrepancias"]) {
    assert.equal(atenuadoPor(z, capa, `${Z(1)}:t1`), false, `${capa} elegido`);
    assert.equal(atenuadoPor(z, capa, `${Z(2)}:t1`), true, `${capa} vecino`);
  }
});

test("H478 CA3: cambiar de municipio con vecinos cargados intercambia el estilo sin pedir nada de lo ya cargado", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  const anadidas = z.mapa.r.anadidas.length;
  z.pedidas.length = 0;
  await z.ctl.elegirMunicipio(Z(2));
  for (const capa of ["camino_actual", "discrepancias"]) {
    const rea = z.mapa.r.reestiladas.filter((x) => x.id === capa).at(-1);
    assert.equal(rea.atenuar({ id: `${Z(1)}:t1` }), true, "el antiguo elegido pasa a atenuado");
    assert.equal(rea.atenuar({ id: `${Z(2)}:t1` }), false, "el nuevo, a normal");
    assert.ok(!peticiones(z, capa).includes(rutaZ(capa, 1)) && !peticiones(z, capa).includes(rutaZ(capa, 2)), "lo cargado no se pide otra vez");
  }
  assert.equal(z.mapa.r.anadidas.length, anadidas, "no se redibuja ninguna capa de zona por el cambio");
});

test("H478 CA6: el recuento es el del elegido y se actualiza al cambiar sin pedir de nuevo", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  assert.equal(z.vista.recuentos.camino_actual, 2, "no los 4 cargados");
  assert.equal(z.vista.recuentos.discrepancias, 1);
  z.pedidas.length = 0;
  await z.ctl.elegirMunicipio(Z(2));
  assert.equal(z.vista.recuentos.camino_actual, 2);
  assert.equal(z.vista.recuentos.discrepancias, 1);
  assert.deepEqual(peticiones(z, "camino_actual").filter((r) => r === rutaZ("camino_actual", 1) || r === rutaZ("camino_actual", 2)), []);
});

test("H478 CA7: vías pecuarias y capas por municipio no se atenúan ni se reestilan", async () => {
  const z = controladorZona();
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  await z.ctl.elegirMunicipio(Z(2));
  for (const a of z.mapa.r.anadidas.filter((x) => !["camino_actual", "discrepancias", "discrepancias_informativas"].includes(x.id))) {
    assert.equal(a.opciones.atenuar, undefined, a.id);
  }
  assert.deepEqual([...new Set(z.mapa.r.reestiladas.map((x) => x.id))].sort(), ["camino_actual", "discrepancias", "discrepancias_informativas"]);
});

test("H478 CA8/CA9: el enlace sigue señalando un municipio y un fallo de un vecino se avisa igual", async () => {
  const z = controladorZona({ fallan: [rutaZ("camino_actual", 2)] });
  await z.ctl.iniciar({ municipio: Z(1), tramo: "t1" });
  assert.deepEqual(ultima(z.enlaces), { municipio: Z(1), tramo: "t1" });
  assert.ok(z.vista.mensaje.includes(mensajeErrorCapaDe(CAMINO, INDICE_Z.municipios[1])), z.vista.mensaje);
  assert.equal(z.vista.estados.camino_actual, "error_parcial");
});

function capaAtenuable() {
  const { reg, mapa } = mapaReal();
  const geojson = coleccionDe(
    { ...feat(lineaDe(SEGMENTO)), id: "a:1" },
    { ...feat(lineaDe(SEGMENTO)), id: "b:1" },
  );
  const pulsadas = [];
  const desde = reg.geojsons.length;
  mapa.anadirCapa("camino_actual", geojson, {
    clave: "caminoActual",
    alPulsar: (p, id) => pulsadas.push(id),
    atenuar: (f) => f.id.startsWith("b:"),
  });
  const [halo, linea, diana] = reg.geojsons.slice(desde);
  return { mapa, halo, linea, diana, pulsadas };
}

test("H478 CA1/CA3: el mapa pinta atenuados los rasgos marcados y reestilar los intercambia sin recrear la capa", () => {
  const c = capaAtenuable();
  const n = estiloTrazado("caminoActual", "normal", "claro", false);
  const a = estiloTrazado("caminoActual", "normal", "claro", false, true);
  assert.deepEqual(plano(c.linea.subcapas[0].ultimoEstilo), plano(n.linea));
  assert.deepEqual(plano(c.linea.subcapas[1].ultimoEstilo), plano(a.linea));
  assert.deepEqual(plano(c.halo.subcapas[1].ultimoEstilo), plano(a.halo));
  c.mapa.reestilar("camino_actual", (f) => f.id.startsWith("a:"));
  assert.deepEqual(plano(c.linea.subcapas[0].ultimoEstilo), plano(a.linea));
  assert.deepEqual(plano(c.linea.subcapas[1].ultimoEstilo), plano(n.linea));
  assert.deepEqual(plano(c.halo.subcapas[0].ultimoEstilo), plano(a.halo));
});

test("H478 CA4: pulsar un rasgo atenuado (también su diana ancha) abre la ficha y lo pinta como seleccionado normal", () => {
  const c = capaAtenuable();
  const normal = ESTILOS.claro.caminoActual.normal;
  const sub = c.diana.subcapas[1];
  assert.equal(sub.estiloInicial.opacity, 0, "la diana es invisible");
  assert.ok(sub.estiloInicial.weight >= normal.halo.weight, "no menos área pulsable que el trazo normal con su halo");
  assert.ok(sub.estiloInicial.weight >= 10);
  sub.disparar("click");
  assert.deepEqual(c.pulsadas, ["b:1"]);
  assert.deepEqual(plano(c.linea.subcapas[1].ultimoEstilo), plano(estiloTrazado("caminoActual", "seleccionado", "claro", false).linea));
  c.mapa.deseleccionar();
  assert.deepEqual(plano(c.linea.subcapas[1].ultimoEstilo), plano(estiloTrazado("caminoActual", "normal", "claro", false, true).linea));
});

test("H478: una capa sin `atenuar` no lleva diana ni cambia de estructura", () => {
  const { reg, mapa } = mapaReal();
  const desde = reg.geojsons.length;
  mapa.anadirCapa("vias_pecuarias", coleccionDe({ ...feat(lineaDe(SEGMENTO)), id: "1" }), { clave: "viasPecuarias", alPulsar: () => null });
  assert.equal(reg.geojsons.length - desde, 2);
});

// --- historia #480: medición de visitas (medicion.js, puro) -----------------------------------

const medicionMod = await importar("medicion.js");
const ENDPOINT_PRUEBA = "https://prueba.goatcounter.com/count";
const CONFIG_MEDICION = Object.freeze({ ...CONFIG.medicion, endpoint: ENDPOINT_PRUEBA });
const ENTORNO_OK = Object.freeze({
  hostname: "pasocomun.org",
  webdriver: false,
  gpc: undefined,
  dnt: null,
  recorriendo: false,
  referrer: "",
});

function medidorDoble({ entorno = {}, enviar = null, activa = true, config = CONFIG_MEDICION } = {}) {
  const urls = [];
  const actual = { ...ENTORNO_OK, ...entorno };
  const medidor = medicionMod.crearMedidor({
    config,
    activa,
    entorno: () => actual,
    enviar: enviar ?? ((url) => {
      urls.push(url);
      return Promise.resolve();
    }),
  });
  return { medidor, urls, actual };
}

function conEspias(cuerpo) {
  const llamadas = [];
  const espia = (nombre) => (...args) => llamadas.push([nombre, args]);
  const guardados = {};
  const poner = (nombre, valor) => {
    guardados[nombre] = Object.getOwnPropertyDescriptor(globalThis, nombre);
    Object.defineProperty(globalThis, nombre, { value: valor, configurable: true, writable: true });
  };
  const almacen = (n) =>
    new Proxy({}, {
      get: (_, p) => espia(`${n}.${String(p)}`),
      set: () => {
        llamadas.push([`${n}.set`]);
        return true;
      },
    });
  poner("fetch", espia("fetch"));
  poner("XMLHttpRequest", function XHR() {
    llamadas.push(["XMLHttpRequest"]);
  });
  poner("navigator", { sendBeacon: espia("sendBeacon") });
  poner("localStorage", almacen("localStorage"));
  poner("sessionStorage", almacen("sessionStorage"));
  poner("indexedDB", almacen("indexedDB"));
  poner("document", {
    get cookie() {
      llamadas.push(["cookie.get"]);
      return "";
    },
    set cookie(_v) {
      llamadas.push(["cookie.set"]);
    },
  });
  try {
    cuerpo();
  } finally {
    for (const [nombre, descriptor] of Object.entries(guardados)) {
      if (descriptor) Object.defineProperty(globalThis, nombre, descriptor);
      else delete globalThis[nombre];
    }
  }
  return llamadas;
}

test("H480 CA1: una sola visita con p=/ y nada en cookies ni almacenamiento", () => {
  let d;
  const llamadas = conEspias(() => {
    d = medidorDoble();
    d.medidor.visita();
    d.medidor.visita(); // una por carga
  });
  assert.deepEqual(llamadas, [], "ni fetch global, ni cookies, ni almacenamiento");
  assert.deepEqual(d.urls, [`${ENDPOINT_PRUEBA}?p=%2F`]);
  const url = new URL(d.urls[0]);
  assert.deepEqual([...url.searchParams.keys()], ["p"]);
  assert.equal(url.searchParams.get("p"), "/");
});

test("H480 CA1: la visita no lleva la consulta, la dirección ni el título", () => {
  const d = medidorDoble({ entorno: { referrer: "https://pasocomun.org/?municipio=28043&tramo=0123456789abcdef" } });
  d.medidor.visita();
  assert.equal(d.urls.length, 1);
  assert.ok(!d.urls[0].includes("municipio"), d.urls[0]);
  assert.ok(!d.urls[0].includes("28043"), d.urls[0]);
  assert.ok(!/[?&](t|q|s|b)=/.test(d.urls[0]), d.urls[0]);
});

test("H480 CA2: un fetch que rechaza, que lanza o que tarda no rompe nada ni se reintenta", async () => {
  const rechazos = [];
  const oyente = (motivo) => rechazos.push(motivo);
  process.on("unhandledRejection", oyente);
  try {
    let intentos = 0;
    const rechaza = medidorDoble({
      enviar: () => {
        intentos += 1;
        return Promise.reject(new TypeError("Failed to fetch"));
      },
    });
    rechaza.medidor.visita();
    rechaza.medidor.estado({ municipio: "28043", tramo: null });
    let lanzadas = 0;
    const lanza = medidorDoble({
      enviar: () => {
        lanzadas += 1;
        throw new TypeError("bloqueada");
      },
    });
    assert.doesNotThrow(() => lanza.medidor.visita());
    assert.doesNotThrow(() => lanza.medidor.estado({ municipio: "28043", tramo: null }));
    assert.doesNotThrow(() => lanza.medidor.estado({ municipio: "28043", tramo: null }));
    let pendiente = 0;
    const tarda = medidorDoble({
      enviar: () => {
        pendiente += 1;
        return new Promise(() => {}); // nunca termina
      },
    });
    const r = tarda.medidor.visita();
    assert.equal(r, undefined, "la carga no espera a la medición");
    const roto = medicionMod.crearMedidor({
      config: CONFIG_MEDICION,
      activa: true,
      entorno: () => {
        throw new Error("entorno roto");
      },
      enviar: () => Promise.resolve(),
    });
    assert.doesNotThrow(() => roto.visita());
    assert.doesNotThrow(() => roto.estado({ municipio: "28043", tramo: null }));
    await new Promise((resolver) => setTimeout(resolver, 20));
    assert.equal(intentos, 2, "visita y evento, sin reintentos");
    assert.equal(lanzadas, 2, "el mismo evento no se repite y no se reintenta");
    assert.equal(pendiente, 1);
    assert.deepEqual(rechazos, []);
  } finally {
    process.off("unhandledRejection", oyente);
  }
});

test("H480 CA5: eventoDeEstado da municipio, ficha o vía y null con otra forma", () => {
  const { eventoDeEstado } = medicionMod;
  assert.equal(eventoDeEstado({ municipio: "28043", tramo: null }), "municipio-28043");
  assert.equal(eventoDeEstado({ municipio: "28043" }), "municipio-28043");
  assert.equal(eventoDeEstado({ municipio: "28043", tramo: "0123456789abcdef" }), "ficha-0123456789abcdef");
  assert.equal(eventoDeEstado({ municipio: "28043", tramo: "2805203" }), "via-2805203");
  assert.equal(eventoDeEstado({ municipio: "28043", tramo: "2805203,2" }), "via-2805203-2");
  for (const malo of [
    {},
    { municipio: null, tramo: null },
    { municipio: null, tramo: "0123456789abcdef" },
    { municipio: "2804", tramo: null },
    { municipio: "28043x", tramo: null },
    { municipio: 28043, tramo: null },
    { municipio: "28043", tramo: "0123456789ABCDEF" },
    { municipio: "28043", tramo: "0123456789abcde" },
    { municipio: "28043", tramo: "2805203,123" },
    { municipio: "28043", tramo: "280520" },
    { municipio: "28043", tramo: "../x" },
    { municipio: "28043", tramo: 7 },
  ]) {
    assert.equal(eventoDeEstado(malo), null, JSON.stringify(malo));
  }
  assert.equal(eventoDeEstado(), null);
});

test("H480 CA5: eventoDeEstado coincide con lo que admite enlace.js", () => {
  const { eventoDeEstado } = medicionMod;
  const municipios = ["28043", "2804", "280430", "abcde", ""];
  const tramos = [null, "0123456789abcdef", "0123456789ABCDEF", "2805203", "2805203,2", "2805203,22", "2805203,222", "28052O3", "x"];
  for (const municipio of municipios) {
    for (const tramo of tramos) {
      // El enlace conserva el estado tal cual ⇔ hay evento.
      const leido = leerEnlace(escribirEnlace({ municipio, tramo }));
      const conservado = leido.municipio === municipio && leido.tramo === tramo;
      const nombre = eventoDeEstado({ municipio, tramo });
      assert.equal(nombre !== null, conservado, JSON.stringify({ municipio, tramo }));
    }
  }
  const enlace = readFileSync(join(SITE_DIR, "enlace.js"), "utf8");
  const medicion = readFileSync(join(SITE_DIR, "medicion.js"), "utf8");
  assert.ok(enlace.includes("const INE = /^\\d{5}$/;"));
  // #459: el id de indicio admite el sufijo de colisión «-N»; la medición no lo cuenta (no es
  // un id que el visor escriba: el controlador lo reescribe al id del tramo).
  assert.ok(enlace.includes("const TRAMO = /^(?:[0-9a-f]{16}(?:-[1-9]\\d*)?|[0-9A-Z]{7}(?:,\\d{1,2})?)$/;"));
  assert.ok(medicion.includes("const INE = /^\\d{5}$/;"));
  assert.ok(medicion.includes("const FICHA = /^[0-9a-f]{16}$/;"));
  assert.ok(medicion.includes("const VIA = /^[0-9A-Z]{7}(?:,\\d{1,2})?$/;"));
});

test("H480 CA5: cada nombre una vez por carga y como mucho maxEventos en total", () => {
  assert.equal(CONFIG.medicion.maxEventos, 30);
  const d = medidorDoble();
  d.medidor.estado({ municipio: "28043", tramo: null });
  d.medidor.estado({ municipio: "28043", tramo: null });
  d.medidor.estado({ municipio: "28043", tramo: "2805203,2" });
  d.medidor.estado({ municipio: "28043", tramo: "0123456789abcdef" });
  d.medidor.estado({ municipio: "28043", tramo: "no-vale" });
  d.medidor.estado({ municipio: null, tramo: null });
  assert.deepEqual(d.urls, [
    `${ENDPOINT_PRUEBA}?p=municipio-28043&e=true`,
    `${ENDPOINT_PRUEBA}?p=via-2805203-2&e=true`,
    `${ENDPOINT_PRUEBA}?p=ficha-0123456789abcdef&e=true`,
  ]);
  for (let i = 0; i < 40; i += 1) {
    d.medidor.estado({ municipio: "28043", tramo: i.toString(16).padStart(16, "0") });
  }
  assert.equal(d.urls.length, 30);
  const registro = medicionMod.crearRegistroEventos(2);
  assert.deepEqual(["a", "a", "b", "c", "b"].map((n) => registro.admitir(n)), [true, false, true, false, false]);
  for (const url of d.urls) {
    const u = new URL(url);
    assert.deepEqual([...u.searchParams.keys()], ["p", "e"], "los eventos nunca llevan r");
  }
});

test("H480 CA6: medicion.js es puro y urlDeMedicion solo admite p, e y r", () => {
  const fuente = readFileSync(join(SITE_DIR, "medicion.js"), "utf8").replace(/^\s*\/\/.*$/gm, "");
  for (const prohibido of [
    "fetch", "document", "navigator", "location", "geolocation", "localStorage", "sessionStorage",
    "indexedDB", "cookie", "XMLHttpRequest", "sendBeacon", "import ", "import(", "globalThis", "window",
    "history", "goatcounter",
  ]) {
    assert.ok(!fuente.includes(prohibido), prohibido);
  }
  const { urlDeMedicion } = medicionMod;
  assert.equal(urlDeMedicion(ENDPOINT_PRUEBA, { ruta: "/" }), `${ENDPOINT_PRUEBA}?p=%2F`);
  assert.equal(urlDeMedicion(ENDPOINT_PRUEBA, { ruta: "/", referente: "www.ejemplo.org" }), `${ENDPOINT_PRUEBA}?p=%2F&r=www.ejemplo.org`);
  assert.equal(urlDeMedicion(ENDPOINT_PRUEBA, { ruta: "municipio-28043", evento: true }), `${ENDPOINT_PRUEBA}?p=municipio-28043&e=true`);
  const malos = [
    [ENDPOINT_PRUEBA, { ruta: "/", t: "título" }],
    [ENDPOINT_PRUEBA, { ruta: "/", s: "1920,1080" }],
    [ENDPOINT_PRUEBA, { ruta: "/", posicion: [-3.4, 40.1] }],
    [ENDPOINT_PRUEBA, { ruta: "/?municipio=28043" }],
    [ENDPOINT_PRUEBA, { ruta: "/x" }],
    [ENDPOINT_PRUEBA, { ruta: "municipio-28043" }],
    [ENDPOINT_PRUEBA, { ruta: "/", evento: true }],
    [ENDPOINT_PRUEBA, { ruta: "aviso-123", evento: true }],
    [ENDPOINT_PRUEBA, { ruta: "municipio-28043", evento: true, referente: "a.org" }],
    [ENDPOINT_PRUEBA, { ruta: "/", referente: "https://a.org/x" }],
    [ENDPOINT_PRUEBA, { ruta: "/", evento: "true" }],
    [`${ENDPOINT_PRUEBA}?x=1`, { ruta: "/" }],
    ["http://prueba.goatcounter.com/count", { ruta: "/" }],
    [null, { ruta: "/" }],
  ];
  for (const [endpoint, opciones] of malos) {
    assert.throws(() => urlDeMedicion(endpoint, opciones), JSON.stringify(opciones));
  }
});

test("H480 CA6: con el modo recorrer activo no sale ningún evento ni la visita", () => {
  const d = medidorDoble({ entorno: { recorriendo: true } });
  d.medidor.visita();
  d.medidor.estado({ municipio: "28043", tramo: "2805203" });
  assert.deepEqual(d.urls, []);
  // Se lee en cada envío: al dejar de recorrer vuelve a contar.
  d.actual.recorriendo = false;
  d.medidor.estado({ municipio: "28043", tramo: "2805203" });
  assert.deepEqual(d.urls, [`${ENDPOINT_PRUEBA}?p=via-2805203&e=true`]);
  d.actual.recorriendo = true;
  d.medidor.estado({ municipio: "28043", tramo: null });
  assert.equal(d.urls.length, 1);
});

test("H480 CA8: con el interruptor apagado o sin endpoint no sale ninguna petición", () => {
  const apagado = medidorDoble({ activa: false });
  apagado.medidor.visita();
  apagado.medidor.estado({ municipio: "28043", tramo: null });
  assert.deepEqual(apagado.urls, []);
  const sinEndpoint = medidorDoble({ config: CONFIG.medicion });
  assert.equal(CONFIG.medicion.endpoint, null);
  sinEndpoint.medidor.visita();
  sinEndpoint.medidor.estado({ municipio: "28043", tramo: null });
  assert.deepEqual(sinEndpoint.urls, []);
});

test("H480 CA9: puedeMedir solo con el dominio exacto, sin webdriver, GPC, DNT ni modo recorrer", () => {
  const { puedeMedir } = medicionMod;
  const base = { activa: true, dominio: "pasocomun.org", hostname: "pasocomun.org", webdriver: false, gpc: false, dnt: null, recorriendo: false };
  assert.equal(puedeMedir(base), true);
  assert.equal(puedeMedir({ ...base, webdriver: undefined, gpc: undefined, dnt: "0" }), true);
  for (const cambio of [
    { activa: false },
    { activa: "true" },
    { hostname: "localhost" },
    { hostname: "127.0.0.1" },
    { hostname: "murcialito.github.io" },
    { hostname: "www.pasocomun.org" },
    { hostname: "pasocomun.org.ejemplo.com" },
    { hostname: "" },
    { dominio: "" },
    { webdriver: true },
    { gpc: true },
    { dnt: "1" },
    { recorriendo: true },
  ]) {
    assert.equal(puedeMedir({ ...base, ...cambio }), false, JSON.stringify(cambio));
  }
  assert.equal(puedeMedir(), false);
  for (const entorno of [{ hostname: "localhost" }, { webdriver: true }, { gpc: true }, { dnt: "1" }]) {
    const d = medidorDoble({ entorno });
    d.medidor.visita();
    d.medidor.estado({ municipio: "28043", tramo: null });
    assert.deepEqual(d.urls, [], JSON.stringify(entorno));
  }
});

test("H480 CA10: el referente se recorta a su host y solo si es de otro sitio", () => {
  const { hostReferente } = medicionMod;
  assert.equal(hostReferente("https://www.ejemplo.org/a?b", "pasocomun.org"), "www.ejemplo.org");
  assert.equal(hostReferente("http://Foro.Ejemplo.ORG:8080/hilo#x", "pasocomun.org"), "foro.ejemplo.org");
  for (const malo of ["", null, undefined, "no es una url", "/relativa", "https://pasocomun.org/?municipio=28043", "javascript:alert(1)", "data:text/plain,hola", "file:///etc/passwd"]) {
    assert.equal(hostReferente(malo, "pasocomun.org"), null, String(malo));
  }
  const d = medidorDoble({ entorno: { referrer: "https://www.ejemplo.org/a?b" } });
  d.medidor.visita();
  d.medidor.estado({ municipio: "28043", tramo: null });
  assert.deepEqual(d.urls, [
    `${ENDPOINT_PRUEBA}?p=%2F&r=www.ejemplo.org`,
    `${ENDPOINT_PRUEBA}?p=municipio-28043&e=true`,
  ]);
  const propio = medidorDoble({ entorno: { referrer: "https://pasocomun.org/?municipio=28043" } });
  propio.medidor.visita();
  assert.deepEqual(propio.urls, [`${ENDPOINT_PRUEBA}?p=%2F`]);
});

// --- Historia #490: aviso en la capa «Camino actual» --------------------------------------------
// Textos literales aprobados por el fundador en la issue el 2026-12-02 (CA3: carácter a carácter).
const NOTA_490 = "Camino sobre el terreno según el IGN. No indica que sea público";
const TEXTO_FICHA_490 =
  "Camino sin asfaltar que existe sobre el terreno según la red de transporte del IGN. El IGN registra los caminos que se ven, sean públicos o privados: estar en esta capa no indica que el camino sea público ni que se pueda pasar.";

test("H490 CA1: la capa «Camino actual» lleva la nota aprobada, en la config y en el panel", () => {
  assert.equal(CAMINO.nota, NOTA_490);
  const html = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "index.html"), "utf8");
  assert.ok(html.includes(`<span class="pc-capa__desc">${NOTA_490}</span>`), "la descripción del panel es la nota");
});

test("H490 CA2: la ficha de un tramo de «Camino actual» incluye el textoFicha aprobado, literal", async () => {
  assert.equal(CAMINO.textoFicha, TEXTO_FICHA_490);
  const { mapa, vista } = await iniciado();
  const camino = mapa.r.anadidas.find((a) => a.id === "camino_actual");
  assert.ok(camino, "la capa de camino actual se añade al mapa");
  camino.opciones.alPulsar(TRAMPA, null);
  assert.equal(vista.ficha.ficha.texto, TEXTO_FICHA_490);
});

// --- Historia #459: indicios por tramos; enlaces con un id antiguo ------------------------------
// Fichero SINTÉTICO con la forma de `indicios_por_tramo@1`: dos tramos del indicio ID_A (el primero,
// el de menor km), un tramo del indicio con sufijo de colisión «ID_A-2» y un indicio sin eje.
const T1 = "1111111111111111";
const T2 = "2222222222222222";
const T3 = "3333333333333333";
const SIN_EJE = "4444444444444444";
const tramoCon = (via, ini, fin) => ({ estado: "con_eje", via, km_inicio: ini, km_fin: fin });
function ficheroPorTramos() {
  return conIds(
    coleccion(
      propsIndicio({ indicio: ID_A, ids_anteriores: [ID_A], tramo: tramoCon("vp-2804303", 0.004, 3.378) }),
      propsIndicio({ indicio: ID_A, ids_anteriores: [ID_A], tramo: tramoCon("vp-2804303", 5.819, 9.677), confianza: "alta" }),
      propsIndicio({ indicio: `${ID_A}-2`, ids_anteriores: [`${ID_A}-2`], tramo: tramoCon("vp-2804304", 0.1, 0.4) }),
      propsIndicio({ indicio: SIN_EJE, ids_anteriores: [], tramo: { estado: "sin_eje", via: null, motivo: "sin_eje_via_no_pecuaria", detalle: null } }),
    ),
    T1,
    T2,
    T3,
    SIN_EJE,
  );
}
async function abrirEnlace(coleccionIndicios, tramo) {
  const enlacesEscritos = [];
  const { cargar } = cargadorIndicios(coleccionIndicios);
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA, alCambiarEnlace: (e) => enlacesEscritos.push(e) });
  await ctl.iniciar({ municipio: A.ine, tramo });
  return { ctl, mapa, vista, enlacesEscritos };
}

test("H459 CA4: el enlace admite el sufijo de colisión «-N» de un id de indicio", () => {
  assert.deepEqual(leerEnlace(`?municipio=28043&tramo=${ID_A}-2`), { municipio: "28043", tramo: `${ID_A}-2`, modo: null });
  assert.deepEqual(leerEnlace(`?municipio=28043&tramo=${ID_A}-12`), { municipio: "28043", tramo: `${ID_A}-12`, modo: null });
  for (const malo of [`${ID_A}-0`, `${ID_A}-`, `${ID_A}-02`, `${ID_A}-x`, `2804303-2`]) {
    assert.equal(leerEnlace(`?municipio=28043&tramo=${malo}`).tramo, null, malo);
  }
  assert.equal(escribirEnlace({ municipio: "28043", tramo: `${ID_A}-2` }), `?municipio=28043&tramo=${ID_A}-2`);
});

test("H459 CA4: un id antiguo abre el primer tramo del fichero que lo lleva y reescribe el enlace", async () => {
  const { ctl, mapa, vista, enlacesEscritos } = await abrirEnlace(ficheroPorTramos(), ID_A);
  assert.equal(vista.ficha.id, T1, "el de menor km, el primero en el orden del fichero");
  assert.equal(vista.ficha.ficha.confianza, "confianza media");
  assert.deepEqual(ultima(mapa.r.selecciones), ["discrepancias", `${A.ine}:${T1}`]);
  assert.deepEqual(ultima(enlacesEscritos), { municipio: A.ine, tramo: T1 });
  assert.equal(ctl.estado.capas.discrepancias.visible, true);
  assert.notEqual(vista.mensaje, CONFIG.textos.tramoNoPublicado);
});

test("H459 CA4: un id antiguo con sufijo de colisión «-2» abre su tramo", async () => {
  const { vista, enlacesEscritos } = await abrirEnlace(ficheroPorTramos(), `${ID_A}-2`);
  assert.equal(vista.ficha.id, T3);
  assert.deepEqual(ultima(enlacesEscritos), { municipio: A.ine, tramo: T3 });
});

test("H459 CA4: un id nuevo abre su tramo; un indicio sin eje se abre con su id de siempre", async () => {
  const nuevo = await abrirEnlace(ficheroPorTramos(), T2);
  assert.equal(nuevo.vista.ficha.id, T2);
  assert.equal(nuevo.vista.ficha.ficha.confianza, "confianza alta");
  assert.deepEqual(ultima(nuevo.enlacesEscritos), { municipio: A.ine, tramo: T2 });
  const sinEje = await abrirEnlace(ficheroPorTramos(), SIN_EJE);
  assert.equal(sinEje.vista.ficha.id, SIN_EJE);
});

test("H459 CA4: un id que no está en ningún sitio sigue diciendo que el tramo ya no está publicado", async () => {
  const { vista } = await abrirEnlace(ficheroPorTramos(), ID_B);
  assert.equal(vista.ficha, null);
  assert.equal(vista.mensaje, CONFIG.textos.tramoNoPublicado);
  assert.equal(CONFIG.textos.tramoNoPublicado, "Ese tramo ya no está publicado en este municipio.");
});

test("H459 CA4: un fichero del formato anterior (sin ids_anteriores) se sigue leyendo igual", async () => {
  const antiguo = conIds(coleccion(propsIndicio(), propsIndicio({ confianza: "alta" })), ID_A, ID_B);
  const abierto = await abrirEnlace(antiguo, ID_B);
  assert.equal(abierto.vista.ficha.id, ID_B);
  const ausente = await abrirEnlace(antiguo, T1);
  assert.equal(ausente.vista.ficha, null);
  assert.equal(ausente.vista.mensaje, CONFIG.textos.tramoNoPublicado);
  // `ids_anteriores` que no es una lista de cadenas no resuelve nada.
  const roto = conIds(coleccion(propsIndicio({ ids_anteriores: ID_A }), propsIndicio({ ids_anteriores: [7, ID_A] })), T1, T2);
  const sinResolver = await abrirEnlace(roto, ID_A);
  assert.equal(sinResolver.vista.ficha, null);
  assert.equal(sinResolver.vista.mensaje, CONFIG.textos.tramoNoPublicado);
});

// --- Historia #460: el visor muestra los indicios por tramos ordenados con km (nombres «H460 CA<n>:») ----
// Todo el bloque va entre llaves: sus ayudantes (`porClase` por token de clase) no pisan los de otras historias.
{
// Ficheros SINTÉTICOS con la forma de `indicios_por_tramo@1` (ADR 0097). Textos aprobados el 2026-12-02.
const TEXTOS_460 = {
  titulo: "Partes de esta zona por comprobar",
  muyCorto: "muy corto (menos de 50 m)",
  herencia:
    "La ficha, las fuentes, el estado jurídico y las imágenes son los de la zona completa, que abarca {n} tramos. No son específicos de este tramo.",
  sinEje:
    "Esta zona no se ha podido ordenar a lo largo de una vía, así que se muestra completa, sin tramos ni kilómetros.",
  anterior: "Tramo anterior",
  siguiente: "Tramo siguiente",
};
const AVISO_KM_460 = "Los km se cuentan desde el extremo oeste de la vía; son orientativos (sintético).";
const U1 = "a000000000000001";
const U2 = "a000000000000002";
const U3 = "a000000000000003";
const U4 = "a000000000000004";
const U5 = "a000000000000005";
const U6 = "a000000000000006";
const km460 = (n) => String(n).replace(".", ",");
const tramo460 = (via, ini, fin, extra = {}) => ({
  estado: "con_eje",
  via,
  km_inicio: ini,
  km_fin: fin,
  longitud_m: Math.round((fin - ini) * 1000),
  muy_corto: false,
  rotulo: `km ${km460(ini)}–${km460(fin)} · Cobertura parcial entre fuentes · Municipio sintético A`,
  aviso: AVISO_KM_460,
  ...extra,
});
// Indicio ID_A: tres tramos de la vía conocida (los dos últimos con los mismos km) y uno muy corto de
// otra vía distinta; otro indicio con un solo tramo; un sin eje.
function fichero460() {
  return conIds(
    coleccion(
      propsIndicio({ indicio: ID_A, ids_anteriores: [ID_A], tramo: tramo460("vp-sint-a", 0.004, 3.378) }),
      propsIndicio({ indicio: ID_A, tramo: tramo460("vp-sint-a", 5.819, 9.677), confianza: "alta" }),
      propsIndicio({ indicio: ID_A, tramo: tramo460("vp-sint-a", 5.819, 9.677), confianza: "baja" }),
      propsIndicio({ indicio: ID_A, tramo: tramo460("vp-desconocida", 0.1, 0.13, { muy_corto: true, longitud_m: 30 }) }),
      propsIndicio({ indicio: ID_B, tramo: tramo460("vp-sint-b", 1, 1.5) }),
      propsIndicio({ indicio: SIN_EJE, ids_anteriores: [], tramo: { estado: "sin_eje", via: null, motivo: "sin_eje_sin_geometria", detalle: "ramificado" } }),
    ),
    U1, U2, U3, U4, U5, U6,
  );
}
const viasConIds460 = () => ({
  ...VIAS405,
  vias: VIAS405.vias.map((v, i) => ({ ...v, id: i === 0 ? "vp-sint-a" : v.id })),
});

async function abrir460(col = fichero460(), tramo = U1, { vias = viasConIds460() } = {}) {
  const { cargar } = cargadorIndicios(col);
  const enlaces = [];
  const mapa = crearMapaDoble();
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const ctl = crearControlador({
    mapa,
    cargarJson: async (ruta) => (ruta.endsWith("vias.json") ? vias : cargar(ruta)),
    vista,
    config: CONFIG_HEREDADA,
    alCambiarEnlace: (e) => enlaces.push(e),
  });
  vista.conectar({ alElegirTramo: (id) => ctl.elegirTramo(id) });
  await ctl.iniciar({ municipio: A.ine, tramo });
  return {
    ctl, mapa, doc, vista, enlaces,
    get ficha() { return doc.elementos["ficha-cuerpo"]; },
    get titulo() { return doc.elementos["ficha-titulo"].textContent; },
    get filas() { return hijos(doc.elementos["ficha-cuerpo"]).filter((n) => String(n.className).split(" ").includes("pc-tramos__fila")); },
  };
}
const porClase = (nodo, clase) => hijos(nodo).filter((n) => String(n.className).split(" ").includes(clase));
const botonesTramo = (d) => porClase(d.ficha, "pc-tramos__paso");

test("H460 CA1: el título es el rótulo tal cual, la vía solo si se conoce, y el aviso de km visible", async () => {
  const d = await abrir460();
  assert.equal(d.titulo, tramo460("vp-sint-a", 0.004, 3.378).rotulo);
  const via = porClase(d.ficha, "pc-tramos__via");
  assert.equal(via.length, 1);
  assert.equal(via[0].textContent, "Vía Cordel sintético de prueba");
  const km = porClase(d.ficha, "pc-tramos__km");
  assert.equal(km[0].textContent, AVISO_KM_460);
  assert.equal(hijos(d.ficha).filter((n) => n.tagName === "details" && hijos(n).includes(km[0])).length, 0);
  // Vía que `vias.json` no conoce, o sin vias.json: sin la línea «Vía».
  const otra = await abrir460(fichero460(), U4);
  assert.equal(porClase(otra.ficha, "pc-tramos__via").length, 0);
  const sinVias = await abrir460(fichero460(), U1, { vias: "x" });
  assert.equal(porClase(sinVias.ficha, "pc-tramos__via").length, 0);
  assert.equal(sinVias.titulo, tramo460("vp-sint-a", 0.004, 3.378).rotulo);
});

test("H460 CA2: la lista, en el orden del fichero, con rótulo corto, longitud y marca; el abierto es aria-current", async () => {
  const d = await abrir460(fichero460(), U2);
  const [zona] = porClase(d.ficha, "pc-zona");
  assert.equal(zona.children[0].textContent, "Tramos de esta zona (4)");
  assert.equal(porClase(d.ficha, "pc-tramos")[0].getAttribute("aria-label"), TEXTOS_460.titulo);
  const filas = d.filas;
  assert.equal(filas.length, 4, "solo los tramos del indicio abierto");
  assert.deepEqual(filas.map((f) => porClase(f, "pc-tramos__rotulo")[0].textContent), ["km 0,004–3,378", "km 5,819–9,677", "km 5,819–9,677", "km 0,1–0,13"]);
  assert.deepEqual(filas.map((f) => porClase(f, "pc-tramos__longitud")[0].textContent), ["3,374 km", "3,858 km", "3,858 km", "30 m"]);
  assert.deepEqual(filas.map((f) => f.tagName), ["button", "span", "button", "button"]);
  assert.equal(filas[1].getAttribute("aria-current"), "true");
  assert.equal(filas.filter((f) => f.getAttribute("aria-current") !== null).length, 1);
  assert.equal(hijos(d.ficha).filter((n) => n.tagName === "ol").length, 1);
  // Con un solo tramo no hay lista ni botones.
  const solo = await abrir460(fichero460(), U5);
  assert.equal(solo.filas.length, 0);
  assert.equal(botonesTramo(solo).length, 0);
  assert.ok(!solo.ficha.textContent.includes(TEXTOS_460.titulo));
});

test("H460 CA3: otra fila abre su propio tramo, sin cambiar de municipio; anterior/siguiente y extremos", async () => {
  const d = await abrir460();
  const antes = d.ctl.estado.actual;
  // Dos tramos con vía y km coincidentes (U2 y U3): cada fila abre el suyo.
  d.filas[2].disparar("click");
  assert.equal(d.ctl.estado.seleccion.id, `${A.ine}:${U3}`);
  assert.deepEqual(ultima(d.mapa.r.selecciones), ["discrepancias", `${A.ine}:${U3}`]);
  assert.deepEqual(ultima(d.mapa.r.encuadresRasgo), ["discrepancias", `${A.ine}:${U3}`]);
  assert.deepEqual(ultima(d.enlaces), { municipio: A.ine, tramo: U3 });
  assert.equal(d.ctl.estado.actual, antes);
  assert.equal(d.filas[2].getAttribute("aria-current"), "true");
  d.filas[1].disparar("click");
  assert.deepEqual(ultima(d.enlaces), { municipio: A.ine, tramo: U2 });
  // Un tramo de otra vía (U4) está en la misma lista y se abre.
  d.filas[3].disparar("click");
  assert.deepEqual(ultima(d.enlaces), { municipio: A.ine, tramo: U4 });
  let [ant, sig] = botonesTramo(d);
  assert.equal([ant.textContent, sig.textContent].join("|"), "Tramo anterior|Tramo siguiente");
  assert.equal(ant.getAttribute("disabled"), null);
  assert.equal(sig.getAttribute("disabled"), "", "último tramo: siguiente deshabilitado");
  ant.disparar("click");
  assert.deepEqual(ultima(d.enlaces), { municipio: A.ine, tramo: U3 });
  [ant, sig] = botonesTramo(d);
  sig.disparar("click");
  assert.deepEqual(ultima(d.enlaces), { municipio: A.ine, tramo: U4 });
  const primero = await abrir460(fichero460(), U1);
  const [a1, s1] = botonesTramo(primero);
  assert.equal(a1.getAttribute("disabled"), "");
  assert.equal(s1.getAttribute("disabled"), null);
  s1.disparar("click");
  assert.deepEqual(ultima(primero.enlaces), { municipio: A.ine, tramo: U2 });
  assert.equal(d.ctl.elegirTramo("zzzz"), false);
});

test("H460 CA4: un tramo muy corto se marca con texto y su fila se atenúa; sigue seleccionable", async () => {
  const d = await abrir460(fichero460(), U4);
  assert.equal(porClase(d.ficha, "pc-tramos__corto")[0].textContent, TEXTOS_460.muyCorto);
  const abierto = await abrir460();
  const marcas = porClase(abierto.ficha, "pc-tramos__marca");
  assert.equal(marcas.length, 1);
  assert.equal(marcas[0].textContent, TEXTOS_460.muyCorto);
  assert.equal(porClase(abierto.ficha, "pc-tramos__item--corto").length, 1);
  assert.equal(abierto.filas[3].tagName, "button");
  const css = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "estilo.css"), "utf8");
  assert.match(css, /\.pc-tramos__item--corto \.pc-tramos__fila \{ opacity: 0\.75/);
});

test("H460 CA5: la explicación de la herencia, con el número de tramos, junto a las secciones", async () => {
  const d = await abrir460();
  const her = porClase(d.ficha, "pc-tramos__herencia");
  assert.equal(her.length, 1);
  assert.equal(her[0].textContent, TEXTOS_460.herencia.replace("{n}", "4"));
  const t = d.ficha.textContent;
  assert.ok(t.indexOf(her[0].textContent) < t.indexOf(CONFIG.textos.fuentes));
});

test("H460 CA6: un indicio sin eje conserva la ficha de hoy, con el texto aprobado y sin lista ni km", async () => {
  const d = await abrir460(fichero460(), U6);
  assert.equal(porClase(d.ficha, "pc-tramos__sin-eje")[0].textContent, TEXTOS_460.sinEje);
  assert.equal(d.titulo, "Trazado en una fuente y no en otra");
  assert.equal(d.filas.length, 0);
  assert.equal(porClase(d.ficha, "pc-tramos__herencia").length, 0);
  assert.equal(botonesTramo(d).length, 0);
  const t = d.ficha.textContent;
  for (const bruto of ["sin_eje_sin_geometria", "ramificado", "undefined", "km "]) assert.ok(!t.includes(bruto), bruto);
  assert.ok(t.includes("Por comprobar: texto sintético."));
});

test("H460 CA7: formato anterior o tramo malformado: la ficha de siempre, sin undefined y sin estropear a los demás", async () => {
  const antiguo = await abrir460(conIds(coleccion(propsIndicio(), propsIndicio()), U1, U2), U1);
  assert.equal(antiguo.filas.length, 0);
  assert.equal(antiguo.titulo, "Trazado en una fuente y no en otra");
  assert.ok(antiguo.ficha.textContent.includes(CONFIG.textos.avisoIndicio));
  assert.ok(!antiguo.ficha.textContent.includes("undefined"));
  const base = tramo460("vp-sint-a", 1, 2);
  const malos = [
    { ...base, km_inicio: "1" },
    { ...base, km_fin: NaN },
    { ...base, km_fin: 0.5 },
    { ...base, rotulo: "" },
    { ...base, rotulo: 7 },
    { ...base, aviso: "" },
    { ...base, estado: "raro" },
    { ...base, longitud_m: -1 },
    { ...base, muy_corto: "si" },
    "texto",
    7,
    null,
    [],
  ];
  for (const m of malos) {
    const col = conIds(
      coleccion(
        propsIndicio({ indicio: ID_A, tramo: tramo460("vp-sint-a", 0, 1) }),
        propsIndicio({ indicio: ID_A, tramo: m }),
        propsIndicio({ indicio: ID_A, tramo: tramo460("vp-sint-a", 2, 3) }),
      ),
      U1, U2, U3,
    );
    const bueno = await abrir460(col, U1);
    assert.equal(bueno.filas.length, 2, "la mala no entra en la lista y las otras sí");
    const malo = await abrir460(col, U2);
    assert.equal(malo.filas.length, 0);
    assert.equal(malo.titulo, "Trazado en una fuente y no en otra");
    assert.ok(malo.ficha.textContent.includes(CONFIG.textos.avisoIndicio));
    for (const d of [bueno, malo]) assert.ok(!d.ficha.textContent.includes("undefined"));
  }
  assert.equal(controladorMod.fichaTramo(null), null);
  assert.equal(controladorMod.fichaTramo({}), null);
});

test("H460 CA8: los textos nuevos son los aprobados y llevan la marca del fundador", async () => {
  const marca = (await importar("config.js")).TRAMOS_TEXTOS_VALIDACION;
  assert.ok(marca && /^\d{4}-\d{2}-\d{2}$/.test(marca.fecha));
  assert.match(marca.comentario, /#\d+|issuecomment-\d+/);
  assert.match(marca.sha256, /^[0-9a-f]{64}$/);
  assert.deepEqual(CONFIG.tramos.textos, TEXTOS_460);
});

test("H460 CA9: un id antiguo sigue abriendo el primer tramo, ahora con su lista y su rótulo", async () => {
  const d = await abrir460(fichero460(), ID_A);
  assert.equal(d.ctl.estado.seleccion.id, `${A.ine}:${U1}`);
  assert.equal(d.titulo, tramo460("vp-sint-a", 0.004, 3.378).rotulo);
  assert.equal(d.filas.length, 4);
  assert.deepEqual(ultima(d.enlaces), { municipio: A.ine, tramo: U1 });
});

test("H460 CA10: lista semántica, filas-botón con tipo, objetivos de 44 px y hasta 30 tramos sin desbordar", async () => {
  const props = [];
  for (let i = 0; i < 30; i++) props.push(propsIndicio({ indicio: ID_A, tramo: tramo460("vp-sint-a", i, i + 0.5) }));
  const ids = props.map((_, i) => `b${String(i).padStart(15, "0")}`);
  const d = await abrir460(conIds(coleccion(...props), ...ids), ids[15]);
  assert.equal(d.filas.length, 30);
  assert.equal(hijos(porClase(d.ficha, "pc-tramos")[0]).filter((n) => n.tagName === "li").length, 30);
  assert.ok(d.filas.filter((f) => f.tagName === "button").every((f) => f.getAttribute("type") === "button"));
  assert.equal(d.filas.filter((f) => f.getAttribute("aria-current") === "true").length, 1);
  const seccion = porClase(d.ficha, "pc-tramos")[0];
  assert.equal(seccion.tagName, "section");
  assert.equal(seccion.getAttribute("aria-label"), TEXTOS_460.titulo);
  const css = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "estilo.css"), "utf8");
  assert.match(css, /\.pc-tramos__fila \{[^}]*min-height: var\(--tap\)/);
  assert.match(css, /\.pc-tramos__lista \{[^}]*max-height: 40vh; overflow-y: auto/);
  assert.ok(!/\.pc-tramos[^{]*\{[^}]*outline: none/.test(css), "el foco visible es el global");
  assert.ok(botonesTramo(d).every((b) => String(b.className).includes("pc-boton")));
});

test("H460 CA11: tras elegir otro tramo, acercar y el GPX actúan sobre ese tramo y el GPX no exporta tramo", async () => {
  const d = await abrir460();
  d.filas[1].disparar("click");
  d.ctl.acercarSeleccion();
  assert.deepEqual(ultima(d.mapa.r.encuadresRasgo), ["discrepancias", `${A.ine}:${U2}`]);
  assert.equal(d.ctl.estado.seleccion.id, `${A.ine}:${U2}`);
  const f = {
    type: "Feature",
    id: U2,
    properties: { ...propsIndicio({ indicio: ID_A, ids_anteriores: [ID_A], tramo: tramo460("vp-sint-a", 5.819, 9.677) }), tipo: "t" },
    geometry: LINEA_412,
  };
  const { xml } = generar412(f, { capaId: "discrepancias" });
  for (const marca of [ID_A, "vp-sint-a", "ids_anteriores", "Cobertura parcial entre fuentes", AVISO_KM_460]) assert.ok(!xml.includes(marca), marca);
});

test("H460 CA12: ni record_id, ni ti-…, ni referencias catastrales en el visor; la medición no conoce los tramos", async () => {
  for (const modulo of ["controlador.js", "vista.js", "config.js", "app.js"]) {
    const fuente = readFileSync(new URL(`../../site/${modulo}`, import.meta.url), "utf-8").replace(/\/\/.*$/gm, "");
    assert.ok(!/record_id/.test(fuente), `${modulo}: record_id`);
    assert.ok(!/\bti-[0-9a-f]{16}\b/.test(fuente), `${modulo}: ti-`);
  }
  const d = await abrir460();
  assert.ok(!REFCAT.test(d.ficha.textContent));
  assert.ok(!/ti-[0-9a-f]{16}|record_id/.test(d.ficha.textContent));
  const medicion = readFileSync(join(VISOR_DIR, "medicion.js"), "utf-8").replace(/\/\/.*$/gm, "");
  assert.ok(!/ElegirTramo|elegirTramo|tramos_indicio|indicios_por_tramo/.test(medicion));
});

// --- Historia #1128: la ficha de tramo en tres niveles -----------------------------------------
const porClase1128 = (nodo, clase) => hijos(nodo).filter((n) => String(n.className).split(" ").includes(clase));
const NIVELES = CONFIG.textos.fichaNiveles;
const fila1128 = (rotulo, texto, extra = {}) => ({ rotulo, texto, anio: "", fechaConsulta: "", enlaces: [], atribucion: [], ...extra });
const tabla1128 = (filas) => ({ titulo: "Qué fuentes muestran este trazado", filas, imagenes: "", aviso: "Aviso sintético de la tabla." });
const ficha1128 = (props = {}, extra = {}) => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const todo = propsIndicio(props);
  vista.abrirFicha({ tipo: "indicio", capaId: "discrepancias", id: null, nombreCapa: "Tramo por comprobar", ficha: fichaIndicio(todo, CONFIG), comparacion: null, ...extra });
  return { doc, vista, ficha: doc.elementos["ficha-cuerpo"].children[0] };
};

test("H1128 CA1: el primer nivel va en orden y sin tablas, imágenes ni listas desplegadas", () => {
  const { ficha } = ficha1128({}, { revisionIndicio: { texto: "Revisado por una persona." }, campo: { texto: "Comprobado en campo." }, recorrido: true, informativo: { textos: ["Informativo sintético."] } });
  const corte = ficha.children.findIndex((n) => n.tagName === "details");
  const nivel1 = ficha.children.slice(0, corte);
  assert.deepEqual(nivel1.map((n) => n.className), ["pc-sellos", "ficha-texto", "ficha-informativo", "pc-ficha__invitacion", "pc-boton pc-ficha__recorrido", "pc-ficha__acciones"]);
  assert.deepEqual(nivel1[0].children.map((n) => n.className), ["ficha-confianza", "pc-marcas"]);
  const dentro = nivel1.flatMap((n) => [n, ...hijos(n)]);
  assert.ok(!dentro.some((n) => ["table", "img", "details", "ol"].includes(n.tagName)));
  assert.ok(!dentro.some((n) => String(n.className).includes("ficha-aviso")), "sin el aviso largo");
  const acciones = nivel1.at(-1).children.map((b) => b.textContent);
  assert.deepEqual(acciones, [CONFIG.textos.acercar, CONFIG.textos.copiarEnlace]);
});

test("H1128 CA2: «Por qué lo marcamos», cerrado, lleva las pruebas", () => {
  const { ficha } = ficha1128({ aviso_omision: "Omisión sintética." }, {
    revision: "Frase de revisión sintética.",
    convergencia: tabla1128([fila1128("A", "Aparece")]),
    desaparicion: { texto: "Intervalo sintético.", visible: { periodo: "1956", atribucion: "x", urls: [] }, noVisible: { periodo: "2009", atribucion: "y", urls: [] } },
  });
  const [porQue] = porClase1128(ficha, "pc-porque");
  assert.equal(porQue.children[0].textContent, NIVELES.porQue);
  assert.equal(porQue.getAttribute("open"), null);
  for (const s of [AVISO, "Omisión sintética.", "Intervalo sintético.", "Frase de revisión sintética.", "Aviso sintético de la tabla."]) {
    assert.ok(porQue.textContent.includes(s), s);
  }
});

test("H1128 CA3: fuentes y cálculo van al final, plegados, después de «Por qué»", () => {
  const { ficha } = ficha1128();
  const finales = ficha.children.filter((n) => n.tagName === "details").slice(-3);
  assert.deepEqual(ficha.children.slice(-4, -1), finales, "solo les sigue el bloque del GPX");
  assert.deepEqual(finales.map((n) => n.children[0].textContent), [NIVELES.porQue, `${CONFIG.textos.fuentes} (2)`, CONFIG.textos.comoSeCalcula]);
  assert.ok(finales.every((n) => n.tagName === "details" && n.getAttribute("open") === null));
});

test("H1128 CA4: las filas sin cobertura van en una línea y nunca como «No aparece»", () => {
  const { separarSinCobertura } = controladorMod;
  const sin = (r) => fila1128(r, "Sin cobertura");
  const conEnlace = fila1128("Con enlace", "Sin cobertura", { enlaces: ["https://ejemplo.invalid/a"] });
  const conAtribucion = fila1128("Con atribución", "Sin cobertura", { atribucion: ["x"] });
  const separada = separarSinCobertura(tabla1128([fila1128("A", "Aparece"), sin("B"), conEnlace, sin("C"), fila1128("D", "No aparece"), conAtribucion]));
  assert.deepEqual(separada.filas.map((f) => f.rotulo), ["A", "Con enlace", "D", "Con atribución"]);
  assert.deepEqual(separada.sinCobertura, ["B", "C"]);
  const entera = tabla1128([fila1128("A", "Aparece")]);
  assert.equal(separarSinCobertura(entera), entera);
  assert.equal(separarSinCobertura(null), null);
  const { ficha } = ficha1128({}, { convergencia: separada });
  assert.equal(porTag(ficha, "tr").length, 4);
  assert.equal(porClase1128(ficha, "pc-convergencia__sin")[0].textContent, "Sin cobertura aquí: B, C.");
  const todas = ficha1128({}, { convergencia: separarSinCobertura(tabla1128([sin("B"), sin("C")])) }).ficha;
  assert.equal(porTag(todas, "table").length, 0);
  assert.ok(todas.textContent.includes("Sin cobertura aquí: B, C."));
  assert.ok(todas.textContent.includes("Aviso sintético de la tabla."));
  assert.ok(!todas.textContent.includes("No aparece"));
});

test("H1128 CA5: los tramos de la zona van plegados y la ficha nueva los abre con el foco en ella", async () => {
  const d = await abrir460(fichero460(), U2);
  const zona = () => porClase1128(d.ficha, "pc-zona")[0];
  assert.equal(zona().children[0].textContent, "Tramos de esta zona (4)");
  assert.equal(zona().getAttribute("open"), null);
  d.doc.elementos.ficha.focus = () => (d.doc.activeElement = d.doc.elementos.ficha);
  d.doc.activeElement = d.doc.body;
  d.filas[0].disparar("click");
  assert.equal(zona().getAttribute("open"), "");
  assert.equal(d.doc.activeElement, d.doc.elementos.ficha);
  botonesTramo(d)[1].disparar("click");
  assert.equal(zona().getAttribute("open"), "");
  d.ctl.cerrarFicha();
  const otra = await abrir460(fichero460(), U1);
  assert.equal(porClase1128(otra.ficha, "pc-zona")[0].getAttribute("open"), null);
  // Con un solo tramo no hay bloque.
  const solo = await abrir460(fichero460(), U5);
  assert.equal(porClase1128(solo.ficha, "pc-zona").length, 0);
});

test("H1128 CA7: el botón del primer nivel abre la comparación, que va fuera de la zona que se desplaza", () => {
  const { doc, vista, ficha } = ficha1128({}, { recorrido: true, comparar: true });
  const llamadas = [];
  vista.conectar({ alComparar: () => llamadas.push("comparar"), alVerRecorrido: () => llamadas.push("recorrido") });
  porClase1128(ficha, "pc-ficha__recorrido")[0].disparar("click");
  assert.deepEqual(llamadas, ["comparar"]);
  assert.equal(porClase1128(doc.elementos["ficha-cuerpo"], "pc-historia").length, 0);
});

test("H1128 CA6: al pie va la línea corta; con la ficha no disponible, el aviso completo", () => {
  const { doc, vista } = ficha1128();
  const linea = doc.elementos["ficha-aviso-corto"];
  assert.equal(linea.textContent, "Es una marca automática para comprobar, no un dictamen.");
  assert.equal(linea.getAttribute("hidden"), null);
  vista.cerrarFicha();
  assert.equal(linea.getAttribute("hidden"), "");
  vista.abrirFicha({ tipo: "indicio", capaId: "discrepancias", id: null, nombreCapa: "Tramo por comprobar", ficha: fichaIndicio({}, CONFIG), comparacion: null });
  assert.equal(linea.getAttribute("hidden"), "");
  assert.ok(doc.elementos["ficha-cuerpo"].textContent.includes(CONFIG.textos.avisoIndicio));
  vista.abrirFicha({ tipo: "trazado", capaId: "vias_pecuarias", id: null, nombreCapa: VIAS.nombre, ficha: fichaDe(VIAS, { nombre: "X" }), atribucion: VIAS.atribucion });
  assert.equal(linea.getAttribute("hidden"), "");
});
}

// --- Historia #602: menú del sitio y kit sin publicar ---------------------------------------
{
  // Un <details id="menu"> falso: atributo `open`, `contains` y el <summary> con foco.
  function documentoConMenu(abierto) {
    const doc = documentoFalso();
    const summary = new ElementoFalso("summary");
    summary.focos = 0;
    summary.focus = () => {
      summary.focos += 1;
    };
    const enlace = new ElementoFalso("a");
    const menu = new ElementoFalso("details");
    menu.appendChild(summary);
    menu.appendChild(enlace);
    if (abierto) menu.setAttribute("open", "");
    menu.querySelector = (selector) => (selector === "summary" ? summary : null);
    menu.contains = (nodo) => nodo === menu || nodo === summary || nodo === enlace;
    doc.elementos.menu = menu;
    return { doc, menu, summary, enlace };
  }

  test("H602 CA1: Escape cierra el menú abierto y devuelve el foco al botón; cerrado, no hace nada", () => {
    const { doc, menu, summary } = documentoConMenu(true);
    const vista = crearVista(doc, CONFIG.textos);
    assert.equal(vista.cerrarMenu(), true);
    assert.equal(menu.getAttribute("open"), null);
    assert.equal(summary.focos, 1);
    assert.equal(vista.cerrarMenu(), false, "ya cerrado: Escape sigue con la ficha");
    assert.equal(summary.focos, 1);
  });

  test("H602 CA1: pulsar fuera cierra el menú sin mover el foco; pulsar dentro no lo cierra", () => {
    const { doc, menu, summary, enlace } = documentoConMenu(true);
    const vista = crearVista(doc, CONFIG.textos);
    assert.equal(vista.pulsacionFueraDelMenu(enlace), false);
    assert.equal(vista.pulsacionFueraDelMenu(summary), false);
    assert.equal(menu.getAttribute("open"), "");
    assert.equal(vista.pulsacionFueraDelMenu(new ElementoFalso("div")), true);
    assert.equal(menu.getAttribute("open"), null);
    assert.equal(summary.focos, 0);
  });

  test("H602 CA1: sin menú en el documento, las funciones no fallan", () => {
    const vista = crearVista(documentoFalso(), CONFIG.textos);
    assert.equal(vista.cerrarMenu(), false);
    assert.equal(vista.pulsacionFueraDelMenu(null), false);
  });

  test("H602 CA6: con el kit sin publicar, el visor no pide su índice (ningún 404 en consola)", async () => {
    assert.equal(CONFIG.kit.publicado, false);
    const pedidas = [];
    const { vista } = await iniciado(async (ruta) => {
      pedidas.push(ruta);
      return cargarJsonFixture(ruta);
    });
    assert.ok(pedidas.length > 0);
    assert.ok(!pedidas.includes(CONFIG.kit.indice), pedidas.join(", "));
    assert.equal(vista.kit, null);
  });
}

// --- Historia #499: formulario del aviso de uso «aquí se pasaba» -------------------------------
// Los nombres empiezan por "H499 CA<n>:" para filtrarlos desde tests/acceptance/test_historia_499.py.
// El contrato `aviso_uso@1` lo fija #498 (infra/avisos-worker/src/contrato_uso.js, copiado en `worker/`).
{
  const { crearFormularioUso } = await importar("vista-avisos.js");
  const { CONTRATO_USO, validarAvisoUso } = await import(pathToFileURL(join(process.env.VISOR_WORKER, "contrato_uso.js")).href);
  const USO = AVISOS.uso.textos;
  const AHORA_USO = new Date(Date.UTC(2026, 11, 5, 10, 0, 0));
  const MODELO_USO = Object.freeze({
    decadas: avisosMod.decadasDeUso(AHORA_USO),
    responsable: "Asociación de prueba",
    informacionCompleta: "privacidad.html",
  });
  const ID_USO = "0123456789abcdef";

  function usoAbierto(acciones = {}) {
    const doc = documentoFalso();
    const llamadas = [];
    const registrar = (nombre) => (...args) => llamadas.push([nombre, ...args]);
    const form = crearFormularioUso(doc, USO, {
      alElegirFoto: registrar("foto"),
      alQuitarFoto: registrar("quitarFoto"),
      alEnviar: registrar("enviar"),
      alVolver: registrar("volver"),
      alCopiarCodigo: registrar("copiar"),
      ...acciones,
    });
    form.mostrar(MODELO_USO);
    const cuerpo = doc.elementos["ficha-cuerpo"];
    return { doc, form, cuerpo, llamadas, todos: () => hijos(cuerpo) };
  }

  const valoresBuenos = () => ({
    decada_desde: 1970,
    decada_hasta: 1990,
    modo: ["a_pie", "bici"],
    estado_actual: ["valla"],
    fotos: [],
    mayor_14: true,
    consentimiento_cita: false,
    correo: "",
  });

  // --- CA1 ---
  test("H499 CA1: la ficha avisable lleva «Contar que aquí se pasaba» y el enlace llama a la acción; sin permiso no hay enlace", () => {
    const doc = documentoFalso();
    const vista = crearVista(doc, { ...CONFIG.textos, enviarAviso: TXT.boton, contarPasaba: USO.enlace });
    let pulsado = 0;
    vista.conectar({ alContarUso: () => (pulsado += 1) });
    const modelo = { tipo: "indicio", capaId: "discrepancias", id: ID_A, nombreCapa: "Indicio", ficha: fichaIndicio(propsIndicio(), CONFIG), comparacion: null };
    vista.abrirFicha({ ...modelo, avisable: true });
    const enlace = hijos(doc.elementos["ficha-cuerpo"]).find((h) => h.tagName === "button" && h.textContent === USO.enlace);
    assert.ok(enlace, "hay enlace");
    assert.equal(enlace.getAttribute("type"), "button");
    enlace.disparar("click");
    assert.equal(pulsado, 1);
    vista.abrirFicha({ ...modelo, avisable: false });
    assert.ok(!hijos(doc.elementos["ficha-cuerpo"]).some((h) => h.textContent === USO.enlace));
    // Sin el texto (interruptor sin montar), tampoco.
    const sin = crearVista(documentoFalso(), { ...CONFIG.textos, enviarAviso: TXT.boton });
    assert.ok(sin);
  });

  test("H499 CA1: el tramo sin id público no es avisable y el que lo tiene abre el formulario con su id y municipio", async () => {
    const { mapa, vista, ctl } = await iniciadoConAvisos(true);
    pulsar(mapa, "discrepancias", 0);
    assert.equal(vista.ficha.avisable, true);
    const destino = ctl.abrirAviso();
    assert.equal(destino.trailId, ID_A);
    assert.equal(destino.municipio, ctl.estado.actual);
    pulsar(mapa, "discrepancias", 1);
    assert.equal(vista.ficha.avisable, false);
    assert.equal(ctl.abrirAviso(), null);
  });

  // --- CA2 ---
  test("H499 CA2: el formulario pide solo los campos cerrados, sin texto libre, punto ni dibujo", () => {
    const { todos } = usoAbierto();
    const nodos = todos();
    const desde = conId(nodos, "uso-decada_desde");
    const hasta = conId(nodos, "uso-decada_hasta");
    assert.equal(desde.tagName, "select");
    assert.equal(hasta.tagName, "select");
    const opciones = (s) => s.children.map((o) => o.getAttribute("value"));
    assert.deepEqual(opciones(desde), ["", ...MODELO_USO.decadas.map(String)]);
    assert.equal(MODELO_USO.decadas[0], 2020);
    assert.equal(MODELO_USO.decadas.at(-1), 1900);
    const casillas = (prefijo) => nodos.filter((n) => n.getAttribute("type") === "checkbox" && (n.getAttribute("id") ?? "").startsWith(prefijo)).map((n) => n.getAttribute("value"));
    assert.deepEqual(casillas("uso-modo-"), ["a_pie", "bici", "caballo", "ganado", "vehiculo"]);
    assert.deepEqual(casillas("uso-estado_actual-"), ["valla", "cancela", "cartel", "cultivo", "nada", "no_se"]);
    const ficheros = nodos.filter((n) => n.getAttribute("type") === "file");
    assert.deepEqual(ficheros.map((f) => f.getAttribute("id")), ["uso-foto-antes", "uso-foto-ahora"]);
    for (const f of ficheros) {
      assert.equal(f.getAttribute("accept"), "image/*");
      assert.equal(f.getAttribute("multiple"), null);
    }
    assert.equal(conId(nodos, "uso-mayor14").getAttribute("type"), "checkbox");
    assert.equal(conId(nodos, "uso-consentimiento").getAttribute("type"), "checkbox");
    assert.ok(!nodos.some((n) => n.tagName === "textarea"));
    const tipos = new Set(nodos.filter((n) => n.tagName === "input").map((n) => n.getAttribute("type")));
    assert.deepEqual([...tipos].sort(), ["checkbox", "email", "file"]);
    assert.ok(!nodos.some((n) => (n.getAttribute?.("id") ?? "").includes("punto")));
    assert.ok(!nodos.some((n) => n.tagName === "canvas"));
  });

  test("H499 CA2: las décadas «desde» y «hasta» se validan; la década actual es la de ahora con el margen del receptor", () => {
    assert.equal(avisosMod.decadaActualUso(new Date(Date.UTC(2029, 11, 31, 9, 59))), 2020);
    assert.equal(avisosMod.decadaActualUso(new Date(Date.UTC(2029, 11, 31, 10, 0))), 2030, "UTC+14 ya está en 2030");
    assert.equal(avisosMod.rotuloDecada(1970, USO.decadaRotulo), "Década de 1970");
    const v = (c) => avisosMod.validarFormularioUso({ ...valoresBuenos(), ...c }, USO, AHORA_USO);
    assert.deepEqual(v({}), { ok: true });
    assert.deepEqual(v({ decada_desde: 1990, decada_hasta: 1990 }), { ok: true });
    assert.equal(v({ decada_desde: 1990, decada_hasta: 1970 }).ok, false);
    assert.equal(v({ decada_desde: 1890 }).ok, false);
    assert.equal(v({ decada_hasta: 2030 }).ok, false);
    assert.equal(v({ decada_hasta: 1975 }).ok, false);
    assert.equal(v({ decada_desde: null }).ok, false);
    assert.equal(v({ decada_desde: "1970" }).ok, false);
  });

  // --- CA3 ---
  test("H499 CA3: el consentimiento es una casilla aparte, desmarcada, y su estado viaja; enviar sin marcarla vale", () => {
    const { todos, llamadas } = usoAbierto();
    const nodos = todos();
    const consentimiento = conId(nodos, "uso-consentimiento");
    const edad = conId(nodos, "uso-mayor14");
    assert.notEqual(consentimiento, edad);
    assert.ok(!consentimiento.checked && !edad.checked);
    const etiqueta = nodos.find((n) => n.tagName === "label" && n.getAttribute("for") === "uso-consentimiento");
    assert.equal(etiqueta.textContent, USO.consentimiento);
    assert.equal(USO.consentimiento, "Puede citarse, sin mi nombre, en un expediente.");
    // Ningún contenedor comparte las dos casillas.
    for (const n of nodos) {
      const dentro = hijos(n);
      assert.ok(!(dentro.includes(consentimiento) && dentro.includes(edad) && n.tagName !== "form"), "casillas separadas");
    }
    conId(nodos, "uso-mayor14").checked = true;
    nodos.find((n) => n.tagName === "form").oyentes.submit({ preventDefault() {} });
    assert.equal(llamadas.at(-1)[1].consentimiento_cita, false);
    assert.equal(llamadas.at(-1)[1].mayor_14, true);
    consentimiento.checked = true;
    nodos.find((n) => n.tagName === "form").oyentes.submit({ preventDefault() {} });
    assert.equal(llamadas.at(-1)[1].consentimiento_cita, true);
    const construir = (consentimientoCita) => JSON.parse(avisosMod.construirAvisoUso({
      municipio: "28043", capa: "discrepancias", trailId: ID_USO, decadaDesde: 1970, decadaHasta: 1990,
      modo: ["bici", "a_pie"], estadoActual: ["valla"], fotos: [], mayor14: true, consentimientoCita, turnstile: "token",
    }, AHORA_USO));
    assert.equal(construir(false).consentimiento_cita, false);
    assert.equal(construir(true).consentimiento_cita, true);
    assert.deepEqual(construir(false).modo, ["a_pie", "bici"], "orden canónico");
  });

  test("H499 CA3: enviar recoge décadas, modos, estados, consentimiento, edad y correo (las fotos las lleva app.js)", () => {
    const { todos, llamadas } = usoAbierto();
    const nodos = todos();
    conId(nodos, "uso-decada_desde").value = "1970";
    conId(nodos, "uso-decada_hasta").value = "1990";
    conId(nodos, "uso-modo-bici").checked = true;
    conId(nodos, "uso-modo-a_pie").checked = true;
    conId(nodos, "uso-estado_actual-cultivo").checked = true;
    conId(nodos, "uso-mayor14").checked = true;
    nodos.find((n) => n.tagName === "form").oyentes.submit({ preventDefault() {} });
    assert.deepEqual(llamadas.at(-1), ["enviar", {
      decada_desde: 1970, decada_hasta: 1990, modo: ["a_pie", "bici"], estado_actual: ["cultivo"],
      consentimiento_cita: false, mayor_14: true, correo: "",
    }]);
  });

  // --- CA4 ---
  test("H499 CA4: cada foto de uso pasa por prepararFoto y sale sin EXIF, XMP, IPTC ni GPS", async () => {
    const original = originalIntocable();
    for (const sucia of [CAMARA, CAMARA_PROG, jpegSintetico({ antes: [APP0_MINI, EXIF_GPS, XMP, ICC, IPTC, COMENTARIO] })]) {
      const entorno = entornoFalso({ salida: () => sucia });
      const r = await avisosMod.prepararFoto(original, entorno);
      assert.equal(r.ok, true);
      assert.ok(!marcadores(r.bytes).some(METADATOS), "sin segmentos de metadatos");
      assert.ok(!Buffer.from(r.bytes).includes(Buffer.from("Exif")));
      assert.ok(!Buffer.from(r.bytes).includes(Buffer.from("GPS")));
      assert.equal(inspeccionarJpeg(r.bytes).ok, true);
    }
    // El formulario de uso no lee el fichero: solo se lo pasa a app.js.
    const { todos, llamadas } = usoAbierto();
    const f = conId(todos(), "uso-foto-ahora");
    f.files = [original];
    f.disparar("change");
    assert.deepEqual(llamadas.at(-1), ["foto", "ahora", original]);
  });

  test("H499 CA4: las fotos se rotulan antes y ahora, se ven preparadas y se quitan por separado", () => {
    const { form, todos, llamadas } = usoAbierto();
    const nodos = todos();
    const etiquetas = nodos.filter((n) => n.tagName === "label").map((n) => n.textContent);
    assert.ok(etiquetas.includes("Foto de antes") && etiquetas.includes("Foto de ahora"));
    form.ponerFoto("antes", "blob:antes");
    form.ponerFoto("ahora", "blob:ahora");
    const imgs = todos().filter((n) => n.tagName === "img");
    assert.deepEqual(imgs.map((i) => i.getAttribute("src")), ["blob:antes", "blob:ahora"]);
    todos().find((n) => n.tagName === "button" && n.textContent === "Quitar la foto de antes").disparar("click");
    assert.deepEqual(llamadas.at(-1), ["quitarFoto", "antes"]);
    form.ponerFoto("antes", null);
    assert.deepEqual(todos().filter((n) => n.tagName === "img").map((i) => i.getAttribute("src")), ["blob:ahora"]);
    form.ponerFoto("otra", "blob:x");
    assert.equal(todos().filter((n) => n.tagName === "img").length, 1);
  });

  // --- CA5 ---
  test("H499 CA5: un valor fuera de lista, una década incoherente, un id no publicado o sin los 14 años no se envía", () => {
    const v = (c) => avisosMod.validarFormularioUso({ ...valoresBuenos(), ...c }, USO, AHORA_USO);
    const campos = (c) => (v(c).errores ?? []).map((e) => e.campo);
    assert.deepEqual(campos({ modo: ["moto"] }), ["modo"]);
    assert.deepEqual(campos({ modo: [] }), ["modo"]);
    assert.deepEqual(campos({ modo: ["bici", "bici"] }), ["modo"]);
    assert.deepEqual(campos({ estado_actual: ["otro"] }), ["estado_actual"]);
    assert.deepEqual(campos({ estado_actual: ["nada", "valla"] }), ["estado_actual"]);
    assert.deepEqual(campos({ estado_actual: ["no_se", "cultivo"] }), ["estado_actual"]);
    assert.deepEqual(campos({ estado_actual: ["nada"] }), []);
    assert.deepEqual(campos({ decada_desde: 1990, decada_hasta: 1980 }), ["decada_desde"]);
    assert.deepEqual(campos({ fotos: ["antes", "antes"] }), ["fotos"]);
    assert.deepEqual(campos({ fotos: ["centro"] }), ["fotos"]);
    assert.deepEqual(campos({ fotos: ["antes", "ahora"] }), []);
    assert.deepEqual(campos({ mayor_14: false }), ["mayor_14"]);
    assert.deepEqual(campos({ correo: "sin arroba" }), ["correo"]);
    // Cada error es un texto de la configuración, sin repetir lo escrito.
    const e = v({ modo: ["<script>"], correo: "sin arroba", mayor_14: false });
    for (const { texto } of e.errores) {
      assert.ok(Object.values(USO).includes(texto));
      assert.ok(!texto.includes("script") && !texto.includes("sin arroba"));
    }
    // El id no publicado ni se construye.
    for (const [capa, id, muni] of [["discrepancias", "no-es-un-id", "28043"], ["vias_pecuarias", ID_USO, "28043"], ["discrepancias", ID_USO, "2804"]]) {
      assert.throws(() => avisosMod.construirAvisoUso({
        municipio: muni, capa, trailId: id, decadaDesde: 1970, decadaHasta: 1990, modo: ["bici"], estadoActual: ["valla"],
        fotos: [], mayor14: true, consentimientoCita: false, turnstile: "t",
      }, AHORA_USO));
    }
    // El formulario muestra qué falla, sin valores libres.
    const { form, todos } = usoAbierto();
    form.mostrarErrores(v({ modo: [], mayor_14: false }).errores);
    const resumen = todos().find((n) => n.getAttribute("role") === "alert");
    assert.ok(resumen.textContent.includes(USO.errorModo) && resumen.textContent.includes(USO.errorEdad));
  });

  test("H499 CA5: el JSON del aviso lo acepta el validador del receptor y lleva solo las claves de aviso_uso@1", () => {
    const json = avisosMod.construirAvisoUso({
      municipio: "28043", capa: "candidatos", trailId: "fedcba9876543210-2", decadaDesde: 1950, decadaHasta: 1970,
      modo: ["ganado", "a_pie"], estadoActual: ["valla", "cancela"], fotos: ["antes", "ahora"], mayor14: true,
      consentimientoCita: true, correo: " persona@ejemplo.es ", turnstile: "token",
    }, AHORA_USO);
    const aviso = JSON.parse(json);
    assert.deepEqual(Object.keys(aviso), ["contrato", "municipio", "capa", "trail_public_id", "decada_desde", "decada_hasta", "modo", "estado_actual", "fotos", "mayor_14", "consentimiento_cita", "correo", "turnstile"]);
    const r = validarAvisoUso(aviso, AHORA_USO);
    assert.equal(r.ok, true);
    assert.equal(r.correo, "persona@ejemplo.es");
    assert.deepEqual(plano(r.aviso.modo), ["a_pie", "ganado"]);
    const sin = JSON.parse(avisosMod.construirAvisoUso({
      municipio: "28043", capa: "discrepancias", trailId: ID_USO, decadaDesde: 1900, decadaHasta: 2020,
      modo: ["vehiculo"], estadoActual: ["no_se"], fotos: [], mayor14: true, consentimientoCita: false, turnstile: "t",
    }, AHORA_USO));
    assert.ok(!("correo" in sin));
    assert.equal(validarAvisoUso(sin, AHORA_USO).ok, true);
    assert.throws(() => avisosMod.construirAvisoUso({ ...{ municipio: "28043", capa: "discrepancias", trailId: ID_USO, decadaDesde: 1970, decadaHasta: 1990, modo: ["bici"], estadoActual: ["valla"], fotos: [], mayor14: false, consentimientoCita: false, turnstile: "t" } }, AHORA_USO));
    assert.throws(() => avisosMod.construirAvisoUso({ municipio: "28043", capa: "discrepancias", trailId: ID_USO, decadaDesde: 1970, decadaHasta: 1990, modo: ["bici"], estadoActual: ["valla"], fotos: ["antes", "ahora", "antes"], mayor14: true, consentimientoCita: false, turnstile: "t" }, AHORA_USO));
  });

  // --- CA6 ---
  test("H499 CA6: un 201 con código muestra el código y que nada se publica; los errores del receptor tienen su mensaje", () => {
    assert.deepEqual(avisosMod.interpretarRespuestaUso(201, { codigo: "0A1B-2C3D-4E5F" }), { ok: true, codigo: "0A1B-2C3D-4E5F" });
    const { form, cuerpo } = usoAbierto();
    form.mostrarExito("0A1B-2C3D-4E5F");
    assert.ok(cuerpo.textContent.includes("Tu código es 0A1B-2C3D-4E5F."));
    assert.ok(cuerpo.textContent.includes("No se publica nada en el visor"));
    for (const [estado, cuerpoRespuesta, motivo] of [
      [429, { error: "limite_diario" }, "limite"],
      [403, { error: "verificacion_fallida" }, "verificacion"],
      [413, { error: "envio_demasiado_grande" }, "tamano"],
      [400, { error: "foto_no_valida" }, "tamano"],
      [400, { error: "fuera_de_contrato" }, "no_disponible"],
      [503, { error: "no_disponible" }, "no_disponible"],
      [429, { error: "otra_cosa" }, "no_disponible"],
      [201, {}, "no_disponible"],
      [201, null, "no_disponible"],
      [500, "texto", "no_disponible"],
    ]) {
      assert.deepEqual(avisosMod.interpretarRespuestaUso(estado, cuerpoRespuesta), { ok: false, motivo }, `${estado}`);
    }
    // `interpretarRespuesta` de #369 no cambia.
    assert.deepEqual(avisosMod.interpretarRespuesta(429, { error: "limite_diario" }), { ok: false });
    // El mensaje de límite habla del límite diario y del de tramo y día.
    assert.ok(/hoy/i.test(USO.errorLimite) && /tramo/i.test(USO.errorLimite));
  });

  test("H499 CA6: el fallo muestra el texto del motivo, conserva lo rellenado y reactiva el botón", () => {
    const { form, todos } = usoAbierto();
    const nodos = todos();
    conId(nodos, "uso-correo").value = "persona@ejemplo.es";
    conId(nodos, "uso-modo-bici").checked = true;
    form.mostrarEnviando();
    const enviar = nodos.find((n) => n.getAttribute("type") === "submit");
    assert.equal(enviar.getAttribute("disabled"), "");
    form.mostrarNoDisponible(USO.errorLimite);
    assert.equal(enviar.getAttribute("disabled"), null);
    const estado = nodos.find((n) => n.className === "pc-envio__estado");
    assert.equal(estado.textContent, USO.errorLimite);
    assert.equal(conId(nodos, "uso-correo").value, "persona@ejemplo.es");
    assert.equal(conId(nodos, "uso-modo-bici").checked, true);
    form.mostrarNoDisponible();
    assert.equal(estado.textContent, USO.noDisponible);
  });

  // --- CA9 ---
  test("H499 CA9: el aviso fijo y el botón de enviar van juntos y a la vista, no en un desplegable", () => {
    const { todos } = usoAbierto();
    const nodos = todos();
    const form = nodos.find((n) => n.tagName === "form");
    const fijo = form.children.findIndex((n) => n.textContent === USO.avisoFijo);
    const barra = form.children.findIndex((n) => n.className === "pc-ficha__acciones");
    assert.ok(fijo >= 0 && barra === fijo + 1, "el aviso fijo está justo antes del botón");
    assert.ok(USO.avisoFijo.toLowerCase().includes("que pasara gente no hace público un camino"));
    const detalles = nodos.filter((n) => n.tagName === "details");
    for (const d of detalles) assert.ok(!d.textContent.includes(USO.avisoFijo));
    assert.equal(form.children[fijo].getAttribute("hidden"), null);
  });

  // --- CA10 ---
  test("H499 CA10: cada control tiene etiqueta, los errores se anuncian por campo y el foco se gestiona", () => {
    const enfocados = [];
    const { form, todos } = usoAbierto();
    const nodos = todos();
    for (const n of nodos) n.focus = () => enfocados.push(n.getAttribute("id"));
    const etiquetas = nodos.filter((n) => n.tagName === "label").map((n) => n.getAttribute("for"));
    for (const control of nodos.filter((n) => ["input", "select"].includes(n.tagName))) {
      assert.ok(etiquetas.includes(control.getAttribute("id")), control.getAttribute("id"));
    }
    for (const grupo of nodos.filter((n) => n.tagName === "fieldset")) {
      assert.ok(grupo.children.some((h) => h.tagName === "legend"), "fieldset con leyenda");
    }
    for (const d of nodos.filter((n) => n.getAttribute("aria-describedby"))) {
      for (const id of d.getAttribute("aria-describedby").split(" ")) assert.ok(conId(nodos, id), id);
    }
    form.mostrarErrores([
      { campo: "modo", texto: USO.errorModo },
      { campo: "mayor_14", texto: USO.errorEdad },
    ]);
    assert.equal(conId(nodos, "uso-modo").getAttribute("aria-invalid"), "true");
    assert.equal(conId(nodos, "uso-mayor14").getAttribute("aria-invalid"), "true");
    assert.equal(conId(nodos, "uso-error-modo").textContent, USO.errorModo);
    const resumen = nodos.find((n) => n.getAttribute("role") === "alert");
    assert.ok(resumen.textContent.includes(USO.errorEdad));
    assert.equal(enfocados.at(-1), "uso-modo-a_pie", "el foco va al primer campo con error");
    form.mostrarErrores([]);
    assert.equal(conId(nodos, "uso-modo").getAttribute("aria-invalid"), null);
    assert.equal(resumen.getAttribute("hidden"), "");
    // Al abrir, el foco va al título; al terminar, a la pantalla de éxito.
    const abierto = usoAbierto();
    const titulo = abierto.todos().find((n) => n.getAttribute("id") === "uso-titulo");
    assert.equal(titulo.getAttribute("tabindex"), "-1");
    assert.equal(abierto.todos().find((n) => n.tagName === "form").getAttribute("aria-labelledby"), "uso-titulo");
    const estado = nodos.find((n) => n.className === "pc-envio__estado");
    assert.equal(estado.getAttribute("aria-live"), "polite");
  });

  // --- contrato ---
  test("H499 CA2: las constantes del contrato de uso del visor son las de contrato_uso.js del Worker", () => {
    const visor = avisosMod.CONTRATO_USO_VISOR;
    for (const clave of Object.keys(visor)) {
      assert.ok(Object.hasOwn(CONTRATO_USO, clave) || clave === "limite_tramo_dia", clave);
      if (clave === "limite_tramo_dia") continue;
      assert.deepEqual(plano(visor[clave]), plano(CONTRATO_USO[clave]), clave);
    }
    for (const clave of Object.keys(CONTRATO_USO)) {
      if (clave === "limite_tramo_dia") assert.equal(visor[clave], CONTRATO_USO[clave]);
      else assert.ok(Object.hasOwn(visor, clave), `falta ${clave}`);
    }
    // Las listas de los textos son las del contrato, en el mismo orden.
    assert.deepEqual(Object.keys(USO.modos), plano(CONTRATO_USO.modos));
    assert.deepEqual(Object.keys(USO.estados), plano(CONTRATO_USO.estados));
    assert.deepEqual(Object.keys(USO.roles), plano(CONTRATO_USO.roles_foto));
  });
}


// --- historia #524: la ficha de la vía muestra tipo, anchura legal, estado jurídico y enlace a la historia ----
const VIAS524 = JSON.parse(await readFile(join(FIXTURES, "..", "vias524.json"), "utf8"));
const { rutaPropiaValida } = controladorMod;
const SITIO524 = join(DATOS, "..");

function fichaVista524(via, config = CONFIG) {
  const modelo = fichaVia(via, NOMBRES405, VIAS524.aviso, config);
  const doc = documentoFalso();
  const vista = crearVista(doc, { ...CONFIG.textos });
  vista.conectar({ alVerViaEntera: () => {} });
  vista.abrirFicha({ tipo: "via", nombreCapa: "Vía pecuaria", ficha: fichaDe(VIAS, { nombre: "X" }), atribucion: VIAS.atribucion, via: modelo });
  return { modelo, nodo: doc.elementos["ficha-cuerpo"].children[0], doc };
}
const textosDe524 = (nodo) => hijos(nodo).map((n) => n.textContent);

test("H524 CA1: la ficha muestra el texto del tipo con su fuente citada y enlazada", () => {
  const { modelo, nodo } = fichaVista524(VIAS524.vias[0]);
  assert.equal(modelo.tipoVia.texto, "Cordel: texto sintético del tipo.");
  const textos = textosDe524(nodo);
  assert.ok(textos.includes("Cordel: texto sintético del tipo."));
  assert.ok(textos.includes("Tipo de vía"));
  const fuente = enlaces(nodo).find((a) => a.textContent.startsWith("Ley 3/1995"));
  assert.ok(fuente, "fuente citada");
  assert.equal(fuente.getAttribute("href"), "https://www.boe.es/buscar/act.php?id=BOE-A-1995-7241#a4");
  assert.match(fuente.textContent, /Artículo 4/);
  // Sin dato: se dice, no se omite.
  const sin = fichaVista524(VIAS524.vias[1]);
  assert.ok(textosDe524(sin.nodo).includes("Tipo de vía: sin dato."));
  assert.equal(sin.modelo.tipoVia.fuente, null);
});

test("H524 CA2: la anchura legal sale del dato con la cita de cada orden y sustituye el texto fijo", () => {
  const { modelo, nodo } = fichaVista524(VIAS524.vias[0]);
  assert.equal(modelo.anchura, VIAS524.vias[0].anchura_legal.texto);
  assert.notEqual(modelo.anchura, FICHA_VIA.textos.anchura);
  const textos = textosDe524(nodo);
  assert.ok(!textos.includes("Anchura legal: sin dato."), "desaparece el texto fijo anterior");
  assert.equal(modelo.ordenes.length, 2, "ambigua: todas las candidatas");
  const orden = enlaces(nodo).find((a) => a.textContent === "BOE BOE-A-1974-00000");
  assert.ok(orden);
  assert.equal(orden.getAttribute("href"), "https://www.boe.es/buscar/doc.php?id=BOE-A-1974-00000");
  assert.ok(textos.some((t) => t.includes("20-05-1974")));
  // Una URL que no es https no se pinta como enlace, pero la cita sí.
  assert.ok(!enlaces(nodo).some((a) => (a.getAttribute("href") ?? "").startsWith("http:")));
  assert.ok(textos.includes("BOE BOE-A-1975-00001"));
  // «sin dato» viene del dato.
  assert.equal(fichaVista524(VIAS524.vias[1]).modelo.anchura, "Anchura legal: sin dato.");
});

test("H524 CA3: cada estado jurídico con su texto y sus actos citados; sin datos, el texto del dato", () => {
  const { modelo, nodo } = fichaVista524(VIAS524.vias[0]);
  assert.equal(modelo.estadoJuridico.length, 1);
  const textos = textosDe524(nodo);
  assert.ok(textos.includes("Estado jurídico"));
  assert.ok(textos.includes("Texto sintético del estado."));
  assert.ok(textos.includes("Antecedente: acuerdo municipal, 04-02-1913. "));
  const cita = enlaces(nodo).find((a) => a.textContent === "BOPM de 31-05-1913, p. 3");
  assert.equal(cita.getAttribute("href"), "https://example.org/bopm");
  assert.ok(textos.includes("tipo nuevo desconocido, 1920. "), "un tipo de acto desconocido no rompe");
  assert.ok(textos.includes("Cita sin enlace"));
  assert.ok(!enlaces(nodo).some((a) => (a.getAttribute("href") ?? "").startsWith("javascript")));
  const sin = fichaVista524(VIAS524.vias[1]);
  assert.ok(textosDe524(sin.nodo).includes("Sin datos de estado jurídico. Eso no significa que no exista una disposición: no la hemos localizado."));
  // Presente pero vacío o sin forma: la frase de «sin datos», nunca omitido.
  for (const raro of [[], [null, 3, {}], "x"]) {
    const m = fichaVia({ ...VIAS524.vias[0], estado_juridico: raro }, NOMBRES405, "x", CONFIG);
    assert.deepEqual(m.estadoJuridico, [{ texto: "Sin datos de estado jurídico. Eso no significa que no exista una disposición: no la hemos localizado.", actos: [] }]);
  }
});

test("H524 CA4: sin `paginaHistoria` no hay enlace; con una ruta válida del sitio, sí, y la página existe", () => {
  assert.equal(CONFIG.paginaHistoria, null);
  const sin = fichaVista524(VIAS524.vias[0]);
  assert.equal(sin.modelo.paginaHistoria, null);
  assert.ok(!hijos(sin.nodo).some((n) => n.className === "ficha-enlace-interno"));
  const ruta = "conoce/historia.html";
  assert.ok(rutaPropiaValida(ruta));
  assert.ok(existsSync(join(SITIO524, ruta)), "la página enlazada existe en site/");
  const con = fichaVista524(VIAS524.vias[0], { ...CONFIG, paginaHistoria: ruta });
  const enlace = enlaces(con.nodo).find((a) => a.className === "ficha-enlace-interno");
  assert.ok(enlace);
  assert.equal(enlace.getAttribute("href"), ruta);
  assert.equal(enlace.textContent, "Historia de las vías pecuarias");
  assert.equal(enlace.getAttribute("target"), null, "mismo sitio: sin pestaña nueva");
  // Rutas que no son del propio sitio no generan enlace.
  for (const mala of ["https://example.org/x", "//example.org", "/abs", "../x", "a/../b", "javascript:alert(1)", "a b", "", " ", 3, undefined]) {
    assert.ok(!rutaPropiaValida(mala), String(mala));
    const m = fichaVista524(VIAS524.vias[0], { ...CONFIG, paginaHistoria: mala });
    assert.equal(m.modelo.paginaHistoria, null);
  }
});

test("H524 CA5: un vias.json anterior, sin los campos nuevos, sigue dando la ficha de antes sin errores", () => {
  const vieja = VIAS405.vias[0];
  const { modelo, nodo } = fichaVista524(vieja);
  assert.equal(modelo.tipoVia, null);
  assert.equal(modelo.estadoJuridico, null);
  assert.deepEqual(modelo.ordenes, []);
  assert.equal(modelo.anchura, "Anchura legal: sin dato.");
  const textos = textosDe524(nodo);
  assert.ok(textos.includes("Anchura legal: sin dato."));
  assert.ok(!textos.includes("Tipo de vía") && !textos.includes("Estado jurídico"));
  for (const roto of [null, 3, "x", [], {}]) {
    assert.doesNotThrow(() => fichaVista524({ ...vieja, anchura_legal: roto, divulgacion_tipo: roto, estado_juridico: roto }));
  }
});

test("H524 CA6: títulos accesibles (h3 con aria-labelledby), listas con nombre y sin desbordes en el CSS", async () => {
  const { nodo } = fichaVista524(VIAS524.vias[0]);
  const secciones = hijos(nodo).filter((n) => n.tagName === "section");
  assert.equal(secciones.length, 2);
  for (const s of secciones) {
    const h = s.children[0];
    assert.equal(h.tagName, "h3");
    assert.equal(s.getAttribute("aria-labelledby"), h.getAttribute("id"));
  }
  assert.equal(new Set(secciones.map((s) => s.getAttribute("aria-labelledby"))).size, 2);
  const lista = hijos(nodo).find((n) => n.tagName === "ul" && n.getAttribute("aria-label") === "Órdenes citadas");
  assert.ok(lista);
  for (const a of enlaces(nodo)) assert.match(a.getAttribute("rel"), /noopener/);
  const css = await readFile(join(SITIO524, "estilo.css"), "utf8");
  assert.match(css, /\.ficha-via__seccion[^}]*overflow-wrap: anywhere/);
  assert.match(css, /\.ficha-via__lista[^}]*overflow-wrap: anywhere/);
});

test("H524 CA7: ningún texto nuevo de config.js habla de titularidad, acusa ni trae recursos de terceros", () => {
  const textos = FICHA_VIA.textos;
  const nuevos = [
    textos.tituloTipo, textos.fuenteTipo, textos.tituloOrdenes, textos.tituloEstado, textos.tipoSinDato,
    textos.estadoSinDatos, textos.historia, ...Object.values(textos.tiposActo),
  ];
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  const norm = (t) => t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
  const todo = norm(nuevos.join(" | "));
  for (const palabra of [...vetadas, "finca", "propietari", "cortad", "ilegal"]) {
    assert.ok(!todo.includes(norm(palabra)), `palabra vetada: ${palabra}`);
  }
  assert.ok(!/https?:\/\//.test(nuevos.join(" ")), "sin URL en los textos nuevos");
});

// --- historia #541: formulario resistente a un receptor inalcanzable y borrador -------------
// Los nombres empiezan por "H541 CA<n>:" para filtrarlos desde tests/acceptance/test_historia_541.py.
// Dobles: almacén en memoria (y uno que falla), reloj fijo, `fetch` espía y temporizador manual.

const borradoresMod = await importar("borradores-avisos.js");
const { crearListaBorradores } = await importar("vista-avisos.js");
const FOTO541 = avisosMod.limpiarJpeg(jpegSintetico());
const FOTO541_B = avisosMod.limpiarJpeg(jpegSintetico({ ancho: 800, alto: 600 }));
const AHORA541 = new Date("2026-12-05T10:00:00.000Z");
const DIA = 24 * 3_600_000;

function almacenMemoria({ falla = false, fallaBorrar = false } = {}) {
  const r = { datos: new Map(), siguiente: 1, llamadas: [] };
  const comprobar = (op) => {
    r.llamadas.push(op);
    if (falla) return Promise.reject(new Error("QuotaExceededError"));
    return null;
  };
  return {
    r,
    async listar() {
      const f = comprobar("listar");
      if (f) return f;
      return [...r.datos.entries()].map(([clave, valor]) => ({ clave, valor }));
    },
    async anadirSiCabe(valor, tope) {
      const f = comprobar("anadirSiCabe");
      if (f) return f;
      if (r.datos.size >= tope) return "lleno";
      r.datos.set(r.siguiente, structuredClone(valor));
      r.siguiente += 1;
      return "guardado";
    },
    async borrar(clave) {
      const f = comprobar("borrar");
      if (f) return f;
      if (fallaBorrar) throw new Error("no se puede borrar");
      r.datos.delete(clave);
    },
  };
}

const DATOS541 = Object.freeze({
  municipio: "28043",
  capa: "discrepancias",
  trailId: ID_AVISO,
  sentido: "confirma",
  mes: "2026-11",
  mayor14: true,
  punto: null,
  fotos: [FOTO541],
});

function registro541(extra = {}, ahora = AHORA541) {
  return { ...borradoresMod.construirBorrador({ ...DATOS541 }, ahora), ...extra };
}

function gestor541({ almacen = almacenMemoria(), ahora = AHORA541 } = {}) {
  return { almacen, gestor: borradoresMod.crearBorradores({ almacen, ahora: () => ahora }) };
}

function temporizadorManual() {
  const r = { puestos: [], quitados: [] };
  return {
    r,
    poner(f, ms) {
      r.puestos.push({ f, ms });
      return r.puestos.length;
    },
    quitar(id) {
      r.quitados.push(id);
    },
    vencer() {
      for (const p of r.puestos) p.f();
    },
  };
}

function abortadorEspia() {
  const r = { abortado: 0 };
  return { r, crear: () => ({ signal: { marca: "señal" }, abort: () => (r.abortado += 1) }) };
}

function documentoLista() {
  const doc = documentoFalso();
  for (const id of ["borradores", "borradores-titulo", "borradores-cuerpo", "borradores-cerrar", "borradores-control"]) {
    doc.elementos[id] = new ElementoFalso(id === "borradores-cerrar" || id === "borradores-control" ? "button" : "div");
  }
  doc.elementos.borradores.setAttribute("hidden", "");
  doc.elementos["borradores-control"].setAttribute("hidden", "");
  return doc;
}

function listaAbierta(items) {
  const doc = documentoLista();
  const llamadas = [];
  const registrar = (nombre) => (...args) => llamadas.push([nombre, ...args]);
  const lista = crearListaBorradores(doc, TXT, {
    alAbrir: registrar("abrir"),
    alEnviar: registrar("enviar"),
    alBorrar: registrar("borrar"),
    alCerrar: registrar("cerrar"),
    alCopiarCodigo: registrar("copiar"),
  });
  if (items) lista.mostrar(items);
  return { doc, lista, llamadas, cuerpo: doc.elementos["borradores-cuerpo"], todos: () => hijos(doc.elementos["borradores-cuerpo"]) };
}

const ITEMS541 = [
  { clave: 1, resumen: "Colmenar de Oreja · No se podía pasar · noviembre de 2026 · guardado el 05/12/2026", fotos: ["blob:a"] },
  { clave: 2, resumen: "Chinchón · Se podía pasar · octubre de 2026 · guardado el 04/12/2026", fotos: ["blob:b", "blob:c"] },
];

// --- CA1 -----------------------------------------------------------------------------------

test("H541 CA1: interpretarEnvio clasifica el fallo: 429 y 5xx reintentables, el resto de 4xx definitivo", () => {
  assert.deepEqual(avisosMod.FALLOS_ENVIO, ["red", "reintentable", "definitivo"]);
  assert.deepEqual(avisosMod.interpretarEnvio(201, { codigo: "0A1B-2C3D-4E5F" }), { ok: true, codigo: "0A1B-2C3D-4E5F" });
  for (const [estado, cuerpo] of [
    [503, { error: "no_disponible" }],
    [500, null],
    [502, "<html>"],
    [429, { error: "limite_diario" }],
    [429, null],
    [200, { codigo: "0A1B-2C3D-4E5F" }],
    [302, null],
  ]) {
    assert.deepEqual(avisosMod.interpretarEnvio(estado, cuerpo), { ok: false, fallo: "reintentable" }, `${estado}`);
  }
  for (const [estado, cuerpo] of [
    [400, { error: "foto_no_valida" }],
    [400, { error: "fuera_de_contrato" }],
    [403, { error: "verificacion_fallida" }],
    [413, { error: "envio_demasiado_grande" }],
    [404, null],
    [405, { error: "metodo_no_permitido" }],
  ]) {
    assert.deepEqual(avisosMod.interpretarEnvio(estado, cuerpo), { ok: false, fallo: "definitivo" }, `${estado}`);
  }
});

test("H541 CA1: se ofrece guardar con un fallo de red o reintentable, no con uno definitivo", () => {
  assert.equal(avisosMod.ofreceGuardar("red"), true);
  assert.equal(avisosMod.ofreceGuardar("reintentable"), true);
  assert.equal(avisosMod.ofreceGuardar("definitivo"), false);
  assert.equal(avisosMod.ofreceGuardar(undefined), false);
});

test("H541 CA1: un fallo de red dice noDisponibleRed, conserva el formulario y ofrece «Guardar en este dispositivo»", () => {
  const { form, cuerpo, llamadas, todos } = formularioAbierto({});
  const nodos = todos();
  conId(nodos, "aviso-sentido-confirma").checked = true;
  conId(nodos, "aviso-correo").value = "persona@ejemplo.es";
  form.ponerFoto(0, "blob:foto-1");
  const guardar = conId(nodos, "aviso-guardar");
  const bloque = nodos.find((n) => n.className === "pc-envio__guardar");
  assert.equal(bloque.getAttribute("hidden"), "", "oculto hasta que se ofrece");
  form.mostrarEnviando();
  form.mostrarFallo({ texto: TXT.noDisponibleRed, guardar: "activo" });
  const estado = nodos.find((n) => n.className === "pc-envio__estado");
  assert.equal(estado.textContent, TXT.noDisponibleRed);
  assert.notEqual(TXT.noDisponibleRed, TXT.noDisponible);
  assert.equal(bloque.getAttribute("hidden"), null);
  assert.equal(guardar.textContent, "Guardar en este dispositivo");
  assert.equal(guardar.getAttribute("disabled"), null);
  const enviar = nodos.find((n) => n.getAttribute("type") === "submit");
  assert.equal(enviar.getAttribute("disabled"), null);
  // El formulario sigue ahí, con lo rellenado y la foto preparada.
  assert.ok(hijos(cuerpo).includes(conId(nodos, "aviso-correo")));
  assert.equal(conId(nodos, "aviso-correo").value, "persona@ejemplo.es");
  assert.ok(hijos(cuerpo).some((n) => n.tagName === "img" && n.getAttribute("src") === "blob:foto-1"));
  guardar.disparar("click");
  assert.equal(llamadas.at(-1)[0], "guardar");
  assert.deepEqual(Object.keys(llamadas.at(-1)[1]).sort(), ["correo", "mayor_14", "mes_visita", "sentido"]);
});

test("H541 CA1: con un fallo definitivo sale noDisponible y no se ofrece guardar", () => {
  const { form, todos } = formularioAbierto({});
  const nodos = todos();
  form.mostrarFallo({ texto: TXT.noDisponibleRed, guardar: "activo" });
  form.mostrarFallo({ texto: TXT.noDisponible, guardar: "oculto" });
  const bloque = nodos.find((n) => n.className === "pc-envio__guardar");
  assert.equal(bloque.getAttribute("hidden"), "");
  assert.equal(nodos.find((n) => n.className === "pc-envio__estado").textContent, TXT.noDisponible);
  // mostrarNoDisponible (#369) es el fallo definitivo.
  form.mostrarNoDisponible();
  assert.equal(bloque.getAttribute("hidden"), "");
});

// --- CA2 -----------------------------------------------------------------------------------

test("H541 CA2: la comprobación previa es un GET sin credenciales ni referer, no-cors, tope de 10 s y sin datos", async () => {
  assert.equal(avisosMod.COMPROBACION_RECEPTOR.espera_ms, 10_000);
  const peticiones = [];
  const temporizador = temporizadorManual();
  const abortador = abortadorEspia();
  const ok = await avisosMod.comprobarReceptor({
    receptor: "https://paso-comun-avisos.ejemplo.workers.dev/avisos",
    pedir: async (url, opciones) => {
      peticiones.push([url, opciones]);
      return { type: "opaque", status: 0 };
    },
    crearAbortador: abortador.crear,
    temporizador,
  });
  assert.equal(ok, true, "una respuesta opaca cuenta como alcanzable");
  assert.equal(peticiones.length, 1);
  const [url, opciones] = peticiones[0];
  assert.equal(url, "https://paso-comun-avisos.ejemplo.workers.dev/avisos");
  assert.deepEqual(Object.keys(opciones).sort(), ["cache", "credentials", "method", "mode", "referrerPolicy", "signal"]);
  assert.equal(opciones.method, "GET");
  assert.equal(opciones.mode, "no-cors");
  assert.equal(opciones.credentials, "omit");
  assert.equal(opciones.referrerPolicy, "no-referrer");
  assert.equal(opciones.cache, "no-store");
  assert.ok(!("body" in opciones) && !("headers" in opciones));
  assert.equal(temporizador.r.puestos[0].ms, 10_000);
  assert.deepEqual(temporizador.r.quitados, [1], "siempre quita el temporizador");
});

test("H541 CA2: un rechazo, un tope vencido o un receptor sin configurar dan false sin lanzar", async () => {
  const base = { receptor: "https://x.workers.dev/avisos", crearAbortador: abortadorEspia().crear };
  const t1 = temporizadorManual();
  assert.equal(await avisosMod.comprobarReceptor({ ...base, temporizador: t1, pedir: () => Promise.reject(new TypeError("Failed to fetch")) }), false);
  assert.deepEqual(t1.r.quitados, [1]);
  assert.equal(await avisosMod.comprobarReceptor({ ...base, temporizador: temporizadorManual(), pedir: () => { throw new Error("síncrono"); } }), false);
  // Tope: la petición no termina nunca; al vencer, se aborta y da false.
  const t2 = temporizadorManual();
  const ab = abortadorEspia();
  const promesa = avisosMod.comprobarReceptor({ ...base, crearAbortador: ab.crear, temporizador: t2, pedir: () => new Promise(() => {}) });
  t2.vencer();
  assert.equal(await promesa, false);
  assert.equal(ab.r.abortado, 1);
  assert.deepEqual(t2.r.quitados, [1]);
  let pedidas = 0;
  for (const receptor of [null, "", undefined, 3]) {
    assert.equal(await avisosMod.comprobarReceptor({ ...base, receptor, temporizador: temporizadorManual(), pedir: () => (pedidas += 1) }), false);
  }
  assert.equal(pedidas, 0);
});

test("H541 CA2: si el receptor no se alcanza, se avisa antes de rellenar y el formulario sigue usable para guardar", () => {
  const { form, cuerpo, llamadas, todos } = formularioAbierto({});
  const nodos = todos();
  const aviso = conId(nodos, "aviso-conexion");
  assert.equal(aviso.getAttribute("hidden"), "");
  assert.equal(aviso.getAttribute("role"), "status");
  form.mostrarReceptorNoAlcanzable("activo");
  assert.equal(aviso.getAttribute("hidden"), null);
  assert.equal(aviso.textContent, TXT.receptorNoAlcanzable);
  // Está antes de los campos: justo tras la introducción.
  const formulario = cuerpo.children[0];
  assert.ok(formulario.children.indexOf(aviso) < formulario.children.indexOf(conId(nodos, "aviso-sentido")));
  // Se pueden preparar las fotos y guardar.
  const fotos = conId(nodos, "aviso-fotos");
  fotos.files = [{ nombre: "x" }];
  fotos.disparar("change");
  assert.equal(llamadas.at(-1)[0], "fotos");
  const guardar = conId(nodos, "aviso-guardar");
  assert.equal(guardar.getAttribute("disabled"), null);
  guardar.disparar("click");
  assert.equal(llamadas.at(-1)[0], "guardar");
});

// --- CA3 -----------------------------------------------------------------------------------

test("H541 CA3: el registro guardado tiene exactamente las claves de la política, sin correo, token ni nada del original", async () => {
  const { almacen, gestor } = gestor541();
  const resultado = await gestor.guardar({
    ...DATOS541,
    fotos: [FOTO541, FOTO541_B],
    // Lo que no debe guardarse aunque llegue: se ignora.
    correo: "persona@ejemplo.es",
    turnstile: "token",
    codigo: "0A1B-2C3D-4E5F",
    name: "IMG_0001.JPG",
    size: 123,
    lastModified: 1,
    type: "image/heic",
  });
  assert.deepEqual(resultado, { ok: true });
  const [valor] = [...almacen.r.datos.values()];
  assert.deepEqual(Object.keys(valor), [...borradoresMod.ESQUEMA_BORRADOR]);
  assert.deepEqual(borradoresMod.ESQUEMA_BORRADOR, ["municipio", "capa", "trail_public_id", "sentido", "mes_visita", "mayor_14", "fotos", "guardado_en"]);
  assert.equal(valor.guardado_en, "2026-12-05T10:00:00.000Z");
  assert.equal(valor.mayor_14, true);
  const texto = JSON.stringify({ ...valor, fotos: null });
  for (const prohibido of ["persona@ejemplo.es", "token", "0A1B", "IMG_0001", "heic"]) assert.ok(!texto.includes(prohibido), prohibido);
  // Las fotos son byte a byte las que pasan el filtro del visor (y una copia, no la misma memoria).
  assert.equal(valor.fotos.length, 2);
  assert.deepEqual([...valor.fotos[0]], [...avisosMod.limpiarJpeg(FOTO541)]);
  assert.deepEqual([...valor.fotos[1]], [...FOTO541_B]);
  assert.ok(valor.fotos[0] instanceof Uint8Array);
});

test("H541 CA3: con punto, la clave `punto` redondeada a 6 decimales; sin él, la clave no existe", async () => {
  const con = borradoresMod.construirBorrador({ ...DATOS541, punto: [-3.4012345678, 40.1234567891] }, AHORA541);
  assert.deepEqual(Object.keys(con), [...borradoresMod.ESQUEMA_BORRADOR, "punto"]);
  assert.deepEqual(con.punto, [-3.401235, 40.123457]);
  const sin = borradoresMod.construirBorrador({ ...DATOS541, punto: null }, AHORA541);
  assert.ok(!("punto" in sin));
});

test("H541 CA3: una foto sin filtrar (con EXIF), de más o un tramo no avisable no se guardan", async () => {
  const conExif = jpegSintetico({ antes: [APP0_OK, EXIF_GPS] });
  for (const malo of [
    { fotos: [conExif] },
    { fotos: [] },
    { fotos: [FOTO541, FOTO541, FOTO541] },
    { fotos: ["no es un jpeg"] },
    { trailId: "no-es-un-id" },
    { sentido: "otro" },
    { mayor14: false },
    { mes: "1999-12" },
  ]) {
    const { almacen, gestor } = gestor541();
    assert.deepEqual(await gestor.guardar({ ...DATOS541, ...malo }), { ok: false, motivo: "no_valido" }, JSON.stringify(Object.keys(malo)));
    assert.equal(almacen.r.datos.size, 0);
  }
});

// --- CA4 -----------------------------------------------------------------------------------

test("H541 CA4: el gestor no puede enviar: no recibe fetch y barrer, lleno y obtener no hacen ninguna petición", async () => {
  const original = globalThis.fetch;
  let peticiones = 0;
  globalThis.fetch = async () => {
    peticiones += 1;
    return { status: 201 };
  };
  try {
    const { almacen, gestor } = gestor541();
    await gestor.guardar({ ...DATOS541 });
    await gestor.guardar({ ...DATOS541, sentido: "desmiente" });
    assert.deepEqual(Object.keys(gestor).sort(), ["barrer", "borrar", "guardar", "lleno", "obtener"]);
    const { vigentes } = await gestor.barrer();
    assert.equal(vigentes.length, 2);
    await gestor.lleno();
    await gestor.obtener(vigentes[0].clave);
    assert.equal(peticiones, 0, "abrir el visor con borradores no hace ninguna petición");
    assert.equal(almacen.r.datos.size, 2);
  } finally {
    globalThis.fetch = original;
  }
});

test("H541 CA4: el aviso de un borrador es aviso@1 con el token de ese envío y el correo que se escriba entonces", () => {
  const registro = registro541({ punto: [-3.401235, 40.123457] });
  const json = JSON.parse(borradoresMod.avisoDesdeBorrador(registro, { correo: " persona@ejemplo.es ", turnstile: "token-nuevo" }));
  assert.deepEqual(json, {
    contrato: "aviso@1",
    municipio: "28043",
    capa: "discrepancias",
    trail_public_id: ID_AVISO,
    sentido: "confirma",
    mes_visita: "2026-11",
    mayor_14: true,
    correo: "persona@ejemplo.es",
    punto: [-3.401235, 40.123457],
    turnstile: "token-nuevo",
  });
  assert.equal(validarAviso(json, AHORA541).ok, true);
  const sinCorreo = JSON.parse(borradoresMod.avisoDesdeBorrador(registro541(), { turnstile: "otro" }));
  assert.ok(!("correo" in sinCorreo) && !("punto" in sinCorreo));
  assert.throws(() => borradoresMod.avisoDesdeBorrador(registro541(), {}));
});

test("H541 CA4: la lista pinta los borradores, vuelve a pedir el correo y envía solo al pulsar «Enviar»", () => {
  const { doc, lista, llamadas, todos } = listaAbierta(ITEMS541);
  assert.equal(doc.elementos.borradores.getAttribute("hidden"), null);
  assert.equal(doc.elementos["borradores-titulo"].textContent, "Avisos guardados sin enviar (2)");
  assert.equal(llamadas.length, 0, "abrir la lista no envía nada");
  const nodos = todos();
  const correo = conId(nodos, "borradores-correo");
  assert.equal(correo.value, "", "el correo no se guarda: se vuelve a pedir");
  assert.equal(correo.getAttribute("type"), "email");
  assert.ok(nodos.some((n) => n.tagName === "label" && n.getAttribute("for") === "borradores-correo"));
  assert.ok(nodos.some((n) => n.textContent === ITEMS541[1].resumen));
  assert.equal(nodos.filter((n) => n.tagName === "img").length, 3);
  correo.value = "persona@ejemplo.es";
  const enviar = nodos.filter((n) => n.tagName === "button" && n.textContent === TXT.enviarBorrador);
  assert.equal(enviar.length, 2);
  enviar[1].disparar("click");
  assert.deepEqual(llamadas.at(-1), ["enviar", 2, { correo: "persona@ejemplo.es" }]);
  lista.mostrarEnviando(2);
  assert.equal(enviar[0].getAttribute("disabled"), "");
  enviar[0].disparar("click");
  assert.equal(llamadas.length, 1, "sin doble envío mientras uno está en curso");
  // Otro fallo: el borrador sigue y sale el texto que toque.
  lista.ponerEstado(TXT.noDisponibleRed);
  assert.ok(nodos.some((n) => n.className === "pc-borradores__estado" && n.textContent === TXT.noDisponibleRed));
  assert.equal(enviar[0].getAttribute("disabled"), null);
  nodos.filter((n) => n.tagName === "button" && n.textContent === TXT.borrarBorrador)[0].disparar("click");
  assert.deepEqual(llamadas.at(-1), ["borrar", 1]);
});

test("H541 CA4: con 201 la lista muestra el código como hoy y al cerrarla se descarta", () => {
  const { doc, lista, llamadas, cuerpo } = listaAbierta(ITEMS541);
  lista.mostrarExito("0A1B-2C3D-4E5F");
  assert.ok(cuerpo.textContent.includes("Tu código es 0A1B-2C3D-4E5F."));
  assert.ok(cuerpo.textContent.includes("no se guarda en este dispositivo"));
  const botones = hijos(cuerpo).filter((n) => n.tagName === "button");
  botones.find((b) => b.textContent === TXT.copiarCodigo).disparar("click");
  assert.deepEqual(llamadas.at(-1), ["copiar", "0A1B-2C3D-4E5F"]);
  botones.find((b) => b.textContent === TXT.borradoresCerrar).disparar("click");
  assert.deepEqual(llamadas.at(-1), ["cerrar"]);
  lista.cerrar();
  assert.equal(doc.elementos.borradores.getAttribute("hidden"), "");
  assert.ok(!cuerpo.textContent.includes("0A1B"));
  assert.equal(lista.estaAbierta(), false);
});

// --- CA5 -----------------------------------------------------------------------------------

test("H541 CA5: al barrer, un borrador de más de 7 días se borra antes de devolver nada y se cuenta", async () => {
  const almacen = almacenMemoria();
  almacen.r.datos.set(1, registro541({}, new Date(AHORA541.getTime() - 8 * DIA)));
  almacen.r.datos.set(2, registro541({}, new Date(AHORA541.getTime() - 7 * DIA))); // justo 7 días: vigente
  almacen.r.datos.set(3, registro541({}, new Date(AHORA541.getTime() - 7 * DIA - 1)));
  almacen.r.datos.set(4, registro541({}, new Date(AHORA541.getTime() - DIA)));
  const { gestor } = gestor541({ almacen });
  const resultado = await gestor.barrer();
  assert.equal(resultado.caducados, 2);
  assert.equal(resultado.disponible, true);
  assert.deepEqual(resultado.vigentes.map((v) => v.clave), [2, 4]);
  assert.deepEqual([...almacen.r.datos.keys()], [2, 4]);
  assert.equal(borradoresMod.CADUCIDAD_BORRADOR_MS, 7 * DIA);
  assert.equal(TXT.borradoresCaducados.replaceAll("{n}", "2"), "Se han borrado 2 avisos guardados que tenían más de 7 días sin enviar.");
});

test("H541 CA5: con 5 borradores, guardar da «límite» y el botón se desactiva con limiteBorradores", async () => {
  assert.equal(borradoresMod.TOPE_BORRADORES, 5);
  const { gestor } = gestor541();
  for (let k = 0; k < 5; k += 1) assert.deepEqual(await gestor.guardar({ ...DATOS541 }), { ok: true });
  assert.equal(await gestor.lleno(), true);
  assert.deepEqual(await gestor.guardar({ ...DATOS541 }), { ok: false, motivo: "limite" });
  const { form, todos } = formularioAbierto({});
  const nodos = todos();
  form.ponerGuardar("lleno");
  const guardar = conId(nodos, "aviso-guardar");
  assert.equal(guardar.getAttribute("disabled"), "");
  assert.equal(guardar.getAttribute("aria-disabled"), "true");
  assert.equal(conId(nodos, "aviso-guardar-texto").textContent, TXT.limiteBorradores);
  assert.equal(guardar.getAttribute("aria-describedby"), "aviso-guardar-texto");
});

test("H541 CA5: el control de la cabecera solo aparece con borradores vigentes", () => {
  const { doc, lista, llamadas } = listaAbierta(null);
  const control = doc.elementos["borradores-control"];
  lista.ponerControl(0);
  assert.equal(control.getAttribute("hidden"), "");
  lista.ponerControl(3);
  assert.equal(control.getAttribute("hidden"), null);
  assert.equal(control.textContent, "Avisos guardados sin enviar (3)");
  control.disparar("click");
  assert.deepEqual(llamadas.at(-1), ["abrir"]);
  doc.elementos["borradores-cerrar"].disparar("click");
  assert.deepEqual(llamadas.at(-1), ["cerrar"]);
  assert.equal(doc.elementos["borradores-cerrar"].getAttribute("aria-label"), TXT.borradoresCerrar);
});

// --- CA6 -----------------------------------------------------------------------------------

test("H541 CA6: sin almacenamiento disponible, guardar responde no_disponible y el barrido no rompe nada", async () => {
  const { gestor } = gestor541({ almacen: almacenMemoria({ falla: true }) });
  assert.deepEqual(await gestor.guardar({ ...DATOS541 }), { ok: false, motivo: "no_disponible" });
  assert.deepEqual(await gestor.barrer(), { vigentes: [], caducados: 0, disponible: false });
  assert.equal(await gestor.lleno(), false);
  assert.equal(await gestor.obtener(1), null);
  assert.deepEqual(await gestor.borrar(1), { ok: false });
  // Un almacén que devuelve algo que no es lo esperado tampoco guarda.
  const raro = { listar: async () => "x", anadirSiCabe: async () => "otra cosa", borrar: async () => {} };
  const g2 = borradoresMod.crearBorradores({ almacen: raro, ahora: () => AHORA541 });
  assert.deepEqual(await g2.guardar({ ...DATOS541 }), { ok: false, motivo: "no_disponible" });
  assert.equal((await g2.barrer()).disponible, false);
});

test("H541 CA6: «no se puede guardar» se dice sin perder el formulario abierto", () => {
  const { form, cuerpo, todos } = formularioAbierto({});
  const nodos = todos();
  conId(nodos, "aviso-sentido-desmiente").checked = true;
  form.ponerFoto(0, "blob:foto-1");
  form.mostrarNoSePuedeGuardar();
  assert.equal(nodos.find((n) => n.className === "pc-envio__estado").textContent, TXT.noSePuedeGuardar);
  assert.equal(conId(nodos, "aviso-sentido-desmiente").checked, true);
  assert.ok(hijos(cuerpo).some((n) => n.tagName === "img" && n.getAttribute("src") === "blob:foto-1"));
});

// --- CA8 -----------------------------------------------------------------------------------

test("H541 CA8: el gestor solo usa el almacén y el reloj inyectados", async () => {
  const almacen = almacenMemoria();
  let relojes = 0;
  const gestor = borradoresMod.crearBorradores({ almacen, ahora: () => ((relojes += 1), AHORA541) });
  await gestor.guardar({ ...DATOS541 });
  await gestor.barrer();
  assert.ok(relojes >= 2);
  assert.deepEqual(almacen.r.llamadas, ["anadirSiCabe", "listar"]);
});

// --- CA10 ----------------------------------------------------------------------------------

test("H541 CA10: un registro con otra forma se borra en el barrido, no cuenta como caducado y no se muestra", async () => {
  const bueno = registro541();
  const grande = jpegSintetico({ entre: null });
  const enorme = Uint8Array.from([...grande.subarray(0, grande.length - 2), ...new Array(1_000_001).fill(1), 0xff, 0xd9]);
  assert.ok(avisosMod.limpiarJpeg(enorme) !== null && enorme.length > 1_000_000);
  const { fotos: _f, ...sinFotos } = bueno;
  const malos = [
    { ...bueno, correo: "persona@ejemplo.es" }, // clave de más
    sinFotos, // clave de menos
    { ...bueno, mayor_14: "true" },
    { ...bueno, municipio: 28043 },
    { ...bueno, punto: null },
    { ...bueno, punto: [-3.4012345678, 40.1] }, // sin redondear
    { ...bueno, fotos: [jpegSintetico({ antes: [APP0_OK, EXIF_GPS] })] },
    { ...bueno, fotos: [enorme] },
    { ...bueno, fotos: [Array.from(FOTO541)] },
    { ...bueno, guardado_en: "ayer" },
    { ...bueno, guardado_en: "2026-12-05" },
    { ...bueno, guardado_en: new Date(AHORA541.getTime() + 2 * DIA).toISOString() },
    null,
    "texto",
    [bueno],
  ];
  const almacen = almacenMemoria();
  malos.forEach((m, k) => almacen.r.datos.set(k + 1, m));
  almacen.r.datos.set(100, bueno);
  const { gestor } = gestor541({ almacen });
  const resultado = await gestor.barrer();
  assert.equal(resultado.caducados, 0);
  assert.deepEqual(resultado.vigentes.map((v) => v.clave), [100]);
  assert.deepEqual([...almacen.r.datos.keys()], [100]);
  for (const m of malos) assert.equal(borradoresMod.estadoBorrador(m, AHORA541), "no_valido");
});

test("H541 CA10: un reloj adelantado al guardar no alarga la vida del borrador", async () => {
  // Guardado con el reloj 30 días adelantado: hoy está más de 1 día en el futuro, así que no vale.
  const adelantado = registro541({}, new Date(AHORA541.getTime() + 30 * DIA));
  assert.equal(borradoresMod.estadoBorrador(adelantado, AHORA541), "no_valido");
  // Dentro del margen de 1 día sigue valiendo, y caduca a los 7 días de su fecha.
  const poco = registro541({}, new Date(AHORA541.getTime() + 12 * 3_600_000));
  assert.equal(borradoresMod.estadoBorrador(poco, AHORA541), "vigente");
  assert.equal(borradoresMod.estadoBorrador(poco, new Date(AHORA541.getTime() + 8 * DIA)), "caducado");
  assert.equal(borradoresMod.MARGEN_FUTURO_MS, DIA);
  // Obtener un borrador que ya no vale lo borra y no lo devuelve (nunca se envía).
  const almacen = almacenMemoria();
  almacen.r.datos.set(1, adelantado);
  const { gestor } = gestor541({ almacen });
  assert.equal(await gestor.obtener(1), null);
  assert.equal(almacen.r.datos.size, 0);
  // Un reloj roto no da por vigente nada.
  assert.equal(borradoresMod.estadoBorrador(registro541(), new Date("x")), "no_valido");
});

// --- CA12 ----------------------------------------------------------------------------------

test("H541 CA12: un 201 sin código válido es reintentable: el borrador no se borra y se ofrece reenviar", () => {
  for (const cuerpo of [{}, null, { codigo: "abcd-efgh-jkmn" }, "0A1B-2C3D-4E5F"]) {
    const r = avisosMod.interpretarEnvio(201, cuerpo);
    assert.deepEqual(r, { ok: false, fallo: "reintentable" });
    assert.equal(avisosMod.ofreceGuardar(r.fallo), true);
  }
});

test("H541 CA12: si borrar falla tras un 201, el borrador sigue (se borra a mano o caduca)", async () => {
  const almacen = almacenMemoria({ fallaBorrar: true });
  almacen.r.datos.set(1, registro541());
  const { gestor } = gestor541({ almacen });
  assert.deepEqual(await gestor.borrar(1), { ok: false });
  assert.equal((await gestor.barrer()).vigentes.length, 1);
});

// Revisión de la PR #613: un 201 recibido borra el borrador aunque la lista ya no esté activa, y
// la lista no se cierra mientras se envía (app.js no corre en Node: se comprueba su fuente).
test("H541 CA4: con 201 el borrador se borra antes de mirar si la lista sigue abierta, y no se cierra durante el envío", () => {
  const app = readFileSync(join(SITE_DIR, "app.js"), "utf8");
  const enviar = app.slice(app.indexOf("async function enviarBorrador("), app.indexOf("async function borrarBorrador("));
  const tras = enviar.slice(enviar.indexOf("await enviarAlReceptor("));
  const borrar = tras.indexOf("if (respuesta.ok) await borradores.borrar(clave);");
  const salida = tras.indexOf("if (activo !== lista) return;");
  assert.ok(borrar >= 0, "con 201 se borra el borrador sin condición");
  assert.ok(salida > borrar, "el borrado va antes de salir por la lista cerrada");
  assert.equal(tras.match(/borradores\.borrar\(/g).length, 1, "un único borrado tras el envío");
  const cerrar = app.slice(app.indexOf("function cerrarLista()"));
  assert.match(cerrar.slice(0, cerrar.indexOf("\n  }\n")), /if \(enviando && activo === lista\) return;/);
  for (const nombre of ["function abrir()", "function abrirUso()"]) {
    const cuerpo = app.slice(app.indexOf(nombre), app.indexOf(nombre) + 200);
    assert.match(cuerpo, /if \(enviando && activo === lista\) return;/, `${nombre} no cierra la lista en pleno envío`);
  }
});

// Revisión de la PR #613: en un navegador `children` es un HTMLCollection (sin flatMap) y
// `tagName` va en mayúsculas. El doble imita los dos para que la trampa de foco se pruebe de verdad.
test("H541 CA4: Tab y Mayús+Tab ciclan el foco dentro de la lista con un DOM como el del navegador", () => {
  const { doc, lista } = listaAbierta(ITEMS541);
  doc.activeElement = null;
  const comoNavegador = (nodo) => {
    const hijosReales = nodo.children.map(comoNavegador);
    const coleccion = { length: hijosReales.length, item: (k) => hijosReales[k] ?? null, [Symbol.iterator]: () => hijosReales[Symbol.iterator]() };
    hijosReales.forEach((h, k) => (coleccion[k] = h));
    Object.defineProperty(nodo, "children", { value: coleccion, configurable: true });
    nodo.tagName = String(nodo.tagName).toUpperCase();
    nodo.focus = () => (doc.activeElement = nodo);
    return nodo;
  };
  const cerrarBoton = comoNavegador(doc.elementos["borradores-cerrar"]);
  comoNavegador(doc.elementos["borradores-cuerpo"]);
  assert.ok(!Array.isArray(doc.elementos["borradores-cuerpo"].children), "el doble no es un array");
  const plano = (n) => Array.from(n.children).flatMap((h) => [h, ...plano(h)]);
  const enfocables = [cerrarBoton, ...plano(doc.elementos["borradores-cuerpo"]).filter((n) => n.tagName === "BUTTON" || n.tagName === "INPUT")];
  assert.equal(enfocables.length, 6, "cerrar, correo y enviar/borrar de cada borrador");
  const pulsar = (shiftKey) => {
    const evento = { key: "Tab", shiftKey, prevenido: false, preventDefault() { this.prevenido = true; } };
    doc.elementos.borradores.oyentes.keydown(evento);
    assert.equal(evento.prevenido, true, "Tab no sale del diálogo");
  };
  pulsar(false);
  assert.equal(doc.activeElement, enfocables[0], "sin foco dentro, Tab va al primero");
  pulsar(false);
  assert.equal(doc.activeElement, enfocables[1]);
  enfocables.at(-1).focus();
  pulsar(false);
  assert.equal(doc.activeElement, enfocables[0], "desde el último, Tab vuelve al primero");
  pulsar(true);
  assert.equal(doc.activeElement, enfocables.at(-1), "desde el primero, Mayús+Tab va al último");
  lista.mostrarEnviando(1);
  const sinDesactivados = enfocables.filter((n) => n.getAttribute("disabled") === null);
  sinDesactivados.at(-1).focus();
  pulsar(false);
  assert.equal(doc.activeElement, sinDesactivados[0], "los botones desactivados no reciben el foco");
});

test("H541 CA4: el resumen de la lista sale rotulado y sin HTML", () => {
  const resumen = borradoresMod.resumenBorrador(registro541(), {
    nombresMes: AVISOS.meses,
    rotulosSentido: TXT.sentidos,
    nombreMunicipio: (ine) => (ine === "28043" ? "Colmenar de Oreja" : null),
  });
  assert.deepEqual(resumen, { municipio: "Colmenar de Oreja", sentido: "No se podía pasar", mes: "noviembre de 2026", fecha: "05/12/2026" });
  assert.equal(
    borradoresMod.rotularResumen(resumen, TXT.borradorResumen),
    "Colmenar de Oreja · No se podía pasar · noviembre de 2026 · guardado el 05/12/2026",
  );
  const otra = borradoresMod.resumenBorrador(registro541(), { nombresMes: AVISOS.meses, rotulosSentido: TXT.sentidos, nombreMunicipio: () => null, fecha: () => "hoy" });
  assert.equal(otra.municipio, "28043");
  assert.equal(otra.fecha, "hoy");
});

// --- Historia #633: capa «Fuentes y puentes (NGBE)» (primera capa de puntos) ---------------
// Nombres «H633 CA<n>:». Fixture sintética en tests/fixtures/visor/ngbe.

const NGBE = CONFIG.capas.find((c) => c.id === "nomenclator_ngbe");
const NGBE_JSON = JSON.parse(await readFile(join(FIXTURES, "..", "ngbe", "99001.geojson"), "utf8"));

function circuloFalso(latlng, opciones) {
  const c = {
    latlng,
    opciones,
    radio: opciones.radius,
    setRadius(r) {
      c.radio = r;
      return c;
    },
    getLatLng: () => latlng,
  };
  return c;
}

test("H633 CA1: los puntos son círculos con la clave propia, por encima del camino y por debajo de los indicios", () => {
  const { mapa, reg } = mapaReal();
  const antes = globalThis.L.circleMarker;
  globalThis.L.circleMarker = circuloFalso;
  try {
    dibujar(mapa, reg, "nomenclator_ngbe", NGBE_JSON, { clave: "nomenclatorNgbe", orden: NGBE.orden });
    const [halo, linea] = reg.geojsons.slice(-2);
    assert.equal(typeof linea.opciones.pointToLayer, "function");
    const c = linea.opciones.pointToLayer(NGBE_JSON.features[0], [40.1, -3.39]);
    const h = halo.opciones.pointToLayer(NGBE_JSON.features[0], [40.1, -3.39]);
    assert.equal(c.opciones.pane, "pc-capa-nomenclator_ngbe");
    assert.equal(c.opciones.radius, 5);
    assert.ok(h.opciones.radius > c.opciones.radius, "halo más grande, debajo");
    assert.equal(h.opciones.interactive, false);
  } finally {
    globalThis.L.circleMarker = antes;
  }
  assert.equal(Number(reg.panes["pc-capa-nomenclator_ngbe"].style.zIndex), 435);
  assert.ok(NGBE.orden > CONFIG.capas.find((c) => c.id === "camino_actual").orden);
  assert.ok(NGBE.orden > CONFIG.capas.find((c) => c.id === "vias_pecuarias").orden);
  assert.ok(NGBE.orden < CONFIG.capas.find((c) => c.id === "discrepancias").orden);
  assert.equal(NGBE.estilo.clave, "nomenclatorNgbe");
  assert.equal(NGBE.tipo, "punto");
});

test("H633 CA1: radio por estado y color propio con relleno, en claro y oscuro", () => {
  const { CLAVES: claves, RADIO_PUNTO: radio, estiloTrazado: et, ESTILOS: est } = estilosMod;
  assert.ok(claves.includes("nomenclatorNgbe"));
  assert.deepEqual({ ...radio }, { normal: 5, hover: 6, seleccionado: 7 });
  for (const tema of ["claro", "oscuro"]) {
    const { linea } = et("nomenclatorNgbe", "normal", tema, true);
    assert.equal(linea.fill, true);
    for (const otra of claves.filter((c) => c !== "nomenclatorNgbe")) {
      assert.notEqual(linea.color, est[tema][otra].normal.linea.color, `${tema}: color distinto de ${otra}`);
    }
  }
});

test("H633 CA1: hover y selección cambian el radio y encuadrar un punto usa setView", () => {
  const { mapa, reg, m } = mapaReal();
  const antes = globalThis.L.circleMarker;
  globalThis.L.circleMarker = circuloFalso;
  try {
    const [{ linea, halo }] = dibujar(mapa, reg, "nomenclator_ngbe", NGBE_JSON, { clave: "nomenclatorNgbe", orden: 35 });
    linea.radio = 5;
    linea.setRadius = (r) => {
      linea.radio = r;
      return linea;
    };
    halo.setRadius = () => halo;
    linea.getLatLng = () => [40.1, -3.39];
    linea.disparar("mouseover");
    assert.equal(linea.radio, 6);
    linea.disparar("mouseout");
    assert.equal(linea.radio, 5);
    linea.disparar("click");
    assert.equal(linea.radio, 7);
    const antesEncuadres = m.encuadres.length;
    mapa.encuadrarRasgo("nomenclator_ngbe", "NGBE-1");
    assert.equal(m.encuadres.length, antesEncuadres, "sin fitBounds");
    assert.deepEqual(m.vistas.at(-1), [[40.1, -3.39], 17]);
  } finally {
    globalThis.L.circleMarker = antes;
  }
});

test("H633 CA2: la ficha lleva el rótulo del subtipo, el texto aprobado y la fuente, y nada más", () => {
  const f = fichaDe(NGBE, { subtipo: "pozo", fecha_dato: "2026-01-01", id: "NGBE-1", etiqueta: "Tío Prueba" });
  assert.equal(f.titulo, "Fuentes y puentes (NGBE)");
  assert.equal(f.nombre, "Pozo");
  assert.equal(f.texto, NGBE.textoFicha);
  assert.equal(f.fuente, NGBE.fuente);
  assert.deepEqual(Object.keys(f).sort(), ["fuente", "nombre", "texto", "titulo"]);
  for (const [clave, rotulo] of [["fuente", "Fuente"], ["manantial", "Manantial"], ["pozo", "Pozo"], ["puente", "Puente"]]) {
    assert.equal(fichaDe(NGBE, { subtipo: clave }).nombre, rotulo);
  }
  for (const raro of ["Tío Prueba", "toString", "__proto__", "constructor", "", null, 5, undefined]) {
    assert.equal(fichaDe(NGBE, { subtipo: raro }).nombre, undefined, String(raro));
  }
  assert.equal(fichaDe(NGBE, null).nombre, undefined);
  assert.equal(fichaDe(MONTES, { subtipo: "pozo", nombre: "X" }).nombre, "X");
  assert.equal(NGBE.atribucion, "Obra derivada de NGBE Continua CC-BY 4.0 ign.es");
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).abrirFicha({ tipo: "trazado", capaId: NGBE.id, id: "NGBE-1", nombreCapa: NGBE.nombre, ficha: f, atribucion: NGBE.atribucion });
  const t = panelDe(doc).textContent;
  for (const s of ["Pozo", NGBE.textoFicha, NGBE.fuente, NGBE.atribucion]) assert.ok(t.includes(s), s);
  for (const no of ["2026-01-01", "NGBE-1", "Tío Prueba"]) assert.ok(!t.includes(no), no);
});

test("H633 CA3: apagada al abrir y sin interruptor si ningún municipio la publica", async () => {
  assert.equal(NGBE.visibleInicial, false);
  assert.equal(NGBE.ocultarSiAusente, true);
  const ruta = "nomenclator_ngbe/99001.geojson";
  const montar = async (enIndice) => {
    const disponibilidad = [];
    const cargar = async (r) => {
      if (r.endsWith("indice.json")) {
        return { municipios: INDICE.municipios.map((m, i) => (i === 0 && enIndice ? { ...m, capas: { ...m.capas, nomenclator_ngbe: ruta } } : m)) };
      }
      if (r.endsWith(ruta)) return JSON.parse(JSON.stringify(NGBE_JSON));
      return cargarJsonFixture(r);
    };
    const mapa = crearMapaDoble();
    const vista = crearVistaDoble();
    vista.ponerCapaDisponible = (id, ok) => disponibilidad.push([id, ok]);
    const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
    await ctl.iniciar();
    return { mapa, ctl, disponibilidad };
  };
  const con = await montar(true);
  assert.deepEqual(con.disponibilidad.filter(([id]) => id === "nomenclator_ngbe"), [["nomenclator_ngbe", true]]);
  await con.ctl.elegirMunicipio(con.ctl.estado.municipios[0].ine);
  assert.equal(con.mapa.presentes.get("nomenclator_ngbe"), false);
  assert.equal(con.mapa.r.anadidas.find((a) => a.id === "nomenclator_ngbe").opciones.clave, "nomenclatorNgbe");
  const sin = await montar(false);
  assert.deepEqual(sin.disponibilidad.filter(([id]) => id === "nomenclator_ngbe"), [["nomenclator_ngbe", false]]);
});

// --- Historia #402: capa de contexto «Planeamiento» ------------------------------------------
// Nombres «H402 CA<n>:». Fixture sintética en tests/fixtures/visor/planeamiento.

const PLAN = CONFIG.capas.find((c) => c.id === "planeamiento");
const RUTA_PLAN = "planeamiento/99001.geojson";
const PLAN_JSON = JSON.parse(await readFile(join(FIXTURES, "..", "planeamiento", "99001.geojson"), "utf8"));

async function iniciarPlaneamiento({ enIndice = true } = {}) {
  const llamadas = [];
  const cargar = async (ruta) => {
    llamadas.push(ruta);
    if (ruta.endsWith("indice.json")) {
      return {
        municipios: INDICE.municipios.map((m, i) =>
          i === 0 && enIndice ? { ...m, capas: { ...m.capas, planeamiento: RUTA_PLAN } } : m,
        ),
      };
    }
    if (ruta.endsWith(RUTA_PLAN)) return JSON.parse(JSON.stringify(PLAN_JSON));
    return cargarJsonFixture(ruta);
  };
  const disponibilidad = [];
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  vista.ponerCapaDisponible = (id, ok) => disponibilidad.push([id, ok]);
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar();
  return { mapa, vista, ctl, llamadas, disponibilidad };
}

test("H402 CA1: apagada al abrir, dibujada con la clave propia y con interruptor si está en el índice", async () => {
  assert.equal(PLAN.visibleInicial, false);
  assert.equal(PLAN.titulo, "Planeamiento");
  assert.equal(PLAN.tipo, "poligono");
  const { mapa, ctl, disponibilidad } = await iniciarPlaneamiento();
  assert.deepEqual(disponibilidad.filter(([id]) => id === "planeamiento"), [["planeamiento", true]]);
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  assert.equal(mapa.presentes.get("planeamiento"), false, "dibujada pero apagada");
  assert.equal(mapa.r.anadidas.find((a) => a.id === "planeamiento").opciones.clave, "planeamiento");
  ctl.cambiarCapa("planeamiento", true);
  assert.equal(mapa.presentes.get("planeamiento"), true);
});

test("H402 CA1: estilo neutro, continuo, de grosor propio, debajo de los trazados, en claro y oscuro", () => {
  const { CLAVES: claves, RELLENO: relleno, estiloTrazado: et, ESTILOS: est } = estilosMod;
  assert.ok(claves.includes("planeamiento"));
  for (const tema of ["claro", "oscuro"]) {
    const { linea } = et("planeamiento", "normal", tema, true);
    assert.equal(linea.fill, true);
    assert.equal(linea.fillOpacity, relleno.planeamiento);
    assert.equal(linea.dashArray, null, "continuo");
    for (const otra of ["montesUtilidadPublica", "servidumbreCauces", "viasPecuarias", "caminoActual", "indicioBaja", "indicioMedia", "indicioAlta", "candidato"]) {
      const o = est[tema][otra].normal.linea;
      assert.notEqual(linea.color, o.color, `${tema}: color distinto de ${otra}`);
      assert.ok(o.weight !== linea.weight || o.dashArray !== linea.dashArray, `${tema}: ${otra}`);
    }
  }
  const trazados = CONFIG.capas.filter((c) => ["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"].includes(c.id));
  assert.ok(trazados.length >= 3 && trazados.every((c) => PLAN.orden < c.orden));
});

test("H402 CA2: la ficha muestra el texto oficial entre comillas, el instrumento, las fechas, la fuente y la atribución, y nada más", async () => {
  const { mapa, vista, ctl } = await iniciarPlaneamiento();
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  const dibujada = mapa.r.anadidas.find((a) => a.id === "planeamiento");
  const p0 = PLAN_JSON.features[0].properties;
  const trampa = { ...p0, titular: "Persona Inventada", refcat: "99999A00100001" };
  dibujada.opciones.alPulsar(trampa, null);
  const modelo = vista.ficha;
  assert.deepEqual(Object.keys(modelo.ficha).sort(), ["campos", "fuente", "titulo"]);
  assert.deepEqual(modelo.ficha.campos.map((c) => c.rotulo), ["Texto oficial", "Instrumento", "Fecha del instrumento", "Fecha de consulta"]);
  assert.equal(modelo.atribucion, PLAN.atribucion);
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).abrirFicha(modelo);
  const t = panelDe(doc).textContent;
  for (const s of [`«${p0.texto_oficial}»`, p0.instrumento, "30-01-1985", "06-12-2026", PLAN.fuente, PLAN.atribucion]) {
    assert.ok(t.includes(s), s);
  }
  for (const no of ["Persona Inventada", "99999A00100001", "parcelacion_catalogada", "categoria"]) assert.ok(!t.includes(no), no);
  // Valores ausentes o de otro tipo no se pintan.
  const f = fichaDe(PLAN, { texto_oficial: "Suelo No Urbanizable Común", instrumento: 5, fecha_instrumento: "" });
  assert.deepEqual(f.campos.map((c) => c.rotulo), ["Texto oficial"]);
  assert.equal(fichaDe(PLAN, null).campos, undefined);
  assert.equal(fichaDe(MONTES, { texto_oficial: "X" }).campos, undefined);
});

test("H402 CA3: ningún texto propio de la capa contiene «ilegal», «paso», «derecho», «corte» ni palabras vetadas", () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  assert.equal(PLAN.titulo, "Planeamiento");
  const textos = [PLAN.titulo, PLAN.nota, PLAN.nombre, PLAN.kitNombre, PLAN.fuente, PLAN.atribucion, ...PLAN.camposFicha.map((c) => c.rotulo)];
  for (const t of textos) {
    assert.ok(!REFCAT.test(t), t);
    for (const palabra of ["ilegal", "paso", "derecho", "corte", "propietari", ...vetadas]) {
      assert.ok(!t.toLowerCase().includes(palabra), `${palabra}: ${t}`);
    }
  }
});

test("H402 CA4: sin la capa en el índice no hay interruptor y el visor funciona igual", async () => {
  const sin = await iniciarPlaneamiento({ enIndice: false });
  assert.deepEqual(sin.disponibilidad.filter(([id]) => id === "planeamiento"), [["planeamiento", false]]);
  await sin.ctl.elegirMunicipio(sin.ctl.estado.municipios[0].ine);
  assert.ok(!sin.llamadas.some((r) => r.includes("planeamiento") && !r.endsWith("indice.json")));
  assert.equal(sin.vista.estados.vias_pecuarias, "ok");
});

test("H402 CA5: la atribución sale en el pie solo con la capa activa y cargada", async () => {
  const { mapa, ctl } = await iniciarPlaneamiento();
  await ctl.elegirMunicipio(ctl.estado.municipios[0].ine);
  const base = [...BASE_MUNICIPIO, VIAS.atribucion, CAMINO.atribucion];
  ctl.cambiarCapa("planeamiento", true);
  assert.ok(ultima(mapa.r.atribuciones).includes(PLAN.atribucion));
  ctl.cambiarCapa("planeamiento", false);
  assert.deepEqual(ultima(mapa.r.atribuciones), base);
});

test("H402 CA7: el kit de campo no nombra la capa de planeamiento", async () => {
  const { vista } = await iniciadoKit(conKit(kitIndice([kitEntrada(KIT_A)])));
  const nombres = [...vista.kit.capas, ...vista.kit.capasNoPublicadas];
  assert.ok(!nombres.includes(PLAN.kitNombre));
});

// --- Historia #403: contexto de planeamiento en la ficha del indicio ----------------------

const TEXTO_PLAN =
  "Contexto a verificar: unos 245 m de este tramo cruzan una zona que el planeamiento municipal " +
  "(NORMAS SUBSIDIARIAS, 1985) clasifica como parcelación catalogada; se ve en la capa " +
  "«Planeamiento». La comprobación es consultar a la Comunidad de Madrid si la vía pecuaria " +
  "está deslindada o si se modificó su trazado.";
const bloquePlan = (extra = {}) => ({
  categoria: "parcelacion_catalogada",
  metros_dentro: 245,
  texto: TEXTO_PLAN,
  instrumentos: [{ instrumento: "NORMAS SUBSIDIARIAS", fecha_instrumento: "1985-06-20" }],
  fecha_consulta: "2026-12-01",
  ...extra,
});

test("H403 CA2: la ficha pinta el texto del bloque tal cual, con textContent", () => {
  const { fichaPlaneamiento } = controladorMod;
  assert.deepEqual(fichaPlaneamiento({ planeamiento: bloquePlan() }), { texto: TEXTO_PLAN });
  const nodo = nodoDe(propsIndicio({ planeamiento: bloquePlan() }));
  const parrafos = hijos(nodo).filter((n) => n.className === "pc-planeamiento");
  assert.equal(parrafos.length, 1);
  assert.equal(parrafos[0].textContent, TEXTO_PLAN);
  assert.equal(parrafos[0].tagName, "p");
  // Un texto con marcado no se interpreta: va como texto.
  const marcado = nodoDe(propsIndicio({ planeamiento: bloquePlan({ texto: "<b>x</b>" }) }));
  const p = hijos(marcado).find((n) => n.className === "pc-planeamiento");
  assert.equal(p.textContent, "<b>x</b>");
  assert.equal(p.children.length, 0);
});

test("H403 CA2: el visor no guarda copia del texto en config.js", async () => {
  const config = await readFile(join(VISOR_DIR, "config.js"), "utf8");
  assert.ok(!config.includes("parcelación catalogada"));
  assert.ok(!config.includes("Contexto a verificar"));
});

test("H403 CA3: sin bloque, o con un bloque que no vale, no hay línea (falla cerrado)", () => {
  const { fichaPlaneamiento } = controladorMod;
  const malos = [
    undefined,
    null,
    [],
    "texto",
    bloquePlan({ categoria: "urbano" }),
    bloquePlan({ texto: "  " }),
    bloquePlan({ texto: 3 }),
    bloquePlan({ metros_dentro: 9 }),
    bloquePlan({ metros_dentro: 12.5 }),
    bloquePlan({ metros_dentro: "245" }),
  ];
  for (const malo of malos) {
    assert.equal(fichaPlaneamiento({ planeamiento: malo }), null, JSON.stringify(malo));
    const nodo = nodoDe(propsIndicio(malo === undefined ? {} : { planeamiento: malo }));
    assert.ok(!hijos(nodo).some((n) => n.className === "pc-planeamiento"));
  }
  // Sin la clave, la ficha es la de antes: ninguna clave nueva.
  assert.ok(!Object.hasOwn(fichaIndicio(propsIndicio(), CONFIG), "planeamiento"));
});

test("H735 CA8: el GPX admite las claves revision y campo", () => {
  for (const clave of ["revision", "campo"]) {
    assert.ok(gpxMod.PROPIEDADES_PERMITIDAS.discrepancias.includes(clave));
  }
});

test("H403 CA9: el GPX admite la clave planeamiento y no la exporta", () => {
  assert.ok(gpxMod.PROPIEDADES_PERMITIDAS.discrepancias.includes("planeamiento"));
});

// --- Historia #736: el visor pinta los indicios revisados (nombres «H736 CA<n>:» y «H871 CA9:») ----
// Fixture SINTÉTICA `tests/fixtures/site/indicios_revision_28043.geojson`, con la forma de #735: un tramo sin
// revisión, uno revisado con marca de campo, uno «sin confirmar» de un fichero antiguo y uno con una marca de
// forma desconocida. Desde #871 (ADR 0153) un rechazado no se publica y «sin confirmar» es forma desconocida.
// Todo el bloque va entre llaves: sus ayudantes no pisan los de otras historias (lección de #460).
{
const REV = JSON.parse(await readFile(process.env.VISOR_INDICIOS_REVISION, "utf8"));
const T = CONFIG.textos.revisionIndicios;
const [F_SIN, F_REV, F_NO, F_RARO] = REV.features;
const estilosMod = await importar("estilos-capas.js");
const ctlMod = await importar("controlador.js");
const clavePorProps = (p) => ctlMod.opcionesDeEstilo(INDICIOS, CONFIG).claveDe(p);
const porClase736 = (nodo, clase) => hijos(nodo).filter((n) => String(n.className).split(" ").includes(clase));

async function abrir736(col = REV, idFicha = F_REV.id) {
  const { cargar } = cargadorIndicios(col);
  const mapa = crearMapaDoble();
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA });
  await ctl.iniciar({ municipio: INDICE.municipios[0].ine });
  const dibujada = mapa.r.anadidas.find((a) => a.id === "discrepancias");
  const f = dibujada.geojson.features.find((x) => String(x.id).endsWith(idFicha));
  dibujada.opciones.alPulsar(f.properties, f.id);
  return { mapa, doc, dibujada, ficha: doc.elementos["ficha-cuerpo"] };
}
const marcas736 = (ficha) => porClase736(ficha, "pc-marca");
const textoMarca = (n) => hijos(n).filter((h) => String(h.className).includes("pc-marca__texto")).map((h) => h.textContent).join("");

async function registrando(fn) {
  const original = console.error;
  const registrados = [];
  console.error = (...args) => registrados.push(args.join(" "));
  try {
    return [await fn(), registrados];
  } finally {
    console.error = original;
  }
}

test("H736 CA1: un tramo revisado muestra «Revisado por una persona.» junto a la confianza y conserva su estilo", async () => {
  const d = await abrir736();
  const ms = marcas736(d.ficha);
  assert.equal(ms.filter((m) => String(m.className).includes("pc-marca--revisado")).length, 1);
  assert.equal(textoMarca(ms[0]), T.revisado);
  assert.equal(T.revisado, "Revisado por una persona.");
  const texto = d.ficha.textContent;
  assert.ok(texto.includes("confianza alta"), "la confianza publicada no cambia");
  assert.ok(texto.indexOf("confianza alta") < texto.indexOf(T.revisado) && texto.indexOf(T.revisado) < texto.indexOf(CONFIG.textos.avisoIndicio));
  assert.equal(clavePorProps(F_REV.properties), "indicioAlta", "en el mapa conserva el estilo de su confianza");
});

test("H736 CA2: un «sin confirmar» antiguo se pinta con la clave de su confianza, sin marca y sin ocultarse", async () => {
  // Enmendado por #871 (ADR 0153 §5): ya no hay estilo ni marca «sin confirmar».
  const [d] = await registrando(() => abrir736(REV, F_NO.id));
  assert.equal(d.dibujada.geojson.features.length, REV.features.length, "ningún tramo se filtra");
  assert.equal(clavePorProps(F_NO.properties), "indicioMedia");
  assert.equal(INDICIOS.estilo.sinConfirmar, undefined);
  assert.equal(marcas736(d.ficha).length, 0);
  assert.ok(d.ficha.textContent.includes("confianza media"));
});

test("H871 CA9: un fichero antiguo con revision.estado = sin_confirmar se pinta como un tramo sin marca y se registra sin el texto", async () => {
  assert.equal(F_NO.properties.revision.estado, "sin_confirmar");
  const [d, errores] = await registrando(() => abrir736(REV, F_NO.id));
  assert.equal(marcas736(d.ficha).length, 0);
  assert.equal(clavePorProps(F_NO.properties), "indicioMedia", "la clave de su confianza");
  const sinRevision = { ...F_NO.properties, revision: undefined };
  assert.equal(clavePorProps(sinRevision), clavePorProps(F_NO.properties));
  const [nulo, otros] = await registrando(() => ctlMod.revisionIndicio({ ...F_NO.properties }, CONFIG));
  assert.equal(nulo, null);
  assert.equal(otros.length, 1, "se registra, una vez por feature");
  for (const e of [...errores, ...otros]) assert.ok(!e.includes(F_NO.properties.revision.texto), e);
  // Ni leyenda, ni estilo, ni marca, ni filtro, ni marca de validación «sin confirmar».
  assert.equal(T.sinConfirmar, undefined);
  assert.equal(T.leyendaSinConfirmar, undefined);
  assert.equal((await importar("config.js")).REVISION_INDICIOS_VALIDACION, undefined);
  const html = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "index.html"), "utf8");
  assert.ok(!html.includes("sin confirmar") && !html.includes("sinconfirmar"));
  const css = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "estilo.css"), "utf8");
  assert.ok(!css.includes("pc-marca--sin-confirmar") && !css.includes("pc-muestra--sinconfirmar"));
  for (const fichero of ["controlador.js", "vista.js", "config.js"]) {
    const js = readFileSync(new URL(`../../site/${fichero}`, import.meta.url), "utf-8");
    assert.ok(!js.includes('"sin_confirmar"') && !js.includes("sinConfirmar"), fichero);
  }
});

test("H736 CA3: sin revisión o con una forma desconocida se pinta y se muestra como hoy, y se registra sin el texto", async () => {
  const [d, errores] = await registrando(async () => {
    const sin = await abrir736(REV, F_SIN.id);
    assert.equal(marcas736(sin.ficha).length, 0);
    assert.equal(clavePorProps(F_SIN.properties), "indicioMedia");
    const raro = await abrir736(REV, F_RARO.id);
    assert.equal(marcas736(raro.ficha).length, 0);
    assert.equal(clavePorProps(F_RARO.properties), "indicioBaja");
    for (const r of [{ estado: "otro", texto: T.revisado }, { estado: "revisado" }, "revisado", [], { estado: "sin_confirmar", texto: T.revisado }]) {
      assert.equal(clavePorProps({ ...F_SIN.properties, revision: r }), "indicioMedia");
      assert.equal(ctlMod.revisionIndicio({ ...F_SIN.properties, revision: r }, CONFIG), null);
    }
    return raro;
  });
  assert.ok(errores.length >= 2, "se registra");
  const textoRaro = F_RARO.properties.revision.texto;
  for (const e of errores) assert.ok(!e.includes(textoRaro) && !e.includes("undefined"), e);
  assert.equal(d.dibujada.geojson.features.length, REV.features.length);
});

test("H736 CA4: la marca de campo es aparte de la de revisión; sin campo no hay nada", async () => {
  const d = await abrir736();
  const ms = marcas736(d.ficha);
  assert.equal(ms.length, 2);
  assert.ok(String(ms[1].className).includes("pc-marca--campo"));
  assert.equal(textoMarca(ms[1]), "Comprobado sobre el terreno, diciembre de 2026");
  assert.equal(textoMarca(ms[1]), F_REV.properties.campo.texto);
  assert.equal(marcas736((await abrir736(REV, F_SIN.id)).ficha).length, 0);
  // Un campo con otro texto, otro valor o un mes inválido no se muestra.
  const [, errores] = await registrando(async () => {
    const malos = [
      { ...F_REV.properties.campo, texto: "Comprobado sobre el terreno, enero de 2026" },
      { ...F_REV.properties.campo, valor: "no_comprobable" },
      { ...F_REV.properties.campo, mes: "2026-13" },
    ];
    for (const c of malos) {
      const col = { ...REV, features: [{ ...F_REV, properties: { ...F_REV.properties, campo: c } }] };
      const x = await abrir736(col);
      assert.equal(marcas736(x.ficha).filter((m) => String(m.className).includes("pc-marca--campo")).length, 0);
    }
  });
  assert.equal(errores.length, 3);
  assert.ok(errores.every((e) => !e.includes("terreno")));
});

test("H736 CA5: las marcas se distinguen sin el color: texto de la marca y lector de pantalla", async () => {
  // Enmendado por #871 (ADR 0153): sin estado «sin confirmar», sin su patrón ni su leyenda.
  // Texto de las marcas: visible y no solo icono (el icono es decorativo).
  const d = await abrir736();
  for (const m of marcas736(d.ficha)) {
    assert.equal(m.tagName, "li");
    assert.ok(textoMarca(m).length > 10);
    const icono = hijos(m).filter((h) => String(h.className).includes("pc-marca__icono"));
    assert.equal(icono.length, 1);
    assert.equal(icono[0].atributos["aria-hidden"], "true");
    assert.equal(icono[0].textContent, "");
  }
  const css = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "estilo.css"), "utf8");
  assert.match(css, /\.pc-marca \{[^}]*font-size: var\(--text-sm\)/);
  assert.ok(!/\.pc-marca[^{]*\{[^}]*outline: none/.test(css));
});

test("H736 CA6: un tramo revisado pinta su bloque de imágenes con el aviso de revisado y no con otro texto", async () => {
  const d = await abrir736(REV, F_REV.id);
  const avisos = hijos(d.ficha).filter((n) => String(n.className).includes("pc-comparacion__aviso"));
  assert.equal(avisos.length, 1);
  assert.equal(avisos[0].textContent, T.avisoImagenes);
  assert.equal(porTag(d.ficha, "img").length, 2);
  // El de siempre sigue valiendo; cualquier otro texto no pinta el bloque.
  const conAviso = (aviso) => ({
    ...F_REV.properties,
    imagenes_comparacion: { ...F_REV.properties.imagenes_comparacion, aviso },
  });
  const bloque = (aviso) => ctlMod.fichaImagenesIndicio(conAviso(aviso), null, CONFIG);
  assert.notEqual(bloque(CONFIG.textos.avisoImagenesLimitadas), null);
  assert.notEqual(bloque(T.avisoImagenes), null);
  assert.equal(bloque(`${T.avisoImagenes} más`), null);
  assert.equal(bloque("otro"), null);
  // El aviso de revisado en un tramo sin marca de revisión no vale.
  const sinMarca = { ...conAviso(T.avisoImagenes), revision: undefined };
  assert.equal(ctlMod.fichaImagenesIndicio(sinMarca, null, CONFIG), null);
});

test("H736 CA7: las copias de config.js son las aprobadas", async () => {
  // Enmendado por #871 (ADR 0153): `REVISION_INDICIOS_VALIDACION` desaparece con lo que marcaba.
  assert.equal(T.revisado, "Revisado por una persona.");
  assert.equal(T.avisoImagenes, "Las imágenes muestran el terreno en cada vuelo disponible; no prueban por sí solas que no se pueda pasar.");
  assert.equal((await importar("config.js")).REVISION_INDICIOS_VALIDACION, undefined);
});

test("H736 CA9: invariantes del visor en lo nuevo: sin palabras vetadas ni referencias catastrales; la capa nace apagada", () => {
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS);
  const textos = JSON.stringify(T).toLowerCase();
  for (const w of vetadas) assert.ok(!textos.includes(w), w);
  assert.ok(!new RegExp(process.env.VISOR_REFCAT_RE).test(JSON.stringify(REV)));
  assert.equal(INDICIOS.visibleInicial, false);
});
}

// --- Historia #730: la ficha de la vía dice qué comprobar donde se retiraron trozos de indicio (nombres «H730 CA<n>:») ----
// Fixtures SINTÉTICAS en línea. Los textos viajan en el dato (`contexto_retirado@1`); el visor no guarda copia.
{
const { contextoRetiradoVia, FORMATO_CONTEXTO_RETIRADO } = controladorMod;
const ENC = "Encabezado sintético de prueba:";
const T1 = "Texto uno sintético.";
const T2 = "Texto dos sintético.";
const T3 = "Texto tres sintético.";
const bloque = (vias, encabezado = ENC) => ({ contexto_retirado: { formato: FORMATO_CONTEXTO_RETIRADO, encabezado, vias } });

function cargador730(propiedadesPorIne) {
  const coleccion = (ine) => ({ type: "FeatureCollection", properties: propiedadesPorIne[ine] ?? {}, features: [] });
  return async (ruta) => {
    if (ruta.endsWith("indice.json")) {
      return {
        municipios: INDICE.municipios.map((m) =>
          m.ine in propiedadesPorIne ? { ...m, capas: { ...m.capas, discrepancias: `discrepancias/${m.ine}.geojson` } } : m,
        ),
      };
    }
    const dis = /discrepancias\/(\d+)\.geojson$/.exec(ruta);
    if (dis) return coleccion(dis[1]);
    return cargadorVias405()(ruta);
  };
}

async function abrir730(propiedadesPorIne) {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: cargador730(propiedadesPorIne), vista, config: CONFIG_HEREDADA });
  await ctl.iniciar({ municipio: A.ine });
  pulsar(mapa, "vias_pecuarias", 0); // vp-sint-a
  return { mapa, vista, ctl };
}

test("H730 CA3: la ficha de la vía muestra el encabezado y una línea por texto, tal cual vienen en el dato", async () => {
  const d = await abrir730({ [A.ine]: bloque([{ via: "vp-sint-a", textos: [T1, T2] }]) });
  assert.equal(d.vista.ficha.tipo, "via");
  assert.deepEqual(d.vista.ficha.via.contextoRetirado, { encabezado: ENC, textos: [T1, T2] });
  // La vista pinta una sección con el encabezado y una línea (li) por texto, solo con textContent.
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.abrirFicha(d.vista.ficha);
  const cuerpo = doc.elementos["ficha-cuerpo"];
  const seccion = hijos(cuerpo).find((n) => String(n.className).includes("ficha-via__retirado") && n.tagName === "section");
  assert.ok(seccion, "hay sección");
  const titulo = hijos(seccion).find((n) => String(n.className).includes("ficha-via__retirado-titulo"));
  assert.equal(titulo.textContent, ENC);
  assert.deepEqual(hijos(seccion).filter((n) => n.tagName === "li").map((n) => n.textContent), [T1, T2]);
});

test("H730 CA3: una vía sin entrada, o un dato sin la forma esperada, no lleva sección", async () => {
  const sin = await abrir730({ [A.ine]: bloque([{ via: "vp-sint-otra", textos: [T1] }]) });
  assert.equal(sin.vista.ficha.via.contextoRetirado, null);
  const sinMiembro = await abrir730({ [A.ine]: {} });
  assert.equal(sinMiembro.vista.ficha.via.contextoRetirado, null);
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).abrirFicha(sin.vista.ficha);
  assert.ok(!hijos(doc.elementos["ficha-cuerpo"]).some((n) => String(n.className).includes("ficha-via__retirado")));
  for (const malo of [
    { contexto_retirado: { formato: "contexto_retirado@3", encabezado: ENC, vias: [{ via: "vp-sint-a", textos: [T1] }] } },
    { contexto_retirado: { formato: FORMATO_CONTEXTO_RETIRADO, encabezado: " ", vias: [{ via: "vp-sint-a", textos: [T1] }] } },
    { contexto_retirado: { formato: FORMATO_CONTEXTO_RETIRADO, encabezado: ENC, vias: "x" } },
    { contexto_retirado: { formato: FORMATO_CONTEXTO_RETIRADO, encabezado: ENC, vias: [{ via: "vp-sint-a", textos: [] }] } },
    { contexto_retirado: [] },
    null,
  ]) {
    assert.equal(contextoRetiradoVia("vp-sint-a", [malo]), null);
  }
});

test("H730 CA3: con varios municipios cargados que nombran la vía, los textos se unen sin repetir y en el orden fijo", async () => {
  // Orden fijo de motivos: T1, T2, T3. Cada municipio trae su subconjunto en ese orden.
  const unidos = contextoRetiradoVia("vp-sint-a", [
    bloque([{ via: "vp-sint-a", textos: [T1, T3] }]),
    bloque([{ via: "vp-sint-a", textos: [T2, T3] }]),
  ]);
  assert.deepEqual(unidos, { encabezado: ENC, textos: [T1, T2, T3] });
  assert.deepEqual(
    contextoRetiradoVia("vp-sint-a", [bloque([{ via: "vp-sint-a", textos: [T1] }]), bloque([{ via: "vp-sint-a", textos: [T1] }])]).textos,
    [T1],
  );
  // Un municipio que no nombra la vía no aporta nada.
  assert.deepEqual(
    contextoRetiradoVia("vp-sint-a", [bloque([{ via: "vp-sint-z", textos: [T3] }]), bloque([{ via: "vp-sint-a", textos: [T2] }])]),
    { encabezado: ENC, textos: [T2] },
  );
  // Por el controlador, con los dos municipios de la vía cargados en la zona.
  const d = await abrir730({
    [A.ine]: bloque([{ via: "vp-sint-a", textos: [T2] }]),
    [D.ine]: bloque([{ via: "vp-sint-a", textos: [T1, T2] }]),
  });
  const textos = d.vista.ficha.via.contextoRetirado.textos;
  assert.ok(textos.includes(T2) && new Set(textos).size === textos.length);
  if (textos.length === 2) assert.deepEqual(textos, [T1, T2]);
});

test("H730 CA3: el visor no guarda copia de los textos y el dato sintético no trae palabras vetadas", async () => {
  const fuente = (await readFile(join(process.env.VISOR_DIR, "config.js"), "utf8")) + (await readFile(join(process.env.VISOR_DIR, "controlador.js"), "utf8"));
  for (const frase of ["atraviesan suelo urbano", "parcelación catalogada", "zona edificada"]) {
    assert.ok(!fuente.includes(frase), `el visor no debe copiar «${frase}»`);
  }
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS);
  const sintetico = JSON.stringify(bloque([{ via: "vp-sint-a", textos: [T1] }])).toLowerCase();
  for (const w of vetadas) assert.ok(!sintetico.includes(w), w);
});

test("H730 CA4: el GPX del visor admite el miembro de la colección sin exportarlo", () => {
  // Es una propiedad de la colección, no de un tramo: no está en la lista de lo que se exporta.
  assert.ok(!JSON.stringify(gpxMod.PROPIEDADES_PERMITIDAS).includes("contexto_retirado"));
});

// --- Historia #751: `contexto_retirado@2` (texto con clave de motivo) y quinto texto de infraestructura ----
const ENC2 = "Encabezado @2 sintético:";
const MV = ["parcelacion_catalogada", "zona_edificada", "suelo_urbano_o_urbanizable", "infraestructura"];
const TX = { parcelacion_catalogada: "Texto P.", zona_edificada: "Texto E.", suelo_urbano_o_urbanizable: "Texto U.", infraestructura: "Texto I." };
const par = (...motivos) => motivos.map((m) => ({ motivo: m, texto: TX[m] }));
const bloque2 = (vias, encabezado = ENC2) => ({ contexto_retirado: { formato: "contexto_retirado@2", encabezado, vias } });

test("H751 CA6: la ficha pinta el encabezado y una viñeta por texto en orden de motivo (@2)", async () => {
  const d = await abrir730({ [A.ine]: bloque2([{ via: "vp-sint-a", textos: par("zona_edificada", "infraestructura") }]) });
  assert.deepEqual(d.vista.ficha.via.contextoRetirado, { encabezado: ENC2, textos: [TX.zona_edificada, TX.infraestructura] });
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).abrirFicha(d.vista.ficha);
  const seccion = hijos(doc.elementos["ficha-cuerpo"]).find((n) => String(n.className).includes("ficha-via__retirado") && n.tagName === "section");
  assert.ok(seccion);
  assert.deepEqual(hijos(seccion).filter((n) => n.tagName === "li").map((n) => n.textContent), [TX.zona_edificada, TX.infraestructura]);
});

test("H751 CA6: al unir municipios @2 salen en el orden fijo de motivos y gana el primero", () => {
  const unido = contextoRetiradoVia("vp-sint-a", [
    bloque2([{ via: "vp-sint-a", textos: par("zona_edificada", "infraestructura") }]),
    bloque2([{ via: "vp-sint-a", textos: [{ motivo: "parcelacion_catalogada", texto: "Otro P." }, ...par("zona_edificada")] }], "Otro encabezado:"),
  ]);
  assert.deepEqual(unido, { encabezado: ENC2, textos: ["Otro P.", TX.zona_edificada, TX.infraestructura] });
});

test("H751 CA6: una forma @2 no válida no aporta nada y no rompe la ficha", () => {
  const malas = [
    [{ motivo: "otro", texto: "x" }],
    [{ motivo: "infraestructura", texto: "" }],
    [{ motivo: "infraestructura", texto: " " }],
    ["texto suelto"],
    [],
    par("infraestructura", "zona_edificada"),
    par("zona_edificada", "zona_edificada"),
  ];
  for (const textos of malas) {
    assert.equal(contextoRetiradoVia("vp-sint-a", [bloque2([{ via: "vp-sint-a", textos }])]), null);
  }
});

test("H751 CA11: @1 y @2 mezclados: los @2 en orden de motivo, los @1 se unen con el algoritmo de #730 sin repetir, encabezado del primer @2", () => {
  const mezcla = [
    bloque([{ via: "vp-sint-a", textos: [T1, TX.zona_edificada] }]), // @1 primero en el índice
    bloque2([{ via: "vp-sint-a", textos: par("zona_edificada", "infraestructura") }]),
  ];
  assert.deepEqual(contextoRetiradoVia("vp-sint-a", mezcla), { encabezado: ENC2, textos: [T1, TX.zona_edificada, TX.infraestructura] });  // el @1 se inserta antes del texto posterior ya puesto (algoritmo de #730)
  // Sin @2 que aporte: encabezado del primer @1. Un @2 inválido no aporta ni encabezado.
  const solo1 = contextoRetiradoVia("vp-sint-a", [
    bloque2([{ via: "vp-sint-a", textos: par("infraestructura", "zona_edificada") }]),
    bloque([{ via: "vp-sint-a", textos: [T1] }]),
  ]);
  assert.deepEqual(solo1, { encabezado: ENC, textos: [T1] });
});

test("H751 CA6: el visor no guarda copia del texto de infraestructura", async () => {
  const fuente = (await readFile(join(process.env.VISOR_DIR, "config.js"), "utf8")) + (await readFile(join(process.env.VISOR_DIR, "controlador.js"), "utf8"));
  assert.ok(!fuente.includes("infraestructuras (una autovía"));
});
}

// --- Historia #759: un tramo que falta en varias fuentes es un solo indicio (nombres «H759 CA<n>:») ---
// Fichero SINTÉTICO con la forma de `indicios_por_tramo@1`: un tramo unido (Catastro e IGN) que
// conserva el id de su origen del Catastro y lleva en `ids_anteriores` el id de tramo y el id de
// indicio del origen del IGN, más un tramo sin unir. El visor no cambia: ya pinta la evidencia de
// cualquier longitud y resuelve `?tramo=` por `ids_anteriores` (ADR 0097 §7).
{
const UNIDO = "7590000000000001";
const ABSORBIDO = "7590000000000002"; // id de tramo del origen del IGN
const INDICIO_ABSORBIDO = "7590000000000003";
const SUELTO = "7590000000000004";
const contraparte = (fuente) => ({
  papel: "contraparte",
  fuente,
  anio: 2025,
  origen: "sintetico",
  url: "https://ejemplo.invalid/c",
  fecha_descarga: "2026-11-25",
  licencia: "CC BY 4.0 sintética",
  atribucion: "Atribución sintética",
});
function ficheroUnido() {
  const unido = propsIndicio({
    indicio: ID_A,
    ids_anteriores: [ID_A, ABSORBIDO, INDICIO_ABSORBIDO],
    tramo: tramoCon("vp-2804303", 0.004, 3.378),
    texto: "Por comprobar: no aparece en la fuente B ni en la fuente C.",
    union: {
      metodo: "union_contraste@1",
      fuentes: ["fuente sintética B", "fuente sintética C"],
      origenes: [
        { tramo: UNIDO, indicio: ID_A, huella_sha256: "d".repeat(64) },
        { tramo: ABSORBIDO, indicio: INDICIO_ABSORBIDO, huella_sha256: "e".repeat(64) },
      ],
    },
  });
  unido.evidencia = [...unido.evidencia, contraparte("fuente sintética C")];
  return conIds(
    coleccion(unido, propsIndicio({ indicio: ID_B, ids_anteriores: [ID_B], tramo: tramoCon("vp-2804304", 0.1, 0.4) })),
    UNIDO,
    SUELTO,
  );
}

test("H759 CA4: un enlace antiguo al tramo absorbido abre la feature unida y reescribe el enlace", async () => {
  for (const viejo of [ABSORBIDO, INDICIO_ABSORBIDO]) {
    const { vista, enlacesEscritos } = await abrirEnlace(ficheroUnido(), viejo);
    assert.equal(vista.ficha.id, UNIDO, viejo);
    assert.deepEqual(ultima(enlacesEscritos), { municipio: A.ine, tramo: UNIDO });
    assert.notEqual(vista.mensaje, CONFIG.textos.tramoNoPublicado);
  }
  const propio = await abrirEnlace(ficheroUnido(), UNIDO);
  assert.equal(propio.vista.ficha.id, UNIDO);
});

test("H759 CA3: la ficha de la feature unida lleva la evidencia de las dos fuentes", async () => {
  const { vista } = await abrirEnlace(ficheroUnido(), UNIDO);
  const ficha = vista.ficha.ficha;
  assert.equal(ficha.texto, "Por comprobar: no aparece en la fuente B ni en la fuente C.");
  const texto = JSON.stringify(ficha);
  for (const fuente of ["fuente sintética A", "fuente sintética B", "fuente sintética C"]) {
    assert.ok(texto.includes(fuente), fuente);
  }
  // El bloque `union` no se pinta en la ficha.
  assert.ok(!texto.includes("union_contraste@1") && !texto.includes(ABSORBIDO));
});

test("H759 CA15: el GPX admite la clave union y no la exporta", () => {
  assert.ok(gpxMod.PROPIEDADES_PERMITIDAS.discrepancias.includes("union"));
  assert.ok(!gpxMod.PROPIEDADES_PERMITIDAS.candidatos.includes("union"));
  const base = {
    type: "Feature",
    id: UNIDO,
    properties: { etiqueta: "Cobertura parcial entre fuentes", texto: "Texto.", aviso: "Esto no es un dictamen.", confianza: "alta", criterio: "c", descripcion_criterio: "d", evidencia: [{ fuente: "idem", url: "https://x.test/?bbox=1" }], tipo: "t" },
    geometry: LINEA_412,
  };
  const union = { metodo: "union_contraste@1", fuentes: ["MARCA759"], origenes: [{ tramo: ABSORBIDO, indicio: INDICIO_ABSORBIDO, huella_sha256: "e".repeat(64) }] };
  const sin = generar412(base, { capaId: "discrepancias" });
  const con = generar412({ ...base, properties: { ...base.properties, union } }, { capaId: "discrepancias" });
  assert.equal(con.xml, sin.xml);
  for (const marca of ["MARCA759", ABSORBIDO, INDICIO_ABSORBIDO, "union_contraste"]) assert.ok(!con.xml.includes(marca), marca);
});

// Historia #930 (ADR 0163): el resto de una unión por casi igualdad es una feature más.
const RESTO = "9300000000000001";
const RESTO_UNION = { metodo: "resto_union@1", origen: { tramo: ABSORBIDO, indicio: INDICIO_ABSORBIDO, huella_sha256: "e".repeat(64) } };

test("H930 CA9: el visor abre el resto de una unión y no pinta su bloque resto_union", async () => {
  const fichero = ficheroUnido();
  const resto = propsIndicio({ indicio: INDICIO_ABSORBIDO, ids_anteriores: [], tramo: tramoCon("vp-2804303", 0.0, 0.004), resto_union: RESTO_UNION });
  const con = conIds(coleccion(...fichero.features.map((f) => f.properties), resto), UNIDO, SUELTO, RESTO);
  const { vista } = await abrirEnlace(con, RESTO);
  assert.equal(vista.ficha.id, RESTO);
  const texto = JSON.stringify(vista.ficha.ficha);
  assert.ok(!texto.includes("resto_union@1") && !texto.includes("e".repeat(64)));
  // Un enlace al tramo absorbido sigue abriendo la feature unida, no el resto.
  const viejo = await abrirEnlace(con, ABSORBIDO);
  assert.equal(viejo.vista.ficha.id, UNIDO);
});

test("H930 CA9: el GPX admite la clave resto_union y no la exporta", () => {
  assert.ok(gpxMod.PROPIEDADES_PERMITIDAS.discrepancias.includes("resto_union"));
  assert.ok(!gpxMod.PROPIEDADES_PERMITIDAS.candidatos.includes("resto_union"));
  const base = {
    type: "Feature",
    id: RESTO,
    properties: { etiqueta: "Cobertura parcial entre fuentes", texto: "Texto.", aviso: "Esto no es un dictamen.", confianza: "alta", criterio: "c", descripcion_criterio: "d", evidencia: [{ fuente: "idem", url: "https://x.test/?bbox=1" }], tipo: "t" },
    geometry: LINEA_412,
  };
  const sin = generar412(base, { capaId: "discrepancias" });
  const con = generar412({ ...base, properties: { ...base.properties, resto_union: RESTO_UNION } }, { capaId: "discrepancias" });
  assert.equal(con.xml, sin.xml);
  for (const marca of [ABSORBIDO, INDICIO_ABSORBIDO, "resto_union"]) assert.ok(!con.xml.includes(marca), marca);
});
}

// --- Historia #411: modo recorrer — la franja oficial no se resalta en zonas urbanizadas -----
const recorteMod = await importar("recorte.js");
const { zonasExcluidas, recortarGeometria, enZonas } = recorteMod;
const EX = RC.exclusion;
const feature411 = (id, categoria, geometry) => ({ type: "Feature", id, properties: { categoria }, geometry });
const poligono411 = (coordinates) => ({ type: "Polygon", coordinates });
const planeamiento411 = (...features) => ({ type: "FeatureCollection", features });
// Suelo urbano que cubre el lado este de la vía A (-3.4002 .. -3.3995) y el hueco hasta la B.
const URBANO_ESTE = feature411("p1", "urbano", poligono411(caja(-3.4002, 40.0995, -3.3995, 40.1015)));
const ZONAS_411 = zonasExcluidas(planeamiento411(URBANO_ESTE), EX.categorias);

function dentroDe(geometria, punto) {
  const polis = geometria.type === "Polygon" ? [geometria.coordinates] : geometria.coordinates;
  return polis.some((anillos) => {
    let dentro = false;
    for (const anillo of anillos) {
      for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i, i += 1) {
        const [xi, yi] = anillo[i];
        const [xj, yj] = anillo[j];
        if (yi > punto[1] !== yj > punto[1] && punto[0] < ((xj - xi) * (punto[1] - yi)) / (yj - yi) + xi) dentro = !dentro;
      }
    }
    return dentro;
  });
}

const SOLO_A = { type: "FeatureCollection", features: [viaA] };

function recorridoConPlaneamiento(planeamiento, { vias = SOLO_A, ...extra } = {}) {
  const d = recorridoDoble(extra);
  const mapa = d.mapa;
  mapa.zonas = [];
  mapa.ponerZonasRecorrer = (z) => mapa.zonas.push(z);
  const r = crearRecorrido({
    geolocalizacion: d.geo,
    vias: () => vias,
    planeamiento,
    municipios: () => MUNICIPIOS_R,
    mapa,
    vista: d.vista,
    config: RC,
  });
  return { ...d, r };
}

test("H411 CA1: un punto más próximo en zona excluida no se devuelve, no se destaca y muestra el texto", () => {
  for (const categoria of EX.categorias) {
    const zona = feature411("p", categoria, poligono411(caja(-3.4002, 40.0995, -3.3995, 40.1015)));
    const d = recorridoConPlaneamiento(() => planeamiento411(zona));
    d.r.alternar();
    d.geo.ok(posicion(-3.4001, LAT0)); // dentro de la franja A y dentro de la zona
    assert.equal(d.mapa.destacadas.at(-1), null, categoria);
    assert.equal(d.ultimoMensaje(), EX.texto, categoria);
  }
  const resultado = evaluarPosicion({ punto: [-3.4001, LAT0], precision: 5 }, [SOLO_A], MUNICIPIOS_R, UMBRALES, ZONAS_411);
  assert.equal(resultado.estado, "excluida");
  assert.equal(resultado.id, undefined);
  // Fuera de la zona, la misma vía sigue como en #408.
  const fuera = evaluarPosicion({ punto: [-3.4008, LAT0], precision: 5 }, [SOLO_A], MUNICIPIOS_R, UMBRALES, ZONAS_411);
  assert.equal(fuera.estado, "dentro");
  assert.equal(fuera.id, "28043:1");
});

test("H411 CA1: si otra vía tiene su punto más próximo fuera de zona se elige esa", () => {
  // A 20 m al este de la A: su punto más próximo (el borde) está en zona; la B empieza a 45 m, fuera.
  const punto = [VIA_A_ESTE + dLon(20), LAT0];
  const sin = evaluarPosicion({ punto, precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES, null);
  assert.equal(sin.id, "28043:1", "sin planeamiento manda la A (#408)");
  const con = evaluarPosicion({ punto, precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES, ZONAS_411);
  assert.equal(con.estado, "cerca");
  assert.equal(con.id, "28043:2");
  const d = recorridoConPlaneamiento(() => planeamiento411(URBANO_ESTE), { vias: COLECCION_VIAS });
  d.r.alternar();
  d.geo.ok(posicion(punto[0], punto[1]));
  assert.equal(d.mapa.destacadas.at(-1), "28043:2");
  assert.notEqual(d.ultimoMensaje(), EX.texto);
});

test("H411 CA1: las partes de la franja en zona excluida no se dibujan (el resalte se recorta)", () => {
  const recorte = recortarGeometria(viaA.geometry, ZONAS_411);
  assert.equal(recorte.type, "MultiPolygon");
  assert.equal(dentroDe(recorte, [-3.4001, LAT0]), false, "la parte en zona no se resalta");
  assert.equal(dentroDe(recorte, [-3.4008, LAT0]), true, "la parte fuera de zona sí");
  assert.equal(dentroDe(recorte, [-3.40005, 40.1008]), false);
  // Una zona que no toca la franja no la cambia; una que la cubre entera la deja vacía.
  const lejos = zonasExcluidas(planeamiento411(feature411("l", "urbano", poligono411(caja(-3.39, 40.2, -3.38, 40.21)))), EX.categorias);
  assert.equal(recortarGeometria(viaA.geometry, lejos), null);
  const todo = zonasExcluidas(planeamiento411(feature411("t", "urbano", poligono411(caja(-3.402, 40.099, -3.399, 40.102)))), EX.categorias);
  assert.deepEqual(recortarGeometria(viaA.geometry, todo), { type: "MultiPolygon", coordinates: [] });
  // Una zona dentro de la franja la agujerea.
  const dentro = zonasExcluidas(planeamiento411(feature411("d", "urbano", poligono411(caja(-3.4006, 40.1003, -3.4004, 40.1007)))), EX.categorias);
  const agujereada = recortarGeometria(viaA.geometry, dentro);
  assert.equal(dentroDe(agujereada, [-3.4005, 40.1005]), false);
  assert.equal(dentroDe(agujereada, [-3.4008, 40.1005]), true);
  // MultiPolygon con hueco (la C): se recorta cada parte y se respeta su hueco.
  const sobreC = zonasExcluidas(planeamiento411(feature411("c", "urbano", poligono411(caja(-3.3899, 40.0995, -3.3894, 40.1015)))), EX.categorias);
  const recortadaC = recortarGeometria(viaC.geometry, sobreC);
  assert.equal(dentroDe(recortadaC, [-3.3896, 40.1005]), false, "en el hueco, que además está en zona");
  assert.equal(dentroDe(recortadaC, [-3.3898, 40.1001]), false, "en zona");
  assert.equal(dentroDe(recortadaC, [-3.3892, 40.1001]), true, "fuera de zona y de hueco");
  assert.equal(dentroDe(recortadaC, [-3.3895, 40.1001]), false, "en zona");
  assert.equal(dentroDe(recortadaC, [-3.3875, 40.1005]), true, "la otra parte, intacta");
});

test("H411 CA1: el mapa dibuja la franja recortada solo en modo recorrer y restaura la original", () => {
  const { mapa, porId } = mapaConVias();
  const sub = porId("28043:1");
  mapa.ponerZonasRecorrer(ZONAS_411, recortarGeometria); // sin modo activo no dibuja nada distinto
  assert.deepEqual(sub.latlngs, []);
  mapa.ponerEstiloRecorrer("vias_pecuarias");
  const recortada = sub.latlngs.at(-1);
  assert.notDeepEqual(recortada, [caja(-3.401, 40.1, VIA_A_ESTE, 40.101)[0].map(([x, y]) => [y, x])]);
  const pares = [];
  const recoger = (x) => (typeof x[0] === "number" ? pares.push(x) : x.forEach(recoger));
  recoger(recortada);
  const lonMax = Math.max(...pares.map(([, lon]) => lon));
  assert.ok(lonMax <= -3.4002 + 1e-9, "nada se dibuja dentro de la zona");
  assert.equal(porId("28043:3").latlngs.length, 0, "una vía que no toca la zona no se redibuja");
  mapa.ponerEstiloRecorrer(null);
  assert.deepEqual(sub.latlngs.at(-1), [caja(-3.401, 40.1, VIA_A_ESTE, 40.101)[0].map(([x, y]) => [y, x])]);
  assert.equal(sub.feature.geometry, viaA.geometry, "la geometría de los datos no se toca");
});

test("H411 CA2: en no_urbanizable o fuera de todo polígono se comporta como #408 y #409", () => {
  const noUrb = feature411("n", "no_urbanizable", poligono411(caja(-3.4002, 40.0995, -3.3995, 40.1015)));
  const zonas = zonasExcluidas(planeamiento411(noUrb), EX.categorias);
  assert.deepEqual(zonas, []);
  for (const punto of [[-3.4001, LAT0], [VIA_A_ESTE + dLon(20), LAT0], [VIA_A_ESTE + dLon(900), LAT0], [-3.4008, LAT0]]) {
    const base = evaluarPosicion({ punto, precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES);
    assert.deepEqual(evaluarPosicion({ punto, precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES, zonas), base);
    assert.deepEqual(evaluarPosicion({ punto: [punto[0], punto[1]], precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES, ZONAS_411.slice(0, 0)), base);
  }
  // Fuera de todo polígono con la capa cargada (el urbano está lejos).
  const lejos = zonasExcluidas(planeamiento411(feature411("l", "urbano", poligono411(caja(-3.3, 40.15, -3.29, 40.16)))), EX.categorias);
  const punto = [-3.4008, LAT0];
  assert.deepEqual(
    evaluarPosicion({ punto, precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES, lejos),
    evaluarPosicion({ punto, precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES),
  );
  const d = recorridoConPlaneamiento(() => planeamiento411(noUrb));
  d.r.alternar();
  d.geo.ok(posicion(-3.4001, LAT0));
  assert.equal(d.mapa.destacadas.at(-1), "28043:1");
  assert.notEqual(d.ultimoMensaje(), EX.texto);
});

test("H411 CA3: un hueco o un MultiPolygon de planeamiento: un punto en el hueco no cuenta como dentro", () => {
  const conHueco = feature411(
    "h",
    "urbano",
    poligono411([caja(-3.4002, 40.0995, -3.3995, 40.1015)[0], caja(-3.4006, 40.1003, -3.4004, 40.1007)[0]].map((a, i) => (i === 0 ? caja(-3.4015, 40.0995, -3.3995, 40.1015)[0] : a))),
  );
  const multi = feature411("m", "parcelacion_catalogada", { type: "MultiPolygon", coordinates: [caja(-3.39, 40.2, -3.389, 40.201), conHueco.geometry.coordinates] });
  const zonas = zonasExcluidas(planeamiento411(multi), EX.categorias);
  assert.equal(zonas.length, 2);
  assert.equal(enZonas([-3.4010, LAT0], zonas), true, "en el polígono");
  assert.equal(enZonas([-3.4005, LAT0], zonas), false, "en el hueco");
  assert.equal(enZonas([-3.3895, 40.2005], zonas), true, "en la otra parte");
  const dentroHueco = evaluarPosicion({ punto: [-3.4005, LAT0], precision: 5 }, [COLECCION_VIAS], MUNICIPIOS_R, UMBRALES, zonas);
  assert.equal(dentroHueco.estado, "dentro");
  assert.equal(dentroHueco.id, "28043:1");
});

test("H411 CA4: sin planeamiento (sin cargar, sin fichero o geometría rota) no se excluye nada ni falla", () => {
  const rota = planeamiento411(
    feature411("r1", "urbano", { type: "Polygon", coordinates: [[["a", "b"], [1, 2], [3, 4]]] }),
    feature411("r2", "urbano", null),
    feature411("r3", "urbano", { type: "Point", coordinates: [-3.4, 40.1] }),
    { type: "Feature", id: "r4", properties: null, geometry: poligono411([[[-3.4, 40.1]]]) },
  );
  const casos = [() => null, () => undefined, () => ({}), () => ({ features: "no" }), () => planeamiento411(), () => rota, () => { throw new Error("x"); }];
  for (const caso of casos) {
    const d = recorridoConPlaneamiento(caso, { vias: COLECCION_VIAS });
    d.r.alternar();
    d.geo.ok(posicion(-3.4001, LAT0));
    assert.equal(d.mapa.destacadas.at(-1), "28043:1");
    assert.notEqual(d.ultimoMensaje(), EX.texto);
    assert.ok(d.mapa.zonas.every((z) => z === null), "no se recorta ningún dibujo");
  }
  assert.equal(zonasExcluidas(null, EX.categorias), null);
  const sin = recorridoDoble(); // sin dependencia `planeamiento` (como #408)
  sin.r.alternar();
  sin.geo.ok(posicion(-3.4001, LAT0));
  assert.equal(sin.mapa.destacadas.at(-1), "28043:1");
});

test("H411 CA5: el texto es el aprobado, con su visto bueno, sin palabras vetadas y no insiste en aria-live", () => {
  assert.equal(
    EX.texto,
    "En este tramo la cartografía oficial pasa por una zona urbanizada. No lo proponemos para recorrer; puede pasar por calles o por terrenos con acceso privado.",
  );
  assert.match(EX.validacion.fecha, /^\d{4}-\d{2}-\d{2}$/);
  assert.match(EX.validacion.comentario, /#\d+|issuecomment-\d+/);
  assert.deepEqual([...EX.categorias], ["urbano", "urbanizable", "parcelacion_catalogada"]);
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  assert.ok(vetadas.length > 0);
  const norm = (t) => t.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
  for (const palabra of [...vetadas, "denuncia", "finca", "propietari", "corte", "cortad"]) {
    assert.ok(!norm(EX.texto).includes(norm(palabra)), `palabra vetada: ${palabra}`);
  }
  assert.equal(mensajeRecorrer({ estado: "excluida", precision: 5 }, { ...TEXTOS_R, excluida: EX.texto }), EX.texto);
  // Se muestra en el mismo párrafo del panel y no se vuelve a escribir mientras siga igual.
  assert.match(HTML_VISOR, /id="recorrer-mensaje"[^>]*aria-live="polite"/);
  const d = recorridoConPlaneamiento(() => planeamiento411(URBANO_ESTE));
  d.r.alternar();
  const antes = d.vista.mensajes.length;
  d.geo.ok(posicion(-3.4001, LAT0));
  d.geo.ok(posicion(-3.40012, LAT0));
  d.geo.ok(posicion(-3.40014, LAT0));
  assert.equal(d.vista.mensajes.length, antes + 1, "el texto se anuncia una sola vez");
  d.geo.ok(posicion(-3.4008, LAT0));
  d.geo.ok(posicion(-3.4001, LAT0));
  assert.equal(d.vista.mensajes.at(-1), EX.texto, "vuelve a anunciarse al volver a entrar");
});

test("H411 CA6: «Dejar de recorrer» o un error de permiso no dejan resalte ni texto de exclusión", () => {
  const d = recorridoConPlaneamiento(() => planeamiento411(URBANO_ESTE));
  d.r.alternar();
  d.geo.ok(posicion(-3.4001, LAT0));
  assert.equal(d.ultimoMensaje(), EX.texto);
  d.r.alternar();
  assert.equal(d.ultimoMensaje(), "");
  assert.equal(d.mapa.estilo.at(-1), null);
  const e = recorridoConPlaneamiento(() => planeamiento411(URBANO_ESTE));
  e.r.alternar();
  e.geo.ok(posicion(-3.4001, LAT0));
  e.geo.error({ code: 1 });
  assert.equal(e.mapa.estilo.at(-1), null);
  assert.equal(e.ultimoMensaje(), RC.textos.permiso);
  // El mapa devuelve la geometría original y no queda recorte.
  const { mapa, porId } = mapaConVias();
  mapa.ponerEstiloRecorrer("vias_pecuarias");
  mapa.ponerZonasRecorrer(ZONAS_411, recortarGeometria);
  mapa.ponerEstiloRecorrer(null);
  assert.deepEqual(porId("28043:1").latlngs.at(-1), [caja(-3.401, 40.1, VIA_A_ESTE, 40.101)[0].map(([x, y]) => [y, x])]);
  mapa.ponerEstiloRecorrer("vias_pecuarias"); // un modo nuevo no hereda las zonas anteriores
  assert.deepEqual(porId("28043:1").latlngs.at(-1), [caja(-3.401, 40.1, VIA_A_ESTE, 40.101)[0].map(([x, y]) => [y, x])]);
  // La capa de planeamiento no se enciende ni se apaga: solo se lee lo ya cargado.
  const app = readFileSync(join(SITE_DIR, "app.js"), "utf8");
  const bloque = app.slice(app.indexOf("const recorrido = crearRecorrido"), app.indexOf("const avisoRecorrer"));
  assert.match(bloque, /planeamiento: \(\) =>/);
  assert.doesNotMatch(bloque, /cambiarCapa|mostrarCapa|visible/);
});

test("H411 CA7: la exclusión no usa red, almacenamiento, cookies ni enlace y no relaja la CSP", () => {
  const llamadas = [];
  const espia = (n) => (...args) => llamadas.push([n, args]);
  const guardados = {};
  const poner = (nombre, valor) => {
    guardados[nombre] = Object.getOwnPropertyDescriptor(globalThis, nombre);
    Object.defineProperty(globalThis, nombre, { value: valor, configurable: true, writable: true });
  };
  const { mapa } = mapaConVias();
  const d = recorridoDoble();
  poner("fetch", espia("fetch"));
  poner("XMLHttpRequest", function XHR() {
    llamadas.push(["XMLHttpRequest"]);
  });
  poner("localStorage", new Proxy({}, { get: (_, p) => espia(`localStorage.${String(p)}`), set: () => (llamadas.push(["ls.set"]), true) }));
  poner("history", { pushState: espia("pushState"), replaceState: espia("replaceState") });
  try {
    const r = crearRecorrido({ geolocalizacion: d.geo, vias: () => COLECCION_409, planeamiento: () => planeamiento411(URBANO_ESTE), municipios: () => MUNICIPIOS_R, mapa, vista: d.vista, config: RC });
    r.alternar();
    d.geo.ok(posicion(-3.4001, LAT0));
    r.alternar();
  } finally {
    for (const [n, desc] of Object.entries(guardados)) {
      if (desc) Object.defineProperty(globalThis, n, desc);
      else delete globalThis[n];
    }
  }
  assert.deepEqual(llamadas, []);
  for (const modulo of ["recorte.js", "recorrer.js"]) {
    const codigo = readFileSync(join(SITE_DIR, modulo), "utf8");
    assert.ok(!/fetch\(|localStorage|cookie|history\.|document\./.test(codigo.replace(/\/\/.*$/gm, "")), modulo);
  }
  assert.doesNotMatch(HTML_VISOR, /unsafe-inline|unsafe-eval/);
});

test("H411 CA8: con el modo inactivo los estilos y las geometrías de la capa normal no cambian", () => {
  const { mapa, lineas } = mapaConVias();
  const estilos = lineas.map((s) => [s.estilos.length, s.latlngs.length]);
  mapa.ponerZonasRecorrer(ZONAS_411, recortarGeometria);
  mapa.ponerZonasRecorrer(null);
  assert.deepEqual(lineas.map((s) => [s.estilos.length, s.latlngs.length]), estilos);
  const zonasPlaneamiento = feature411("p", "urbano", poligono411(caja(-3.4002, 40.0995, -3.3995, 40.1015)));
  const colPlan = planeamiento411(zonasPlaneamiento);
  const copia = JSON.stringify(colPlan);
  zonasExcluidas(colPlan, EX.categorias);
  recortarGeometria(viaA.geometry, ZONAS_411);
  assert.equal(JSON.stringify(colPlan), copia, "el dato de planeamiento no se modifica");
  assert.equal(JSON.stringify(viaA.geometry), JSON.stringify({ type: "Polygon", coordinates: caja(-3.401, 40.1, VIA_A_ESTE, 40.101) }));
});

test("H411 CA1: varias zonas solapadas o adyacentes recortan como su unión (sin resalte en suelo urbanizado)", () => {
  const franja = { type: "Polygon", coordinates: caja(-3.4010, 40.1000, -3.3990, 40.1010) };
  const par = (c1, c2, cat2 = "urbanizable") =>
    zonasExcluidas(planeamiento411(feature411("a", "urbano", poligono411(c1)), feature411("b", cat2, poligono411(c2))), EX.categorias);
  const escenarios = {
    solapadas: par(caja(-3.4006, 40.0995, -3.4000, 40.1004), caja(-3.4003, 40.1002, -3.3996, 40.1015)),
    adyacentes: par(caja(-3.4006, 40.0995, -3.4000, 40.1015), caja(-3.4000, 40.0995, -3.3994, 40.1015)),
    contenida: par(caja(-3.4006, 40.0995, -3.3996, 40.1015), caja(-3.4004, 40.0998, -3.3999, 40.1012), "parcelacion_catalogada"),
    bordeParcial: par(caja(-3.4006, 40.0995, -3.4000, 40.1004), caja(-3.4000, 40.1000, -3.3995, 40.1008)),
  };
  for (const [nombre, zonas] of Object.entries(escenarios)) {
    const recorte = recortarGeometria(franja, zonas);
    let comprobados = 0;
    for (let i = 0; i < 80; i += 1) {
      for (let j = 0; j < 40; j += 1) {
        const p = [-3.4010 + ((i + 0.37) / 80) * 0.002, 40.1 + ((j + 0.61) / 40) * 0.001];
        assert.equal(dentroDe(recorte, p), !enZonas(p, zonas), `${nombre}: ${p}`);
        comprobados += 1;
      }
    }
    assert.equal(comprobados, 3200);
  }
});

// --- Historia #238: estado del inventario de caminos por municipio --------------------------

const INV_CABECERA = { titulo: "Título", aviso: "Aviso común", rotulo_enlace: "Ver" };
const invDoc = (municipios, extra = {}) => ({ formato: "inventario_caminos@1", ...INV_CABECERA, municipios, ...extra });
const invEntrada = (ine, estado = "sin_localizar", extra = {}) => ({
  ine, nombre: "x", estado, fecha: "2026-11-25", texto: `Texto de ${ine} (${estado})`, ...extra,
});
const conInventario = (doc, pedidas = []) => async (ruta) => {
  pedidas.push(ruta);
  if (ruta === CONFIG.inventario.ruta) {
    if (doc instanceof Error) throw doc;
    return doc;
  }
  return cargarJsonFixture(ruta);
};
// La sección se carga sin bloquear la elección (#238): se deja correr la carga antes de mirar.
const soltar238 = () => new Promise((r) => setImmediate(r));
async function iniciado238(cargarJson, config = CONFIG_HEREDADA) {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  vista.inventarios = [];
  vista.ponerInventario = (entrada, cabecera) => {
    vista.inventario = entrada ? { entrada, cabecera } : null;
    vista.inventarios.push(vista.inventario);
  };
  const ctl = crearControlador({ mapa, cargarJson, vista, config });
  await ctl.iniciar();
  return { mapa, vista, ctl };
}
const pintar238 = (entrada, cabecera) => {
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerInventario(entrada, cabecera);
  return doc.elementos["ambito-inventario"];
};

test("H238 CA6: al elegir un municipio con entrada se muestra título, texto y, si es publicado, el enlace; en España o sin entrada no", async () => {
  const doc = invDoc([invEntrada(A.ine, "publicado", { enlace: "https://ejemplo.es/inventario.pdf" }), invEntrada(B.ine)]);
  const { vista, ctl } = await iniciado238(conInventario(doc));
  assert.equal(vista.inventario ?? null, null, "en la vista de España no hay sección");
  await ctl.elegirMunicipio(A.ine);
  await soltar238();
  assert.equal(vista.inventario.entrada.texto, `Texto de ${A.ine} (publicado)`);
  assert.equal(vista.inventario.entrada.enlace, "https://ejemplo.es/inventario.pdf");
  assert.deepEqual(vista.inventario.cabecera, { titulo: "Título", aviso: "Aviso común", rotuloEnlace: "Ver" });
  const nodo = pintar238(vista.inventario.entrada, vista.inventario.cabecera);
  assert.equal(nodo.getAttribute("hidden"), null);
  assert.match(nodo.textContent, /^Título/);
  assert.ok(nodo.textContent.includes(`Texto de ${A.ine} (publicado)`));
  assert.ok(nodo.textContent.includes("Aviso común"));
  assert.equal(enlaces223(nodo).length, 1);
  await ctl.elegirMunicipio(B.ine);
  await soltar238();
  assert.equal(vista.inventario, null, "#1129: lo no localizado ya no se muestra en el visor");
  await ctl.elegirMunicipio(C.ine);
  await soltar238();
  assert.equal(vista.inventario, null, "municipio sin entrada: sin sección");
  await ctl.elegirMunicipio(A.ine);
  await soltar238();
  ctl.verEspana();
  assert.equal(vista.inventario, null, "vuelta a España: sin sección");
  assert.equal(pintar238(null).getAttribute("hidden"), "");
});

test("H249 CA6: la ficha del inventario enlaza el modelo de solicitud solo si está publicado", async () => {
  const doc = invDoc([invEntrada(B.ine)]);
  const solicitud = { ruta: "modelo-solicitud-inventario.html", rotulo: "Modelo de solicitud" };
  // Apagado (por defecto): el controlador no pasa nada y la ficha no lleva enlace.
  const apagado = await iniciado238(conInventario(doc));
  await apagado.ctl.elegirMunicipio(B.ine);
  await soltar238();
  assert.equal(CONFIG.solicitudInventario.publicado, false);
  assert.equal(apagado.vista.inventarios.at(-1), null, "#1129: sin inventario publicado ni modelo, sin sección");
  // Encendido: un solo enlace relativo, sin target externo.
  const encendido = CONFIG_HEREDADA && { ...CONFIG_HEREDADA, solicitudInventario: { publicado: true, ...solicitud } };
  const recibidas = [];
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  vista.ponerInventario = (entrada, cabecera, sol) => recibidas.push(sol ?? null);
  const ctl = crearControlador({ mapa, cargarJson: conInventario(doc), vista, config: encendido });
  await ctl.iniciar();
  await ctl.elegirMunicipio(B.ine);
  await soltar238();
  assert.deepEqual(recibidas.at(-1), { publicado: true, ...solicitud });
  const nodo = (() => {
    const d = documentoFalso();
    crearVista(d, CONFIG.textos).ponerInventario(invEntrada(B.ine), { titulo: "T", aviso: "A", rotuloEnlace: "Ver" }, solicitud);
    return d.elementos["ambito-inventario"];
  })();
  const enlaces = enlaces223(nodo);
  assert.equal(enlaces.length, 1);
  assert.equal(enlaces[0].getAttribute("href"), "modelo-solicitud-inventario.html");
  assert.equal(enlaces[0].getAttribute("target"), null);
});

test("H238 CA6: sin fichero, apagado o con un fichero que no valida, el visor funciona igual y no pide nada que dé 404", async () => {
  for (const doc of [new Error("HTTP 404 en datos/inventario.json"), new SyntaxError("JSON"), { formato: "otro" }, invDoc("no"), null]) {
    const { vista, mapa, ctl } = await iniciado238(conInventario(doc));
    await ctl.elegirMunicipio(A.ine);
    await soltar238();
    assert.equal(vista.inventario, null);
    assert.equal(vista.mensajes.length, 0, "ningún error a la persona");
    assert.ok(mapa.r.anadidas.length > 0, "las capas se dibujan igual");
  }
  const apagado = Object.freeze({ ...CONFIG, inventario: Object.freeze({ ...CONFIG.inventario, publicado: false }) });
  const pedidas = [];
  const { vista, ctl } = await iniciado238(conInventario(invDoc([invEntrada(A.ine)]), pedidas), apagado);
  await ctl.elegirMunicipio(A.ine);
  await soltar238();
  assert.equal(vista.inventario, null);
  assert.ok(!pedidas.includes(CONFIG.inventario.ruta), "apagado: no se pide el fichero");
});

test("H238 CA6: el fichero se pide una sola vez, la primera vez que se elige un municipio", async () => {
  const pedidas = [];
  const { ctl } = await iniciado238(conInventario(invDoc([invEntrada(A.ine)]), pedidas));
  assert.ok(!pedidas.includes(CONFIG.inventario.ruta), "no al arrancar");
  await ctl.elegirMunicipio(A.ine);
  await soltar238();
  await ctl.elegirMunicipio(B.ine);
  await soltar238();
  assert.equal(pedidas.filter((r) => r === CONFIG.inventario.ruta).length, 1);
});

test("H238 CA10: el texto se pinta con textContent y el enlace solo con publicado y https, con rel noopener noreferrer", () => {
  const cabecera = { titulo: "T", aviso: "A", rotuloEnlace: "Ver" };
  const html = "<img src=x onerror=alert(1)>";
  const nodo = pintar238({ estado: "sin_localizar", texto: html, enlace: null }, cabecera);
  assert.ok(nodo.textContent.includes(html), "texto literal, sin interpretar");
  const conEnlace = pintar238({ estado: "publicado", texto: "t", enlace: "https://ejemplo.es/i" }, cabecera);
  const [a] = enlaces223(conEnlace);
  assert.equal(a.getAttribute("href"), "https://ejemplo.es/i");
  assert.equal(a.getAttribute("rel"), "noopener noreferrer");
  assert.equal(a.textContent, "Ver");
  for (const entrada of [
    { estado: "publicado", texto: "t", enlace: "http://ejemplo.es/i" },
    { estado: "publicado", texto: "t", enlace: "javascript:alert(1)" },
    { estado: "solicitado", texto: "t", enlace: "https://ejemplo.es/i" },
  ]) {
    assert.equal(enlaces223(pintar238(entrada, cabecera)).length, 0, JSON.stringify(entrada));
  }
  // El validador descarta el documento entero si un enlace no es seguro o sobra.
  for (const malo of [
    invEntrada(A.ine, "publicado", { enlace: "http://ejemplo.es" }),
    invEntrada(A.ine, "publicado"),
    invEntrada(A.ine, "solicitado", { enlace: "https://ejemplo.es" }),
    invEntrada(A.ine, "otro"),
    invEntrada("123"),
    invEntrada(A.ine, "sin_localizar", { texto: "" }),
  ]) {
    assert.equal(validarInventario(invDoc([malo]), CONFIG), null, JSON.stringify(malo));
  }
  assert.equal(validarInventario(invDoc([invEntrada(A.ine), invEntrada(A.ine)]), CONFIG), null, "ine repetido");
  const bueno = validarInventario(invDoc([invEntrada(A.ine, "publicado", { enlace: "https://ejemplo.es" })]), CONFIG);
  assert.equal(bueno.entradas.get(A.ine).enlace, "https://ejemplo.es");
});

test("H238 CA6: el fichero publicado en site/datos valida con el visor", { skip: !DATOS }, async () => {
  const ruta = join(DATOS, "inventario.json");
  if (!existsSync(ruta)) {
    assert.equal(CONFIG.inventario.publicado, false, "encendido sin fichero publicado");
    return;
  }
  const valido = validarInventario(JSON.parse(readFileSync(ruta, "utf8")), CONFIG);
  assert.ok(valido, "el fichero publicado valida");
  for (const [ine, e] of valido.entradas) {
    const nodo = pintar238(e, valido.cabecera);
    assert.ok(nodo.textContent.includes(e.texto), ine);
  }
});

test("H238 CA6: si inventario.json no responde nunca, elegir un municipio termina igual", async () => {
  const nunca = async (ruta) => (ruta === CONFIG.inventario.ruta ? new Promise(() => {}) : cargarJsonFixture(ruta));
  const { vista, mapa, ctl } = await iniciado238(nunca);
  const resultado = await Promise.race([
    ctl.elegirMunicipio(A.ine).then(() => "terminada"),
    new Promise((r) => setTimeout(() => r("colgada"), 1000)),
  ]);
  assert.equal(resultado, "terminada");
  assert.equal(ctl.estado.actual, A.ine);
  assert.ok(mapa.r.anadidas.length > 0, "las capas se dibujan igual");
  assert.equal(vista.inventario, null);
});

test("H238 CA6: una respuesta tardía del inventario no pinta un municipio que ya no está elegido", async () => {
  let soltar;
  const retenido = new Promise((r) => { soltar = r; });
  const tarde = async (ruta) => (ruta === CONFIG.inventario.ruta ? retenido : cargarJsonFixture(ruta));
  const { vista, ctl } = await iniciado238(tarde);
  await ctl.elegirMunicipio(A.ine);
  ctl.verEspana();
  soltar(invDoc([invEntrada(A.ine)]));
  await soltar238();
  assert.equal(vista.inventario, null);
});

// --- Historia #825: capa informativa de trazados de prioridad baja (nombres «H825 CA<n>:») ----
// Ficheros SINTÉTICOS con la forma de `indicios_por_tramo@1` y la clave `informativo` (ADR 0145).
// Todo el bloque va entre llaves: sus ayudantes no pisan los de otras historias (lección de #460).
{
const { createHash } = await import("node:crypto");
const INF = CONFIG.capas.find((c) => c.id === "discrepancias_informativas");
const TI = CONFIG.textos.informativos;
const REVISADO = { estado: "revisado", texto: CONFIG.textos.revisionIndicios.revisado };
const INE825 = INDICE.municipios[0].ine;
const V1 = "b000000000000001";
const V2 = "b000000000000002";
const V3 = "b000000000000003";
const V4 = "b000000000000004";
const ANTIGUO = "b0000000000000aa";
const tramo825 = (ini, fin) => ({
  estado: "con_eje",
  via: "vp-sint-825",
  km_inicio: ini,
  km_fin: fin,
  longitud_m: Math.round((fin - ini) * 1000),
  muy_corto: false,
  rotulo: `km ${String(ini).replace(".", ",")}–${String(fin).replace(".", ",")} · Tramo sintético`,
  aviso: "Los km son orientativos (sintético).",
});
// V1 y V2 son tramos del mismo indicio: V1 en la capa de indicios, V2 informativo (con un id
// antiguo). V3 lleva un `informativo` con un texto no aprobado: se queda en la capa de indicios.
// V4 es de otro indicio, informativo con dos textos.
function fichero825({ raro = { textos: ["Texto que no es copia aprobada."] } } = {}) {
  return conIds(
    coleccion(
      propsIndicio({ indicio: ID_A, ids_anteriores: [ID_A], tramo: tramo825(0.1, 1.2) }),
      propsIndicio({
        indicio: ID_A,
        ids_anteriores: [ANTIGUO],
        tramo: tramo825(1.2, 2.5),
        revision: REVISADO,
        informativo: { textos: [TI.desplazado_transitable] },
      }),
      propsIndicio({ indicio: ID_B, tramo: tramo825(3, 4), revision: REVISADO, informativo: raro }),
      propsIndicio({
        indicio: "fedcba9876543210",
        tramo: tramo825(5, 6),
        revision: REVISADO,
        informativo: { textos: [TI.acceso_dificil_sin_ocupacion, TI.desdibujado_sin_ocupacion] },
      }),
    ),
    V1, V2, V3, V4,
  );
}

async function registrando825(fn) {
  const original = console.error;
  const registrados = [];
  console.error = (...args) => registrados.push(args.join(" "));
  try {
    return [await fn(), registrados];
  } finally {
    console.error = original;
  }
}

async function abrir825(col = fichero825(), tramo = null) {
  const { cargar, llamadas } = cargadorIndicios(col);
  const enlaces = [];
  const mapa = crearMapaDoble();
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA, alCambiarEnlace: (e) => enlaces.push(e) });
  vista.conectar({ alElegirTramo: (id) => ctl.elegirTramo(id) });
  await ctl.iniciar({ municipio: INE825, tramo });
  const capa = (id) => mapa.r.anadidas.filter((a) => a.id === id).at(-1);
  return {
    ctl, mapa, doc, vista, enlaces, llamadas, capa,
    ids: (id) => capa(id).geojson.features.map((f) => String(f.id).split(":")[1]),
    get ficha() { return doc.elementos["ficha-cuerpo"]; },
    get filas() { return hijos(doc.elementos["ficha-cuerpo"]).filter((n) => String(n.className).split(" ").includes("pc-tramos__fila")); },
  };
}
const parrafosInformativos = (ficha) =>
  hijos(ficha).filter((n) => String(n.className).split(" ").includes("ficha-informativo")).map((n) => n.textContent);

test("H825 CA3: la capa informativa existe con su nota, desmarcada, por zona y alimentada por el fichero de indicios", () => {
  assert.ok(INF, "existe la capa");
  assert.equal(INF.titulo, "Trazados informativos (prioridad baja)");
  assert.equal(
    INF.nota,
    "Tramos revisados por una persona que difieren del trazado oficial pero no impiden el paso. Son informativos: no indican ninguna irregularidad. Pueden interesar al ayuntamiento para aclarar el trazado.",
  );
  assert.equal(INF.visibleInicial, false);
  assert.equal(INF.datosDe, "discrepancias");
  assert.equal(INF.ambito, "zona");
  assert.equal(INF.tipo, "indicio");
  assert.equal(INF.nombre, undefined, "sin nombre: la ficha usa el título");
  assert.deepEqual({ ...INF.estilo }, { clave: "indicioInformativo" });
  assert.ok(INF.orden < CONFIG.capas.find((c) => c.id === "discrepancias").orden, "debajo de los indicios");
});

test("H825 CA3: los tramos informativos válidos se pintan solo en su capa, con una sola petición, y cada recuento cuenta los suyos", async () => {
  const [d, errores] = await registrando825(() => abrir825());
  assert.equal(d.llamadas.filter((r) => r.includes("discrepancias")).length, 1, "una sola petición del fichero de indicios");
  assert.deepEqual(d.ids("discrepancias"), [V1, V3]);
  assert.deepEqual(d.ids("discrepancias_informativas"), [V2, V4]);
  assert.equal(d.capa("discrepancias_informativas").opciones.clave, "indicioInformativo");
  assert.equal(d.doc.elementos["recuento-discrepancias"].textContent, "2");
  assert.equal(d.doc.elementos["recuento-discrepancias_informativas"].textContent, "2");
  assert.equal(d.ctl.estado.capas.discrepancias_informativas.visible, false, "nace apagada");
  assert.equal(errores.length, 1, "un console.error por feature de forma desconocida");
  assert.ok(!errores[0].includes("Texto que no es copia"), "sin el texto");
});

test("H825 CA3: un informativo de forma desconocida deja el tramo en la capa de indicios, sin marca", async () => {
  const malos = [
    { textos: [] },
    { textos: "x" },
    { textos: [TI.desplazado_transitable, TI.desplazado_transitable] },
    { textos: [TI.desdibujado_sin_ocupacion, TI.desplazado_transitable] },
    { textos: [TI.desplazado_transitable], calificativo: "desplazado_transitable" },
    [TI.desplazado_transitable],
    "desplazado_transitable",
    { textos: ["Informativo: algo no aprobado."] },
  ];
  for (const raro of malos) {
    const [d, errores] = await registrando825(() => abrir825(fichero825({ raro })));
    assert.deepEqual(d.ids("discrepancias"), [V1, V3], JSON.stringify(raro));
    assert.equal(controladorMod.informativoIndicio({ informativo: raro }, CONFIG), null);
    assert.equal(errores.length >= 1, true);
  }
  assert.equal(controladorMod.informativoIndicio({}, CONFIG), null);
  assert.deepEqual(controladorMod.informativoIndicio({ informativo: { textos: [TI.desplazado_transitable] } }, CONFIG), { textos: [TI.desplazado_transitable] });
});

test("H825 CA3: sin tramos informativos la capa queda vacía y la de indicios como antes", async () => {
  const col = fichero825();
  const sin = { ...col, features: [col.features[0]] };
  const d = await abrir825(sin);
  assert.deepEqual(d.ids("discrepancias"), [V1]);
  assert.equal(d.capa("discrepancias_informativas"), undefined, "no se dibuja");
  assert.equal(d.doc.elementos["estado-discrepancias_informativas"].textContent, CONFIG.textos.sinIndicios);
});

test("H825 CA4: la ficha de un tramo informativo muestra el título de la capa, sus textos, «Revisado por una persona.» y el aviso", async () => {
  const d = await abrir825(fichero825(), V4);
  assert.equal(d.doc.elementos["ficha-tipo"].textContent, INF.titulo);
  assert.deepEqual(parrafosInformativos(d.ficha), [TI.acceso_dificil_sin_ocupacion, TI.desdibujado_sin_ocupacion]);
  const texto = d.ficha.textContent;
  assert.ok(texto.includes(CONFIG.textos.revisionIndicios.revisado));
  assert.ok(texto.includes(CONFIG.textos.avisoIndicio));
  assert.ok(texto.indexOf(CONFIG.textos.revisionIndicios.revisado) < texto.indexOf(TI.acceso_dificil_sin_ocupacion), "los sellos van antes (#1128)");
  // El enlace encendió la capa informativa, que estaba apagada.
  assert.equal(d.ctl.estado.capas.discrepancias_informativas.visible, true);
  assert.deepEqual(ultima(d.mapa.r.selecciones), ["discrepancias_informativas", `${INE825}:${V4}`]);
  // Un tramo de la capa de indicios no lleva párrafos informativos.
  const otro = await abrir825(fichero825(), V3);
  assert.deepEqual(parrafosInformativos(otro.ficha), []);
});

test("H825 CA4: los hermanos cruzan las dos capas y elegir uno de la otra capa la enciende", async () => {
  const d = await abrir825(fichero825(), V1);
  assert.equal(d.ctl.estado.seleccion.capaId, "discrepancias");
  assert.equal(d.filas.length, 2, "V1 y V2, cada uno en su capa");
  d.filas[1].disparar("click");
  assert.equal(d.ctl.estado.seleccion.capaId, "discrepancias_informativas");
  assert.equal(d.ctl.estado.seleccion.id, `${INE825}:${V2}`);
  assert.equal(d.ctl.estado.capas.discrepancias_informativas.visible, true);
  assert.deepEqual(ultima(d.enlaces), { municipio: INE825, tramo: V2 });
  assert.equal(d.filas.length, 2);
  // Y de vuelta: la capa de indicios se enciende si se había apagado.
  d.ctl.cambiarCapa("discrepancias", false);
  d.filas[0].disparar("click");
  assert.equal(d.ctl.estado.seleccion.capaId, "discrepancias");
  assert.equal(d.ctl.estado.capas.discrepancias.visible, true);
});

test("H825 CA4: un enlace con un id anterior abre el tramo informativo que lo hereda y enciende su capa", async () => {
  const d = await abrir825(fichero825(), ANTIGUO);
  assert.equal(d.ctl.estado.seleccion.capaId, "discrepancias_informativas");
  assert.equal(d.ctl.estado.seleccion.id, `${INE825}:${V2}`);
  assert.equal(d.ctl.estado.capas.discrepancias_informativas.visible, true);
  assert.deepEqual(ultima(d.enlaces), { municipio: INE825, tramo: V2 });
});

test("H825 CA5: el GPX admite la clave informativo y no la exporta; la capa informativa no ofrece GPX ni avisos", () => {
  assert.ok(gpxMod.PROPIEDADES_PERMITIDAS.discrepancias.includes("informativo"));
  assert.ok(!CONFIG.gpx.capas.includes("discrepancias_informativas"));
  assert.ok(!Object.hasOwn(gpxMod.PROPIEDADES_PERMITIDAS, "discrepancias_informativas"));
  const avisosCapas = CONFIG.avisos?.capas ?? [];
  assert.ok(!avisosCapas.includes("discrepancias_informativas"));
  const feature = {
    type: "Feature",
    id: V2,
    properties: { ...propsIndicio({ informativo: { textos: [TI.desplazado_transitable] } }) },
    geometry: { type: "LineString", coordinates: [[-3.4, 40.1], [-3.39, 40.11]] },
  };
  let xml = "";
  try {
    xml = crearGpx({
      capaId: "discrepancias",
      municipio: INE825,
      id: V2,
      feature,
      procedencia: { atribucion: "CC BY 4.0 Comunidad de Madrid", fecha_descarga: "2026-11-26", fuente: "idem", licencia: "CC BY 4.0 Comunidad de Madrid", redistribucion: "publicable" },
      fecha: "2026-12-17",
    }).xml;
  } catch (e) {
    assert.fail(`el GPX no admite informativo: ${e.message}`);
  }
  assert.ok(!String(xml).includes(TI.desplazado_transitable), "no se exporta");
});

test("H825 CA6: las copias de config.js llevan la huella de INFORMATIVOS_VALIDACION", async () => {
  const marca = (await importar("config.js")).INFORMATIVOS_VALIDACION;
  const canonico = [
    `CAPA_TITULO|${INF.titulo}`,
    `CAPA_NOTA|${INF.nota}`,
    ...Object.entries(TI).map(([q, t]) => `${q}|${t}`),
  ].join("\n");
  const huella = createHash("sha256").update(canonico, "utf8").digest("hex");
  assert.ok(marca && /^\d{4}-\d{2}-\d{2}$/.test(marca.fecha) && /#\d+|issuecomment-\d+/.test(marca.comentario));
  assert.equal(marca.sha256, huella);
  assert.deepEqual(Object.keys(TI), ["desplazado_transitable", "acceso_dificil_sin_ocupacion", "desdibujado_sin_ocupacion"]);
});

test("H825 CA7: los textos de la capa no llevan palabras vetadas, «corte», «desuso», «ilegal» ni referencias catastrales", () => {
  const vetadas = [...JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]"), "corte", "desuso", "ilegal"];
  // Desde #1125 la nota ya no dice «corte»: ningún texto lo lleva.
  for (const t of [INF.titulo, INF.nota, ...Object.values(TI)]) {
    for (const v of vetadas) assert.ok(!normalizar(t).includes(normalizar(v)), `${v} en «${t}»`);
    assert.doesNotMatch(t, new RegExp(process.env.VISOR_REFCAT_RE));
  }
});
}

// --- Historia #856: modos del visor (barra de modos y modo Caminos, ADR 0154) ---------------

const modosMod = await importar("modos.js");
const { MODOS, MODO_POR_DEFECTO, validarModos, modoDe, visiblesDelModo, contarMas, estadoAjustes, leyendaDe } = modosMod;
const { PALETAS } = estilosMod;
const CONTEXTO = CONFIG.capas.filter((c) => c.grupo === "contexto").map((c) => c.id);

// Un segundo modo de prueba (CA13): enciende una capa de indicios distinta, con otro fondo y la
// paleta base. No es un modo real: solo prueba que la tabla manda.
const MODO_PRUEBA = Object.freeze({
  id: "prueba",
  nombre: "Prueba",
  capas: ["vias_pecuarias", "discrepancias_informativas"],
  ajustes: [
    { id: "informativos", tipo: "capas", texto: "Informativos", capas: ["discrepancias_informativas"] },
    { id: "fondo", tipo: "fondo" },
  ],
  fondo: "ortofoto",
  paleta: "base",
  etiquetas: [],
});

function modosDe(lista = MODOS) {
  return { ...modosMod, lista, porDefecto: MODO_POR_DEFECTO };
}

// Controlador con modos y dobles que además registran la barra, la fila, la leyenda y la paleta.
async function conModos({ cargarJson = cargarJsonFixture, lista = MODOS, enlace = {}, elegir = true } = {}) {
  const mapa = crearMapaDoble();
  mapa.ponerPaleta = (p) => (mapa.r.paletas = [...(mapa.r.paletas ?? []), p]);
  mapa.ponerEtiquetas = (e) => (mapa.r.etiquetas = e);
  const vista = crearVistaDoble();
  Object.assign(vista, {
    ponerModos: (l, activo) => Object.assign(vista, { modos: l, modoActivo: activo }),
    ponerModoActivo: (id, paleta) => Object.assign(vista, { dataModo: id, dataPaleta: paleta }),
    ponerAjustes: (m) => (vista.ajustes = m),
    ponerMas: (n, texto) => Object.assign(vista, { masN: n, masTexto: texto }),
    ponerLeyenda: (e) => (vista.leyenda = e),
    anuncios: [],
    anunciar: (t) => vista.anuncios.push(t),
    disponibles: {},
    ponerCapaDisponible: (id, d) => (vista.disponibles[id] = d),
  });
  const enlaces = [];
  const ctl = crearControlador({ mapa, cargarJson, vista, config: CONFIG_HEREDADA, modos: modosDe(lista), alCambiarEnlace: (e) => enlaces.push(e) });
  await ctl.iniciar(enlace);
  if (elegir && enlace.municipio === undefined) await ctl.elegirMunicipio(INDICE.municipios[0].ine);
  return { mapa, vista, ctl, enlaces };
}

const visiblesDe = (ctl) => Object.fromEntries(CONFIG.capas.map((c) => [c.id, ctl.estado.capas[c.id].visible]));

test("unidad: H856 la tabla MODOS es válida y nombra capas, fondos y paletas reales", () => {
  assert.equal(validarModos(MODOS, CONFIG.capas, CONFIG.fondos, PALETAS), true);
  assert.equal(MODO_POR_DEFECTO, "conoce");
  // #1126 (ADR 0181): tres pestañas, Conoce, Recorre y Cuida.
  assert.deepEqual(MODOS.map((m) => m.id), ["conoce", "recorre", "cuida"], "solo las pestañas que existen (decisión del fundador)");
  assert.equal(validarModos([...MODOS, MODO_PRUEBA], CONFIG.capas, CONFIG.fondos, PALETAS), true);
  const malos = [
    [{ ...MODO_PRUEBA, id: "Prueba" }, /mal formado/],
    [{ ...MODO_PRUEBA, id: "conoce" }, /repetido/],
    [{ ...MODO_PRUEBA, capas: ["no_existe"] }, /no existe/],
    [{ ...MODO_PRUEBA, ajustes: [{ id: "x", tipo: "capas", texto: "X", capas: ["candidatos"] }, { id: "fondo", tipo: "fondo" }] }, /no enciende/],
    [{ ...MODO_PRUEBA, fondo: "satelite" }, /fondo/],
    [{ ...MODO_PRUEBA, paleta: "neon" }, /paleta/],
    [{ ...MODO_PRUEBA, ajustes: [{ id: "fondo", tipo: "fondo" }] }, /dos o tres/],
  ];
  for (const [modo, error] of malos) {
    assert.throws(() => validarModos([...MODOS, modo], CONFIG.capas, CONFIG.fondos, PALETAS), error, modo.id);
  }
  assert.throws(() => validarModos([MODO_PRUEBA], CONFIG.capas, CONFIG.fondos, PALETAS), /por defecto/);
});

test("unidad: H856 modoDe, visiblesDelModo, contarMas, estadoAjustes y leyendaDe", () => {
  // #1126: la pestaña con los tres ajustes (estado de los caminos, camino actual y fondo) es Cuida.
  const cuida = MODOS.find((m) => m.id === "cuida");
  assert.equal(modoDe(MODOS, "nada").id, "conoce");
  assert.equal(modoDe([...MODOS, MODO_PRUEBA], "prueba").id, "prueba");
  const conoce = visiblesDelModo(MODOS[0], CONFIG.capas);
  assert.deepEqual(Object.keys(conoce).filter((id) => conoce[id]).sort(), ["camino_actual", "vias_pecuarias"]); // #1108
  const v = { ...visiblesDelModo(cuida, CONFIG.capas), discrepancias: false };
  const todas = CONFIG.capas.map((c) => c.id);
  assert.equal(contarMas(cuida, todas), todas.length - 3);
  assert.equal(contarMas(cuida, todas.filter((id) => !CONTEXTO.includes(id))), 2);
  const ajustes = estadoAjustes(cuida, { ...v, candidatos: false }, "mapa", CONFIG.fondos, CONFIG.capas);
  assert.deepEqual(ajustes.map((a) => [a.id, a.tipo]), [["indicios", "capas"], ["camino", "capas"], ["fondo", "fondo"]]);
  assert.equal(ajustes[0].activo, false, "apagadas las dos, el control está apagado");
  assert.equal(ajustes[1].activo, true);
  assert.deepEqual(ajustes[2].opciones.map((o) => [o.texto, o.activo]), [["Mapa", true], ["Ortofoto", false]]);
  const estados = Object.fromEntries(todas.map((id) => [id, { visible: v[id], cargada: id !== "candidatos" }]));
  assert.deepEqual(leyendaDe(CONFIG.capas, estados).map((e) => e.texto), ["Camino actual", "Vía pecuaria"]);
});

test("H856 CA1: la barra de modos tiene un botón por modo con aria-pressed y el de por defecto pulsado", async () => {
  const { vista } = await conModos();
  assert.deepEqual(vista.modos, [{ id: "conoce", nombre: "Conoce" }, { id: "recorre", nombre: "Recorre" }, { id: "cuida", nombre: "Cuida" }]); // #1126
  assert.equal(vista.modoActivo, "conoce");
  // En la vista real: botones nativos con su texto visible como nombre y aria-pressed.
  const doc = documentoFalso();
  doc.elementos.modos = new ElementoFalso("div");
  const v = crearVista(doc, CONFIG.textos);
  v.ponerModos([{ id: "conoce", nombre: "Conoce" }, { id: "prueba", nombre: "Prueba" }], "conoce");
  const botones = doc.elementos.modos.children;
  assert.deepEqual(botones.map((b) => [b.tagName, b.getAttribute("type"), b.textContent, b.getAttribute("aria-pressed")]), [
    ["button", "button", "Conoce", "true"],
    ["button", "button", "Prueba", "false"],
  ]);
  v.ponerModos([{ id: "conoce", nombre: "Conoce" }, { id: "prueba", nombre: "Prueba" }], "prueba");
  assert.equal(doc.elementos.modos.children[0], botones[0], "mismo botón: el foco no se pierde");
  assert.deepEqual(botones.map((b) => b.getAttribute("aria-pressed")), ["false", "true"]);
});

test("H856 CA2: el modo por defecto (Conoce desde #1126) enciende vías pecuarias y camino actual y nada más", async () => {
  const { ctl, vista, mapa } = await conModos();
  const v = visiblesDe(ctl);
  assert.deepEqual(Object.keys(v).filter((id) => v[id]).sort(), ["camino_actual", "vias_pecuarias"]); // #1108
  for (const id of ["camino_actual", "vias_pecuarias"]) assert.equal(vista.marcadas[id], true, id);
  for (const id of [...CONTEXTO, "discrepancias", "candidatos", "discrepancias_informativas"]) assert.equal(vista.marcadas[id], false, id);
  // `visibleInicial` no cambia: lo que enciende los indicios es el modo, no la capa.
  assert.equal(CONFIG.capas.find((c) => c.id === "discrepancias").visibleInicial, false);
  assert.equal(CONFIG.capas.find((c) => c.id === "candidatos").visibleInicial, false);
  assert.deepEqual(mapa.r.paletas, ["hiloRoto"]);
});

test("H856 CA3: paleta hilo roto (camino azul, indicios en ámbar con su punteado), base gris y rótulos", async () => {
  const { estiloTrazado, BASE } = estilosMod;
  for (const tema of ["claro", "oscuro"]) {
    const vias = estiloTrazado("viasPecuarias", "normal", tema, false, false, "hiloRoto").linea;
    assert.equal(vias.color, tema === "claro" ? "#0072b2" : "#56b4e9");
    for (const clave of ["indicioBaja", "indicioMedia", "indicioAlta", "candidato"]) {
      const { linea } = estiloTrazado(clave, "normal", tema, false, false, "hiloRoto");
      assert.equal(linea.color, "#f5f5f5", clave); // #1126: punto claro con contorno grafito
      assert.equal(linea.dashArray, BASE[tema][clave].dashArray, `${clave}: el patrón no cambia`);
      assert.equal(linea.weight, BASE[tema][clave].weight, `${clave}: el grosor no cambia`);
    }
  }
  assert.throws(() => estiloTrazado("viasPecuarias", "normal", "claro", false, false, "neon"), /Paleta desconocida/);
  const { ctl, mapa } = await conModos();
  assert.equal(ctl.estado.fondo, "ortofoto", "en un municipio, Conoce pone la ortofoto (#980, enmienda del ADR 0154 §8)");
  assert.deepEqual(mapa.r.etiquetas, {}, "#1126: Conoce no rotula tramos");
  // #980: Cuida (antes Caminos) rotula con la confianza (función de las propiedades); sin ella, el nombre de la capa.
  ctl.elegirModo("cuida");
  assert.deepEqual(Object.keys(mapa.r.etiquetas).sort(), ["candidatos", "discrepancias"]);
  assert.equal(mapa.r.etiquetas.discrepancias({}), "Tramo por comprobar");
  assert.equal(mapa.r.etiquetas.candidatos({}), "Tramo revisado, por comprobar");
  // Atribución de cada capa encendida, como siempre.
  const atrib = ultima(mapa.r.atribuciones);
  assert.ok(atrib.includes(CONFIG.fondos.find((f) => f.id === "ortofoto").atribuciones[0]), "#980: la del fondo activo, la ortofoto");
  assert.ok(atrib.includes(VIAS.atribucion));
  ctl.elegirModo("conoce");
});

test("H856 CA3: mapa.js repinta con la paleta y rotula los indicios solo desde el zoom mínimo", () => {
  const { reg, mapa, m } = mapaReal({ etiquetasZoomMin: 15 });
  const geo = coleccion(propsIndicio(), propsIndicio());
  mapa.anadirCapa("discrepancias", geo, { clave: "indicioMedia", orden: 40 });
  const sub = ultima(reg.geojsons).subcapas[0];
  sub.tooltips = [];
  sub.bindTooltip = (contenido, opciones) => sub.tooltips.push({ contenido, opciones });
  sub.unbindTooltip = () => sub.tooltips.pop();
  mapa.ponerPaleta("hiloRoto");
  assert.equal(sub.ultimoEstilo.color, "#f5f5f5"); // #1126
  mapa.ponerEtiquetas({ discrepancias: "Tramo por comprobar" });
  assert.equal(sub.tooltips.length, 0, "a zoom 6 no hay rótulos");
  m.zoom = 15;
  m.eventos.zoomend();
  assert.equal(sub.tooltips.length, 1);
  assert.equal(sub.tooltips[0].contenido, "Tramo por comprobar");
  assert.deepEqual(sub.tooltips[0].opciones, { permanent: true, interactive: true, direction: "top", className: "pc-etiqueta-indicio" });
  mapa.mostrarCapa("discrepancias", false);
  assert.equal(sub.tooltips.length, 0, "con la capa apagada no hay rótulo");
  mapa.mostrarCapa("discrepancias", true);
  assert.equal(sub.tooltips.length, 1);
  mapa.ponerEtiquetas({ discrepancias: "<b>x</b>" });
  assert.equal(sub.tooltips[0].contenido, "&lt;b&gt;x&lt;/b&gt;", "sin nodo DOM, el texto va escapado");
  mapa.ponerPaleta("base");
  assert.equal(sub.ultimoEstilo.color, BASE_COLOR_INDICIO);
});
const BASE_COLOR_INDICIO = estilosMod.BASE.claro.indicioMedia.color;

test("H856 CA4: fila con Indicios, Camino actual y Fondo; «+N» cuenta las capas sin ajuste", async () => {
  const { ctl, vista } = await conModos();
  // #1126: Conoce lleva «Camino actual» y el fondo; el estado de los caminos sigue en «+N».
  assert.deepEqual(vista.ajustes.map((a) => a.texto ?? a.tipo), ["Camino actual", "fondo"]);
  ctl.elegirModo("cuida");
  assert.deepEqual(vista.ajustes.map((a) => a.texto ?? a.tipo), ["Estado de los caminos", "Camino actual", "fondo"]);
  // En la fixture solo hay vías y camino en el índice: las de contexto no se ofrecen.
  assert.equal(vista.masN, 2);
  assert.equal(vista.masTexto, "+2 capas");
  assert.equal(vista.ajustes[0].activo, true); // #1126: Cuida enciende el estado de los caminos al entrar
  ctl.cambiarAjuste("indicios");
  assert.equal(ctl.estado.capas.discrepancias.visible, false);
  assert.equal(ctl.estado.capas.candidatos.visible, false);
  assert.equal(vista.ajustes[0].activo, false);
  assert.equal(vista.masN, 2, "N no cambia al apagar");
  ctl.cambiarCapa("candidatos", true);
  assert.equal(ultima([vista.ajustes])[0].activo, true, "#1108: con una sola de sus capas está encendido");
  ctl.cambiarAjuste("indicios");
  assert.equal(ctl.estado.capas.candidatos.visible, false, "y pulsarlo las apaga");
  ctl.cambiarAjuste("indicios");
  assert.equal(ctl.estado.capas.discrepancias.visible && ctl.estado.capas.candidatos.visible, true);
  ctl.cambiarFondo("ortofoto");
  assert.deepEqual(vista.ajustes[2].opciones.map((o) => o.activo), [false, true]);
  const doc = documentoFalso();
  doc.elementos.ajustes = new ElementoFalso("div");
  doc.elementos["mas-capas"] = new ElementoFalso("button");
  const v = crearVista(doc, CONFIG.textos);
  v.ponerAjustes(vista.ajustes);
  v.ponerMas(1, CONFIG.textos.masCapa);
  const hijos = doc.elementos.ajustes.children;
  assert.equal(ultima(hijos), doc.elementos["mas-capas"], "el «+N» va al final");
  assert.equal(doc.elementos["mas-capas"].textContent, "+1 capa");
  assert.deepEqual(hijos.slice(0, 2).map((b) => [b.getAttribute("role"), b.getAttribute("aria-checked"), b.textContent]), [
    ["switch", "true", "Estado de los caminos"],
    ["switch", "true", "Camino actual"],
  ]);
  assert.deepEqual(hijos[2].children.map((b) => [b.textContent, b.getAttribute("aria-pressed")]), [["Mapa", "false"], ["Ortofoto", "true"]]);
});

test("H856 CA5: el «+N» refleja si la hoja está abierta", () => {
  const doc = documentoFalso();
  doc.elementos["mas-capas"] = new ElementoFalso("button");
  doc.body = new ElementoFalso("body");
  const v = crearVista(doc, CONFIG.textos);
  v.plegarPanel(true);
  assert.equal(doc.elementos["mas-capas"].getAttribute("aria-expanded"), "true");
  assert.equal(doc.elementos.plegar.getAttribute("aria-expanded"), "true");
  assert.equal(doc.body.getAttribute("data-panel"), "abierto");
  v.plegarPanel(false);
  assert.equal(doc.elementos["mas-capas"].getAttribute("aria-expanded"), "false");
});

test("H856 CA6: los cambios se conservan en el mismo modo y se pierden al cambiar de modo y volver", async () => {
  const { ctl, vista } = await conModos({ lista: [...MODOS, MODO_PRUEBA] });
  ctl.cambiarCapa("planeamiento", true);
  ctl.cambiarCapa("camino_actual", false);
  ctl.elegirModo("conoce");
  assert.equal(ctl.estado.capas.planeamiento.visible, true);
  assert.equal(ctl.estado.capas.camino_actual.visible, false);
  ctl.elegirModo("prueba");
  ctl.elegirModo("conoce");
  assert.equal(ctl.estado.capas.planeamiento.visible, false);
  assert.equal(ctl.estado.capas.camino_actual.visible, true);
  assert.equal(vista.marcadas.planeamiento, false);
});

test("H856 CA7: ninguna capa de contexto pertenece a un modo ni se enciende al elegirlo", async () => {
  assert.deepEqual(CONTEXTO.sort(), ["montes_utilidad_publica", "nomenclator_ngbe", "planeamiento", "servidumbre_cauces"]);
  for (const modo of MODOS) {
    for (const id of [...modo.capas, ...modo.etiquetas, ...modo.ajustes.flatMap((a) => a.capas ?? [])]) {
      assert.ok(!CONTEXTO.includes(id), `${modo.id}: ${id}`);
    }
  }
  const conContexto = { ...MODO_PRUEBA, capas: [...MODO_PRUEBA.capas, "planeamiento"] };
  assert.throws(() => validarModos([...MODOS, conContexto], CONFIG.capas, CONFIG.fondos, PALETAS), /contexto/);
  const { ctl } = await conModos({ lista: [...MODOS, MODO_PRUEBA] });
  for (const id of ["conoce", "prueba", "cuida", "recorre", "conoce"]) {
    ctl.elegirModo(id);
    for (const c of CONTEXTO) assert.equal(ctl.estado.capas[c].visible, false, `${id}: ${c}`);
  }
});

test("H856 CA8: la leyenda lista solo las capas encendidas y cargadas", async () => {
  const { cargar } = cargadorIndicios(coleccion(propsIndicio()));
  const { ctl, vista } = await conModos({ cargarJson: cargar });
  assert.deepEqual(vista.leyenda.map((e) => e.id), ["camino_actual", "vias_pecuarias"], "#1108: apagado por defecto");
  ctl.elegirModo("cuida"); // #1126: Cuida lo enciende al entrar
  ctl.cambiarAjuste("indicios");
  ctl.cambiarAjuste("indicios");
  assert.deepEqual(vista.leyenda.map((e) => e.id), ["discrepancias", "camino_actual", "vias_pecuarias"]);
  assert.equal(vista.leyenda[0].muestra, "pc-muestra--indicio pc-muestra--media");
  ctl.cambiarCapa("camino_actual", false);
  assert.deepEqual(vista.leyenda.map((e) => e.id), ["discrepancias", "vias_pecuarias"]);
  ctl.cambiarAjuste("indicios");
  assert.deepEqual(vista.leyenda.map((e) => e.id), ["vias_pecuarias"]);
  const doc = documentoFalso();
  doc.elementos.leyenda = new ElementoFalso("ul");
  const v = crearVista(doc, CONFIG.textos);
  v.ponerLeyenda([{ id: "vias_pecuarias", texto: "Vía pecuaria", muestra: "pc-muestra--vias" }]);
  const item = doc.elementos.leyenda.children[0];
  assert.equal(item.textContent, "Vía pecuaria");
  assert.equal(item.children[0].getAttribute("class"), "pc-muestra pc-muestra--vias");
  assert.equal(item.children[0].getAttribute("aria-hidden"), "true");
});

test("H856 CA9: un enlace ?municipio=&tramo= abre la ficha sobre el modo Caminos; el modo solo va si no es el de por defecto", async () => {
  const idsCol = coleccion(propsIndicio());
  idsCol.features[0].id = "0123456789abcdef";
  const { cargar } = cargadorIndicios(idsCol);
  // #1126: sin modo, el controlador abre la pestaña por defecto (Conoce); `normalizarEnlace` (app.js)
  // lleva antes los tramos de indicio a Cuida (test H1126 CA7).
  const { ctl, vista, enlaces } = await conModos({ cargarJson: cargar, enlace: { municipio: INDICE.municipios[0].ine, tramo: "0123456789abcdef", modo: null } });
  assert.equal(ctl.estado.modo, "conoce");
  assert.ok(vista.ficha !== null, "la ficha del tramo está abierta");
  assert.deepEqual(ultima(enlaces), { municipio: INDICE.municipios[0].ine, tramo: "0123456789abcdef", modo: null });
  // Sin modo, el enlace es el de siempre, byte a byte; con modo, va detrás.
  assert.equal(escribirEnlace({ municipio: "28043", tramo: "4bb7d47423d242f7" }), "?municipio=28043&tramo=4bb7d47423d242f7");
  assert.equal(escribirEnlace({ municipio: "28043", tramo: "4bb7d47423d242f7", modo: null }), "?municipio=28043&tramo=4bb7d47423d242f7");
  assert.equal(escribirEnlace({ municipio: "28043", tramo: null, modo: "cuida" }), "?municipio=28043&modo=cuida");
  assert.equal(escribirEnlace({ municipio: null, modo: "cuida" }), "?modo=cuida");
  assert.equal(escribirEnlace({}), "");
  assert.deepEqual(leerEnlace("?municipio=28043&modo=historia"), { municipio: "28043", tramo: null, modo: "historia" });
  assert.equal(leerEnlace("?modo=Cuida").modo, null);
  assert.equal(leerEnlace("?modo=a1").modo, null);
});

test("H856 CA10: el cambio de modo se anuncia en una región aria-live", async () => {
  const { ctl, vista } = await conModos({ lista: [...MODOS, MODO_PRUEBA] });
  assert.deepEqual(vista.anuncios, [], "al arrancar no se anuncia nada");
  ctl.elegirModo("prueba");
  ctl.elegirModo("prueba");
  assert.deepEqual(vista.anuncios, ["Pestaña Prueba"]); // #1126
  const doc = documentoFalso();
  doc.elementos["anuncio-modo"] = new ElementoFalso("p");
  crearVista(doc, CONFIG.textos).anunciar("Pestaña Conoce");
  assert.equal(doc.elementos["anuncio-modo"].textContent, "Pestaña Conoce");
});

test("H856 CA13: la tabla manda: un botón por entrada, cada modo sus capas, fondo y paleta; modo= desconocido o por defecto abre el de por defecto sin modo", async () => {
  const lista = [...MODOS, MODO_PRUEBA];
  const { ctl, vista, mapa, enlaces } = await conModos({ lista });
  assert.deepEqual(vista.modos.map((m) => m.id), ["conoce", "recorre", "cuida", "prueba"]); // #1126
  ctl.elegirModo("prueba");
  const v = visiblesDe(ctl);
  assert.deepEqual(Object.keys(v).filter((id) => v[id]).sort(), ["discrepancias_informativas", "vias_pecuarias"]);
  assert.equal(ctl.estado.fondo, "ortofoto");
  assert.equal(ultima(mapa.r.paletas), "base");
  assert.equal(vista.dataPaleta, "base");
  assert.equal(ultima(enlaces).modo, "prueba");
  ctl.elegirModo("conoce");
  assert.equal(ultima(enlaces).modo, null);
  for (const modo of ["desconocido", null, "conoce"]) {
    const r = await conModos({ lista, enlace: { municipio: INDICE.municipios[0].ine, tramo: null, modo } });
    assert.equal(r.ctl.estado.modo, "conoce", String(modo));
    assert.equal(ultima(r.enlaces).modo, null, String(modo));
  }
  const r = await conModos({ lista, enlace: { municipio: INDICE.municipios[0].ine, tramo: null, modo: "prueba" } });
  assert.equal(r.ctl.estado.modo, "prueba");
  assert.equal(ultima(r.enlaces).modo, "prueba");
  // `leerEnlace` deja fuera lo mal formado (nunca llega al controlador).
  assert.equal(leerEnlace("?modo=conoce%3Cx").modo, null);
});

// Croma y tono de HSV (0–1 y grados) de un color #rrggbb.
function cromaTono(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const croma = max - Math.min(r, g, b);
  if (croma === 0) return { croma, tono: 0 };
  let tono = max === r ? ((g - b) / croma) % 6 : max === g ? (b - r) / croma + 2 : (r - g) / croma + 4;
  tono *= 60;
  return { croma, tono: tono < 0 ? tono + 360 : tono };
}
function luminancia(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const contraste = (a, b) => {
  const [x, y] = [luminancia(a), luminancia(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};

test("H856 CA14: hilo roto sin rojo ni bermellón, ámbar solo en indicios y tramos, contraste 3:1 con el halo", () => {
  const { estilo, CLAVES } = estilosMod;
  const ambarPermitido = new Set(["indicioBaja", "indicioMedia", "indicioAlta", "indicioSinConfirmar", "indicioInformativo", "candidato"]);
  const delModo = new Set();
  for (const capa of CONFIG.capas.filter((c) => MODOS.find((m) => m.id === "cuida").capas.includes(c.id))) {
    if (capa.estilo.clave) delModo.add(capa.estilo.clave);
    for (const k of Object.values(capa.estilo.claves ?? {})) delModo.add(k);
    if (capa.estilo.sinConfirmar) delModo.add(capa.estilo.sinConfirmar);
  }
  assert.ok(delModo.has("viasPecuarias") && delModo.has("candidato") && delModo.has("indicioAlta"));
  for (const tema of ["claro", "oscuro"]) {
    for (const clave of CLAVES) {
      const { linea, halo } = estilo(clave, "normal", tema, false, "hiloRoto");
      for (const color of [linea.color, halo.color]) {
        const { croma, tono } = cromaTono(color);
        if (croma < 0.25) continue;
        assert.ok(tono >= 35 && tono < 330, `${tema} ${clave} ${color}: tono ${tono.toFixed(0)}°`);
        if (tono < 75) assert.ok(ambarPermitido.has(clave), `${tema} ${clave} ${color}: ámbar fuera de indicios`);
      }
      if (delModo.has(clave)) {
        assert.ok(contraste(linea.color, halo.color) >= 3, `${tema} ${clave}: ${contraste(linea.color, halo.color).toFixed(2)}`);
      }
    }
  }
  // `BASE` sigue siendo la del sistema de diseño: la paleta base no sustituye nada.
  assert.deepEqual(PALETAS.base, { claro: {}, oscuro: {} });
  assert.deepEqual(estilo("candidato", "normal", "claro"), estilo("candidato", "normal", "claro", false, "base"));
});

// --- Historia #980: sin modo Evidencia; su confianza pasa a Caminos y Caminos pone la ortofoto en un municipio ---
const { rotuloConConfianza } = controladorMod;
// #1126 (ADR 0181): lo que Caminos tenía de #866 y #980 (confianza, ortofoto en el municipio y los tres
// ajustes) es hoy de Cuida.
const CAMINOS = MODOS.find((m) => m.id === "cuida");
const LC = CONFIG.textos.leyendaConfianza;
const norm866 = (t) => t.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const FRASE_CONFIANZA = "La confianza dice cómo de clara es la diferencia entre las fuentes. No es un dictamen.";
const CONV_FUENTES = {
  ...copia(CONV),
  filas: [
    { fuente: "via_pecuaria_oficial", rotulo: "Vía pecuaria oficial", texto: "Aparece", anio: "año no declarado", fecha_consulta: "2026-11-27", enlaces: [], atribucion: ["CC BY 4.0 sintética"] },
    { fuente: "ign_red_transporte", rotulo: "Camino actual (IGN)", texto: "No aparece", anio: "2017–2026", fecha_consulta: "2026-11-27", enlaces: [], atribucion: ["Obra derivada sintética"] },
  ],
};

test("H980 CA1: MODOS solo tiene caminos, ruta e historia, en ese orden, y la barra muestra esos tres", async () => {
  // #1126 (ADR 0181): desde entonces, Conoce, Recorre y Cuida.
  assert.deepEqual(MODOS.map((m) => [m.id, m.nombre]), [["conoce", "Conoce"], ["recorre", "Recorre"], ["cuida", "Cuida"]]);
  assert.equal(MODO_POR_DEFECTO, "conoce");
  const { vista } = await conModos();
  assert.deepEqual(vista.modos.map((m) => m.nombre), ["Conoce", "Recorre", "Cuida"]);
  assert.equal(validarModos(MODOS, CONFIG.capas, CONFIG.fondos, PALETAS), true);
});

test("H980 CA2: un enlace con modo=evidencia abre Caminos sin error y se reescribe sin modo", async () => {
  assert.equal(leerEnlace("?municipio=28043&modo=evidencia").modo, "evidencia", "el formato sigue siendo válido");
  const r = await conModos({ enlace: { municipio: INDICE.municipios[0].ine, tramo: null, modo: "evidencia" } });
  assert.equal(r.ctl.estado.modo, "conoce");
  assert.equal(r.vista.modoActivo, "conoce");
  assert.equal(ultima(r.enlaces).modo, null);
  assert.equal(escribirEnlace({ municipio: "28043", tramo: null, modo: null }), "?municipio=28043");
});

test("H980 CA3: Caminos rotula con la confianza en palabras y la leyenda lleva su bloque; Ruta e Historia no", async () => {
  assert.equal(CAMINOS.confianza, true);
  for (const id of ["conoce", "recorre"]) assert.notEqual(MODOS.find((m) => m.id === id).confianza, true, id);
  const plantilla = CONFIG.textos.rotuloConfianza;
  assert.equal(rotuloConConfianza("Tramo por comprobar", { confianza: "alta" }, plantilla), "Tramo por comprobar · confianza alta");
  assert.equal(rotuloConConfianza("Tramo por comprobar", { confianza: "media" }, plantilla), "Tramo por comprobar · confianza media");
  for (const raro of [undefined, null, "", "0.8", 0.8, "muy alta", "Alta"]) {
    assert.equal(rotuloConConfianza("Tramo por comprobar", { confianza: raro }, plantilla), "Tramo por comprobar", String(raro));
  }
  const { ctl, mapa } = await conModos();
  ctl.elegirModo("cuida");
  assert.equal(mapa.r.etiquetas.discrepancias({ confianza: "baja" }), "Tramo por comprobar · confianza baja");
  assert.equal(mapa.r.etiquetas.candidatos({ confianza: "alta" }), "Tramo revisado, por comprobar · confianza alta");
  assert.equal(mapa.r.etiquetas.candidatos({}), "Tramo revisado, por comprobar");
  ctl.elegirModo("recorre");
  assert.deepEqual(mapa.r.etiquetas, { discrepancias: "Tramo por comprobar" });
  // mapa.js: el rótulo de cada rasgo sale de sus propiedades, desde el zoom mínimo y no en atenuados.
  const { reg, mapa: real, m } = mapaReal({ etiquetasZoomMin: 15 });
  real.anadirCapa("discrepancias", coleccion(propsIndicio({ confianza: "alta" })), { clave: "indicioAlta", orden: 40 });
  const sub = ultima(reg.geojsons).subcapas[0];
  sub.tooltips = [];
  sub.bindTooltip = (contenido) => sub.tooltips.push(contenido);
  sub.unbindTooltip = () => sub.tooltips.pop();
  real.ponerEtiquetas({ discrepancias: (p) => rotuloConConfianza("Tramo por comprobar", p, plantilla) });
  m.zoom = 15;
  m.eventos.zoomend();
  assert.deepEqual(sub.tooltips, ["Tramo por comprobar · confianza alta"]);
  // Leyenda.
  assert.deepEqual({ ...LC, niveles: [...LC.niveles] }, { titulo: "Confianza de cada tramo", frase: FRASE_CONFIANZA, niveles: ["alta", "media", "baja"] });
  const { cargar } = cargadorIndicios(coleccion(propsIndicio()));
  const doc = documentoFalso();
  doc.elementos.leyenda = new ElementoFalso("ul");
  const real2 = crearVista(doc, CONFIG.textos);
  const { ctl: ctl2, vista } = await conModos({ cargarJson: cargar });
  const llamadas = [];
  vista.ponerLeyenda = (e, c) => {
    llamadas.push([e, c]);
    real2.ponerLeyenda(e, c);
  };
  ctl2.elegirModo("recorre");
  ctl2.elegirModo("cuida"); // #1126: Cuida enciende el estado de los caminos al entrar
  assert.equal(ultima(llamadas)[1], LC);
  const bloque = ultima(doc.elementos.leyenda.children);
  assert.equal(bloque.className, "pc-leyenda__confianza");
  assert.ok(bloque.textContent.startsWith("Confianza de cada tramo"));
  assert.ok(bloque.textContent.endsWith(FRASE_CONFIANZA));
  const niveles = bloque.children.filter((c) => c.getAttribute("data-nivel"));
  assert.deepEqual(niveles.map((n) => n.textContent), ["alta", "media", "baja"]);
  ctl2.cambiarCapa("discrepancias", false);
  assert.equal(ultima(llamadas)[1], null, "sin indicio encendido no hay bloque");
  ctl2.cambiarCapa("discrepancias", true);
  ctl2.elegirModo("recorre");
  ctl2.cambiarAjuste("indicios");
  assert.equal(ultima(llamadas)[1], null, "en Recorre no hay bloque");
  ctl2.elegirModo("conoce");
  ctl2.cambiarCapa("discrepancias", true);
  assert.equal(ultima(llamadas)[1], null, "en Conoce no hay bloque");
  assert.equal(modosMod.confianzaEnLeyenda(CAMINOS, { discrepancias: { visible: true, cargada: false } }), false, "ni sin cargar");
});

test("H980 CA4: la tabla de fuentes de la ficha dice qué fuentes apoyan el indicio y cuáles no, en cualquier modo, sin muestra de color", () => {
  const props = { ...propsIndicio(), convergencia: copia(CONV_FUENTES) };
  const modelo = controladorMod.fichaConvergencia(props);
  assert.deepEqual(modelo.filas.map((f) => [f.rotulo, f.texto, f.anio]), [
    ["Vía pecuaria oficial", "Aparece", "año no declarado"],
    ["Camino actual (IGN)", "No aparece", "2017–2026"],
  ]);
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).abrirFicha({
    tipo: "indicio", capaId: "discrepancias", id: null, nombreCapa: "Tramo por comprobar",
    ficha: fichaIndicio(props, CONFIG), comparacion: null, convergencia: modelo,
  });
  const ths = porTag(doc.elementos["ficha-cuerpo"], "th");
  assert.deepEqual(ths.map((t) => t.textContent), ["Vía pecuaria oficial", "Camino actual (IGN)"]);
  assert.deepEqual(ths.map((t) => t.children.filter((c) => c.tagName === "svg").length), [0, 0], "sin muestra de color");
});

test("H980 CA5: Caminos pone la ortofoto al entrar en un municipio; España sigue en Mapa; la elección de la persona manda; Ruta e Historia, como antes", async () => {
  assert.equal(CAMINOS.fondo, "mapa");
  assert.equal(CAMINOS.fondoMunicipio, "ortofoto");
  assert.equal(CONFIG.fondos.find((f) => f.id === "ortofoto").atribuciones.some((a) => /IGNBaseOrto/.test(a)), true);
  assert.equal(MODOS.find((m) => m.id === "recorre").fondoMunicipio, undefined);
  assert.equal(MODOS.find((m) => m.id === "conoce").fondoMunicipio, "ortofoto");
  assert.throws(() => validarModos([{ ...CAMINOS, fondoMunicipio: "satelite" }, ...MODOS.slice(1)], CONFIG.capas, CONFIG.fondos, PALETAS), /fondo de municipio/);
  // En un municipio.
  const dentro = await conModos();
  assert.equal(dentro.ctl.estado.fondo, "ortofoto");
  // En la vista de España (sin municipio) el fondo es «Mapa».
  const espana = await conModos({ enlace: { municipio: null, tramo: null, modo: null } });
  assert.equal(espana.ctl.estado.fondo, "mapa");
  // Recorre mantiene «Mapa» en un municipio; Cuida y Conoce, la ortofoto (#1126).
  dentro.ctl.elegirModo("recorre");
  assert.equal(dentro.ctl.estado.fondo, "mapa");
  dentro.ctl.elegirModo("cuida");
  assert.equal(dentro.ctl.estado.fondo, "ortofoto");
  dentro.ctl.elegirModo("conoce");
  assert.equal(dentro.ctl.estado.fondo, "ortofoto");
  // La elección de la persona manda hasta cambiar de modo.
  dentro.ctl.cambiarFondo("mapa");
  assert.equal(dentro.ctl.estado.fondo, "mapa");
  // La opacidad del 72 % es del fondo «Mapa»: no se aplica a la ortofoto.
  const css = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "estilo.css"), "utf8");
  assert.match(css, /body\[data-modo="cuida"\] #mapa \.pc-fondo--mapa \{ opacity: 0\.72; \}/);
  assert.doesNotMatch(css, /pc-fondo--ortofoto[^{]*\{[^}]*opacity: 0\.72/);
});

test("H980 CA7: no queda rastro de la paleta hebras, sus tokens ni el ajuste «Fuentes del mapa»", () => {
  assert.equal(Object.hasOwn(PALETAS, "hebras"), false);
  assert.equal(Object.hasOwn(controladorMod, "FUENTE_CAPA"), false);
  assert.equal(Object.hasOwn(controladorMod, "hebrasConvergencia"), false);
  const leer = (r) => readFileSync(new URL(`../../${r}`, import.meta.url), "utf-8");
  for (const f of ["site/estilo.css", "site/css/tokens.css", "docs/design-system/site/css/tokens.css", "infra/revision-worker/public/css/tokens.css", "site/vista.js", "site/modos.js", "site/estilos-capas.js", "site/controlador.js"]) {
    assert.doesNotMatch(leer(f), /hebra|Fuentes del mapa/i, f);
  }
  assert.equal(leer("site/css/tokens.css"), leer("docs/design-system/site/css/tokens.css"));
  assert.equal(leer("site/css/tokens.css"), leer("infra/revision-worker/public/css/tokens.css"));
});

test("H980 CA6/CA9: los literales del modo no llevan números, palabras vetadas ni referencias catastrales", async () => {
  const vetadas = [...JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]"), "ilegal", "usurpación", "invasión"];
  const literales = [CAMINOS.nombre, ...CAMINOS.ajustes.map((a) => a.texto ?? ""), CONFIG.textos.rotuloConfianza, LC.titulo, LC.frase, ...LC.niveles];
  const rotulos = [];
  for (const nombre of ["Tramo por comprobar", "Tramo por comprobar"]) {
    for (const nivel of ["alta", "media", "baja", undefined]) rotulos.push(rotuloConConfianza(nombre, { confianza: nivel }, CONFIG.textos.rotuloConfianza));
  }
  for (const f of PUBLICADO_CONV.features) rotulos.push(rotuloConConfianza("Tramo por comprobar", f.properties, CONFIG.textos.rotuloConfianza));
  for (const t of [...literales, ...rotulos]) {
    assert.doesNotMatch(t, /\d|%/, t);
    for (const v of vetadas) assert.ok(!norm866(t).includes(norm866(v)), `${v} en «${t}»`);
    assert.doesNotMatch(t, new RegExp(process.env.VISOR_REFCAT_RE));
  }
});

// --- historia #886: una sola frase para indicios y tramos a verificar -------------------
const FRASE_UNIDA = "Tramos por comprobar y tramos revisados elaborados por Paso Común a partir de las fuentes que cita cada ficha";
const DISC = CONFIG.capas.find((c) => c.id === "discrepancias");
const CAND = CONFIG.capas.find((c) => c.id === "candidatos");
const estado886 = (ids) => ({
  fondo: "mapa",
  cobertura: false,
  capas: Object.fromEntries(ids.map((id) => [id, { cargada: true, visible: true }])),
});

test("H886 CA1: con las dos capas encendidas se muestra una sola vez la frase aprobada", () => {
  const l = atribucionesVisibles(CONFIG, estado886(["vias_pecuarias", "discrepancias", "candidatos"]));
  assert.deepEqual(l, [...MAPA.atribuciones, VIAS.atribucion, FRASE_UNIDA]);
  assert.equal(CONFIG.atribucionUnida.texto, FRASE_UNIDA);
});

test("H886 CA2: con solo una encendida se muestra su frase de hoy", () => {
  assert.deepEqual(atribucionesVisibles(CONFIG, estado886(["discrepancias"])), [...MAPA.atribuciones, DISC.atribucion]);
  assert.deepEqual(atribucionesVisibles(CONFIG, estado886(["candidatos"])), [...MAPA.atribuciones, CAND.atribucion]);
});

test("H886 CA3: las demás atribuciones y el orden no cambian", () => {
  const l = atribucionesVisibles(CONFIG, estado886(["candidatos", "camino_actual", "discrepancias"]));
  const sin = atribucionesVisibles(CONFIG, estado886(["camino_actual"]));
  assert.deepEqual(l.filter((t) => t !== FRASE_UNIDA), sin);
  assert.equal(l.length, sin.length + 1);
});

test("H886 CA5: unirAtribuciones es pura y no toca la lista de entrada", () => {
  const entrada = ["a", DISC.atribucion, "b", CAND.atribucion];
  const copia = [...entrada];
  assert.deepEqual(unirAtribuciones(entrada, CONFIG, CONFIG.atribucionUnida), ["a", FRASE_UNIDA, "b"]);
  assert.deepEqual(entrada, copia);
  assert.deepEqual(unirAtribuciones(entrada, CONFIG, undefined), entrada);
});

// --- Historia #878: límites de carga de las capas por zona ------------------------------------
// N municipios contiguos en fila (`[i, 0, i+1, 1]`); el mapa doble informa de su zoom.
function controlador878(n, { zoom = 13, cargarExtra = {} } = {}) {
  const municipios = Array.from({ length: n }, (_, i) => ({
    ine: Z(i + 1),
    nombre: `Zona ${i + 1}`,
    bbox: [i, 0, i + 1, 1],
    capas: {
      camino_actual: `camino_actual/${Z(i + 1)}.geojson`,
      discrepancias: `discrepancias/${Z(i + 1)}.geojson`,
    },
  }));
  const pedidas = [];
  const fallos = new Set(cargarExtra.fallan ?? []);
  const cargar = async (ruta) => {
    const rel = sinPrefijo(ruta);
    if (rel.startsWith("kit/")) return { municipios: [] };
    if (rel === "indice.json") return { municipios };
    if (rel === "cobertura.geojson") return { type: "FeatureCollection", features: [] };
    pedidas.push(rel);
    if (fallos.has(rel)) throw new Error("HTTP 500");
    const x = Number(rel.match(/(\d{5})\.geojson$/)[1].slice(-1)) * 0.01;
    return { type: "FeatureCollection", features: [lineaZ("t1", x)] };
  };
  const mapa = crearMapaDoble();
  let encuadre = null;
  const ctx = { zoom };
  mapa.encuadreActual = () => encuadre;
  mapa.zoomActual = () => ctx.zoom;
  const vista = crearVistaDoble();
  const temporizadores = [];
  const reloj = { poner: (fn) => (temporizadores.push(fn), temporizadores.length), quitar: (id) => { temporizadores[id - 1] = null; } };
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG, reloj });
  return {
    ctl, mapa, vista, pedidas, ctx,
    async mover(caja, zoomNuevo = ctx.zoom) {
      encuadre = caja;
      ctx.zoom = zoomNuevo;
      ctl.alTerminarMovimiento();
      for (const f of temporizadores.filter(Boolean)) f();
      await esperarUnPoco();
    },
  };
}
const zona878 = (z, capa) => z.pedidas.filter((r) => r.startsWith(`${capa}/`));

test("H878 CA1: bajo el zoom mínimo no se pide ningún municipio vecino nuevo y lo cargado se conserva", async () => {
  assert.equal(CONFIG.zona.zoomMinimo, 12);
  const z = controlador878(3);
  await z.ctl.iniciar();
  z.ctl.cambiarCapa("camino_actual", true);
  await z.ctl.elegirMunicipio(Z(1));
  await z.mover([0, 0, 1.2, 1], 13);
  const antes = [...z.pedidas];
  await z.mover([-1, -1, 4, 2], 8);
  assert.deepEqual(z.pedidas, antes, "alejar no pide nada nuevo");
  assert.equal(z.ctl.estado.zonaCargada.has(`camino_actual|${Z(1)}`), true);
  assert.equal(z.ctl.estado.zonaCargada.has(`camino_actual|${Z(2)}`), true, "lo ya cargado se conserva");
  assert.equal(z.pedidas.some((r) => r.includes(Z(3))), false);
});

test("H878 CA2: un encuadre con más municipios que el tope carga solo maxMunicipios, el elegido y los más cercanos al centro", async () => {
  assert.equal(CONFIG.zona.maxMunicipios, 4);
  const z = controlador878(8);
  await z.ctl.iniciar();
  z.ctl.cambiarCapa("camino_actual", true);
  await z.ctl.elegirMunicipio(Z(1));
  const previas = z.pedidas.length;
  // El centro del encuadre cae entre Z4 y Z5: tras el elegido, los más cercanos son Z4, Z5 y Z3.
  await z.mover([0, 0, 8, 1], 13);
  const nuevas = z.pedidas.slice(previas).filter((r) => r.startsWith("camino_actual/"));
  const ines = nuevas.map((r) => r.match(/(\d{5})/)[1]).sort();
  assert.deepEqual(ines, [Z(3), Z(4), Z(5)]);
  assert.ok(ines.length + 1 <= CONFIG.zona.maxMunicipios);
  assert.equal(z.pedidas.some((r) => r.includes(Z(8))), false);
});

test("H878 CA3: una capa por zona apagada no se descarga al mover; al encenderla se carga lo del encuadre", async () => {
  const z = controlador878(3);
  await z.ctl.iniciar();
  await z.ctl.elegirMunicipio(Z(1));
  await z.mover([0, 0, 3, 1], 13);
  assert.deepEqual(zona878(z, "discrepancias"), [], "apagada: no se pide");
  assert.deepEqual(z.ctl.estado.capas.discrepancias.visible, false);
  z.ctl.cambiarCapa("discrepancias", true);
  await esperarUnPoco();
  assert.deepEqual(zona878(z, "discrepancias").sort(), [rutaZ("discrepancias", 1), rutaZ("discrepancias", 2), rutaZ("discrepancias", 3)]);
});

test("H878 CA4: bajo el zoom mínimo con la capa encendida hay un aviso neutro y el elegido sigue dibujado", async () => {
  const z = controlador878(3);
  await z.ctl.iniciar();
  z.ctl.cambiarCapa("camino_actual", true);
  await z.ctl.elegirMunicipio(Z(1));
  await z.mover([0, 0, 3, 1], 8);
  const texto = CONFIG.textos.zonaLejos.camino_actual;
  assert.equal(texto, "Acerca el mapa para ver el camino actual de los municipios vecinos");
  assert.equal(z.vista.estados.camino_actual, "lejos");
  assert.ok(inesDe(dibujada(z.mapa, "camino_actual")).includes(Z(1)));
  assert.equal(z.pedidas.some((r) => r.includes(Z(3))), false);
  assert.equal(/finca|propiet|corte|cerrad/i.test(texto), false);
  await z.mover([0, 0, 1.2, 1], 13);
  assert.notEqual(z.vista.estados.camino_actual, "lejos");
});

test("H878 CA5: al volver a acercar se reintenta un municipio que falló o que quedó fuera del tope", async () => {
  const z = controlador878(8, { cargarExtra: { fallan: [rutaZ("camino_actual", 2)] } });
  await z.ctl.iniciar();
  z.ctl.cambiarCapa("camino_actual", true);
  await z.ctl.elegirMunicipio(Z(1));
  await z.mover([0, 0, 3, 1], 13);
  assert.equal(z.ctl.estado.zonaFallida.has(`camino_actual|${Z(2)}`), true);
  await z.mover([6, 0, 8, 1], 13); // sale de pantalla
  await z.mover([0, 0, 3, 1], 13); // vuelve a entrar: se reintenta
  assert.equal(zona878(z, "camino_actual").filter((r) => r === rutaZ("camino_actual", 2)).length, 2);
  assert.equal(z.ctl.estado.zonaFallida.get(`camino_actual|${Z(2)}`), `No se pudo cargar la capa «${CONFIG.capas.find((c) => c.id === "camino_actual").titulo}» de Zona 2.`);
});

test("H878 CA7: alejar a la vista de 7 y de 14 municipios no pide más ficheros por zona que el tope", async () => {
  for (const n of [7, 14]) {
    const z = controlador878(n);
    await z.ctl.iniciar();
    z.ctl.cambiarCapa("camino_actual", true);
    z.ctl.cambiarCapa("discrepancias", true);
    await z.ctl.elegirMunicipio(Z(1));
    const previas = z.pedidas.length;
    await z.mover([0, 0, n, 1], 13);
    for (const capa of ["camino_actual", "discrepancias"]) {
      const nuevas = z.pedidas.slice(previas).filter((r) => r.startsWith(`${capa}/`));
      assert.ok(nuevas.length < CONFIG.zona.maxMunicipios, `${n} municipios: ${capa}`);
    }
    const antes = z.pedidas.length;
    await z.mover([0, 0, n, 1], 9);
    assert.equal(z.pedidas.length, antes, "a zoom bajo no se pide nada más");
  }
});

test("H878 CA4: la vista pinta el aviso de zoom junto a la capa, con el texto de la config", () => {
  const doc = documentoFalso();
  crearVista(doc, CONFIG.textos).ponerEstadoCapa("camino_actual", "lejos");
  assert.equal(doc.elementos["estado-camino_actual"].textContent, CONFIG.textos.zonaLejos.camino_actual);
});

// --- Historia #862: reproductor del recorrido por los vuelos («H862 CA<n>:») ---------------------
const reproductorMod = await importar("reproductor.js");
const { crearReproductor } = await importar("vista-reproductor.js");
const { fichaRecorrido, pausaDelPaso, corteVisual, pasosDeVentana, anioDeInicio, RITMO } = reproductorMod;
const LOGICA_862 = {
  pasosDeVentana,
  pausaDelPaso,
  corteVisual,
  textoDePaso: reproductorMod.textoDePaso,
  textoDeParte: reproductorMod.textoDeParte,
  textoPausado: reproductorMod.textoPausado,
};
const TR = CONFIG.textos.recorrido;
const VUELOS_REALES = JSON.parse(process.env.VISOR_VUELOS ?? "[]");
const COL_862 = PUBLICADO_IDEM; // tramos a verificar con `recorrido` (#879): dos ventanas
const TRAMO_862 = COL_862.features[0];
const clases862 = (n) => `${n.className ?? ""} ${n.atributos?.class ?? ""}`.split(" ").filter(Boolean);
const porClase862 = (nodo, clase) => hijos(nodo).filter((n) => clases862(n).includes(clase));
const uno862 = (nodo, clase) => porClase862(nodo, clase)[0];
const oculto862 = (n) => n.getAttribute("hidden") !== null;

// Indicio sin revisar (#880): el de la fixture de #736 con la ventana de su «antes y ahora».
const REV_862 = JSON.parse(await readFile(process.env.VISOR_INDICIOS_REVISION, "utf8"));
function indicio862() {
  const col = copia(REV_862);
  col.properties.recorrido = copia(COL_862.properties.recorrido);
  const f = col.features[0];
  f.properties.recorrido = [{ encuadre: "455702%2C4433147%2C456214%2C4433659", vuelos: [0, 1, 2, 4, 6] }];
  return { col, f };
}

function relojFalso() {
  const pendientes = new Map();
  let siguiente = 1;
  return {
    pendientes,
    poner(fn, ms) {
      const id = siguiente++;
      pendientes.set(id, { fn, ms });
      return id;
    },
    quitar(id) {
      pendientes.delete(id);
    },
    // Ejecuta el temporizador más antiguo; devuelve su espera (o null si no hay).
    correr() {
      const [id, t] = [...pendientes.entries()][0] ?? [];
      if (id === undefined) return null;
      pendientes.delete(id);
      t.fn();
      return t.ms;
    },
  };
}

// Reproductor con un documento falso que registra cada imagen pedida (`src`) y cada cancelación.
function reproductor862(recorrido, opciones = {}) {
  const doc = documentoFalso();
  const imgs = [];
  const crearOriginal = doc.createElement;
  doc.createElement = (tag) => {
    const e = crearOriginal(tag);
    if (tag === "img") {
      e.pedidas = [];
      const set = e.setAttribute.bind(e);
      e.setAttribute = (n, v) => {
        if (n === "src") e.pedidas.push(String(v));
        set(n, v);
      };
      e.focus = () => {};
      imgs.push(e);
    }
    if (tag === "button") e.focus = () => (doc.activo = e);
    return e;
  };
  const raiz = new ElementoFalso("div");
  raiz.setAttribute("hidden", "");
  const reloj = relojFalso();
  const anuncios = [];
  const inerte = new ElementoFalso("div");
  let cerrado = 0;
  const r = crearReproductor({
    documento: doc,
    raiz,
    recorrido,
    textos: TR,
    noDisponible: CONFIG.textos.imagenNoDisponible,
    ritmo: CONFIG.recorrido,
    logica: LOGICA_862,
    reloj,
    movimientoReducido: () => opciones.reducido === true,
    anunciar: (t) => anuncios.push(t),
    inertes: [inerte],
    alCerrar: () => (cerrado += 1),
  });
  // Imagen en curso (la última pedida con `src` vivo) y cuántas hay pendientes de verdad.
  const pendientesImg = () => imgs.filter((i) => i.getAttribute("src") !== null && !i.asentada);
  const asentar = (img, tipo = "load") => {
    img.asentada = true;
    img.disparar(tipo);
  };
  const asentarActual = (tipo = "load") => {
    const url = r.estado();
    const pendiente = pendientesImg().find((i) => i.getAttribute("src") === urlDe(recorrido, r));
    if (pendiente) asentar(pendiente, tipo);
    return url;
  };
  return { r, recorrido, doc, raiz, reloj, anuncios, imgs, inerte, pendientesImg, asentar, asentarActual, cerrados: () => cerrado };
}
// Historia #971: hace fallar la imagen en curso hasta agotar sus reintentos (espera creciente por el reloj).
function fallarImagen971(t) {
  const esperas = [];
  const url = urlDe(t.recorrido, t.r);
  for (let n = 0; n < 6; n++) {
    const img = t.imgs.filter((i) => i.getAttribute("src") === url).at(-1);
    if (!img) break;
    img.disparar("error");
    if (t.reloj.pendientes.size === 0) break;
    esperas.push(t.reloj.correr());
  }
  return esperas;
}
const urlDe = (recorrido, r) => {
  const { k, i } = r.estado();
  return recorrido.ventanas[k].pasos[i].url;
};

const REC_TRAMO = fichaRecorrido(TRAMO_862.properties, COL_862.properties, CONFIG);

test("unidad: H862 la ficha del recorrido rellena la plantilla y alinea con imagenes_comparacion", () => {
  assert.ok(REC_TRAMO !== null);
  assert.equal(REC_TRAMO.tipoCierre, "tramo");
  assert.equal(REC_TRAMO.ventanas.length, 2);
  assert.equal(REC_TRAMO.ventanas[0].pasos.length, 7);
  assert.equal(REC_TRAMO.ventanas[1].pasos.length, 6);
  // La URL de cada paso es la misma que publica «antes y ahora» para ese vuelo y ventana.
  const publicadas = TRAMO_862.properties.imagenes_comparacion.flatMap((v) => v.imagenes.map((i) => i.url));
  for (const v of REC_TRAMO.ventanas) for (const p of v.pasos) assert.ok(publicadas.includes(p.url), p.url);
  assert.equal(REC_TRAMO.ventanas[0].ancho, TRAMO_862.properties.imagenes_comparacion[0].ancho_px);
  assert.ok(REC_TRAMO.ventanas[0].partes.length >= 1);
  assert.equal(anioDeInicio("1956-1957"), 1956);
  assert.ok(Number.isNaN(anioDeInicio("sin año")));
});

test("H862 CA1: historia=1 en el enlace, solo con tramo, y sin él el enlace es el de siempre", () => {
  const id = TRAMO_862.id;
  assert.deepEqual(leerEnlace(`?municipio=28043&tramo=${id}&historia=1`), { municipio: "28043", tramo: id, modo: null, historia: true });
  assert.deepEqual(leerEnlace(`?municipio=28043&tramo=${id}`), { municipio: "28043", tramo: id, modo: null });
  assert.deepEqual(leerEnlace("?municipio=28043&historia=1"), { municipio: "28043", tramo: null, modo: null }, "sin tramo no vale");
  assert.deepEqual(leerEnlace(`?municipio=28043&tramo=${id}&historia=si`), { municipio: "28043", tramo: id, modo: null });
  assert.equal(escribirEnlace({ municipio: "28043", tramo: id }), `?municipio=28043&tramo=${id}`);
  assert.equal(escribirEnlace({ municipio: "28043", tramo: id, historia: false }), `?municipio=28043&tramo=${id}`);
  assert.equal(escribirEnlace({ municipio: "28043", tramo: id, modo: "ruta", historia: true }), `?municipio=28043&tramo=${id}&modo=ruta&historia=1`);
  assert.equal(escribirEnlace({ municipio: "28043", historia: true }), "?municipio=28043", "sin tramo no se escribe");
});

// Controlador con el tramo de #879 en el municipio A y un reproductor doble.
async function controlador862({ col = COL_862, historia = false, conTramo = true, cargador = cargadorCandidatos, capa = "candidatos" } = {}) {
  const { cargar } = cargador(copia(col));
  const mapa = crearMapaDoble();
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const enlacesEscritos = [];
  const abiertos = [];
  const recorridos = {
    ficha: fichaRecorrido,
    abrir: (recorrido, opciones) => {
      const h = { recorrido, opciones, cerrado: false, cerrar: () => ((h.cerrado = true), opciones.alCerrar()) };
      abiertos.push(h);
      return h;
    },
  };
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config: CONFIG_HEREDADA, recorridos, alCambiarEnlace: (e) => enlacesEscritos.push(e) });
  vista.conectar({ alVerRecorrido: () => ctl.abrirRecorrido() });
  const tramo = conTramo ? String(col.features.find((f) => f.properties.recorrido !== undefined)?.id ?? col.features[0].id) : null;
  await ctl.iniciar({ municipio: INDICE.municipios[0].ine, tramo, ...(historia ? { historia: true } : {}) });
  return { ctl, doc, mapa, enlacesEscritos, abiertos, capa };
}

test("H862 CA1: con historia=1 y un tramo con recorrido se abre el reproductor; sin recorrido, la ficha de siempre", async () => {
  const con = await controlador862({ historia: true });
  assert.equal(con.abiertos.length, 1, "se abre el reproductor");
  assert.equal(con.abiertos[0].opciones.desdeEnlace, true);
  assert.deepEqual(con.enlacesEscritos.at(-1), { municipio: INDICE.municipios[0].ine, tramo: TRAMO_862.id, historia: true });
  // Sin el parámetro: ficha abierta, reproductor cerrado y enlace sin la clave.
  const sin = await controlador862();
  assert.equal(sin.abiertos.length, 0);
  assert.deepEqual(sin.enlacesEscritos.at(-1), { municipio: INDICE.municipios[0].ine, tramo: TRAMO_862.id });
  // Con un recorrido inválido: ficha de siempre y el enlace se reescribe sin `historia`.
  const malo = copia(COL_862);
  malo.features[0].properties.recorrido[0].encuadre = "1,2,3,4";
  const roto = await controlador862({ col: malo, historia: true });
  assert.equal(roto.abiertos.length, 0);
  assert.ok(roto.doc.elementos.ficha.getAttribute("hidden") === null, "la ficha está abierta");
  assert.ok(!("historia" in roto.enlacesEscritos.at(-1)));
  // Sin tramo: nada que reproducir.
  const sinTramo = await controlador862({ historia: true, conTramo: false });
  assert.equal(sinTramo.abiertos.length, 0);
});

test("H862 CA2: botón «Ver cómo ha cambiado» en la ficha con recorrido; abre, pone historia y al cerrar la quita", async () => {
  const c = await controlador862();
  const boton = porClase862(c.doc.elementos["ficha-cuerpo"], "pc-ficha__recorrido");
  assert.equal(boton.length, 1);
  assert.equal(boton[0].textContent, "Ver cómo ha cambiado");
  assert.equal(boton[0].tagName, "button");
  assert.ok(clases862(boton[0]).includes("pc-boton"), "objetivo táctil de .pc-boton (--tap)");
  // Arriba de la sección de comparación.
  const cuerpo = hijos(c.doc.elementos["ficha-cuerpo"]);
  assert.ok(cuerpo.indexOf(boton[0]) < cuerpo.findIndex((n) => clases862(n).includes("pc-comparacion")));
  boton[0].disparar("click");
  assert.equal(c.abiertos.length, 1);
  assert.equal(c.enlacesEscritos.at(-1).historia, true);
  assert.equal(c.ctl.cerrarRecorrido(), true);
  assert.ok(!("historia" in c.enlacesEscritos.at(-1)));
  assert.equal(c.ctl.cerrarRecorrido(), false, "ya estaba cerrado");
  // Sin recorrido válido: sin botón y el modelo de la ficha no lleva la clave.
  const sinRec = copia(COL_862);
  delete sinRec.properties.recorrido;
  const s = await controlador862({ col: sinRec });
  assert.equal(porClase862(s.doc.elementos["ficha-cuerpo"], "pc-ficha__recorrido").length, 0);
  // Sin `recorridos` inyectado (sin la marca de los textos) tampoco hay botón.
  const ficha = await fichaPulsada(COL_862, copia(TRAMO_862.properties));
  assert.equal(porClase862(ficha, "pc-ficha__recorrido").length, 0);
});

test("H862 CA3: un paso por vuelo con imagen, a distancia fija, y el corte antes de la serie reciente", () => {
  const t = reproductor862(REC_TRAMO, { reducido: true });
  const deslizador = hijos(t.raiz).find((n) => n.tagName === "input");
  assert.equal(deslizador.getAttribute("type"), "range");
  assert.equal(deslizador.getAttribute("min"), "0");
  assert.equal(deslizador.getAttribute("max"), "6", "7 vuelos en la ventana 0");
  assert.equal(deslizador.getAttribute("step"), "1");
  const tramos = porClase862(t.raiz, "pc-recorrido__tramo");
  assert.equal(tramos.length, 6, "un tramo entre cada par de marcas: N marcas");
  const cortes = tramos.filter((n) => clases862(n).includes("pc-recorrido__tramo--corte"));
  assert.equal(cortes.length, 1);
  assert.equal(tramos.indexOf(cortes[0]) + 1, 4, "justo antes de 2009, el primero ≥ 2004");
  assert.equal(corteVisual(["1956-1957", "1975"]), -1, "sin serie reciente no hay corte");
  assert.equal(corteVisual(["2009", "2017"]), -1, "sin vuelos antiguos no hay corte");
  assert.equal(corteVisual(VUELOS_REALES), VUELOS_REALES.indexOf("2006"));
  // Saltar con el deslizador: el año cambia al instante y la imagen se pide al detenerse.
  deslizador.value = "5";
  deslizador.disparar("input");
  assert.equal(uno862(t.raiz, "pc-recorrido__anio").textContent, "2017");
  const antes = t.imgs.length;
  assert.equal(t.reloj.correr(), CONFIG.recorrido.esperaArrastreMs);
  assert.equal(t.imgs.length, antes + 1);
  assert.equal(t.imgs.at(-1).getAttribute("src"), REC_TRAMO.ventanas[0].pasos[5].url);
  // La ventana 1 no tiene 1991: sin marca.
  t.r.cambiarParte(1);
  assert.equal(deslizador.getAttribute("max"), "5");
  assert.ok(!pasosDeVentana(REC_TRAMO, 1).some((p) => p.periodo === "1991"));
});

test("H862 CA4: ritmo calculado con los años, espera a la imagen, cierre fijo y «Repetir»; sin estado por vuelo", () => {
  assert.ok(VUELOS_REALES.length >= 15, "los periodos reales de FLIGHTS");
  const pausas = VUELOS_REALES.map((_, i) => pausaDelPaso(VUELOS_REALES, i, CONFIG.recorrido));
  assert.equal(pausas[0], 1800);
  assert.equal(pausas.at(-1), 3500);
  assert.equal(pausas[1], Math.min(2200, 900 + 120 * (1975 - 1956)), "1956 → 1975: salto largo, con tope");
  for (const [i, p] of pausas.entries()) {
    if (i === 0 || i === pausas.length - 1) continue;
    const salto = Math.max(0, anioDeInicio(VUELOS_REALES[i]) - anioDeInicio(VUELOS_REALES[i - 1]));
    assert.equal(p, Math.min(2200, 900 + 120 * salto), VUELOS_REALES[i]);
    assert.ok(p >= 900 && p <= 2200);
  }
  assert.deepEqual(RITMO, { pausaBaseMs: 900, porAnioMs: 120, topeMs: 2200, primeroMs: 1800, ultimoMs: 3500 });
  // Reproducción: nada cuenta hasta que la imagen carga o falla.
  const t = reproductor862(REC_TRAMO);
  assert.equal(t.r.estado().reproduciendo, true);
  assert.equal(t.reloj.pendientes.size, 0, "esperando la imagen");
  t.asentarActual("load");
  assert.equal([...t.reloj.pendientes.values()][0].ms, 1800);
  const boton = uno862(t.raiz, "pc-recorrido__reproducir");
  assert.equal(boton.getAttribute("aria-label"), "Pausar");
  for (let i = 1; i < 7; i++) {
    t.reloj.correr();
    assert.equal(t.r.estado().i, i);
    assert.equal(t.reloj.pendientes.size, 0, `paso ${i}: espera a la imagen`);
    if (i === 3) fallarImagen971(t); // una imagen que falla (tras reintentar) también cuenta
    else t.asentarActual("load");
    const cierre = uno862(t.raiz, "pc-recorrido__cierre");
    assert.equal(oculto862(cierre), i !== 6, "el cierre solo en el último paso");
  }
  assert.equal(uno862(t.raiz, "pc-recorrido__cierre").textContent, "Tramo revisado, por comprobar");
  assert.equal(t.reloj.correr(), 3500);
  assert.equal(t.r.estado().terminado, true);
  assert.equal(t.r.estado().i, 6, "se queda en el último fotograma");
  assert.equal(boton.getAttribute("aria-label"), "Repetir");
  assert.ok(t.anuncios.includes("Fin del recorrido"));
  // Repetir vuelve al primero y reproduce.
  boton.disparar("click");
  assert.equal(t.r.estado().i, 0);
  assert.equal(t.r.estado().reproduciendo, true);
  // Un indicio cierra con «Tramo por comprobar».
  const { col, f } = indicio862();
  const rec = fichaRecorrido(f.properties, col.properties, CONFIG);
  assert.equal(rec.tipoCierre, "indicio");
  assert.equal(reproductor862(rec).raiz.textContent.includes("Tramo por comprobar"), true);
  assert.equal(TR.cierre.indicio, CONFIG.capas.find((c) => c.id === "discrepancias").nombre);
  assert.equal(TR.cierre.tramo, CONFIG.capas.find((c) => c.id === "candidatos").nombre);
});

test("H862 CA5: el pie lleva la atribución y el aviso de fuente de ese vuelo; alt del vuelo", () => {
  const t = reproductor862(REC_TRAMO, { reducido: true });
  const pasos = pasosDeVentana(REC_TRAMO, 0);
  for (let i = 0; i < pasos.length; i++) {
    t.r.irA(i);
    const atrib = uno862(t.raiz, "pc-recorrido__atribucion");
    const aviso = uno862(t.raiz, "pc-recorrido__aviso-fuente");
    assert.equal(atrib.textContent, pasos[i].atribucion);
    assert.ok(atrib.textContent.startsWith("Obra derivada de "));
    assert.equal(oculto862(aviso), pasos[i].aviso === "");
    if (pasos[i].periodo === "1975") assert.equal(aviso.textContent, AVISO_IDEM);
    const img = t.imgs.find((x) => x.getAttribute("src") === pasos[i].url);
    assert.equal(img.getAttribute("alt"), pasos[i].alt);
    assert.equal(img.getAttribute("alt"), COL_862.properties.recorrido.vuelos[pasos[i].vuelo].texto_alternativo);
  }
  // También al saltar con el deslizador.
  const deslizador = hijos(t.raiz).find((n) => n.tagName === "input");
  deslizador.value = "1";
  deslizador.disparar("input");
  assert.equal(uno862(t.raiz, "pc-recorrido__atribucion").textContent, pasos[1].atribucion);
});

test("H862 CA6: fichaRecorrido es estricta y devuelve null ante cualquier forma inesperada", () => {
  const caso = (cambiar, col = COL_862) => {
    const c = copia(col);
    cambiar(c.properties, c.features[0].properties);
    return fichaRecorrido(c.features[0].properties, c.properties, CONFIG);
  };
  assert.ok(caso(() => {}) !== null);
  const v0 = (t) => t.recorrido.vuelos[0];
  assert.equal(caso((t) => (v0(t).plantilla_url = v0(t).plantilla_url.replace("{alto}", "1024"))), null, "sin {alto}");
  assert.equal(caso((t) => (v0(t).plantilla_url = v0(t).plantilla_url.replace("https://www.ign.es/wms/pnoa-historico", "https://ejemplo.org/wms"))), null, "servidor fuera de la lista");
  assert.equal(caso((t) => (v0(t).plantilla_url = v0(t).plantilla_url.replace("https://", "http://"))), null);
  assert.equal(caso((_, f) => (f.recorrido[0].encuadre = "459949,4438244,460461,4438756")), null, "encuadre sin %2C");
  assert.equal(caso((_, f) => (f.recorrido[0].encuadre = "459949%2C4438244%2C460461")), null, "tres números");
  assert.equal(caso((_, f) => (f.recorrido[0].encuadre = "4599.5%2C4438244%2C460461%2C4438756")), null);
  assert.equal(caso((_, f) => (f.recorrido[0].vuelos = [0, 2, 1])), null, "no crecientes");
  assert.equal(caso((_, f) => (f.recorrido[0].vuelos = [0, 0, 1])), null, "repetidos");
  assert.equal(caso((_, f) => (f.recorrido[0].vuelos = [0, 99])), null, "fuera de rango");
  assert.equal(caso((_, f) => (f.recorrido[0].vuelos = [0, 1.5])), null, "no enteros");
  assert.equal(caso((_, f) => f.recorrido.push({ encuadre: "1%2C2%2C3%2C4", vuelos: [0] })), null, "ventana sin imagenes_comparacion");
  assert.equal(caso((t) => (v0(t).atribucion = "Orto-AMS 1956-1957")), null, "sin «Obra derivada de »");
  for (const clave of ["estado", "nota", "usuario", "fecha"]) {
    assert.equal(caso((t) => (v0(t)[clave] = "x")), null, `clave ${clave} por vuelo`);
    assert.equal(caso((_, f) => (f.recorrido[0][clave] = "x")), null, `clave ${clave} por ventana`);
  }
  assert.equal(caso((t) => delete t.recorrido), null, "sin tabla");
  assert.equal(caso((_, f) => delete f.recorrido), null, "sin ventanas");
  // Indicio: solo con uno de los dos avisos aprobados, literal.
  const { col, f } = indicio862();
  assert.ok(fichaRecorrido(f.properties, col.properties, CONFIG) !== null);
  const g = copia(f.properties);
  g.imagenes_comparacion.aviso = `${g.imagenes_comparacion.aviso} `;
  assert.equal(fichaRecorrido(g, col.properties, CONFIG), null, "aviso no literal");
  const h = copia(f.properties);
  h.imagenes_comparacion.aviso = CONFIG.textos.revisionIndicios.avisoImagenes;
  assert.ok(fichaRecorrido(h, col.properties, CONFIG) !== null, "el aviso de un indicio revisado también vale");
  const dos = copia(f.properties);
  dos.recorrido.push(copia(dos.recorrido[0]));
  assert.equal(fichaRecorrido(dos, col.properties, CONFIG), null, "un indicio tiene 0 o 1 ventana");
  // El visor no compone el GetMap: la URL es la plantilla rellenada, nada más.
  const w = COL_862.features[0].properties.recorrido[0];
  const vuelo = COL_862.properties.recorrido.vuelos[w.vuelos[0]];
  assert.equal(REC_TRAMO.ventanas[0].pasos[0].url, vuelo.plantilla_url.replaceAll("{encuadre}", w.encuadre).replaceAll("{ancho}", "1024").replaceAll("{alto}", "1024"));
});

test("H862 CA7: varias ventanas: se reproduce la 0 y «Parte 1 de N» cambia conservando el año", () => {
  const t = reproductor862(REC_TRAMO, { reducido: true });
  const partes = uno862(t.raiz, "pc-recorrido__partes");
  assert.equal(oculto862(partes), false);
  assert.equal(uno862(t.raiz, "pc-recorrido__parte").textContent, "Parte 1 de 2");
  const [anterior, siguiente] = porClase862(partes, "pc-recorrido__parte-boton");
  assert.equal(anterior.getAttribute("aria-label"), "Parte anterior");
  assert.equal(siguiente.getAttribute("aria-label"), "Parte siguiente");
  assert.equal(t.r.estado().k, 0);
  t.r.irA(4); // 2009, que existe en la ventana 1
  siguiente.disparar("click");
  assert.equal(t.r.estado().k, 1);
  assert.equal(uno862(t.raiz, "pc-recorrido__parte").textContent, "Parte 2 de 2");
  assert.equal(uno862(t.raiz, "pc-recorrido__anio").textContent, "2009", "conserva el año");
  anterior.disparar("click");
  t.r.irA(2); // 1991, que no existe en la ventana 1
  siguiente.disparar("click");
  assert.equal(t.r.estado().i, 0, "si no existe, el primero");
  // Indicio (una ventana): sin selector.
  const { col, f } = indicio862();
  const u = reproductor862(fichaRecorrido(f.properties, col.properties, CONFIG), { reducido: true });
  assert.equal(oculto862(uno862(u.raiz, "pc-recorrido__partes")), true);
});

test("H862 CA8: el aviso literal del indicio queda a la vista durante toda la reproducción", () => {
  const { col, f } = indicio862();
  const rec = fichaRecorrido(f.properties, col.properties, CONFIG);
  const t = reproductor862(rec);
  const aviso = uno862(t.raiz, "pc-recorrido__aviso");
  assert.equal(aviso.textContent, CONFIG.textos.avisoImagenesLimitadas);
  for (let i = 0; i < 5; i++) {
    assert.equal(oculto862(aviso), false, `paso ${i}`);
    t.asentarActual();
    t.reloj.correr();
  }
  assert.equal(oculto862(aviso), false);
  // Va fuera de la tarjeta y del pie (franja propia), antes de ellos.
  const orden = t.raiz.children.map((n) => clases862(n).find((c) => c.startsWith("pc-recorrido__")));
  assert.deepEqual(orden, ["pc-recorrido__cabecera", "pc-recorrido__escena", "pc-recorrido__aviso", "pc-recorrido__pie", "pc-recorrido__tarjeta"]);
  // Un tramo a verificar no lleva franja.
  assert.equal(oculto862(uno862(reproductor862(REC_TRAMO).raiz, "pc-recorrido__aviso")), true);
});

test("H862 CA9: con movimiento reducido abre pausado en el primer vuelo y sin fundido", () => {
  const t = reproductor862(REC_TRAMO, { reducido: true });
  assert.equal(t.r.estado().reproduciendo, false);
  assert.equal(t.r.estado().i, 0);
  t.asentarActual();
  assert.equal(t.reloj.pendientes.size, 0, "nada avanza solo");
  assert.ok(!clases862(t.imgs[0]).includes("pc-recorrido__img--entra"), "sin fundido");
  const boton = uno862(t.raiz, "pc-recorrido__reproducir");
  assert.equal(boton.getAttribute("aria-label"), "Reproducir");
  t.r.tecla({ key: "ArrowRight", target: t.raiz });
  assert.equal(t.r.estado().i, 1, "avanza a mano");
  boton.disparar("click");
  assert.equal(t.r.estado().reproduciendo, true, "Reproducir sigue a petición");
  // Sin movimiento reducido, la imagen entra con fundido.
  const u = reproductor862(REC_TRAMO);
  u.asentarActual();
  assert.ok(clases862(u.imgs[0]).includes("pc-recorrido__img--entra"));
});

test("H862 CA10: controles nativos con nombre, teclado, foco, anuncios y Escape antes que la ficha", async () => {
  const t = reproductor862(REC_TRAMO);
  assert.equal(t.raiz.getAttribute("aria-label"), "Recorrido por los vuelos de este tramo");
  assert.equal(t.raiz.getAttribute("hidden"), null);
  const botones = hijos(t.raiz).filter((n) => n.tagName === "button");
  for (const b of botones) {
    assert.equal(b.getAttribute("type"), "button");
    const nombre = b.getAttribute("aria-label") ?? b.textContent;
    assert.ok(nombre !== "", "con nombre");
    // Con texto visible, el nombre es ese texto (sin aria-label que lo contradiga).
    if (b.textContent !== "") assert.equal(b.getAttribute("aria-label"), null, b.textContent);
    assert.ok(clases862(b).includes("pc-boton"), "objetivo de --tap");
  }
  assert.deepEqual(
    botones.map((b) => b.getAttribute("aria-label") ?? b.textContent),
    ["Parte anterior", "Parte siguiente", "Ocultar trazo", "Cerrar recorrido", "Pausar", "Vuelo anterior", "Vuelo siguiente"],
  );
  const trazo = botones[2];
  assert.equal(trazo.getAttribute("aria-pressed"), "false");
  trazo.disparar("click");
  assert.equal(trazo.getAttribute("aria-pressed"), "true");
  assert.equal(oculto862(uno862(t.raiz, "pc-recorrido__trazo")), true);
  const deslizador = hijos(t.raiz).find((n) => n.tagName === "input");
  assert.equal(deslizador.getAttribute("aria-label"), "Vuelo");
  assert.equal(deslizador.getAttribute("aria-valuetext"), "1956-1957, vuelo 1 de 7");
  assert.equal(t.doc.activo, botones[4], "el foco entra en reproducir/pausar");
  assert.deepEqual(t.anuncios, ["Recorrido abierto"]);
  // Espacio fuera de un botón: pausa y anuncia; no se anuncia cada paso.
  t.asentarActual();
  t.r.tecla({ key: " ", target: t.raiz, preventDefault() {} });
  assert.equal(t.r.estado().reproduciendo, false);
  assert.deepEqual(t.anuncios, ["Recorrido abierto", "Pausado en 1956-1957"]);
  t.r.tecla({ key: "ArrowRight", target: t.raiz, preventDefault() {} });
  t.r.tecla({ key: "End", target: t.raiz, preventDefault() {} });
  assert.equal(t.r.estado().i, 6);
  t.r.tecla({ key: "Home", target: t.raiz, preventDefault() {} });
  assert.equal(t.r.estado().i, 0);
  assert.equal(t.r.tecla({ key: "ArrowRight", target: deslizador }), false, "en el deslizador manda el control nativo");
  assert.equal(t.r.tecla({ key: " ", target: botones[4] }), false, "en un botón, Espacio lo pulsa el navegador");
  assert.deepEqual(t.anuncios, ["Recorrido abierto", "Pausado en 1956-1957"], "los pasos no se anuncian");
  assert.equal(t.inerte.getAttribute("inert"), "", "lo demás queda inerte (el dock)");
  t.r.cerrar();
  assert.equal(t.anuncios.at(-1), "Has salido del recorrido");
  assert.equal(t.inerte.getAttribute("inert"), null);
  assert.equal(t.raiz.getAttribute("hidden"), "");
  assert.equal(t.cerrados(), 1);
  // Escape: el controlador cierra antes el reproductor y la ficha sigue abierta.
  const c = await controlador862({ historia: true });
  assert.equal(c.ctl.cerrarRecorrido(), true);
  assert.equal(c.doc.elementos.ficha.getAttribute("hidden"), null, "la ficha sigue abierta");
  // El foco vuelve al botón de la ficha (o a la ficha si se abrió por enlace).
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  let enfocado = null;
  doc.elementos.ficha.focus = () => (enfocado = "ficha");
  vista.abrirFicha({ tipo: "candidato", capaId: "candidatos", id: TRAMO_862.id, nombreCapa: "Tramo por comprobar", ficha: fichaIndicio(TRAMO_862.properties, CONFIG), comparacion: null, recorrido: true });
  const b = porClase862(doc.elementos["ficha-cuerpo"], "pc-ficha__recorrido")[0];
  b.focus = () => (enfocado = "boton");
  vista.enfocarTrasRecorrido(false);
  assert.equal(enfocado, "boton");
  vista.enfocarTrasRecorrido(true);
  assert.equal(enfocado, "ficha");
});

test("H862 CA11: como mucho dos imágenes a la vez, solo de la lista blanca, y cerrar cancela", () => {
  const t = reproductor862(REC_TRAMO);
  const maximo = () => t.pendientesImg().length;
  let pico = maximo();
  for (let i = 0; i < 6; i++) {
    t.asentarActual();
    pico = Math.max(pico, maximo());
    t.reloj.correr();
    pico = Math.max(pico, maximo());
  }
  assert.ok(pico <= 2, `pico ${pico}`);
  // Arrastrar el deslizador: el año cambia sin pedir; al detenerse, una petición.
  const deslizador = hijos(t.raiz).find((n) => n.tagName === "input");
  const antes = t.imgs.filter((x) => x.pedidas.length > 0).length;
  for (const v of ["0", "1", "2", "3", "2", "1"]) {
    deslizador.value = v;
    deslizador.disparar("input");
  }
  assert.equal(t.imgs.filter((x) => x.pedidas.length > 0).length, antes, "nada mientras se arrastra");
  t.reloj.correr();
  assert.ok(t.pendientesImg().length <= 2);
  const todas = t.imgs.flatMap((x) => x.pedidas);
  for (const u of todas) assert.match(u, /^https:\/\/(www\.ign\.es\/wms\/pnoa-historico\?|idem\.comunidad\.madrid\/)/);
  assert.ok(todas.length <= REC_TRAMO.ventanas[0].pasos.length + 2, `${todas.length} peticiones`);
  // Cerrar cancela las pendientes (sin `src`).
  assert.ok(t.pendientesImg().length >= 1);
  t.r.cerrar();
  assert.equal(t.pendientesImg().length, 0);
  assert.equal(t.reloj.pendientes.size, 0, "ningún temporizador vivo");
});

test("H862 CA14: historia=1 no llega a la medición", () => {
  const { eventoDeEstado } = medicionMod;
  const base = { municipio: "28043", tramo: TRAMO_862.id };
  assert.equal(eventoDeEstado({ ...base, historia: true }), eventoDeEstado(base));
  assert.equal(eventoDeEstado({ ...base, historia: true, modo: "ruta" }), `ficha-${TRAMO_862.id}`);
});

test("H862 CA15: el reproductor se abre con un recorrido validado, sin ficha ni enlace", () => {
  // Sin controlador, sin vista de la ficha y sin enlace: solo el recorrido y sus dependencias.
  const t = reproductor862(REC_TRAMO, { reducido: true });
  assert.equal(t.r.estaAbierto(), true);
  assert.equal(uno862(t.raiz, "pc-recorrido__anio").textContent, "1956-1957");
  t.r.cerrar();
  assert.equal(t.r.estaAbierto(), false);
});

// --- historia #865: modo Ruta (vía pecuaria con nombre y cinta de tramos) ---------------------
// Los nombres empiezan por "H865 CA<n>:" o "unidad: H865" para filtrarlos desde
// tests/acceptance/test_historia_865.py. Escenario sintético: dos municipios (A y B), una vía con
// eje que cruza los dos, una sin eje y una con eje y sin indicios.

const cintaMod = await importar("cinta.js");
const { crearVistaRuta } = await importar("vista-cinta.js");
const R_A = { ine: "99101", nombre: "Sintético Ruta A", bbox: [-3.5, 40.0, -3.4, 40.1] };
const R_B = { ine: "99102", nombre: "Sintético Ruta B", bbox: [-3.4, 40.0, -3.3, 40.1] };
const R_C = { ine: "99103", nombre: "Sintético Ruta C", bbox: [-3.0, 41.0, -2.9, 41.1] };
const VIA_EJE = "vp-9910101";
const VIA_SIN_EJE = "vp-9910102";
const VIA_SIN_INDICIOS = "vp-9910103";
const ID1 = "a1a1a1a1a1a1a1a1";
const ID2 = "b2b2b2b2b2b2b2b2";
const ID3 = "c3c3c3c3c3c3c3c3";
const ID4 = "d4d4d4d4d4d4d4d4";
const trozo = (municipio, id) => ({ municipio, id, astilla: false });
const VIAS_865 = {
  metodo: CONFIG.fichaVia.metodo,
  aviso: "cartografía informativa, no deslinde",
  vias: [
    { id: VIA_EJE, codigo_via: "9910101", nombre: "Vereda sintética del Norte", tipo: "Vereda", longitud_eje_m: 5000, municipios: [R_A.ine, R_B.ine], trozos: [trozo(R_A.ine, "9910101"), trozo(R_B.ine, "9910101")] },
    { id: VIA_SIN_EJE, codigo_via: "9910102", nombre: "Cañada sintética Sin Eje", tipo: "Cañada", longitud_eje_m: null, municipios: [R_A.ine], trozos: [trozo(R_A.ine, "9910102")] },
    { id: VIA_SIN_INDICIOS, codigo_via: "9910103", nombre: "Colada sintética Abierta", tipo: "Colada", longitud_eje_m: 1200, municipios: [R_B.ine], trozos: [trozo(R_B.ine, "9910103")] },
    { id: "vp-9910104", codigo_via: "9910104", nombre: "Ánade sintético fuera", tipo: "Cordel", longitud_eje_m: 900, municipios: ["99999"], trozos: [] },
  ],
};
const lineaR = (id, x, props) => ({ type: "Feature", id, properties: props, geometry: { type: "LineString", coordinates: [[x, 40.05], [x + 0.01, 40.05]] } });
const viaR = (id, x) => ({ type: "Feature", id, properties: { nombre: "sintética" }, geometry: { type: "Polygon", coordinates: [[[x, 40.05], [x + 0.01, 40.05], [x + 0.01, 40.06], [x, 40.05]]] } });
const tramoR = (via, ini, fin, extra = {}) => ({ via, estado: "con_eje", km_inicio: ini, km_fin: fin, muy_corto: false, aviso: CONFIG.textos.ruta.avisoKm, rotulo: "km sintético", ...extra });
const DISC_865 = {
  [R_A.ine]: [
    lineaR(ID1, -3.45, propsIndicio({ tramo: tramoR(VIA_EJE, 1.0, 1.5) })),
    lineaR(ID2, -3.44, propsIndicio({ tramo: { via: VIA_SIN_EJE, estado: "sin_eje", motivo: "sin_eje_no_ordenable" } })),
  ],
  [R_B.ine]: [
    lineaR(ID3, -3.35, propsIndicio({ tramo: tramoR(VIA_EJE, 3.0, 3.001, { muy_corto: true }) })),
    lineaR(ID1, -3.4, propsIndicio({ tramo: tramoR(VIA_EJE, 1.0, 1.5) })), // el mismo tramo, en la linde
  ],
  [R_C.ine]: [lineaR(ID4, -2.95, propsIndicio({ tramo: tramoR("vp-9910199", 0.1, 0.2) }))],
};
const INDICE_865 = {
  municipios: [R_A, R_B, R_C].map((m) => ({
    ...m,
    capas: { vias_pecuarias: `vias_pecuarias/${m.ine}.geojson`, camino_actual: `camino_actual/${m.ine}.geojson`, discrepancias: `discrepancias/${m.ine}.geojson`, candidatos: `candidatos/${m.ine}.geojson` },
  })),
};
function cargador865(vias = VIAS_865) {
  const pedidas = [];
  const cargar = async (ruta) => {
    const rel = ruta.replace(/^datos\//, "");
    pedidas.push(rel);
    if (rel === "indice.json") return INDICE_865;
    if (rel === "vias.json") return vias;
    if (rel === "cobertura.geojson") return { type: "FeatureCollection", features: [] };
    if (rel.startsWith("kit/") || rel.startsWith("inventario")) throw new Error("HTTP 404");
    const ine = rel.match(/(\d{5})\.geojson$/)?.[1];
    if (rel.startsWith("vias_pecuarias/")) {
      const ids = VIAS_865.vias.flatMap((v) => v.trozos.filter((t) => t.municipio === ine).map((t) => t.id));
      return { type: "FeatureCollection", features: ids.map((id, i) => viaR(id, -3.5 + i * 0.02)) };
    }
    if (rel.startsWith("discrepancias/")) return { type: "FeatureCollection", features: DISC_865[ine] ?? [] };
    return { type: "FeatureCollection", features: [] };
  };
  return { cargar, pedidas };
}
const TEXTOS_RUTA_865 = Object.freeze({ ...CONFIG.textos.ruta, cargando: CONFIG.textos.cargando, error: CONFIG.textos.errorCapa, sinSituar: null, sinSituarUno: null, sinResultados: null });

// #1108: el estado de los caminos nace apagado; salvo `encendido: false`, se enciende para ver la cinta.
async function conRuta({ enlace = {}, textos = TEXTOS_RUTA_865, encendido = true, ejes = false, ejesRotos = false, ejesJson = null, contactos = false, vias = VIAS_865 } = {}) {
  const { cargar: base, pedidas } = cargador865(vias);
  // #1150: `ejes.json` sintético, solo si el test lo pide.
  const cargar = async (ruta) => {
    if (!ruta.endsWith("ejes.json")) return base(ruta);
    pedidas.push(ruta);
    if (ejesRotos) throw new Error("404");
    return ejesJson ?? EJES_1150;
  };
  const conEjes = ejes || ejesRotos || contactos;
  const mapa = crearMapaDoble();
  mapa.ponerPaleta = (p) => (mapa.r.paletas = [...(mapa.r.paletas ?? []), p]);
  mapa.ponerEtiquetas = (e) => (mapa.r.etiquetas = e);
  mapa.encuadreActual = () => null;
  mapa.resaltarVia = (capaId, ids, opciones = {}) => {
    mapa.r.vias = [...(mapa.r.vias ?? []), [capaId, [...ids], opciones.encuadrar !== false]];
    return true;
  };
  const vista = crearVistaDoble();
  Object.assign(vista, { anuncios: [], anunciar: (t) => vista.anuncios.push(t) });
  const ruta = { modelos: [], marcas: [] };
  ruta.vista = { poner: (m) => ruta.modelos.push(m), marcar: (id) => ruta.marcas.push(id) };
  const enlaces = [];
  const config = { ...CONFIG, zona: Object.freeze({ ...CONFIG.zona, zoomMinimo: null }) };
  const ctl = crearControlador({
    mapa, cargarJson: cargar, vista, config, modos: modosDe(MODOS),
    ruta: { tramosDeCinta: cintaMod.tramosDeCinta, longitudKm: cintaMod.longitudKm, vista: ruta.vista, textos },
    ejes: conEjes
      ? {
          validar: ejeMod.validarEjes,
          extremos: ejeMod.extremosDeVia,
          rotulo: (e) => ejeMod.rotuloDeExtremo(e, T1150),
          // #1151: solo si el test lo pide (con la marca de los textos).
          contactos: contactos
            ? { validar: ejeMod.validarContactos, punto: ejeMod.puntoEnKm, central: ejeMod.kmCentral, rotulo: (c, eje, nombre, fuera) => ejeMod.rotuloDeContacto(c, eje, nombre, fuera, configMod.RECORRE_CONTACTOS_TEXTOS) }
            : null,
        }
      : null,
    alCambiarEnlace: (e) => enlaces.push(e),
  });
  await ctl.iniciar(enlace);
  if (encendido) ctl.cambiarCapa("discrepancias", true);
  await esperar();
  return { mapa, vista, ctl, enlaces, ruta, pedidas, ultimo: () => ruta.modelos.at(-1) };
}
const esperar = () => new Promise((r) => setTimeout(r, 0));

test("unidad: H865 tramosDeCinta ordena, funde solapes, rellena huecos y aparta lo que no se sitúa", () => {
  const { tramosDeCinta, longitudKm } = cintaMod;
  const via = { id: "vp-1", longitud_eje_m: 5000 };
  const f = (id, tramo) => ({ id, properties: { tramo, etiqueta: "rótulo" } });
  const r = tramosDeCinta(via, [
    f("b", { via: "vp-1", estado: "con_eje", km_inicio: 3, km_fin: 3.5 }),
    f("a", { via: "vp-1", estado: "con_eje", km_inicio: 1, km_fin: 2, muy_corto: false }),
    f("c", { via: "vp-1", estado: "con_eje", km_inicio: 1.8, km_fin: 2.4 }), // se solapa con a
    f("a", { via: "vp-1", estado: "con_eje", km_inicio: 1, km_fin: 2 }), // repetido
    f("d", { via: "vp-1", estado: "sin_eje" }),
    f("e", { via: "vp-1", estado: "con_eje", km_inicio: 6, km_fin: 7 }), // fuera del eje
    f("g", { via: "vp-1", estado: "con_eje", km_inicio: Number.NaN, km_fin: 1 }),
    f("h", { via: "vp-2", estado: "con_eje", km_inicio: 1, km_fin: 2 }), // otra vía
  ]);
  assert.equal(r.sinEje, false);
  assert.equal(r.longitudKm, 5);
  assert.deepEqual(r.tramos.map((t) => [t.tipo, t.kmInicio, t.kmFin, t.ids]), [
    ["sin_indicio", 0, 1, []],
    ["indicio", 1, 2.4, ["a", "c"]],
    ["sin_indicio", 2.4, 3, []],
    ["indicio", 3, 3.5, ["b"]],
    ["sin_indicio", 3.5, 5, []],
  ]);
  assert.deepEqual(r.sinSituar.map((s) => s.id), ["d", "e", "g"]);
  // Continuidad: de 0 a la longitud sin huecos ni solapes.
  r.tramos.forEach((t, i) => assert.equal(t.kmInicio, i === 0 ? 0 : r.tramos[i - 1].kmFin));
  // Sin indicios: toda gris. Sin eje: ninguna cinta y todo sin situar.
  assert.deepEqual(tramosDeCinta(via, []).tramos.map((t) => [t.tipo, t.kmInicio, t.kmFin]), [["sin_indicio", 0, 5]]);
  const sinEje = tramosDeCinta({ id: "vp-1", longitud_eje_m: null }, [f("a", { via: "vp-1", estado: "con_eje", km_inicio: 1, km_fin: 2 })]);
  assert.deepEqual([sinEje.sinEje, sinEje.tramos, sinEje.sinSituar.map((s) => s.id)], [true, [], ["a"]]);
  assert.equal(longitudKm({ longitud_eje_m: 0 }), null);
  assert.equal(longitudKm({ longitud_eje_m: "5000" }), null);
  // Un hueco de menos de 10 m no se pinta gris.
  const pegados = tramosDeCinta(via, [f("a", { via: "vp-1", estado: "con_eje", km_inicio: 0.005, km_fin: 1 }), f("b", { via: "vp-1", estado: "con_eje", km_inicio: 1.004, km_fin: 4.995 })]);
  assert.deepEqual(pegados.tramos.map((t) => [t.tipo, t.kmInicio, t.kmFin]), [["indicio", 0, 1], ["indicio", 1, 5]]);
});

test("unidad: H865 posicion, cajaDeTramo con mínimo tocable y marcas de km", () => {
  const { posicion, cajaDeTramo, marcasKm, textoDeTramo, intervaloKm } = cintaMod;
  assert.equal(posicion(0, 5, 300), 0);
  assert.equal(posicion(2.5, 5, 300), 150);
  assert.equal(posicion(9, 5, 300), 300);
  assert.equal(posicion(1, 0, 300), 0);
  const ancho = cajaDeTramo({ tipo: "indicio", kmInicio: 1, kmFin: 2 }, 5, 300);
  assert.deepEqual(ancho, { x: 60, ancho: 60, ampliada: false });
  const corto = cajaDeTramo({ tipo: "indicio", kmInicio: 2.5, kmFin: 2.501 }, 5, 300);
  assert.equal(corto.ancho, 8);
  assert.equal(corto.ampliada, true);
  assert.ok(Math.abs(corto.x + 4 - 150.03) < 0.1, "centrado en su posición");
  assert.deepEqual(cajaDeTramo({ tipo: "indicio", kmInicio: 0, kmFin: 0 }, 5, 300).x, 0, "no se sale por la izquierda");
  assert.equal(cajaDeTramo({ tipo: "indicio", kmInicio: 5, kmFin: 5 }, 5, 300).x, 292, "ni por la derecha");
  assert.equal(cajaDeTramo({ tipo: "sin_indicio", kmInicio: 2.5, kmFin: 2.501 }, 5, 300).ampliada, false, "el gris no se amplía");
  assert.deepEqual(marcasKm(7.0085).map((m) => m.km), [0, 2, 4, 7.0085], "sin el 6: la última marca interior deja sitio al final");
  assert.deepEqual(marcasKm(1.85).map((m) => m.km), [0, 0.5, 1, 1.5, 1.85]);
  assert.equal(marcasKm(1.85).at(-1).final, true);
  assert.deepEqual(marcasKm(0), []);
  assert.equal(intervaloKm(2.1, 2.8), "2,1–2,8");
  assert.equal(intervaloKm(2.115, 2.12), "2,115–2,120");
  const textos = CONFIG.textos.ruta;
  assert.equal(textoDeTramo({ tipo: "indicio", kmInicio: 2.1, kmFin: 2.8 }, textos), "km 2,1–2,8: tramo por comprobar");
  assert.equal(textoDeTramo({ tipo: "sin_indicio", kmInicio: 0, kmFin: 2.1 }, textos), "km 0,0–2,1: sin marcas automáticas en las fuentes consultadas");
});

test("H865 CA1: la barra lleva Ruta tras Caminos; ?modo=ruta la abre; Caminos sigue por defecto", async () => {
  // #1126 (ADR 0181): Ruta es hoy la pestaña Recorre, tras Conoce; `?modo=ruta` la abre por `normalizarEnlace`.
  assert.deepEqual(MODOS.map((m) => [m.id, m.nombre]), [["conoce", "Conoce"], ["recorre", "Recorre"], ["cuida", "Cuida"]]);
  assert.equal(MODO_POR_DEFECTO, "conoce");
  const { vista, ctl } = await conModos({ elegir: false });
  assert.deepEqual(vista.modos.map((m) => m.nombre), ["Conoce", "Recorre", "Cuida"]);
  assert.equal(ctl.estado.modo, "conoce");
  assert.equal(normalizarEnlace(leerEnlace("?modo=ruta")).modo, "recorre");
  const { ctl: abierto } = await conModos({ enlace: { modo: "recorre" }, elegir: false });
  assert.equal(abierto.estado.modo, "recorre");
  const { ctl: raro } = await conModos({ enlace: { modo: "rutas" }, elegir: false });
  assert.equal(raro.estado.modo, "conoce");
  // Botón de 44 × 44 px con aria-pressed (vista real).
  const doc = documentoFalso();
  doc.elementos.modos = new ElementoFalso("div");
  crearVista(doc, CONFIG.textos).ponerModos(MODOS.map((m) => ({ id: m.id, nombre: m.nombre })), "recorre");
  assert.deepEqual(doc.elementos.modos.children.map((b) => [b.textContent, b.getAttribute("aria-pressed")]), [["Conoce", "false"], ["Recorre", "true"], ["Cuida", "false"]]);
});

test("H865 CA2: sin vía, la tarjeta ofrece las vías con eje por nombre, con municipio y tipo, y ninguna cinta", async () => {
  const { ultimo, ctl, mapa } = await conRuta({ enlace: { modo: "recorre" } });
  const m = ultimo();
  assert.equal(m.elegida, null);
  assert.deepEqual(m.lista.map((v) => [v.id, v.nombre, v.tipo, v.municipios]), [
    [VIA_SIN_INDICIOS, "Colada sintética Abierta", "Colada", [R_B.nombre]],
    [VIA_EJE, "Vereda sintética del Norte", "Vereda", [R_A.nombre, R_B.nombre]],
  ], "solo con eje y con algún municipio con datos, por nombre");
  assert.equal(ctl.estado.capas.vias_pecuarias.visible, true);
  assert.ok(mapa.r.anadidas.some((a) => a.id === "vias_pecuarias"), "las vías pecuarias se ven en el mapa");
  // En otro modo no hay tarjeta.
  ctl.elegirModo("conoce");
  assert.equal(ultimo(), null);
});

test("H865 CA3: elegir una vía carga sus municipios, la resalta, atenúa el resto y escribe ?modo=ruta&via=", async () => {
  const r = await conRuta({ enlace: { modo: "recorre" } });
  assert.equal(await r.ctl.elegirVia(VIA_EJE), true);
  await esperar();
  assert.ok(r.pedidas.includes(`discrepancias/${R_A.ine}.geojson`) && r.pedidas.includes(`discrepancias/${R_B.ine}.geojson`), "los dos municipios de la vía");
  assert.ok(!r.pedidas.includes(`discrepancias/${R_C.ine}.geojson`), "y ninguno más");
  assert.deepEqual(r.mapa.r.vias.at(-1).slice(0, 2), ["vias_pecuarias", [`${R_A.ine}:9910101`, `${R_B.ine}:9910101`]]);
  const atenuarVias = r.mapa.r.reestiladas.filter((x) => x.id === "vias_pecuarias").at(-1).atenuar;
  assert.equal(atenuarVias({ id: `${R_A.ine}:9910102` }), true, "las demás vías, atenuadas");
  assert.equal(atenuarVias({ id: `${R_B.ine}:9910101` }), false);
  assert.deepEqual(r.enlaces.at(-1), { municipio: null, tramo: null, modo: "recorre", via: VIA_EJE });
  assert.equal(escribirEnlace(r.enlaces.at(-1)), `?modo=recorre&via=${VIA_EJE}`);
  assert.deepEqual(r.vista.anuncios.at(-1), "Vereda sintética del Norte");
  const m = r.ultimo();
  assert.equal(m.elegida.id, VIA_EJE);
  assert.equal(m.elegida.cargando, false);
  // Los indicios de otra vía se atenúan, los de esta no (aunque sean del otro municipio).
  const atenuarInd = r.mapa.r.reestiladas.filter((x) => x.id === "discrepancias").at(-1).atenuar;
  assert.equal(atenuarInd({ id: `${R_A.ine}:${ID2}` }), true);
  assert.equal(atenuarInd({ id: `${R_B.ine}:${ID3}` }), false);
  // Abrir el enlace restaura la vía; una desconocida o fuera de Ruta se ignora.
  const restaurado = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  assert.equal(restaurado.ctl.estado.via, VIA_EJE);
  assert.equal(restaurado.ultimo().elegida.id, VIA_EJE);
  const desconocida = await conRuta({ enlace: leerEnlace("?modo=recorre&via=vp-9999999") });
  assert.equal(desconocida.ctl.estado.via, null);
  assert.equal(desconocida.ultimo().elegida, null);
  // #1126: `leerEnlace` lee `via` siempre; `normalizarEnlace` solo la conserva en Recorre.
  assert.deepEqual(normalizarEnlace(leerEnlace(`?modo=caminos&via=${VIA_EJE}`)), { municipio: null, tramo: null, modo: null });
  // Un `?via=` sin `modo=ruta` se ignora: los enlaces por municipio y trozo de #530 no cambian.
  assert.deepEqual(normalizarEnlace(leerEnlace(`?via=${VIA_EJE}`)), { municipio: null, tramo: null, modo: null });
  assert.deepEqual(normalizarEnlace(leerEnlace(`?municipio=28013&tramo=2801301&via=${VIA_EJE}`)), { municipio: "28013", tramo: "2801301", modo: null });
  assert.deepEqual(leerEnlace("?modo=ruta&via=vp-<x>"), { municipio: null, tramo: null, modo: "ruta" });
  assert.equal(leerEnlace("?modo=ruta&via=vp-2805201-1").via, "vp-2805201-1");
  assert.equal(escribirEnlace({ modo: "cuida", via: VIA_EJE }), "?modo=cuida", "via solo con Recorre");
  // Pulsar en el mapa otra vía la elige; pulsar la elegida abre su ficha.
  const pulsada = await conRuta({ enlace: { modo: "recorre" } });
  const capaVias = pulsada.mapa.r.anadidas.filter((a) => a.id === "vias_pecuarias").at(-1);
  capaVias.opciones.alPulsar({}, `${R_A.ine}:9910101`);
  await esperar();
  await esperar();
  assert.equal(pulsada.ctl.estado.via, VIA_EJE);
  assert.equal(pulsada.vista.ficha, null, "la primera pulsación elige, no abre ficha");
  capaVias.opciones.alPulsar({}, `${R_A.ine}:9910101`);
  assert.notEqual(pulsada.vista.ficha, null, "la segunda abre la ficha de siempre");
  // Al cambiar de modo, la vía se suelta y nada queda resaltado.
  pulsada.ctl.elegirModo("conoce");
  assert.equal(pulsada.ctl.estado.via, null);
  assert.equal(pulsada.mapa.r.reestiladas.filter((x) => x.id === "vias_pecuarias").at(-1).atenuar, null);
});

test("H865 CA4: una sola cinta de 0 a la longitud del eje, los indicios en su km y los muy cortos marcados", async () => {
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  const e = r.ultimo().elegida;
  assert.equal(e.longitudKm, 5);
  assert.deepEqual(e.tramos.map((t) => [t.tipo, t.kmInicio, t.kmFin, t.muyCorto]), [
    ["sin_indicio", 0, 1, false],
    ["indicio", 1, 1.5, false],
    ["sin_indicio", 1.5, 3, false],
    ["indicio", 3, 3.001, true],
    ["sin_indicio", 3.001, 5, false],
  ], "el tramo de la linde cuenta una vez");
  // Vista: lista con los tramos, nombre y tipo encima, botón mínimo de 8 px para el corto.
  const { doc, vr, acciones } = vistaRutaFalsa();
  vr.poner(r.ultimo());
  const pista = buscar(doc.raiz, (n) => n.className === "pc-cinta__pista");
  assert.equal(pista.getAttribute("role"), "list");
  assert.equal(pista.getAttribute("aria-label"), "Vereda sintética del Norte");
  assert.match(buscar(doc.raiz, (n) => n.className === "pc-ruta__meta").textContent, /^Vereda · Sintético Ruta A, Sintético Ruta B · 5,0 km$/);
  const items = pista.children;
  assert.equal(items.length, 5);
  assert.equal(items[3].getAttribute("data-muy-corto"), "");
  assert.equal(items[3].style.width, "8.0px");
  assert.equal(items[3].getAttribute("data-ampliado"), "");
  assert.equal(items[1].style.left, "60.0px");
  assert.equal(items[1].style.width, "30.0px");
  assert.ok(acciones);
});

function buscar(nodo, f) {
  if (f(nodo)) return nodo;
  for (const h of nodo.children ?? []) {
    const x = buscar(h, f);
    if (x) return x;
  }
  return null;
}
const todos = (nodo, f) => [...(f(nodo) ? [nodo] : []), ...(nodo.children ?? []).flatMap((h) => todos(h, f))];
function vistaRutaFalsa(textos = TEXTOS_RUTA_865) {
  const doc = documentoFalso();
  const crearConEstilo = doc.createElement;
  doc.createElement = (tag) => Object.assign(crearConEstilo(tag), { style: {}, clientWidth: 300 });
  doc.raiz = doc.createElement("section");
  doc.body = doc.createElement("body");
  const acciones = { elegidas: [], abiertos: [] };
  const vr = crearVistaRuta({
    documento: doc,
    raiz: doc.raiz,
    textos,
    logica: cintaMod,
    acciones: { alElegirVia: (id) => acciones.elegidas.push(id), alAbrirIndicio: (id) => acciones.abiertos.push(id) },
  });
  return { doc, vr, acciones };
}

test("H865 CA5: un tramo ámbar abre la ficha de siempre y queda marcado; uno gris no abre nada", async () => {
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  const { doc, vr, acciones } = vistaRutaFalsa();
  vr.poner(r.ultimo());
  const pista = buscar(doc.raiz, (n) => n.className === "pc-cinta__pista");
  const boton = buscar(pista.children[1], (n) => n.tagName === "button");
  assert.equal(boton.getAttribute("type"), "button", "botón nativo: Intro y Espacio lo activan");
  boton.disparar("click");
  assert.deepEqual(acciones.abiertos, [`${R_A.ine}:${ID1}`]);
  assert.equal(buscar(pista.children[0], (n) => n.tagName === "button"), null, "el gris no es interactivo");
  // Controlador: centra el indicio y abre su ficha de siempre; la cinta lo marca.
  assert.equal(r.ctl.abrirIndicioDeRuta(`${R_A.ine}:${ID1}`), true);
  assert.notEqual(r.vista.ficha, null);
  assert.deepEqual(r.mapa.r.encuadresRasgo.at(-1), ["discrepancias", `${R_A.ine}:${ID1}`]);
  assert.deepEqual(r.mapa.r.selecciones.at(-1), ["discrepancias", `${R_A.ine}:${ID1}`]);
  assert.equal(r.ruta.marcas.at(-1), `${R_A.ine}:${ID1}`);
  assert.deepEqual(r.enlaces.at(-1), { municipio: R_A.ine, tramo: ID1, modo: "recorre", via: VIA_EJE });
  vr.marcar(`${R_A.ine}:${ID1}`);
  assert.equal(boton.getAttribute("aria-pressed"), "true");
  // La ficha es la misma que desde el mapa.
  const desdeMapa = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  const capa = desdeMapa.mapa.r.anadidas.filter((a) => a.id === "discrepancias").at(-1);
  const f = capa.geojson.features.find((x) => x.id === `${R_A.ine}:${ID1}`);
  capa.opciones.alPulsar(f.properties, f.id);
  assert.deepEqual(plano(desdeMapa.vista.ficha), plano(r.vista.ficha));
  r.ctl.cerrarFicha();
  assert.equal(r.ruta.marcas.at(-1), null);
});

test("H865 CA6: la cinta es una lista con el texto de cada tramo, el aviso de km y la nota fija", async () => {
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  const { doc, vr } = vistaRutaFalsa();
  vr.poner(r.ultimo());
  const pista = buscar(doc.raiz, (n) => n.className === "pc-cinta__pista");
  assert.deepEqual(pista.children.map((li) => li.textContent), [
    "km 0,0–1,0: sin marcas automáticas en las fuentes consultadas",
    "km 1,0–1,5: tramo por comprobar",
    "km 1,5–3,0: sin marcas automáticas en las fuentes consultadas",
    "km 3,000–3,001: tramo por comprobar",
    "km 3,0–5,0: sin marcas automáticas en las fuentes consultadas",
  ]);
  const texto = doc.raiz.textContent;
  assert.ok(texto.includes(CONFIG.textos.ruta.avisoKm));
  assert.ok(texto.includes(CONFIG.textos.ruta.nota));
  assert.ok(/orientativos/.test(CONFIG.textos.ruta.avisoKm));
});

test("H865 CA7: paleta «hilo roto», ajustes «Indicios a verificar» y Mapa/Ortofoto, y «+N»", async () => {
  const { ctl, vista, mapa } = await conModos({ enlace: { modo: "recorre" }, elegir: false });
  assert.equal(vista.dataPaleta, "hiloRoto");
  assert.equal(mapa.r.paletas.at(-1), "hiloRoto");
  assert.deepEqual(vista.ajustes.map((a) => (a.tipo === "fondo" ? "fondo" : a.texto)), ["Estado de los caminos", "fondo"]);
  assert.equal(ctl.estado.fondo, "mapa");
  assert.ok(vista.masN > 0, "el «+N» abre la hoja de siempre");
  assert.ok(vista.atribuciones.length > 0);
});

test("H865 CA8: sin eje, con indicios sin situar o sin indicios", async () => {
  const sinEje = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_SIN_EJE}`) });
  const e = sinEje.ultimo().elegida;
  assert.deepEqual([e.sinEje, e.tramos], [true, []]);
  const { doc, vr } = vistaRutaFalsa();
  vr.poner(sinEje.ultimo());
  assert.ok(doc.raiz.textContent.includes("Esta vía no tiene eje calculado: no podemos dibujar su cinta"));
  assert.equal(buscar(doc.raiz, (n) => n.className === "pc-cinta__pista"), null);
  // Sin indicios: toda gris con su texto, y solo la clave gris en la leyenda.
  const sinInd = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_SIN_INDICIOS}`) });
  const v2 = vistaRutaFalsa();
  v2.vr.poner(sinInd.ultimo());
  const pista = buscar(v2.doc.raiz, (n) => n.className === "pc-cinta__pista");
  assert.deepEqual(pista.children.map((li) => li.textContent), ["km 0,0–1,2: sin marcas automáticas en las fuentes consultadas"]);
  assert.equal(todos(v2.doc.raiz, (n) => n.className === "pc-cinta__clave").length, 1);
  // Con indicios sin situar: aviso y lista enlazada, solo con la marca del fundador; sin ella la
  // cinta no se dibuja (no diría «sin indicios» callando los que no tienen km).
  const modelo = cintaMod.tramosDeCinta({ id: VIA_EJE, longitud_eje_m: 5000 }, [
    { id: "x:1", properties: { tramo: { via: VIA_EJE, estado: "sin_eje" }, etiqueta: "Rótulo sintético" } },
    { id: "x:2", properties: { tramo: { via: VIA_EJE, estado: "sin_eje" }, etiqueta: "Otro rótulo" } },
  ]);
  const base = { lista: [], seleccion: null, elegida: { id: VIA_EJE, nombre: "V", tipo: "", municipios: [], ...modelo, cargando: false, error: false } };
  const sinMarca = vistaRutaFalsa();
  sinMarca.vr.poner({ ...base, elegida: { ...base.elegida, ocultarCinta: true } });
  assert.equal(buscar(sinMarca.doc.raiz, (n) => n.className === "pc-cinta__pista"), null);
  const conMarca = vistaRutaFalsa({ ...TEXTOS_RUTA_865, sinSituar: "{n} indicios de esta vía no se pueden situar en la cinta", sinSituarUno: "1 indicio" });
  conMarca.vr.poner({ ...base, elegida: { ...base.elegida, ocultarCinta: false } });
  assert.ok(conMarca.doc.raiz.textContent.includes("2 indicios de esta vía no se pueden situar en la cinta"));
  const enlaces = todos(buscar(conMarca.doc.raiz, (n) => n.className === "pc-ruta__sin-situar"), (n) => n.tagName === "button");
  assert.deepEqual(enlaces.map((b) => b.textContent), ["Rótulo sintético", "Otro rótulo"]);
  enlaces[0].disparar("click");
  assert.deepEqual(conMarca.acciones.abiertos, ["x:1"]);
  // El controlador oculta la cinta solo si hay sin situar y no hay texto aprobado.
  const sinTexto = controladorMod.modeloRuta({ vias: new Map([[VIA_EJE, VIAS_865.vias[0]]]), municipios: INDICE_865.municipios, via: VIAS_865.vias[0], features: [{ id: "x:1", properties: { tramo: { via: VIA_EJE, estado: "sin_eje" } } }], textos: TEXTOS_RUTA_865 }, cintaMod);
  assert.equal(sinTexto.elegida.ocultarCinta, true);
});

test("H865 CA9: los candidatos no entran en la cinta ni los enciende el modo", async () => {
  const ruta = MODOS.find((m) => m.id === "recorre");
  assert.deepEqual([...ruta.capas], ["vias_pecuarias", "camino_actual", "discrepancias", "candidatos"]); // #1108: apagadas
  assert.deepEqual([...ruta.apagadas], ["discrepancias", "candidatos"]);
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  assert.equal(r.ctl.estado.capas.candidatos.visible, false);
  r.ctl.cambiarCapa("candidatos", true);
  await esperar();
  const ids = r.ultimo().elegida.tramos.flatMap((t) => t.ids);
  assert.deepEqual(ids.sort(), [`${R_A.ine}:${ID1}`, `${R_B.ine}:${ID3}`].sort());
});

test("H865 CA12: validarModos acepta el modo y exige que «cinta» sea booleano y con sus capas; el cambio se anuncia", async () => {
  assert.equal(validarModos(MODOS, CONFIG.capas, CONFIG.fondos, estilosMod.PALETAS), true);
  const ruta = MODOS.find((m) => m.id === "recorre");
  assert.equal(ruta.cinta, true);
  assert.throws(() => validarModos([...MODOS.filter((m) => m.id !== "recorre"), { ...ruta, cinta: "sí" }], CONFIG.capas, CONFIG.fondos, estilosMod.PALETAS), /cinta/);
  assert.throws(
    () => validarModos([...MODOS.filter((m) => m.id !== "recorre"), { ...ruta, capas: ["camino_actual", "discrepancias", "candidatos"] }], CONFIG.capas, CONFIG.fondos, estilosMod.PALETAS),
    /cinta/,
  );
  const r = await conRuta();
  r.ctl.elegirModo("recorre");
  assert.deepEqual(r.vista.anuncios, ["Pestaña Recorre"]);
  await r.ctl.elegirVia(VIA_EJE);
  assert.deepEqual(r.vista.anuncios, ["Pestaña Recorre", "Vereda sintética del Norte"]);
  // Fuera de Ruta, elegirVia no hace nada.
  r.ctl.elegirModo("conoce");
  assert.equal(await r.ctl.elegirVia(VIA_EJE), false);
});

test("H865 CA3: el buscador de vías filtra por nombre sin tildes y elige con teclado", () => {
  const { doc, vr, acciones } = vistaRutaFalsa();
  const lista = [
    { id: "vp-1", nombre: "Cañada Real", tipo: "Cañada", municipios: ["A"], km: 2 },
    { id: "vp-2", nombre: "Vereda del Río", tipo: "Vereda", municipios: ["B"], km: 1.2 },
  ];
  vr.poner({ lista, elegida: null, seleccion: null });
  assert.equal(doc.raiz.getAttribute("hidden"), null);
  const entrada = buscar(doc.raiz, (n) => n.getAttribute?.("id") === "ruta-buscar");
  assert.equal(entrada.getAttribute("role"), "combobox");
  entrada.value = "canada";
  entrada.disparar("input");
  const opciones = buscar(doc.raiz, (n) => n.getAttribute?.("id") === "ruta-opciones");
  assert.deepEqual(opciones.children.map((li) => li.textContent), ["Cañada RealCañada · A · 2,0 km"]);
  entrada.oyentes.keydown({ key: "ArrowDown", preventDefault() {} });
  entrada.oyentes.keydown({ key: "Enter", preventDefault() {} });
  assert.deepEqual(acciones.elegidas, ["vp-1"]);
  vr.poner(null);
  assert.equal(doc.raiz.getAttribute("hidden"), "");
});

// --- Historia #906: cintas de los ejes secundarios del modo Ruta ---------------------------------
// Datos sintéticos: una vía de 7 km con un ramal (km 2,1 del principal), una parte separada y un
// ramal del ramal 1.
const configMod906 = await importar("config.js");
const TEXTOS_EJES_906 = { ...TEXTOS_RUTA_865, ...configMod906.RUTA_EJES_SECUNDARIOS };
const VIA_906 = {
  id: "vp-9060601", nombre: "Vereda sintética con ramal", tipo: "Vereda", longitud_eje_m: 7000, municipios: [R_A.ine],
  ejes_secundarios: [
    { n: 1, tipo: "ramal", sale_de: 0, km_empalme_m: 2100, longitud_eje_m: 800 },
    { n: 2, tipo: "parte", sale_de: null, km_empalme_m: null, longitud_eje_m: 400 },
    { n: 3, tipo: "ramal", sale_de: 1, km_empalme_m: 300, longitud_eje_m: 150 },
  ],
};
const f906 = (id, extra, ini, fin) => ({ id, properties: { etiqueta: `r-${id}`, tramo: { via: VIA_906.id, estado: "con_eje", km_inicio: ini, km_fin: fin, muy_corto: false, ...extra } } });
const FEATURES_906 = [
  f906("t0", {}, 1, 1.5),
  f906("r1", { eje: { n: 1, tipo: "ramal", sale_de: 0, km_empalme_m: 2100 } }, 0.1, 0.3),
  f906("r3", { eje: { n: 3, tipo: "ramal", sale_de: 1, km_empalme_m: 300 } }, 0.0, 0.1),
  f906("p2", { eje: { n: 2, tipo: "parte", sale_de: null, km_empalme_m: null } }, 0.1, 0.2),
];

test("unidad: H906 ejesSecundarios valida y ordena los ejes de vias.json", () => {
  const { ejesSecundarios } = cintaMod;
  assert.deepEqual(ejesSecundarios(VIA_906).map((e) => [e.n, e.tipo, e.saleDe, e.kmEmpalme, e.longitudKm]), [
    [1, "ramal", 0, 2.1, 0.8],
    [2, "parte", null, null, 0.4],
    [3, "ramal", 1, 0.3, 0.15],
  ]);
  assert.deepEqual(ejesSecundarios({ ...VIA_906, ejes_secundarios: undefined }), []);
  assert.deepEqual(ejesSecundarios({ ...VIA_906, longitud_eje_m: null }), []);
  const malos = [
    { n: 1, tipo: "ramal", sale_de: 0, km_empalme_m: 9000, longitud_eje_m: 10 }, // empalme fuera del padre
    { n: 2, tipo: "ramal", sale_de: 5, km_empalme_m: 1, longitud_eje_m: 10 }, // padre inexistente
    { n: 3, tipo: "ramal", sale_de: 0, km_empalme_m: 1, longitud_eje_m: 0 }, // longitud no válida
    { n: 4, tipo: "otro", sale_de: 0, km_empalme_m: 1, longitud_eje_m: 10 },
    { n: 0, tipo: "parte", sale_de: null, km_empalme_m: null, longitud_eje_m: 10 },
    { n: 5, tipo: "parte", sale_de: null, km_empalme_m: null, longitud_eje_m: 10 },
    { n: 5, tipo: "parte", sale_de: null, km_empalme_m: null, longitud_eje_m: 20 }, // repetido
    null,
  ];
  assert.deepEqual(ejesSecundarios({ ...VIA_906, ejes_secundarios: malos }).map((e) => e.n), [5]);
});

test("unidad: H906 tramosDeCinta reparte los tramos por eje y nunca pinta uno de eje secundario en el principal", () => {
  const { tramosDeCinta } = cintaMod;
  const r = tramosDeCinta(VIA_906, FEATURES_906, { ejesSecundarios: true });
  assert.deepEqual(r.tramos.filter((t) => t.tipo === "indicio").map((t) => t.ids), [["t0"]]);
  assert.deepEqual(r.empalmes, [{ n: 1, km: 2.1 }]);
  assert.deepEqual(r.secundarios.map((e) => [e.n, e.tipo, e.longitudKm]), [[1, "ramal", 0.8], [2, "parte", 0.4], [3, "ramal", 0.15]]);
  const indicios = (e) => e.tramos.filter((t) => t.tipo === "indicio").map((t) => [t.kmInicio, t.kmFin, t.ids]);
  assert.deepEqual(indicios(r.secundarios[0]), [[0.1, 0.3, ["r1"]]]);
  assert.deepEqual(r.secundarios[0].empalmes, [{ n: 3, km: 0.3 }]);
  assert.deepEqual(indicios(r.secundarios[1]), [[0.1, 0.2, ["p2"]]]);
  assert.deepEqual(r.secundarios[1].empalmes, []);
  assert.deepEqual(indicios(r.secundarios[2]), [[0.0, 0.1, ["r3"]]]);
  assert.deepEqual(r.sinSituar, []);
  for (const e of [r, ...r.secundarios]) {
    assert.equal(e.tramos[0].kmInicio, 0);
    assert.equal(e.tramos.at(-1).kmFin, e.longitudKm);
  }
  // Un tramo de un eje que no existe o que se sale de su eje no se puede situar (nunca va al principal).
  const raro = [f906("x1", { eje: { n: 9 } }, 0, 0.1), f906("x2", { eje: { n: 1 } }, 0.7, 0.95), f906("x3", { eje: "no" }, 1, 2)];
  const r2 = tramosDeCinta(VIA_906, raro, { ejesSecundarios: true });
  assert.deepEqual(r2.sinSituar.map((x) => x.id), ["x1", "x2"]);
  assert.deepEqual(r2.tramos.filter((t) => t.tipo === "indicio").map((t) => t.ids), [["x3"]]);
});

test("unidad: H906 sin los rótulos aprobados no hay cintas secundarias y sus tramos van a «sin situar»", () => {
  const { tramosDeCinta } = cintaMod;
  for (const opciones of [undefined, { ejesSecundarios: false }]) {
    const r = tramosDeCinta(VIA_906, FEATURES_906, opciones);
    assert.deepEqual(r.secundarios, []);
    assert.deepEqual(r.empalmes, []);
    assert.deepEqual(r.sinSituar.map((x) => x.id), ["r1", "r3", "p2"]);
    assert.deepEqual(r.tramos.filter((t) => t.tipo === "indicio").map((t) => t.ids), [["t0"]]);
  }
  // modeloRuta: la opción sale de los textos (`ramal` y `parte`); sin ellos y sin el aviso de «sin situar», la cinta se oculta.
  const base = { vias: new Map([[VIA_906.id, VIA_906]]), municipios: [R_A], via: VIA_906, features: FEATURES_906 };
  const sin = controladorMod.modeloRuta({ ...base, textos: TEXTOS_RUTA_865 }, cintaMod).elegida;
  assert.equal(sin.secundarios.length, 0);
  assert.equal(sin.ocultarCinta, true);
  const con = controladorMod.modeloRuta({ ...base, textos: TEXTOS_EJES_906 }, cintaMod).elegida;
  assert.equal(con.secundarios.length, 3);
  assert.equal(con.sinSituar.length, 0);
  assert.equal(con.ocultarCinta, false);
  // Con el texto de «sin situar» pero sin rótulos, se dibuja el principal y se avisa de los tres.
  const aviso = controladorMod.modeloRuta({ ...base, textos: { ...TEXTOS_RUTA_865, sinSituar: "{n} indicios de esta vía no se pueden situar en la cinta" } }, cintaMod).elegida;
  assert.equal(aviso.ocultarCinta, false);
  assert.equal(aviso.sinSituar.length, 3);
});

test("H906: rotuloDeEje rellena las plantillas aprobadas y la marca cubre sus textos", async () => {
  const { rotuloDeEje } = cintaMod;
  const [ramal, parte] = cintaMod.ejesSecundarios(VIA_906);
  assert.equal(rotuloDeEje(ramal, TEXTOS_EJES_906), "Ramal 1 · sale del km 2,1");
  assert.equal(rotuloDeEje(parte, TEXTOS_EJES_906), "Parte 2 · separada del resto de la vía");
  assert.equal(rotuloDeEje(ramal, TEXTOS_RUTA_865), null);
  const { createHash } = await import("node:crypto");
  const huella = createHash("sha256").update(JSON.stringify(Object.fromEntries(Object.entries(configMod906.RUTA_EJES_SECUNDARIOS).sort(([a], [b]) => (a < b ? -1 : 1))))).digest("hex");
  assert.equal(configMod906.RUTA_EJES_SECUNDARIOS_VALIDACION.sha256, huella);
  assert.doesNotMatch(configMod906.RUTA_EJES_SECUNDARIOS_VALIDACION.comentario, /github\.com/);
});

test("H906 CA10: la vista pinta una cinta por eje secundario, en orden, y el principal marca cada empalme", () => {
  const modelo = cintaMod.tramosDeCinta(VIA_906, FEATURES_906, { ejesSecundarios: true });
  const poner = (textos, m) => {
    const v = vistaRutaFalsa(textos);
    v.vr.poner({ lista: [], seleccion: null, elegida: { id: VIA_906.id, nombre: VIA_906.nombre, tipo: "Vereda", municipios: ["A"], ...m, cargando: false, error: false, ocultarCinta: false } });
    return v;
  };
  const { doc, acciones } = poner(TEXTOS_EJES_906, modelo);
  const pistas = todos(doc.raiz, (n) => n.className === "pc-cinta__pista");
  assert.deepEqual(pistas.map((p) => p.getAttribute("aria-label")), [VIA_906.nombre, "Ramal 1 · sale del km 2,1", "Parte 2 · separada del resto de la vía", "Ramal 3 · sale del km 0,3"]);
  const rotulos = todos(doc.raiz, (n) => n.className === "pc-cinta-eje__rotulo").map((n) => n.textContent);
  assert.deepEqual(rotulos, ["1Ramal 1 · sale del km 2,1", "2Parte 2 · separada del resto de la vía", "3Ramal 3 · sale del km 0,3"]);
  // Marcas de empalme: una en el principal (ramal 1 al km 2,1 de 7: 30 %) y otra en la cinta del ramal 1.
  const empalmes = todos(doc.raiz, (n) => n.className === "pc-cinta__empalmes");
  assert.equal(empalmes.length, 2);
  assert.equal(empalmes[0].getAttribute("aria-hidden"), "true");
  assert.deepEqual(empalmes[0].children.map((i) => [i.textContent, i.style.left]), [["1", "30.00%"]]);
  assert.deepEqual(empalmes[1].children.map((i) => [i.textContent, i.style.left]), [["3", "37.50%"]]);
  // Cada tramo ámbar de cualquier cinta abre su ficha; el principal solo lleva el suyo.
  const botones = todos(doc.raiz, (n) => n.tagName === "button").map((b) => b.getAttribute("data-id"));
  assert.deepEqual(botones, ["t0", "r1", "p2", "r3"]);
  assert.equal(todos(pistas[0], (n) => n.tagName === "button").length, 1);
  todos(pistas[1], (n) => n.tagName === "button")[0].disparar("click");
  assert.deepEqual(acciones.abiertos, ["r1"]);
  // Sin los rótulos aprobados (o sin ejes) la vista es la de siempre: una sola cinta y sin marcas.
  const sin = poner(TEXTOS_RUTA_865, cintaMod.tramosDeCinta(VIA_906, FEATURES_906));
  assert.equal(todos(sin.doc.raiz, (n) => n.className === "pc-cinta__pista").length, 1);
  assert.equal(todos(sin.doc.raiz, (n) => n.className === "pc-cinta__empalmes").length, 0);
  assert.equal(todos(sin.doc.raiz, (n) => n.className === "pc-cinta-eje__rotulo").length, 0);
});

// --- Historia #864: modo Historia (cortina entre un vuelo antiguo y la ortofoto actual) -----------
const cortinaMod = await importar("cortina.js");
const { crearVistaHistoria } = await importar("vista-cortina.js");
const SERVIDOR_CORTINA = "https://www.ign.es/wms/pnoa-historico";
const { capaDePlantilla, atribucionLiteral, vuelosDeCortina, vueloInicial, posicionAClip, modeloCortina, lineaDeCortina, valorDeCortina } = cortinaMod;
const TEXTOS_864 = Object.freeze({ ...CONFIG.textos.historia, cargando: CONFIG.textos.cargando });
// #1126 (ADR 0181): la comparación ya no es un modo; es de la ficha de un tramo con recorrido, en Cuida.
const CUIDA_864 = MODOS.find((m) => m.id === "cuida");
const TABLA_864 = COL_862.properties.recorrido; // IGN (1956-1957, 1997-2003, 2009, 2017, 2023) e IDEM (1975, 1991)
const PLANTILLA_864 = TABLA_864.vuelos[0].plantilla_url;
const MUNI_864 = INDICE.municipios[0];

// Controlador con modos, el reproductor doble de #862 y una tarjeta Historia doble.
async function conHistoria({ enlace = {}, col = COL_862, zoom = 15, conHistoriaInyectada = true, avisoVuelo = null } = {}) {
  const { cargar, llamadas } = cargadorCandidatos(copia(col));
  const mapa = crearMapaDoble();
  const ctx = { zoom };
  mapa.ponerPaleta = (p) => (mapa.r.paletas = [...(mapa.r.paletas ?? []), p]);
  mapa.ponerEtiquetas = (e) => (mapa.r.etiquetas = e);
  mapa.encuadreActual = () => null;
  mapa.zoomActual = () => ctx.zoom;
  mapa.r.cortinas = [];
  mapa.r.quitadasCortina = 0;
  mapa.ponerCortina = (o) => mapa.r.cortinas.push(o);
  mapa.quitarCortina = () => (mapa.r.quitadasCortina += 1);
  const vista = crearVistaDoble();
  Object.assign(vista, { anuncios: [], anunciar: (t) => vista.anuncios.push(t) });
  const abiertos = [];
  const recorridos = {
    ficha: fichaRecorrido,
    abrir: (recorrido, opciones) => {
      const h = { recorrido, opciones, cerrar: () => opciones.alCerrar() };
      abiertos.push(h);
      return h;
    },
  };
  const tarjeta = { modelos: [], avisos: [] };
  const historia = conHistoriaInyectada
    ? { modelo: modeloCortina, zoomMinimo: CONFIG.historia.zoomMinimo, textos: TEXTOS_864, avisoVuelo, fondo: "ortofoto", paleta: "hiloFino", vista: { poner: (m) => tarjeta.modelos.push(m), avisarVuelo: (t) => tarjeta.avisos.push(t) } }
    : null;
  vista.comparaciones = [];
  vista.ponerComparacion = (abierta, paleta) => vista.comparaciones.push([abierta, paleta]);
  const enlaces = [];
  const config = { ...CONFIG, zona: Object.freeze({ ...CONFIG.zona, zoomMinimo: null }) };
  const ctl = crearControlador({ mapa, cargarJson: cargar, vista, config, modos: modosDe(MODOS), recorridos, historia, alCambiarEnlace: (e) => enlaces.push(e) });
  await ctl.iniciar(enlace);
  await esperar();
  return { ctl, mapa, vista, ctx, tarjeta, enlaces, abiertos, llamadas, ultimo: () => tarjeta.modelos.at(-1) };
}
// El enlace de un tramo con su comparación abierta, como lo deja `normalizarEnlace` (#1126).
const COMPARANDO_864 = (extra = {}) => ({ municipio: MUNI_864.ine, tramo: TRAMO_862.id, modo: "cuida", comparar: true, ...extra });

test("unidad: H864 capaDePlantilla acepta solo la plantilla exacta del sink y una capa del patrón cerrado", () => {
  assert.equal(capaDePlantilla(PLANTILLA_864), "AMS_1956-1957");
  assert.equal(capaDePlantilla(PLANTILLA_864.replace("AMS_1956-1957", "PNOA2009")), "PNOA2009");
  assert.equal(capaDePlantilla(PLANTILLA_864.replace("AMS_1956-1957", "SIGPAC")), "SIGPAC");
  const malas = [
    PLANTILLA_864.replace("AMS_1956-1957", "OI.OrthoimageCoverage"), // capa fuera del patrón
    PLANTILLA_864.replace("AMS_1956-1957", "PNOA2009,AMS_1956-1957"), // dos capas
    PLANTILLA_864 + "&cql_filter=1", // un parámetro libre
    PLANTILLA_864.replace("&styles=", ""), // falta uno
    PLANTILLA_864.replace("format=image%2Fjpeg", "format=image%2Fpng"),
    PLANTILLA_864.replace("crs=EPSG%3A25830", "crs=EPSG%3A3857"),
    PLANTILLA_864 + "&layers=PNOA2009", // repetido
    PLANTILLA_864.replace("https://www.ign.es/", "https://www.ign.es.ejemplo.invalid/"),
    PLANTILLA_864.replace("https://", "http://"),
    TABLA_864.vuelos[1].plantilla_url, // la IDEM no entra en la cortina
    PLANTILLA_864 + "#x",
    null,
  ];
  for (const p of malas) assert.equal(capaDePlantilla(p), null, String(p));
  assert.equal(atribucionLiteral("Obra derivada de PNOA 2009 CC-BY 4.0 scne.es"), "PNOA 2009 CC-BY 4.0 scne.es");
  for (const a of ["PNOA 2009 CC-BY 4.0 scne.es", "obra derivada de PNOA", "Obra derivada de ", "Obra derivada de  PNOA", 3]) assert.equal(atribucionLiteral(a), null, String(a));
});

test("H864 CA10: vuelosDeCortina saca de la tabla solo los vuelos del IGN y es estricta", () => {
  const vuelos = vuelosDeCortina(TABLA_864);
  assert.deepEqual(vuelos.map((v) => [v.periodo, v.capa]), [["1956-1957", "AMS_1956-1957"], ["1997-2003", "SIGPAC"], ["2009", "PNOA2009"], ["2017", "PNOA2017"], ["2023", "PNOA2023"]]);
  assert.equal(vuelos[0].atribucion, "Orto-AMS 1956-1957 CC-BY 4.0 ejercito.defensa.gob.es", "literal del SCNE, sin «Obra derivada de»");
  assert.ok(vuelos.every((v) => !("plantilla_url" in v) && typeof v.alt === "string"));
  const con = (cambio) => {
    const t = copia(TABLA_864);
    cambio(t);
    return vuelosDeCortina(t);
  };
  assert.deepEqual(con((t) => (t.vuelos[0].plantilla_url += "&x=1")), [], "un vuelo del IGN mal formado anula la tabla");
  assert.deepEqual(con((t) => (t.vuelos[0].atribucion = "Orto-AMS")), []);
  assert.deepEqual(con((t) => (t.vuelos[0].estado = "sin_cambios")), [], "ninguna anotación por vuelo");
  assert.deepEqual(con((t) => (t.nota = "x")), []);
  assert.deepEqual(con((t) => (t.vuelos[4].periodo = "1956-1957")), [], "periodos repetidos");
  assert.deepEqual(con((t) => (t.vuelos[0].periodo = "1956 a 1957")), []);
  assert.deepEqual(con((t) => (t.vuelos[1].plantilla_url = "https://otro.invalid/wms?x")).length, 5, "otro servidor se salta");
  assert.deepEqual(vuelosDeCortina(null), []);
  assert.deepEqual(vuelosDeCortina({ vuelos: "no" }), []);
  assert.equal(vueloInicial(vuelos).periodo, "1956-1957", "por defecto, el más antiguo");
  assert.equal(vueloInicial(vuelos, "2009").periodo, "2009");
  assert.equal(vueloInicial(vuelos, "1975").periodo, "1956-1957", "uno que no está, el más antiguo");
  assert.equal(vueloInicial([], "2009"), null);
  // config.js no gana ninguna URL: el servidor sale de la plantilla validada.
  assert.ok(vuelos.every((v) => v.servidor === SERVIDOR_CORTINA));
  assert.ok(!("SERVIDOR_CORTINA" in cortinaMod));
  assert.ok(!JSON.stringify(CONFIG.historia).includes("http"));
});

test("H864 CA2: con tabla, la base es la ortofoto, la cortina pone el vuelo más antiguo y la línea dice qué es cada lado", async () => {
  const h = await conHistoria({ enlace: COMPARANDO_864() });
  assert.equal(h.mapa.r.fondos.at(-1), "ortofoto");
  const m = h.ultimo();
  assert.equal(m.estado, "lista");
  assert.equal(m.vuelo.periodo, "1956-1957");
  assert.equal(m.linea, "Izquierda: 1956-1957. Derecha: ortofoto actual.");
  const { alFallar, ...puesta } = h.mapa.r.cortinas.at(-1); // #912: el manejador de fallo, aparte
  assert.equal(typeof alFallar, "function");
  assert.deepEqual(puesta, { servidor: SERVIDOR_CORTINA, capaWms: "AMS_1956-1957", limites: MUNI_864.bbox, zoomMinimo: CONFIG.historia.zoomMinimo });
  assert.equal(h.mapa.r.paletas.at(-1), "hiloFino");
  assert.deepEqual(h.vista.comparaciones.at(-1), [true, "hiloFino"]);
});

test("H864 CA4: cambiar el vuelo cambia la capa y la atribución; cerrar la comparación la quita", async () => {
  const h = await conHistoria({ enlace: COMPARANDO_864() });
  const ATR_1956 = "Orto-AMS 1956-1957 CC-BY 4.0 ejercito.defensa.gob.es";
  const ORTO_ATR = CONFIG.fondos.find((f) => f.id === "ortofoto").atribuciones;
  assert.ok(h.mapa.r.atribuciones.at(-1).includes(ATR_1956));
  for (const a of ORTO_ATR) assert.ok(h.mapa.r.atribuciones.at(-1).includes(a), "y la de la ortofoto actual");
  const n = h.mapa.r.cortinas.length;
  h.ctl.elegirVuelo("2009");
  assert.equal(h.mapa.r.cortinas.length, n + 1, "una sola capa nueva");
  assert.equal(h.mapa.r.cortinas.at(-1).capaWms, "PNOA2009");
  assert.ok(h.mapa.r.atribuciones.at(-1).includes("PNOA 2009 CC-BY 4.0 scne.es"));
  assert.ok(!h.mapa.r.atribuciones.at(-1).includes(ATR_1956), "la del vuelo anterior se va");
  h.ctl.elegirVuelo("2009");
  assert.equal(h.mapa.r.cortinas.length, n + 1, "el mismo vuelo no se vuelve a pedir");
  assert.deepEqual(h.enlaces.at(-1), { municipio: MUNI_864.ine, tramo: TRAMO_862.id, modo: "cuida", vuelo: "2009" });
  const quitadas = h.mapa.r.quitadasCortina;
  assert.equal(h.ctl.cerrarComparacion(), true);
  assert.equal(h.mapa.r.quitadasCortina, quitadas + 1);
  assert.equal(h.tarjeta.modelos.at(-1), null, "la tarjeta se va");
  assert.ok(!h.mapa.r.atribuciones.at(-1).includes("PNOA 2009 CC-BY 4.0 scne.es"));
  assert.ok(!("vuelo" in h.enlaces.at(-1)), "vuelo= solo con la comparación abierta");
  assert.ok(h.vista.ficha !== null, "la ficha sigue abierta");
});

test("H864 CA5: sin vuelos del IGN, mientras carga o sin zoom no hay cortina y la tarjeta dice qué pasa", async () => {
  // Sin municipio o sin vuelos del IGN en la tabla: «sinVuelos» (#1126), sin selector ni cortina.
  assert.equal(modeloCortina({ municipio: false, tabla: TABLA_864, zoom: 15, zoomMinimo: 13, textos: TEXTOS_864 }).estado, "sinVuelos");
  const soloIdem = { ...TABLA_864, vuelos: TABLA_864.vuelos.filter((v) => !/ign\.es/.test(v.plantilla_url ?? "")) };
  const sin = modeloCortina({ municipio: true, tabla: soloIdem, zoom: 15, zoomMinimo: 13, textos: TEXTOS_864 });
  assert.deepEqual([sin.estado, sin.mensaje, sin.vuelos, sin.linea], ["sinVuelos", TEXTOS_864.sinVuelos, [], null]);
  assert.equal(modeloCortina({ municipio: true, tabla: null, zoom: 15, zoomMinimo: 13, textos: TEXTOS_864 }).estado, "sinVuelos");
  // Sin la ficha de un tramo con recorrido la comparación no se abre.
  const espana = await conHistoria({ enlace: { modo: "cuida" } });
  assert.equal(espana.ctl.abrirComparacion(), false);
  assert.equal(espana.mapa.r.cortinas.length, 0);
  // Lejos: acerca el mapa al tramo; si aún queda lejos, «lejos» y ninguna tesela histórica.
  const lejos = await conHistoria({ enlace: COMPARANDO_864(), zoom: CONFIG.historia.zoomMinimo - 1 });
  assert.equal(lejos.ultimo().estado, "lejos");
  assert.equal(lejos.ultimo().mensaje, "Acércate más para ver la cortina.");
  assert.equal(lejos.ultimo().linea, null, "sin cortina, la línea no diría la verdad");
  assert.equal(lejos.mapa.r.cortinas.length, 0, "ninguna tesela histórica");
  // Al acercar aparece; al alejar se quita.
  lejos.ctx.zoom = CONFIG.historia.zoomMinimo;
  lejos.ctl.alTerminarMovimiento();
  assert.equal(lejos.ultimo().estado, "lista");
  assert.equal(lejos.mapa.r.cortinas.length, 1);
  lejos.ctx.zoom = 8;
  lejos.ctl.alTerminarMovimiento();
  assert.equal(lejos.mapa.r.quitadasCortina, 1);
  // Mientras se carga el fichero del municipio, «cargando».
  assert.equal(modeloCortina({ municipio: true, tabla: undefined, zoom: 15, zoomMinimo: 13, textos: TEXTOS_864 }).estado, "cargando");
});

test("H864 CA6: la ficha de un tramo con recorrido ofrece la comparación; desde ella se abre el reproductor de #862", async () => {
  const t = await conHistoria({ enlace: { municipio: MUNI_864.ine, tramo: TRAMO_862.id, modo: "cuida" } });
  assert.equal(t.vista.ficha.comparar, true, "#1126: el botón de la ficha abre la comparación");
  assert.equal(t.ultimo(), null, "sin pedirla no hay tarjeta");
  assert.equal(t.ctl.abrirComparacion(), true);
  assert.equal(t.ultimo().estado, "lista");
  assert.equal(t.ctl.abrirRecorrido(), true);
  assert.equal(t.abiertos.length, 1, "el mismo reproductor de #862");
  assert.equal(t.abiertos[0].recorrido.tipoCierre, "tramo");
  assert.equal(t.enlaces.at(-1).historia, true);
  t.ctl.cerrarFicha();
  assert.equal(t.ultimo(), null, "con la ficha se va la comparación");
  assert.equal(t.mapa.r.cortinas.length, 1);
  assert.equal(t.mapa.r.quitadasCortina, 1);
  // Sin la inyección de la comparación, la ficha ofrece el reproductor de siempre.
  const sin = await conHistoria({ enlace: { municipio: MUNI_864.ine, tramo: TRAMO_862.id, modo: "cuida" }, conHistoriaInyectada: false });
  assert.equal(sin.vista.ficha.comparar, undefined);
  assert.equal(sin.ctl.abrirComparacion(), false);
});

test("H864 CA7: la comparación pone el trazo fino y la ortofoto, bloquea el fondo y al cerrar devuelve los de antes", async () => {
  const h = await conHistoria({ enlace: { municipio: MUNI_864.ine, tramo: TRAMO_862.id, modo: "cuida" } });
  h.ctl.cambiarFondo("mapa");
  assert.equal(h.ctl.estado.fondo, "mapa");
  h.ctl.abrirComparacion();
  assert.equal(h.ctl.estado.fondo, "ortofoto");
  assert.equal(h.mapa.r.paletas.at(-1), "hiloFino");
  // El fondo no se cambia con la comparación abierta.
  h.ctl.cambiarFondo("mapa");
  assert.equal(h.ctl.estado.fondo, "ortofoto");
  h.ctl.cerrarComparacion();
  assert.equal(h.ctl.estado.fondo, "mapa", "vuelve el fondo elegido");
  assert.equal(h.mapa.r.paletas.at(-1), CUIDA_864.paleta, "y la paleta de la pestaña");
  assert.deepEqual(h.vista.comparaciones.at(-1), [false, CUIDA_864.paleta]);
  // Trazo fino: el mismo patrón y los mismos colores que «hilo roto», más fino y sin rojo.
  const { estilo, estiloTrazado, TRAZO } = estilosMod;
  for (const tema of ["claro", "oscuro"]) {
    for (const clave of ["viasPecuarias", "caminoActual", "indicioMedia", "candidato"]) {
      const roto = estilo(clave, "normal", tema, false, "hiloRoto").linea;
      const fino = estilo(clave, "normal", tema, false, "hiloFino").linea;
      assert.equal(fino.color, roto.color);
      assert.equal(fino.dashArray, roto.dashArray);
      assert.ok(fino.weight < roto.weight, `${clave} más fina`);
    }
  }
  assert.equal(TRAZO.hiloFino.grosor, 0.6);
  assert.ok(estiloTrazado("viasPecuarias", "normal", "claro", true, false, "hiloFino").linea.fillOpacity < estiloTrazado("viasPecuarias", "normal", "claro", true, false, "hiloRoto").linea.fillOpacity);
  // Las demás paletas no cambian de grosor.
  assert.deepEqual(estilo("caminoActual", "normal", "claro", false, "hiloRoto"), estilo("caminoActual", "normal", "claro"));
});

test("H864 CA8: ?modo=cuida&tramo=&vuelo= restaura el vuelo; uno que no está se ignora y el enlace se reescribe sin él", async () => {
  assert.deepEqual(leerEnlace("?municipio=28043&tramo=0123456789abcdef&modo=cuida&vuelo=2009"), { municipio: "28043", tramo: "0123456789abcdef", modo: "cuida", vuelo: "2009" });
  assert.deepEqual(leerEnlace("?municipio=28043&tramo=0123456789abcdef&modo=historia&vuelo=1956-1957").vuelo, "1956-1957");
  assert.deepEqual(leerEnlace("?municipio=28043&modo=cuida&vuelo=2009"), { municipio: "28043", tramo: null, modo: "cuida" }, "solo con un tramo");
  assert.deepEqual(leerEnlace("?municipio=28043&tramo=0123456789abcdef&modo=cuida&vuelo=PNOA2009"), { municipio: "28043", tramo: "0123456789abcdef", modo: "cuida" });
  assert.equal(escribirEnlace({ municipio: "28043", tramo: "0123456789abcdef", modo: "cuida", vuelo: "2009", historia: true }), "?municipio=28043&tramo=0123456789abcdef&modo=cuida&vuelo=2009&historia=1");
  assert.equal(escribirEnlace({ municipio: "28043", modo: "cuida", vuelo: "2009" }), "?municipio=28043&modo=cuida", "sin tramo no hay vuelo");
  assert.equal(escribirEnlace({ municipio: "28043" }), "?municipio=28043", "los de antes, igual");
  const h = await conHistoria({ enlace: normalizarEnlace(leerEnlace(`?municipio=${MUNI_864.ine}&tramo=${TRAMO_862.id}&modo=cuida&vuelo=2017`)) });
  assert.equal(h.ultimo().vuelo.periodo, "2017");
  assert.equal(h.mapa.r.cortinas.at(-1).capaWms, "PNOA2017");
  assert.equal(h.enlaces.at(-1).vuelo, "2017");
  const malo = await conHistoria({ enlace: COMPARANDO_864({ vuelo: "1975" }) });
  assert.equal(malo.ultimo().vuelo.periodo, "1956-1957", "la IDEM no está en la cortina: el más antiguo");
  assert.equal(malo.enlaces.at(-1).vuelo, "1956-1957", "y el enlace lleva el que se ve");
  // Sin la inyección (marca de textos a null) no hay comparación ni cortina.
  const sin = await conHistoria({ enlace: COMPARANDO_864(), conHistoriaInyectada: false });
  assert.equal(sin.mapa.r.cortinas.length, 0);
});

// Vista de la tarjeta con un documento falso.
function vistaHistoriaFalsa() {
  const doc = documentoFalso();
  const crearConEstilo = doc.createElement;
  doc.createElement = (tag) => Object.assign(crearConEstilo(tag), { style: { setProperty(k, v) { this[k] = v; } } });
  doc.raiz = doc.createElement("section");
  doc.body = doc.createElement("body");
  const acciones = { vuelos: [], fracciones: [], recorridos: 0 };
  const vh = crearVistaHistoria({
    documento: doc,
    raiz: doc.raiz,
    textos: TEXTOS_864,
    logica: { valorDeCortina },
    acciones: { alElegirVuelo: (p) => acciones.vuelos.push(p), alMoverCortina: (f) => acciones.fracciones.push(f), alVerRecorrido: () => (acciones.recorridos += 1), alCerrar: () => (acciones.cierres = (acciones.cierres ?? 0) + 1) },
  });
  const todos = () => hijos(doc.raiz);
  const porId = (id) => todos().find((n) => n.getAttribute("id") === id);
  return { doc, vh, acciones, todos, porId };
}

test("H864 CA3: la cortina es un input range nativo con nombre y valor en palabras; mover el tirador mueve la línea", () => {
  const { vh, acciones, porId, doc } = vistaHistoriaFalsa();
  vh.poner(modeloCortina({ municipio: true, tabla: TABLA_864, zoom: 15, zoomMinimo: 13, textos: TEXTOS_864 }));
  const rango = porId("historia-cortina");
  assert.equal(rango.tagName ?? rango.tag, "input");
  assert.equal(rango.getAttribute("type"), "range");
  assert.equal(rango.getAttribute("aria-label"), "Posición de la cortina");
  assert.deepEqual([rango.getAttribute("min"), rango.getAttribute("max")], ["0", "100"]);
  assert.equal(rango.getAttribute("aria-valuetext"), "50 % con 1956-1957");
  rango.value = "30";
  rango.disparar("input");
  assert.deepEqual(acciones.fracciones, [0.3]);
  assert.equal(rango.getAttribute("aria-valuetext"), "30 % con 1956-1957");
  assert.equal(doc.body.getAttribute("data-cortina"), "lista");
  // Posición en el mapa: la fracción de lo que no tapan los paneles, acotada.
  assert.equal(posicionAClip(0.5, 1440, { izquierda: 400, derecha: 0 }), 920);
  assert.equal(posicionAClip(0, 1440, { izquierda: 400, derecha: 420 }), 400);
  assert.equal(posicionAClip(1, 1440, { izquierda: 400, derecha: 420 }), 1020);
  assert.equal(posicionAClip(7, 390, {}), 390);
  assert.equal(posicionAClip(Number.NaN, 390, {}), 195);
});

test("H864 CA3: mapa.js pone una sola capa WMS del vuelo, recortada hasta la línea, y la quita entera", () => {
  const reg = instalarLFalso();
  const wms = [];
  const contenedorCapa = { style: {} };
  globalThis.L.tileLayer.wms = (url, opciones) => {
    const capa = { tipo: "wms", url, opciones, eventos: {}, on(e, f) { this.eventos[e] = f; return this; }, addTo(m) { m.addLayer(this); this.eventos.add?.(); return this; }, getContainer: () => contenedorCapa };
    wms.push(capa);
    return capa;
  };
  globalThis.L.latLngBounds = (a, b) => ({ a, b });
  const lineas = [];
  globalThis.L.DomUtil = { create: (tag, clase) => { const e = { tag, clase, style: {}, atributos: {}, setAttribute(n, v) { this.atributos[n] = v; }, remove() { this.quitada = true; } }; lineas.push(e); return e; } };
  const mapa = crearMapa("contenedor", { fondos: CONFIG.fondos, fondoInicial: "ortofoto", relleno: () => ({ arriba: 0, abajo: 0, izquierda: 400, derecha: 0 }), posicionCortina: posicionAClip });
  const m = reg.mapas[0];
  Object.assign(m, { getSize: () => ({ x: 1440, y: 900 }), containerPointToLayerPoint: ([x, y]) => ({ x: x - 10, y: y - 20 }), getContainer: () => ({}) });
  mapa.ponerCortina({ servidor: SERVIDOR_CORTINA, capaWms: "AMS_1956-1957", limites: [-3.6, 40.0, -3.3, 40.2], zoomMinimo: 13 });
  assert.equal(wms.length, 1);
  assert.equal(wms[0].url, SERVIDOR_CORTINA);
  assert.equal(wms[0].opciones.layers, "AMS_1956-1957");
  assert.equal(wms[0].opciones.format, "image/jpeg");
  assert.equal(wms[0].opciones.minZoom, 13, "bajo el zoom mínimo no se pide nada");
  assert.deepEqual(wms[0].opciones.bounds, { a: [40.0, -3.6], b: [40.2, -3.3] }, "solo el rectángulo del municipio");
  assert.ok(m.hasLayer(wms[0]));
  assert.equal(contenedorCapa.style.clipPath, "polygon(-10px -20px, 910px -20px, 910px 880px, -10px 880px)");
  assert.equal(lineas[0].style.left, "920px");
  mapa.moverCortina(0);
  assert.equal(lineas[0].style.left, "400px");
  m.eventos["move zoom zoomend viewreset resize"]();
  assert.equal(contenedorCapa.style.clipPath, "polygon(-10px -20px, 390px -20px, 390px 880px, -10px 880px)");
  mapa.ponerCortina({ servidor: SERVIDOR_CORTINA, capaWms: "PNOA2009", limites: [-3.6, 40.0, -3.3, 40.2], zoomMinimo: 13 });
  assert.ok(!m.hasLayer(wms[0]) && m.hasLayer(wms[1]), "una sola capa a la vez");
  assert.equal(lineas[0].quitada, true);
  mapa.quitarCortina();
  assert.ok(!m.hasLayer(wms[1]));
  // Un fallo de los rótulos no es «mapa base no disponible»; el de la imagen, sí.
  const fallos = [];
  const reg2 = instalarLFalso();
  crearMapa("c", { fondos: CONFIG.fondos, fondoInicial: "mapa", alFallarTesela: () => fallos.push(1) });
  const rotulos = reg2.tiles.find((t) => t.datos === CONFIG.fondos.find((f) => f.id === "ortofoto").rotulos);
  assert.equal(rotulos.eventos.tileerror, undefined);
  assert.equal(rotulos.opciones.minZoom, 7, "los rótulos, desde el zoom 7 (400 del IGN a 5–6 en los bordes)");
});

test("H864 CA9: orden de tabulación selector, cortina, «Ver vuelo a vuelo», «Cerrar la comparación»", () => {
  const { vh, acciones, doc } = vistaHistoriaFalsa();
  const modelo = modeloCortina({ municipio: true, tabla: TABLA_864, zoom: 15, zoomMinimo: 13, textos: TEXTOS_864 });
  vh.poner(modelo);
  const enfocables = hijos(doc.raiz).filter((n) => ["select", "input", "button"].includes(n.tagName ?? n.tag));
  assert.deepEqual(enfocables.map((n) => n.getAttribute("id")), ["historia-vuelo", "historia-cortina", "historia-recorrido", "historia-cerrar"]);
  const etiqueta = hijos(doc.raiz).find((n) => (n.tagName ?? n.tag) === "label");
  assert.equal(etiqueta.getAttribute("for"), "historia-vuelo");
  assert.equal(etiqueta.textContent, "Vuelo de la izquierda");
  const [selector, , boton, cerrar] = enfocables;
  assert.equal(boton.textContent, "Ver vuelo a vuelo");
  assert.equal(boton.getAttribute("aria-disabled"), null, "#1126: siempre activo, hay tramo");
  boton.disparar("click");
  assert.equal(acciones.recorridos, 1);
  assert.equal(cerrar.textContent, "Cerrar la comparación");
  cerrar.disparar("click");
  assert.equal(acciones.cierres, 1);
  assert.deepEqual(hijos(selector).map((o) => o.textContent), ["1956-1957", "1997-2003", "2009", "2017", "2023"]);
  selector.value = "2017";
  selector.disparar("change");
  assert.deepEqual(acciones.vuelos, ["2017"]);
  vh.poner(null);
  assert.equal(doc.raiz.getAttribute("hidden"), "");
});

test("H864 CA9: el cambio de pestaña se anuncia «Pestaña {nombre}» y cierra la comparación", async () => {
  const h = await conHistoria({ enlace: COMPARANDO_864() });
  h.ctl.elegirModo("conoce");
  assert.equal(h.vista.anuncios.at(-1), "Pestaña Conoce");
  assert.equal(h.ultimo(), null);
  assert.equal(h.mapa.r.quitadasCortina, 1);
});

test("H864 CA13: validarModos rechaza la cortina como modo y Cuida nace con los tramos encendidos", () => {
  const P = estilosMod.PALETAS;
  assert.equal(validarModos(MODOS, CONFIG.capas, CONFIG.fondos, P), true);
  assert.equal(MODOS.some((m) => "cortina" in m), false, "#1126: ningún modo con cortina");
  const otros = MODOS.filter((m) => m.id !== "cuida");
  const con = (cambio) => () => validarModos([...otros, { ...CUIDA_864, ...cambio }], CONFIG.capas, CONFIG.fondos, P);
  assert.throws(con({ cortina: true }), /ADR 0181/);
  assert.throws(con({ capas: [], ajustes: CUIDA_864.ajustes, apagadas: [], etiquetas: [] }), /./);
  assert.throws(con({ apagadas: ["montes_utilidad_publica"] }), /apaga/);
  assert.throws(con({ apagadas: "discrepancias" }), /lista/);
  assert.deepEqual(Object.entries(visiblesDelModo(CUIDA_864, CONFIG.capas)).filter(([, v]) => v).map(([k]) => k).sort(), ["camino_actual", "candidatos", "discrepancias", "vias_pecuarias"]);
});


// --- Historia #912: aviso cuando la cortina no puede cargar el vuelo --------------------------------
const AVISO_VUELO_912 = CONFIG.textos.vueloNoDisponible;
const ultimoAviso = (t) => t.avisos.at(-1);

test("H912 CA1: un tileerror de la cortina muestra una vez el aviso (y mapa.js solo avisa si la capa sigue puesta)", async () => {
  const { mapa, tarjeta, ctl } = await conHistoria({ enlace: COMPARANDO_864(), avisoVuelo: AVISO_VUELO_912 });
  assert.equal(mapa.r.cortinas.length, 1);
  assert.equal(ultimoAviso(tarjeta), null, "al poner la cortina el aviso está oculto");
  const { alFallar } = mapa.r.cortinas[0];
  alFallar();
  alFallar();
  assert.equal(tarjeta.avisos.filter((t) => t === AVISO_VUELO_912).length, 1, "una vez por capa");
  assert.equal(ultimoAviso(tarjeta), AVISO_VUELO_912);
  assert.ok(ctl);
  // mapa.js: el tileerror de la capa llama al manejador; el de una capa ya quitada, no.
  const reg = instalarLFalso();
  const wms = [];
  globalThis.L.tileLayer.wms = (url, opciones) => {
    const capa = { opciones, eventos: {}, on(e, f) { this.eventos[e] = f; return this; }, addTo(m) { m.addLayer(this); return this; }, getContainer: () => ({ style: {} }) };
    wms.push(capa);
    return capa;
  };
  globalThis.L.latLngBounds = (a, b) => ({ a, b });
  globalThis.L.DomUtil = { create: () => ({ style: {}, setAttribute() {}, remove() {} }) };
  const llamadas = [];
  const mapaReal = crearMapa("contenedor", { fondos: CONFIG.fondos, fondoInicial: "ortofoto", posicionCortina: posicionAClip });
  Object.assign(reg.mapas[0], { getSize: () => ({ x: 1440, y: 900 }), containerPointToLayerPoint: ([x, y]) => ({ x, y }), getContainer: () => ({}) });
  mapaReal.ponerCortina({ servidor: SERVIDOR_CORTINA, capaWms: "AMS_1956-1957", limites: [-3.6, 40.0, -3.3, 40.2], zoomMinimo: 13, alFallar: () => llamadas.push("a") });
  wms[0].eventos.tileerror({});
  assert.deepEqual(llamadas, ["a"]);
  mapaReal.quitarCortina();
  wms[0].eventos.tileerror({});
  assert.deepEqual(llamadas, ["a"], "capa quitada: no avisa");
});

test("H912 CA2: el aviso no quita la capa ni cambia el modelo de la cortina", async () => {
  const { mapa, tarjeta } = await conHistoria({ enlace: COMPARANDO_864(), avisoVuelo: AVISO_VUELO_912 });
  const antes = JSON.stringify(tarjeta.modelos.at(-1));
  mapa.r.cortinas[0].alFallar();
  assert.equal(mapa.r.quitadasCortina, 0);
  assert.equal(mapa.r.cortinas.length, 1);
  assert.equal(JSON.stringify(tarjeta.modelos.at(-1)), antes);
});

test("H912 CA3: el fallo de la cortina no activa el aviso del mapa base ni al revés", async () => {
  const { ctl, mapa, vista, tarjeta } = await conHistoria({ enlace: COMPARANDO_864(), avisoVuelo: AVISO_VUELO_912 });
  const base = [];
  vista.mostrarAvisoBase = (t) => base.push(t);
  mapa.r.cortinas[0].alFallar();
  assert.deepEqual(base, [], "la cortina no activa el aviso base");
  ctl.falloTesela();
  assert.equal(base.length, 1, "el fondo sí, aparte");
  assert.equal(tarjeta.avisos.filter((t) => t === AVISO_VUELO_912).length, 1);
  const otro = await conHistoria({ enlace: COMPARANDO_864(), avisoVuelo: AVISO_VUELO_912 });
  otro.ctl.falloTesela();
  assert.equal(otro.tarjeta.avisos.includes(AVISO_VUELO_912), false, "un fallo del fondo no activa el de la cortina");
});

test("H912 CA4: otro vuelo, cerrar la comparación o cambiar de municipio oculta el aviso y la capa nueva puede volver a avisar", async () => {
  const { ctl, mapa, tarjeta } = await conHistoria({ enlace: COMPARANDO_864(), avisoVuelo: AVISO_VUELO_912 });
  mapa.r.cortinas[0].alFallar();
  assert.equal(ultimoAviso(tarjeta), AVISO_VUELO_912);
  const otro = vuelosDeCortina(TABLA_864).find((v) => v.periodo !== mapa.r.cortinas[0].capaWms.replace("AMS_", "") && v.capa !== mapa.r.cortinas[0].capaWms);
  ctl.elegirVuelo(otro.periodo);
  assert.equal(mapa.r.cortinas.length, 2);
  assert.equal(ultimoAviso(tarjeta), null, "otro vuelo: aviso oculto");
  mapa.r.cortinas[0].alFallar();
  assert.equal(ultimoAviso(tarjeta), null, "la capa vieja ya no avisa");
  mapa.r.cortinas[1].alFallar();
  assert.equal(ultimoAviso(tarjeta), AVISO_VUELO_912, "la capa nueva sí");
  ctl.cerrarComparacion();
  assert.equal(ultimoAviso(tarjeta), null, "cerrar la comparación: aviso oculto");
});

test("H912 CA5: sin la marca no se muestra ningún texto", async () => {
  const { mapa, tarjeta } = await conHistoria({ enlace: COMPARANDO_864(), avisoVuelo: null });
  mapa.r.cortinas[0].alFallar();
  assert.equal(tarjeta.avisos.some((t) => typeof t === "string"), false);
});

test("H912 vista: el aviso es un role=status oculto por defecto, con el texto como textContent", () => {
  const { vh, porId, todos } = vistaHistoriaFalsa();
  const aviso = todos().find((n) => n.className === "pc-historia__aviso-vuelo");
  assert.equal(aviso.getAttribute("role"), "status");
  assert.notEqual(aviso.getAttribute("hidden"), null);
  vh.avisarVuelo(AVISO_VUELO_912);
  assert.equal(aviso.textContent, AVISO_VUELO_912);
  assert.equal(aviso.getAttribute("hidden"), null);
  vh.avisarVuelo(null);
  assert.notEqual(aviso.getAttribute("hidden"), null);
  assert.equal(aviso.textContent, "");
  assert.ok(porId);
});

// --- Historia #974: los rótulos de tramos e indicios se pueden pinchar -------------------------
function rotuloFalso() {
  const nodo = {
    attrs: {},
    dataset: {},
    escuchas: {},
    setAttribute(k, v) {
      this.attrs[k] = v;
    },
    addEventListener(tipo, fn) {
      this.escuchas[tipo] = fn;
    },
  };
  return nodo;
}
function mapaConRotulos(props = propsIndicio()) {
  const { reg, mapa, m } = mapaReal({ etiquetasZoomMin: 15 });
  const pulsados = [];
  mapa.anadirCapa("discrepancias", coleccion(props), {
    clave: "indicioMedia",
    orden: 40,
    alPulsar: (p, id) => pulsados.push({ p, id }),
  });
  const sub = ultima(reg.geojsons).subcapas[0];
  const nodo = rotuloFalso();
  sub.getTooltip = () => ({ getElement: () => nodo });
  sub.bindTooltip = () => {};
  sub.unbindTooltip = () => {};
  mapa.ponerEtiquetas({ discrepancias: "Tramo por comprobar" });
  m.zoom = 15;
  m.eventos.zoomend();
  return { mapa, m, sub, nodo, pulsados };
}

test("H974 CA1: pulsar el rótulo hace lo mismo que pulsar su línea", () => {
  const { sub, nodo, pulsados } = mapaConRotulos();
  sub.eventos.click({});
  nodo.escuchas.click({ stopPropagation() {} });
  assert.equal(pulsados.length, 2);
  assert.deepEqual(pulsados[1], pulsados[0], "misma ficha, mismos datos y mismo id");
});

test("H974 CA2: el rótulo es un botón con nombre, tabindex 0 y su nombre de tramo si se conoce", () => {
  const { nodo } = mapaConRotulos();
  assert.equal(nodo.attrs.role, "button");
  assert.equal(nodo.attrs.tabindex, "0");
  assert.equal(nodo.attrs["aria-label"], "Tramo por comprobar");
  const con = mapaConRotulos(propsIndicio({ tramo: { rotulo: "km 0,0–0,8 · Cobertura parcial entre fuentes" } }));
  assert.equal(con.nodo.attrs["aria-label"], "Tramo por comprobar: km 0,0–0,8 · Cobertura parcial entre fuentes");
  const css = readFileSync(new URL("../../site/estilo.css", import.meta.url), "utf8");
  const regla = css.split("\n").find((l) => l.startsWith(".leaflet-tooltip.pc-etiqueta-indicio {"));
  assert.match(regla, /pointer-events: auto/);
  assert.doesNotMatch(regla, /pointer-events: none/);
});

test("H974 CA3: Intro y Espacio activan el rótulo; otras teclas no", () => {
  const { nodo, pulsados } = mapaConRotulos();
  const tecla = (key) => {
    const r = { prevenido: false, parado: false, key, preventDefault() { this.prevenido = true; }, stopPropagation() { this.parado = true; } };
    nodo.escuchas.keydown(r);
    return r;
  };
  assert.equal(tecla("Enter").prevenido, true);
  assert.equal(tecla(" ").prevenido, true);
  assert.equal(pulsados.length, 2);
  tecla("Tab");
  tecla("a");
  assert.equal(pulsados.length, 2, "otras teclas no activan");
});

test("H974 CA4: el clic en el rótulo no llega al mapa", () => {
  const { nodo } = mapaConRotulos();
  let parado = false;
  nodo.escuchas.click({ stopPropagation: () => (parado = true) });
  assert.equal(parado, true);
  const css = readFileSync(new URL("../../site/estilo.css", import.meta.url), "utf8");
  assert.match(css, /\.pc-etiqueta-indicio::after \{[^}]*inset: -11px/, "halo táctil de ≥ 44 px de alto");
});

test("H974 CA5: el texto del rótulo entra con textContent y un atenuado no tiene rótulo", () => {
  const src = readFileSync(new URL("../../site/mapa.js", import.meta.url), "utf8");
  assert.match(src, /nodo\.textContent = texto/);
  assert.doesNotMatch(src.slice(src.indexOf("function armarRotulo"), src.indexOf("ETIQUETA_SEPARACION")), /innerHTML/);
  const { reg, mapa, m } = mapaReal({ etiquetasZoomMin: 15 });
  mapa.anadirCapa("discrepancias", coleccion(propsIndicio()), { clave: "indicioMedia", orden: 40, atenuar: () => true });
  const sub = ultima(reg.geojsons).subcapas[0];
  sub.tooltips = [];
  sub.bindTooltip = (c) => sub.tooltips.push(c);
  sub.unbindTooltip = () => {};
  mapa.ponerEtiquetas({ discrepancias: "Tramo por comprobar" });
  m.zoom = 15;
  m.eventos.zoomend();
  assert.equal(sub.tooltips.length, 0);
});

// ---------- H973: conservar el indicio al cambiar de modo ----------
async function conIndicioAbierto(modo) {
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  assert.equal(r.ctl.abrirIndicioDeRuta(`${R_A.ine}:${ID1}`), true);
  r.ctl.elegirModo(modo);
  await esperar();
  await esperar();
  return r;
}

test("H973 CA1: de Caminos a Ruta con un indicio abierto, queda la vía del indicio, el indicio y el enlace", async () => {
  // #1126: Caminos y Ruta son hoy Cuida y Recorre.
  const r = await conIndicioAbierto("cuida");
  assert.equal(r.enlaces.at(-1).via, undefined, "en Cuida no hay vía");
  r.ctl.elegirModo("recorre");
  for (let i = 0; i < 5; i++) await esperar();
  assert.deepEqual(r.mapa.r.selecciones.at(-1), ["discrepancias", `${R_A.ine}:${ID1}`]);
  assert.notEqual(r.vista.ficha, null);
  assert.deepEqual(r.enlaces.at(-1), { municipio: R_A.ine, tramo: ID1, modo: "recorre", via: VIA_EJE });
});

test("H973 CA2: un indicio sin vía conocida no rompe el paso a Ruta", async () => {
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  const f = r.mapa.r.anadidas.filter((a) => a.id === "discrepancias").at(-1).geojson.features.find((x) => x.id === `${R_A.ine}:${ID1}`);
  delete f.properties.tramo.via;
  r.ctl.abrirIndicioDeRuta(`${R_A.ine}:${ID1}`);
  r.ctl.elegirModo("cuida");
  r.ctl.elegirModo("recorre");
  for (let i = 0; i < 5; i++) await esperar();
  assert.equal(r.enlaces.at(-1).via, undefined);
});

test("H973 CA3: al pasar a Historia con un indicio abierto, su capa se enciende y sigue seleccionado", async () => {
  // #1126: Historia ya no es una pestaña; vale para Cuida, donde la capa se enciende igual.
  const r = await conIndicioAbierto("cuida");
  assert.equal(r.vista.marcadas.discrepancias, true);
  assert.notEqual(r.vista.ficha, null);
  assert.deepEqual(r.enlaces.at(-1), { municipio: R_A.ine, tramo: ID1, modo: "cuida" });
});

test("H973 CA4: sin indicio seleccionado, Historia mantiene los indicios apagados", async () => {
  // #1126: lo mismo en Conoce, la pestaña sin el estado de los caminos.
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  r.ctl.elegirModo("conoce");
  assert.notEqual(r.vista.marcadas.discrepancias, true);
});

// --- Historia #971: reintentos acotados de teselas e imágenes ------------------------------------

test("H971 CA1: una tesela de la cortina que falla se reintenta con espera creciente antes de avisar", async () => {
  const reg = instalarLFalso();
  const wms = [];
  globalThis.L.tileLayer.wms = (url, opciones) => {
    const capa = { opciones, eventos: {}, on(e, f) { this.eventos[e] = f; return this; }, addTo(m) { m.addLayer(this); return this; }, getContainer: () => ({ style: {} }) };
    wms.push(capa);
    return capa;
  };
  globalThis.L.latLngBounds = (a, b) => ({ a, b });
  globalThis.L.DomUtil = { create: () => ({ style: {}, setAttribute() {}, remove() {} }) };
  const pendientes = [];
  const set = globalThis.setTimeout;
  const clear = globalThis.clearTimeout;
  globalThis.setTimeout = (fn, ms) => (pendientes.push({ fn, ms, vivo: true }), pendientes.length);
  globalThis.clearTimeout = (id) => { if (pendientes[id - 1]) pendientes[id - 1].vivo = false; };
  try {
    const avisos = [];
    const mapaReal = crearMapa("contenedor", { fondos: CONFIG.fondos, fondoInicial: "ortofoto", posicionCortina: posicionAClip });
    Object.assign(reg.mapas[0], { getSize: () => ({ x: 1440, y: 900 }), containerPointToLayerPoint: ([x, y]) => ({ x, y }), getContainer: () => ({}) });
    mapaReal.ponerCortina({ servidor: SERVIDOR_CORTINA, capaWms: "AMS_1956-1957", limites: [-3.6, 40.0, -3.3, 40.2], zoomMinimo: 13, alFallar: () => avisos.push("a") });
    const reintentos = [];
    const tesela = { dataset: {}, getAttribute: () => "https://x/tesela", setAttribute: (n, v) => reintentos.push([n, v]) };
    const fallo = () => wms[0].eventos.tileerror({ tile: tesela });
    fallo();
    assert.deepEqual(avisos, [], "primer fallo: reintento, sin aviso");
    assert.equal(pendientes.at(-1).ms, ESPERAS_REINTENTO_TESELA[0]);
    pendientes.at(-1).fn();
    assert.deepEqual(reintentos, [["src", "https://x/tesela"]]);
    fallo();
    assert.deepEqual(avisos, []);
    assert.equal(pendientes.at(-1).ms, ESPERAS_REINTENTO_TESELA[1]);
    assert.ok(ESPERAS_REINTENTO_TESELA[1] > ESPERAS_REINTENTO_TESELA[0], "espera creciente");
    pendientes.at(-1).fn();
    fallo();
    assert.deepEqual(avisos, ["a"], "agotados los reintentos: avisa");
    assert.equal(reintentos.length, 2, "reintentos acotados");
    // CA2: no se tapa el hueco (no se pone errorTileUrl ni se oculta): se ve la ortofoto de debajo.
    assert.equal(wms[0].opciones.errorTileUrl, undefined);
    // CA3: quitar la capa cancela los reintentos en curso y los ya vencidos no tocan la tesela.
    const otra = { dataset: {}, getAttribute: () => "https://x/otra", setAttribute: (n, v) => reintentos.push([n, v]) };
    wms[0].eventos.tileerror({ tile: otra });
    const enMarcha = pendientes.at(-1);
    mapaReal.quitarCortina();
    wms[0].eventos.remove?.();
    assert.equal(enMarcha.vivo, false, "reintento cancelado");
    enMarcha.fn();
    assert.equal(reintentos.length, 2, "no reintenta tras quitar la capa");
  } finally {
    globalThis.setTimeout = set;
    globalThis.clearTimeout = clear;
  }
});

test("H971 CA4: una imagen del recorrido que falla se reintenta de forma acotada y luego dice no disponible", () => {
  const t = reproductor862(REC_TRAMO, { reducido: true });
  const url = urlDe(REC_TRAMO, t.r);
  const esperas = fallarImagen971(t);
  assert.equal(esperas.length, 2, "dos reintentos");
  assert.ok(esperas[1] > esperas[0], "espera creciente");
  assert.equal(t.imgs.filter((i) => i.getAttribute("src") === url).length, 1, "misma imagen reintentada");
  assert.ok(t.raiz.textContent.includes(CONFIG.textos.imagenNoDisponible), "tras agotar: «no disponible»");
});

// --- Historia #1108: el visor abre en conocer y recorrer (enmienda del ADR 0154) -------------

const ESTADO_1108 = ["discrepancias", "candidatos", "discrepancias_informativas"];
const indiciosCon1108 = () => {
  const col = coleccion(propsIndicio());
  col.features[0].id = "0123456789abcdef";
  return cargadorIndicios(col).cargar;
};

test("H1108 CA1: sin estado en el enlace, vías y camino encendidos y el estado de los caminos apagado en todo modo", async () => {
  // #1126 (ADR 0181): salvo en Cuida, la pestaña de los tramos por comprobar, que los enciende al entrar
  // (con su aviso al lado); al cargar el visor (Conoce) siguen apagados.
  for (const modo of MODOS) {
    for (const enlace of [{ modo: modo.id }, { modo: modo.id, municipio: INDICE.municipios[0].ine }]) {
      const { ctl } = await conModos({ enlace, elegir: false });
      const v = visiblesDe(ctl);
      for (const id of ["vias_pecuarias", "camino_actual"]) assert.equal(v[id], true, `${modo.id} ${id}`);
      const cuida = modo.id === "cuida";
      for (const id of ESTADO_1108) assert.equal(v[id], cuida && id !== "discrepancias_informativas", `${modo.id} ${id}`);
    }
  }
});

test("H1108 CA2: un único control «Estado de los caminos» enciende y apaga las dos capas en cada modo", async () => {
  // #1126: el control está en Recorre y en Cuida; Conoce no lo lleva (sus capas no incluyen los tramos).
  const conControl = MODOS.filter((m) => m.ajustes.some((a) => a.texto === "Estado de los caminos"));
  assert.deepEqual(conControl.map((m) => m.id), ["recorre", "cuida"]);
  const objetos = new Set(conControl.map((m) => m.ajustes.find((a) => a.texto === "Estado de los caminos")));
  assert.equal(objetos.size, 1, "el mismo control en todos los modos");
  for (const modo of conControl) {
    const { ctl, vista } = await conModos({ enlace: { modo: modo.id }, elegir: false });
    const activo = () => vista.ajustes.find((a) => a.texto === "Estado de los caminos").activo;
    assert.equal(activo(), modo.id === "cuida");
    if (activo()) ctl.cambiarAjuste("indicios");
    ctl.cambiarAjuste("indicios");
    assert.deepEqual(["discrepancias", "candidatos"].map((id) => ctl.estado.capas[id].visible), [true, true], modo.id);
    assert.equal(activo(), true);
    ctl.cambiarAjuste("indicios");
    assert.deepEqual(["discrepancias", "candidatos"].map((id) => ctl.estado.capas[id].visible), [false, false], modo.id);
    // Con una sola capa encendida (la de un enlace), el control se ve encendido y apaga.
    ctl.cambiarCapa("discrepancias", true);
    assert.equal(activo(), true);
    ctl.cambiarAjuste("indicios");
    assert.equal(ctl.estado.capas.discrepancias.visible, false);
  }
});

test("H1108 CA2: un enlace a un tramo pide y enciende su capa, aunque las capas nazcan apagadas", async () => {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  const ctl = crearControlador({ mapa, cargarJson: indiciosCon1108(), vista, config: CONFIG, modos: modosDe() });
  await ctl.iniciar({ municipio: INDICE.municipios[0].ine, tramo: "0123456789abcdef" });
  assert.ok(vista.ficha !== null, "la ficha está abierta");
  assert.equal(ctl.estado.capas.discrepancias.visible, true);
  assert.equal(ctl.estado.capas.candidatos.visible, false);
});

test("H1108 CA2: en Ruta, apagado el control, la cinta no marca tramos ni dice que no los haya", async () => {
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`), encendido: false });
  assert.equal(r.ultimo().apagado, true);
  r.ctl.cambiarAjuste("indicios");
  await esperar();
  assert.equal(r.ultimo().apagado, false);
  const textos = CONFIG.textos.ruta;
  const pintar = (apagado) => {
    const doc = documentoFalso();
    const raiz = new ElementoFalso("section");
    const vista = crearVistaRuta({ documento: doc, raiz, textos, logica: cintaMod, acciones: {} });
    vista.poner({ ...r.ultimo(), apagado });
    return raiz.textContent;
  };
  const sin = pintar(true);
  assert.ok(sin.includes(textos.apagado));
  assert.ok(!sin.includes(textos.sinIndicio) && !sin.includes(textos.indicio));
  assert.ok(pintar(false).includes(textos.indicio));
});

const hsl1108 = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  return Math.max(r, g, b) - Math.min(r, g, b); // croma
};

test("H1108 CA3: indicios y tramos en color neutro con contraste AA y patrón propio, en los dos temas", () => {
  const { estilo, PALETAS } = estilosMod;
  const claves = ["indicioBaja", "indicioMedia", "indicioAlta", "candidato"];
  for (const paleta of Object.keys(PALETAS)) {
    for (const tema of ["claro", "oscuro"]) {
      for (const clave of claves) {
        const { linea, halo } = estilo(clave, "normal", tema, false, paleta);
        assert.ok(hsl1108(linea.color) < 0.1 && hsl1108(halo.color) < 0.1, `${paleta} ${tema} ${clave}`);
        assert.ok(contraste(linea.color, halo.color) >= 4.5, `${paleta} ${tema} ${clave}`);
        for (const otra of ["viasPecuarias", "caminoActual"]) {
          assert.notEqual(linea.dashArray, estilo(otra, "normal", tema, false, paleta).linea.dashArray, `${clave} frente a ${otra}`);
        }
      }
    }
  }
});

test("H1108 CA5: nombres de capas, controles, rótulos, leyenda y cinta sin «indicio», «candidato» ni «corte»", () => {
  const vetadas = /indicio|candidato|\bcortes?\b/i;
  const t = CONFIG.textos;
  const nombres = [
    ...CONFIG.capas.flatMap((c) => [c.titulo, c.nombre, c.kitNombre]),
    ...CONFIG.grupos.map((g) => g.titulo),
    ...MODOS.flatMap((m) => m.ajustes.map((a) => a.texto)),
    t.leyendaConfianza.titulo, t.leyendaConfianza.frase,
    t.ruta.indicio, t.ruta.sinIndicio, t.ruta.apagado,
    ...Object.values(t.recorrido.cierre), t.sinIndicios, t.sinCandidatos,
    CONFIG.tramos.textos.titulo,
  ].filter((x) => typeof x === "string");
  for (const nombre of nombres) assert.ok(!vetadas.test(nombre), nombre);
});

test("H1108 CA6: la ficha invita a contar cómo está: contacto con avisos apagados, formulario si el aviso es posible", () => {
  const textos = { ...CONFIG.textos, enviarAviso: "Enviar aviso" };
  for (const avisable of [false, true]) {
    const doc = documentoFalso();
    let abierto = 0;
    const vista = crearVista(doc, textos);
    vista.conectar?.({ alAvisar: () => abierto++ });
    const nodo = vista.nodoFichaIndicio(fichaIndicio(propsIndicio(), CONFIG), null, null, null, null, avisable);
    const [invitacion] = porClase862(nodo, "pc-ficha__invitacion");
    const [hijo] = invitacion.children;
    assert.equal(hijo.textContent, "¿Has pasado por aquí? Cuéntanos cómo está");
    if (avisable) {
      assert.equal(hijo.tagName, "button");
      hijo.disparar("click");
      assert.equal(abierto, 1, "el botón abre el formulario");
    } else assert.equal(hijo.getAttribute("href"), "contacto/");
  }
});

test("H1108 CA6: la ficha de una vía también invita, con enlace a contacto", () => {
  const { nodo } = fichaVista524(VIAS524.vias[0]);
  const [invitacion] = porClase862(nodo, "pc-ficha__invitacion");
  assert.equal(invitacion.children[0].textContent, "¿Has pasado por aquí? Cuéntanos cómo está");
  assert.equal(invitacion.children[0].getAttribute("href"), "contacto/");
});

test("H1108 CA2: con solo los revisados encendidos la cinta no pide encender el control, y avisa de que no los pinta", async () => {
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`), encendido: false });
  assert.equal(r.ultimo().apagado, true);
  r.ctl.cambiarCapa("candidatos", true);
  await esperar();
  assert.equal(r.ultimo().apagado, false);
  const textos = { ...TEXTOS_RUTA_865, revisados: CONFIG.textos.ruta.revisados };
  const { doc, vr } = vistaRutaFalsa(textos);
  vr.poner({ ...r.ultimo(), conRevisados: true });
  assert.ok(doc.raiz.textContent.includes(textos.revisados));
  assert.doesNotMatch(doc.raiz.textContent, /sin nada por comprobar/i);
});

// --- historia #1108: grosor según el zoom y zona de toque ------------------------------
test("H1108 ZOOM: el trazo es más fino de lejos que de cerca, sin perder el halo ni el orden entre capas", () => {
  const { factorZoom, estilo, estiloFranjaRecorrer, PALETAS, CLAVES } = estilosMod;
  const zooms = [5, 8, 9, 10, 11, 12, 13, 14, 15, 18];
  for (let i = 1; i < zooms.length; i += 1) assert.ok(factorZoom(zooms[i]) >= factorZoom(zooms[i - 1]));
  assert.ok(factorZoom(9) < factorZoom(15));
  assert.equal(factorZoom(null), factorZoom(18), "sin zoom, el grosor de cerca");
  for (const tema of ["claro", "oscuro"]) {
    for (const paleta of Object.keys(PALETAS)) {
      for (const clave of CLAVES) {
        const lejos = estilo(clave, "normal", tema, false, paleta, 9);
        const cerca = estilo(clave, "normal", tema, false, paleta, 16);
        assert.ok(lejos.linea.weight <= cerca.linea.weight && lejos.halo.weight <= cerca.halo.weight, clave);
        if (/^(viasPecuarias|caminoActual|indicio(Baja|Media|Alta)|candidato)$/.test(clave)) assert.ok(lejos.linea.weight < cerca.linea.weight, clave);
        assert.ok(lejos.linea.weight >= Math.min(1, cerca.linea.weight) && lejos.halo.weight > lejos.linea.weight, clave);
        assert.equal(lejos.linea.dashArray, cerca.linea.dashArray, clave);
      }
    }
    const w = (clave) => estilo(clave, "normal", tema, false, "hiloRoto", 9).linea.weight;
    assert.ok(w("viasPecuarias") > w("caminoActual") && w("indicioAlta") > w("indicioBaja"));
    assert.ok(estiloFranjaRecorrer(false, tema, true, "base", 9).linea.weight < estiloFranjaRecorrer(false, tema, true, "base", 16).linea.weight);
  }
});

test("H1108 ZOOM: mapa.js repinta al cambiar el zoom y la zona de toque no adelgaza con él", () => {
  const { reg, mapa, m } = mapaReal({ dianaPulsables: true });
  m.zoom = 9;
  mapa.anadirCapa("vias_pecuarias", coleccion(propsIndicio()), { clave: "viasPecuarias", orden: 10, alPulsar: () => {} });
  const [halo, linea, diana] = reg.geojsons.slice(-3);
  const lejos = linea.opciones.style(linea.datos.features[0]).weight;
  const toque = diana.opciones.style(diana.datos.features[0]);
  assert.equal(toque.opacity, 0);
  assert.ok(toque.weight >= 16 && toque.weight > lejos * 3, "diana cómoda con el trazo fino");
  m.zoom = 16;
  m.eventos.zoomend();
  const cerca = linea.subcapas[0].ultimoEstilo?.weight ?? linea.subcapas[0].estilos.at(-1).weight;
  assert.ok(cerca > lejos);
  assert.ok(halo.subcapas.length === 1);
});

// --- historia #1112: «Su historia» en la ficha de la vía y la historia de la red -----------------
{
  const { validarRelatos, relatoModelo } = controladorMod;
  const fuente1112 = (extra = {}) => ({ tipo: "boe", nombre: "Norma sintética", url: "https://www.boe.es/x", consultado: "2026-12-05", licencia: "Condiciones sintéticas", ...extra });
  const relato1112 = (titulo = "Relato sintético") => ({
    titulo,
    fragmentos: [
      { tipo: "tradicion", texto: "Lo que se cuenta.", fuentes: [fuente1112()] },
      { tipo: "documentado", texto: "Lo que consta.", fuentes: [fuente1112({ tipo: "bocm", licencia: "solo datos de cita, uso interno" })] },
    ],
    no_localizado: [{ que: "la orden de clasificación", fuentes: [] }],
  });
  const JSON1112 = () => ({ formato: "relatos@1", red: relato1112("La red sintética"), vias: { "vp-2801301": relato1112() } });
  const via1112 = () => validarVias(VIAS405, CONFIG).porTrozo.get("28043|2801301") ?? VIAS405.vias[0];
  const pintar1112 = (ficha) => {
    const doc = documentoFalso();
    const vista = crearVista(doc, { ...CONFIG.textos });
    vista.abrirFicha(ficha);
    return { doc, vista, nodo: doc.elementos["ficha-cuerpo"].children[0] };
  };
  const textos1112 = (nodo) => hijos(nodo).map((n) => n.textContent);
  const fichaDeVia = (historia) => ({
    tipo: "via", nombreCapa: "Vía pecuaria", ficha: fichaDe(VIAS, { nombre: "X" }), atribucion: VIAS.atribucion,
    via: { ...fichaVia(VIAS405.vias[0], NOMBRES405, "aviso", CONFIG), historia },
  });
  const modelo1112 = (r = relato1112()) => relatoModelo(validarRelatos({ formato: "relatos@1", vias: {}, red: r }, CONFIG).red, CONFIG);

  let mapaPendiente = null;
  const conRelatos = async (relatos = JSON1112(), { enlace = {}, config = CONFIG_HEREDADA, modos = null, alPedir = null } = {}) => {
    const peticiones = [];
    const base = cargadorVias405(VIAS405, peticiones);
    const cargarJson = async (ruta) => {
      if (!ruta.endsWith("relatos.json")) return base(ruta);
      peticiones.push(ruta);
      alPedir?.(mapaPendiente);
      if (relatos === "404") throw new Error("HTTP 404");
      return relatos;
    };
    const mapa = crearMapaDoble();
    mapaPendiente = mapa;
    const vista = crearVistaDoble();
    vista.anadidas = [];
    vista.ponerHistoriaVia = (m) => vista.anadidas.push(m);
    vista.rotulosRed = [];
    vista.ponerRelatoRed = (r) => vista.rotulosRed.push(r);
    Object.assign(vista, { ponerModos: () => {}, ponerModoActivo: () => {}, ponerAjustes: () => {}, ponerMas: () => {}, ponerLeyenda: () => {}, anunciar: () => {}, ponerCapaDisponible: () => {} });
    const enlaces = [];
    const ctl = crearControlador({ mapa, cargarJson, vista, config, ...(modos ? { modos } : {}), alCambiarEnlace: (e) => enlaces.push(e) });
    await ctl.iniciar(enlace);
    const pedidas = () => peticiones.filter((r) => r.endsWith("relatos.json")).length;
    const espera = () => new Promise((ok) => setTimeout(ok, 0));
    return { ctl, mapa, vista, enlaces, pedidas, espera };
  };

  test("H1112 CA1: la ficha de la vía añade «Su historia» con documentado, tradición aparte y no localizado", () => {
    const validos = validarRelatos(JSON1112(), CONFIG);
    const ficha = fichaVia(via1112(), NOMBRES405, "aviso", CONFIG, null, validos.porVia.get("vp-2801301"));
    assert.equal(ficha.historia.titulo, "Relato sintético");
    assert.equal(ficha.historia.documentado.length, 1);
    assert.equal(ficha.historia.tradicion.length, 1);
    assert.equal(ficha.historia.noLocalizado[0].texto, "No localizado en las fuentes consultadas: la orden de clasificación.");
    assert.equal(ficha.historia.documentado[0].fuentes[0].detalle, "El BOCM no publica condiciones de reutilización: aquí solo se cita · consultado el 05/12/2026");
    const { nodo } = pintar1112(fichaDeVia(ficha.historia));
    const textos = textos1112(nodo);
    for (const t of ["Su historia", "Relato sintético", "Documentado", "De la tradición", "Lo que consta.", "Lo que se cuenta.", "Fuentes (1)", CONFIG.relatos.textos.aviso]) {
      assert.ok(textos.includes(t), t);
    }
    assert.ok(textos.indexOf("Lo que consta.") < textos.indexOf("Lo que se cuenta."), "documentado antes que tradición");
    assert.ok(!textos.some((t) => t.includes("uso interno")), "la licencia literal del BOCM no se pinta");
    // #1129: sin botón de atajo; «Su historia» va tras los datos básicos.
    assert.ok(!hijos(nodo).some((n) => n.className.includes("pc-ficha__historia")));
    assert.ok(textos.indexOf("Su historia") < textos.indexOf("Ver la vía entera") || textos.indexOf("Ver la vía entera") < 0);
    assert.ok(textos.indexOf("Su historia") < textos.indexOf(CONFIG.fichaVia.textos.competencia));
  });

  test("H1112 CA1: sin relato, sin fichero o con otro formato no aparece nada ni ningún mensaje", async () => {
    for (const mal of [null, 3, [], {}, { formato: "relatos@2", vias: {} }, { formato: "relatos@1" }]) {
      assert.equal(validarRelatos(mal, CONFIG), null);
    }
    const roto = validarRelatos({ formato: "relatos@1", vias: { a: { titulo: "T", fragmentos: [{ tipo: "otro", texto: "x", fuentes: [fuente1112()] }, { tipo: "documentado", texto: "", fuentes: [fuente1112()] }, { tipo: "documentado", texto: "x", fuentes: [] }] } } }, CONFIG);
    assert.equal(roto.porVia.size, 0);
    const { nodo } = pintar1112(fichaDeVia(null));
    assert.ok(!textos1112(nodo).includes("Su historia"));
    for (const caso of ["404", { formato: "otro" }, { formato: "relatos@1", red: null, vias: {} }]) {
      const d = await conRelatos(caso, { enlace: { municipio: A.ine } });
      const antes = d.vista.mensajes.length;
      pulsar(d.mapa, "vias_pecuarias", 0);
      await d.espera();
      assert.equal(d.vista.ficha.via.historia, null);
      assert.deepEqual(d.vista.anadidas, []);
      assert.equal(d.vista.mensajes.length, antes);
      pulsar(d.mapa, "vias_pecuarias", 1);
      await d.espera();
      assert.equal(d.pedidas(), 1, "no se reintenta");
    }
  });

  // Desde #1122 el fichero se pide al arrancar (el botón de la cabecera depende de él), una sola vez.
  test("H1112 CA1: relatos.json se pide una sola vez, al arrancar, también en Historia y Ruta", async () => {
    for (const modo of [null, "cuida", "recorre"]) {
      const d = await conRelatos(JSON1112(), { enlace: { municipio: A.ine, ...(modo ? { modo } : {}) }, modos: modo ? modosDe() : null });
      assert.equal(d.pedidas(), 1);
      pulsar(d.mapa, "vias_pecuarias", 0);
      if (modo === "recorre") pulsar(d.mapa, "vias_pecuarias", 0); // el primer toque elige la vía
      await d.espera();
      assert.equal(d.vista.ficha.tipo, "via", String(modo));
      assert.equal(d.pedidas(), 1);
    }
  });

  test("H1112 CA2: `?relato=red` abre el panel, cerrarlo quita el parámetro y los enlaces de antes no cambian", async () => {
    assert.equal(leerEnlace("?relato=red").relato, "red");
    for (const otro of ["?relato=otra", "?relato=", "?relato=RED", "?relato=red2"]) assert.ok(!("relato" in leerEnlace(otro)), otro);
    assert.equal(escribirEnlace({ municipio: "28043", modo: "ruta", relato: "red" }), "?municipio=28043&modo=ruta&relato=red");
    assert.equal(escribirEnlace({ relato: "x" }), "");
    for (const enlace of ["", "?municipio=28043", "?municipio=28043&tramo=2801301&historia=1", "?municipio=28043&tramo=0123456789abcdef&modo=cuida&vuelo=2009"]) {
      assert.equal(escribirEnlace(leerEnlace(enlace)), enlace);
    }
    const d = await conRelatos(JSON1112(), { enlace: leerEnlace("?relato=red") });
    assert.equal(d.vista.ficha.tipo, "relato");
    assert.equal(d.vista.ficha.nombreCapa, "La historia de la red");
    assert.equal(d.vista.ficha.historia.titulo, "La red sintética");
    assert.equal(d.enlaces.at(-1).relato, "red");
    d.ctl.cerrarFicha();
    assert.equal(d.vista.ficha, null);
    assert.ok(!("relato" in d.enlaces.at(-1)));
    for (const caso of ["404", { formato: "relatos@1", red: null, vias: {} }]) {
      const sin = await conRelatos(caso, { enlace: leerEnlace("?relato=red") });
      assert.ok(!sin.vista.ficha);
      assert.ok(!("relato" in (sin.enlaces.at(-1) ?? {})));
    }
  });

  test("H1112 CA1: en la ficha, el título del relato es un encabezado y se omite si repite el nombre de la vía", () => {
    const repetido = pintar1112(fichaDeVia(modelo1112(relato1112(via1112().nombre))));
    assert.ok(!hijos(repetido.nodo).some((n) => n.className === "pc-relato__titulo"));
    const propio = pintar1112(fichaDeVia(modelo1112()));
    assert.equal(hijos(propio.nodo).find((n) => n.className === "pc-relato__titulo").tagName, "h4");
  });

  test("H1122 CA1: la cabecera lleva el enlace a `?relato=red` con el rótulo de la configuración", () => {
    const html = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "index.html"), "utf8");
    // #1126: la invitación de la cabecera pasa a la tarjeta de Conoce, en el dock.
    const nav = html.match(/<section class="pc-conoce"[\s\S]*?<\/section>/)[0];
    assert.ok(nav.includes(`id="historia-red" href="?relato=red">${CONFIG.relatos.textos.panel}</a>`));
  });

  test("H1122 CA2: el botón abre el panel, sustituye la ficha abierta y pasa la URL a `?relato=red`", async () => {
    const d = await conRelatos(JSON1112(), { enlace: { municipio: A.ine } });
    pulsar(d.mapa, "vias_pecuarias", 0);
    await d.espera();
    assert.equal(d.vista.ficha.tipo, "via");
    assert.equal(await d.ctl.verRelatoRed(), true);
    assert.equal(d.vista.ficha.tipo, "relato");
    assert.equal(d.ctl.estado.seleccion, null);
    assert.equal(d.enlaces.at(-1).relato, "red");
    assert.equal(d.enlaces.at(-1).tramo, null);
    assert.equal(d.pedidas(), 1);
    d.ctl.cerrarFicha();
    assert.ok(!("relato" in d.enlaces.at(-1)));
  });

  test("H1122 CA2: un clic corriente no recarga; con modificadores o botón central sigue el enlace", () => {
    const vista = crearVista(documentoFalso(), { ...CONFIG.textos });
    const clic = (extra) => {
      const e = { button: 0, evitado: false, preventDefault() { this.evitado = true; }, ...extra };
      let abierto = false;
      vista.pulsacionRelatoRed(e, () => { abierto = true; });
      return [e.evitado, abierto];
    };
    assert.deepEqual(clic({}), [true, true]);
    for (const extra of [{ metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { altKey: true }, { button: 1 }]) {
      assert.deepEqual(clic(extra), [false, false]);
    }
  });

  test("H1122 CA3: el botón solo se ofrece con `relatos.json` y su `red`", async () => {
    const con = await conRelatos();
    await con.espera();
    assert.deepEqual(con.vista.rotulosRed, ["La historia de la red"]);
    for (const caso of ["404", { formato: "otro" }, { formato: "relatos@1", red: null, vias: {} }]) {
      const sin = await conRelatos(caso);
      await sin.espera();
      assert.deepEqual(sin.vista.rotulosRed, [null]);
      assert.equal(await sin.ctl.verRelatoRed(), false);
      assert.ok(!sin.vista.ficha);
    }
    const doc = documentoFalso();
    const enlace = (doc.elementos["historia-red"] = new ElementoFalso("a"));
    const vista = crearVista(doc, { ...CONFIG.textos });
    vista.ponerRelatoRed(null);
    assert.ok("hidden" in enlace.atributos);
    vista.ponerRelatoRed("La historia de la red");
    assert.ok(!("hidden" in enlace.atributos));
    const css = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "estilo.css"), "utf8");
    assert.ok(css.includes(".pc-conoce__enlace[hidden] { display: none; }"));
  });

  test("H1122 CA4: el foco va al panel al abrirse desde el botón y vuelve a él al cerrar", () => {
    const doc = documentoFalso();
    const focos = [];
    doc.elementos.ficha.focus = () => focos.push("panel");
    const vista = crearVista(doc, { ...CONFIG.textos });
    // Safari no enfoca el enlace pulsado: el elemento activo sigue siendo la página.
    vista.abrirFicha({ tipo: "relato", nombreCapa: "La historia de la red", historia: modelo1112(), origen: { focus: () => focos.push("boton") } });
    vista.cerrarFicha({ devolverFoco: true });
    assert.deepEqual(focos, ["panel", "boton"]);
  });

  test("H1122 CA4: al cerrar tocando el mapa el foco no vuelve al botón; sí con cerrar y Escape", async () => {
    const doc = documentoFalso();
    const focos = [];
    const vista = crearVista(doc, { ...CONFIG.textos });
    vista.abrirFicha({ tipo: "relato", nombreCapa: "La historia de la red", historia: modelo1112(), origen: { focus: () => focos.push("boton") } });
    vista.cerrarFicha();
    vista.cerrarFicha({ devolverFoco: true }); // y el origen se olvida: no vuelve más tarde
    assert.deepEqual(focos, []);
    const d = await conRelatos();
    const opciones = [];
    d.vista.cerrarFicha = (o) => opciones.push(o);
    await d.ctl.verRelatoRed();
    d.ctl.cerrarFicha({ devolverFoco: true });
    await d.ctl.verRelatoRed();
    d.ctl.cerrarFicha();
    assert.deepEqual(opciones.slice(-2), [{ devolverFoco: true }, undefined]);
    const app = readFileSync(join(FIXTURES, "..", "..", "..", "..", "site", "app.js"), "utf8");
    assert.ok(app.includes("alPulsarFondo: () => controlador?.cerrarFicha(),"));
    assert.equal(app.split("controlador.cerrarFicha({ devolverFoco: true })").length - 1, 2, "botón y Escape");
  });

  test("H1122 apunte: relatos.json se pide con la primera pantalla ya pintada y nada lo espera", async () => {
    const pintadas = [];
    const nunca = new Promise(() => {});
    const carga = conRelatos(nunca, { enlace: { municipio: A.ine }, alPedir: (mapa) => pintadas.push(mapa.r.anadidas.length) });
    let reloj;
    const plazo = new Promise((ok) => (reloj = setTimeout(() => ok(null), 30_000)));
    const d = await Promise.race([carga, plazo]);
    clearTimeout(reloj);
    assert.ok(d !== null, "iniciar no espera a relatos.json");
    assert.ok(d.mapa.r.anadidas.length > 0);
    assert.deepEqual(pintadas, [d.mapa.r.anadidas.length]);
  });

  test("H1112 CA2: `?relato=red` no sustituye una ficha abierta mientras cargaba", async () => {
    let llega;
    const carga = new Promise((ok) => { llega = ok; });
    const pendiente = conRelatos(carga, { enlace: { municipio: A.ine, relato: "red" } });
    const d = await Promise.race([pendiente, new Promise((ok) => setTimeout(ok, 20, null))]);
    assert.equal(d, null, "el visor sigue esperando el fichero");
    pulsar(mapaPendiente, "vias_pecuarias", 0);
    llega(JSON1112());
    const listo = await pendiente;
    assert.equal(listo.vista.ficha.tipo, "via");
    assert.ok(!("relato" in listo.enlaces.at(-1)));
  });

  test("H1112 CA2: el panel de la red se pinta en el contenedor de la ficha, sin botón de GPX", () => {
    const { doc, nodo } = pintar1112({ tipo: "relato", nombreCapa: "La historia de la red", historia: modelo1112() });
    assert.equal(doc.elementos["ficha-tipo"].textContent, "La historia de la red");
    assert.equal(doc.elementos["ficha-titulo"].textContent, "Relato sintético");
    assert.equal(doc.elementos.ficha.dataset.tipo, "relato");
    assert.ok(!hijos(nodo).some((n) => n.className.includes("gpx")));
  });

  test("H1112 CA4: el texto hostil se pinta como texto y solo se enlaza https con noopener noreferrer", () => {
    const hostil = '<script>alert("x")</script>';
    const fuentes = ["https://www.boe.es/ok", "javascript:alert(1)", "http://www.boe.es/x", 'https://a b"', undefined]
      .map((url, i) => fuente1112({ url, nombre: `${hostil} ${i}`, consultado: hostil }));
    const relato = { titulo: hostil, fragmentos: [{ tipo: "documentado", texto: hostil, fuentes }], no_localizado: [{ que: hostil, fuentes }] };
    const { nodo } = pintar1112(fichaDeVia(modelo1112(relato)));
    assert.ok(textos1112(nodo).includes(hostil));
    assert.ok(!hijos(nodo).some((n) => n.tagName === "script"));
    const enlazados = enlaces(nodo).filter((a) => a.getAttribute("href")?.includes("boe") || a.getAttribute("href")?.includes(":"));
    assert.ok(enlazados.length >= 2);
    for (const a of enlazados) {
      assert.match(a.getAttribute("href"), /^https:\/\/\S+$/);
      assert.equal(a.getAttribute("rel"), "noopener noreferrer");
    }
  });

  test("H1112 CA5: los textos fijos llevan marca por huella, sin palabras vetadas, y sin marca no hay sección", async () => {
    const { RELATOS_TEXTOS_VALIDACION } = await importar("config.js");
    const { createHash } = await import("node:crypto");
    const canon = (v) => (v && typeof v === "object" ? `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canon(v[k])}`).join(",")}}` : JSON.stringify(v));
    const huella = createHash("sha256").update(canon(CONFIG.relatos.textos)).digest("hex");
    assert.equal(RELATOS_TEXTOS_VALIDACION.sha256, huella, `huella actual: ${huella}`);
    assert.equal(CONFIG.relatos.validacion, RELATOS_TEXTOS_VALIDACION);
    assert.ok(!RELATOS_TEXTOS_VALIDACION.comentario.includes("://"));
    const todo = JSON.stringify(CONFIG.relatos.textos).toLowerCase();
    for (const palabra of JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]")) assert.ok(!todo.includes(palabra), palabra);
    const sinMarca = { ...CONFIG_HEREDADA, relatos: { ...CONFIG.relatos, validacion: null } };
    assert.equal(relatoModelo(validarRelatos(JSON1112(), CONFIG).red, sinMarca), null);
    const d = await conRelatos(JSON1112(), { enlace: { municipio: A.ine, relato: "red" }, config: sinMarca });
    pulsar(d.mapa, "vias_pecuarias", 0);
    await d.espera();
    assert.equal(d.vista.ficha.via.historia, null);
    assert.equal(d.pedidas(), 0);
  });

  test("H1112 CA1: el relatos.json publicado se lee entero y cada vía tiene su modelo", async () => {
    const json = JSON.parse(await readFile(join(DATOS, "relatos.json"), "utf8"));
    const validos = validarRelatos(json, CONFIG);
    assert.equal(validos.porVia.size, Object.keys(json.vias).length);
    for (const [id, relato] of [["red", validos.red], ...validos.porVia]) {
      const original = id === "red" ? json.red : json.vias[id];
      const modelo = relatoModelo(relato, CONFIG);
      assert.equal(modelo.documentado.length + modelo.tradicion.length, original.fragmentos.length, id);
      for (const f of [...modelo.documentado, ...modelo.tradicion]) {
        for (const fuente of f.fuentes) assert.ok(fuente.url !== null && !fuente.detalle.includes("uso interno"), id);
      }
    }
  });
}

// --- Historia #1126 (ADR 0181): pestañas Conoce, Recorre y Cuida; la comparación, en la ficha -------
const { entidadesVisibles, entidadDelVuelo } = controladorMod;

test("H1126 CA1: la barra tiene exactamente Conoce, Recorre y Cuida, con Conoce activa", async () => {
  assert.deepEqual(MODOS.map((m) => m.nombre), ["Conoce", "Recorre", "Cuida"]);
  const { vista, ctl } = await conModos({ enlace: {}, elegir: false });
  assert.deepEqual(vista.modos.map((m) => m.nombre), ["Conoce", "Recorre", "Cuida"]);
  assert.equal(vista.modoActivo, "conoce");
  assert.equal(ctl.estado.modo, "conoce");
  for (const viejo of ["Caminos", "Ruta", "Historia", "Recorrer"]) {
    assert.ok(!MODOS.some((m) => m.nombre === viejo), viejo);
    assert.notEqual(CONFIG.recorrer.textos.boton, viejo);
  }
});

test("H1126 CA2: Conoce enciende vías y camino, apaga el estado de los caminos y enseña su tarjeta de enlaces", async () => {
  const conoce = MODOS.find((m) => m.id === "conoce");
  assert.equal(conoce.enlaces, true);
  assert.ok(MODOS.filter((m) => m.id !== "conoce").every((m) => m.enlaces !== true));
  const llamadas = [];
  const { ctl } = await conModos();
  const v = visiblesDe(ctl);
  assert.deepEqual(Object.keys(v).filter((id) => v[id]).sort(), ["camino_actual", "vias_pecuarias"]);
  // El controlador dice a la vista cuándo se ve la tarjeta.
  const r = await conModos();
  r.vista.ponerConoce = (visible) => llamadas.push(visible);
  r.ctl.elegirModo("recorre");
  r.ctl.elegirModo("cuida");
  r.ctl.elegirModo("conoce");
  assert.deepEqual(llamadas, [false, false, true]);
  // Vista real: `#conoce` con y sin `hidden`.
  const doc = documentoFalso();
  doc.elementos.conoce = new ElementoFalso("section");
  const vista = crearVista(doc, CONFIG.textos);
  vista.ponerConoce(false);
  assert.equal(doc.elementos.conoce.getAttribute("hidden"), "");
  vista.ponerConoce(true);
  assert.equal(doc.elementos.conoce.getAttribute("hidden"), null);
});

test("H1126 CA3: Recorre lleva la cinta y el seguimiento; el estado de los caminos sigue apagado al entrar", async () => {
  const recorre = MODOS.find((m) => m.id === "recorre");
  assert.equal(recorre.cinta, true);
  assert.equal(recorre.seguimiento, true);
  assert.ok(MODOS.filter((m) => m.id !== "recorre").every((m) => m.cinta !== true && m.seguimiento !== true));
  assert.equal(CONFIG.recorrer.textos.boton, "Seguir mi posición");
  assert.equal(CONFIG.recorrer.textos.botonActivo, "Dejar de seguir");
  const { ctl } = await conModos();
  ctl.elegirModo("recorre");
  assert.deepEqual([ctl.estado.capas.discrepancias.visible, ctl.estado.capas.candidatos.visible], [false, false]);
  assert.throws(() => validarModos([...MODOS.filter((m) => m.id !== "recorre"), { ...recorre, seguimiento: "sí" }], CONFIG.capas, CONFIG.fondos, PALETAS), /seguimiento/);
});

test("H1126 CA4: Cuida enciende las dos capas de tramos con la confianza; al volver se apagan salvo la ficha abierta", async () => {
  const cuida = MODOS.find((m) => m.id === "cuida");
  assert.equal(cuida.confianza, true);
  assert.deepEqual([...cuida.etiquetas].sort(), ["candidatos", "discrepancias"]);
  const { ctl, mapa } = await conModos();
  ctl.elegirModo("cuida");
  assert.deepEqual([ctl.estado.capas.discrepancias.visible, ctl.estado.capas.candidatos.visible], [true, true]);
  assert.equal(mapa.r.etiquetas.discrepancias({ confianza: "alta" }), "Tramo por comprobar · confianza alta");
  for (const otra of ["conoce", "recorre"]) {
    ctl.elegirModo(otra);
    assert.deepEqual([ctl.estado.capas.discrepancias.visible, ctl.estado.capas.candidatos.visible], [false, false], otra);
    ctl.elegirModo("cuida");
  }
  // Con la ficha de un tramo abierta, su capa se conserva al salir de Cuida (#973).
  const h = await conHistoria({ enlace: { municipio: MUNI_864.ine, tramo: TRAMO_862.id, modo: "cuida" } });
  h.ctl.elegirModo("conoce");
  assert.equal(h.ctl.estado.capas.candidatos.visible, true);
  assert.notEqual(h.vista.ficha, null);
});

test("H1126 CA5: la ficha de un tramo con vuelos abre la comparación; cerrarla o cerrar la ficha devuelve fondo y paleta", async () => {
  // El botón de la ficha abre la comparación si existe; si no, el reproductor de siempre.
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  const pulsados = [];
  vista.conectar?.({ alComparar: () => pulsados.push("comparar"), alVerRecorrido: () => pulsados.push("recorrido") });
  const base = { tipo: "candidato", capaId: "candidatos", id: TRAMO_862.id, nombreCapa: "Tramo revisado", ficha: fichaIndicio(TRAMO_862.properties, CONFIG), comparacion: null, recorrido: true };
  for (const [modelo, esperado] of [[{ ...base, comparar: true }, "comparar"], [base, "recorrido"]]) {
    vista.abrirFicha(modelo);
    const [boton] = porClase862(doc.elementos["ficha-cuerpo"], "pc-ficha__recorrido");
    assert.equal(boton.textContent, CONFIG.textos.recorrido.boton);
    boton.disparar("click");
    assert.equal(pulsados.at(-1), esperado);
  }
  // Sin dos controles con el mismo nombre: el de la ficha y el de la tarjeta se llaman distinto.
  assert.notEqual(CONFIG.textos.historia.boton, CONFIG.textos.recorrido.boton);
  assert.ok(!Object.values(CONFIG.textos.historia).some((t) => /Elige un tramo/.test(t)));
  // Cerrar la ficha cierra la comparación y devuelve el fondo y la paleta de antes.
  const h = await conHistoria({ enlace: { municipio: MUNI_864.ine, tramo: TRAMO_862.id, modo: "cuida" } });
  h.ctl.cambiarFondo("mapa");
  h.ctl.abrirComparacion();
  assert.equal(h.ctl.estado.fondo, "ortofoto");
  h.ctl.cerrarFicha();
  assert.equal(h.ctl.estado.fondo, "mapa");
  assert.equal(h.mapa.r.paletas.at(-1), MODOS.find((m) => m.id === "cuida").paleta);
  assert.equal(h.ultimo(), null);
});

test("H1126 CA7: normalizarEnlace traduce cada enlace antiguo a la forma nueva", () => {
  const T = "0123456789abcdef";
  const casos = [
    ["", { municipio: null, tramo: null, modo: null }],
    ["?municipio=28043&modo=caminos", { municipio: "28043", tramo: null, modo: null }],
    ["?municipio=28043&modo=evidencia", { municipio: "28043", tramo: null, modo: null }],
    ["?modo=raro", { municipio: null, tramo: null, modo: null }],
    ["?modo=ruta", { municipio: null, tramo: null, modo: "recorre" }],
    ["?modo=ruta&via=vp-2805201", { municipio: null, tramo: null, modo: "recorre", via: "vp-2805201" }],
    ["?modo=recorre&via=vp-2805201", { municipio: null, tramo: null, modo: "recorre", via: "vp-2805201" }],
    [`?municipio=28043&tramo=${T}&modo=historia`, { municipio: "28043", tramo: T, modo: "cuida", comparar: true }],
    [`?municipio=28043&tramo=${T}&modo=historia&vuelo=2009`, { municipio: "28043", tramo: T, modo: "cuida", vuelo: "2009", comparar: true }],
    ["?municipio=28043&modo=historia&vuelo=2009", { municipio: "28043", tramo: null, modo: null }],
    [`?municipio=28043&tramo=${T}`, { municipio: "28043", tramo: T, modo: "cuida" }],
    [`?municipio=28043&tramo=${T}-2`, { municipio: "28043", tramo: `${T}-2`, modo: "cuida" }],
    ["?municipio=28043&tramo=2804301", { municipio: "28043", tramo: "2804301", modo: null }],
    [`?municipio=28043&tramo=${T}&modo=cuida&vuelo=2017`, { municipio: "28043", tramo: T, modo: "cuida", vuelo: "2017", comparar: true }],
    [`?municipio=28043&tramo=${T}&historia=1`, { municipio: "28043", tramo: T, modo: "cuida", historia: true }],
    ["?relato=red", { municipio: null, tramo: null, modo: null, relato: "red" }],
    ["?modo=cuida&via=vp-2805201", { municipio: null, tramo: null, modo: "cuida" }],
  ];
  for (const [url, esperado] of casos) assert.deepEqual(normalizarEnlace(leerEnlace(url)), esperado, url);
  // Y se reescriben en la forma nueva (sin `comparar`, que no va al enlace).
  const sinComparar = ({ comparar, ...resto }) => resto;
  assert.equal(escribirEnlace(sinComparar(normalizarEnlace(leerEnlace("?municipio=28043&modo=caminos")))), "?municipio=28043");
  assert.equal(escribirEnlace(sinComparar(normalizarEnlace(leerEnlace(`?municipio=28043&tramo=${T}&modo=historia&vuelo=2009`)))), `?municipio=28043&tramo=${T}&modo=cuida&vuelo=2009`);
  assert.equal(escribirEnlace(sinComparar(normalizarEnlace(leerEnlace("?modo=ruta&via=vp-2805201")))), "?modo=recorre&via=vp-2805201");
});

test("H1126 CA7: un enlace antiguo de Historia con tramo abre Cuida con la ficha y la comparación", async () => {
  const h = await conHistoria({ enlace: normalizarEnlace(leerEnlace(`?municipio=${MUNI_864.ine}&tramo=${TRAMO_862.id}&modo=historia&vuelo=2009`)) });
  assert.equal(h.ctl.estado.modo, "cuida");
  assert.notEqual(h.vista.ficha, null);
  assert.equal(h.ultimo().vuelo.periodo, "2009");
  assert.deepEqual(h.enlaces.at(-1), { municipio: MUNI_864.ine, tramo: TRAMO_862.id, modo: "cuida", vuelo: "2009" });
});

test("H1126 CA9: cada atribución visible tiene su entidad en la línea compacta, sin repetir", () => {
  // Una entidad «está» en su atribución si la nombra o si la atribución acaba en su dominio (tabla
  // cerrada de `CONFIG.historia.entidades`); «IGN» vale también por «Instituto Geográfico Nacional».
  const ata = (entidad, atribucion) =>
    atribucion.includes(entidad) ||
    (entidad === "IGN" && atribucion.includes("Instituto Geográfico Nacional")) ||
    CONFIG.historia.entidades.some((e) => e.entidad === entidad && atribucion.trimEnd().endsWith(e.dominio));
  for (const fondo of CONFIG.fondos) {
    assert.equal(typeof fondo.entidad, "string", fondo.id);
    for (const a of fondo.atribuciones) assert.ok(ata(fondo.entidad, a), `${fondo.id}: ${a}`);
  }
  assert.ok(ata(CONFIG.cobertura.entidad, CONFIG.cobertura.atribucion));
  for (const capa of CONFIG.capas.filter((c) => typeof c.atribucion === "string")) {
    assert.equal(typeof capa.entidad, "string", capa.id);
    assert.ok(ata(capa.entidad, capa.atribucion), `${capa.id}: ${capa.atribucion}`);
  }
  // Revisión de #1126: las atribuciones reales de los vuelos publicados en site/datos, con la del
  // vuelo por defecto (el más antiguo, Orto-AMS 1956-1957), que no es del IGN.
  const dir = new URL("../../site/datos/discrepancias/", import.meta.url);
  const vuelos = new Set();
  for (const f of readdirSync(dir).filter((n) => /^\d{5}\.geojson$/.test(n))) {
    for (const m of readFileSync(new URL(f, dir), "utf-8").matchAll(/"atribucion": ?"(Obra derivada de (?:Orto-|PNOA)[^"]*)"/g)) vuelos.add(m[1]);
  }
  const ams = "Obra derivada de Orto-AMS 1956-1957 CC-BY 4.0 ejercito.defensa.gob.es";
  assert.ok(vuelos.has(ams), "el vuelo de 1956-1957 está en los datos publicados");
  assert.equal(entidadDelVuelo(CONFIG, ams), "Ejército de Tierra");
  assert.equal(entidadDelVuelo(CONFIG, "Obra derivada de PNOA 2009 CC-BY 4.0 scne.es"), "IGN");
  assert.equal(entidadDelVuelo(CONFIG, "Vuelo X CC-BY 4.0 otro.example"), "Vuelo X CC-BY 4.0 otro.example", "sin dominio conocido, entera");
  const ortofoto = { fondo: "ortofoto", capas: {}, cortina: { atribucion: ams } };
  assert.deepEqual(entidadesVisibles(CONFIG, ortofoto).slice(0, 2), ["Ejército de Tierra", "IGN"]);
  // Todas las combinaciones de capas visibles y fondo (y con o sin cada vuelo publicado y cobertura).
  const ids = CONFIG.capas.map((c) => c.id);
  for (const a of vuelos) assert.notEqual(entidadDelVuelo(CONFIG, a), a, `${a}: dominio sin entidad`);
  for (let mascara = 0; mascara < 2 ** ids.length; mascara += 7) {
    for (const fondo of CONFIG.fondos) {
      for (const extra of [{}, ...[...vuelos].map((atribucion) => ({ cobertura: true, cortina: { atribucion } }))]) {
        const capas = Object.fromEntries(ids.map((id, i) => [id, { cargada: true, visible: Boolean(mascara & (1 << i)) }]));
        const estado = { fondo: fondo.id, capas, ...extra };
        const entidades = entidadesVisibles(CONFIG, estado);
        assert.equal(new Set(entidades).size, entidades.length, "sin repetir");
        for (const a of atribucionesVisibles(CONFIG, estado)) {
          assert.ok(entidades.some((t) => ata(t, a)), `«${a}» sin entidad (${entidades.join(", ")})`);
        }
      }
    }
  }
});

test("H1126 CA9: el control «Fuentes» de los pies despliega con aria-expanded y Escape lo pliega", () => {
  const doc = documentoFalso();
  const vista = crearVista(doc, CONFIG.textos);
  vista.ponerAtribuciones(["Literal A", "Literal B"], ["IGN", "Paso Común"]);
  for (const id of ["panel-atribucion", "ficha-atribucion"]) {
    const [linea, literal] = doc.elementos[id].children;
    const [entidades, boton] = linea.children;
    assert.equal(entidades.textContent, "IGN · Paso Común");
    assert.equal(boton.tagName, "button");
    assert.equal(boton.textContent, "Fuentes");
    assert.equal(boton.getAttribute("aria-controls"), `${id}-texto`);
    assert.equal(literal.getAttribute("id"), `${id}-texto`);
    assert.equal(literal.textContent, "Literal A · Literal B", "el texto íntegro y literal");
    assert.equal(boton.getAttribute("aria-expanded"), "false");
    assert.equal(literal.getAttribute("hidden"), "");
    boton.disparar("click");
    assert.equal(boton.getAttribute("aria-expanded"), "true");
    assert.equal(literal.getAttribute("hidden"), null);
    let enfocado = false;
    boton.focus = () => (enfocado = true);
    literal.oyentes.keydown({ key: "Escape", stopPropagation() {} });
    assert.equal(boton.getAttribute("aria-expanded"), "false");
    assert.equal(enfocado, true, "el foco vuelve al botón");
  }
});

test("H1126 CA11: las pestañas se recorren con flechas, Inicio y Fin (tabindex itinerante) y anuncian «Pestaña {nombre}»", async () => {
  const doc = documentoFalso();
  doc.elementos.modos = new ElementoFalso("div");
  const vista = crearVista(doc, CONFIG.textos);
  vista.ponerModos(MODOS.map((m) => ({ id: m.id, nombre: m.nombre })), "conoce");
  const botones = doc.elementos.modos.children;
  const enfocados = [];
  for (const b of botones) b.focus = () => enfocados.push(b.getAttribute("data-modo"));
  assert.deepEqual(botones.map((b) => b.getAttribute("tabindex")), ["0", "-1", "-1"]);
  const tecla = (i, key) => botones[i].oyentes.keydown({ key, currentTarget: botones[i], preventDefault() {} });
  tecla(0, "ArrowRight");
  assert.deepEqual(botones.map((b) => b.getAttribute("tabindex")), ["-1", "0", "-1"]);
  tecla(1, "End");
  tecla(2, "ArrowRight");
  tecla(0, "ArrowLeft");
  tecla(2, "Home");
  tecla(0, "a");
  assert.deepEqual(enfocados, ["recorre", "cuida", "conoce", "cuida", "conoce"]);
  assert.equal(CONFIG.textos.modos, "Pestañas del mapa");
  const { ctl, vista: v } = await conModos();
  ctl.elegirModo("cuida");
  assert.deepEqual(v.anuncios, ["Pestaña Cuida"]);
  // Literales nuevos o cambiados: sin palabras vetadas ni el vocabulario retirado en #1125.
  const vetadas = JSON.parse(process.env.VISOR_BANNED_WORDS ?? "[]");
  const retirado = /indicio|\ba verificar|candidato|\bcortes?\b|cortad[oa]s?|cerrad[oa]s?|denuncia|sospecha/i;
  const literales = [
    ...MODOS.map((m) => m.nombre), CONFIG.textos.modos, CONFIG.textos.modoActivo, CONFIG.textos.ajustes,
    CONFIG.recorrer.textos.boton, CONFIG.recorrer.textos.botonActivo, ...Object.values(CONFIG.textos.historia),
  ];
  for (const t of literales) {
    for (const w of vetadas) assert.ok(!norm866(t).includes(norm866(w)), `${w} en «${t}»`);
    assert.doesNotMatch(t, retirado, t);
  }
});

test("H1126 CA12: cambiar de pestaña cierra la comparación y aplica fondo y paleta de la nueva; la ficha sigue", async () => {
  const h = await conHistoria({ enlace: COMPARANDO_864({ vuelo: "2009" }) });
  assert.equal(h.ultimo().vuelo.periodo, "2009");
  h.ctl.cambiarFondo("mapa");
  assert.equal(h.ctl.estado.fondo, "ortofoto", "con la comparación abierta el fondo no cambia");
  h.ctl.elegirModo("recorre");
  const recorre = MODOS.find((m) => m.id === "recorre");
  assert.equal(h.ultimo(), null, "sin tarjeta");
  assert.equal(h.mapa.r.quitadasCortina, 1, "sin cortina");
  assert.ok(!("vuelo" in h.enlaces.at(-1)), "sin vuelo=");
  assert.equal(h.ctl.estado.fondo, recorre.fondo);
  assert.equal(h.mapa.r.paletas.at(-1), recorre.paleta);
  assert.notEqual(h.vista.ficha, null, "la ficha del tramo sigue abierta");
  assert.equal(h.enlaces.at(-1).tramo, TRAMO_862.id);
  h.ctl.cambiarFondo("ortofoto");
  assert.equal(h.ctl.estado.fondo, "ortofoto", "fuera de la comparación, el fondo vuelve a ser de la persona");
});

test("H1126 CA13: el vuelo del enlace sobrevive a la carga; uno que no está se ignora y sin tramo no cuenta", async () => {
  // Cargador con la colección del municipio retenida hasta que el test la suelta.
  const { cargar } = cargadorCandidatos(copia(COL_862));
  let soltar;
  const retenida = new Promise((r) => (soltar = r));
  const lento = async (ruta) => {
    if (ruta.endsWith(RUTA_CAND)) await retenida;
    return cargar(ruta);
  };
  const mapa = crearMapaDoble();
  Object.assign(mapa, { ponerPaleta() {}, ponerEtiquetas() {}, encuadreActual: () => null, zoomActual: () => 15, ponerCortina: (o) => (mapa.r.cortinas = [...(mapa.r.cortinas ?? []), o]), quitarCortina() {} });
  const vista = crearVistaDoble();
  const tarjeta = [];
  const historia = { modelo: modeloCortina, zoomMinimo: 13, textos: TEXTOS_864, fondo: "ortofoto", paleta: "hiloFino", vista: { poner: (m) => tarjeta.push(m), avisarVuelo() {} } };
  const recorridos = { ficha: fichaRecorrido, abrir: () => ({ cerrar() {} }) };
  const enlaces = [];
  const config = { ...CONFIG, zona: Object.freeze({ ...CONFIG.zona, zoomMinimo: null }) };
  const ctl = crearControlador({ mapa, cargarJson: lento, vista, config, modos: modosDe(MODOS), recorridos, historia, alCambiarEnlace: (e) => enlaces.push(e) });
  const arranque = ctl.iniciar(normalizarEnlace(leerEnlace(`?municipio=${MUNI_864.ine}&tramo=${TRAMO_862.id}&modo=cuida&vuelo=2017`)));
  await esperar();
  assert.ok(!enlaces.some((e) => e.vuelo !== undefined && e.vuelo !== "2017"), "mientras carga, el vuelo pedido no se pisa");
  soltar();
  await arranque;
  await esperar();
  assert.equal(tarjeta.at(-1).vuelo.periodo, "2017", "no el más antiguo");
  assert.equal(mapa.r.cortinas.at(-1).capaWms, "PNOA2017");
  assert.equal(enlaces.at(-1).vuelo, "2017");
  // Un periodo que no está en la tabla se ignora (se ve el más antiguo y el enlace lo dice).
  const malo = await conHistoria({ enlace: normalizarEnlace(leerEnlace(`?municipio=${MUNI_864.ine}&tramo=${TRAMO_862.id}&modo=cuida&vuelo=1800`)) });
  assert.equal(malo.ultimo().vuelo.periodo, "1956-1957");
  assert.notEqual(malo.enlaces.at(-1).vuelo, "1800");
  // Un `vuelo=` sin tramo no abre nada.
  assert.ok(!("vuelo" in leerEnlace(`?municipio=${MUNI_864.ine}&modo=cuida&vuelo=2017`)));
  const sinTramo = await conHistoria({ enlace: normalizarEnlace(leerEnlace(`?municipio=${MUNI_864.ine}&modo=cuida&vuelo=2017`)) });
  assert.ok(!sinTramo.ultimo(), "sin tarjeta");
  assert.equal(sinTramo.mapa.r.cortinas.length, 0);
});

// --- Historia #1127: tarjeta de Cuida (recuento, lista y puntos) ------------------------------
const { modeloCuida, medidaDeTramo } = controladorMod;
const TC = CONFIG.textos.cuida;
const CUIDA_M = "90001";
const lineaC = (id, x, largo, props) => ({
  type: "Feature",
  id,
  properties: props,
  geometry: { type: "LineString", coordinates: [[x, 0.5], [x + largo, 0.5]] },
});
const informativo = { textos: [Object.values(CONFIG.textos.informativos)[0]] };
const REVISADO = { estado: "revisado", texto: CONFIG.textos.revisionIndicios.revisado };
const INDICIOS_C = [
  lineaC("d-baja", 0.1, 0.002, propsIndicio({ confianza: "baja" })),
  lineaC("d-alta", 0.2, 0.001, propsIndicio({ confianza: "alta", revision: REVISADO })),
  lineaC("d-info", 0.3, 0.001, propsIndicio({ confianza: "alta", revision: REVISADO, informativo })),
  lineaC("d-nada", 0.4, 0.05, propsIndicio({ confianza: undefined })),
];
const CANDIDATOS_C = [lineaC("c-media", 0.5, 0.001, { ...copia(PUBLICADO.features[0].properties), confianza: "media" })];

function cargadorCuida({ fallan = [], sinTramos = false, retener = null } = {}) {
  const indice = {
    municipios: [
      {
        ine: CUIDA_M,
        nombre: "Zona 1",
        bbox: [0, 0, 1, 1],
        capas: sinTramos ? {} : { discrepancias: `discrepancias/${CUIDA_M}.geojson`, candidatos: `candidatos/${CUIDA_M}.geojson` },
      },
    ],
  };
  return async (ruta) => {
    const rel = sinPrefijo(ruta);
    if (rel.startsWith("kit/")) return { municipios: [] };
    if (rel === "indice.json") return indice;
    if (rel === "cobertura.geojson") return { type: "FeatureCollection", features: [] };
    if (retener && rel.startsWith("discrepancias/")) await retener;
    if (fallan.some((p) => rel.startsWith(p))) throw new Error("HTTP 500");
    if (rel.startsWith("discrepancias/")) return { type: "FeatureCollection", features: copia(INDICIOS_C) };
    if (rel.startsWith("candidatos/")) return { ...copia(PUBLICADO), features: copia(CANDIDATOS_C) };
    return cargarJsonFixture(ruta);
  };
}

async function cuida(opciones = {}, { municipio = CUIDA_M, modo = "cuida" } = {}) {
  const mapa = crearMapaDoble();
  mapa.ponerPuntosTramos = (lista, alPulsar) => Object.assign(mapa.r, { puntos: lista, alPulsarPunto: alPulsar });
  const vista = crearVistaDoble();
  const tarjetas = [];
  Object.assign(vista, { ponerCuida: (m) => tarjetas.push(m), origenCuida: (clave) => ({ clave }), anuncios: [], anunciar: (t) => vista.anuncios.push(t) });
  const enlaces = [];
  const ctl = crearControlador({ mapa, cargarJson: cargadorCuida(opciones), vista, config: CONFIG, modos: modosDe(MODOS), alCambiarEnlace: (e) => enlaces.push(e) });
  const arranque = ctl.iniciar({ modo, ...(municipio ? { municipio } : {}) });
  if (!opciones.retener) await arranque;
  return { mapa, vista, ctl, tarjetas, enlaces, arranque, ultima: () => tarjetas.at(-1) };
}

const nodosDe = (nodo) => [nodo, ...(nodo.children ?? []).flatMap(nodosDe)];
function documentoCuida() {
  const doc = documentoFalso();
  const seccion = new ElementoFalso("section");
  const base = doc.getElementById;
  doc.getElementById = (id) => (id === "cuida" ? seccion : base(id));
  const vista = crearVista(doc, { ...CONFIG.textos });
  return { vista, seccion, porClase: (c) => nodosDe(seccion).filter((n) => String(n.className).split(" ").includes(c)) };
}
const modeloDeVista = (extra = {}) => ({
  estado: "ok",
  ine: CUIDA_M,
  municipio: "Zona 1",
  ...modeloCuida({ discrepancias: INDICIOS_C.map((f) => ({ idMapa: `${CUIDA_M}:${f.id}`, feature: f })), candidatos: CANDIDATOS_C.map((f) => ({ idMapa: f.id, feature: f })), config: CONFIG }),
  invertido: false,
  conKit: false,
  ...extra,
});

test("H1127 CA1: la tarjeta lleva la frase, con «cuéntanos cómo está» enlazado a contacto/", () => {
  const { vista, porClase } = documentoCuida();
  vista.ponerCuida(modeloDeVista());
  assert.equal(porClase("pc-cuida__frase")[0].textContent, TC.frase);
  assert.equal(porClase("pc-cuida__enlace")[0].getAttribute("href"), "contacto/");
  assert.equal(porClase("pc-cuida__enlace")[0].textContent, "cuéntanos cómo está");
});

test("H1127 CA2: N y M, con singular, sin depender de los interruptores", async () => {
  const r = await cuida();
  assert.equal(r.ultima().estado, "ok");
  assert.equal(r.ultima().recuento, "4 por comprobar · 2 revisados por una persona");
  for (const id of ["discrepancias", "candidatos"]) r.ctl.cambiarCapa(id, false);
  assert.equal(r.ultima().recuento, "4 por comprobar · 2 revisados por una persona");
  const uno = modeloCuida({ discrepancias: [{ idMapa: "a", feature: INDICIOS_C[1] }], config: CONFIG });
  assert.equal(uno.recuento, "1 por comprobar · 1 revisado por una persona");
  r.ctl.verEspana();
  assert.equal(r.ultima().estado, "sin_municipio");
});

test("H1127 CA3: una fila por tramo con confianza, longitud, nombre o etiqueta y la marca de revisión", () => {
  const conTramo = lineaC("e", 0.1, 0.001, propsIndicio({ confianza: "alta", tramo: { estado: "con_eje", via: "vp-1", km_inicio: 0.5, km_fin: 1.7, longitud_m: 1200, muy_corto: false, rotulo: "r", aviso: "a" } }));
  const m = modeloCuida({ discrepancias: [{ idMapa: "x:e", feature: conTramo }], nombreVia: () => "Vereda X", config: CONFIG });
  const [fila] = m.filas;
  assert.equal(fila.nombre, "Vereda X · km 0,5–1,7");
  assert.equal(modeloCuida({ discrepancias: [{ idMapa: "x:e", feature: conTramo }], config: CONFIG }).filas[0].nombre, conTramo.properties.etiqueta ?? TC.titulo, "sin nombre de vía, la etiqueta publicada");
  const { vista, porClase } = documentoCuida();
  vista.ponerCuida(modeloDeVista());
  const filas = porClase("pc-cuida__fila");
  assert.equal(filas.length, 4, "el informativo no entra");
  for (const f of filas) assert.equal(f.tagName, "button");
  assert.match(filas[0].textContent, /Confianza alta/);
  assert.match(filas[0].textContent, /\d m/);
  assert.match(filas[0].textContent, /Revisado por una persona/);
  assert.match(filas.at(-1).textContent, /Sin dato de confianza/);
  assert.doesNotMatch(filas.at(-1).textContent, /Revisado/);
});

test("H1127 CA4: orden por confianza y longitud; el control lo invierte y lo anuncia", async () => {
  const r = await cuida();
  const orden = () => r.ultima().filas.map((f) => f.idMapa.replace(`${CUIDA_M}:`, ""));
  assert.deepEqual(orden(), ["d-alta", "c-media", "d-baja", "d-nada"]);
  r.ctl.invertirOrdenCuida();
  assert.deepEqual(orden(), ["d-baja", "c-media", "d-alta", "d-nada"], "sin dato, siempre al final");
  assert.equal(r.vista.anuncios.at(-1), TC.ordenMenos);
  r.ctl.invertirOrdenCuida();
  assert.equal(r.vista.anuncios.at(-1), TC.ordenMas);
  const largos = modeloCuida({ discrepancias: [["corto", 0.001], ["largo", 0.01]].map(([id, l]) => ({ idMapa: id, feature: lineaC(id, 0, l, propsIndicio({ confianza: "alta" })) })), config: CONFIG });
  assert.deepEqual(largos.filas.map((f) => f.idMapa), ["largo", "corto"]);
});

test("H1127 CA5: pulsar una fila acerca, abre la ficha, enciende la capa y pone tramo= en el enlace", async () => {
  const r = await cuida();
  r.ctl.cambiarCapa("candidatos", false);
  const origen = { focus() {} };
  assert.equal(r.ctl.abrirTramoDeCapa("candidatos", "c-media", origen), true);
  assert.equal(r.ctl.estado.capas.candidatos.visible, true);
  assert.equal(r.vista.ficha.origen, origen, "el foco vuelve a la fila al cerrar");
  assert.equal(r.enlaces.at(-1).tramo, "c-media");
  assert.equal(r.ctl.abrirTramoDeCapa("discrepancias", `${CUIDA_M}:d-alta`, origen), true);
  assert.equal(r.enlaces.at(-1).tramo, "d-alta");
  const antes = r.ultima().filas.map((f) => f.clave);
  r.ctl.cerrarFicha({ devolverFoco: true });
  assert.deepEqual(r.ultima().filas.map((f) => f.clave), antes);
  // La vista no rehace la lista si las filas no cambian (conserva desplazamiento y foco).
  const { vista, porClase } = documentoCuida();
  vista.ponerCuida(modeloDeVista());
  const [primera] = porClase("pc-cuida__fila");
  vista.ponerCuida(modeloDeVista());
  assert.equal(porClase("pc-cuida__fila")[0], primera);
  const llamadas = [];
  vista.conectar({ alAbrirTramoCuida: (capa, id, o) => llamadas.push([capa, id, typeof o.focus]) });
  primera.disparar("click");
  assert.deepEqual(llamadas, [["discrepancias", `${CUIDA_M}:d-alta`, "function"]]);
});

test("H1127 CA6: sin municipio, cargando, sin tramos y fichero caído, sin cifras parciales", async () => {
  const sin = await cuida({}, { municipio: null });
  assert.equal(sin.ultima().estado, "sin_municipio");
  assert.equal(sin.ultima().filas.length, 0);
  let soltar;
  const retener = new Promise((r) => (soltar = r));
  const lento = await cuida({ retener });
  await esperar();
  assert.equal(lento.ultima().estado, "cargando");
  soltar();
  await lento.arranque;
  assert.equal(lento.ultima().estado, "ok");
  const vacio = await cuida({ sinTramos: true });
  assert.equal(vacio.ultima().estado, "vacio");
  assert.match(vacio.ultima().mensaje, /No hay tramos por comprobar publicados en Zona 1\. Eso no quiere decir que todo esté comprobado\./);
  for (const fallan of [["discrepancias/"], ["candidatos/"]]) {
    const roto = await cuida({ fallan });
    assert.equal(roto.ultima().estado, "error", String(fallan));
    assert.equal(roto.ultima().recuento, undefined);
    assert.equal(roto.ultima().filas.length, 0);
    assert.equal(roto.mapa.r.puntos.length, 0);
  }
  const { vista, porClase } = documentoCuida();
  vista.ponerCuida({ estado: "cargando", ine: CUIDA_M, municipio: "Zona 1", filas: [] });
  assert.equal(porClase("pc-cuida__recuento")[0].textContent, "Cargando…");
  vista.ponerCuida({ estado: "sin_municipio", filas: [] });
  assert.equal(porClase("pc-cuida__recuento")[0].textContent, TC.elegir);
  assert.equal(porClase("pc-cuida__panel")[0].getAttribute("hidden"), "");
});

test("H1127 CA7: «Kit de campo» solo con kit y lleva a la sección", () => {
  const { vista, porClase } = documentoCuida();
  vista.ponerCuida(modeloDeVista());
  assert.equal(porClase("pc-cuida__kit")[0].getAttribute("hidden"), "");
  vista.ponerCuida(modeloDeVista({ conKit: true }));
  assert.equal(porClase("pc-cuida__kit")[0].getAttribute("hidden"), null);
  let veces = 0;
  vista.conectar({ alVerKit: () => (veces += 1) });
  porClase("pc-cuida__kit")[0].disparar("click");
  assert.equal(veces, 1);
});

test("H1127 CA8: un punto en el medio de cada tramo, solo con zoom menor que 14 y solo en Cuida", async () => {
  assert.deepEqual(medidaDeTramo({ type: "LineString", coordinates: [[0, 0], [1, 0], [3, 0]] }).medio, [1.5, 0]);
  const r = await cuida();
  assert.equal(r.mapa.r.puntos.length, 4);
  assert.deepEqual(r.mapa.r.puntos.map((p) => p.clave).sort(), r.ultima().filas.map((f) => f.clave).sort());
  r.mapa.r.alPulsarPunto(r.mapa.r.puntos[0]);
  assert.equal(r.vista.ficha.origen.clave, r.mapa.r.puntos[0].clave, "lo mismo que su fila");
  r.ctl.elegirModo("conoce");
  assert.equal(r.mapa.r.puntos.length, 0);
  assert.equal(r.ultima(), null);

  const { reg, mapa, m } = mapaReal();
  const marcas = [];
  globalThis.L.circleMarker = (latlng, o) => {
    const capa = { latlng, opciones: o, eventos: {}, on(e, f) { this.eventos[e] = f; return this; } };
    marcas.push(capa);
    return capa;
  };
  const pulsados = [];
  m.zoom = 12;
  mapa.ponerPuntosTramos([{ clave: "a", lonlat: [1, 2] }], (p) => pulsados.push(p.clave));
  assert.equal(marcas.length, 2, "punto y diana");
  assert.deepEqual(marcas[0].latlng, [2, 1]);
  assert.equal(marcas[0].opciones.fillColor, "#f5f5f5");
  assert.equal(marcas[0].opciones.color, "#24272a");
  marcas[1].eventos.click({});
  assert.deepEqual(pulsados, ["a"]);
  const dibujado = reg.grupos.at(-1);
  assert.ok(m.presentes.has(dibujado));
  m.zoom = 14;
  m.eventos.zoomend();
  assert.ok(!m.presentes.has(dibujado), "al acercar desaparecen");
});

test("H1127 CA9: la lista se despliega con aria-expanded y vuelve plegada con otro municipio", () => {
  const { vista, seccion, porClase } = documentoCuida();
  vista.ponerCuida(modeloDeVista());
  const [boton] = porClase("pc-cuida__desplegar");
  assert.equal(boton.getAttribute("aria-expanded"), "false");
  boton.disparar("click");
  assert.equal(boton.getAttribute("aria-expanded"), "true");
  assert.equal(boton.textContent, TC.ocultarLista);
  assert.equal(seccion.getAttribute("data-lista"), "abierta");
  vista.ponerCuida(modeloDeVista({ ine: "90002" }));
  assert.equal(boton.getAttribute("aria-expanded"), "false");
  vista.ponerCuida(null);
  assert.equal(seccion.getAttribute("hidden"), "");
});

test("H1127 CA10: fuera de Cuida el estado de los caminos sigue apagado", async () => {
  const r = await cuida({}, { modo: "conoce" });
  assert.equal(r.ctl.estado.capas.discrepancias.visible, false);
  assert.equal(r.ctl.estado.capas.candidatos.visible, false);
  assert.ok(r.tarjetas.every((t) => t === null));
});

// --- historia #1135: rótulos sin duplicados -----------------------------------------------

const capaRotulos = (reg) => reg.tiles.filter((t) => t.datos === ORTO.rotulos);
const nivelPedido = (capa, zoom) => capa._clampZoom(zoom);

test("H1135 CA1: a zoom 14 los rótulos se piden en el nivel 13", () => {
  const { reg } = mapaReal();
  const [capa] = capaRotulos(reg);
  assert.equal(nivelPedido(capa, 14), 13);
  // Respeta el ajuste propio de Leaflet (maxNativeZoom y compañía) antes de saltar el nivel.
  const previa = instalarLFalso();
  const tileLayer = globalThis.L.tileLayer;
  globalThis.L.tileLayer = (url, opciones) => Object.assign(tileLayer(url, opciones), { _clampZoom: (z) => Math.min(z, 14) });
  crearMapa("contenedor", { fondos: CONFIG.fondos, fondoInicial: CONFIG.fondoInicial, encuadreInicial: CONFIG.espana });
  assert.equal(capaRotulos(previa)[0]._clampZoom(19), 13);
});

test("H1135 CA2: una sola capa de rótulos, desde el 7, y los demás zooms como antes", () => {
  const { reg } = mapaReal();
  const capas = capaRotulos(reg);
  assert.equal(capas.length, 1, "una capa: Leaflet conserva las teselas anteriores mientras carga");
  assert.equal(capas[0].opciones.minZoom, 7);
  assert.equal(capas[0].opciones.maxZoom, ORTO.maxZoom);
  assert.equal(capas[0].opciones.maxNativeZoom, undefined);
  for (let z = 7; z <= ORTO.maxZoom; z += 1) assert.equal(nivelPedido(capas[0], z), z === 14 ? 13 : z, `zoom ${z}`);
});

test("H1135 CA3: la ortofoto y el fondo «Mapa» no saltan niveles y cambiar de fondo quita los rótulos", () => {
  const { reg, mapa, m } = mapaReal();
  for (const url of [ORTO.url, MAPA.url]) assert.equal(reg.tiles.find((t) => t.datos === url)._clampZoom, undefined);
  const [capa] = capaRotulos(reg);
  mapa.ponerFondo("ortofoto");
  assert.ok(m.hasLayer(capa));
  mapa.ponerFondo("mapa");
  assert.ok(!m.hasLayer(capa));
});

// --- Historia #1129: resumen del municipio, tramos en la ficha de vía y encuadre de Recorre ------

const T1129 = CONFIG.textos.municipio;
const trozo1129 = (municipio, parte, astilla = false) => ({ municipio, id: "x", parte_del_tramo: parte, astilla });
const vias1129 = () =>
  new Map([
    ["vp-1", { id: "vp-1", longitud_idem_m: 10000, trozos: [trozo1129("28001", 0.5), trozo1129("28001", 0.2), trozo1129("28002", 0.3)] }],
    ["vp-2", { id: "vp-2", longitud_idem_m: 4000, trozos: [trozo1129("28001", 1)] }],
    ["vp-3", { id: "vp-3", longitud_idem_m: 9000, trozos: [trozo1129("28001", 0.1, true)] }],
  ]);
const tramo1129 = (id, via, extra = {}) => ({
  type: "Feature", id,
  geometry: { type: "LineString", coordinates: [[-3.5, 40], [-3.501, 40.001]] },
  properties: {
    confianza: "media", etiqueta: "Cobertura parcial entre fuentes",
    tramo: { estado: "con_eje", via, km_inicio: 1, km_fin: 2, longitud_m: 1000, muy_corto: false, rotulo: "km 1,0–2,0 · x", aviso: "a" },
    ...extra,
  },
});

test("H1129 CA1: vías con trozo no astilla, km por parte del tramo y relatos de esas vías", () => {
  const r = controladorMod.resumenMunicipio({ ine: "28001", vias: vias1129(), relatos: new Map([["vp-1", {}], ["vp-3", {}]]) });
  assert.equal(r.vias, 2);
  assert.ok(Math.abs(r.km - 11) < 1e-9);
  assert.equal(r.relatos, 1);
  assert.equal(controladorMod.resumenMunicipio({ ine: "28009", vias: vias1129() }).vias, 0);
});

test("H1129 CA4: los tramos de una vía salen de sus municipios, sin repetidos ni informativos ni de otras vías", () => {
  const informativo = tramo1129("i", "vp-1", { informativo: CONFIG.textos.informativos ? {} : undefined });
  const filas = controladorMod.tramosDeVia(
    "vp-1",
    [{ ine: "28002", features: [tramo1129("a", "vp-1"), tramo1129("b", "vp-2")] }, { ine: "28001", features: [tramo1129("a", "vp-1"), tramo1129("c", "vp-1", { confianza: "alta" })] }],
    CONFIG,
  );
  assert.deepEqual(filas.map((f) => [f.ine, f.id, f.nombre]), [["28001", "c", "km 1–2"], ["28002", "a", "km 1–2"]]);
});

const datos1129 = async (ruta) => JSON.parse(await readFile(join(DATOS, ruta.replace(/^datos\//, "")), "utf8"));
async function visor1129({ enlace = {}, fallar = () => false, cargar = datos1129 } = {}) {
  const mapa = crearMapaDoble();
  const vista = crearVistaDoble();
  Object.assign(vista, {
    ponerModos: () => {}, ponerModoActivo: () => {}, ponerAjustes: () => {}, ponerMas: () => {}, ponerLeyenda: () => {},
    anunciar: () => {}, ponerCapaDisponible: () => {}, ponerResumenMunicipio: (m) => (vista.resumen = m),
    ponerTramosVia: (m) => (vista.tramosVia = m), ponerCuida: (m) => (vista.cuida = m),
  });
  let enCurso = 0;
  const cargarJson = async (ruta) => {
    if (fallar(ruta)) throw new Error("HTTP 404");
    enCurso++;
    try {
      return await cargar(ruta);
    } finally {
      enCurso--;
    }
  };
  const ctl = crearControlador({ mapa, cargarJson, vista, config: CONFIG, modos: modosDe() });
  await ctl.iniciar(enlace);
  // Hasta que no quede ninguna lectura pendiente durante varias vueltas (en CI el disco va lento).
  const asentar = async () => {
    for (let quietas = 0; quietas < 20; quietas = enCurso === 0 ? quietas + 1 : 0) await new Promise((ok) => setTimeout(ok, 1));
  };
  await asentar();
  return { ctl, mapa, vista, asentar };
}
const INE1129 = "28043";

test("H1129 CA1: en Conoce el resumen del municipio lleva vías, km, relatos y el recuento de Cuida", async () => {
  const d = await visor1129({ enlace: { municipio: INE1129 } });
  const r = d.vista.resumen;
  assert.equal(r.titulo, "En Colmenar de Oreja");
  assert.match(r.lineas[0], /^\d+ vías pecuarias$/);
  assert.match(r.lineas[1], /^unos \d+ km$/);
  assert.match(r.lineas[2], /^\d+ relatos?$/);
  assert.equal(r.error, null);
  // CA2: el mismo número que Cuida, sin encender la capa ni dibujar nada.
  assert.equal(d.ctl.estado.capas.discrepancias.visible, false);
  assert.equal(d.ctl.estado.capas.candidatos.visible, false);
  assert.ok(!d.mapa.r.mostradas.some((m) => m.includes?.("discrepancias") && m.includes?.(true)));
  d.ctl.verCuida();
  await d.asentar();
  assert.equal(d.ctl.estado.modo, "cuida");
  assert.equal(d.vista.resumen, null);
  assert.equal(r.tramos, `${d.vista.cuida.n} tramos por comprobar`);
});

test("H1129 CA3: sin vías se dice y se omiten km y relatos; con un fichero caído no hay recuento parcial", async () => {
  const sinVias = await visor1129({
    enlace: { municipio: INE1129 },
    cargar: async (ruta) => (ruta.endsWith("vias.json") ? { ...(await datos1129(ruta)), vias: [] } : datos1129(ruta)),
  });
  assert.equal(sinVias.vista.resumen.sinVias, "En la cartografía que usamos no figuran vías pecuarias aquí.");
  assert.deepEqual(sinVias.vista.resumen.lineas, []);
  const caido = await visor1129({ enlace: { municipio: INE1129 }, fallar: (r) => r.includes(`discrepancias/${INE1129}`) });
  assert.equal(caido.vista.resumen.tramos, null);
  assert.match(caido.vista.resumen.error, /No se pudieron cargar/);
  const sinFichero = await visor1129({ enlace: { municipio: INE1129 }, fallar: (r) => r.endsWith("vias.json") });
  assert.deepEqual(sinFichero.vista.resumen.lineas, []);
  assert.match(sinFichero.vista.resumen.error, /No se pudieron cargar/);
  const sinTramos = await visor1129({
    enlace: { municipio: INE1129 },
    cargar: async (ruta) => (/discrepancias\/|candidatos\//.test(ruta) ? { ...(await datos1129(ruta)), features: [] } : datos1129(ruta)),
  });
  assert.equal(sinTramos.vista.resumen.tramos, null);
  assert.equal(sinTramos.vista.resumen.error, null);
});

test("H1129 CA4: la ficha de una vía cuenta sus tramos, remite a Cuida para los revisados y cada fila abre el suyo", async () => {
  const d = await visor1129({ enlace: { municipio: INE1129, tramo: "2801301" } });
  const m = d.vista.tramosVia;
  assert.match(m.texto, /^Esta vía tiene \d+ tramos por comprobar$/);
  assert.equal(m.filas.length, Number(m.texto.match(/\d+/)[0]));
  assert.match(m.revisados, /^Colmenar de Oreja tiene además \d+ tramos revisados por una persona, sin vía asignada\.$/);
  for (const f of m.filas) assert.equal(f.municipio !== undefined, f.ine !== INE1129, "solo la fila de otro municipio lo lleva");
  assert.ok(m.filas.some((f) => f.municipio === "Aranjuez"));
  d.ctl.abrirTramoDeVia(m.filas[0].ine, m.filas[0].id);
  await d.asentar();
  assert.equal(d.vista.ficha.tipo, "indicio");
  assert.equal(d.vista.ficha.id, m.filas[0].id);
});

test("H1129 CA4: sin tramos no aparece nada; la lista se despliega con aria-expanded", async () => {
  const d = await visor1129({
    enlace: { municipio: INE1129, tramo: "2801301" },
    cargar: async (ruta) => (ruta.includes("discrepancias/") ? { ...(await datos1129(ruta)), features: [] } : datos1129(ruta)),
  });
  assert.equal(d.vista.tramosVia, undefined);
  const doc = documentoFalso();
  const abiertos = [];
  const vista = crearVista(doc, CONFIG.textos);
  vista.conectar?.({ alAbrirTramoVia: (ine, id) => abiertos.push([ine, id]) });
  const ficha = { tipo: "via", nombreCapa: "Vía pecuaria", ficha: fichaDe(VIAS, { nombre: "X" }), atribucion: VIAS.atribucion, via: { id: "vp-1", nombre: "X", recorre: "Recorre: X.", longitud: null, anchura: "a", ordenes: [], estadoJuridico: null, tipoVia: null, competencia: "c", continuacion: null, contextoRetirado: null, historia: null, paginaHistoria: null, aviso: "av", boton: "b", tipo: null } };
  vista.abrirFicha(ficha);
  vista.ponerTramosVia({ texto: "Esta vía tiene 1 tramo por comprobar", verlos: T1129.verlos, ocultarlos: T1129.ocultarlos, lista: T1129.viaLista, verEnCuida: T1129.verEnCuida, revisados: null, filas: [{ ine: "28001", id: "a", nombre: "km 1–2", confianzaTexto: "Confianza media", longitud: "1 km", revisado: false }] });
  const todos = hijos(doc.elementos["ficha-cuerpo"].children[0]);
  const boton = todos.find((n) => n.className.includes("pc-via-tramos__boton"));
  const panel = todos.find((n) => n.className === "pc-via-tramos__panel");
  assert.equal(boton.getAttribute("aria-expanded"), "false");
  assert.equal(panel.getAttribute("hidden"), "");
  boton.oyentes.click();
  assert.equal(boton.getAttribute("aria-expanded"), "true");
  assert.equal(panel.getAttribute("hidden"), null);
  assert.equal(boton.textContent, "Ocultarlos");
  todos.find((n) => n.className === "pc-cuida__fila").oyentes.click();
  assert.deepEqual(abiertos, [["28001", "a"]]);
});

test("H1129 CA6: entrar en Recorre desde España encuadra los municipios con datos; con municipio no mueve el mapa", async () => {
  const d = await visor1129();
  const cajas = (await datos1129("datos/indice.json")).municipios.map((m) => m.bbox);
  const union = [Math.min(...cajas.map((b) => b[0])), Math.min(...cajas.map((b) => b[1])), Math.max(...cajas.map((b) => b[2])), Math.max(...cajas.map((b) => b[3]))];
  d.ctl.elegirModo("recorre");
  assert.deepEqual(d.mapa.r.encuadres.at(-1), union);
  const conMunicipio = await visor1129({ enlace: { municipio: INE1129 } });
  const antes = conMunicipio.mapa.r.encuadres.length;
  conMunicipio.ctl.elegirModo("recorre");
  assert.equal(conMunicipio.mapa.r.encuadres.length, antes);
  const deEnlace = await visor1129({ enlace: { modo: "recorre" } });
  assert.deepEqual(deEnlace.mapa.r.encuadres.at(-1), union);
});

// --- historia #1147: recorrer una vía aunque no haya tramos por comprobar -----------------------
const TEXTOS_1147 = Object.freeze({
  ...TEXTOS_RUTA_865,
  seguir: configMod.RECORRE_VIA_TEXTOS.seguir,
  verFicha: configMod.RECORRE_VIA_TEXTOS.verFicha,
  cercana: configMod.RECORRE_VIA_TEXTOS.cercana,
  recorrerCercana: configMod.RECORRE_VIA_TEXTOS.recorrerCercana,
});
const clase = (c) => (n) => typeof n.className === "string" && n.className.split(" ").includes(c);
const textoDe = (n) => `${n.textContent ?? ""} ${(n.children ?? []).map(textoDe).join(" ")}`;
function tarjeta1147(modelo, acciones = {}) {
  const { doc, vr } = vistaRutaFalsa(TEXTOS_1147);
  const r = crearVistaRuta({ documento: doc, raiz: doc.raiz, textos: TEXTOS_1147, logica: cintaMod, acciones });
  r.poner(modelo);
  return { doc, vista: r, texto: () => textoDe(buscar(doc.raiz, clase("pc-ruta__via"))), ver: (c) => todos(doc.raiz, clase(c)) };
}
const enlaceVia = (via) => ({ enlace: leerEnlace(`?modo=recorre&via=${via}`), encendido: false });

test("H1147 CA1: apagado el estado, sin barra lisa: tipo, municipios, longitud del eje y dos botones", async () => {
  for (const [via, km] of [[VIA_EJE, true], [VIA_SIN_EJE, false]]) {
    const r = await conRuta(enlaceVia(via));
    assert.equal(r.ultimo().apagado, true);
    const llamadas = [];
    const t = tarjeta1147(r.ultimo(), { alSeguirVia: () => llamadas.push("seguir"), alVerFichaVia: () => llamadas.push("ficha") });
    assert.equal(t.ver("pc-cinta").length, 0, "no hay barra");
    assert.equal(t.ver("pc-cinta__notas").length, 0);
    assert.equal(/ km\b/.test(t.ver("pc-ruta__meta")[0].textContent), km, "longitud solo con longitud_eje_m");
    assert.ok(t.texto().includes(CONFIG.textos.ruta.apagado));
    assert.ok(!t.texto().includes(CONFIG.textos.ruta.sinEje));
    t.ver("pc-ruta__seguir")[0].disparar("click");
    t.ver("pc-ruta__ficha")[0].disparar("click");
    assert.deepEqual(llamadas, ["seguir", "ficha"]);
    assert.equal(t.ver("pc-ruta__seguir")[0].textContent, "Seguir esta vía");
    assert.equal(t.ver("pc-ruta__ficha")[0].textContent, "Ver la ficha de la vía");
    // La ficha es la de siempre, sobre un trozo de esa vía, sin mover el mapa.
    const antes = r.mapa.r.encuadresRasgo?.length ?? 0;
    assert.equal(r.ctl.verFichaVia(), true);
    assert.equal(r.vista.ficha.capaId, "vias_pecuarias");
    assert.equal(r.mapa.r.encuadresRasgo?.length ?? 0, antes);
  }
});

test("H1147 CA2: encendido, la cinta y sus notas van debajo de los botones", async () => {
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  const t = tarjeta1147(r.ultimo());
  const orden = buscar(t.doc.raiz, clase("pc-ruta__via")).children.map((n) => n.className);
  assert.equal(orden[1], "pc-ruta__acciones");
  assert.equal(orden[2], "pc-cinta");
  assert.ok(orden.includes("pc-cinta__notas"));
  assert.ok(!t.texto().includes(CONFIG.textos.ruta.apagado));
});

const RC_1147 = { ...RC, textos: { ...RC.textos, lejosVia: configMod.RECORRE_VIA_TEXTOS.lejosVia } };
function seguimiento1147({ elegida = null, planeamiento = undefined, vias = COLECCION_VIAS, geolocalizacion } = {}) {
  const d = recorridoDoble();
  const avisos = [];
  const sel = { elegida };
  const r = crearRecorrido({
    geolocalizacion: geolocalizacion === undefined ? d.geo : geolocalizacion, vias: () => vias, planeamiento,
    municipios: () => MUNICIPIOS_R, mapa: d.mapa, vista: d.vista, config: RC_1147,
    viaElegida: () => sel.elegida, alCambiar: (e) => avisos.push(e),
  });
  return { ...d, r, sel, avisos };
}
const DENTRO_A = posicion(-3.4005, LAT0);

test("H1147 CA3: con vía elegida, el mensaje y la destacada son de esa vía aunque otra esté más cerca", () => {
  const d = seguimiento1147({ elegida: { ids: [viaB.id], nombre: "Vereda del Pozo" } });
  d.r.iniciar();
  d.geo.ok(DENTRO_A); // dentro de la A; la B está a ~88 m
  assert.match(d.ultimoMensaje(), /^Estás a \d+ m de la Vereda del Pozo\./);
  assert.equal(d.mapa.destacadas.at(-1), viaB.id);
  d.geo.ok(posicion(VIA_A_ESTE + dLon(60), LAT0));
  assert.equal(d.ultimoMensaje(), "Estás dentro de la franja de la Vereda del Pozo.");
  d.geo.ok(posicion(-3.404, LAT0));
  assert.equal(d.ultimoMensaje(), "Estás lejos de la Vereda del Pozo.");
  assert.equal(d.mapa.destacadas.at(-1), null);
  assert.equal(d.avisos.at(-1).cercana, null, "con vía elegida no se ofrece otra");
  // Cambiar de vía vuelve a medir sin esperar otra posición.
  d.sel.elegida = { ids: [viaA.id], nombre: "Cañada Real Galiana" };
  d.geo.ok(DENTRO_A);
  d.sel.elegida = { ids: [viaB.id], nombre: "Vereda del Pozo" };
  d.r.reevaluar();
  assert.match(d.ultimoMensaje(), /Vereda del Pozo/);
  // La exclusión urbana (#411) y el aviso de precisión se mantienen.
  const x = seguimiento1147({ elegida: { ids: [viaA.id], nombre: "A" }, planeamiento: () => planeamiento411(URBANO_ESTE) });
  x.mapa.ponerZonasRecorrer = () => {};
  x.r.iniciar();
  x.geo.ok(posicion(VIA_A_ESTE + dLon(20), LAT0, 80));
  assert.ok(x.ultimoMensaje().startsWith(EX.texto));
  assert.ok(x.ultimoMensaje().includes("Precisión baja (±80 m)."));
});

test("H1147 CA4: sin vía elegida se ofrece la cercana no excluida; no se elige sola y el seguimiento sigue", async () => {
  const d = seguimiento1147();
  d.r.iniciar();
  d.geo.ok(DENTRO_A);
  assert.deepEqual(d.avisos.at(-1), { activo: true, disponible: true, cercana: viaA.id });
  d.geo.ok(posicion(-3.404, LAT0));
  assert.equal(d.avisos.at(-1).cercana, null, "lejos: nada que ofrecer");
  d.geo.ok(DENTRO_A);
  d.r.parar();
  assert.deepEqual(d.avisos.at(-1), { activo: false, disponible: true, cercana: null });
  const x = seguimiento1147({ vias: SOLO_A, planeamiento: () => planeamiento411(URBANO_ESTE) });
  x.r.iniciar();
  x.geo.ok(posicion(VIA_A_ESTE + dLon(20), LAT0));
  assert.equal(x.avisos.at(-1).cercana, null, "nunca una vía en zona excluida");

  // Controlador y tarjeta: la oferta, y elegirla sin mover el mapa.
  const r = await conRuta({ enlace: { modo: "recorre", municipio: R_A.ine }, encendido: false });
  r.ctl.ponerSeguimiento({ activo: true, disponible: true, cercana: `${R_A.ine}:9910101` });
  assert.equal(r.ultimo().elegida, null, "no se elige sola");
  assert.equal(r.ctl.viaParaSeguir(), null);
  assert.equal(r.ultimo().cercana.id, VIA_EJE);
  const elegidas = [];
  const t = tarjeta1147(r.ultimo(), { alRecorrerCercana: (id) => elegidas.push(id) });
  assert.ok(t.texto().includes("Tienes cerca la Vereda sintética del Norte."));
  t.ver("pc-ruta__seguir")[0].disparar("click");
  assert.deepEqual(elegidas, [VIA_EJE]);
  await r.ctl.elegirViaCercana(VIA_EJE);
  assert.equal(r.ultimo().elegida.id, VIA_EJE);
  assert.equal(r.ultimo().seguimiento.activo, true);
  assert.equal(r.mapa.r.vias.at(-1)[2], false, "sin reencuadrar");
  assert.deepEqual(r.ctl.viaParaSeguir().ids, [`${R_A.ine}:9910101`, `${R_B.ine}:9910101`]);
  assert.equal(tarjeta1147(r.ultimo()).ver("pc-ruta__seguir").length, 0, "ya se sigue esta vía");
});

test("H1147 CA5: sin geolocalización o sin permiso, la tarjeta sigue entera y se dice por qué", async () => {
  const sin = seguimiento1147({ geolocalizacion: null });
  assert.deepEqual(sin.avisos.at(-1), { activo: false, disponible: false, cercana: null });
  assert.equal(sin.ultimoMensaje(), RC.textos.sinGeolocalizacion);
  const d = seguimiento1147();
  d.r.iniciar();
  d.geo.error({ code: 1 });
  assert.equal(d.ultimoMensaje(), RC.textos.permiso);
  assert.equal(d.avisos.at(-1).activo, false);
  const r = await conRuta({ enlace: leerEnlace(`?modo=recorre&via=${VIA_EJE}`) });
  r.ctl.ponerSeguimiento(sin.avisos.at(-1));
  const t = tarjeta1147(r.ultimo());
  assert.notEqual(t.ver("pc-ruta__seguir")[0].getAttribute("disabled"), null);
  assert.equal(t.ver("pc-ruta__ficha").length, 1);
  assert.equal(t.ver("pc-cinta").length >= 1, true);
});

test("H1146 CA4: la frase completa solo si ningún tramo de la vía tiene estado", () => {
  const larga = CONFIG.fichaVia.textos.estadoSinDatos;
  const sinDatos = { estado: "sin_datos", texto: "Sin datos de estado jurídico", actos: [] };
  const otro = { estado: "clasificada", texto: "Clasificada", actos: [] };
  const de = (estado_juridico) =>
    fichaVia({ ...VIAS524.vias[0], estado_juridico }, NOMBRES405, "x", CONFIG).estadoJuridico.map((e) => e.texto);
  assert.deepEqual(de([sinDatos]), [larga]);
  assert.deepEqual(de([sinDatos, otro]), ["Sin datos de estado jurídico", "Clasificada"]);
});

// --- historia #1156: una vía casi sin analizar no dice «sin marcas» como si estuviera bien -------
const POCO_1156 = configMod.RECORRE_POCO_ANALIZADA;
const TEXTOS_1156 = Object.freeze({ ...TEXTOS_1147, pocoAnalizada: POCO_1156 });
// Una vía con `parte` de su eje (de `largo` m) dentro de la zona analizada: el resto, al final, fuera.
const mirada1156 = (via, parte, largo = 5000) => ({ ...via, longitud_eje_m: largo, fuera_ambito_km_m: parte >= 1 ? [] : [[parte * largo, largo]] });

test("unidad: H1156 avisoPocoAnalizada solo por debajo del umbral, con el % entero o «menos del 1 %»", () => {
  const { avisoPocoAnalizada } = controladorMod;
  const con = (parte) => avisoPocoAnalizada(mirada1156({}, parte), POCO_1156);
  assert.equal(POCO_1156.umbral, 0.25);
  assert.ok(con(0.0009).includes("(menos del 1 % de su recorrido)"));
  assert.ok(con(0).includes("menos del 1 %"));
  assert.ok(con(0.1308).includes("(el 13 % de su recorrido)"));
  assert.ok(con(0.2499).includes("el 24 %"));
  for (const parte of [0.25, 0.4952, 1]) assert.equal(con(parte), null, String(parte));
  // La medida es la del eje (la de la cinta), no `parte_en_ambito` (superficie).
  assert.equal(avisoPocoAnalizada({ parte_en_ambito: 0.01, longitud_eje_m: 5000, fuera_ambito_km_m: [] }, POCO_1156), null);
  assert.equal(avisoPocoAnalizada({ parte_en_ambito: 0.01 }, POCO_1156), null, "sin eje ni dato, sin aviso");
  assert.equal(avisoPocoAnalizada({ longitud_eje_m: null, fuera_ambito_km_m: [] }, POCO_1156), null);
  assert.equal(avisoPocoAnalizada(mirada1156({}, 0.01), null), null, "sin marca, sin aviso");
  // Cuentan también los ejes secundarios; intervalos rotos o fuera del eje no cuentan de más.
  const conRamal = { longitud_eje_m: 1000, fuera_ambito_km_m: [[0, 1000]], ejes_secundarios: [{ n: 1, longitud_eje_m: 1000, fuera_ambito_km_m: [] }] };
  assert.equal(controladorMod.parteMirada(conRamal), 0.5);
  assert.equal(controladorMod.parteMirada({ longitud_eje_m: 1000, fuera_ambito_km_m: [[0, 600], [500, 5000], ["x", 3]] }), 0);
  assert.equal(controladorMod.parteMirada({ longitud_eje_m: 1000, fuera_ambito_km_m: [[200, 400]] }), 0.8);
  assert.ok(!con(0.05).includes("{"), "sin marcadores sueltos");
});

test("H1156: en Recorre, la vía casi sin analizar lleva el aviso y lo gris dice «en la parte que hemos podido mirar»", async () => {
  const via = mirada1156(VIAS_865.vias[0], 0.0009);
  const args = { vias: new Map([[via.id, via]]), municipios: [R_A, R_B], via, features: [], cargando: false, error: false, seleccion: null, textos: TEXTOS_1156 };
  const modelo = controladorMod.modeloRuta(args, cintaMod);
  assert.match(modelo.elegida.pocoAnalizada, /menos del 1 %/);
  const { doc } = vistaRutaFalsa(TEXTOS_1156);
  const r = crearVistaRuta({ documento: doc, raiz: doc.raiz, textos: TEXTOS_1156, logica: cintaMod });
  r.poner({ ...modelo, apagado: false, conRevisados: false });
  const texto = textoDe(doc.raiz);
  assert.ok(texto.includes(modelo.elegida.pocoAnalizada));
  assert.ok(texto.includes(POCO_1156.sinMarcas));
  assert.ok(!texto.includes(CONFIG.textos.ruta.sinIndicio), "no dice «sin marcas automáticas» como si estuviera bien");
  // Con la vía analizada entera, como antes.
  const entera = controladorMod.modeloRuta({ ...args, via: mirada1156(via, 1) }, cintaMod);
  assert.equal(entera.elegida.pocoAnalizada, null);
  const otra = vistaRutaFalsa(TEXTOS_1156);
  crearVistaRuta({ documento: otra.doc, raiz: otra.doc.raiz, textos: TEXTOS_1156, logica: cintaMod }).poner({ ...entera, apagado: false, conRevisados: false });
  assert.ok(textoDe(otra.doc.raiz).includes(CONFIG.textos.ruta.sinIndicio));
  assert.ok(!textoDe(otra.doc.raiz).includes(POCO_1156.sinMarcas));
});

test("H1156: la ficha de la vía casi sin analizar lleva el aviso en vez de la continuación", () => {
  const base = VIAS524.vias[0];
  const poco = fichaVia(mirada1156({ ...base, parte_en_ambito: 0.5 }, 0.0467), NOMBRES405, "x", CONFIG);
  assert.match(poco.pocoAnalizada, /el 4 %/);
  const media = fichaVia(mirada1156({ ...base, parte_en_ambito: 0.5 }, 0.5), NOMBRES405, "x", CONFIG);
  assert.equal(media.pocoAnalizada, null);
  assert.notEqual(media.continuacion, null);
});

test("H1156: con el vias.json publicado, avisa toda vía con menos del umbral de eje mirado y ninguna otra; el % casa con fuera_ambito_km_m", async () => {
  // Solo invariantes sobre lo publicado (lección de #1098): qué vías y qué porcentajes, en los casos sintéticos.
  const vias = validarVias(JSON.parse(await readFile(join(DATOS, "vias.json"), "utf8")), CONFIG);
  const indice = JSON.parse(await readFile(join(DATOS, "indice.json"), "utf8"));
  for (const via of vias.porId.values()) {
    const ficha = fichaVia(via, indice.municipios, vias.aviso, CONFIG);
    if (ficha === null) continue;
    const parte = controladorMod.parteMirada(via);
    if (parte === null || parte >= POCO_1156.umbral) {
      assert.equal(ficha.pocoAnalizada, null, via.id);
      continue;
    }
    const n = Math.floor(parte * 100);
    const esperado = n < 1 ? POCO_1156.parteMenos : POCO_1156.parte.replaceAll("{n}", String(n));
    assert.ok(ficha.pocoAnalizada.includes(`(${esperado} de su recorrido)`), via.id);
    if (cintaMod.longitudKm(via) === null) continue;
    const modelo = controladorMod.modeloRuta(
      { vias: vias.porId, municipios: indice.municipios, via, features: [], cargando: false, error: false, seleccion: null, textos: TEXTOS_1156 },
      cintaMod,
    );
    assert.ok(modelo.elegida.pocoAnalizada.includes(`(${esperado} de su recorrido)`), via.id);
  }
});

test("unidad: H1156 tramosDeCinta parte lo gris por los km fuera de la zona analizada; un indicio no se parte", () => {
  const { tramosDeCinta } = cintaMod;
  const via = {
    id: "vp-1",
    longitud_eje_m: 5000,
    fuera_ambito_km_m: [[0, 1000], [3500, 5000]],
    ejes_secundarios: [{ n: 1, tipo: "parte", sale_de: null, km_empalme_m: null, longitud_eje_m: 800, fuera_ambito_km_m: [[200, 800]] }],
  };
  const f = (id, tramo) => ({ id, properties: { tramo } });
  const r = tramosDeCinta(via, [f("a", { via: "vp-1", estado: "con_eje", km_inicio: 2, km_fin: 2.5 })], { ejesSecundarios: true });
  assert.deepEqual(
    r.tramos.map((t) => [t.tipo, t.kmInicio, t.kmFin]),
    [["fuera", 0, 1], ["sin_indicio", 1, 2], ["indicio", 2, 2.5], ["sin_indicio", 2.5, 3.5], ["fuera", 3.5, 5]],
  );
  assert.deepEqual(r.secundarios[0].tramos.map((t) => [t.tipo, t.kmInicio, t.kmFin]), [["sin_indicio", 0, 0.2], ["fuera", 0.2, 0.8]]);
  // Sin el campo, como antes; intervalos rotos se descartan.
  assert.deepEqual(tramosDeCinta({ id: "vp-1", longitud_eje_m: 5000 }, []).tramos.map((t) => t.tipo), ["sin_indicio"]);
  assert.deepEqual(tramosDeCinta({ id: "vp-1", longitud_eje_m: 5000, fuera_ambito_km_m: [[3, "x"], [9000, 8000]] }, []).tramos.map((t) => t.tipo), ["sin_indicio"]);
  assert.equal(cintaMod.textoDeTramo(r.tramos[0], TEXTOS_1156_FUERA), "km 0,0–1,0: fuera de la zona analizada");
});

const TEXTOS_1156_FUERA = Object.freeze({ ...TEXTOS_1156, fuera: POCO_1156.fuera });

test("H1156: la cinta pinta vacío lo de fuera de la zona, con su clave en la leyenda", () => {
  const via = { ...VIAS_865.vias[0], fuera_ambito_km_m: [[0, 4600]] };
  const args = { vias: new Map([[via.id, via]]), municipios: [R_A, R_B], via, features: [], cargando: false, error: false, seleccion: null, textos: TEXTOS_1156_FUERA };
  const modelo = controladorMod.modeloRuta(args, cintaMod);
  const { doc } = vistaRutaFalsa(TEXTOS_1156_FUERA);
  crearVistaRuta({ documento: doc, raiz: doc.raiz, textos: TEXTOS_1156_FUERA, logica: cintaMod }).poner({ ...modelo, apagado: false, conRevisados: false });
  assert.equal(todos(doc.raiz, clase("pc-cinta__tramo--fuera")).length, 1);
  assert.equal(todos(doc.raiz, clase("pc-cinta__muestra--fuera")).length, 1);
  assert.ok(textoDe(buscar(doc.raiz, clase("pc-cinta__leyenda"))).includes("Fuera de la zona analizada"));
  // Toda la cinta fuera: la leyenda no enseña la clave gris, que no aparece.
  const toda = controladorMod.modeloRuta({ ...args, via: { ...via, fuera_ambito_km_m: [[0, 5000]] } }, cintaMod);
  const t = vistaRutaFalsa(TEXTOS_1156_FUERA);
  crearVistaRuta({ documento: t.doc, raiz: t.doc.raiz, textos: TEXTOS_1156_FUERA, logica: cintaMod }).poner({ ...toda, apagado: false, conRevisados: false });
  assert.equal(todos(t.doc.raiz, clase("pc-cinta__muestra--sin")).length, 0);
  assert.equal(todos(t.doc.raiz, clase("pc-cinta__muestra--fuera")).length, 1);
  // Sin el texto aprobado, lo de fuera se pinta como antes (gris) y sin clave.
  const otra = vistaRutaFalsa(TEXTOS_1156);
  crearVistaRuta({ documento: otra.doc, raiz: otra.doc.raiz, textos: TEXTOS_1156, logica: cintaMod }).poner({ ...modelo, apagado: false, conRevisados: false });
  assert.equal(todos(otra.doc.raiz, clase("pc-cinta__tramo--fuera")).length, 0);
});

test("H1156: con tramos por comprobar en la vía, el aviso no dice «que aquí no haya marcas»", () => {
  const via = mirada1156(VIAS_865.vias[0], 0.08);
  const f = { id: ID1, properties: { tramo: tramoR(via.id, 1.0, 1.5) } };
  const base = { vias: new Map([[via.id, via]]), municipios: [R_A, R_B], via, cargando: false, error: false, seleccion: null, textos: TEXTOS_1156 };
  const con = controladorMod.modeloRuta({ ...base, features: [f] }, cintaMod).elegida.pocoAnalizada;
  const sin = controladorMod.modeloRuta({ ...base, features: [] }, cintaMod).elegida.pocoAnalizada;
  assert.ok(con.endsWith("Lo que no hemos mirado no dice cómo está el camino."));
  assert.ok(sin.endsWith("Que aquí no haya marcas no dice cómo está el camino."));
  // La ficha no mira los tramos: siempre la variante que vale en los dos casos.
  assert.ok(fichaVia(mirada1156(VIAS524.vias[0], 0.08), NOMBRES405, "x", CONFIG).pocoAnalizada.endsWith("Lo que no hemos mirado no dice cómo está el camino."));
});

// --- historia #1150: km en que estás y extremos de la vía en Recorre ----------------------------
const ejeMod = await importar("eje.js");
const T1150 = configMod.RECORRE_KM_TEXTOS;
// Eje sintético este-oeste de 2000 m (con un hueco entre 1200 y 1300) y un ramal hacia el norte que
// sale del km 0,5. km en metros, como `ejes.json`.
const LON0_1150 = -3.42;
const ejeSintetico = (n, tipo, puntos, km, huecos = []) => ({
  type: "Feature",
  geometry: { type: "LineString", coordinates: puntos },
  properties: { via: VIA_EJE, n, tipo, sale_de: null, km_empalme_m: null, longitud_eje_m: km.at(-1), km, huecos },
});
const EJES_1150 = {
  type: "FeatureCollection",
  formato: "ejes@1",
  features: [
    ejeSintetico(1, "ramal", [[LON0_1150 + dLon(500), LAT0], [LON0_1150 + dLon(500), LAT0 + dLat(600)]], [0, 600]),
    ejeSintetico(0, "principal", [[LON0_1150, LAT0], [LON0_1150 + dLon(2000), LAT0]], [0, 2000], [[1200, 1300]]),
  ],
};
const ejesDe1150 = () => ejeMod.validarEjes(EJES_1150).get(VIA_EJE);
const en = (este, norte = 0) => [LON0_1150 + dLon(este), LAT0 + dLat(norte)];
const km1150 = (punto, opciones = {}) => ejeMod.kmDePosicion(punto, ejesDe1150(), { maxM: RC.cercaM, textos: T1150, ...opciones });

const TEXTOS_1150 = Object.freeze({ ...TEXTOS_1147, km: T1150 });
const cajaPlaneamiento1150 = feature411("p", "urbano", poligono411(caja(LON0_1150 - dLon(100), LAT0 - dLat(200), LON0_1150 + dLon(2100), LAT0 + dLat(200))));
const franja1150 = { type: "Feature", id: "28043:9", properties: { nombre: "Vereda sintética" }, geometry: { type: "Polygon", coordinates: caja(LON0_1150, LAT0 - dLat(30), LON0_1150 + dLon(2000), LAT0 + dLat(30)) } };
function seguimiento1150({ ejes = ejesDe1150(), planeamiento = undefined } = {}) {
  const d = recorridoDoble();
  const km = [];
  d.vista.mostrarKm = (k) => km.push(k);
  const r = crearRecorrido({
    geolocalizacion: d.geo, vias: () => ({ type: "FeatureCollection", features: [franja1150] }), planeamiento,
    municipios: () => MUNICIPIOS_R, mapa: d.mapa, vista: d.vista, config: RC_1147,
    viaElegida: () => ({ ids: [franja1150.id], nombre: "Vereda sintética", ...(ejes ? { ejes } : {}) }),
    describirKm: (punto, e, excluido) => ejeMod.kmDePosicion(punto, e, { maxM: RC.cercaM, textos: T1150, excluido }),
  });
  return { ...d, r, km };
}

test("H1150 CA1: la tarjeta da los dos extremos del trazado, por orientación y km, y lleva a ellos", async () => {
  const extremos = ejeMod.extremosDeVia(ejesDe1150());
  assert.deepEqual(extremos.map((e) => [e.rumbo, e.kmM]), [["o", 0], ["e", 2000]]);
  assert.deepEqual(extremos.map((e) => ejeMod.rotuloDeExtremo(e, T1150)), [
    { boton: "Oeste · km 0", marca: "km 0" },
    { boton: "Este · km 2,0", marca: "km 2,0" },
  ]);
  const casi = ejeSintetico(0, "principal", [[LON0_1150, LAT0], [LON0_1150 + dLon(20), LAT0]], [0, 900]);
  const sinRumbo = ejeMod.extremosDeVia(ejeMod.validarEjes({ ...EJES_1150, features: [casi] }).get(VIA_EJE));
  assert.equal(ejeMod.rotuloDeExtremo(sinRumbo[1], T1150).boton, "Extremo · km 0,9");

  const r = await conRuta({ ...enlaceVia(VIA_EJE), ejes: true });
  assert.deepEqual(r.ultimo().extremos.map((e) => e.boton), ["Oeste · km 0", "Este · km 2,0"]);
  const puestos = [];
  r.mapa.ponerExtremo = (lonlat, texto) => puestos.push([lonlat, texto]);
  assert.equal(r.ctl.irAExtremo(1), true);
  assert.deepEqual(puestos, [[en(2000), "km 2,0"]]);
  assert.equal(r.vista.anuncios.at(-1), "Este · km 2,0");

  const { doc } = vistaRutaFalsa(TEXTOS_1150);
  const pulsados = [];
  const propia = crearVistaRuta({ documento: doc, raiz: doc.raiz, textos: TEXTOS_1150, logica: cintaMod, acciones: { alIrExtremo: (i) => pulsados.push(i) } });
  propia.poner(r.ultimo());
  assert.ok(textoDe(doc.raiz).includes(T1150.extremosTitulo));
  assert.match(T1150.extremosTitulo, /trazado en la cartografía, no siempre los del camino; sin hitos/);
  assert.match(textoDe(doc.raiz), / 5,0 km/, "la longitud de `vias.json`");
  todos(doc.raiz, clase("pc-ruta__extremo")).at(-1).disparar("click");
  assert.deepEqual(pulsados, [1]);
});

test("H1150 CA2: km aproximado X de Y y lo que falta a cada extremo, a 0,1 km y sumando", () => {
  assert.deepEqual(km1150(en(640, 20)), {
    titulo: "Km aproximado 0,6 de 2,0",
    falta: "Faltan 0,6 km al extremo oeste y 1,4 km al este.",
    aviso: T1150.orientativo,
  });
  const d = seguimiento1150();
  d.r.iniciar();
  d.geo.ok(posicion(...en(1500, 10)));
  assert.equal(d.km.at(-1).titulo, "Km aproximado 1,5 de 2,0");
  d.r.parar();
  assert.equal(d.km.at(-1), null, "al dejar de seguir se quita");
});

test("H1150 CA3: sin km lejos, en hueco, en zona excluida o con poca precisión; el ramal dice el suyo", () => {
  assert.equal(km1150(en(640, RC.cercaM + 30)), null, "lejos del eje");
  assert.equal(km1150(en(1250)), null, "en un hueco del eje");
  assert.equal(km1150(en(640), { excluido: () => true }), null, "punto excluido");
  const ramal = km1150(en(505, 300));
  assert.equal(ramal.titulo, "Estás en un ramal: km aproximado 0,3 de 0,6 del ramal");
  assert.equal(ramal.falta, "Faltan 0,3 km hasta donde sale de la vía y 0,3 km hasta el final del ramal.");
  assert.match(km1150(en(505, 2)).titulo, /^Km aproximado/, "en el empalme manda el principal");
  const parte = ejeSintetico(1, "parte", [en(0, 800), en(1000, 800)], [0, 1000]);
  const conParte = ejeMod.validarEjes({ ...EJES_1150, features: [EJES_1150.features[1], parte] }).get(VIA_EJE);
  assert.equal(
    ejeMod.kmDePosicion(en(400, 800), conParte, { maxM: 100, textos: T1150 }).titulo,
    "Estás en una parte separada de la vía: km aproximado 0,4 de 1,0 de esa parte",
  );

  const d = seguimiento1150();
  d.r.iniciar();
  d.geo.ok(posicion(...en(640), RC.precisionBajaM + 1));
  assert.equal(d.km.at(-1), null, "precisión peor que el umbral");
  d.geo.ok(posicion(...en(640), null));
  assert.equal(d.km.at(-1), null, "sin precisión declarada");
  d.geo.ok(posicion(...en(640, 900)));
  assert.equal(d.km.at(-1), null, "lejos de la franja");
  d.geo.ok(posicion(...en(640)));
  assert.ok(d.km.at(-1));
  d.geo.error({ code: 2 });
  assert.equal(d.km.at(-1), null);
  const x = seguimiento1150({ planeamiento: () => planeamiento411(cajaPlaneamiento1150) });
  x.mapa.ponerZonasRecorrer = () => {};
  x.r.iniciar();
  x.geo.ok(posicion(...en(640)));
  assert.equal(x.km.at(-1), null, "zona excluida");
});

test("H1150 CA4: una vía sin eje sigue sin km ni extremos", async () => {
  const r = await conRuta({ ...enlaceVia(VIA_SIN_EJE), ejes: true });
  assert.deepEqual(r.ultimo().extremos, []);
  assert.equal(r.ctl.viaParaSeguir().ejes, undefined);
  assert.equal(r.ctl.irAExtremo(0), false);
  const t = tarjeta1147(r.ultimo());
  assert.equal(t.ver("pc-ruta__extremos").length, 0);
  const d = seguimiento1150({ ejes: null });
  d.r.iniciar();
  d.geo.ok(posicion(...en(640)));
  assert.equal(d.km.at(-1), null);
});

test("H1150 CA6: el eje se pide solo al elegir vía, una vez, y la posición no sale", async () => {
  const sinVia = await conRuta({ enlace: { modo: "recorre", municipio: R_A.ine }, ejes: true });
  assert.equal(sinVia.pedidas.filter((p) => p.endsWith("ejes.json")).length, 0);
  await sinVia.ctl.elegirVia(VIA_EJE);
  await sinVia.ctl.elegirVia(VIA_SIN_INDICIOS);
  await esperar();
  assert.equal(sinVia.pedidas.filter((p) => p.endsWith("ejes.json")).length, 1);
  assert.equal(escribirEnlace(sinVia.enlaces.at(-1)).includes("km"), false);
  // Si el fichero falla, todo sigue como sin eje.
  const roto = await conRuta({ ...{ ...enlaceVia(VIA_EJE), ejes: true }, ejesRotos: true });
  assert.deepEqual(roto.ultimo().extremos, []);
  assert.equal(roto.ultimo().elegida.id, VIA_EJE);
  assert.equal(/fetch|XMLHttpRequest|sendBeacon|localStorage|URL|import /.test(readFileSync(join(SITE_DIR, "eje.js"), "utf8")), false);
});

test("H1150: siguiendo, la posición se mantiene a la vista salvo que se esté mirando otra cosa", () => {
  const { mapa, m: leaflet } = mapaReal();
  const marca = () => ({ addTo() { return this; }, setLatLng() { return this; }, setRadius() { return this; } });
  globalThis.L.circleMarker = marca;
  globalThis.L.circle = marca;
  const movimientos = [];
  leaflet.panInside = (latlng) => movimientos.push(latlng);
  leaflet.getBounds = () => ({ contains: () => false });
  mapa.ponerPosicion([-3.4, 40.1], 10, true);
  mapa.ponerPosicion([-3.3, 40.1], 10, false);
  assert.equal(movimientos.length, 2);
  mapa.ponerExtremo([-3.0, 40.1], "km 0");
  mapa.ponerPosicion([-3.2, 40.1], 10, false);
  assert.equal(movimientos.length, 2, "mirando un extremo no se le devuelve");
});

test("H1150 CA1: con enlace de municipio y vía también se pide el eje y salen los extremos", async () => {
  const r = await conRuta({ enlace: leerEnlace(`?municipio=${R_A.ine}&modo=recorre&via=${VIA_EJE}`), ejes: true });
  await esperar();
  assert.equal(r.pedidas.filter((p) => p.endsWith("ejes.json")).length, 1);
  assert.equal(r.ultimo().extremos.length, 2);
  assert.equal(r.ctl.viaParaSeguir().ejes.length, 2);
});

test("H1150: mirando otra cosa siguiendo se avisa, y volver a la posición la sigue de nuevo", () => {
  const sueltas = [];
  const { mapa, m: leaflet } = mapaReal({ alSoltarPosicion: (s) => sueltas.push(s) });
  const marca = () => ({ addTo() { return this; }, setLatLng() { return this; }, setRadius() { return this; } });
  globalThis.L.circleMarker = marca;
  globalThis.L.circle = marca;
  const movimientos = [];
  leaflet.panInside = (latlng) => movimientos.push(latlng);
  leaflet.getBounds = () => ({ contains: () => false });
  mapa.ponerExtremo([-3.0, 40.1], "km 0");
  assert.deepEqual(sueltas, [], "sin seguir no hay a qué volver");
  mapa.ponerPosicion([-3.4, 40.1], 10);
  mapa.ponerExtremo([-3.0, 40.1], "km 0");
  mapa.ponerPosicion([-3.3, 40.1], 10);
  assert.equal(movimientos.length, 1);
  mapa.volverAPosicion();
  assert.deepEqual(movimientos.at(-1), [40.1, -3.3]);
  mapa.ponerPosicion([-3.2, 40.1], 10);
  assert.equal(movimientos.length, 3);
  leaflet.eventos.dragstart();
  mapa.quitarPosicion();
  assert.deepEqual(sueltas, [true, false, true, false]);
});

// --- historia #1151: con qué otras vías pecuarias se cruza o se junta -------------------------
const T1151 = configMod.RECORRE_CONTACTOS_TEXTOS;
const TEXTOS_1151 = Object.freeze({ ...TEXTOS_1150, contactos: T1151 });
const ejeDe = (via, n, tipo, puntos, km, extra = {}) => {
  const f = ejeSintetico(n, tipo, puntos, km);
  return { ...f, properties: { ...f.properties, via, ...extra } };
};
const lado = (via, n, desde, hasta = desde) => ({ via, n, km: [desde, hasta] });
// VIA_EJE: el eje de #1150 (principal este-oeste de 2000 m y ramal de 600 m). VIA_SIN_INDICIOS: un
// principal norte-sur de 600 m que lo cruza en su km 640.
const EJES_1151 = {
  ...EJES_1150,
  features: [...EJES_1150.features, ejeDe(VIA_SIN_INDICIOS, 0, "principal", [en(640, -300), en(640, 300)], [0, 600])],
  contactos: [
    { a: lado(VIA_EJE, 0, 640), b: lado(VIA_SIN_INDICIOS, 0, 300) },
    { a: lado(VIA_EJE, 0, 1400, 1700), b: lado(VIA_SIN_INDICIOS, 0, 0, 300) },
    { a: lado(VIA_EJE, 1, 300), b: lado(VIA_SIN_INDICIOS, 0, 100) },
    { a: lado(VIA_EJE, 9, 1), b: lado(VIA_SIN_INDICIOS, 0, 1) }, // eje que no existe
    { a: lado(VIA_EJE, 0, 1), b: lado(VIA_EJE, 1, 1) }, // la misma vía
    { a: lado(VIA_EJE, 0, -1), b: lado(VIA_SIN_INDICIOS, 0, 1) }, // km negativo
    { a: lado(VIA_EJE, 0, 1, 2500), b: lado(VIA_SIN_INDICIOS, 0, 1) }, // más allá del eje
    { a: { via: VIA_EJE, n: 0 }, b: lado(VIA_SIN_INDICIOS, 0, 1) },
  ],
};
const contactosDe1151 = () => ejeMod.validarContactos(EJES_1151, ejeMod.validarEjes(EJES_1151));
const conContactos = (via, extra = {}) => conRuta({ ...enlaceVia(via), ejesJson: EJES_1151, contactos: true, ...extra });
function tarjeta1151(modelo, acciones = {}) {
  const { doc } = vistaRutaFalsa(TEXTOS_1151);
  const r = crearVistaRuta({ documento: doc, raiz: doc.raiz, textos: TEXTOS_1151, logica: cintaMod, acciones });
  r.poner(modelo);
  return { doc, vista: r, ver: (c) => todos(doc.raiz, clase(c)), texto: () => textoDe(doc.raiz) };
}

test("H1151 CA4: validarContactos reparte cada contacto a sus dos vías, por km, y descarta lo que no vale", () => {
  const porVia = contactosDe1151();
  assert.deepEqual(porVia.get(VIA_EJE), [
    { otra: VIA_SIN_INDICIOS, nOtra: 0, n: 1, desdeM: 300, hastaM: 300 },
    { otra: VIA_SIN_INDICIOS, nOtra: 0, n: 0, desdeM: 640, hastaM: 640 },
    { otra: VIA_SIN_INDICIOS, nOtra: 0, n: 0, desdeM: 1400, hastaM: 1700 },
  ]);
  assert.deepEqual(porVia.get(VIA_SIN_INDICIOS).map((c) => [c.desdeM, c.hastaM, c.nOtra]), [[0, 300, 0], [100, 100, 1], [300, 300, 0]]);
  assert.equal(ejeMod.validarContactos({ ...EJES_1151, contactos: undefined }, ejeMod.validarEjes(EJES_1151)), null, "sin la clave");
  assert.equal(ejeMod.validarContactos(EJES_1151, null), null);
  assert.deepEqual([...ejeMod.validarContactos({ ...EJES_1151, contactos: [] }, ejeMod.validarEjes(EJES_1151)).keys()], []);
});

test("H1151 CA4: la vía elegida lista con qué vías se cruza o se junta, por km; ramal e intervalo lo dicen", async () => {
  const r = await conContactos(VIA_EJE);
  assert.deepEqual(r.ultimo().contactos.map((c) => c.texto), [
    "Colada sintética Abierta · km aproximado 0,3 del ramal",
    "Colada sintética Abierta · km aproximado 0,6",
    "Colada sintética Abierta · del km aproximado 1,4 al 1,7",
  ]);
  const t = tarjeta1151(r.ultimo());
  const [bloque] = t.ver("pc-ruta__contactos");
  assert.equal(bloque.tagName, "details", "un desplegable nativo: se abre con Intro o Espacio");
  assert.equal(t.ver("pc-ruta__contactos-titulo")[0].tagName, "summary");
  assert.equal(t.ver("pc-ruta__contactos-titulo")[0].textContent, `${T1151.titulo} (3)`);
  assert.equal(t.ver("pc-ruta__contacto").length, 3);
  assert.ok(t.texto().includes(T1151.aviso));
  // La otra vía dice el suyo, también sin geolocalización (no se ha seguido la posición).
  const otra = await conContactos(VIA_SIN_INDICIOS);
  assert.deepEqual(otra.ultimo().contactos.map((c) => c.texto), [
    "Vereda sintética del Norte · del km aproximado 0 al 0,3",
    "Vereda sintética del Norte · km aproximado 0,1",
    "Vereda sintética del Norte · km aproximado 0,3",
  ]);
  const parte = ejeMod.validarEjes({ ...EJES_1150, features: [ejeSintetico(2, "parte", [en(0, 900), en(800, 900)], [0, 800])] }).get(VIA_EJE)[0];
  assert.equal(ejeMod.rotuloDeContacto({ desdeM: 450, hastaM: 450 }, parte, "Otra", false, T1151).texto, "Otra · km aproximado 0,5 de una parte separada");
  assert.equal(ejeMod.rotuloDeContacto({ desdeM: 0, hastaM: 450 }, parte, "Otra", false, T1151).texto, "Otra · del km aproximado 0 al 0,5 de una parte separada");
});

test("H1151 CA4: sin contactos lo dice en una línea; sin eje, sin la clave, con el fichero roto o sin marca no sale", async () => {
  const sola = { ...EJES_1151, contactos: [] };
  const r = await conContactos(VIA_EJE, { ejesJson: sola });
  assert.deepEqual(r.ultimo().contactos, []);
  const t = tarjeta1151(r.ultimo());
  assert.equal(t.ver("pc-ruta__contactos-ninguno")[0].textContent, T1151.ninguno);
  assert.equal(t.ver("pc-ruta__contacto").length, 0);
  assert.equal((await conContactos(VIA_SIN_EJE)).ultimo().contactos, null, "sin eje");
  const sinClave = await conContactos(VIA_EJE, { ejesJson: { ...EJES_1151, contactos: undefined } });
  assert.equal(sinClave.ultimo().contactos, null, "sin la clave");
  assert.equal(sinClave.ultimo().extremos.length, 2, "Recorre sigue como hoy");
  const roto = await conContactos(VIA_EJE, { ejesRotos: true });
  assert.equal(roto.ultimo().contactos, null);
  const sinMarca = await conRuta({ ...enlaceVia(VIA_EJE), ejesJson: EJES_1151, ejes: true });
  assert.equal(sinMarca.ultimo().contactos, null, "sin los textos con marca");
  assert.equal(tarjeta1151(sinClave.ultimo()).ver("pc-ruta__contactos").length, 0);
  // Sin textos con marca la vista no pinta el bloque aunque el modelo lo traiga.
  const sinTextos = tarjeta1147(r.ultimo());
  assert.equal(sinTextos.ver("pc-ruta__contactos").length, 0);
});

test("H1151 CA5: cada entrada centra el mapa en su km (marca puntual) o elige la otra vía; nada se dibuja", async () => {
  const r = await conContactos(VIA_EJE);
  const puestos = [];
  r.mapa.ponerExtremo = (lonlat, texto) => puestos.push([lonlat, texto]);
  assert.equal(r.ctl.irAContacto(1), true);
  assert.equal(puestos.length, 1);
  const [[lon, lat], marca] = puestos[0];
  assert.ok(Math.abs(lon - en(640)[0]) < 1e-9 && Math.abs(lat - LAT0) < 1e-9, "en el km 640 del eje propio");
  assert.equal(marca, "Colada sintética Abierta · km 0,6");
  assert.equal(r.vista.anuncios.at(-1), "Colada sintética Abierta · km aproximado 0,6");
  assert.equal(r.ctl.irAContacto(9), false);
  // En un intervalo, el km central; en el ramal, sobre el ramal.
  r.ctl.irAContacto(2);
  assert.ok(Math.abs(puestos.at(-1)[0][0] - en(1550)[0]) < 1e-9);
  r.ctl.irAContacto(0);
  assert.ok(Math.abs(puestos.at(-1)[0][1] - en(500, 300)[1]) < 1e-9);
  const pulsados = [];
  const t = tarjeta1151(r.ultimo(), { alIrContacto: (i) => pulsados.push(["ver", i]), alElegirContacto: (i) => pulsados.push(["elegir", i]) });
  t.ver("pc-ruta__contacto-ver")[1].disparar("click");
  t.ver("pc-ruta__contacto-elegir")[2].disparar("click");
  assert.deepEqual(pulsados, [["ver", 1], ["elegir", 2]]);
  assert.equal(t.ver("pc-ruta__contacto-elegir")[0].textContent, "Elegir Colada sintética Abierta");
  assert.equal(t.ver("pc-ruta__contacto-ver")[0].getAttribute("type"), "button");
  assert.ok(t.ver("pc-ruta__contacto-ver")[0].getAttribute("aria-label").startsWith(`${T1151.verEnMapa}: `));
  assert.equal(await r.ctl.elegirContacto(1), true);
  assert.equal(r.ultimo().elegida.id, VIA_SIN_INDICIOS, "por el flujo de elección de siempre");
  assert.equal(r.ultimo().contactos.length, 3);
  // El mapa no conoce los contactos ni el eje: solo la marca puntual de siempre.
  assert.equal(/contacto|ejes\.json|validarEjes/.test(readFileSync(join(SITE_DIR, "mapa.js"), "utf8")), false);
  assert.equal(/LineString|polyline|geoJSON|fetch/.test(readFileSync(join(SITE_DIR, "eje.js"), "utf8")), false);
});

test("H1151 CA5: una otra vía que no se puede elegir (solo astillas en el ámbito) sale con su punto, sin «Elegir»", async () => {
  const vias = { ...VIAS_865, vias: VIAS_865.vias.map((v) => (v.id === VIA_SIN_INDICIOS ? { ...v, municipios: [] } : v)) };
  const r = await conContactos(VIA_EJE, { vias });
  assert.deepEqual(r.ultimo().contactos.map((c) => c.elegible), [false, false, false]);
  const t = tarjeta1151(r.ultimo());
  assert.equal(t.ver("pc-ruta__contacto").length, 3, "la entrada se queda");
  assert.equal(t.ver("pc-ruta__contacto-ver").length, 3, "y se puede centrar su punto");
  assert.equal(t.ver("pc-ruta__contacto-elegir").length, 0, "sin un botón que no haría nada");
  assert.equal(await r.ctl.elegirContacto(1), false);
  assert.equal(r.ultimo().elegida.id, VIA_EJE);
  const elegibles = await conContactos(VIA_EJE);
  assert.ok(elegibles.ultimo().contactos.every((c) => c.elegible === true));
});

test("H1151 CA7: el aviso va al principio de la lista, antes de las entradas", async () => {
  const r = await conContactos(VIA_EJE);
  const [bloque] = tarjeta1151(r.ultimo()).ver("pc-ruta__contactos");
  assert.deepEqual(bloque.children.map((n) => n.className), ["pc-ruta__contactos-titulo", "pc-ruta__contactos-aviso", "pc-ruta__contactos-lista"]);
  assert.equal(bloque.children[1].textContent, T1151.aviso);
});

test("H1151 CA6: un contacto con su km fuera de la zona analizada se muestra y lo dice", async () => {
  const vias = {
    ...VIAS_865,
    vias: VIAS_865.vias.map((v) =>
      v.id === VIA_EJE ? { ...v, fuera_ambito_km_m: [[1500, 2000]], ejes_secundarios: [{ n: 1, tipo: "ramal", sale_de: 0, km_empalme_m: 500, longitud_eje_m: 600, fuera_ambito_km_m: [] }] } : v,
    ),
  };
  const r = await conContactos(VIA_EJE, { vias });
  assert.deepEqual(r.ultimo().contactos.map((c) => c.fuera), [null, null, T1151.fuera], "el central del intervalo (1550) cae fuera");
  const t = tarjeta1151(r.ultimo());
  assert.equal(t.ver("pc-ruta__contacto").length, 3);
  assert.equal(t.ver("pc-ruta__contacto-fuera").length, 1);
  assert.ok(t.ver("pc-ruta__contacto-fuera")[0].textContent.includes(T1151.fuera));
});

test("H1151 CA8: la lista va tras los extremos, es una lista de botones y no se rehace si nada cambia", async () => {
  const r = await conContactos(VIA_EJE);
  const t = tarjeta1151(r.ultimo());
  const via = buscar(t.doc.raiz, clase("pc-ruta__via"));
  const orden = via.children.map((n) => n.className);
  assert.ok(orden.indexOf("pc-ruta__extremos") < orden.indexOf("pc-ruta__contactos"), "no tapa los extremos");
  assert.equal(t.ver("pc-ruta__contactos-lista")[0].tagName, "ul");
  const [bloque] = t.ver("pc-ruta__contactos");
  bloque.open = true;
  t.vista.poner({ ...r.ultimo(), contactos: [...r.ultimo().contactos] });
  assert.equal(t.ver("pc-ruta__contactos")[0], bloque, "misma firma: no se repinta");
  t.vista.poner({ ...r.ultimo(), apagado: !r.ultimo().apagado });
  assert.notEqual(t.ver("pc-ruta__contactos")[0].getAttribute("open"), null, "sigue abierto al repintar");
});

test("H1151: puntoEnKm interpola sobre el eje publicado y se queda en sus extremos", () => {
  const [principal] = ejesDe1150();
  assert.deepEqual(ejeMod.puntoEnKm(principal, 0), en(0));
  assert.deepEqual(ejeMod.puntoEnKm(principal, -5), en(0));
  assert.deepEqual(ejeMod.puntoEnKm(principal, 9999), en(2000));
  const medio = ejeMod.puntoEnKm(principal, 1250); // en el hueco: sobre el segmento recto
  assert.ok(Math.abs(medio[0] - en(1250)[0]) < 1e-9);
  assert.equal(ejeMod.kmCentral({ desdeM: 100, hastaM: 300 }), 200);
});
