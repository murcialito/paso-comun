// Composición del visor (historia #85, ADR 0037; rediseño #185, ADR 0051): único sitio que junta
// `document`, `fetch`, `location`, mapa.js, controlador.js, vista.js, enlace.js y config.js.
// Historia #369: también el formulario de avisos (avisos.js y vista-avisos.js), el lienzo que
// recodifica las fotos y Turnstile, todo detrás de `AVISOS_ABIERTOS` (apagado).
// Historia #480: también la medición de visitas (medicion.js), detrás de `MEDICION_ACTIVA` (apagado).
// Historia #541 (ADR 0111): el borrador del aviso en el dispositivo (borradores-avisos.js, puro);
// aquí solo se aportan la base del navegador, `fetch`, los temporizadores y la fecha.

import {
  avisable,
  comprobarReceptor,
  construirAviso,
  construirAvisoUso,
  correoValido,
  decadasDeUso,
  interpretarEnvio,
  interpretarRespuestaUso,
  mesesDeVisita,
  ofreceGuardar,
  prepararFoto,
  puntoAdmitido,
  redondearPunto,
  validarFormulario,
  validarFormularioUso,
  CONTRATO_USO_VISOR,
  CONTRATO_VISOR,
  TOLERANCIA_PUNTO_M,
} from "./avisos.js";
import {
  avisoDesdeBorrador,
  crearBorradores,
  resumenBorrador,
  rotularResumen,
} from "./borradores-avisos.js";
import {
  AVISOS_ABIERTOS,
  CONFIG,
  HISTORIA_AVISO_VUELO_VALIDACION,
  HISTORIA_TEXTOS_VALIDACION,
  MEDICION_ACTIVA,
  RECORRE_VIA_TEXTOS,
  RECORRE_VIA_TEXTOS_VALIDACION,
  RECORRE_KM_TEXTOS,
  RECORRE_KM_TEXTOS_VALIDACION,
  RECORRE_CONTACTOS_TEXTOS,
  RECORRE_CONTACTOS_TEXTOS_VALIDACION,
  RECORRIDO_TEXTOS_VALIDACION,
  RUTA_PENDIENTES,
  RUTA_PENDIENTES_VALIDACION,
  RUTA_EJES_SECUNDARIOS,
  RUTA_EJES_SECUNDARIOS_VALIDACION,
} from "./config.js";
import * as cinta from "./cinta.js";
import {
  extremosDeVia,
  kmCentral,
  kmDePosicion,
  puntoEnKm,
  rotuloDeContacto,
  rotuloDeExtremo,
  validarContactos,
  validarEjes,
} from "./eje.js";
import { modeloCortina, posicionAClip, valorDeCortina } from "./cortina.js";
import { crearControlador } from "./controlador.js";
import { escribirEnlace, leerEnlace, normalizarEnlace } from "./enlace.js";
import { PALETAS, temaDe } from "./estilos-capas.js";
import { crearMapa } from "./mapa.js";
import { crearMedidor } from "./medicion.js";
import * as modos from "./modos.js";
import { crearGpx, crearGpxVia, procedenciaUtil } from "./gpx.js";
import { crearRecorrido } from "./recorrer.js";
import { crearAvisoRecorrer } from "./recorrer-aviso.js";
import {
  corteVisual,
  fichaRecorrido,
  pasosDeVentana,
  pausaDelPaso,
  textoDeParte,
  textoDePaso,
  textoPausado,
} from "./reproductor.js";
import { crearFormularioAviso, crearFormularioUso, crearListaBorradores } from "./vista-avisos.js";
import { crearVista } from "./vista.js";
import { crearReproductor } from "./vista-reproductor.js";
import { crearVistaRuta } from "./vista-cinta.js";
import { crearVistaHistoria } from "./vista-cortina.js";

async function cargarJson(ruta) {
  const respuesta = await fetch(ruta);
  if (!respuesta.ok) throw new Error(`HTTP ${respuesta.status} en ${ruta}`);
  return await respuesta.json(); // JSON inválido → rechazo → error de capa (CA9 de #85)
}

// Único fichero que lee `data-tema` y las preferencias del sistema (#165).
const consulta = globalThis.matchMedia?.("(prefers-color-scheme: dark)");
const temaActual = () =>
  temaDe(document.documentElement.getAttribute("data-tema"), Boolean(consulta?.matches));
