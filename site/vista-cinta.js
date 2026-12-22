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
  const { cajaDeTramo, marcasKm, textoDeTramo, kmLegible } = logica;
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
  const MINIMO_PX = 8;
  const UMBRAL_PX = 4;
  let pista = null;
  let marcasNodo = null;
  let tramosDibujados = []; // { nodo, boton|null, tramo }

  function anchoPista() {
    const w = pista?.clientWidth;
    return typeof w === "number" && w > 0 ? w : 300;
  }

  // Coloca los tramos y las marcas en px con el ancho actual (al pintar y al cambiar de tamaño).
  function colocar() {
    if (pista === null || !modelo?.elegida || modelo.elegida.longitudKm === null) return;
    const largo = modelo.elegida.longitudKm;
    const ancho = anchoPista();
    for (const { nodo, tramo } of tramosDibujados) {
      if (!nodo.style) continue;
      const caja = cajaDeTramo(tramo, largo, ancho, { minimo: MINIMO_PX, umbral: UMBRAL_PX });
      nodo.style.left = `${caja.x.toFixed(1)}px`;
      nodo.style.width = `${Math.max(caja.ancho, 0).toFixed(1)}px`;
      if (caja.ampliada) nodo.setAttribute("data-ampliado", "");
      else nodo.removeAttribute("data-ampliado");
    }
    for (const span of Array.from(marcasNodo?.children ?? [])) {
      if (span.style) span.style.left = `${((Number(span.dataset.km) / largo) * 100).toFixed(2)}%`;
    }
  }

  function nodoCinta(elegida) {
    const contenedor = crear("div", "pc-cinta");
    pista = crear("ol", "pc-cinta__pista");
    pista.setAttribute("role", "list");
    pista.setAttribute("aria-label", elegida.nombre);
    tramosDibujados = [];
    for (const tramo of elegida.tramos) {
      const li = crear("li", `pc-cinta__tramo pc-cinta__tramo--${tramo.tipo === "indicio" ? "indicio" : "sin"}`);
      const texto = textoDeTramo(tramo, textos);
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
      tramosDibujados.push({ nodo: li, boton, tramo });
    }
    contenedor.appendChild(pista);
    const marcas = crear("div", "pc-cinta__marcas");
    marcas.setAttribute("aria-hidden", "true");
    for (const m of marcasKm(elegida.longitudKm)) {
      const texto = m.final ? `${kmLegible(m.km)} km` : Number.isInteger(m.km) ? String(m.km) : kmLegible(m.km);
      const span = crear("span", m.final ? "pc-cinta__marca pc-cinta__marca--final" : "pc-cinta__marca", texto);
      span.dataset.km = String(m.km);
      marcas.appendChild(span);
    }
    contenedor.appendChild(marcas);
    marcasNodo = marcas;
    return contenedor;
  }

  // Sin ningún indicio en la cinta, solo la clave gris (la cinta es toda gris).
  function nodoLeyenda(conIndicios) {
    const ul = crear("ul", "pc-cinta__leyenda");
    ul.setAttribute("aria-hidden", "true"); // cada tramo ya lleva su texto en la lista
    const claves = [
      ["indicio", textos.indicio],
      ["sin", textos.sinIndicio],
    ].filter(([clase]) => conIndicios || clase === "sin");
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

  function pintarVia() {
    const elegida = modelo?.elegida ?? null;
    pista = null;
    marcasNodo = null;
    tramosDibujados = [];
    if (elegida === null) {
      cuerpo.replaceChildren();
      cuerpo.setAttribute("hidden", "");
      return;
    }
    // El nombre de la vía va en el propio campo (encima de la cinta); aquí, tipo, municipios y km.
    const nodos = [];
    const km = elegida.longitudKm === null ? "" : `${kmLegible(elegida.longitudKm)} km`;
    nodos.push(crear("p", "pc-ruta__meta", [elegida.tipo, elegida.municipios.join(", "), km].filter((x) => x !== "").join(" · ")));
    if (elegida.sinEje) {
      nodos.push(crear("p", "pc-ruta__estado", textos.sinEje));
    } else if (elegida.error) {
      nodos.push(crear("p", "pc-ruta__estado", textos.error));
    } else if (elegida.cargando) {
      nodos.push(crear("p", "pc-ruta__estado", textos.cargando));
    } else if (!elegida.ocultarCinta) {
      nodos.push(nodoCinta(elegida));
      nodos.push(nodoLeyenda(elegida.tramos.some((t) => t.tipo === "indicio")));
      if (elegida.sinSituar.length > 0) nodos.push(nodoSinSituar(elegida));
      nodos.push(nodoNota());
    }
    cuerpo.replaceChildren(...nodos);
    cuerpo.removeAttribute("hidden");
    colocar();
  }

  const firmaDe = (m) =>
    JSON.stringify([
      m.lista.map((v) => v.id),
      m.elegida && [m.elegida.id, m.elegida.sinEje, m.elegida.cargando, m.elegida.error, m.elegida.ocultarCinta, m.elegida.tramos, m.elegida.sinSituar],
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
    for (const { boton, tramo } of tramosDibujados) {
      if (boton) boton.setAttribute("aria-pressed", String(seleccion !== null && tramo.ids.includes(seleccion)));
    }
  }

  // El ancho de la cinta cambia con la ventana y con el panel: se recolocan los tramos.
  const Observador = globalThis.ResizeObserver;
  if (typeof Observador === "function") new Observador(() => colocar()).observe(raiz);

  return { poner, marcar, colocar };
}
