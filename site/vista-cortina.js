// Tarjeta del modo Historia (historia #864, ADR 0161): selector del vuelo de la izquierda, tirador
// de la cortina y botón del reproductor de #862. Junto con vista.js, vista-cinta.js y app.js, de los
// pocos módulos que tocan el DOM; sin imports: recibe el `document`, la raíz (`#historia`, estática
// en index.html), los textos y la lógica pura de cortina.js por inyección. Todo texto que viene de
// datos entra con `textContent`, nunca como HTML.
//
// Accesibilidad: el orden del DOM es el de tabulación (selector, cortina, botón). La cortina es un
// `input[type=range]` nativo (flechas, Inicio, Fin, AvPág, RePág), con nombre accesible y valor en
// palabras («50 % con 1956-1957»). Se coloca sobre el mapa con CSS: su pulgar es el tirador y su
// pista ocupa lo que no tapan los paneles, así que pulsar en esa franja lleva allí la línea. El botón
// del reproductor sin tramo no se desactiva del todo (`aria-disabled`): sigue en el orden de
// tabulación y la pista dice por qué no hace nada.

export function crearVistaHistoria({ documento, raiz, textos, logica, acciones = {} }) {
  const { valorDeCortina } = logica;
  let modelo = null;
  let firmaVuelos = null;

  function crear(tag, clase, texto) {
    const e = documento.createElement(tag);
    if (clase) e.className = clase;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }

  // --- estructura fija (una vez) -------------------------------------------------------
  const titulo = crear("h2", "pc-historia__titulo", textos.titulo);
  titulo.setAttribute("id", "historia-titulo");
  const linea = crear("p", "pc-historia__linea");
  linea.setAttribute("id", "historia-linea");
  const estado = crear("p", "pc-historia__estado");
  estado.setAttribute("role", "status");
  // Historia #912: aviso de que el vuelo de la cortina no ha cargado; oculto salvo fallo.
  const avisoVuelo = crear("p", "pc-historia__aviso-vuelo");
  avisoVuelo.setAttribute("role", "status");
  avisoVuelo.setAttribute("hidden", "");

  const campo = crear("div", "pc-historia__campo");
  const etiqueta = crear("label", "pc-historia__etiqueta", textos.selector);
  etiqueta.setAttribute("for", "historia-vuelo");
  const selector = crear("select", "pc-historia__selector");
  selector.setAttribute("id", "historia-vuelo");
  campo.appendChild(etiqueta);
  campo.appendChild(selector);

  // Franja de la cortina: va en el DOM entre el selector y el botón (orden de tabulación) y el CSS
  // la saca sobre el mapa (`position: fixed`).
  const franja = crear("div", "pc-cortina");
  const deslizador = crear("input", "pc-cortina__control");
  deslizador.setAttribute("id", "historia-cortina");
  deslizador.setAttribute("type", "range");
  deslizador.setAttribute("min", "0");
  deslizador.setAttribute("max", "100");
  deslizador.setAttribute("step", "1");
  deslizador.setAttribute("aria-label", textos.cortina);
  deslizador.value = "50";
  // Rótulo del vuelo junto al tirador, del lado del vuelo: el mismo periodo que dice el selector
  // (dato, no texto nuevo). Para el lector ya está en el valor del deslizador.
  const rotulo = crear("span", "pc-cortina__vuelo");
  rotulo.setAttribute("aria-hidden", "true");
  franja.appendChild(rotulo);
  franja.appendChild(deslizador);

  const boton = crear("button", "pc-boton pc-historia__boton", textos.boton);
  boton.setAttribute("type", "button");
  boton.setAttribute("id", "historia-recorrido");
  const pista = crear("p", "pc-historia__pista");
  pista.setAttribute("id", "historia-pista");
  const aviso = crear("p", "pc-historia__aviso", textos.aviso);

  // Selector y botón se ven en una fila; la franja va entre los dos en el DOM (orden de tabulación),
  // pero fuera del flujo, sobre el mapa.
  const controles = crear("div", "pc-historia__controles");
  controles.appendChild(campo);
  controles.appendChild(franja);
  controles.appendChild(boton);
  raiz.replaceChildren(titulo, linea, estado, avisoVuelo, controles, pista, aviso);

  const porcentaje = () => Number(deslizador.value);
  function valorEnPalabras() {
    const periodo = modelo?.vuelo?.periodo;
    if (periodo) deslizador.setAttribute("aria-valuetext", valorDeCortina(textos, porcentaje(), periodo));
    else deslizador.removeAttribute("aria-valuetext");
  }
  function colocar() {
    franja.style.setProperty("--cortina-f", String(porcentaje() / 100));
  }

  // --- eventos ---------------------------------------------------------------------------
  selector.addEventListener("change", () => acciones.alElegirVuelo?.(selector.value));
  deslizador.addEventListener("input", () => {
    colocar();
    valorEnPalabras();
    acciones.alMoverCortina?.(porcentaje() / 100);
  });
  boton.addEventListener("click", () => {
    if (boton.getAttribute("aria-disabled") === "true") return;
    acciones.alVerRecorrido?.();
  });

  function ponerVuelos(vuelos, elegido) {
    const firma = vuelos.map((v) => v.periodo).join("|");
    if (firma !== firmaVuelos) {
      firmaVuelos = firma;
      selector.replaceChildren(
        ...vuelos.map((v) => {
          const opcion = crear("option", undefined, v.periodo);
          opcion.value = v.periodo;
          return opcion;
        }),
      );
    }
    if (elegido) selector.value = elegido;
  }

  // `nuevo`: el modelo de `modeloCortina` o `null` (otro modo: la tarjeta y la franja se ocultan).
  function poner(nuevo) {
    modelo = nuevo;
    if (nuevo === null) {
      raiz.setAttribute("hidden", "");
      documento.body?.removeAttribute?.("data-cortina");
      return;
    }
    raiz.removeAttribute("hidden");
    documento.body?.setAttribute?.("data-cortina", nuevo.estado);
    const lista = nuevo.estado === "lista";
    estado.textContent = nuevo.mensaje ?? "";
    estado.toggleAttribute("hidden", !nuevo.mensaje);
    linea.textContent = nuevo.linea ?? "";
    linea.toggleAttribute("hidden", !lista);
    ponerVuelos(nuevo.vuelos, nuevo.vuelo?.periodo);
    campo.toggleAttribute("hidden", nuevo.vuelos.length === 0);
    franja.toggleAttribute("hidden", !lista);
    rotulo.textContent = lista ? nuevo.vuelo.periodo : "";
    if (lista) {
      colocar();
      valorEnPalabras();
    }
    boton.setAttribute("aria-disabled", String(!nuevo.boton.activo));
    pista.textContent = nuevo.boton.pista ?? "";
    pista.toggleAttribute("hidden", !nuevo.boton.pista);
    if (nuevo.boton.pista) boton.setAttribute("aria-describedby", "historia-pista");
    else boton.removeAttribute("aria-describedby");
  }

  // `texto`: el aviso de fallo del vuelo, o `null` para ocultarlo.
  function avisarVuelo(texto) {
    avisoVuelo.textContent = typeof texto === "string" ? texto : "";
    avisoVuelo.toggleAttribute("hidden", typeof texto !== "string");
  }

  return { poner, avisarVuelo, fraccion: () => porcentaje() / 100 };
}