const sinMovimiento = Boolean(globalThis.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
const esMovil = () => Boolean(globalThis.matchMedia?.("(max-width: 899px)")?.matches);

// Lo que tapan los paneles flotantes, para que un encuadre no quede debajo de ellos.
function relleno() {
  const caja = (selector) => document.querySelector(selector)?.getBoundingClientRect();
  if (esMovil()) {
    const barra = caja(".pc-barra");
    // #856: con la hoja de capas plegada, lo que tapa abajo es la barra de modos y su fila.
    const hoja =
      document.body.dataset.ficha === "abierta"
        ? caja(".pc-ficha")
        : document.body.dataset.panel === "abierto"
          ? caja(".pc-cuerpo")
          : caja(".pc-dock");
    // #1147: siguiendo en Recorre, arriba tapan además «Dejar de seguir» y el mensaje (botón, hueco
    // y franja de 7rem); se cuenta la franja entera porque en la primera posición aún no ha crecido.
    const seguir = document.body.dataset.recorrer === "activo" ? caja(".pc-recorrer") : null;
    const abajo = hoja ? Math.max(0, globalThis.innerHeight - hoja.top) : 0;
    // #1150: con el km la franja de arriba crece: se mide lo que ocupa de verdad.
    let arriba = seguir ? Math.max(seguir.bottom, seguir.top + 164) : barra ? barra.bottom : 0;
    // Siguiendo y con la ficha abierta apenas queda alto: se cede franja de arriba para encuadrar.
    if (seguir && document.body.dataset.ficha === "abierta") arriba = Math.max(barra ? barra.bottom : 0, Math.min(arriba, globalThis.innerHeight - abajo - 180));
    // #1150: mirando una vía, que un extremo no quede bajo los botones de posición ni la atribución.
    if (!seguir && document.body.dataset.ruta === "via" && document.body.dataset.ficha !== "abierta") {
      const atribucion = caja(".leaflet-control-attribution");
      const libre = atribucion && hoja ? globalThis.innerHeight - Math.min(atribucion.top, hoja.top) : abajo;
      const botones = caja(".pc-recorrer");
      if (botones && globalThis.innerHeight - libre - botones.bottom >= 60) return { arriba: botones.bottom, abajo: libre, izquierda: 0, derecha: 0 };
    }
    return {
      arriba,
      abajo,
      izquierda: 0,
      derecha: 0,
    };
  }
  const panel = caja(".pc-panel");
  const ficha = document.body.dataset.ficha === "abierta" ? caja(".pc-ficha") : null;
  return {
    arriba: 0,
    abajo: 0,
    izquierda: panel ? panel.right : 0,
    derecha: ficha ? Math.max(0, globalThis.innerWidth - ficha.left) : 0,
  };
}

// Descarga en el navegador: Blob y URL temporal, revocada después. Sin ninguna petición de red.
function descargarFichero(nombre, contenido) {
  const url = URL.createObjectURL(new Blob([contenido], { type: "application/gpx+xml;charset=utf-8" }));
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = nombre;
  enlace.setAttribute("hidden", "");
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const fechaDeHoy = () => new Date().toISOString().split("T")[0];

const vista = crearVista(document, {
  ...CONFIG.textos,
  enviarAviso: CONFIG.avisos.textos.boton,
  contarPasaba: CONFIG.avisos.uso.textos.enlace,
  gpxBoton: CONFIG.gpx.textos.boton,
  gpxBotonVia: CONFIG.gpx.textos.botonVia,
  gpxAviso: CONFIG.gpx.textos.aviso,
  recorrerBoton: CONFIG.recorrer.textos.boton,
  recorrerBotonActivo: CONFIG.recorrer.textos.botonActivo,
});
let controlador = null;
let avisos = null; // formulario de avisos, solo con el interruptor encendido
let medicion = null; // medidor de visitas, solo con el interruptor encendido (#480)
const mapa = crearMapa(document.getElementById("mapa"), {
  fondos: CONFIG.fondos,
  fondoInicial: CONFIG.fondoInicial,
  encuadreInicial: CONFIG.espana,
  alFallarTesela: () => controlador?.falloTesela(),
  alPulsarFondo: () => controlador?.cerrarFicha(),
  alTerminarMovimiento: () => controlador?.alTerminarMovimiento(),
  // #1150: mirando otra cosa siguiendo, el botón para volver.
  alSoltarPosicion: (suelta) => {
    const boton = document.getElementById("recorrer-volver");
    if (boton) boton.hidden = !suelta || RECORRE_KM_TEXTOS_VALIDACION === null;
  },
  tema: temaActual(),
  relleno,
  animar: !sinMovimiento,
  etiquetasZoomMin: CONFIG.etiquetas.zoomMin,
  posicionCortina: posicionAClip, // #864
  dianaPulsables: true, // #1108: trazo fino de lejos, toque ancho
});
consulta?.addEventListener?.("change", () => mapa.ponerTema(temaActual()));

// Historia #856 (ADR 0154): la tabla de modos se valida al arrancar; si no cuadra se avisa en
// consola y el visor sigue sin modos (como antes), nunca se cae.
let modosValidos = null;
try {
  modos.validarModos(modos.MODOS, CONFIG.capas, CONFIG.fondos, PALETAS);
  // Historia #1126 (ADR 0181): tres pestañas siempre; la comparación de vuelos ya no es una pestaña
  // (sin la marca de sus textos simplemente no hay comparación y la ficha abre el reproductor).
  modosValidos = { ...modos, lista: modos.MODOS, porDefecto: modos.MODO_POR_DEFECTO };
} catch (error) {
  console.error("Modos del visor no válidos:", error?.message ?? error);
}

// --- recorrido por los vuelos (historia #862, ADR 0157) -------------------------------------
// Solo con la marca de validación de sus textos: sin ella no hay botón ni `historia=1`.
const anuncioRecorrido = document.getElementById("anuncio-recorrido");
const recorridos =
  RECORRIDO_TEXTOS_VALIDACION === null
    ? null
    : {
        ficha: fichaRecorrido,
        abrir: (recorrido, { alCerrar, desdeEnlace }) =>
          crearReproductor({
            documento: document,
            raiz: document.getElementById("recorrido"),
            recorrido,
            textos: CONFIG.textos.recorrido,
            noDisponible: CONFIG.textos.imagenNoDisponible,
            ritmo: CONFIG.recorrido,
            logica: { pasosDeVentana, pausaDelPaso, corteVisual, textoDePaso, textoDeParte, textoPausado },
            movimientoReducido: () => globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true,
            anunciar: (texto) => {
              anuncioRecorrido.textContent = texto;
            },
            // Mientras está abierto, lo demás queda inerte (el dock de modos incluido).
            inertes: [
              document.getElementById("mapa"),
              document.querySelector(".pc-panel"),
              document.getElementById("ficha"),
              document.querySelector(".pc-recorrer"),
            ],
            alCerrar: () => {
              alCerrar();
              // #1126: abierto desde la comparación, el foco vuelve a «Ver vuelo a vuelo».
              if (document.body.dataset.comparacion === "abierta" && vistaHistoria !== null) vistaHistoria.enfocar("reproductor");
              else vista.enfocarTrasRecorrido(desdeEnlace);
            },
          }),
      };

// --- modo Ruta (historia #865) ---------------------------------------------------------------
// Tarjeta con el selector de vía y la cinta. Los textos que aún no ha aprobado el fundador
// (`RUTA_PENDIENTES`) solo se entregan con su marca de validación; sin ella, `null`.
const textosRuta = Object.freeze({
  ...CONFIG.textos.ruta,
  cargando: CONFIG.textos.cargando,
  error: CONFIG.textos.errorCapa,
  sinSituar: RUTA_PENDIENTES_VALIDACION === null ? null : RUTA_PENDIENTES.sinSituar,
  sinSituarUno: RUTA_PENDIENTES_VALIDACION === null ? null : RUTA_PENDIENTES.sinSituarUno,
  sinResultados: RUTA_PENDIENTES_VALIDACION === null ? null : RUTA_PENDIENTES.sinResultados,
  // #906: rótulos de las cintas de los ejes secundarios, solo con su marca.
  ramal: RUTA_EJES_SECUNDARIOS_VALIDACION === null ? null : RUTA_EJES_SECUNDARIOS.ramal,
  parte: RUTA_EJES_SECUNDARIOS_VALIDACION === null ? null : RUTA_EJES_SECUNDARIOS.parte,
  ejemplo: CONFIG.textos.municipio.ejemploVia, // #1129
  // #1147: acciones de la vía, solo con su marca.
  seguir: RECORRE_VIA_TEXTOS_VALIDACION === null ? null : RECORRE_VIA_TEXTOS.seguir,
  verFicha: RECORRE_VIA_TEXTOS.verFicha,
  cercana: RECORRE_VIA_TEXTOS.cercana,
  recorrerCercana: RECORRE_VIA_TEXTOS_VALIDACION === null ? null : RECORRE_VIA_TEXTOS.recorrerCercana,
  // #1156: vía casi sin analizar (aviso, umbral y clave de la leyenda), solo con su marca.
  pocoAnalizada: CONFIG.fichaVia.pocoAnalizada,
  fuera: CONFIG.fichaVia.pocoAnalizada?.fuera ?? null,
  // #1150: extremos y km, solo con su marca.
  km: RECORRE_KM_TEXTOS_VALIDACION === null ? null : RECORRE_KM_TEXTOS,
  // #1151: con qué otras vías se cruza o se junta, solo con su marca (y con la del km).
  contactos: RECORRE_CONTACTOS_TEXTOS_VALIDACION === null || RECORRE_KM_TEXTOS_VALIDACION === null ? null : RECORRE_CONTACTOS_TEXTOS,
});
const raizRuta = document.getElementById("ruta");
const vistaRuta = raizRuta
  ? crearVistaRuta({
      documento: document,
      raiz: raizRuta,
      textos: textosRuta,
      logica: cinta,
      acciones: {
        alElegirVia: (id) => controlador?.elegirVia(id),
        alAbrirIndicio: (id) => controlador?.abrirIndicioDeRuta(id),
        alSeguirVia: () => seguirVia(), // #1147
        alVerFichaVia: (origen) => controlador?.verFichaVia(origen),
        alRecorrerCercana: (id) => controlador?.elegirViaCercana(id).then((ok) => ok && vistaRuta.enfocarVia()),
        alIrExtremo: (i) => controlador?.irAExtremo(i),
        alIrContacto: (i) => controlador?.irAContacto(i), // #1151
        alElegirContacto: (i) => controlador?.elegirContacto(i),
      },
    })
  : null;

// --- comparación de vuelos (historia #864, ADR 0161; en la ficha desde #1126, ADR 0181) --------
// Tarjeta con el selector de vuelo, la cortina, el botón del reproductor y el cierre. Solo con la
// marca de sus textos (sin ella no hay comparación). La posición de la cortina no pasa por el
// controlador: va de la vista al mapa.
const raizHistoria = document.getElementById("historia");
const vistaHistoria =
  HISTORIA_TEXTOS_VALIDACION === null || !raizHistoria
    ? null
    : crearVistaHistoria({
        documento: document,
        raiz: raizHistoria,
        textos: CONFIG.textos.historia,
        logica: { valorDeCortina },
        acciones: {
          alElegirVuelo: (periodo) => controlador?.elegirVuelo(periodo),
          alMoverCortina: (fraccion) => mapa.moverCortina(fraccion),
          alVerRecorrido: () => controlador?.abrirRecorrido(),
          alCerrar: () => {
            if (controlador?.cerrarComparacion()) vista.enfocarTrasRecorrido(false);
          },
        },
      });

controlador = crearControlador({
  alCambiarViaElegida: () => recorrido.reevaluar(), // #1147: se vuelve a medir con la vía nueva
  // #1150: el eje aproximado (`datos/ejes.json`) se pide solo al elegir una vía, y no se dibuja.
  ejes:
    textosRuta.km === null
      ? null
      : {
          validar: validarEjes,
          extremos: extremosDeVia,
          rotulo: (e) => rotuloDeExtremo(e, textosRuta.km),
          // #1151: los contactos con otras vías van en el mismo fichero; sin su marca, no se miran.
          contactos:
            textosRuta.contactos === null
              ? null
              : {
                  validar: validarContactos,
                  punto: puntoEnKm,
                  central: kmCentral,
                  rotulo: (c, eje, nombre, fuera) => rotuloDeContacto(c, eje, nombre, fuera, textosRuta.contactos),
                },
        },
  mapa,
  recorridos,
  historia:
    vistaHistoria === null
      ? null
      : {
          modelo: modeloCortina,
          zoomMinimo: CONFIG.historia.zoomMinimo,
          fondo: modos.FONDO_CORTINA,
          paleta: "hiloFino",
          textos: { ...CONFIG.textos.historia, cargando: CONFIG.textos.cargando },
          vista: vistaHistoria,
          // #912: sin la marca del aviso no se lee el texto.
          avisoVuelo: HISTORIA_AVISO_VUELO_VALIDACION === null ? null : CONFIG.textos.vueloNoDisponible,
        },
  ruta: vistaRuta === null ? null : { tramosDeCinta: cinta.tramosDeCinta, longitudKm: cinta.longitudKm, vista: vistaRuta, textos: textosRuta },
  cargarJson,
  vista,
  config: CONFIG,
  modos: modosValidos,
  gpx: { crear: crearGpx, crearVia: crearGpxVia, procedenciaUtil, hoy: fechaDeHoy, entregar: descargarFichero },
  avisos: {
    abiertos: AVISOS_ABIERTOS,
    avisable,
    alCambiarFicha: () => avisos?.descartar(),
  },
  // El enlace se reescribe sin añadir entradas al historial.
  alCambiarEnlace: (estado) => {
    const busqueda = escribirEnlace(estado);
    if (busqueda !== location.search) {
      history.replaceState(null, "", `${location.pathname}${busqueda}${location.hash}`);
    }
    medicion?.estado(estado); // historia #480: el nombre del evento sale solo de este estado
  },
});

// --- buscador ---------------------------------------------------------------------------
const entrada = document.getElementById("buscar");
const sugerir = () => {
  const lista = controlador.buscar(entrada.value);
  const n = controlador.estado.municipios.length;
  vista.mostrarSugerencias(lista, CONFIG.textos.sinCoincidencias.replaceAll("{n}", String(n)));
};
vista.conectar({
  alEscribir: sugerir,
  alElegirMunicipio: (ine) => {
    entrada.blur();
    controlador.elegirMunicipio(ine);
  },
  alAcercar: () => {
    if (esMovil()) vista.ampliarFicha(false);
    controlador.acercarSeleccion();
  },
  alCopiarEnlace: async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      vista.avisar(CONFIG.textos.enlaceCopiado);
    } catch {
      vista.avisar(location.href);
    }
  },
  alElegirTramo: (id) => controlador.elegirTramo(id),
  // Historia #1127: tarjeta de Cuida.
  alAbrirTramoCuida: (capaId, id, origen) => controlador.abrirTramoDeCapa(capaId, id, origen),
  alInvertirOrden: () => controlador.invertirOrdenCuida(),
  // Historia #1129: resumen de Conoce y lista de tramos de la ficha de vía.
  alVerCuida: () => controlador.verCuida(),
  alAbrirTramoVia: (ine, id) => controlador.abrirTramoDeVia(ine, id),
  alBuscarMunicipio: () => document.getElementById("buscar").focus(),
  alVerKit: () => verKit(),
  alVerRecorrido: () => controlador.abrirRecorrido(), // #862
  // #1126: el botón de la ficha abre la comparación; el foco pasa a su tarjeta.
  alComparar: () => {
    if (controlador.abrirComparacion()) vistaHistoria?.enfocar();
  },
  // Historia #856: barra de modos y fila de ajustes.
  alElegirModo: (id) => controlador.elegirModo(id),
  alCambiarAjuste: (id) => controlador.cambiarAjuste(id),
  alCambiarFondo: (id) => controlador.cambiarFondo(id),
  alAvisar: () => avisos?.abrir(),
  alContarUso: () => avisos?.abrirUso(),
  alDescargarGpx: () => controlador.descargarGpx(),
  alDescargarGpxVia: () => controlador.descargarGpxVia(),
  alVerViaEntera: () => {
    if (esMovil()) vista.ampliarFicha(false);
    controlador.verViaEntera();
  },
});
entrada.addEventListener("input", sugerir);
entrada.addEventListener("focus", sugerir);
entrada.addEventListener("keydown", (evento) => vista.teclaBuscador(evento));
entrada.addEventListener("blur", () => setTimeout(() => vista.cerrarSugerencias(), 120));
entrada.form.addEventListener("submit", (evento) => evento.preventDefault());

