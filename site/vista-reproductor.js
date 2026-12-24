// Reproductor del recorrido por los vuelos de un tramo (historia #862, ADR 0157). Módulo de vista:
// el único, con vista.js, que toca el DOM del reproductor. No importa nada: recibe el `document`,
// el reloj, `matchMedia` (movimiento reducido), los textos, el ritmo y la lógica pura de
// reproductor.js por inyección, así que se prueba con un documento falso y #864 lo reutiliza con
// un recorrido ya validado, sin conocer la ficha ni el enlace (CA15).
// Escenario: el fotograma del vuelo (ventana del tramo, `object-fit: contain`) con el trazo encima
// en SVG, del mismo tamaño y `viewBox`: los dos se ajustan igual, así que el trazo queda exacto.
// Las imágenes se piden al servidor de cada vuelo desde el navegador; nada se aloja ni se guarda.

const SVG_NS = "http:" + "//www.w3.org/2000/svg";
// Historia #971: esperas (ms) antes de cada reintento de una imagen del recorrido.
const ESPERAS_REINTENTO_IMAGEN = [600, 1800];
const URL_SEGURA = /^https:\/\/\S/;

// Iconos (decorativos: el nombre del botón va en `aria-label`).
const ICONOS = {
  reproducir: [["polygon", { points: "8,5 19,12 8,19" }]],
  pausar: [
    ["rect", { x: "6", y: "5", width: "4", height: "14", rx: "1" }],
    ["rect", { x: "14", y: "5", width: "4", height: "14", rx: "1" }],
  ],
  repetir: [
    ["path", { d: "M5 12a7 7 0 1 0 2.05-4.95", fill: "none" }],
    ["polyline", { points: "4,4 4,9 9,9", fill: "none" }],
  ],
  cerrar: [
    ["line", { x1: "6", y1: "6", x2: "18", y2: "18" }],
    ["line", { x1: "18", y1: "6", x2: "6", y2: "18" }],
  ],
  anterior: [["polyline", { points: "15,5 8,12 15,19", fill: "none" }]],
  siguiente: [["polyline", { points: "9,5 16,12 9,19", fill: "none" }]],
};

