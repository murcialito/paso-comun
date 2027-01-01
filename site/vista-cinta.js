// Tarjeta del modo Ruta (historia #865): selector de vía pecuaria con búsqueda por nombre y cinta
// de tramos. Junto con vista.js y app.js, de los pocos módulos que tocan el DOM; recibe el
// `document`, la raíz (`#ruta`, estática en index.html), los textos y la lógica pura de cinta.js
// por inyección. Todo texto que viene de datos entra con `textContent`, nunca como HTML.
//
// Accesibilidad: el buscador es un combobox con lista (flechas, Intro, Escape); la cinta es una
// lista (`role="list"`) de tramos en orden de km, cada uno con su texto («km 2,1–2,8: indicio a
// verificar»); los tramos con indicio son botones (Intro/Espacio) con `aria-pressed` si su ficha
// está abierta. Los grises no son interactivos.

export function crearVistaRuta({ documento, raiz, textos, logica, acciones = {} }) {
  const { cajaDeTramo, marcasKm, textoDeTramo, kmLegible, rotuloDeEje } = logica;
  let textosCinta = textos; // #1156: los de la vía que se pinta
  let modelo = null;
  let firma = null;
  let opciones = []; // vías que casan con lo escrito
  let activa = -1;
  let seleccion = null;

  function crear(tag, clase, texto) {
    const e = documento.createElement(tag);
    if (clase) e.className = clase;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }

  // --- estructura fija (una vez) -------------------------------------------------------
  const buscador = crear("div", "pc-ruta__buscador");
  const etiqueta = crear("label", "pc-ruta__titulo", textos.titulo);
  etiqueta.setAttribute("for", "ruta-buscar");
  etiqueta.setAttribute("id", "ruta-titulo");
  const campo = crear("div", "pc-ruta__campo");
  const entrada = crear("input", "pc-ruta__entrada");
  entrada.setAttribute("id", "ruta-buscar");
  entrada.setAttribute("type", "search");
  entrada.setAttribute("role", "combobox");
  entrada.setAttribute("aria-autocomplete", "list");
  entrada.setAttribute("aria-expanded", "false");
  entrada.setAttribute("aria-controls", "ruta-opciones");
  entrada.setAttribute("autocomplete", "off");
  entrada.setAttribute("spellcheck", "false");
  if (typeof textos.ejemplo === "string") entrada.setAttribute("placeholder", textos.ejemplo); // #1129
  const lista = crear("ul", "pc-ruta__opciones");
  lista.setAttribute("id", "ruta-opciones");
  lista.setAttribute("role", "listbox");
  lista.setAttribute("aria-labelledby", "ruta-titulo");
  lista.setAttribute("hidden", "");
  campo.appendChild(entrada);
  campo.appendChild(lista);
  buscador.appendChild(etiqueta);
  buscador.appendChild(campo);
  const cuerpo = crear("div", "pc-ruta__via");
  cuerpo.setAttribute("id", "ruta-via");
  raiz.replaceChildren(buscador, cuerpo);

  // --- selector ---------------------------------------------------------------------------
  const normalizar = (t) =>
    String(t ?? "")
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .toLowerCase()
      .trim();
  const meta = (v) => [v.tipo, v.municipios.join(", "), `${kmLegible(v.km)} km`].filter((x) => x !== "").join(" · ");

  function filtrar(texto) {
    const q = normalizar(texto);
    const todas = modelo?.lista ?? [];
    // Con la vía elegida escrita tal cual en el campo, se ofrecen todas (para cambiar de vía).
    if (q === "" || q === normalizar(modelo?.elegida?.nombre)) return todas;
    const palabras = q.split(/\s+/);
    return todas.filter((v) => palabras.every((p) => normalizar(v.nombre).includes(p)));
  }

  function cerrarOpciones() {
    lista.replaceChildren();
    lista.setAttribute("hidden", "");
    entrada.setAttribute("aria-expanded", "false");
    entrada.removeAttribute("aria-activedescendant");
    opciones = [];
    activa = -1;
  }

  function abrirOpciones() {
    opciones = filtrar(entrada.value);
    activa = -1;
    entrada.removeAttribute("aria-activedescendant");
    const items = opciones.map((v, i) => {
      const li = crear("li", "pc-ruta__opcion");
      li.setAttribute("role", "option");
      li.setAttribute("id", `ruta-opcion-${v.id}`);
      li.setAttribute("aria-selected", "false");
      li.dataset.via = v.id;
      li.appendChild(crear("span", "pc-ruta__opcion-nombre", v.nombre));
      li.appendChild(crear("span", "pc-ruta__opcion-meta", meta(v)));
      // `mousedown` y no `click`: elige antes de que el campo pierda el foco.
      li.addEventListener("mousedown", (evento) => {
        evento?.preventDefault?.();
        elegir(i);
      });
      return li;
    });
    if (items.length === 0) {
      if (typeof textos.sinResultados !== "string") {
        cerrarOpciones();
        return;
      }
      const li = crear("li", "pc-ruta__vacio", textos.sinResultados);
      li.setAttribute("role", "presentation");
      items.push(li);
    }
    lista.replaceChildren(...items);
    lista.removeAttribute("hidden");
    entrada.setAttribute("aria-expanded", "true");
  }

  function marcarActiva(i) {
    const nodos = Array.from(lista.children).filter((li) => li.dataset?.via);
    activa = i;
    nodos.forEach((li, j) => li.setAttribute("aria-selected", String(j === i)));
    if (i >= 0 && nodos[i]) {
      entrada.setAttribute("aria-activedescendant", nodos[i].getAttribute("id"));
      nodos[i].scrollIntoView?.({ block: "nearest" });
    } else entrada.removeAttribute("aria-activedescendant");
  }

  function elegir(i) {
    const v = opciones[i];
    if (!v) return;
    cerrarOpciones();
    entrada.value = v.nombre;
    acciones.alElegirVia?.(v.id);
  }

  entrada.addEventListener("input", () => abrirOpciones());
  entrada.addEventListener("focus", () => {
    if (lista.getAttribute("hidden") !== null) abrirOpciones();
  });
  entrada.addEventListener("blur", () => cerrarOpciones());
  entrada.addEventListener("keydown", (evento) => {
    const total = opciones.length;
    if (evento.key === "ArrowDown") {
      evento.preventDefault?.();
      if (entrada.getAttribute("aria-expanded") !== "true") abrirOpciones();
      else if (total > 0) marcarActiva((activa + 1) % total);
    } else if (evento.key === "ArrowUp") {
      evento.preventDefault?.();
      if (total > 0) marcarActiva(activa <= 0 ? total - 1 : activa - 1);
    } else if (evento.key === "Enter") {
      evento.preventDefault?.();
      if (total > 0) elegir(activa >= 0 ? activa : 0);
    } else if (evento.key === "Escape" && entrada.getAttribute("aria-expanded") === "true") {
      // Escape cierra la lista sin llegar a cerrar la ficha (app.js mira `defaultPrevented`).
      evento.preventDefault?.();
      evento.stopPropagation?.();
      cerrarOpciones();
    }
  });

  // --- cinta ------------------------------------------------------------------------------
  // Una cinta por eje (historia #906): la del principal y, debajo, la de cada ramal o parte separada.
  const MINIMO_PX = 8;
  const UMBRAL_PX = 4;
  let cintas = []; // { pista, marcas, empalmes|null, largo, tramos: [{ nodo, boton|null, tramo }] }

  function anchoPista(pista) {
    const w = pista?.clientWidth;
    return typeof w === "number" && w > 0 ? w : 300;
  }

  // Coloca los tramos y las marcas en px con el ancho actual (al pintar y al cambiar de tamaño).
  function colocar() {
    for (const { pista, marcas, empalmes, largo, tramos } of cintas) {
      const ancho = anchoPista(pista);
      for (const { nodo, tramo } of tramos) {
        if (!nodo.style) continue;
        const caja = cajaDeTramo(tramo, largo, ancho, { minimo: MINIMO_PX, umbral: UMBRAL_PX });
        nodo.style.left = `${caja.x.toFixed(1)}px`;
        nodo.style.width = `${Math.max(caja.ancho, 0).toFixed(1)}px`;
        if (caja.ampliada) nodo.setAttribute("data-ampliado", "");
        else nodo.removeAttribute("data-ampliado");
      }
      for (const span of [...Array.from(marcas?.children ?? []), ...Array.from(empalmes?.children ?? [])]) {
        if (span.style) span.style.left = `${((Number(span.dataset.km) / largo) * 100).toFixed(2)}%`;
      }
    }
  }

  // Una cinta: `eje` = { longitudKm, tramos, empalmes }; `nombre` = su `aria-label`.
  function nodoCinta(eje, nombre) {
    const contenedor = crear("div", "pc-cinta");
    // Marcas de empalme (solo con los rótulos aprobados): el número del ramal que sale de aquí.
    let empalmes = null;
    if (eje.empalmes.length > 0) {
      empalmes = crear("div", "pc-cinta__empalmes");
      empalmes.setAttribute("aria-hidden", "true");
      for (const e of eje.empalmes) {
        const insignia = crear("span", "pc-cinta__insignia pc-cinta__insignia--empalme", String(e.n));
        insignia.dataset.km = String(e.km);
        empalmes.appendChild(insignia);
      }
      contenedor.appendChild(empalmes);
    }
    const pista = crear("ol", "pc-cinta__pista");
    pista.setAttribute("role", "list");
    pista.setAttribute("aria-label", nombre);
    const dibujados = [];
    for (const tramo of eje.tramos) {
      const li = crear("li", `pc-cinta__tramo pc-cinta__tramo--${claseDeTramo(tramo)}`);
      const texto = textoDeTramo(tramo, textosCinta);
      let boton = null;
      if (tramo.tipo === "indicio") {
        boton = crear("button", "pc-cinta__boton");
        boton.setAttribute("type", "button");
        boton.setAttribute("data-id", tramo.ids[0]);
        boton.setAttribute("aria-pressed", String(tramo.ids.includes(seleccion)));
        boton.setAttribute("title", texto);
        boton.appendChild(crear("span", "pc-oculto", texto));
        boton.addEventListener("click", () => acciones.alAbrirIndicio?.(tramo.ids[0]));
        if (tramo.muyCorto) li.setAttribute("data-muy-corto", "");
        li.appendChild(boton);
      } else {
        li.appendChild(crear("span", "pc-oculto", texto));
      }
      pista.appendChild(li);
      dibujados.push({ nodo: li, boton, tramo });
    }
    contenedor.appendChild(pista);
    const marcas = crear("div", "pc-cinta__marcas");
    marcas.setAttribute("aria-hidden", "true");
    for (const m of marcasKm(eje.longitudKm)) {
      const texto = m.final ? `${kmLegible(m.km)} km` : Number.isInteger(m.km) ? String(m.km) : kmLegible(m.km);
      const span = crear("span", m.final ? "pc-cinta__marca pc-cinta__marca--final" : "pc-cinta__marca", texto);
      span.dataset.km = String(m.km);
      marcas.appendChild(span);
    }
    contenedor.appendChild(marcas);
    cintas.push({ pista, marcas, empalmes, largo: eje.longitudKm, tramos: dibujados });
    return contenedor;
  }

  // La cinta de un eje secundario: su rótulo aprobado («Ramal 1 · sale del km 2,1») con el número
  // en una insignia (la misma que marca el empalme en la cinta de la que sale) y su propia cinta.
  function nodoEjeSecundario(eje) {
    const rotulo = rotuloDeEje(eje, textos);
    const bloque = crear("div", `pc-cinta-eje pc-cinta-eje--${eje.tipo}`);
    const titulo = crear("p", "pc-cinta-eje__rotulo");
    const insignia = crear("span", "pc-cinta__insignia", String(eje.n));
    insignia.setAttribute("aria-hidden", "true");
    titulo.appendChild(insignia);
    titulo.appendChild(crear("span", "", rotulo));
    bloque.appendChild(titulo);
    bloque.appendChild(nodoCinta(eje, rotulo));
    return bloque;
  }

  // #1156: lo de fuera de la zona analizada solo se distingue con su texto aprobado.
  function claseDeTramo(tramo) {
    if (tramo.tipo === "indicio") return "indicio";
    return tramo.tipo === "fuera" && typeof textos.fuera === "string" ? "fuera" : "sin";
  }

  // Solo las claves de lo que se pinta (#1156): `clases`, las de los tramos de todas las cintas.
  function nodoLeyenda(clases) {
    const ul = crear("ul", "pc-cinta__leyenda");
    ul.setAttribute("aria-hidden", "true"); // cada tramo ya lleva su texto en la lista
    const claves = [
      ["indicio", textos.indicio],
      ["sin", textosCinta.sinIndicio],
      ["fuera", textos.fuera],
    ].filter(([clase]) => clases.has(clase));
    for (const [clase, texto] of claves) {
      const li = crear("li", "pc-cinta__clave");
      li.appendChild(crear("span", `pc-cinta__muestra pc-cinta__muestra--${clase}`));
      li.appendChild(crear("span", "", texto));
      ul.appendChild(li);
    }
    return ul;
  }

  // La nota fija («Esto no dice si se puede o no pasar…») siempre a la vista; el aviso de km
  // orientativos, debajo: abierto en escritorio y plegado tras la nota en el móvil, para no comerse
  // el mapa (el mismo aviso va en la ficha de cada tramo).
  function nodoNota() {
    const detalles = crear("details", "pc-cinta__notas");
    const resumen = crear("summary", "pc-cinta__nota", textos.nota);
    detalles.appendChild(resumen);
    detalles.appendChild(crear("p", "pc-cinta__aviso", textos.avisoKm));
    if (globalThis.matchMedia?.("(min-width: 900px)").matches !== false) detalles.setAttribute("open", "");
    return detalles;
  }

  function nodoSinSituar(elegida) {
    const bloque = crear("div", "pc-ruta__sin-situar");
    const n = elegida.sinSituar.length;
    const titulo = n === 1 ? textos.sinSituarUno : String(textos.sinSituar).replaceAll("{n}", String(n));
    bloque.appendChild(crear("p", "pc-ruta__sin-situar-texto", titulo));
    const ul = crear("ul", "pc-ruta__sin-situar-lista");
    for (const s of elegida.sinSituar) {
      const li = crear("li", "");
      const boton = crear("button", "pc-boton pc-boton--texto", s.rotulo ?? textos.indicio);
      boton.setAttribute("type", "button");
      boton.addEventListener("click", () => acciones.alAbrirIndicio?.(s.id));
      li.appendChild(boton);
      ul.appendChild(li);
    }
    bloque.appendChild(ul);
    return bloque;
  }

  // #1147: botones de la vía; `botonFicha` se guarda para devolverle el foco al cerrar la ficha.
  let botonFicha = null;
  function boton(clase, texto, alPulsar) {
    const b = crear("button", `pc-boton ${clase}`, texto);
    b.setAttribute("type", "button");
    b.addEventListener("click", alPulsar);
    return b;
  }

  function nodoAcciones() {
    const fila = crear("div", "pc-ruta__acciones");
    // Mientras se sigue la posición ya se sigue esta vía: parar es cosa de «Dejar de seguir».
    if (modelo.seguimiento?.activo !== true) {
      const seguir = boton("pc-ruta__seguir", textos.seguir, () => acciones.alSeguirVia?.());
      if (modelo.seguimiento?.disponible === false) seguir.setAttribute("disabled", "");
      fila.appendChild(seguir);
    }
    botonFicha = boton("pc-ruta__ficha", textos.verFicha, () => acciones.alVerFichaVia?.(origenFicha()));
    fila.appendChild(botonFicha);
    return fila;
  }

  // #1150: dónde empieza y acaba el trazado. Cada botón lleva el mapa a ese extremo.
  function nodoExtremos(extremos) {
    const bloque = crear("div", "pc-ruta__extremos");
    bloque.appendChild(crear("p", "pc-ruta__extremos-titulo", textos.km.extremosTitulo));
    const fila = crear("div", "pc-ruta__extremos-botones");
    extremos.forEach((e, i) => fila.appendChild(boton("pc-ruta__extremo", e.boton, () => {
      raiz.setAttribute("data-extremo", ""); // móvil: se recoge la ayuda para que se vea el extremo
      cuerpo.scrollTop = 0;
      acciones.alIrExtremo?.(i);
    })));
    bloque.appendChild(fila);
    return bloque;
  }

  // #1151: con qué otras vías se cruza o se junta, por km. Un desplegable (no un `div`: lección de
  // #1150) para no quitar mapa en el móvil; cada entrada centra el mapa en el punto o elige la otra vía.
  // Al repintar se conserva si estaba abierto (se lee del desplegable anterior, no de su evento).
  let bloqueContactos = null;
  function nodoContactos(contactos) {
    const t = textos.contactos;
    const abierto = bloqueContactos?.open === true;
    bloqueContactos = null;
    if (contactos.length === 0) return crear("p", "pc-ruta__contactos pc-ruta__contactos-ninguno", t.ninguno);
    const bloque = crear("details", "pc-ruta__contactos");
    if (abierto) {
      bloque.setAttribute("open", "");
      bloque.open = true;
    }
    bloqueContactos = bloque;
    bloque.appendChild(crear("summary", "pc-ruta__contactos-titulo", `${t.titulo} (${contactos.length})`));
    // El aviso va antes de la lista, para que se lea aunque la lista sea larga.
    bloque.appendChild(crear("p", "pc-ruta__contactos-aviso", t.aviso));
    const lista = crear("ul", "pc-ruta__contactos-lista");
    contactos.forEach((c, i) => {
      const item = crear("li", "pc-ruta__contacto");
      const rotulo = crear("p", "pc-ruta__contacto-texto", c.texto);
      if (c.fuera) rotulo.appendChild(crear("span", "pc-ruta__contacto-fuera", ` · ${c.fuera}`));
      item.appendChild(rotulo);
      const ver = boton("pc-boton--texto pc-ruta__contacto-ver", t.verEnMapa, () => {
        raiz.setAttribute("data-extremo", ""); // móvil: como con los extremos, queda mapa a la vista
        acciones.alIrContacto?.(i);
      });
      ver.setAttribute("aria-label", `${t.verEnMapa}: ${c.texto}`);
      const fila = crear("p", "pc-ruta__contacto-acciones");
      fila.appendChild(ver);
      // Solo si la otra vía se puede elegir en Recorre (no las que solo tienen astillas en el ámbito).
      if (c.elegible !== false) {
        fila.appendChild(boton("pc-boton--texto pc-ruta__contacto-elegir", String(t.elegir).replaceAll("{nombre}", c.nombre), () => acciones.alElegirContacto?.(i)));
      }
      item.appendChild(fila);
      lista.appendChild(item);
    });
    bloque.appendChild(lista);
    return bloque;
  }

  function nodoCercana(cercana) {
    const bloque = crear("div", "pc-ruta__cercana");
    bloque.appendChild(crear("p", "pc-ruta__cercana-texto", String(textos.cercana).replaceAll("{nombre}", cercana.nombre)));
    bloque.appendChild(boton("pc-ruta__seguir", textos.recorrerCercana, () => acciones.alRecorrerCercana?.(cercana.id)));
    return bloque;
  }

  function pintarVia() {
    const elegida = modelo?.elegida ?? null;
    // #1156: casi sin analizar, lo gris es «sin marcas en la parte que hemos podido mirar».
    const poco = typeof elegida?.pocoAnalizada === "string" && typeof textos.pocoAnalizada?.sinMarcas === "string";
    textosCinta = poco ? { ...textos, sinIndicio: textos.pocoAnalizada.sinMarcas } : textos;
    cintas = [];
    botonFicha = null;
    if (elegida === null) {
      const cercana = modelo?.cercana && textos.recorrerCercana ? modelo.cercana : null;
      cuerpo.replaceChildren(...(cercana === null ? [] : [nodoCercana(cercana)]));
      if (cercana === null) cuerpo.setAttribute("hidden", "");
      else cuerpo.removeAttribute("hidden");
      return;
    }
    // El nombre de la vía va en el propio campo (encima de la cinta); aquí, tipo, municipios y km.
    const nodos = [];
    const km = elegida.longitudKm === null ? "" : `${kmLegible(elegida.longitudKm)} km`;
    nodos.push(crear("p", "pc-ruta__meta", [elegida.tipo, elegida.municipios.join(", "), km].filter((x) => x !== "").join(" · ")));
    if (textos.seguir) nodos.push(nodoAcciones());
    if (textos.km && modelo.extremos?.length === 2) nodos.push(nodoExtremos(modelo.extremos));
    if (textos.contactos && Array.isArray(modelo.contactos)) nodos.push(nodoContactos(modelo.contactos));
    // Historia #1147: apagado «Estado de los caminos» no hay cinta (una barra lisa no dice nada), solo
    // cómo ver los tramos por comprobar.
    if (modelo.apagado === true) {
      nodos.push(crear("p", "pc-ruta__estado pc-ruta__como", textos.apagado));
    } else if (elegida.sinEje) {
      nodos.push(crear("p", "pc-ruta__estado", textos.sinEje));
    } else if (elegida.error) {
      nodos.push(crear("p", "pc-ruta__estado", textos.error));
    } else if (elegida.cargando) {
      nodos.push(crear("p", "pc-ruta__estado", textos.cargando));
    } else if (!elegida.ocultarCinta) {
      const secundarios = Array.isArray(elegida.secundarios) ? elegida.secundarios : [];
      if (poco) nodos.push(crear("p", "pc-ruta__estado pc-ruta__poco", elegida.pocoAnalizada));
      nodos.push(nodoCinta({ longitudKm: elegida.longitudKm, tramos: elegida.tramos, empalmes: elegida.empalmes ?? [] }, elegida.nombre));
      for (const eje of secundarios) nodos.push(nodoEjeSecundario(eje));
      const ejes = [elegida, ...secundarios];
      nodos.push(nodoLeyenda(new Set(ejes.flatMap((e) => e.tramos.map(claseDeTramo)))));
      if (elegida.sinSituar.length > 0) nodos.push(nodoSinSituar(elegida));
      if (modelo.conRevisados === true) nodos.push(crear("p", "pc-ruta__estado", textos.revisados));
      nodos.push(nodoNota());
    }
    cuerpo.replaceChildren(...nodos);
    cuerpo.removeAttribute("hidden");
    colocar();
  }

  const firmaDe = (m) =>
    JSON.stringify([
      m.lista.map((v) => v.id),
      m.apagado === true,
      m.conRevisados === true,
      m.seguimiento?.activo === true,
      m.seguimiento?.disponible !== false,
      m.cercana,
      m.extremos?.map((e) => e.boton),
      m.contactos?.map((c) => [c.texto, c.fuera, c.nombre, c.elegible]) ?? null,
      m.elegida && [m.elegida.id, m.elegida.sinEje, m.elegida.cargando, m.elegida.error, m.elegida.ocultarCinta, m.elegida.tramos, m.elegida.sinSituar, m.elegida.empalmes, m.elegida.secundarios, m.elegida.pocoAnalizada],
    ]);

  // `null` oculta la tarjeta (otro modo). Si nada ha cambiado no se repinta (el foco no se pierde).
  function poner(nuevo) {
    if (nuevo === null) {
      modelo = null;
      firma = null;
      cerrarOpciones();
      raiz.setAttribute("hidden", "");
      documento.body?.removeAttribute?.("data-ruta");
      return;
    }
    raiz.removeAttribute("hidden");
    const nueva = firmaDe(nuevo);
    const cambiaVia = (modelo?.elegida?.id ?? null) !== (nuevo.elegida?.id ?? null);
    modelo = nuevo;
    seleccion = nuevo.seleccion ?? null;
    documento.body?.setAttribute?.("data-ruta", nuevo.elegida ? "via" : "selector");
    if (cambiaVia) {
      raiz.removeAttribute("data-extremo");
      bloqueContactos = null;
    }
    if (cambiaVia && documento.activeElement !== entrada) entrada.value = nuevo.elegida?.nombre ?? "";
    if (nueva === firma) {
      marcar(seleccion);
      return;
    }
    firma = nueva;
    pintarVia();
  }

  // Marca en la cinta el tramo cuya ficha está abierta (id del mapa) o ninguno con `null`.
  function marcar(id) {
    seleccion = id ?? null;
    for (const { tramos } of cintas) {
      for (const { boton, tramo } of tramos) {
        if (boton) boton.setAttribute("aria-pressed", String(seleccion !== null && tramo.ids.includes(seleccion)));
      }
    }
  }

  // El ancho de la cinta cambia con la ventana y con el panel: se recolocan los tramos.
  const Observador = globalThis.ResizeObserver;
  if (typeof Observador === "function") new Observador(() => colocar()).observe(raiz);

  // A quién devolver el foco al cerrar la ficha abierta desde la tarjeta (aunque se haya rehecho).
  const origenFicha = () => ({ focus: (opciones) => botonFicha?.focus?.(opciones) });

  // #1147 (accesibilidad): tras «Recorrer esta vía» el botón desaparece; el foco pasa a la tarjeta.
  const enfocarVia = () => botonFicha?.focus?.({ preventScroll: true });

  return { poner, marcar, colocar, enfocarVia };
}