// --- panel, capas y fondo -----------------------------------------------------------------
document.getElementById("ver-espana").addEventListener("click", () => controlador.verEspana());
const plegar = document.getElementById("plegar");
// Historia #1128: en ventanas bajas la leyenda de Cuida va plegada tras este botón (estilo.css).
const plegarLeyenda = document.getElementById("leyenda-plegar");
plegarLeyenda?.addEventListener("click", () => {
  plegarLeyenda.setAttribute("aria-expanded", String(plegarLeyenda.getAttribute("aria-expanded") !== "true"));
});
const masCapas = document.getElementById("mas-capas");
const panelAbierto = () => document.body.dataset.panel === "abierto";
// Historia #856: la hoja de capas se abre desde «+N»; el foco entra en ella (en móvil, a su asa;
// en escritorio, al primer interruptor) y vuelve a «+N» al cerrarla (asa, Escape, tocar fuera).
function abrirHojaCapas() {
  vista.plegarPanel(true);
  if (esMovil()) plegar.focus();
  else document.querySelector(".controles fieldset:not([hidden]) .pc-switch")?.focus();
}
function cerrarHojaCapas({ devolverFoco = true } = {}) {
  if (!panelAbierto()) return false;
  vista.plegarPanel(false);
  if (devolverFoco) masCapas.focus();
  return true;
}
plegar.addEventListener("click", () => {
  if (panelAbierto()) cerrarHojaCapas();
  else abrirHojaCapas();
});
masCapas.addEventListener("click", () => {
  if (panelAbierto()) cerrarHojaCapas();
  else abrirHojaCapas();
});
vista.plegarPanel(false);
// Historia #1127: «Kit de campo» de la tarjeta de Cuida despliega la hoja y lleva el foco a la sección.
function verKit() {
  abrirHojaCapas();
  const titulo = document.getElementById("kit-titulo");
  titulo?.setAttribute("tabindex", "-1");
  titulo?.focus({ preventScroll: true });
  titulo?.scrollIntoView({ block: "start" });
}
// En móvil, tocar fuera de la hoja (en el mapa o en la barra) la cierra; el «+N» ya la alterna.
document.addEventListener("pointerdown", (evento) => {
  if (!esMovil() || !panelAbierto()) return;
  const destino = evento.target;
  if (destino?.closest?.(".pc-cuerpo") || destino?.closest?.("#mas-capas") || destino?.closest?.(".pc-cuida__kit")) return;
  cerrarHojaCapas({ devolverFoco: false });
});
// Una hoja a la vez en móvil: abrir una ficha pliega la de capas.
new MutationObserver(() => {
  if (document.body.dataset.ficha === "abierta" && esMovil()) cerrarHojaCapas({ devolverFoco: false });
}).observe(document.body, { attributes: true, attributeFilter: ["data-ficha"] });
// La atribución de Leaflet sube por encima de la barra de modos y su fila (`--modos-alto`).
const dock = document.getElementById("dock");
// Historia #1108: en móvil la barra de arriba tiene una o dos filas (buscador y lema); el aviso
// permanente y «Seguir mi posición» se colocan debajo de ella (`--barra-bajo`).
const barra = document.querySelector(".pc-barra");
const medirBarra = () => {
  if (barra === null) return;
  const bajo = esMovil() ? Math.ceil(barra.getBoundingClientRect().bottom) : 0;
  if (bajo > 0) document.documentElement.style.setProperty("--barra-bajo", `${bajo}px`);
  else document.documentElement.style.removeProperty?.("--barra-bajo");
  medirCortina();
};
const medirDock = () => {
  const alto = esMovil() ? Math.ceil(dock.getBoundingClientRect().height) : 0;
  document.documentElement.style.setProperty("--modos-alto", `${alto}px`);
  medirCortina();
};
// Historia #864: la franja de la cortina ocupa lo que no tapan los paneles, como su recorte en el
// mapa (los dos salen de `relleno()`); al cambiar los paneles se recolocan las dos.
function medirCortina() {
  if (vistaHistoria === null) return;
  const r = relleno();
  const raiz = document.documentElement.style;
  for (const lado of ["arriba", "abajo", "izquierda", "derecha"]) raiz.setProperty(`--cortina-${lado}`, `${Math.round(r[lado])}px`);
  mapa.moverCortina();
}
if (vistaHistoria !== null) {
  new MutationObserver(medirCortina).observe(document.body, {
    attributes: true,
    attributeFilter: ["data-ficha", "data-panel", "data-cortina", "data-comparacion"],
  });
}
globalThis.ResizeObserver ? new ResizeObserver(medirDock).observe(dock) : medirDock();
globalThis.addEventListener?.("resize", medirDock);
globalThis.ResizeObserver && barra !== null ? new ResizeObserver(medirBarra).observe(barra) : medirBarra();
globalThis.addEventListener?.("resize", medirBarra);

