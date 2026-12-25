// Flujo de la página de un municipio `/municipio` (historia #760, ADR 0134 §4), con todo inyectado:
// el documento, `pedir`, la búsqueda de la URL, el historial y la librería de mapas. El composition
// root real es `inicio-municipio.js`.
//
// Pide, como las colas de antes, el índice y `mis-decisiones` de cada colección (indicios y tramos a
// verificar) de ESTE municipio. Un índice que falta en una pestaña dice «Sin paquetes desplegados»
// y no rompe la otra (CA6). El estado (pestaña, vista, zona y caso elegido) vive en la URL y se
// reescribe con `replaceState` (CA5, CA1).

import { arrancarConAmbito, municipiosDe } from "./ambito.js";
import { CONFIG, FONDOS, TEXTOS, TEXTOS_CRUCE_CAUCE, TEXTOS_CRUCES, TEXTOS_FRANJAS, TEXTOS_GRUPOS, TEXTOS_INDICIOS, TEXTOS_NAVEGACION } from "./config.js";
import { ESTADOS } from "./cola.js";
import { crearMapaMunicipio } from "./mapa-municipio.js";
import { centroDe, parametrosDeVuelta, urlMunicipio, validarEstadoMunicipio } from "./municipio.js";
import { cargarColaMunicipio } from "./pagina-cola.js";
import { cargarColaFranjasMunicipio } from "./pagina-cola-franjas.js";
import { enlaceColaFranjas } from "./paquete-franja.js";
import { cargarColaIndiciosMunicipio } from "./pagina-cola-indicios.js";
import { almacenNavegador } from "./filtro-pendientes.js";
import { crearVistaCola } from "./vista-cola.js";
import { crearVistaColaIndicios } from "./vista-cola-indicios.js";
import { crearVistaMunicipio } from "./vista-municipio.js";

// En el mapa del municipio se buscan casos: el fondo inicial es el mapa gris del IGN.
export const FONDO_MUNICIPIO = "mapa";

const conCalificativo = (f) =>
  (f.calificativos ?? []).map((c) => ` · ${TEXTOS_NAVEGACION.calificativos_cortos[c]}`).join("");

// Casos del mapa a partir de las filas de la cola de cada pestaña.
export function casosDe(pestana, modelo) {
  if (modelo === null) return [];
  return modelo.filas.map((f) => ({
    id: pestana === "indicios" ? f.tramo : f.candidato,
    titulo: pestana === "indicios" ? f.rotulo : TEXTOS_NAVEGACION.caso_tramo.replace("{n}", String(f.posicion)),
    estado: f.estado ?? "sin_datos",
    estadoTexto: f.estadoTexto + conCalificativo(f),
    confianza: f.confianza,
    enlace: f.enlace,
    centro: centroDe({ centro: f.centro }),
  }));
}

const conVuelta = (href, estado) => `${href}&${parametrosDeVuelta(estado)}`;

