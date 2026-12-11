// Ayudas «?» del glosario (historia #760, CA14, ADR 0134 §4). Solo createElement y textContent;
// el `documento` se inyecta. Cada «?» es un botón con nombre accesible («Qué significa «…»»),
// `aria-expanded` y `aria-controls`, que despliega debajo la explicación llana. Sin `guia` (el
// interruptor `GUIA_VALIDADA` apagado) no se pinta nada: la ficha queda como antes.
//
//   crearGuia(documento, { glosario, textos, rotulos }) -> { ayuda(clave), ayudaRotulo(rotulo) }
//   (cada una devuelve un nodo o `null`).

// Contador de ids por documento: único dentro de la página y el mismo DOM en cada pintado.
const contadores = new WeakMap();

function siguienteId(documento, clave) {
  const n = (contadores.get(documento) ?? 0) + 1;
  contadores.set(documento, n);
  return `guia-${clave}-${n}`;
}

export function crearGuia(documento, guia) {
  if (!guia) return { ayuda: () => null, ayudaRotulo: () => null };
  const { glosario, textos, rotulos = new Map() } = guia;
  function ayuda(clave) {
    const entrada = glosario[clave];
    if (!entrada) return null;
    const id = siguienteId(documento, clave);
    const envoltorio = documento.createElement("span");
    envoltorio.className = "pc-guia";
    const boton = documento.createElement("button");
    boton.className = "pc-guia__boton";
    boton.setAttribute("type", "button");
    boton.setAttribute("aria-expanded", "false");
    boton.setAttribute("aria-controls", id);
    boton.setAttribute("aria-label", textos.que_significa.replace("{termino}", entrada.termino));
    boton.setAttribute("data-guia", clave);
    boton.textContent = "?";
    const texto = documento.createElement("span");
    texto.className = "pc-guia__texto";
    texto.setAttribute("id", id);
    texto.setAttribute("role", "note");
    texto.setAttribute("hidden", "");
    texto.textContent = entrada.texto;
    boton.addEventListener("click", () => {
      const abierta = boton.getAttribute("aria-expanded") === "true";
      boton.setAttribute("aria-expanded", abierta ? "false" : "true");
      if (abierta) texto.setAttribute("hidden", "");
      else texto.removeAttribute("hidden");
    });
    envoltorio.appendChild(boton);
    envoltorio.appendChild(texto);
    return envoltorio;
  }
  const ayudaRotulo = (rotulo) => (rotulos.has(rotulo) ? ayuda(rotulos.get(rotulo)) : null);
  return { ayuda, ayudaRotulo };
}

// Botón que pliega y despliega una franja (CA3): icono decorativo, nombre accesible, plegada al
// cargar. Devuelve `{ boton, panel }`; el panel lleva dentro lo que se le pase.
export function crearPlegable(documento, { id, rotulo, contenido }) {
  const boton = documento.createElement("button");
  boton.className = "pc-plegable__boton";
  boton.setAttribute("type", "button");
  boton.setAttribute("aria-expanded", "false");
  boton.setAttribute("aria-controls", id);
  boton.setAttribute("data-plegable", id);
  const icono = documento.createElement("span");
  icono.className = "pc-plegable__icono";
  icono.setAttribute("aria-hidden", "true");
  const texto = documento.createElement("span");
  texto.textContent = rotulo;
  boton.appendChild(icono);
  boton.appendChild(texto);
  const panel = documento.createElement("div");
  panel.className = "pc-plegable__panel";
  panel.setAttribute("id", id);
  panel.setAttribute("hidden", "");
  for (const n of contenido) if (n) panel.appendChild(n);
  boton.addEventListener("click", () => {
    const abierta = boton.getAttribute("aria-expanded") === "true";
    boton.setAttribute("aria-expanded", abierta ? "false" : "true");
    if (abierta) panel.setAttribute("hidden", "");
    else panel.removeAttribute("hidden");
  });
  return { boton, panel };
}