for (const capa of CONFIG.capas) {
  const casilla = document.getElementById(`capa-${capa.id}`);
  controlador.cambiarCapa(capa.id, casilla.checked);
  casilla.addEventListener("change", (evento) => {
    controlador.cambiarCapa(capa.id, evento.target.checked);
  });
}
for (const fondo of CONFIG.fondos) {
  document.getElementById(`fondo-${fondo.id}`).addEventListener("change", (evento) => {
    if (evento.target.checked) controlador.cambiarFondo(fondo.id);
  });
}

// --- menú del sitio (historia #602) -------------------------------------------------------
// Pulsar fuera del menú lo cierra; dentro (un enlace) se navega a la página.
document.addEventListener("click", (evento) => vista.pulsacionFueraDelMenu(evento.target));

// --- historia de la red (#1122) -----------------------------------------------------------
document.getElementById("historia-red").addEventListener("click", (evento) => {
  vista.pulsacionRelatoRed(evento, (origen) => controlador.verRelatoRed(origen));
});

// --- ficha ------------------------------------------------------------------------------
document.getElementById("ficha-cerrar").addEventListener("click", () => controlador.cerrarFicha({ devolverFoco: true }));
const ampliar = document.getElementById("ficha-ampliar");
ampliar.addEventListener("click", () => {
  vista.ampliarFicha(ampliar.getAttribute("aria-expanded") !== "true");
});
document.addEventListener("keydown", (evento) => {
  if (evento.key !== "Escape") return;
  if (controlador.cerrarRecorrido()) return; // #862: el reproductor, antes que todo lo demás
  if (vista.cerrarMenu()) return; // Escape cierra primero el menú del sitio (#602)
  if (avisoRecorrer.estaAbierto()) {
    avisoRecorrer.cerrar(); // Escape cierra primero el aviso del modo recorrer
    return;
  }
  if (avisos?.listaAbierta()) {
    avisos.cerrarLista(); // y la lista de avisos guardados antes que la ficha (#541)
    return;
  }
  if (avisos?.cancelarPunto()) return; // Escape primero cancela el modo punto
  if (cerrarHojaCapas()) return; // y pliega la hoja de capas antes que la ficha (#856)
  // #1126: la comparación se cierra antes que la ficha; el foco vuelve a «Ver cómo ha cambiado».
  if (controlador.cerrarComparacion()) {
    vista.enfocarTrasRecorrido(false);
    return;
  }
  if (document.body.dataset.ficha === "abierta") controlador.cerrarFicha({ devolverFoco: true });
});

// --- modo recorrer (historia #408) --------------------------------------------------------
// La geolocalización del navegador entra aquí como dependencia; la posición no sale de recorrer.js,
// el mapa y la vista. Solo se leen las colecciones de vías pecuarias y de planeamiento ya cargadas (nunca otras capas).
document.getElementById("recorrer-nota").textContent = CONFIG.recorrer.textos.nota;
document.getElementById("recorrer-precision").textContent = CONFIG.recorrer.avisoPrecision.texto; // fijo, no se re-anuncia
const recorrido = crearRecorrido({
  geolocalizacion: globalThis.navigator?.geolocation,
  vias: () => (controlador.estado.capas.vias_pecuarias?.cargada ? controlador.estado.datos.vias_pecuarias : null),
  // Historia #411: el planeamiento ya cargado del municipio (la capa puede estar apagada); sin dato, null.
  planeamiento: () =>
    controlador.estado.capas[CONFIG.recorrer.exclusion.capaPlaneamientoId]?.cargada
      ? controlador.estado.datos[CONFIG.recorrer.exclusion.capaPlaneamientoId]
      : null,
  municipios: () => controlador.estado.municipios,
  mapa,
  vista,
  config: { ...CONFIG.recorrer, textos: { ...CONFIG.recorrer.textos, lejosVia: RECORRE_VIA_TEXTOS.lejosVia } },
  // #1147: con una vía elegida en Recorre se mide solo esa; sin ella, se ofrece la cercana.
  viaElegida: () => controlador.viaParaSeguir(),
  // #1150: km aproximado; la posición solo pasa por esta función pura y se pinta.
  describirKm:
    textosRuta.km === null
      ? undefined
      : (punto, ejes, excluido) => kmDePosicion(punto, ejes, { maxM: CONFIG.recorrer.cercaM, textos: textosRuta.km, excluido }),
  alCambiar: (seguimiento) => controlador.ponerSeguimiento(seguimiento),
});

// Aviso de seguridad y respeto (historia #410): la primera vez se muestra antes de pedir la ubicación.
// Lo único que se guarda es el indicador «visto». El enlace al formulario solo existe con avisos
// abiertos, el formulario montado y un tramo publicado elegido.
const avisoRecorrer = crearAvisoRecorrer({
  almacen: () => globalThis.localStorage,
  vista,
  puedeAvisar: () => AVISOS_ABIERTOS && avisos !== null && controlador.puedeAvisar(),
  abrirAviso: () => avisos?.abrir(),
});
document.getElementById("recorrer").addEventListener("click", () => {
  if (recorrido.estaActivo()) recorrido.parar();
  else avisoRecorrer.antesDeRecorrer(() => recorrido.iniciar());
});
// Historia #1147: «Seguir esta vía», con el mismo aviso de respeto antes de pedir la ubicación. El
// botón desaparece al seguir: el foco pasa a «Dejar de seguir».
function seguirVia() {
  avisoRecorrer.antesDeRecorrer(() => {
    recorrido.iniciar();
    document.getElementById("recorrer").focus({ preventScroll: true });
  });
}
document.getElementById("recorrer-aviso-control").addEventListener("click", () => avisoRecorrer.abrir());
document.getElementById("recorrer-aviso-entendido").addEventListener("click", () => avisoRecorrer.entender());
document.getElementById("recorrer-aviso-cerrar").addEventListener("click", () => avisoRecorrer.cerrar());
document.getElementById("recorrer-aviso-enlace").addEventListener("click", () => avisoRecorrer.enviarAviso());
document.getElementById("recorrer-aviso").addEventListener("keydown", (evento) => vista.teclaAvisoRecorrer(evento));

// #1150: «Volver a mi posición»; el botón se oculta, así que el foco pasa a «Dejar de seguir».
const volver = document.getElementById("recorrer-volver");
if (RECORRE_KM_TEXTOS_VALIDACION !== null) volver.textContent = RECORRE_KM_TEXTOS.volver;
volver.addEventListener("click", () => {
  mapa.volverAPosicion();
  document.getElementById("recorrer").focus({ preventScroll: true });
});
// La tarjeta de posición queda por encima de la atribución (CC BY: se ve entera).
function medirAtribucion() {
  const caja = document.querySelector(".leaflet-control-attribution")?.getBoundingClientRect();
  if (caja) document.documentElement.style.setProperty("--atribucion-alto", `${Math.ceil(globalThis.innerHeight - caja.top)}px`);
}
const atribucion = document.querySelector(".leaflet-control-attribution");
if (globalThis.ResizeObserver && atribucion) new ResizeObserver(medirAtribucion).observe(atribucion);
globalThis.addEventListener?.("resize", medirAtribucion);

// --- avisos con foto (historia #369) -----------------------------------------------------
// Solo con `AVISOS_ABIERTOS`: con el interruptor apagado no se crea el formulario, no se pinta el
// botón (el controlador no marca nada como avisable) y no se pide nada a Cloudflare.

