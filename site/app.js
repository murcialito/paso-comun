// Composición del visor (historia #85, ADR 0037; rediseño #185, ADR 0051): único sitio que junta
// `document`, `fetch`, `location`, mapa.js, controlador.js, vista.js, enlace.js y config.js.
// Historia #369: también el formulario de avisos (avisos.js y vista-avisos.js), el lienzo que
// recodifica las fotos y Turnstile, todo detrás de `AVISOS_ABIERTOS` (apagado).
// Historia #480: también la medición de visitas (medicion.js), detrás de `MEDICION_ACTIVA` (apagado).

import {
  avisable,
  construirAviso,
  construirAvisoUso,
  decadasDeUso,
  interpretarRespuesta,
  interpretarRespuestaUso,
  mesesDeVisita,
  prepararFoto,
  puntoAdmitido,
  redondearPunto,
  validarFormulario,
  validarFormularioUso,
  CONTRATO_USO_VISOR,
  CONTRATO_VISOR,
  TOLERANCIA_PUNTO_M,
} from "./avisos.js";
import { AVISOS_ABIERTOS, CONFIG, MEDICION_ACTIVA } from "./config.js";
import { crearControlador } from "./controlador.js";
import { escribirEnlace, leerEnlace } from "./enlace.js";
import { temaDe } from "./estilos-capas.js";
import { crearMapa } from "./mapa.js";
import { crearMedidor } from "./medicion.js";
import { crearGpx, crearGpxVia, procedenciaUtil } from "./gpx.js";
import { crearRecorrido } from "./recorrer.js";
import { crearAvisoRecorrer } from "./recorrer-aviso.js";
import { crearFormularioAviso, crearFormularioUso } from "./vista-avisos.js";
import { crearVista } from "./vista.js";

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
    const hoja = document.body.dataset.ficha === "abierta" ? caja(".pc-ficha") : caja(".pc-cuerpo");
    return {
      arriba: barra ? barra.bottom : 0,
      abajo: hoja ? Math.max(0, globalThis.innerHeight - hoja.top) : 0,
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
  tema: temaActual(),
  relleno,
  animar: !sinMovimiento,
});
consulta?.addEventListener?.("change", () => mapa.ponerTema(temaActual()));

controlador = crearControlador({
  mapa,
  cargarJson,
  vista,
  config: CONFIG,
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
plegar.addEventListener("click", () => {
  vista.plegarPanel(plegar.getAttribute("aria-expanded") !== "true");
});
vista.plegarPanel(false);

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

// --- ficha ------------------------------------------------------------------------------
document.getElementById("ficha-cerrar").addEventListener("click", () => controlador.cerrarFicha());
const ampliar = document.getElementById("ficha-ampliar");
ampliar.addEventListener("click", () => {
  vista.ampliarFicha(ampliar.getAttribute("aria-expanded") !== "true");
});
document.addEventListener("keydown", (evento) => {
  if (evento.key !== "Escape") return;
  if (vista.cerrarMenu()) return; // Escape cierra primero el menú del sitio (#602)
  if (avisoRecorrer.estaAbierto()) {
    avisoRecorrer.cerrar(); // Escape cierra primero el aviso del modo recorrer
    return;
  }
  if (avisos?.cancelarPunto()) return; // Escape primero cancela el modo punto
  if (document.body.dataset.ficha === "abierta") controlador.cerrarFicha();
});

// --- modo recorrer (historia #408) --------------------------------------------------------
// La geolocalización del navegador entra aquí como dependencia; la posición no sale de recorrer.js,
// el mapa y la vista. Solo se lee la colección de vías pecuarias ya cargada (nunca otras capas).
document.getElementById("recorrer-nota").textContent = CONFIG.recorrer.textos.nota;
document.getElementById("recorrer-precision").textContent = CONFIG.recorrer.avisoPrecision.texto; // fijo, no se re-anuncia
const recorrido = crearRecorrido({
  geolocalizacion: globalThis.navigator?.geolocation,
  vias: () => (controlador.estado.capas.vias_pecuarias?.cargada ? controlador.estado.datos.vias_pecuarias : null),
  municipios: () => controlador.estado.municipios,
  mapa,
  vista,
  config: CONFIG.recorrer,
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
document.getElementById("recorrer-aviso-control").addEventListener("click", () => avisoRecorrer.abrir());
document.getElementById("recorrer-aviso-entendido").addEventListener("click", () => avisoRecorrer.entender());
document.getElementById("recorrer-aviso-cerrar").addEventListener("click", () => avisoRecorrer.cerrar());
document.getElementById("recorrer-aviso-enlace").addEventListener("click", () => avisoRecorrer.enviarAviso());
document.getElementById("recorrer-aviso").addEventListener("keydown", (evento) => vista.teclaAvisoRecorrer(evento));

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
    const control = new AbortController();
    const reloj = setTimeout(() => control.abort(), ESPERA_MS);
    let respuesta = { ok: false };
    try {
      const token = await Promise.race([
        pedirToken(),
        new Promise((_, rechazar) => {
          control.signal.addEventListener("abort", () => rechazar(new Error("tiempo agotado")));
        }),
      ]);
      const datos = new FormData();
      datos.append(
        "aviso",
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
      );
      fotos.forEach((foto, i) => {
        datos.append("foto", new Blob([foto.bytes], { type: "image/jpeg" }), `foto-${i + 1}.jpg`);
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
      respuesta = interpretarRespuesta(r.status, cuerpo);
    } catch {
      respuesta = { ok: false };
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
    if (destino !== abierto) return;
    if (respuesta.ok) {
      // Lo enviado se descarta; el código solo vive en la pantalla de éxito.
      soltarFotos();
      ponerPunto(null);
      quitarVerificacion();
      formulario.mostrarExito(respuesta.codigo);
    } else {
      formulario.mostrarNoDisponible();
    }
  }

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
    const elegido = controlador.abrirAviso();
    if (elegido === null) return;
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
    // Si Turnstile no carga, el envío dirá «no disponible» (CA11).
    prepararVerificacion().catch(() => {
      verificacion = null;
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
    const elegido = controlador.abrirAviso();
    if (elegido === null) return;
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

  return { abrir, abrirUso, descartar, cancelarPunto };
}
// --- fin de los avisos -------------------------------------------------------------------

if (AVISOS_ABIERTOS) avisos = montarAvisos();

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

if (MEDICION_ACTIVA) medicion = montarMedicion();

controlador.iniciar(leerEnlace(location.search));
medicion?.visita(); // no espera a la carga de los datos