export async function arrancarMunicipio({
  documento,
  pedir,
  busqueda,
  historial = null,
  L = null,
  municipios,
  crucesActivo = CONFIG.cruces.activo,
  caucesActivo = CONFIG.cauces.activo,
  gruposActivo = CONFIG.grupos.activo,
  almacen = almacenNavegador(),
}) {
  const raiz = documento.getElementById("municipio");
  const vista = crearVistaMunicipio(documento, TEXTOS, TEXTOS_NAVEGACION);
  const validado = validarEstadoMunicipio(busqueda);
  const ficha = validado.ok ? municipios.find((m) => m.ine === validado.ine) : undefined;
  if (!validado.ok || ficha === undefined) {
    vista.pintarDesconocido(raiz);
    return { estado: "desconocido" };
  }
  const estado = { ine: validado.ine, pestana: validado.pestana, vista: validado.vista, zona: validado.zona, sel: validado.sel };
  vista.pintarCargando(raiz, ficha);

  const [indicios, candidatos, franjas] = await Promise.all([
    cargarColaIndiciosMunicipio(pedir, estado.ine, { caucesActivo, gruposActivo }),
    cargarColaMunicipio(pedir, estado.ine),
    cargarColaFranjasMunicipio(pedir, estado.ine),
  ]);
  // Historia #774 (ADR 0135 §5): con índice de franjas desplegado, un enlace a su cola; sin él, la
  // página queda exactamente como antes.
  const enlaceFranjas =
    franjas.modelo === null || franjas.modelo.filas.length === 0
      ? null
      : {
          href: enlaceColaFranjas(estado.ine),
          texto: TEXTOS_FRANJAS.enlace_a_franjas_n.replace("{n}", String(franjas.modelo.filas.length)),
        };
  const modelos = { indicios: indicios.modelo, candidatos: candidatos.modelo };
  const recuentos = {
    indicios: modelos.indicios?.filas.length ?? null,
    candidatos: modelos.candidatos?.filas.length ?? null,
  };
  const vistaIndicios = crearVistaColaIndicios(documento, TEXTOS, TEXTOS_INDICIOS, crucesActivo ? TEXTOS_CRUCES : null, TEXTOS_NAVEGACION, almacen, caucesActivo ? TEXTOS_CRUCE_CAUCE : null, gruposActivo ? TEXTOS_GRUPOS : null);
  const vistaCandidatos = crearVistaCola(documento, TEXTOS, almacen, TEXTOS_NAVEGACION);

  const escribirUrl = () => historial?.replaceState(null, "", urlMunicipio(estado));
  let mapa = null;
  let tarjeta = null;

  function pintarLista(panel, pestana, modelo) {
    // Los enlaces a la ficha llevan de dónde se vino, para que «Volver» regrese aquí (CA1).
    const vuelta = { pestana, vista: "lista", zona: null };
    const conEnlaces = { ...modelo, filas: modelo.filas.map((f) => ({ ...f, enlace: conVuelta(f.enlace, vuelta) })) };
    const seccion =
      pestana === "indicios"
        ? vistaIndicios.seccionMunicipio(estado.ine, conEnlaces, { conTitulo: false })
        : vistaCandidatos.seccionMunicipio(estado.ine, conEnlaces, { conTitulo: false, buscarProvisionales: candidatos.buscarProvisionales ?? null });
    panel.appendChild(seccion);
  }

  function pintarPanel(panel) {
    mapa?.mapa.remove?.();
    mapa = null;
    tarjeta = null;
    panel.replaceChildren();
    const modelo = modelos[estado.pestana];
    if (modelo === null) {
      vista.sinPaquetes(panel);
      return;
    }
    const casos = casosDe(estado.pestana, modelo);
    const conPosicion = casos.filter((c) => c.centro !== null);
    if (estado.vista === "lista" || conPosicion.length === 0) {
      // Índice antiguo sin `centro` (CA7): se dice y la vista se queda en la lista.
      if (estado.vista === "mapa") panel.appendChild(vista.avisoSinPosiciones());
      pintarLista(panel, estado.pestana, modelo);
      return;
    }
    const estados = [...new Set(conPosicion.map((c) => c.estado))].sort((a, b) => ESTADOS.indexOf(a) - ESTADOS.indexOf(b));
    // La leyenda usa los rótulos cortos; el `title` y la tarjeta, el estado completo.
    const textosEstado = { ...TEXTOS.estadosCortos, sin_datos: TEXTOS.estadoNoDisponible };
    tarjeta = vista.pintarMapa(panel, {
      estados,
      textosEstado,
      fondos: FONDOS,
      fondoInicial: FONDO_MUNICIPIO,
      alCambiarFondo: (id) => mapa?.ponerFondo(id),
    });
    if (!L) return;
    const enlaceDe = (caso) => conVuelta(caso.enlace, { pestana: estado.pestana, vista: "mapa", zona: estado.zona });
    let elegido = null;
    mapa = crearMapaMunicipio(L, tarjeta.contenedor, {
      casos,
      fondos: FONDOS,
      fondoInicial: FONDO_MUNICIPIO,
      documento,
      zona: estado.zona,
      sel: estado.sel,
      alElegir: (caso) => {
        elegido = caso;
        estado.sel = caso.id;
        tarjeta.mostrarCaso(caso, enlaceDe(caso));
        escribirUrl();
      },
      alMover: (zona) => {
        estado.zona = zona;
        if (elegido) tarjeta.actualizarEnlace(enlaceDe(elegido));
        escribirUrl();
      },
    });
  }

  const pintado = vista.pintarMunicipio(raiz, ficha, {
    estado,
    recuentos,
    franjas: enlaceFranjas,
    alPestana: (id) => {
      if (estado.pestana === id) return;
      estado.pestana = id;
      estado.sel = null;
      pintado.marcar(estado);
      pintarPanel(pintado.panel);
      escribirUrl();
    },
    alVista: (id) => {
      if (estado.vista === id) return;
      estado.vista = id;
      pintado.marcar(estado);
      pintarPanel(pintado.panel);
      escribirUrl();
    },
  });
  pintarPanel(pintado.panel);
  return { estado: "municipio", modelos, recuentos, franjas: enlaceFranjas, url: () => urlMunicipio(estado), mapa: () => mapa };
}

// Con el ámbito del despliegue (historia #987): los municipios salen de `/ambito.json`, que se pide
// antes que nada.
export function iniciarMunicipio({ documento, pedir, busqueda, historial = null, L = null, crucesActivo, caucesActivo, gruposActivo, almacen }) {
  return arrancarConAmbito({
    documento,
    pedir,
    idRaiz: "municipio",
    arrancar: (ambito) =>
      arrancarMunicipio({ documento, pedir, busqueda, historial, L, municipios: municipiosDe(ambito), crucesActivo, caucesActivo, ...(gruposActivo === undefined ? {} : { gruposActivo }), almacen }),
  });
}