// Lee los bytes de la SALIDA del lienzo. Es el único sitio que lee bytes de un Blob: el fichero
// original de la foto nunca se lee, solo entra al decodificador del navegador.
async function leerSalidaCanvas(blob) {
  return new Uint8Array(await blob.arrayBuffer());
}

// Entorno real de `prepararFoto`: un HTMLImageElement decodifica (y aplica la orientación EXIF,
// `image-orientation: from-image`) y un lienzo dibuja a la medida y codifica en JPEG.
const entornoFoto = Object.freeze({
  async decodificar(original) {
    const enlace = URL.createObjectURL(original);
    const imagen = new Image();
    imagen.decoding = "async";
    try {
      imagen.src = enlace;
      await imagen.decode();
    } finally {
      URL.revokeObjectURL(enlace);
    }
    return {
      ancho: imagen.naturalWidth,
      alto: imagen.naturalHeight,
      dibujable: imagen,
      liberar: () => imagen.removeAttribute("src"),
    };
  },
  async codificar(imagen, ancho, alto, calidad) {
    const lienzo = document.createElement("canvas");
    lienzo.width = ancho;
    lienzo.height = alto;
    const contexto = lienzo.getContext("2d");
    if (!contexto) throw new Error("sin lienzo");
    contexto.fillStyle = "white"; // un PNG con transparencia no sale negro
    contexto.fillRect(0, 0, ancho, alto);
    contexto.imageSmoothingQuality = "high";
    contexto.drawImage(imagen, 0, 0, ancho, alto);
    const blob = await new Promise((resolver, rechazar) => {
      lienzo.toBlob((b) => (b ? resolver(b) : rechazar(new Error("sin JPEG"))), "image/jpeg", calidad);
    });
    lienzo.width = 0;
    lienzo.height = 0;
    return await leerSalidaCanvas(blob);
  },
});

// --- borrador del aviso en el dispositivo (historia #541, ADR 0109 y ADR 0111) ---------------
// Base `paso-comun-borradores` v1, almacén `borradores` con `autoIncrement` y clave FUERA de línea:
// el valor guardado tiene exactamente las claves de la política (lo construye borradores-avisos.js).
// Las fotos se guardan como `Uint8Array`, no como Blob. Cualquier error (base bloqueada, cuota,
// modo privado, sin base en el navegador) rechaza la promesa y el gestor lo trata como «no se
// puede guardar». Es el único acceso a la base del navegador de todo el sitio.
const BASE_BORRADORES = "paso-comun-borradores";
const ALMACEN_BORRADORES = "borradores";
const fabricaBorradores = () => globalThis.indexedDB;

function almacenBorradores(fabrica) {
  const abrirBase = () =>
    new Promise((resolver, rechazar) => {
      const bases = fabrica();
      if (!bases || typeof bases.open !== "function") {
        rechazar(new Error("sin almacenamiento"));
        return;
      }
      let peticion;
      try {
        peticion = bases.open(BASE_BORRADORES, 1);
      } catch (error) {
        rechazar(error);
        return;
      }
      peticion.onupgradeneeded = () => {
        const base = peticion.result;
        if (!base.objectStoreNames.contains(ALMACEN_BORRADORES)) {
          base.createObjectStore(ALMACEN_BORRADORES, { autoIncrement: true });
        }
      };
      peticion.onsuccess = () => resolver(peticion.result);
      peticion.onerror = () => rechazar(peticion.error ?? new Error("base no disponible"));
      peticion.onblocked = () => rechazar(new Error("base bloqueada"));
    });

  // Una transacción: `trabajo(almacen, transaccion, fijar)` pide lo que necesite y fija el
  // resultado; la promesa se cumple al completarse la transacción.
  async function enTransaccion(modo, trabajo) {
    const base = await abrirBase();
    try {
      return await new Promise((resolver, rechazar) => {
        let resultado;
        const transaccion = base.transaction(ALMACEN_BORRADORES, modo);
        transaccion.oncomplete = () => resolver(resultado);
        transaccion.onerror = () => rechazar(transaccion.error ?? new Error("transacción fallida"));
        transaccion.onabort = () => rechazar(transaccion.error ?? new Error("transacción abortada"));
        try {
          trabajo(transaccion.objectStore(ALMACEN_BORRADORES), transaccion, (valor) => {
            resultado = valor;
          });
        } catch (error) {
          try {
            transaccion.abort();
          } catch {
            // Ya terminada.
          }
          rechazar(error);
        }
      });
    } finally {
      base.close();
    }
  }

  return {
    listar: () =>
      enTransaccion("readonly", (almacen, _transaccion, fijar) => {
        const salida = [];
        const cursor = almacen.openCursor();
        cursor.onsuccess = () => {
          const actual = cursor.result;
          if (actual) {
            salida.push({ clave: actual.key, valor: actual.value });
            actual.continue();
          } else {
            fijar(salida);
          }
        };
      }),
    // Cuenta y añade en la MISMA transacción: dos pestañas no pasan del tope.
    anadirSiCabe: (valor, tope) =>
      enTransaccion("readwrite", (almacen, transaccion, fijar) => {
        const cuenta = almacen.count();
        cuenta.onsuccess = () => {
          if (cuenta.result >= tope) {
            fijar("lleno");
            return;
          }
          try {
            almacen.add(valor);
            fijar("guardado");
          } catch {
            transaccion.abort();
          }
        };
      }),
    borrar: (clave) =>
      enTransaccion("readwrite", (almacen) => {
        almacen.delete(clave);
      }),
  };
}

// Con los avisos cerrados nunca se abre (ni se crea) la base: solo se mira si ya existe.
async function existeBaseBorradores(fabrica) {
  try {
    const bases = fabrica();
    if (typeof bases?.databases !== "function") return false;
    const lista = await bases.databases();
    return Array.isArray(lista) && lista.some((b) => b?.name === BASE_BORRADORES);
  } catch {
    return false;
  }
}

const borradores = crearBorradores({
  almacen: almacenBorradores(fabricaBorradores),
  ahora: () => new Date(),
});

// Fecha local del guardado para la lista (dd/mm/aaaa).
const fechaGuardado = (instante) =>
  new Date(instante).toLocaleDateString("es-ES", { day: "2-digit", month: "2-digit", year: "numeric" });

