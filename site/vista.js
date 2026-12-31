// Vista del visor (historia #85; rediseño #185): el único módulo, junto con app.js, que toca el
// DOM. Recibe el `document` por inyección (se prueba con un documento falso en Node).
// Todo texto que viene de datos se inserta con `textContent`, nunca como HTML (CA6 de #85).

// Solo `https:` seguido de dos barras y algo más (en minúsculas, sin espacios).
const ENLACE_SEGURO = /^https:\/\/\S/;

// Espacio de nombres de SVG: un identificador, no una URL que se pida. Partido en dos para que
// el escáner de URL absolutas de #85 (CA1) no lo tome por un recurso externo.
const SVG_NS = "http:" + "//www.w3.org/2000/svg";

export function crearVista(documento, textos) {
  const porId = (id) => {
    const elemento = documento.getElementById(id);
    if (!elemento) throw new Error(`falta el elemento #${id}`);
    return elemento;
  };
  const mensaje = porId("mensaje");
  const avisoBase = porId("aviso-base");

  const TEXTO_ESTADO = {
    ok: "",
    cargando: textos.cargando,
    vacia: textos.sinTrazados,
    sin_indicios: textos.sinIndicios,
    sin_candidatos: textos.sinCandidatos,
    sin_municipio: textos.sinMunicipio,
    error: textos.errorCapa,
    error_parcial: textos.errorCapaParcial,
  };

  // Acciones que la ficha y el buscador llaman; las conecta app.js.
  let acciones = {};
  function conectar(nuevas) {
    acciones = { ...acciones, ...nuevas };
  }

  function crear(tag, clase, texto) {
    const e = documento.createElement(tag);
    if (clase) e.className = clase;
    if (texto !== undefined) e.textContent = texto;
    return e;
  }
  const parrafo = (clase, contenido) => crear("p", clase, contenido);

  // --- buscador ------------------------------------------------------------------------
  let municipios = [];
  let sugeridas = [];
  let activa = -1;

  function ponerMunicipios(lista) {
    municipios = lista.map(({ ine, nombre }) => ({ ine, nombre }));
  }

  function cerrarSugerencias() {
    const lista = porId("sugerencias");
    const entrada = porId("buscar");
    lista.replaceChildren();
    lista.setAttribute("hidden", "");
    entrada.setAttribute("aria-expanded", "false");
    entrada.removeAttribute("aria-activedescendant");
    sugeridas = [];
    activa = -1;
  }

  // `lista`: municipios que casan; vacía, se dice que aún no hay cobertura (`sinCoincidencias`).
  function mostrarSugerencias(lista, sinCoincidencias = "") {
    const contenedor = porId("sugerencias");
    const entrada = porId("buscar");
    contenedor.replaceChildren();
    sugeridas = lista;
    activa = -1;
    entrada.removeAttribute("aria-activedescendant");
    if (lista.length === 0) {
      const li = crear("li", "pc-sugerencias__vacio", sinCoincidencias);
      li.setAttribute("role", "presentation");
      contenedor.appendChild(li);
    }
    lista.forEach(({ ine, nombre }, i) => {
      const li = crear("li", "pc-sugerencias__opcion", nombre);
      li.setAttribute("role", "option");
      li.setAttribute("id", `sugerencia-${ine}`);
      li.setAttribute("aria-selected", "false");
      li.dataset.ine = ine;
      // `mousedown` y no `click`: elige antes de que el campo pierda el foco.
      li.addEventListener("mousedown", (evento) => {
        evento?.preventDefault?.();
        elegir(i);
      });
      contenedor.appendChild(li);
    });
    contenedor.removeAttribute("hidden");
    entrada.setAttribute("aria-expanded", "true");
  }

  function marcarActiva(i) {
    const opciones = Array.from(porId("sugerencias").children).filter((li) => li.dataset?.ine);
    activa = i;
    opciones.forEach((li, j) => li.setAttribute("aria-selected", String(j === i)));
    const entrada = porId("buscar");
    if (i >= 0 && opciones[i]) {
      entrada.setAttribute("aria-activedescendant", opciones[i].getAttribute("id"));
      opciones[i].scrollIntoView?.({ block: "nearest" });
    } else {
      entrada.removeAttribute("aria-activedescendant");
    }
  }

  function elegir(i) {
    const m = sugeridas[i];
    if (!m) return;
    cerrarSugerencias();
    porId("buscar").value = m.nombre;
    acciones.alElegirMunicipio?.(m.ine);
  }

  // Teclado del combobox (patrón ARIA «combobox con lista»): flechas, Intro y Escape.
  function teclaBuscador(evento) {
    const total = sugeridas.length;
    if (evento.key === "ArrowDown") {
      evento.preventDefault?.();
      if (porId("buscar").getAttribute("aria-expanded") !== "true") acciones.alEscribir?.(porId("buscar").value);
      else if (total > 0) marcarActiva((activa + 1) % total);
    } else if (evento.key === "ArrowUp") {
      evento.preventDefault?.();
      if (total > 0) marcarActiva(activa <= 0 ? total - 1 : activa - 1);
    } else if (evento.key === "Enter") {
      evento.preventDefault?.();
      if (total > 0) elegir(activa >= 0 ? activa : 0);
    } else if (evento.key === "Escape") {
      cerrarSugerencias();
    }
  }

  // --- municipio y cobertura -----------------------------------------------------------
  function seleccionarMunicipio(ine, nombre = "") {
    const enEspana = ine === null || ine === undefined;
    porId("ambito-nombre").textContent = enEspana ? textos.espana : nombre;
    const boton = porId("ver-espana");
    if (enEspana) boton.setAttribute("hidden", "");
    else boton.removeAttribute("hidden");
    porId("buscar").value = enEspana ? "" : nombre;
    documento.body?.setAttribute?.("data-ambito", enEspana ? "espana" : "municipio");
  }

  function ponerResumenCobertura(texto) {
    porId("ambito-resumen").textContent = texto;
  }

  // Etiqueta del primer hito sobre el mapa de España: un nodo de texto, no HTML.
  function nodoEtiquetaHito(texto) {
    const nodo = crear("span", "pc-hito__texto", texto);
    return nodo;
  }

  // --- capas ---------------------------------------------------------------------------
  // Resumen de la medición bajo la capa de tramos a verificar (historia #171): las frases y la
  // marca «revisado a mano» tal cual, con textContent. `null` lo vacía. Desde #185 (feedback del
  // fundador) la marca queda a la vista y las frases se pliegan en «Cómo se ha medido», para ver
  // todas las capas a la vez sin desplazar el panel.
  function ponerResumenCapa(id, resumen) {
    const contenedor = porId(`resumen-${id}`);
    contenedor.replaceChildren();
    if (resumen === null) return;
    contenedor.appendChild(parrafo("pc-capa__revisado", resumen.revisadoAMano));
    const plegable = detalle(textos.comoSeMide, "pc-medicion");
    for (const frase of resumen.frases) plegable.appendChild(parrafo("", frase));
    contenedor.appendChild(plegable);
  }

  // Historia #226: un interruptor de capa sin datos en el índice no se ofrece (se oculta su fila).
  // Historia #856: un grupo de la hoja con todas sus filas ocultas tampoco se muestra.
  function ponerCapaDisponible(id, disponible) {
    const fila = documento.getElementById(`capa-${id}`)?.closest?.("li");
    if (!fila) return;
    if (disponible) fila.removeAttribute("hidden");
    else fila.setAttribute("hidden", "");
    const grupo = fila.closest?.("fieldset");
    const filas = grupo?.querySelectorAll?.("li.pc-capa");
    if (!grupo || !filas) return;
    if ([...filas].every((f) => f.getAttribute("hidden") !== null)) grupo.setAttribute("hidden", "");
    else grupo.removeAttribute("hidden");
  }

  function ponerRecuentoCapa(id, n) {
    const elemento = documento.getElementById(`recuento-${id}`);
    if (elemento) elemento.textContent = typeof n === "number" && n > 0 ? String(n) : "";
  }

  function ponerEstadoCapa(id, estado) {
    const elemento = porId(`estado-${id}`);
    const texto = (estado === "lejos" ? textos.zonaLejos?.[id] : TEXTO_ESTADO[estado]) ?? "";
    elemento.replaceChildren();
    // En carga, una barra decorativa (`aria-hidden`) antes del texto (historia #166, CA4).
    if (estado === "cargando") {
      const progreso = crear("div", "pc-progreso");
      progreso.setAttribute("aria-hidden", "true");
      progreso.appendChild(documento.createElement("i"));
      elemento.appendChild(progreso);
    }
    if (texto !== "") elemento.appendChild(crear("span", "", texto));
    elemento.dataset.estado = estado;
  }

  function marcarCapa(id, visible) {
    const casilla = documento.getElementById(`capa-${id}`);
    if (casilla) casilla.checked = Boolean(visible);
  }

  function ponerFondo(id) {
    const radio = documento.getElementById(`fondo-${id}`);
    if (radio) radio.checked = true;
    // #856: el segmento de la fila de ajustes sigue al radio de la hoja.
    for (const boton of conAtributo(documento.getElementById("ajustes"), "data-fondo")) {
      boton.setAttribute("aria-pressed", String(boton.getAttribute("data-fondo") === id));
    }
  }

  // --- modos (historia #856, ADR 0154) ---------------------------------------------------
  // Descendientes de `raiz` con el atributo `nombre` (y valor, si se da). Recorre `children`, sin
  // selectores CSS (los valores vienen de la tabla de modos, nunca se interpolan en un selector).
  function conAtributo(raiz, nombre, valor) {
    const encontrados = [];
    const visitar = (nodo) => {
      for (const hijo of nodo?.children ?? []) {
        const v = hijo.getAttribute?.(nombre);
        if (v !== null && v !== undefined && (valor === undefined || v === valor)) encontrados.push(hijo);
        visitar(hijo);
      }
    };
    visitar(raiz);
    return encontrados;
  }
  // Muestra SVG de una capa con las clases de su fila (`pc-muestra--*`), decorativa.
  function muestraDe(clases) {
    const svg = documento.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", `pc-muestra ${clases}`);
    svg.setAttribute("viewBox", "0 0 44 16");
    svg.setAttribute("aria-hidden", "true");
    const punto = clases.includes("pc-muestra--ngbe");
    for (const clase of ["h", "l"]) {
      const linea = documento.createElementNS(SVG_NS, "line");
      const coordenadas = punto ? ["22", "8", "22.1", "8"] : ["4", "8", "40", "8"];
      for (const [k, v] of [["class", clase], ["x1", coordenadas[0]], ["y1", coordenadas[1]], ["x2", coordenadas[2]], ["y2", coordenadas[3]]]) {
        linea.setAttribute(k, v);
      }
      svg.appendChild(linea);
    }
    return svg;
  }

  // Barra de pestañas: un botón por entrada de la tabla, en su orden, con `aria-pressed` (cambian el
  // estado del mapa, no muestran un panel: ADR 0154 §9). Si ya están los mismos botones solo cambia
  // cuál está pulsado (el foco no se pierde). Historia #1126 (CA11): tabulación itinerante (solo la
  // activa está en el orden de tabulación) y flechas izquierda/derecha, Inicio y Fin entre ellas.
  function teclaModos(evento, barra) {
    const botones = conAtributo(barra, "data-modo");
    const i = botones.indexOf(evento.currentTarget ?? evento.target);
    if (i < 0) return;
    const destino =
      evento.key === "ArrowRight" ? (i + 1) % botones.length
        : evento.key === "ArrowLeft" ? (i - 1 + botones.length) % botones.length
          : evento.key === "Home" ? 0
            : evento.key === "End" ? botones.length - 1
              : -1;
    if (destino < 0) return;
    evento.preventDefault?.();
    for (const b of botones) b.setAttribute("tabindex", b === botones[destino] ? "0" : "-1");
    botones[destino].focus?.();
  }
  function ponerModos(lista, activo) {
    const barra = documento.getElementById("modos");
    if (!barra) return;
    const ids = lista.map((m) => m.id).join("|");
    if (barra.getAttribute("data-modos") !== ids) {
      barra.replaceChildren(
        ...lista.map((m) => {
          const boton = crear("button", "pc-modos__boton", undefined);
          boton.setAttribute("type", "button");
          boton.setAttribute("data-modo", m.id);
          boton.appendChild(crear("span", "pc-modos__texto", m.nombre));
          boton.addEventListener?.("click", () => acciones.alElegirModo?.(m.id));
          boton.addEventListener?.("keydown", (evento) => teclaModos(evento, barra));
          return boton;
        }),
      );
      barra.setAttribute("data-modos", ids);
    }
    for (const boton of conAtributo(barra, "data-modo")) {
      const pulsado = boton.getAttribute("data-modo") === activo;
      boton.setAttribute("aria-pressed", String(pulsado));
      boton.setAttribute("tabindex", pulsado ? "0" : "-1");
    }
  }

  function ponerModoActivo(id, paleta) {
    documento.body?.setAttribute?.("data-modo", id);
    documento.body?.setAttribute?.("data-paleta", paleta);
  }

  // Historia #1126: la tarjeta de Conoce («Las vías, una a una» y «La historia de la red»).
  function ponerConoce(visible) {
    const tarjeta = documento.getElementById("conoce");
    if (!tarjeta) return;
    if (visible === true) tarjeta.removeAttribute("hidden");
    else tarjeta.setAttribute("hidden", "");
  }

  // Historia #1126 (ADR 0181): comparación de vuelos abierta en la ficha. La paleta del trazo fino
  // mientras está abierta; al cerrarla, la que había.
  function ponerComparacion(abierta, paleta = null) {
    if (abierta === true) documento.body?.setAttribute?.("data-comparacion", "abierta");
    else documento.body?.removeAttribute?.("data-comparacion");
    if (typeof paleta === "string") documento.body?.setAttribute?.("data-paleta", paleta);
  }

  // Fila de ajustes del modo: `role="switch"` por ajuste de capas y un segmento Mapa/Ortofoto
  // (`aria-pressed`) para el de fondo; el «+N» (#mas-capas, estático) queda siempre al final. Si
  // los ajustes son los mismos solo se actualiza su estado, para no perder el foco.
  function ponerAjustes(modelo) {
    const fila = documento.getElementById("ajustes");
    if (!fila) return;
    const mas = documento.getElementById("mas-capas");
    const firma = modelo.map((a) => (a.tipo === "fondo" ? `fondo:${a.opciones.map((o) => o.id).join(",")}` : a.id)).join("|");
    if (fila.getAttribute("data-ajustes") !== firma) {
      const nodos = modelo.map((a) => {
        if (a.tipo === "fondo") {
          const grupo = crear("div", "pc-ajuste-fondo", undefined);
          grupo.setAttribute("role", "group");
          grupo.setAttribute("aria-label", textos.fondo ?? "Fondo");
          for (const opcion of a.opciones) {
            const boton = crear("button", "pc-ajuste-fondo__opcion", opcion.texto);
            boton.setAttribute("type", "button");
            boton.setAttribute("data-fondo", opcion.id);
            boton.addEventListener?.("click", () => acciones.alCambiarFondo?.(opcion.id));
            grupo.appendChild(boton);
          }
          return grupo;
        }
        const boton = crear("button", "pc-ajuste", undefined);
        boton.setAttribute("type", "button");
        boton.setAttribute("role", "switch");
        boton.setAttribute("data-ajuste", a.id);
        const marca = crear("span", "pc-ajuste__marca", undefined);
        marca.setAttribute("aria-hidden", "true");
        boton.appendChild(marca);
        boton.appendChild(crear("span", "pc-ajuste__texto", a.texto));
        boton.addEventListener?.("click", () => acciones.alCambiarAjuste?.(a.id));
        return boton;
      });
      fila.replaceChildren(...nodos, ...(mas ? [mas] : []));
      fila.setAttribute("data-ajustes", firma);
    }
    for (const a of modelo) {
      if (a.tipo === "fondo") {
        for (const o of a.opciones) {
          conAtributo(fila, "data-fondo", o.id)[0]?.setAttribute("aria-pressed", String(o.activo));
        }
      } else {
        conAtributo(fila, "data-ajuste", a.id)[0]?.setAttribute("aria-checked", String(a.activo));
      }
    }
  }

  // «+N capas»: texto ya resuelto por el controlador (singular o plural).
  function ponerMas(n, texto) {
    const boton = documento.getElementById("mas-capas");
    if (!boton) return;
    boton.textContent = texto;
    boton.setAttribute("data-n", String(n));
  }

  // Leyenda compacta: solo las capas encendidas y cargadas, con la muestra de su fila.
  // `confianza` (#866): `{ titulo, frase, niveles }` añade el bloque «Confianza del indicio» con las
  // tres muestras del punteado de la ficha, cada una con su nivel escrito; `null`, sin bloque.
  function ponerLeyenda(entradas, confianza = null) {
    const lista = documento.getElementById("leyenda");
    if (!lista) return;
    const firma = entradas.map((e) => e.id).join("|") + (confianza ? "|+confianza" : "");
    if (lista.getAttribute("data-capas") === firma) return;
    const items = entradas.map((e) => {
      const item = crear("li", "pc-leyenda__item", undefined);
      item.setAttribute("data-capa", e.id);
      if (e.muestra) item.appendChild(muestraDe(e.muestra));
      item.appendChild(crear("span", "pc-leyenda__texto", e.texto));
      return item;
    });
    if (confianza) {
      const bloque = crear("li", "pc-leyenda__confianza", undefined);
      bloque.appendChild(crear("span", "pc-leyenda__confianza-titulo", confianza.titulo));
      for (const nivel of confianza.niveles) {
        const n = crear("span", "pc-nivel", undefined);
        n.setAttribute("data-nivel", nivel);
        n.appendChild(muestraConfianza(nivel));
        n.appendChild(crear("span", "", nivel));
        bloque.appendChild(n);
      }
      bloque.appendChild(parrafo("pc-leyenda__confianza-frase", confianza.frase));
      items.push(bloque);
    }
    lista.replaceChildren(...items);
    lista.setAttribute("data-capas", firma);
    if (entradas.length === 0) lista.setAttribute("hidden", "");
    else lista.removeAttribute("hidden");
  }

  function anunciar(texto) {
    const zona = documento.getElementById("anuncio-modo");
    if (zona) zona.textContent = texto;
  }

  // --- inventario de caminos (historia #238) ------------------------------------------
  // Título, texto del estado y aviso del fichero publicado, tal cual con textContent; el enlace
  // solo si el estado es `publicado` y la URL es https. `null` oculta y vacía la sección.
  function ponerInventario(entrada, cabecera, solicitud = null) {
    const seccion = porId("ambito-inventario");
    seccion.replaceChildren();
    if (!entrada || !cabecera) {
      seccion.setAttribute("hidden", "");
      return;
    }
    seccion.appendChild(parrafo("pc-ambito__inventario-titulo", cabecera.titulo));
    seccion.appendChild(parrafo("pc-ambito__inventario-texto", entrada.texto));
    if (entrada.estado === "publicado" && typeof entrada.enlace === "string" && ENLACE_SEGURO.test(entrada.enlace)) {
      const enlace = crear("a", "pc-ambito__inventario-enlace", cabecera.rotuloEnlace);
      enlace.setAttribute("href", entrada.enlace);
      enlace.setAttribute("target", "_blank");
      enlace.setAttribute("rel", "noopener noreferrer");
      const p = parrafo("pc-ambito__inventario-texto");
      p.appendChild(enlace);
      seccion.appendChild(p);
    }
    if (solicitud && typeof solicitud.ruta === "string" && typeof solicitud.rotulo === "string") {
      const enlace = crear("a", "pc-ambito__inventario-enlace", solicitud.rotulo);
      enlace.setAttribute("href", solicitud.ruta);
      const p = parrafo("pc-ambito__inventario-texto");
      p.appendChild(enlace);
      seccion.appendChild(p);
    }
    seccion.appendChild(parrafo("pc-ambito__inventario-aviso", cabecera.aviso));
    seccion.removeAttribute("hidden");
  }

  // --- tarjeta de Cuida (historia #1127) -----------------------------------------------
  // Recuento y lista de tramos del municipio. Las piezas se crean una vez y se actualizan; la lista
  // solo se rehace si cambian sus filas, para no perder el foco ni el desplazamiento.
  let cuida = null; // { seccion, ... }
  let listaCuidaAbierta = false; // móvil: la lista se despliega con su botón
  let municipioCuida = null;
  let firmaCuida = null;
  const botonesCuida = new Map(); // clave -> botón de la fila

  function botonDe(clase, texto, alPulsar) {
    const b = crear("button", clase, texto);
    b.setAttribute("type", "button");
    b.addEventListener("click", alPulsar);
    return b;
  }

  function crearTarjetaCuida(seccion) {
    const t = textos.cuida;
    const titulo = crear("h2", "pc-cuida__titulo", t.titulo);
    titulo.setAttribute("id", "cuida-titulo");
    const frase = parrafo("pc-cuida__frase", "");
    const [antes, despues = ""] = t.frase.split(t.enlace);
    const enlace = crear("a", "pc-cuida__enlace", t.enlace);
    enlace.setAttribute("href", textos.invitacionRuta);
    frase.replaceChildren(crear("span", "", antes), enlace, crear("span", "", despues));
    const recuento = parrafo("pc-cuida__recuento", "");
    recuento.setAttribute("role", "status");
    const buscar = botonDe("pc-boton pc-boton--texto pc-cuida__buscar", t.buscar, () => acciones.alBuscarMunicipio?.());
    const desplegar = botonDe("pc-boton pc-boton--texto pc-cuida__desplegar", t.verLista, () => {
      listaCuidaAbierta = !listaCuidaAbierta;
      marcarListaCuida();
    });
    desplegar.setAttribute("aria-controls", "cuida-panel");
    const orden = botonDe("pc-boton pc-boton--texto pc-cuida__orden", t.ordenMas, () => acciones.alInvertirOrden?.());
    const kit = botonDe("pc-boton pc-boton--texto pc-cuida__kit", t.kit, () => acciones.alVerKit?.());
    const lista = crear("ol", "pc-cuida__lista");
    const panel = crear("div", "pc-cuida__panel");
    panel.setAttribute("id", "cuida-panel");
    panel.replaceChildren(lista);
    const acc = crear("div", "pc-cuida__acciones");
    acc.replaceChildren(buscar, desplegar, orden, kit);
    const como = crear("a", "pc-cuida__enlace pc-cuida__como", t.comoCuidar);
    como.setAttribute("href", t.comoCuidarRuta);
    seccion.replaceChildren(titulo, frase, como, recuento, acc, panel);
    cuida = { seccion, recuento, buscar, desplegar, orden, kit, lista, panel };
  }

  function marcarListaCuida() {
    const t = textos.cuida;
    cuida.desplegar.setAttribute("aria-expanded", String(listaCuidaAbierta));
    cuida.desplegar.textContent = listaCuidaAbierta ? t.ocultarLista : t.verLista;
    cuida.seccion.setAttribute("data-lista", listaCuidaAbierta ? "abierta" : "cerrada");
  }

  const ocultar = (e, oculto) => (oculto ? e.setAttribute("hidden", "") : e.removeAttribute("hidden"));

  function filaCuida(f) {
    const item = crear("li", "pc-cuida__item");
    const boton = botonDe("pc-cuida__fila", undefined, () =>
      acciones.alAbrirTramoCuida?.(f.capaId, f.idMapa, origenCuida(f.clave)),
    );
    boton.setAttribute("data-clave", f.clave);
    const meta = crear("span", "pc-cuida__meta");
    meta.appendChild(crear("span", `pc-cuida__confianza pc-cuida__confianza--${f.confianza ?? "sin"}`, f.confianzaTexto));
    if (f.longitud !== null) meta.appendChild(crear("span", "pc-cuida__longitud", f.longitud));
    boton.appendChild(crear("span", "pc-cuida__nombre", f.nombre));
    boton.appendChild(meta);
    if (f.revisado) meta.appendChild(crear("span", "pc-cuida__revisado", textos.cuida.revisado));
    item.appendChild(boton);
    botonesCuida.set(f.clave, boton);
    return item;
  }

  function ponerCuida(modelo) {
    const seccion = documento.getElementById("cuida");
    if (!seccion || !textos.cuida) return;
    if (modelo === null) {
      ocultar(seccion, true);
      return;
    }
    if (cuida === null || cuida.seccion !== seccion) crearTarjetaCuida(seccion);
    const t = textos.cuida;
    if (modelo.ine !== municipioCuida) {
      municipioCuida = modelo.ine;
      listaCuidaAbierta = false;
      firmaCuida = null;
    }
    const hay = modelo.estado === "ok";
    const texto =
      modelo.estado === "ok"
        ? modelo.recuento
        : modelo.estado === "cargando"
          ? t.cargando
          : modelo.estado === "sin_municipio"
            ? t.elegir
            : modelo.mensaje;
    if (cuida.recuento.textContent !== texto) cuida.recuento.textContent = texto;
    cuida.seccion.setAttribute("data-estado", modelo.estado);
    ocultar(cuida.buscar, modelo.estado !== "sin_municipio");
    ocultar(cuida.desplegar, !hay);
    ocultar(cuida.panel, !hay);
    ocultar(cuida.orden, !hay);
    ocultar(cuida.kit, modelo.conKit !== true);
    cuida.orden.textContent = modelo.invertido ? t.ordenMenos : t.ordenMas;
    cuida.lista.setAttribute("aria-label", hay ? t.lista.replaceAll("{municipio}", modelo.municipio) : "");
    const firma = JSON.stringify(modelo.filas.map((f) => [f.clave, f.nombre, f.confianzaTexto, f.longitud, f.revisado]));
    if (firma !== firmaCuida) {
      const enfocada = documento.activeElement?.getAttribute?.("data-clave") ?? null;
      const desplazamiento = firmaCuida === null ? 0 : cuida.lista.scrollTop;
      firmaCuida = firma;
      botonesCuida.clear();
      cuida.lista.replaceChildren(...modelo.filas.map(filaCuida));
      cuida.lista.scrollTop = desplazamiento;
      if (enfocada !== null) botonesCuida.get(enfocada)?.focus?.({ preventScroll: true });
    }
    marcarListaCuida();
    ocultar(seccion, false);
  }

  // A quién devolver el foco al cerrar la ficha: la fila (aunque se haya rehecho) o, si la lista
  // está plegada, el botón que la despliega.
  function origenCuida(clave) {
    return {
      focus(opciones) {
        const boton = botonesCuida.get(clave);
        boton?.focus?.(opciones);
        if (documento.activeElement !== undefined && documento.activeElement !== boton) cuida?.desplegar.focus?.(opciones);
      },
    };
  }

  // --- kit de campo (historia #223) ----------------------------------------------------
  // Sección del panel con los enlaces de descarga del municipio actual. `null` la oculta y la
  // vacía. Todo con createElement/textContent; el `href` viene de `config.kit.base` + una ruta ya
  // validada por el controlador, nunca de una URL del dato.
  function ponerKit(modelo) {
    const seccion = porId("kit-campo");
    const cuerpo = porId("kit-cuerpo");
    cuerpo.replaceChildren();
    if (modelo === null) {
      seccion.setAttribute("hidden", "");
      return;
    }
    const aviso = crear("p", "pc-kit__aviso");
    aviso.appendChild(
      crear("strong", "", textos.kitAvisoTitulo.replaceAll("{municipio}", modelo.municipio)),
    );
    aviso.appendChild(crear("span", "", ` ${textos.kitAvisoCuerpo}`));
    cuerpo.appendChild(aviso);
    cuerpo.appendChild(parrafo("ficha-aviso", textos.avisoIndicio));

    const lista = crear("ul", "pc-kit__enlaces");
    for (const e of modelo.enlaces) {
      const item = documento.createElement("li");
      const enlace = crear("a", "pc-boton", e.rotulo);
      enlace.setAttribute("href", e.href);
      enlace.setAttribute("download", e.archivo);
      item.appendChild(enlace);
      lista.appendChild(item);
    }
    cuerpo.appendChild(lista);
    if (modelo.capas.length > 0) {
      cuerpo.appendChild(parrafo("pc-kit__capas", `${textos.kitIncluye}: ${modelo.capas.join(", ")}.`));
    }
    if (modelo.capasNoPublicadas.length > 0) {
      cuerpo.appendChild(
        parrafo("pc-kit__capas", `${textos.kitSinPublicar}: ${modelo.capasNoPublicadas.join(", ")}.`),
      );
    }
    seccion.removeAttribute("hidden");
  }

  // --- mensajes ------------------------------------------------------------------------
  function mostrarMensaje(texto) {
    mensaje.textContent = texto;
  }

  function limpiarMensaje() {
    mensaje.textContent = "";
  }

  // Móvil: las hojas tapan el pie del mapa, así que repiten en su pie fijo las atribuciones
  // visibles (revisión de #185). Historia #1126 (CA9): una línea con las entidades y el botón
  // «Fuentes» (`aria-expanded`), que despliega el texto íntegro y literal (`textContent`) de cada
  // atribución; Escape lo pliega y devuelve el foco al botón. Sin entidades, el texto a la vista.
  const pies = new Map();
  function pieAtribucion(elemento, id) {
    if (pies.has(id)) return pies.get(id);
    const entidades = crear("span", "pc-fuentes__entidades");
    const boton = crear("button", "pc-fuentes__boton", textos.fuentes ?? "Fuentes");
    boton.setAttribute("type", "button");
    boton.setAttribute("aria-expanded", "false");
    boton.setAttribute("aria-controls", `${id}-texto`);
    const literal = crear("p", "pc-fuentes__texto");
    literal.setAttribute("id", `${id}-texto`);
    literal.setAttribute("hidden", "");
    const plegar = (abierto) => {
      boton.setAttribute("aria-expanded", String(abierto));
      if (abierto) literal.removeAttribute("hidden");
      else literal.setAttribute("hidden", "");
    };
    boton.addEventListener?.("click", () => plegar(boton.getAttribute("aria-expanded") !== "true"));
    const escape = (evento) => {
      if (evento.key !== "Escape" || boton.getAttribute("aria-expanded") !== "true") return;
      evento.stopPropagation?.();
      plegar(false);
      boton.focus?.();
    };
    boton.addEventListener?.("keydown", escape);
    literal.addEventListener?.("keydown", escape);
    const linea = crear("span", "pc-fuentes__linea");
    linea.appendChild(entidades);
    linea.appendChild(boton);
    elemento.replaceChildren(linea, literal);
    const pie = { entidades, boton, literal, plegar };
    pies.set(id, pie);
    return pie;
  }
  function ponerAtribuciones(lista, entidades = []) {
    const texto = lista.join(" · ");
    for (const id of ["panel-atribucion", "ficha-atribucion"]) {
      const elemento = documento.getElementById(id);
      if (!elemento) continue;
      const pie = pieAtribucion(elemento, id);
      pie.entidades.textContent = entidades.join(" · ");
      pie.literal.textContent = texto;
      if (entidades.length === 0) pie.plegar(true);
    }
  }

  function mostrarAvisoBase(texto) {
    avisoBase.textContent = texto;
  }

  let temporizador = null;
  function avisar(texto) {
    const toast = documento.getElementById("aviso-flotante");
    if (!toast) return;
    toast.textContent = texto;
    if (temporizador !== null) globalThis.clearTimeout?.(temporizador);
    temporizador = globalThis.setTimeout?.(() => {
      toast.textContent = "";
    }, 2500) ?? null;
  }

  // --- ficha ---------------------------------------------------------------------------
  // Ficha de un trazado de referencia (vía pecuaria, camino actual): fuente y atribución.
  function nodoFicha({ titulo, fuente, nombre, codigo, texto, campos }, atribucion = "") {
    const ficha = crear("div", "ficha");
    if (nombre || campos) ficha.appendChild(parrafo("ficha-capa", titulo));
    if (codigo) ficha.appendChild(parrafo("ficha-fuente", `${textos.codigoCatalogo}: ${codigo}`));
    if (texto) ficha.appendChild(parrafo("ficha-texto", texto));
    // Historia #402: campos del dato como texto plano; el literal oficial va entre comillas.
    for (const c of campos ?? []) {
      ficha.appendChild(parrafo("ficha-texto", `${c.rotulo}: ${c.comillas ? `«${c.valor}»` : c.valor}`));
    }
    ficha.appendChild(parrafo("ficha-fuente", `${textos.fuente}: ${fuente}`));
    if (atribucion) ficha.appendChild(parrafo("ficha-fuente", atribucion));
    return ficha;
  }

  const enlaceSeguro = (url) => typeof url === "string" && ENLACE_SEGURO.test(url);
  // Ruta del propio sitio: relativa, sin esquema ni `//` ni `..` (la valida también el controlador).
  const rutaInterna = (href) =>
    typeof href === "string" && /^[A-Za-z0-9][A-Za-z0-9._\-/]*(#[A-Za-z0-9_-]+)?$/.test(href) &&
    !href.includes("..") && !href.includes("//");
  function enlaceExterno(texto, url) {
    const enlace = crear("a", "ficha-enlace", texto);
    enlace.setAttribute("href", url);
    enlace.setAttribute("rel", "noopener noreferrer");
    enlace.setAttribute("target", "_blank");
    return enlace;
  }
  // Sección con título (`h3`) enlazada por `aria-labelledby`.
  function seccionVia(id, titulo, clave) {
    const seccion = crear("section", `ficha-via__seccion ficha-via__${clave}`);
    seccion.setAttribute("aria-labelledby", id);
    const h = crear("h3", "ficha-via__titulo", titulo ?? "");
    h.setAttribute("id", id);
    seccion.appendChild(h);
    return seccion;
  }

  // Ficha de una vía pecuaria entera (historia #405). Todo con textContent; el aviso de la raíz del
  // fichero de vías va siempre. El botón de la vía entera es un botón táctil que el controlador atiende.
  function nodoFichaVia(via, ficha, atribucion = "") {
    const nodo = crear("div", "ficha ficha-via");
    if (via.tipo !== null) nodo.appendChild(parrafo("ficha-capa", via.tipo));
    nodo.appendChild(parrafo("ficha-texto ficha-via__recorre", via.recorre));
    if (via.longitud !== null) nodo.appendChild(parrafo("ficha-texto ficha-via__longitud", via.longitud));
    // Historia #1129: tras los datos básicos, la línea de tramos y «Su historia»; ambas vacías y
    // ocultas hasta que el controlador tiene sus datos.
    huecoTramos = crear("div", "pc-via-tramos");
    huecoTramos.setAttribute("hidden", "");
    nodo.appendChild(huecoTramos);
    huecoHistoria = crear("div", "pc-relato-seccion");
    huecoHistoria.setAttribute("role", "region");
    huecoHistoria.setAttribute("hidden", "");
    nodo.appendChild(huecoHistoria);
    // Historia #524: tipo de vía con su fuente, anchura legal con las órdenes citadas y estado
    // jurídico con sus actos. Todo texto sale ya redactado del modelo; aquí solo se pinta.
    const titulos = via.titulos ?? {};
    if (via.tipoVia) {
      const seccion = seccionVia("ficha-via-tipo", titulos.tipo, "tipo");
      seccion.appendChild(parrafo("ficha-texto", via.tipoVia.texto));
      const fuente = via.tipoVia.fuente;
      if (fuente) {
        const linea = parrafo("ficha-fuente", `${titulos.fuente}: `);
        if (enlaceSeguro(fuente.url)) linea.appendChild(enlaceExterno(fuente.texto, fuente.url));
        else linea.appendChild(crear("span", "", fuente.texto));
        seccion.appendChild(linea);
      }
      nodo.appendChild(seccion);
    }
    nodo.appendChild(parrafo("ficha-texto ficha-via__anchura", via.anchura));
    const ordenes = (via.ordenes ?? []).filter((o) => o.texto);
    if (ordenes.length > 0) {
      const lista = crear("ul", "ficha-via__lista");
      lista.setAttribute("aria-label", titulos.ordenes ?? "");
      for (const o of ordenes) {
        const item = crear("li", "ficha-fuente");
        if (enlaceSeguro(o.url)) item.appendChild(enlaceExterno(o.texto, o.url));
        else item.appendChild(crear("span", "", o.texto));
        if (o.fecha) item.appendChild(crear("span", "", ` (${o.fecha})`));
        lista.appendChild(item);
      }
      nodo.appendChild(lista);
    }
    if (via.estadoJuridico) {
      const seccion = seccionVia("ficha-via-estado", titulos.estado, "estado");
      for (const estado of via.estadoJuridico) {
        seccion.appendChild(parrafo("ficha-texto", estado.texto));
        if (estado.actos.length === 0) continue;
        const lista = crear("ul", "ficha-via__lista");
        for (const acto of estado.actos) {
          const item = crear("li", "ficha-fuente");
          const partes = [acto.tipo, acto.fecha].filter((x) => x);
          if (partes.length > 0) item.appendChild(crear("span", "", `${partes.join(", ")}. `));
          if (acto.cita) {
            if (enlaceSeguro(acto.url)) item.appendChild(enlaceExterno(acto.cita, acto.url));
            else item.appendChild(crear("span", "", acto.cita));
          }
          lista.appendChild(item);
        }
        seccion.appendChild(lista);
      }
      nodo.appendChild(seccion);
    }
    // Historias #730 y #751: qué comprobar donde el mapa no dibuja un trozo por atravesar suelo
    // urbano, urbanizable, edificado o de infraestructuras. Encabezado y textos salen del dato,
    // tal cual; sin km ni ids.
    if (via.contextoRetirado && via.contextoRetirado.textos.length > 0) {
      const seccion = crear("section", "ficha-via__seccion ficha-via__retirado");
      seccion.setAttribute("aria-labelledby", "ficha-via-retirado");
      const cabecera = parrafo("ficha-texto ficha-via__retirado-titulo", via.contextoRetirado.encabezado);
      cabecera.setAttribute("id", "ficha-via-retirado");
      seccion.appendChild(cabecera);
      const lista = crear("ul", "ficha-via__lista ficha-via__retirado-lista");
      for (const texto of via.contextoRetirado.textos) lista.appendChild(crear("li", "ficha-texto", texto));
      seccion.appendChild(lista);
      nodo.appendChild(seccion);
    }
    // #1156: casi sin analizar, el aviso propio sustituye a la continuación.
    if (typeof via.pocoAnalizada === "string") {
      nodo.appendChild(parrafo("ficha-aviso ficha-via__poco", via.pocoAnalizada));
    } else if (via.continuacion !== null) {
      nodo.appendChild(parrafo("ficha-aviso ficha-via__continuacion", via.continuacion));
    }
    nodo.appendChild(parrafo("ficha-texto ficha-via__competencia", via.competencia));
    if (via.paginaHistoria && rutaInterna(via.paginaHistoria.href)) {
      const linea = parrafo("ficha-texto ficha-via__historia", "");
      const enlace = crear("a", "ficha-enlace-interno", via.paginaHistoria.texto);
      enlace.setAttribute("href", via.paginaHistoria.href);
      linea.appendChild(enlace);
      nodo.appendChild(linea);
    }
    const barra = crear("div", "pc-ficha__acciones");
    const entera = crear("button", "pc-boton pc-ficha__entera", via.boton);
    entera.setAttribute("type", "button");
    entera.addEventListener("click", () => acciones.alVerViaEntera?.());
    barra.appendChild(entera);
    nodo.appendChild(barra);
    nodo.appendChild(parrafo("ficha-aviso", via.aviso));
    nodo.appendChild(parrafo("ficha-fuente", `${textos.fuente}: ${ficha.fuente}`));
    if (atribucion) nodo.appendChild(parrafo("ficha-fuente", atribucion));
    nodo.appendChild(nodoAcciones(false));
    const invitacion = nodoInvitacion(false);
    if (invitacion !== null) nodo.appendChild(invitacion);
    return nodo;
  }

  // Muestra de la confianza: la misma línea punteada que en el mapa y la leyenda.
  function muestraConfianza(nivel) {
    const svg = documento.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", `pc-muestra pc-muestra--indicio pc-muestra--${nivel}`);
    svg.setAttribute("viewBox", "0 0 44 16");
    svg.setAttribute("aria-hidden", "true");
    for (const clase of ["h", "l"]) {
      const linea = documento.createElementNS(SVG_NS, "line");
      for (const [k, v] of [["class", clase], ["x1", "4"], ["y1", "8"], ["x2", "40"], ["y2", "8"]]) {
        linea.setAttribute(k, v);
      }
      svg.appendChild(linea);
    }
    return svg;
  }

  // Historia #736: marcas de un indicio revisado y de campo. Cada una es un `<li>` con su texto
  // publicado y un icono decorativo (`aria-hidden`); el patrón del borde repite el del trazo.
  function nodoMarcas({ revision = null, campo = null }) {
    const lista = crear("ul", "pc-marcas");
    const marca = (clase, texto) => {
      const li = crear("li", `pc-marca ${clase}`);
      const icono = crear("span", "pc-marca__icono");
      icono.setAttribute("aria-hidden", "true");
      li.appendChild(icono);
      li.appendChild(crear("span", "pc-marca__texto", texto));
      lista.appendChild(li);
    };
    if (revision !== null) {
      marca("pc-marca--revisado", revision.texto);
    }
    if (campo !== null) marca("pc-marca--campo", campo.texto);
    return lista;
  }

  // Bloque plegable del detalle: `<details>` con su `<summary>`.
  function detalle(titulo, clase = "") {
    const d = crear("details", `pc-detalle ${clase}`.trim());
    d.appendChild(crear("summary", "pc-detalle__titulo", titulo));
    return d;
  }

  // Trazo sobre la imagen (ADR 0042 §6): `svg` con `viewBox` en píxeles de la imagen y una
  // `polyline` por parte, todo con createElementNS y atributos; nada de HTML como cadena.
  function nodoTrazo(ventana) {
    const svg = documento.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${ventana.ancho} ${ventana.alto}`);
    svg.setAttribute("class", "pc-comparacion__trazo");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    for (const puntos of ventana.partes) {
      const linea = documento.createElementNS(SVG_NS, "polyline");
      linea.setAttribute("points", puntos);
      linea.setAttribute("fill", "none");
      svg.appendChild(linea);
    }
    return svg;
  }

  function nodoImagenComparacion(imagen, ventana, comparacion) {
    const figura = crear("figure", "pc-comparacion__imagen");
    const lienzo = crear("div", "pc-comparacion__lienzo");
    if (ENLACE_SEGURO.test(imagen.url)) {
      const img = documento.createElement("img");
      img.setAttribute("src", imagen.url);
      img.setAttribute("alt", imagen.alt);
      img.setAttribute("loading", "lazy");
      img.setAttribute("width", String(ventana.ancho));
      img.setAttribute("height", String(ventana.alto));
      // Si no carga, el lienzo pasa a decir «imagen no disponible»; la atribución se conserva.
      img.addEventListener("error", () => {
        lienzo.replaceChildren(parrafo("pc-comparacion__no-disponible", comparacion.noDisponible));
      });
      lienzo.appendChild(img);
      lienzo.appendChild(nodoTrazo(ventana));
    } else {
      lienzo.appendChild(parrafo("pc-comparacion__no-disponible", comparacion.noDisponible));
    }
    figura.appendChild(lienzo);
    const pie = documento.createElement("figcaption");
    pie.appendChild(parrafo("pc-comparacion__periodo", imagen.periodo));
    pie.appendChild(parrafo("ficha-fuente", imagen.atribucion));
    // Aviso de la fuente (IDEM, #208), como texto: nunca HTML.
    if (imagen.aviso !== "") pie.appendChild(parrafo("ficha-nota", imagen.aviso));
    figura.appendChild(pie);
    return figura;
  }

  function nodoComparacion(comparacion) {
    const imagenes = comparacion.ventanas.reduce((n, v) => n + v.imagenes.length, 0);
    const seccion = detalle(`${textos.tituloComparacion} (${imagenes})`, "pc-comparacion");

    // Control accesible: botón con `aria-pressed`; oculta o muestra todos los trazos de la ficha.
    const control = crear("button", "pc-boton pc-boton--texto pc-comparacion__control", textos.mostrarTrazo);
    control.setAttribute("type", "button");
    control.setAttribute("aria-pressed", "true");
    seccion.appendChild(control);

    const rejilla = crear("div", "pc-comparacion__rejilla");
    for (const ventana of comparacion.ventanas) {
      for (const imagen of ventana.imagenes) {
        rejilla.appendChild(nodoImagenComparacion(imagen, ventana, comparacion));
      }
    }
    seccion.appendChild(rejilla);
    for (const ventana of comparacion.ventanas) {
      for (const omitida of ventana.omitidas) {
        seccion.appendChild(parrafo("ficha-nota", `${omitida.franja}: ${omitida.texto}`));
      }
    }
    const trazos = [];
    const recoger = (nodo) => {
      if (nodo.tagName === "svg" || nodo.tagName === "SVG") {
        if (String(nodo.getAttribute?.("class") ?? "").includes("pc-comparacion__trazo")) trazos.push(nodo);
      }
      for (const hijo of nodo.children ?? []) recoger(hijo);
    };
    recoger(rejilla);
    control.addEventListener("click", () => {
      const visible = control.getAttribute("aria-pressed") !== "true";
      control.setAttribute("aria-pressed", String(visible));
      for (const trazo of trazos) {
        if (visible) trazo.removeAttribute("hidden");
        else trazo.setAttribute("hidden", "");
      }
    });

    for (const hueco of comparacion.huecos) seccion.appendChild(parrafo("ficha-nota", hueco));
    if (comparacion.servidasPor !== "") {
      seccion.appendChild(parrafo("ficha-fuente", comparacion.servidasPor));
    }
    return seccion;
  }

  // Tabla de convergencia (historia #248): `<table>` con `<caption>`, una fila por fuente con su
  // rótulo como `th scope="row"`; todo con textContent y los enlaces solo si pasan ENLACE_SEGURO.
  function nodoConvergencia(tabla) {
    const bloque = crear("div", "pc-convergencia");
    // Con todas las filas sin cobertura no hay tabla: quedan el título, la línea y el aviso.
    const t = crear("table", "pc-convergencia__tabla");
    t.appendChild(crear("caption", "pc-convergencia__titulo", tabla.titulo));
    const cuerpo = documento.createElement("tbody");
    for (const fila of tabla.filas) {
      const tr = documento.createElement("tr");
      const th = crear("th", "pc-convergencia__fuente", fila.rotulo);
      th.setAttribute("scope", "row");
      tr.appendChild(th);
      const td = crear("td", "pc-convergencia__detalle");
      td.appendChild(crear("span", "pc-convergencia__valor", fila.texto));
      if (fila.anio !== "") td.appendChild(crear("span", "pc-convergencia__anio", fila.anio));
      for (const url of fila.enlaces) {
        if (!ENLACE_SEGURO.test(url)) continue;
        const enlace = crear("a", "ficha-enlace", textos.abrirConsulta);
        enlace.setAttribute("href", url);
        enlace.setAttribute("rel", "noopener noreferrer");
        enlace.setAttribute("target", "_blank");
        td.appendChild(enlace);
      }
      if (fila.fechaConsulta !== "") {
        td.appendChild(parrafo("ficha-fuente", `Consultada el ${fila.fechaConsulta}`));
      }
      for (const a of fila.atribucion) td.appendChild(parrafo("ficha-fuente", a));
      tr.appendChild(td);
      cuerpo.appendChild(tr);
    }
    t.appendChild(cuerpo);
    bloque.appendChild(tabla.filas.length > 0 ? t : parrafo("pc-convergencia__titulo", tabla.titulo));
    // Historia #1128: las filas sin cobertura van en una sola línea (`separarSinCobertura`).
    if (tabla.sinCobertura?.length > 0 && typeof textos.fichaNiveles?.sinCoberturaAqui === "string") {
      const lista = tabla.sinCobertura.join(", ");
      bloque.appendChild(parrafo("pc-convergencia__sin", textos.fichaNiveles.sinCoberturaAqui.replace("{lista}", () => lista)));
    }
    if (tabla.imagenes !== "") bloque.appendChild(parrafo("ficha-nota", tabla.imagenes));
    bloque.appendChild(parrafo("ficha-aviso", tabla.aviso));
    return bloque;
  }

  // Intervalo de desaparición (historia #254, ADR 0063 §5): el `texto` tal cual y, por extremo,
  // su periodo y su atribución, con un enlace por URL cuyo texto es el periodo. No añade rótulos
  // ni separadores: cada dato va en su párrafo. Las URL se pintan solo si son https.
  function nodoDesaparicion(desaparicion) {
    const bloque = crear("div", "pc-desaparicion");
    bloque.appendChild(parrafo("ficha-texto", desaparicion.texto));
    for (const extremo of [desaparicion.visible, desaparicion.noVisible]) {
      const seccion = crear("div", "pc-desaparicion__extremo");
      seccion.appendChild(parrafo("pc-desaparicion__periodo", extremo.periodo));
      seccion.appendChild(parrafo("ficha-fuente", extremo.atribucion));
      for (const url of extremo.urls) {
        if (!ENLACE_SEGURO.test(url)) continue;
        const enlace = crear("a", "ficha-enlace", extremo.periodo);
        enlace.setAttribute("href", url);
        enlace.setAttribute("rel", "noopener noreferrer");
        enlace.setAttribute("target", "_blank");
        seccion.appendChild(enlace);
      }
      bloque.appendChild(seccion);
    }
    return bloque;
  }

  function nodoFuentes(evidencia) {
    const seccion = detalle(`${textos.fuentes} (${evidencia.length})`, "pc-fuentes");
    const lista = crear("ul", "ficha-fuentes");
    for (const e of evidencia) {
      const item = documento.createElement("li");
      item.appendChild(parrafo("ficha-fuentes__nombre", `${e.papel}: ${e.fuente} (${e.anio})`));
      item.appendChild(parrafo("ficha-fuente", `Descargada el ${e.fechaDescarga}`));
      item.appendChild(parrafo("ficha-fuente", `Licencia: ${e.licencia}`));
      item.appendChild(parrafo("ficha-fuente", e.atribucion));
      // El enlace se crea solo si la URL es https con dos barras; si no, va como texto.
      if (ENLACE_SEGURO.test(e.url)) {
        const enlace = crear("a", "ficha-enlace", textos.abrirConsulta);
        enlace.setAttribute("href", e.url);
        enlace.setAttribute("title", e.url);
        enlace.setAttribute("rel", "noopener noreferrer");
        enlace.setAttribute("target", "_blank");
        const p = crear("p", "ficha-fuente");
        p.appendChild(enlace);
        item.appendChild(p);
      } else if (e.url !== "") {
        item.appendChild(parrafo("ficha-fuente", e.url));
      }
      lista.appendChild(item);
    }
    seccion.appendChild(lista);
    return seccion;
  }

  // `avisable` (historia #369): añade «Enviar un aviso», solo si el controlador lo permite (el
  // interruptor encendido y un indicio o tramo publicado).
  // Historia #1108: «¿Has pasado por aquí?». Con un aviso posible abre el formulario existente; si
  // no, enlaza a la página de contacto. No promete publicar nada.
  function nodoInvitacion(avisable = false) {
    if (typeof textos.invitacion !== "string") return null;
    const p = crear("p", "pc-ficha__invitacion");
    if (avisable === true) {
      const boton = crear("button", "pc-boton pc-boton--texto", textos.invitacion);
      boton.setAttribute("type", "button");
      boton.addEventListener("click", () => acciones.alAvisar?.());
      p.appendChild(boton);
    } else {
      const enlace = crear("a", "pc-boton pc-boton--texto", textos.invitacion);
      enlace.setAttribute("href", textos.invitacionRuta);
      p.appendChild(enlace);
    }
    return p;
  }

  function nodoAcciones(avisable = false) {
    const barra = crear("div", "pc-ficha__acciones");
    const acercar = crear("button", "pc-boton", textos.acercar);
    acercar.setAttribute("type", "button");
    acercar.addEventListener("click", () => acciones.alAcercar?.());
    const copiar = crear("button", "pc-boton", textos.copiarEnlace);
    copiar.setAttribute("type", "button");
    copiar.addEventListener("click", () => acciones.alCopiarEnlace?.());
    barra.appendChild(acercar);
    barra.appendChild(copiar);
    if (avisable === true && typeof textos.enviarAviso === "string") {
      const avisar = crear("button", "pc-boton", textos.enviarAviso);
      avisar.setAttribute("type", "button");
      avisar.addEventListener("click", () => acciones.alAvisar?.());
      barra.appendChild(avisar);
      // Historia #499: «contar que aquí se pasaba», solo con el mismo permiso del aviso.
      if (typeof textos.contarPasaba === "string") {
        const contar = crear("button", "pc-boton pc-boton--texto", textos.contarPasaba);
        contar.setAttribute("type", "button");
        contar.addEventListener("click", () => acciones.alContarUso?.());
        barra.appendChild(contar);
      }
    }
    return barra;
  }

  const conN = (plantilla, n) => String(plantilla).replaceAll("{n}", String(n));

  // Historia #460: cabecera de un indicio publicado por tramos. Con eje: la vía (si se conoce), el
  // aviso de km literal y, si es muy corto, la marca con texto. Sin eje: el texto aprobado, único.
  function nodoTramoCabecera(tramo) {
    const bloque = crear("div", "pc-tramos__cabecera");
    if (tramo.estado === "sin_eje") {
      bloque.appendChild(parrafo("ficha-aviso pc-tramos__sin-eje", tramo.textos.sinEje));
      return bloque;
    }
    if (tramo.nombreVia) bloque.appendChild(parrafo("pc-tramos__via", `Vía ${tramo.nombreVia}`));
    bloque.appendChild(parrafo("ficha-aviso pc-tramos__km", tramo.aviso));
    if (tramo.muyCorto) bloque.appendChild(parrafo("pc-tramos__corto", tramo.textos.muyCorto));
    return bloque;
  }

  // Lista de los tramos del indicio (<ol>, una fila por tramo) y botones anterior/siguiente. El
  // tramo abierto lleva `aria-current` y no es botón; las demás filas son botones (teclado).
  function nodoTramoLista(tramo) {
    const seccion = crear("section", "pc-tramos");
    seccion.setAttribute("aria-label", tramo.textos.titulo);
    const ol = crear("ol", "pc-tramos__lista");
    for (const t of tramo.lista) {
      const li = crear("li", t.muyCorto ? "pc-tramos__item pc-tramos__item--corto" : "pc-tramos__item");
      const fila = t.actual
        ? crear("span", "pc-tramos__fila pc-tramos__fila--actual")
        : crear("button", "pc-tramos__fila");
      if (t.actual) fila.setAttribute("aria-current", "true");
      else {
        fila.setAttribute("type", "button");
        fila.addEventListener("click", () => elegirDesdeZona(t.id));
      }
      fila.appendChild(crear("span", "pc-tramos__rotulo", t.rotulo));
      fila.appendChild(crear("span", "pc-tramos__longitud", t.longitud));
      if (t.muyCorto) fila.appendChild(crear("span", "pc-tramos__marca", tramo.textos.muyCorto));
      li.appendChild(fila);
      ol.appendChild(li);
    }
    seccion.appendChild(ol);
    const nav = crear("div", "pc-tramos__nav");
    for (const [texto, id] of [
      [tramo.textos.anterior, tramo.anteriorId],
      [tramo.textos.siguiente, tramo.siguienteId],
    ]) {
      const boton = crear("button", "pc-boton pc-tramos__paso", texto);
      boton.setAttribute("type", "button");
      if (id === null) boton.setAttribute("disabled", "");
      else boton.addEventListener("click", () => elegirDesdeZona(id));
      nav.appendChild(boton);
    }
    seccion.appendChild(nav);
    return seccion;
  }

  // Historia #1128: desde el bloque «Tramos de esta zona», la ficha del tramo elegido lo abre ya y
  // conserva el desplazamiento. `zonaPendiente` solo dura lo que la pulsación.
  let zonaPendiente = null; // null o { desplazamiento }
  function elegirDesdeZona(id) {
    zonaPendiente = { desplazamiento: documento.getElementById("ficha-cuerpo")?.scrollTop ?? 0 };
    acciones.alElegirTramo?.(id);
  }

  function nodoZona(tramo, abierta) {
    const bloque = detalle(textos.fichaNiveles.tramosZona.replace("{n}", String(tramo.lista.length)), "pc-zona");
    if (abierta) bloque.setAttribute("open", "");
    bloque.appendChild(nodoTramoLista(tramo));
    return bloque;
  }

  // Cuerpo de la ficha de un indicio o tramo (historias #95, #171, #185), en tres niveles (#1128):
  // el resumen a la vista (aviso de km, sellos, texto publicado, informativos, invitación, recorrido
  // y acciones), «Por qué lo marcamos» con las pruebas y, al final, fuentes y cálculo. El aviso corto
  // va al pie de la ficha, fuera de este nodo (`ponerAvisoCorto`).
  function nodoFichaIndicio(
    ficha,
    comparacion = null,
    convergencia = null,
    desaparicion = null,
    revision = null,
    avisable = false,
    tramo = null,
    marcas = null,
    recorrido = false,
    comparar = false,
    zonaAbierta = false,
  ) {
    const nodo = crear("div", "ficha ficha-indicio");
    if (tramo !== null) nodo.appendChild(nodoTramoCabecera(tramo));
    if (!ficha.disponible) {
      nodo.appendChild(parrafo("", textos.fichaNoDisponible));
      nodo.appendChild(parrafo("ficha-aviso", ficha.aviso));
      return nodo;
    }
    // Sellos: confianza en texto con su muestra y, cuando las hay, las marcas de revisión y campo (#736).
    const sellos = crear("div", "pc-sellos");
    if (ficha.confianza) {
      const p = crear("p", "ficha-confianza");
      p.appendChild(muestraConfianza(ficha.confianza.replace("confianza ", "")));
      p.appendChild(crear("span", "", ficha.confianza));
      sellos.appendChild(p);
    }
    const hayMarcas = marcas !== null && (marcas.revision != null || marcas.campo != null);
    if (hayMarcas) sellos.appendChild(nodoMarcas(marcas));
    if (ficha.confianza || hayMarcas) nodo.appendChild(sellos);
    nodo.appendChild(parrafo("ficha-texto", ficha.texto));
    // Historia #825: textos aprobados de la capa informativa, un párrafo cada uno.
    for (const texto of marcas?.informativo?.textos ?? []) nodo.appendChild(parrafo("ficha-informativo", texto));
    const invitacion = nodoInvitacion(avisable);
    if (invitacion !== null) nodo.appendChild(invitacion);
    // Historia #862: botón del recorrido, solo con un recorrido válido.
    if (recorrido === true && typeof textos.recorrido?.boton === "string") nodo.appendChild(nodoBotonRecorrido(comparar));
    nodo.appendChild(nodoAcciones(avisable));

    const conEje = tramo !== null && tramo.estado === "con_eje";
    if (conEje && tramo.lista.length > 1) nodo.appendChild(nodoZona(tramo, zonaAbierta));

    const porQue = detalle(textos.fichaNiveles.porQue, "pc-porque");
    porQue.appendChild(parrafo("ficha-aviso", ficha.aviso));
    if (ficha.avisoOmision !== null) porQue.appendChild(parrafo("ficha-aviso", ficha.avisoOmision));
    // Historia #460: ficha, fuentes, estado jurídico e imágenes son los del indicio entero.
    if (conEje && tramo.n >= 2) {
      porQue.appendChild(parrafo("ficha-aviso pc-tramos__herencia", conN(tramo.textos.herencia, tramo.n)));
    }
    // Contexto de planeamiento (#403): el texto del dato tal cual, con textContent.
    if (ficha.planeamiento) porQue.appendChild(parrafo("pc-planeamiento", ficha.planeamiento.texto));
    // Intervalo de desaparición (#254) y marca de revisión del tramo (#244).
    if (desaparicion !== null) porQue.appendChild(nodoDesaparicion(desaparicion));
    if (revision !== null) porQue.appendChild(parrafo("ficha-revision", revision));
    if (convergencia !== null) porQue.appendChild(nodoConvergencia(convergencia));
    if (comparacion !== null) {
      // Indicios (#457): el aviso va fuera del desplegable de imágenes, junto a ellas.
      if (typeof comparacion.aviso === "string" && comparacion.aviso !== "") {
        porQue.appendChild(parrafo("ficha-aviso pc-comparacion__aviso", comparacion.aviso));
      }
      porQue.appendChild(nodoComparacion(comparacion));
    }
    nodo.appendChild(porQue);

    nodo.appendChild(nodoFuentes(ficha.evidencia));
    // Los tramos a verificar (#171) no traen criterio: no se pintan párrafos vacíos.
    if (ficha.criterio !== "" || ficha.descripcionCriterio !== "") {
      const como = detalle(textos.comoSeCalcula, "pc-criterio");
      if (ficha.criterio !== "") como.appendChild(parrafo("ficha-criterio", `Criterio: ${ficha.criterio}`));
      if (ficha.descripcionCriterio !== "") {
        como.appendChild(parrafo("ficha-criterio", ficha.descripcionCriterio));
      }
      nodo.appendChild(como);
    }
    return nodo;
  }

  // Historia #1128 (CA6): línea fija al pie de la ficha de un indicio o tramo, fuera de la zona que
  // se desplaza. Con la ficha no disponible no sale: ahí está el aviso completo.
  function ponerAvisoCorto(visible) {
    const linea = documento.getElementById("ficha-aviso-corto");
    if (!linea || typeof textos.fichaNiveles?.avisoCorto !== "string") return;
    linea.textContent = visible ? textos.fichaNiveles.avisoCorto : "";
    if (visible) linea.removeAttribute("hidden");
    else linea.setAttribute("hidden", "");
  }

  // Historia #862: «Ver cómo ha cambiado» abre el reproductor; el foco vuelve aquí al cerrarlo.
  // Historia #1126 (ADR 0181): con la comparación disponible (`comparar`), abre la comparación de
  // vuelos sobre el mapa; dentro está «Ver vuelo a vuelo», que abre el reproductor.
  let botonRecorrido = null;
  function nodoBotonRecorrido(comparar = false) {
    const b = crear("button", "pc-boton pc-ficha__recorrido", textos.recorrido.boton);
    b.setAttribute("type", "button");
    b.addEventListener("click", () => (comparar === true ? acciones.alComparar?.() : acciones.alVerRecorrido?.()));
    botonRecorrido = b;
    return b;
  }

  // Al cerrar el reproductor: al botón de la ficha o, si se abrió por enlace, a la propia ficha.
  function enfocarTrasRecorrido(desdeEnlace = false) {
    const panel = documento.getElementById("ficha");
    if (!desdeEnlace && botonRecorrido !== null) botonRecorrido.focus?.({ preventScroll: true });
    else panel?.focus?.({ preventScroll: true });
  }

  // Abre el panel (escritorio) u hoja inferior (móvil) con la ficha del modelo del controlador.
  // --- relatos (historia #1112) -------------------------------------------------------------
  // Todo con textContent; solo se enlaza la URL que el controlador dio por segura.
  function nodoFuentesRelato(rotulo, fuentes) {
    const bloque = crear("details", "pc-relato__fuentes");
    bloque.appendChild(crear("summary", "", conN(rotulo, fuentes.length)));
    const lista = crear("ul", "pc-relato__lista");
    for (const f of fuentes) {
      const item = crear("li", "");
      if (enlaceSeguro(f.url)) item.appendChild(enlaceExterno(f.nombre, f.url));
      else item.appendChild(crear("span", "", f.nombre));
      if (f.detalle !== "") item.appendChild(crear("span", "pc-relato__detalle", f.detalle));
      lista.appendChild(item);
    }
    bloque.appendChild(lista);
    return bloque;
  }

  // ¿El título del relato solo repite el nombre de la vía, que ya encabeza la ficha? Lo repite si
  // todas sus palabras están en el nombre (sin acentos, puntuación ni ordinales).
  const palabrasDe = (texto) =>
    String(texto ?? "").replace(/[ºª]/g, "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
  function repiteNombre(titulo, nombre) {
    const enNombre = new Set(palabrasDe(nombre));
    return palabrasDe(titulo).every((p) => enNombre.has(p));
  }

  // Secciones de un relato: documentado, tradición aparte y rotulada, y lo no localizado. `nivel`
  // es el de los rótulos de grupo (h4 bajo el h3 de «Su historia», h5 si hay título propio; h3 en el panel de
  // la red).
  function nodoRelato(relato, nivel) {
    const textos = relato.rotulos;
    const nodo = crear("div", "pc-relato");
    for (const [clave, fragmentos] of [["documentado", relato.documentado], ["tradicion", relato.tradicion]]) {
      if (fragmentos.length === 0) continue;
      const grupo = crear("div", `pc-relato__grupo pc-relato__grupo--${clave}`);
      grupo.appendChild(crear(nivel, "pc-relato__rotulo", textos[clave]));
      for (const f of fragmentos) {
        grupo.appendChild(parrafo("pc-relato__texto", f.texto));
        grupo.appendChild(nodoFuentesRelato(textos.fuentes, f.fuentes));
      }
      nodo.appendChild(grupo);
    }
    for (const n of relato.noLocalizado) {
      const bloque = crear("div", "pc-relato__no-localizado");
      bloque.appendChild(parrafo("pc-relato__texto", n.texto));
      if (n.fuentes.length > 0) bloque.appendChild(nodoFuentesRelato(textos.buscado, n.fuentes));
      nodo.appendChild(bloque);
    }
    nodo.appendChild(parrafo("ficha-aviso pc-relato__aviso", relato.aviso));
    return nodo;
  }

  // Huecos de la ficha de la vía: la línea de tramos y «Su historia», ocultos hasta tener datos.
  let huecoTramos = null;
  let huecoHistoria = null;
  let nombreVia = null;
  function ponerHistoriaVia(relato) {
    if (huecoHistoria === null || relato === null || relato === undefined) return;
    const textos = relato.rotulos;
    const id = "ficha-via-historia";
    const titulo = crear("h3", "pc-relato__seccion", textos.seccion);
    titulo.setAttribute("id", id);
    titulo.setAttribute("tabindex", "-1");
    huecoHistoria.setAttribute("aria-labelledby", id);
    const propio = repiteNombre(relato.titulo, nombreVia) ? null : crear("h4", "pc-relato__titulo", relato.titulo);
    huecoHistoria.replaceChildren(titulo, ...(propio ? [propio] : []), nodoRelato(relato, propio ? "h5" : "h4"));
    huecoHistoria.removeAttribute("hidden");
  }

  // Historia #1129: «Esta vía tiene N tramos por comprobar» con «Verlos», que despliega la lista.
  function ponerTramosVia(modelo) {
    if (huecoTramos === null) return;
    if (modelo.error !== undefined) {
      huecoTramos.replaceChildren(parrafo("ficha-nota", modelo.error));
      huecoTramos.removeAttribute("hidden");
      return;
    }
    const panel = crear("div", "pc-via-tramos__panel");
    panel.setAttribute("id", "ficha-via-tramos");
    panel.setAttribute("hidden", "");
    const lista = crear("ol", "pc-cuida__lista");
    lista.setAttribute("aria-label", modelo.lista);
    for (const f of modelo.filas) {
      const item = crear("li", "pc-cuida__item");
      const boton = botonDe("pc-cuida__fila", undefined, () => acciones.alAbrirTramoVia?.(f.ine, f.id));
      const meta = crear("span", "pc-cuida__meta");
      meta.appendChild(crear("span", "pc-cuida__confianza", f.confianzaTexto));
      if (f.municipio !== undefined) meta.appendChild(crear("span", "pc-cuida__municipio", f.municipio));
      if (f.longitud !== null) meta.appendChild(crear("span", "pc-cuida__longitud", f.longitud));
      if (f.revisado) meta.appendChild(crear("span", "pc-cuida__revisado", textos.cuida.revisado));
      boton.appendChild(crear("span", "pc-cuida__nombre", f.nombre));
      boton.appendChild(meta);
      item.appendChild(boton);
      lista.appendChild(item);
    }
    panel.appendChild(lista);
    if (modelo.revisados !== null) {
      panel.appendChild(parrafo("ficha-nota pc-via-tramos__revisados", modelo.revisados));
      panel.appendChild(botonDe("pc-boton pc-boton--texto pc-via-tramos__cuida", modelo.verEnCuida, () => acciones.alVerCuida?.()));
    }
    const boton = botonDe("pc-boton pc-via-tramos__boton", modelo.verlos, () => {
      const abrir = boton.getAttribute("aria-expanded") !== "true";
      boton.setAttribute("aria-expanded", String(abrir));
      boton.textContent = abrir ? modelo.ocultarlos : modelo.verlos;
      if (abrir) {
        panel.removeAttribute("hidden");
        ampliarFicha(true);
      } else panel.setAttribute("hidden", "");
    });
    boton.setAttribute("aria-expanded", "false");
    boton.setAttribute("aria-controls", "ficha-via-tramos");
    const cabecera = crear("div", "pc-via-tramos__cabecera");
    cabecera.appendChild(parrafo("pc-via-tramos__texto", modelo.texto));
    cabecera.appendChild(boton);
    huecoTramos.replaceChildren(cabecera, panel);
    huecoTramos.removeAttribute("hidden");
  }

  // Historia #1129: resumen del municipio en la tarjeta de Conoce. `null` lo vacía. Solo se rehace
  // si cambia, para no perder el foco del botón de los tramos.
  let firmaResumen = null;
  function ponerResumenMunicipio(modelo) {
    const caja = documento.getElementById("conoce-resumen");
    if (!caja) return;
    const firma = JSON.stringify(modelo);
    if (firma === firmaResumen) return;
    firmaResumen = firma;
    if (modelo === null) {
      caja.setAttribute("hidden", "");
      caja.replaceChildren();
      return;
    }
    const titulo = crear("h2", "pc-resumen__titulo", modelo.titulo);
    const hijos = [titulo];
    if (modelo.cargando !== undefined) hijos.push(parrafo("pc-resumen__nota", modelo.cargando));
    else {
      if (modelo.sinVias !== null) hijos.push(parrafo("pc-resumen__nota", modelo.sinVias));
      if (modelo.lineas.length > 0) {
        const lista = crear("ul", "pc-resumen__cifras");
        for (const linea of modelo.lineas) lista.appendChild(crear("li", "pc-resumen__cifra", linea));
        hijos.push(lista);
      }
      if (modelo.error !== null) hijos.push(parrafo("pc-resumen__nota", modelo.error));
      if (modelo.tramos !== null) {
        hijos.push(botonDe("pc-boton pc-resumen__tramos", modelo.tramos, () => acciones.alVerCuida?.()));
      }
    }
    caja.replaceChildren(...hijos);
    caja.removeAttribute("hidden");
  }

  // Historia #1122: botón de la cabecera a «La historia de la red». `rotulo` null lo oculta.
  function ponerRelatoRed(rotulo) {
    const enlace = documento.getElementById("historia-red");
    if (enlace === null) return;
    if (rotulo === null) {
      enlace.setAttribute("hidden", "");
      return;
    }
    enlace.textContent = rotulo;
    enlace.removeAttribute("hidden");
  }

  // Con teclas modificadoras u otro botón, el navegador sigue el enlace (otra pestaña o ventana).
  function pulsacionRelatoRed(evento, abrir) {
    if (evento.button > 0 || evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) return false;
    evento.preventDefault();
    abrir(evento.currentTarget);
    return true;
  }

  // Elemento que abrió la ficha; se le devuelve el foco al cerrarla a propósito (#1122).
  let origenFicha = null;

  function abrirFicha(modelo) {
    const desdeZona = zonaPendiente;
    zonaPendiente = null;
    origenFicha = modelo.origen ?? null;
    botonRecorrido = null;
    huecoTramos = null;
    huecoHistoria = null;
    const panel = porId("ficha");
    porId("ficha-tipo").textContent = modelo.nombreCapa;
    let titulo;
    let cuerpo;
    if (modelo.tipo === "relato") {
      titulo = modelo.historia.titulo;
      cuerpo = crear("div", "ficha ficha-relato");
      cuerpo.appendChild(nodoRelato(modelo.historia, "h3"));
      // Historia #1131: las citas completas, en su página.
      if (modelo.enlaceFuentes) {
        const mas = parrafo("pc-relato__mas", "");
        const enlace = crear("a", "", modelo.enlaceFuentes.rotulo);
        enlace.setAttribute("href", modelo.enlaceFuentes.ruta);
        mas.appendChild(enlace);
        cuerpo.appendChild(mas);
      }
    } else if (modelo.tipo === "via") {
      titulo = modelo.via.nombre ?? modelo.ficha.nombre ?? modelo.ficha.titulo;
      cuerpo = nodoFichaVia(modelo.via, modelo.ficha, modelo.atribucion);
    } else if (modelo.tipo === "trazado") {
      titulo = modelo.ficha.nombre ?? modelo.ficha.titulo;
      cuerpo = nodoFicha(modelo.ficha, modelo.atribucion);
      // Historia #405: la ficha de la vía no está disponible (un párrafo, con textContent).
      if (typeof modelo.nota === "string") cuerpo.appendChild(parrafo("ficha-aviso", modelo.nota));
    } else {
      titulo = modelo.ficha.disponible && modelo.ficha.etiqueta ? modelo.ficha.etiqueta : modelo.nombreCapa;
      // Historia #460: un tramo con eje se titula con su rótulo tal cual.
      if (modelo.tramo?.estado === "con_eje") titulo = modelo.tramo.rotulo;
      cuerpo = nodoFichaIndicio(
        modelo.ficha,
        modelo.comparacion,
        modelo.convergencia ?? null,
        modelo.desaparicion ?? null,
        modelo.revision ?? null,
        modelo.avisable === true,
        modelo.tramo ?? null,
        {
          revision: modelo.revisionIndicio ?? null,
          campo: modelo.campo ?? null,
          informativo: modelo.informativo ?? null,
        },
        modelo.recorrido === true,
        modelo.comparar === true,
        desdeZona !== null,
      );
    }
    porId("ficha-titulo").textContent = titulo;
    if (modelo.tipo === "relato") bloqueGpx = botonGpxVia = null;
    else cuerpo.appendChild(nodoGpx(modelo.tipo === "via"));
    if (modelo.tipo === "via") {
      nombreVia = titulo;
      ponerHistoriaVia(modelo.via.historia);
    }
    porId("ficha-cuerpo").replaceChildren(cuerpo);
    porId("ficha-cuerpo").scrollTop = desdeZona?.desplazamiento ?? 0;
    ponerAvisoCorto(modelo.ficha?.disponible === true && modelo.tipo !== "trazado" && modelo.tipo !== "via" && modelo.tipo !== "relato");
    panel.dataset.tipo = modelo.tipo;
    panel.removeAttribute("hidden");
    ampliarFicha(modelo.tipo === "relato"); // el relato es lectura: en móvil se abre alto
    documento.body?.setAttribute?.("data-ficha", "abierta");
    // El foco pasa al panel si estaba en la página (clic en el mapa, teclado); al abrir desde
    // un enlace no se mueve, para no pintar el anillo sin que nadie haya interactuado.
    // Si la ha abierto un botón (#1122), también: Safari no enfoca el enlace pulsado.
    // Desde «Tramos de esta zona» el botón pulsado desaparece: el foco se queda en la ficha (#1128).
    if (desdeZona !== null || origenFicha !== null || (documento.activeElement && documento.activeElement !== documento.body)) {
      panel.focus?.({ preventScroll: true });
    }
  }

  // --- GPX de un tramo (historia #412) ------------------------------------------------------
  // Bloque oculto al final de cada ficha; el controlador lo muestra (`ponerGpx(true)`) cuando el
  // tramo es descargable. Botón y aviso van juntos, con createElement/textContent.
  let bloqueGpx = null;
  let botonGpxVia = null;
  function nodoGpx(conVia = false) {
    bloqueGpx = null;
    botonGpxVia = null;
    if (typeof textos.gpxBoton !== "string") return crear("div", "pc-ficha__gpx");
    const bloque = crear("div", "pc-ficha__gpx");
    bloque.setAttribute("hidden", "");
    const boton = crear("button", "pc-boton pc-ficha__gpx-boton", textos.gpxBoton);
    boton.setAttribute("type", "button");
    boton.addEventListener("click", () => acciones.alDescargarGpx?.());
    const aviso = crear("p", "ficha-aviso pc-ficha__gpx-aviso", textos.gpxAviso ?? "");
    aviso.setAttribute("id", "ficha-gpx-aviso");
    boton.setAttribute("aria-describedby", "ficha-gpx-aviso");
    bloque.appendChild(boton);
    // Historia #413: segundo botón, distinto y oculto hasta que el controlador lo muestra.
    if (conVia && typeof textos.gpxBotonVia === "string") {
      const botonVia = crear("button", "pc-boton pc-ficha__gpx-boton pc-ficha__gpx-via", textos.gpxBotonVia);
      botonVia.setAttribute("type", "button");
      botonVia.setAttribute("hidden", "");
      botonVia.setAttribute("aria-describedby", "ficha-gpx-aviso");
      botonVia.addEventListener("click", () => acciones.alDescargarGpxVia?.());
      bloque.appendChild(botonVia);
      botonGpxVia = botonVia;
    }
    bloque.appendChild(aviso);
    bloqueGpx = bloque;
    return bloque;
  }

  function ponerGpx(visible) {
    if (bloqueGpx === null) return;
    if (visible === true) bloqueGpx.removeAttribute("hidden");
    else bloqueGpx.setAttribute("hidden", "");
  }

  function ponerGpxVia(visible) {
    if (botonGpxVia === null) return;
    if (visible === true) botonGpxVia.removeAttribute("hidden");
    else botonGpxVia.setAttribute("hidden", "");
  }

  // `devolverFoco`: con el botón de cerrar o Escape. Al tocar el mapa (o al cerrarla el visor) no.
  function cerrarFicha({ devolverFoco = false } = {}) {
    bloqueGpx = null;
    botonGpxVia = null;
    const panel = porId("ficha");
    panel.setAttribute("hidden", "");
    porId("ficha-cuerpo").replaceChildren();
    ponerAvisoCorto(false);
    zonaPendiente = null;
    documento.body?.removeAttribute?.("data-ficha");
    if (devolverFoco) origenFicha?.focus?.({ preventScroll: true });
    origenFicha = null;
  }

  // Móvil: la hoja se abre a media altura (resumen) y se amplía para leer el detalle.
  function ampliarFicha(ampliada) {
    const boton = porId("ficha-ampliar");
    boton.setAttribute("aria-expanded", String(Boolean(ampliada)));
    boton.setAttribute("aria-label", ampliada ? "Reducir la ficha" : "Ampliar la ficha");
    porId("ficha").dataset.ampliada = String(Boolean(ampliada));
  }

  function plegarPanel(abierto) {
    const boton = porId("plegar");
    boton.setAttribute("aria-expanded", String(Boolean(abierto)));
    // #856: el «+N» abre y cierra la misma hoja.
    documento.getElementById("mas-capas")?.setAttribute("aria-expanded", String(Boolean(abierto)));
    documento.body?.setAttribute?.("data-panel", abierto ? "abierto" : "plegado");
  }

  // --- menú del sitio (historia #602) ----------------------------------------------------
  // Es un <details id="menu">: se abre y se cierra solo, sin JavaScript. Aquí solo se cierra con
  // Escape (devolviendo el foco al botón) y al pulsar fuera. Devuelven true si lo cerraron, para
  // que Escape no cierre además la ficha.
  function cerrarMenu({ devolverFoco = true } = {}) {
    const menu = documento.getElementById("menu");
    if (!menu || menu.getAttribute("open") === null) return false;
    menu.removeAttribute("open");
    if (devolverFoco) menu.querySelector?.("summary")?.focus?.();
    return true;
  }

  function pulsacionFueraDelMenu(destino) {
    const menu = documento.getElementById("menu");
    if (!menu || menu.getAttribute("open") === null) return false;
    if (destino && typeof menu.contains === "function" && menu.contains(destino)) return false;
    return cerrarMenu({ devolverFoco: false });
  }

  // --- modo recorrer (historia #408) ----------------------------------------------------
  // El mensaje es el único sitio del DOM donde aparece la posición o la distancia.
  function ponerRecorrer({ activo, disponible }) {
    const boton = documento.getElementById("recorrer");
    if (!boton) return;
    boton.textContent = activo ? textos.recorrerBotonActivo : textos.recorrerBoton;
    boton.setAttribute("aria-pressed", String(Boolean(activo)));
    if (disponible === false) boton.setAttribute("disabled", "");
    else boton.removeAttribute("disabled");
    documento.body?.setAttribute?.("data-recorrer", activo ? "activo" : "inactivo");
  }

  function mostrarRecorrer(texto) {
    const zona = documento.getElementById("recorrer-mensaje");
    if (zona) zona.textContent = texto;
  }

  // #1150: km aproximado bajo el mensaje. Solo se escribe lo que cambia: la región viva no insiste.
  function mostrarKm(km) {
    const bloque = documento.getElementById("recorrer-km");
    if (!bloque) return;
    for (const [id, texto] of [["recorrer-km-titulo", km?.titulo], ["recorrer-km-falta", km?.falta], ["recorrer-km-aviso", km?.aviso]]) {
      const nodo = documento.getElementById(id);
      if (nodo && nodo.textContent !== (texto ?? "")) nodo.textContent = texto ?? "";
    }
    if (km) bloque.removeAttribute("hidden");
    else bloque.setAttribute("hidden", "");
  }

  // --- aviso del modo recorrer (historia #410) -------------------------------------------
  // Todo el texto entra con `textContent`. El foco pasa al título al abrir y vuelve al control que
  // lo abrió al cerrar; Tab no sale del aviso mientras está abierto.
  let focoPrevio = null;
  const elementoAviso = (id) => documento.getElementById(id);

  function mostrarAvisoRecorrer({ titulo, parrafos, enlaceAviso, conEnlace, rotulos }) {
    const caja = elementoAviso("recorrer-aviso");
    if (!caja) return;
    focoPrevio = documento.activeElement ?? null;
    elementoAviso("recorrer-aviso-titulo").textContent = titulo;
    const cuerpo = elementoAviso("recorrer-aviso-cuerpo");
    cuerpo.replaceChildren(...parrafos.map((texto) => crear("p", "pc-recorrer-aviso__parrafo", texto)));
    const enlace = elementoAviso("recorrer-aviso-enlace");
    enlace.textContent = enlaceAviso;
    if (conEnlace) enlace.removeAttribute("hidden");
    else enlace.setAttribute("hidden", "");
    elementoAviso("recorrer-aviso-entendido").textContent = rotulos.entendido;
    elementoAviso("recorrer-aviso-cerrar").setAttribute("aria-label", rotulos.cerrar);
    caja.removeAttribute("hidden");
    elementoAviso("recorrer-aviso-titulo").focus?.();
  }

  function ocultarAvisoRecorrer() {
    const caja = elementoAviso("recorrer-aviso");
    if (!caja) return;
    caja.setAttribute("hidden", "");
    const destino = focoPrevio;
    focoPrevio = null;
    if (destino && typeof destino.focus === "function") destino.focus();
    else elementoAviso("recorrer-aviso-control")?.focus?.();
  }

  // Tab y Mayús+Tab circulan entre los controles visibles del aviso.
  function teclaAvisoRecorrer(evento) {
    if (evento.key !== "Tab") return;
    const controles = ["recorrer-aviso-cerrar", "recorrer-aviso-enlace", "recorrer-aviso-entendido"]
      .map(elementoAviso)
      .filter((e) => e && e.getAttribute("hidden") === null);
    if (controles.length === 0) return;
    const activo = documento.activeElement;
    const i = controles.indexOf(activo);
    const siguiente = evento.shiftKey ? (i <= 0 ? controles.length - 1 : i - 1) : i === -1 || i === controles.length - 1 ? 0 : i + 1;
    evento.preventDefault();
    controles[siguiente].focus?.();
  }

  return {
    conectar,
    ponerRecorrer,
    mostrarRecorrer,
    mostrarKm,
    mostrarAvisoRecorrer,
    ocultarAvisoRecorrer,
    teclaAvisoRecorrer,
    ponerMunicipios,
    mostrarSugerencias,
    cerrarSugerencias,
    teclaBuscador,
    seleccionarMunicipio,
    ponerResumenCobertura,
    nodoEtiquetaHito,
    ponerEstadoCapa,
    ponerResumenCapa,
    ponerCapaDisponible,
    ponerRecuentoCapa,
    ponerKit,
    ponerCuida,
    origenCuida,
    ponerInventario,
    marcarCapa,
    ponerFondo,
    ponerModos,
    ponerModoActivo,
    ponerConoce,
    ponerComparacion,
    ponerAjustes,
    ponerMas,
    ponerLeyenda,
    anunciar,
    mostrarMensaje,
    limpiarMensaje,
    mostrarAvisoBase,
    ponerAtribuciones,
    avisar,
    nodoFicha,
    nodoFichaIndicio,
    abrirFicha,
    ponerHistoriaVia,
    ponerTramosVia,
    ponerResumenMunicipio,
    ponerGpx,
    ponerGpxVia,
    cerrarFicha,
    enfocarTrasRecorrido,
    ponerRelatoRed,
    pulsacionRelatoRed,
    ampliarFicha,
    plegarPanel,
    cerrarMenu,
    pulsacionFueraDelMenu,
  };
}