export function crearReproductor({
  documento,
  raiz, // contenedor del escenario (`#recorrido`), oculto hasta abrir
  recorrido, // salida de `fichaRecorrido`, ya validada
  textos, // CONFIG.textos.recorrido
  noDisponible = "Imagen no disponible",
  ritmo,
  logica, // { pasosDeVentana, pausaDelPaso, corteVisual, textoDePaso, textoDeParte, textoPausado }
  reloj = { poner: (fn, ms) => setTimeout(fn, ms), quitar: (id) => clearTimeout(id) },
  movimientoReducido = () => false,
  anunciar = () => {},
  inertes = [], // elementos que quedan inertes mientras está abierto (mapa, panel, ficha, dock)
  alCerrar = () => {},
  reproducirAlAbrir = true,
}) {
  const crear = (tag, clase, texto) => {
    const e = documento.createElement(tag);
    if (clase) e.className = clase;
    if (texto !== undefined) e.textContent = texto;
    return e;
  };
  const svg = (nombre, clase) => {
    const s = documento.createElementNS(SVG_NS, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    s.setAttribute("focusable", "false");
    if (clase) s.setAttribute("class", clase);
    for (const [tag, attrs] of ICONOS[nombre]) {
      const e = documento.createElementNS(SVG_NS, tag);
      for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
      s.appendChild(e);
    }
    return s;
  };
  const boton = (clase, { texto, etiqueta, icono } = {}) => {
    const b = crear("button", `pc-boton ${clase}`, texto);
    b.setAttribute("type", "button");
    if (etiqueta) b.setAttribute("aria-label", etiqueta);
    if (icono) b.appendChild(svg(icono));
    return b;
  };
  const ocultar = (e, oculto) => (oculto ? e.setAttribute("hidden", "") : e.removeAttribute("hidden"));
  const reducido = () => movimientoReducido() === true;

  // --- estado ---------------------------------------------------------------------------------
  let k = 0; // ventana (parte) activa
  let i = 0; // paso de esa ventana
  let reproduciendo = false;
  let terminado = false;
  let temporizador = null;
  let esperaArrastre = null;
  let abierto = true;
  let trazoVisible = true;
  // Cargas de imagen por URL: { img, estado: "pendiente" | "ok" | "error" }. Como mucho dos
  // pendientes a la vez (la del paso y la precarga del siguiente); cerrar cancela las pendientes.
  const cargas = new Map();
  let urlActual = null;
  let urlPrecarga = null;

  const pasos = () => logica.pasosDeVentana(recorrido, k);
  const periodos = () => pasos().map((p) => p.periodo);
  const n = () => pasos().length;

  // --- marcado --------------------------------------------------------------------------------
  const cabecera = crear("div", "pc-recorrido__cabecera");
  // Título visible desde 600 px (en móvil no cabe; el escenario ya lo lleva como nombre).
  const titulo = crear("h2", "pc-recorrido__titulo", textos.nombre);
  titulo.setAttribute("aria-hidden", "true");
  const partes = crear("div", "pc-recorrido__partes");
  const parteAnterior = boton("pc-boton--icono pc-recorrido__parte-boton", { etiqueta: textos.parteAnterior, icono: "anterior" });
  const parteTexto = crear("p", "pc-recorrido__parte");
  const parteSiguiente = boton("pc-boton--icono pc-recorrido__parte-boton", { etiqueta: textos.parteSiguiente, icono: "siguiente" });
  for (const e of [parteAnterior, parteTexto, parteSiguiente]) partes.appendChild(e);
  const botonTrazo = boton("pc-recorrido__boton-trazo", { texto: textos.ocultarTrazo });
  botonTrazo.setAttribute("aria-pressed", "false");
  const botonCerrar = boton("pc-boton--icono pc-recorrido__cerrar", { etiqueta: textos.cerrar, icono: "cerrar" });
  for (const e of [titulo, partes, botonTrazo, botonCerrar]) cabecera.appendChild(e);

  const escena = crear("div", "pc-recorrido__escena");
  const lienzo = crear("div", "pc-recorrido__lienzo");
  const marco = crear("div", "pc-recorrido__marco"); // aloja la imagen en curso
  const trazo = documento.createElementNS(SVG_NS, "svg");
  trazo.setAttribute("class", "pc-recorrido__trazo");
  trazo.setAttribute("aria-hidden", "true");
  trazo.setAttribute("focusable", "false");
  const textoNoDisponible = crear("p", "pc-recorrido__no-disponible", noDisponible);
  const progreso = crear("div", "pc-progreso pc-recorrido__progreso");
  progreso.appendChild(crear("i"));
  for (const e of [marco, trazo, textoNoDisponible, progreso]) lienzo.appendChild(e);
  escena.appendChild(lienzo);

  // Franja del aviso de las imágenes de un indicio (literal aprobado): siempre visible.
  const avisoIndicio = crear("p", "ficha-aviso pc-recorrido__aviso", recorrido.aviso);
  ocultar(avisoIndicio, recorrido.aviso === "");
  // Pie: atribución del vuelo en curso y, si lo declara, su aviso de fuente.
  const pie = crear("div", "pc-recorrido__pie");
  const atribucion = crear("p", "pc-recorrido__atribucion");
  const avisoFuente = crear("p", "pc-recorrido__aviso-fuente");
  pie.appendChild(atribucion);
  pie.appendChild(avisoFuente);

  const tarjeta = crear("div", "pc-recorrido__tarjeta");
  const botonReproducir = boton("pc-boton--icono pc-recorrido__reproducir");
  const info = crear("div", "pc-recorrido__info");
  const anio = crear("p", "pc-recorrido__anio");
  const linea = crear("p", "pc-recorrido__linea");
  const cierre = crear("p", "pc-recorrido__cierre", textos.cierre[recorrido.tipoCierre] ?? "");
  for (const e of [anio, linea]) info.appendChild(e);
  // El cierre fijo del último paso va como sello sobre el fotograma: la tarjeta no cambia de alto.
  escena.appendChild(cierre);
  const control = crear("div", "pc-recorrido__control");
  const anterior = boton("pc-boton--icono pc-recorrido__paso", { etiqueta: textos.anterior, icono: "anterior" });
  const siguiente = boton("pc-boton--icono pc-recorrido__paso", { etiqueta: textos.siguiente, icono: "siguiente" });
  const pista = crear("div", "pc-recorrido__pista");
  const deslizador = documento.createElement("input");
  deslizador.className = "pc-recorrido__deslizador";
  deslizador.setAttribute("type", "range");
  deslizador.setAttribute("min", "0");
  deslizador.setAttribute("step", "1");
  deslizador.setAttribute("aria-label", textos.deslizador);
  const marcas = crear("div", "pc-recorrido__marcas");
  marcas.setAttribute("aria-hidden", "true");
  pista.appendChild(marcas);
  pista.appendChild(deslizador);
  for (const e of [anterior, pista, siguiente]) control.appendChild(e);
  for (const e of [botonReproducir, info, control]) tarjeta.appendChild(e);

  raiz.setAttribute("aria-label", textos.nombre);
  raiz.replaceChildren(cabecera, escena, avisoIndicio, pie, tarjeta);

  // --- pintar ---------------------------------------------------------------------------------
  function pintarVentana() {
    const ventana = recorrido.ventanas[k];
    trazo.replaceChildren();
    trazo.setAttribute("viewBox", `0 0 ${ventana.ancho} ${ventana.alto}`);
    for (const puntos of ventana.partes) {
      for (const clase of ["pc-recorrido__halo", "pc-recorrido__linea-trazo"]) {
        const l = documento.createElementNS(SVG_NS, "polyline");
        l.setAttribute("points", puntos);
        l.setAttribute("class", clase);
        l.setAttribute("fill", "none");
        trazo.appendChild(l);
      }
    }
    const total = recorrido.ventanas.length;
    ocultar(partes, total < 2);
    parteTexto.textContent = logica.textoDeParte(textos, k, total);
    parteAnterior.disabled = k === 0;
    parteSiguiente.disabled = k === total - 1;
    // Marcas a distancia fija: un tramo entre cada par de vuelos; el de antes del primer vuelo
    // reciente lleva el corte visual (solo si hay vuelos a los dos lados).
    const lista = periodos();
    const corte = logica.corteVisual(lista);
    marcas.replaceChildren();
    if (lista.length === 1) marcas.appendChild(crear("span", "pc-recorrido__tramo pc-recorrido__tramo--solo"));
    for (let j = 1; j < lista.length; j += 1) {
      const t = crear("span", `pc-recorrido__tramo${j === corte ? " pc-recorrido__tramo--corte" : ""}${j === lista.length - 1 ? " pc-recorrido__tramo--ultimo" : ""}`);
      t.dataset.paso = String(j);
      marcas.appendChild(t);
    }
    deslizador.setAttribute("max", String(Math.max(0, lista.length - 1)));
    deslizador.disabled = lista.length < 2;
  }

  function pintarPaso() {
    const lista = pasos();
    const paso = lista[i];
    const t = logica.textoDePaso(textos, paso, i, lista.length);
    anio.textContent = paso.periodo;
    linea.textContent = t.linea;
    deslizador.value = String(i);
    deslizador.setAttribute("aria-valuetext", t.valor);
    atribucion.textContent = paso.atribucion;
    avisoFuente.textContent = paso.aviso;
    ocultar(avisoFuente, paso.aviso === "");
    ocultar(cierre, i !== lista.length - 1);
    anterior.disabled = i === 0;
    siguiente.disabled = i === lista.length - 1;
    for (const t2 of marcas.children ?? []) {
      const j = Number(t2.dataset?.paso);
      if (Number.isInteger(j)) t2.className = t2.className.replace(/ pc-recorrido__tramo--pasado/g, "") + (j <= i ? " pc-recorrido__tramo--pasado" : "");
    }
    pintarBoton();
  }

  function pintarBoton() {
    const fin = terminado || (!reproduciendo && i === n() - 1 && n() > 1);
    const modo = reproduciendo ? "pausar" : fin ? "repetir" : "reproducir";
    botonReproducir.setAttribute("aria-label", textos[modo]);
    botonReproducir.dataset.modo = modo;
    botonReproducir.replaceChildren(svg(modo));
  }

  // --- imágenes -------------------------------------------------------------------------------
  const pendientes = () => [...cargas.values()].filter((c) => c.estado === "pendiente").length;

  function cancelar(url) {
    const c = cargas.get(url);
    if (!c || c.estado !== "pendiente") return;
    c.cancelada = true;
    if (c.temporizador !== null) reloj.quitar(c.temporizador);
    c.img.removeAttribute("src");
    cargas.delete(url);
  }

  function cargar(url, alt, alAsentarse) {
    const previa = cargas.get(url);
    if (previa) {
      if (previa.estado === "pendiente") previa.alAsentarse = alAsentarse;
      else alAsentarse(previa);
      return previa;
    }
    const img = documento.createElement("img");
    img.className = "pc-recorrido__img";
    img.setAttribute("alt", alt);
    img.setAttribute("decoding", "async");
    const c = { img, estado: "pendiente", alAsentarse, cancelada: false, reintentos: 0, temporizador: null };
    const asentar = (estado) => {
      if (c.cancelada || c.estado !== "pendiente") return;
      c.estado = estado;
      c.alAsentarse?.(c);
    };
    img.addEventListener("load", () => asentar("ok"));
    // Historia #971: un fallo se reintenta de forma acotada y con espera creciente antes de darlo
    // por «no disponible».
    img.addEventListener("error", () => {
      if (c.cancelada || c.estado !== "pendiente") return;
      if (c.reintentos < ESPERAS_REINTENTO_IMAGEN.length) {
        const espera = ESPERAS_REINTENTO_IMAGEN[c.reintentos++];
        c.temporizador = reloj.poner(() => {
          if (!c.cancelada && c.estado === "pendiente") img.setAttribute("src", url);
        }, espera);
        return;
      }
      asentar("error");
    });
    cargas.set(url, c);
    if (URL_SEGURA.test(url)) img.setAttribute("src", url);
    else asentar("error");
    return c;
  }

  function pintarImagen(c) {
    lienzo.dataset.estado = c.estado;
    ocultar(progreso, c.estado !== "pendiente");
    ocultar(textoNoDisponible, c.estado !== "error");
    ocultar(trazo, !trazoVisible || c.estado === "error");
    if (c.estado === "ok") {
      c.img.className = `pc-recorrido__img${reducido() ? "" : " pc-recorrido__img--entra"}`;
      marco.replaceChildren(c.img);
    } else if (c.estado === "error") {
      marco.replaceChildren();
    }
  }

  function pedirActual() {
    if (!abierto) return;
    const paso = pasos()[i];
    const url = paso.url;
    urlActual = url;
    // Lo que no es el paso ni la precarga ya no interesa: se cancela.
    for (const [u, c] of [...cargas]) if (c.estado === "pendiente" && u !== url && u !== urlPrecarga) cancelar(u);
    if (pendientes() >= 2 && urlPrecarga !== null && urlPrecarga !== url) cancelar(urlPrecarga);
    const c = cargar(url, paso.alt, (lista) => alAsentarse(url, lista));
    if (c.estado === "pendiente") {
      lienzo.dataset.estado = "pendiente";
      ocultar(progreso, false);
    }
  }

  function precargar() {
    const lista = pasos();
    const paso = lista[i + 1];
    if (!paso || cargas.has(paso.url)) return;
    if (urlPrecarga !== null && urlPrecarga !== urlActual) cancelar(urlPrecarga);
    if (pendientes() >= 2) return;
    urlPrecarga = paso.url;
    cargar(paso.url, paso.alt, () => {});
  }

  function alAsentarse(url, c) {
    if (!abierto || url !== urlActual) return;
    if (urlPrecarga === url) urlPrecarga = null;
    pintarImagen(c);
    precargar();
    if (reproduciendo) {
      reloj.quitar(temporizador);
      temporizador = reloj.poner(avanzar, logica.pausaDelPaso(periodos(), i, ritmo));
    }
  }

  // --- reproducción ---------------------------------------------------------------------------
  function irA(j, { arrastre = false } = {}) {
    const total = n();
    const destino = Math.max(0, Math.min(total - 1, j));
    reloj.quitar(temporizador);
    temporizador = null;
    reloj.quitar(esperaArrastre);
    esperaArrastre = null;
    i = destino;
    terminado = false;
    pintarPaso();
    if (arrastre) {
      // El año cambia al instante; la imagen se pide cuando el dedo se detiene.
      esperaArrastre = reloj.poner(() => {
        esperaArrastre = null;
        pedirActual();
      }, ritmo.esperaArrastreMs ?? 150);
    } else {
      pedirActual();
    }
  }

  function avanzar() {
    temporizador = null;
    if (!abierto) return;
    if (i < n() - 1) {
      irA(i + 1);
      return;
    }
    reproduciendo = false;
    terminado = true;
    pintarBoton();
    anunciar(textos.fin);
  }

  function reproducir() {
    if (reproduciendo || !abierto) return;
    reproduciendo = true;
    if (terminado || i === n() - 1) {
      irA(0);
      return;
    }
    pintarBoton();
    const c = cargas.get(pasos()[i].url);
    if (c && c.estado !== "pendiente") {
      temporizador = reloj.poner(avanzar, logica.pausaDelPaso(periodos(), i, ritmo));
    } else if (!c) {
      pedirActual();
    }
  }

  function pausar({ avisar = true } = {}) {
    if (!reproduciendo) return;
    reproduciendo = false;
    reloj.quitar(temporizador);
    temporizador = null;
    pintarBoton();
    if (avisar) anunciar(logica.textoPausado(textos, pasos()[i].periodo));
  }

  // Lo que hace la persona (deslizador, botones, flechas) toma el control: pausa y salta.
  function aMano(j, opciones) {
    pausar();
    irA(j, opciones);
  }

  function cambiarParte(d) {
    const total = recorrido.ventanas.length;
    const destino = k + d;
    if (destino < 0 || destino >= total) return;
    const vuelo = pasos()[i]?.vuelo;
    pausar();
    k = destino;
    pintarVentana();
    // Conserva el año si existe en la parte nueva; si no, el primero.
    const j = pasos().findIndex((p) => p.vuelo === vuelo);
    irA(j < 0 ? 0 : j);
  }

  function alternarTrazo() {
    trazoVisible = !trazoVisible;
    botonTrazo.setAttribute("aria-pressed", String(!trazoVisible));
    ocultar(trazo, !trazoVisible || lienzo.dataset.estado === "error");
  }

  function cerrar() {
    if (!abierto) return;
    abierto = false;
    reproduciendo = false;
    reloj.quitar(temporizador);
    reloj.quitar(esperaArrastre);
    temporizador = null;
    esperaArrastre = null;
    for (const url of [...cargas.keys()]) cancelar(url);
    cargas.clear();
    raiz.setAttribute("hidden", "");
    raiz.replaceChildren();
    documento.body?.removeAttribute?.("data-recorrido");
    for (const e of inertes) e?.removeAttribute?.("inert");
    anunciar(textos.cerrado);
    alCerrar();
  }

  // Teclado con el foco dentro del escenario (CA10). Devuelve true si la tecla se ha usado.
  // En el deslizador, las flechas, Inicio y Fin son las del control nativo (evento `input`).
  function tecla(evento) {
    if (!abierto) return false;
    const destino = evento.target;
    const enDeslizador = destino === deslizador;
    const enBoton = destino?.tagName === "BUTTON" || destino?.tagName === "button";
    if (evento.key === " " || evento.key === "Spacebar") {
      if (enBoton) return false; // el botón se pulsa solo
      evento.preventDefault?.();
      if (reproduciendo) pausar();
      else reproducir();
      return true;
    }
    if (enDeslizador) return false;
    const mapa = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: n() - 1 };
    if (!(evento.key in mapa)) return false;
    evento.preventDefault?.();
    aMano(mapa[evento.key]);
    return true;
  }

  // --- eventos --------------------------------------------------------------------------------
  botonReproducir.addEventListener("click", () => (reproduciendo ? pausar() : reproducir()));
  anterior.addEventListener("click", () => aMano(i - 1));
  siguiente.addEventListener("click", () => aMano(i + 1));
  parteAnterior.addEventListener("click", () => cambiarParte(-1));
  parteSiguiente.addEventListener("click", () => cambiarParte(1));
  botonTrazo.addEventListener("click", alternarTrazo);
  botonCerrar.addEventListener("click", cerrar);
  deslizador.addEventListener("input", () => aMano(Number(deslizador.value), { arrastre: true }));
  deslizador.addEventListener("change", () => {
    if (esperaArrastre !== null) aMano(Number(deslizador.value));
  });
  raiz.addEventListener("keydown", tecla);

  // --- abrir ----------------------------------------------------------------------------------
  for (const e of inertes) e?.setAttribute?.("inert", "");
  documento.body?.setAttribute?.("data-recorrido", "abierto");
  raiz.removeAttribute("hidden");
  pintarVentana();
  // Con movimiento reducido no hay reproducción automática: pausado en el primer vuelo (CA9).
  if (reproducirAlAbrir && !reducido()) {
    reproduciendo = true;
  }
  irA(0);
  anunciar(textos.abierto);
  botonReproducir.focus?.({ preventScroll: true });

  return {
    cerrar,
    reproducir,
    pausar: () => pausar(),
    irA: (j) => aMano(j),
    cambiarParte,
    alternarTrazo,
    tecla,
    estaAbierto: () => abierto,
    estado: () => ({ k, i, n: n(), reproduciendo, terminado, trazoVisible, pendientes: pendientes() }),
  };
}