function montarAvisos() {
  const cfg = CONFIG.avisos;
  const textos = cfg.textos;
  const ESPERA_MS = 30_000;
  let destino = null; // {municipio, capa, trailId, geometria} del formulario abierto
  let fotos = []; // [{bytes, enlace}] ya preparadas
  let punto = null;
  let enviando = false;
  let verificacion = null; // {api, widget, pendiente}
  let script = null; // promesa de la carga de Turnstile
  // Historia #499: aviso de uso «aquí se pasaba». Comparte con el aviso de #369 el destino, la
  // verificación y la recodificación de la foto; `activo` es el formulario abierto.
  const textosUso = cfg.uso.textos;
  let fotosUso = {}; // {antes, ahora}: [{bytes, enlace}] ya preparadas
  let activo = null;

  const formulario = crearFormularioAviso(document, textos, {
    alElegirFotos: elegirFotos,
    alQuitarFoto: quitarFoto,
    alPedirPunto: pedirPunto,
    alQuitarPunto: () => ponerPunto(null),
    alEnviar: enviar,
    alGuardar: guardarBorrador,
    alVolver: volver,
    alCopiarCodigo: async (codigo) => {
      try {
        await navigator.clipboard.writeText(codigo);
        vista.avisar(textos.codigoCopiado);
      } catch {
        // Sin portapapeles: el código sigue a la vista para copiarlo a mano.
      }
    },
  });

  // Turnstile: el script se inserta la primera vez que se abre el formulario, nunca al cargar.
  function cargarTurnstile() {
    if (script !== null) return script;
    const carga = new Promise((resolver, rechazar) => {
      const etiqueta = document.createElement("script");
      etiqueta.src = cfg.scriptTurnstile;
      etiqueta.async = true;
      etiqueta.addEventListener("load", () => {
        if (globalThis.turnstile) resolver(globalThis.turnstile);
        else rechazar(new Error("Turnstile sin cargar"));
      });
      etiqueta.addEventListener("error", () => rechazar(new Error("Turnstile sin cargar")));
      document.head.appendChild(etiqueta);
    });
    // Si falla, el siguiente intento lo vuelve a pedir.
    carga.catch(() => {
      if (script === carga) script = null;
    });
    script = carga;
    return carga;
  }

  async function prepararVerificacion() {
    const contenedor = activo?.contenedorVerificacion() ?? null;
    if (contenedor === null) return;
    const api = await cargarTurnstile();
    if (activo?.contenedorVerificacion() !== contenedor) return; // se cerró mientras cargaba
    const estado = { api, widget: null, pendiente: null };
    const terminar = (token, fallo) => {
      const pendiente = estado.pendiente;
      estado.pendiente = null;
      if (pendiente && fallo) pendiente.rechazar(fallo);
      else if (pendiente) pendiente.resolver(token);
    };
    estado.widget = api.render(contenedor, {
      sitekey: cfg.sitekey,
      action: cfg.accionTurnstile,
      execution: "execute",
      appearance: "interaction-only",
      language: "es",
      "response-field": false,
      callback: (token) => terminar(token, null),
      "error-callback": () => terminar(null, new Error("verificación fallida")),
      "expired-callback": () => api.reset(estado.widget),
    });
    verificacion = estado;
  }

  async function pedirToken() {
    if (verificacion === null) await prepararVerificacion();
    if (verificacion === null) throw new Error("sin verificación");
    const estado = verificacion;
    return await new Promise((resolver, rechazar) => {
      estado.pendiente = { resolver, rechazar };
      estado.api.execute(estado.widget);
    });
  }

  function quitarVerificacion() {
    if (verificacion !== null) {
      try {
        verificacion.api.remove(verificacion.widget);
      } catch {
        // El widget ya no existe.
      }
    }
    verificacion = null;
  }

  function soltarFotos() {
    for (const foto of fotos) URL.revokeObjectURL(foto.enlace);
    fotos = [];
  }

  function pintarFotos() {
    for (let i = 0; i < CONTRATO_VISOR.partes.foto_max; i += 1) {
      formulario.ponerFoto(i, fotos[i]?.enlace ?? null);
    }
  }

  async function elegirFotos(ficheros) {
    const libres = CONTRATO_VISOR.partes.foto_max - fotos.length;
    if (libres <= 0 || ficheros.length > libres) {
      formulario.mostrarErrorFoto(textos.errorFotos);
      return;
    }
    const abierto = destino;
    for (const original of ficheros) {
      formulario.ponerEstadoFotos(textos.preparandoFoto);
      const preparada = await prepararFoto(original, entornoFoto);
      if (destino !== abierto) return; // el formulario se cerró mientras se preparaba
      formulario.ponerEstadoFotos("");
      if (!preparada.ok) {
        formulario.mostrarErrorFoto(textos.fotoNoPreparada);
        continue;
      }
      const enlace = URL.createObjectURL(new Blob([preparada.bytes], { type: "image/jpeg" }));
      fotos = [...fotos, { bytes: preparada.bytes, enlace }];
      pintarFotos();
    }
  }

  function quitarFoto(i) {
    const foto = fotos[i];
    if (!foto) return;
    URL.revokeObjectURL(foto.enlace);
    fotos = fotos.filter((_, k) => k !== i);
    pintarFotos();
  }

  function ponerPunto(nuevo) {
    punto = nuevo;
    mapa.ponerMarcaPunto(nuevo);
    formulario.ponerPunto(nuevo);
  }

  function pedirPunto() {
    if (destino === null) return;
    if (esMovil()) vista.ampliarFicha(false); // en móvil la hoja se pliega para ver el mapa
    formulario.pidiendoPunto(true);
    mapa.pedirPunto((lonlat) => {
      formulario.pidiendoPunto(false);
      if (destino === null) return;
      const geometria = destino.geometria ?? mapa.geometriaDe(destino.capa, destino.trailId);
      if (puntoAdmitido(lonlat, geometria, TOLERANCIA_PUNTO_M)) {
        ponerPunto(redondearPunto(lonlat));
      } else {
        formulario.mostrarErrores([{ campo: "punto", texto: textos.puntoFuera }]);
      }
    });
  }

  // Rutina ÚNICA de envío de `aviso@1`, para el formulario y para los avisos guardados (#541).
  // `construir(token)` da el JSON de la parte `aviso` con el token de ESTE envío; `partes` son los
  // JPEG ya preparados. Devuelve {ok: true, codigo} o {ok: false, fallo: red|reintentable|definitivo}.
  async function enviarAlReceptor({ construir, partes }) {
    const control = new AbortController();
    const reloj = setTimeout(() => control.abort(), ESPERA_MS);
    let respuesta = { ok: false, fallo: "red" };
    try {
      const token = await Promise.race([
        pedirToken(),
        new Promise((_, rechazar) => {
          control.signal.addEventListener("abort", () => rechazar(new Error("tiempo agotado")));
        }),
      ]);
      let json = null;
      try {
        json = construir(token);
      } catch {
        json = null; // un aviso que no se puede construir: reenviar no lo arreglaría
      }
      if (json === null) {
        respuesta = { ok: false, fallo: "definitivo" };
      } else {
        const datos = new FormData();
        datos.append("aviso", json);
        partes.forEach((bytes, i) => {
          datos.append("foto", new Blob([bytes], { type: "image/jpeg" }), `foto-${i + 1}.jpg`);
        });
        const r = await fetch(cfg.receptor, {
          method: "POST",
          body: datos,
          mode: "cors",
          credentials: "omit",
          referrerPolicy: "no-referrer",
          cache: "no-store",
          signal: control.signal,
        });
        let cuerpo = null;
        try {
          cuerpo = await r.json();
        } catch {
          cuerpo = null;
        }
        respuesta = interpretarEnvio(r.status, cuerpo);
      }
    } catch {
      // Rechazo de fetch, tiempo agotado o la verificación que no carga o falla.
      respuesta = { ok: false, fallo: "red" };
    } finally {
      clearTimeout(reloj);
      enviando = false;
      // El token es de un solo uso: el widget se reinicia tras cada intento.
      try {
        verificacion?.api.reset(verificacion.widget);
      } catch {
        verificacion = null;
      }
    }
    return respuesta;
  }

  const textoFallo = (fallo) => (fallo === "red" ? textos.noDisponibleRed : textos.noDisponible);

  // «Guardar en este dispositivo»: activo, o desactivado si ya hay 5 guardados.
  async function estadoGuardar() {
    return (await borradores.lleno()) ? "lleno" : "activo";
  }

  async function enviar(valores) {
    if (destino === null || enviando) return;
    const resultado = validarFormulario({ ...valores, fotos: fotos.length, punto }, textos);
    if (!resultado.ok) {
      formulario.mostrarErrores(resultado.errores);
      return;
    }
    formulario.mostrarErrores([]);
    formulario.mostrarEnviando();
    enviando = true;
    const abierto = destino;
    const respuesta = await enviarAlReceptor({
      construir: (token) =>
        construirAviso({
          municipio: abierto.municipio,
          capa: abierto.capa,
          trailId: abierto.trailId,
          sentido: valores.sentido,
          mes: valores.mes_visita,
          mayor14: valores.mayor_14,
          correo: valores.correo,
          punto,
          turnstile: token,
        }),
      partes: fotos.map((foto) => foto.bytes),
    });
    if (destino !== abierto) return;
    if (respuesta.ok) {
      // Lo enviado se descarta; el código solo vive en la pantalla de éxito.
      soltarFotos();
      ponerPunto(null);
      quitarVerificacion();
      formulario.mostrarExito(respuesta.codigo);
      return;
    }
    const guardar = ofreceGuardar(respuesta.fallo) ? await estadoGuardar() : "oculto";
    if (destino !== abierto) return;
    formulario.mostrarFallo({ texto: textoFallo(respuesta.fallo), guardar });
  }

  // Historia #541: guarda en el dispositivo lo que se enviaría, sin el correo (no se pasa) ni
  // ningún token. Solo cuando la persona pulsa «Guardar en este dispositivo».
  async function guardarBorrador(valores) {
    if (destino === null || enviando || activo !== formulario) return;
    const resultado = validarFormulario(
      { ...valores, correo: "", fotos: fotos.length, punto },
      textos,
    );
    if (!resultado.ok) {
      formulario.mostrarErrores(resultado.errores);
      return;
    }
    formulario.mostrarErrores([]);
    const abierto = destino;
    const guardado = await borradores.guardar({
      municipio: abierto.municipio,
      capa: abierto.capa,
      trailId: abierto.trailId,
      sentido: valores.sentido,
      mes: valores.mes_visita,
      mayor14: valores.mayor_14,
      punto,
      fotos: fotos.map((foto) => foto.bytes),
    });
    if (destino !== abierto) return;
    if (guardado.ok) {
      volver();
      await abrirLista(textos.guardado);
    } else if (guardado.motivo === "limite") {
      formulario.ponerGuardar("lleno");
    } else {
      formulario.mostrarNoSePuedeGuardar();
    }
  }

  // --- lista de avisos guardados (historia #541) ---
  let miniaturas = []; // URLs de las fotos de la lista abierta, revocadas al cerrarla

  function soltarMiniaturas() {
    for (const url of miniaturas) URL.revokeObjectURL(url);
    miniaturas = [];
  }

  const nombreMunicipio = (ine) =>
    controlador.estado.municipios.find((m) => m.ine === ine)?.nombre ?? null;

  function itemDeBorrador({ clave, registro }) {
    const urls = registro.fotos.map((bytes) =>
      URL.createObjectURL(new Blob([bytes], { type: "image/jpeg" })),
    );
    miniaturas = [...miniaturas, ...urls];
    const resumen = resumenBorrador(registro, {
      nombresMes: cfg.meses,
      rotulosSentido: textos.sentidos,
      nombreMunicipio,
      fecha: fechaGuardado,
    });
    return { clave, resumen: rotularResumen(resumen, textos.borradorResumen), fotos: urls };
  }

  function ponerBorradores(n) {
    lista.ponerControl(n);
  }

  // Abre (o repinta) la lista. Barre antes de pintar nada; sin borradores vigentes, se cierra.
  async function abrirLista(estadoInicial = null) {
    if (enviando) return;
    if (destino !== null) volver();
    const { vigentes, caducados } = await borradores.barrer();
    if (caducados > 0) vista.avisar(textos.borradoresCaducados.replaceAll("{n}", String(caducados)));
    ponerBorradores(vigentes.length);
    soltarMiniaturas();
    if (vigentes.length === 0) {
      cerrarLista();
      if (estadoInicial !== null) vista.avisar(estadoInicial);
      return;
    }
    quitarVerificacion(); // el contenedor anterior desaparece al repintar
    activo = lista;
    lista.mostrar(vigentes.map(itemDeBorrador));
    if (estadoInicial !== null) lista.ponerEstado(estadoInicial);
    const avisarNoAlcanzable = () => {
      if (activo === lista && lista.estaAbierta()) lista.ponerEstado(textos.receptorNoAlcanzable);
    };
    prepararVerificacion().catch(() => {
      verificacion = null;
      avisarNoAlcanzable();
    });
    comprobar().then((alcanzable) => {
      if (!alcanzable) avisarNoAlcanzable();
    });
  }

  // Mientras se envía un borrador la lista no se cierra (ni con su botón ni con Escape), como el
  // formulario: así el código del 201 siempre se muestra.
  function cerrarLista() {
    if (enviando && activo === lista) return;
    if (activo === lista) {
      quitarVerificacion();
      activo = null;
    }
    soltarMiniaturas();
    lista.cerrar();
  }

  // Envía UN borrador, solo porque la persona ha pulsado «Enviar» sobre él, con un token nuevo y
  // el correo que escriba ahora (opcional).
  async function enviarBorrador(clave, valoresLista) {
    if (enviando || activo !== lista) return;
    const correo = String(valoresLista?.correo ?? "").trim();
    if (correo !== "" && !correoValido(correo)) {
      lista.ponerEstado(textos.errorCorreo);
      return;
    }
    enviando = true; // antes de leer: una segunda pulsación no envía dos veces
    lista.mostrarEnviando(clave);
    const registro = await borradores.obtener(clave);
    if (registro === null) {
      enviando = false;
      await abrirLista(); // ya no es vigente: se ha borrado y la lista se repinta
      return;
    }
    const respuesta = await enviarAlReceptor({
      construir: (token) => avisoDesdeBorrador(registro, { correo, turnstile: token }),
      partes: registro.fotos,
    });
    // Con 201 el borrador se borra SIEMPRE, antes de mirar si la lista sigue abierta: un éxito
    // recibido nunca deja el borrador para reenviarlo (duplicado sin código). Si el borrado
    // falla, el código se muestra igual (el éxito manda) y el borrador sigue hasta que se borre
    // a mano o caduque.
    if (respuesta.ok) await borradores.borrar(clave);
    if (activo !== lista) return;
    if (respuesta.ok) {
      quitarVerificacion();
      soltarMiniaturas();
      lista.mostrarExito(respuesta.codigo);
      const { vigentes } = await borradores.barrer();
      ponerBorradores(vigentes.length);
      return;
    }
    lista.ponerEstado(textoFallo(respuesta.fallo));
  }

  async function borrarBorrador(clave) {
    if (enviando || activo !== lista) return;
    await borradores.borrar(clave);
    await abrirLista(textos.borradorBorrado);
  }

  const copiarCodigo = async (codigo) => {
    try {
      await navigator.clipboard.writeText(codigo);
      vista.avisar(textos.codigoCopiado);
    } catch {
      // Sin portapapeles: el código sigue a la vista para copiarlo a mano.
    }
  };

  const lista = crearListaBorradores(document, textos, {
    alAbrir: () => abrirLista(),
    alEnviar: enviarBorrador,
    alBorrar: borrarBorrador,
    alCerrar: cerrarLista,
    alCopiarCodigo: copiarCodigo,
  });

  // Comprobación previa: un GET sin datos del aviso, solo al abrir el formulario o la lista.
  const comprobar = () =>
    comprobarReceptor({
      receptor: cfg.receptor,
      pedir: (url, opciones) => fetch(url, opciones),
      crearAbortador: () => new AbortController(),
      temporizador: { poner: (f, ms) => setTimeout(f, ms), quitar: (id) => clearTimeout(id) },
    });

  // Limpia todo lo del formulario: fotos, punto, modo punto y widget.
  function descartar() {
    if (destino === null) return;
    destino = null;
    mapa.cancelarPunto();
    soltarFotos();
    soltarFotosUso();
    punto = null;
    mapa.ponerMarcaPunto(null);
    quitarVerificacion();
    formulario.cerrar();
    formularioUso.cerrar();
    activo = null;
  }

  function volver() {
    descartar();
    controlador.cerrarAviso();
  }

  function abrir() {
    if (enviando && activo === lista) return; // un borrador en envío: la lista no se cierra
    const elegido = controlador.abrirAviso();
    if (elegido === null) return;
    if (activo === lista) cerrarLista();
    descartar();
    destino = elegido;
    activo = formulario;
    formulario.mostrar({
      meses: mesesDeVisita(new Date(), cfg.meses),
      plantillas: cfg.plantillas,
      nombresMes: cfg.meses,
      responsable: cfg.responsable,
      informacionCompleta: cfg.informacionCompleta,
    });
    // Historia #541: si la verificación no carga o la comprobación previa no llega al receptor,
    // se avisa antes de rellenar y se ofrece guardar; el formulario sigue usable.
    const abierto = destino;
    const avisarNoAlcanzable = async () => {
      if (destino !== abierto || activo !== formulario) return;
      const guardar = await estadoGuardar();
      if (destino !== abierto || activo !== formulario) return;
      formulario.mostrarReceptorNoAlcanzable(guardar);
    };
    prepararVerificacion().catch(() => {
      verificacion = null;
      avisarNoAlcanzable();
    });
    comprobar().then((alcanzable) => {
      if (!alcanzable) avisarNoAlcanzable();
    });
  }

  // --- aviso de uso (historia #499) ---
  function soltarFotosUso() {
    for (const foto of Object.values(fotosUso)) URL.revokeObjectURL(foto.enlace);
    fotosUso = {};
  }

  async function elegirFotoUso(rol, original) {
    const abierto = destino;
    formularioUso.ponerEstadoFoto(textosUso.preparandoFoto);
    const preparada = await prepararFoto(original, entornoFoto);
    if (destino !== abierto || activo !== formularioUso) return; // el formulario se cerró
    formularioUso.ponerEstadoFoto("");
    if (!preparada.ok) {
      formularioUso.mostrarErrores([{ campo: "fotos", texto: textosUso.fotoNoPreparada }]);
      return;
    }
    if (fotosUso[rol]) URL.revokeObjectURL(fotosUso[rol].enlace);
    const enlace = URL.createObjectURL(new Blob([preparada.bytes], { type: "image/jpeg" }));
    fotosUso = { ...fotosUso, [rol]: { bytes: preparada.bytes, enlace } };
    formularioUso.ponerFoto(rol, enlace);
  }

  function quitarFotoUso(rol) {
    const foto = fotosUso[rol];
    if (!foto) return;
    URL.revokeObjectURL(foto.enlace);
    const { [rol]: _quitada, ...resto } = fotosUso;
    fotosUso = resto;
    formularioUso.ponerFoto(rol, null);
  }

  // Las fotos van en el orden del contrato (antes, ahora): el rol de cada parte `foto`.
  const rolesConFoto = () => CONTRATO_USO_VISOR.roles_foto.filter((rol) => fotosUso[rol]);

  async function enviarUso(valores) {
    if (destino === null || enviando || activo !== formularioUso) return;
    const ahora = new Date();
    const resultado = validarFormularioUso({ ...valores, fotos: rolesConFoto() }, textosUso, ahora);
    if (!resultado.ok) {
      formularioUso.mostrarErrores(resultado.errores);
      return;
    }
    formularioUso.mostrarErrores([]);
    formularioUso.mostrarEnviando();
    enviando = true;
    const abierto = destino;
    const control = new AbortController();
    const reloj = setTimeout(() => control.abort(), ESPERA_MS);
    let respuesta = { ok: false, motivo: "no_disponible" };
    try {
      const token = await Promise.race([
        pedirToken(),
        new Promise((_, rechazar) => {
          control.signal.addEventListener("abort", () => rechazar(new Error("tiempo agotado")));
        }),
      ]);
      const roles = rolesConFoto();
      const datos = new FormData();
      datos.append(
        "aviso",
        construirAvisoUso(
          {
            municipio: abierto.municipio,
            capa: abierto.capa,
            trailId: abierto.trailId,
            decadaDesde: valores.decada_desde,
            decadaHasta: valores.decada_hasta,
            modo: valores.modo,
            estadoActual: valores.estado_actual,
            fotos: roles,
            mayor14: valores.mayor_14,
            consentimientoCita: valores.consentimiento_cita === true,
            correo: valores.correo,
            turnstile: token,
          },
          ahora,
        ),
      );
      roles.forEach((rol, i) => {
        datos.append("foto", new Blob([fotosUso[rol].bytes], { type: "image/jpeg" }), `foto-${i + 1}.jpg`);
      });
      const r = await fetch(cfg.receptor, {
        method: "POST",
        body: datos,
        mode: "cors",
        credentials: "omit",
        referrerPolicy: "no-referrer",
        cache: "no-store",
        signal: control.signal,
      });
      let cuerpo = null;
      try {
        cuerpo = await r.json();
      } catch {
        cuerpo = null;
      }
      respuesta = interpretarRespuestaUso(r.status, cuerpo);
    } catch {
      respuesta = { ok: false, motivo: "no_disponible" };
    } finally {
      clearTimeout(reloj);
      enviando = false;
      // El token es de un solo uso: el widget se reinicia tras cada intento.
      try {
        verificacion?.api.reset(verificacion.widget);
      } catch {
        verificacion = null;
      }
    }
    if (destino !== abierto || activo !== formularioUso) return;
    if (respuesta.ok) {
      // Lo enviado se descarta; el código solo vive en la pantalla de éxito. Nada se guarda ni
      // se pinta en el visor a partir de lo enviado.
      soltarFotosUso();
      quitarVerificacion();
      formularioUso.mostrarExito(respuesta.codigo);
    } else {
      const textoMotivo = {
        limite: textosUso.errorLimite,
        verificacion: textosUso.errorVerificacion,
        tamano: textosUso.errorTamano,
      }[respuesta.motivo];
      formularioUso.mostrarNoDisponible(textoMotivo ?? textosUso.noDisponible);
    }
  }

  const formularioUso = crearFormularioUso(document, textosUso, {
    alElegirFoto: elegirFotoUso,
    alQuitarFoto: quitarFotoUso,
    alEnviar: enviarUso,
    alVolver: volver,
    alCopiarCodigo: async (codigo) => {
      try {
        await navigator.clipboard.writeText(codigo);
        vista.avisar(textosUso.codigoCopiado);
      } catch {
        // Sin portapapeles: el código sigue a la vista para copiarlo a mano.
      }
    },
  });

  function abrirUso() {
    if (enviando && activo === lista) return; // un borrador en envío: la lista no se cierra
    const elegido = controlador.abrirAviso();
    if (elegido === null) return;
    if (activo === lista) cerrarLista();
    descartar();
    destino = elegido;
    activo = formularioUso;
    formularioUso.mostrar({
      decadas: decadasDeUso(new Date()),
      responsable: cfg.responsable,
      informacionCompleta: cfg.informacionCompleta,
    });
    prepararVerificacion().catch(() => {
      verificacion = null;
    });
  }

  function cancelarPunto() {
    if (destino === null || activo !== formulario || !mapa.cancelarPunto()) return false;
    formulario.pidiendoPunto(false);
    return true;
  }

  const listaAbierta = () => lista.estaAbierta();

  return {
    abrir,
    abrirUso,
    descartar,
    cancelarPunto,
    abrirLista,
    cerrarLista,
    listaAbierta,
    ponerBorradores,
  };
}
// --- fin de los avisos -------------------------------------------------------------------

if (AVISOS_ABIERTOS) avisos = montarAvisos();

// Historia #541: al abrir el visor, ANTES de pintar nada de los borradores, se borran los
// caducados y los no válidos. Con los avisos cerrados solo si la base ya existía (nunca se crea) y
// no se pinta nada de los borradores. Nada se envía aquí: el gestor no puede enviar.
async function barrerBorradores() {
  if (!AVISOS_ABIERTOS && !(await existeBaseBorradores(fabricaBorradores))) return;
  const { vigentes, caducados } = await borradores.barrer();
  if (caducados > 0) {
    vista.avisar(CONFIG.avisos.textos.borradoresCaducados.replaceAll("{n}", String(caducados)));
  }
  if (AVISOS_ABIERTOS) avisos?.ponerBorradores(vigentes.length);
}
barrerBorradores();

// --- medición de visitas (historia #480, ADR 0095) -----------------------------------------
// Solo con `MEDICION_ACTIVA`. Una petición GET sin cookies, sin esperarla y sin reintentos; ningún
// script de terceros. medicion.js decide qué se cuenta; aquí solo se lee el entorno y se pide.
function enviarMedicion(url) {
  return fetch(url, {
    method: "GET",
    mode: "no-cors",
    credentials: "omit",
    cache: "no-store",
    referrerPolicy: "strict-origin",
    keepalive: true,
  }).catch(() => {});
}

function montarMedicion() {
  const textos = CONFIG.medicion.textos;
  const nota = document.getElementById("privacidad");
  const cuerpo = document.getElementById("privacidad-texto");
  nota.querySelector("summary").textContent = textos.resumen;
  for (const parrafo of textos.parrafos) {
    const p = document.createElement("p");
    p.textContent = parrafo;
    cuerpo.appendChild(p);
  }
  nota.hidden = false;
  return crearMedidor({
    config: CONFIG.medicion,
    activa: MEDICION_ACTIVA,
    enviar: enviarMedicion,
    entorno: () => ({
      hostname: location.hostname,
      webdriver: globalThis.navigator?.webdriver,
      gpc: globalThis.navigator?.globalPrivacyControl,
      dnt: globalThis.navigator?.doNotTrack,
      recorriendo: recorrido?.estaActivo?.() === true,
      referrer: document.referrer,
    }),
  });
}
// --- fin de la medición --------------------------------------------------------------------

// Historia #1126 (ADR 0181): los enlaces de antes (Caminos, Ruta, Historia) se traducen a la forma
// nueva antes de arrancar; el controlador reescribe el enlace al aplicarlos.
if (MEDICION_ACTIVA) medicion = montarMedicion();

controlador.iniciar(normalizarEnlace(leerEnlace(location.search)));
medicion?.visita(); // no espera a la carga de los datos
