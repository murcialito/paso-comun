// Documento falso de los tests de la ficha (historia #394), basado en el de
// tests/site/visor.test.mjs y ampliado con lo que usa la ficha (lecciones de #178 y #185).
// Lanza en innerHTML, outerHTML, insertAdjacentHTML y en un atributo `style`: la ficha solo
// construye nodos con textContent y no pone estilos en línea (CA11).

export class ElementoFalso {
  constructor(tag, espacio = null) {
    this.tagName = tag;
    this.espacio = espacio;
    this.children = [];
    this.texto = "";
    this.className = "";
    this.atributos = {};
    this.oyentes = {};
    this._checked = undefined;
  }
  set textContent(valor) {
    this.texto = String(valor);
    this.children = [];
  }
  get textContent() {
    return this.texto + this.children.map((c) => c.textContent).join("");
  }
  set innerHTML(_valor) {
    throw new Error("innerHTML prohibido en la ficha");
  }
  set outerHTML(_valor) {
    throw new Error("outerHTML prohibido en la ficha");
  }
  insertAdjacentHTML() {
    throw new Error("insertAdjacentHTML prohibido en la ficha");
  }
  setAttribute(nombre, valor) {
    if (String(nombre).toLowerCase() === "style") throw new Error("atributo style prohibido en la ficha");
    if (/^on/i.test(nombre)) throw new Error("manejadores en atributos prohibidos en la ficha");
    this.atributos[nombre] = String(valor);
  }
  getAttribute(nombre) {
    return Object.hasOwn(this.atributos, nombre) ? this.atributos[nombre] : null;
  }
  hasAttribute(nombre) {
    return Object.hasOwn(this.atributos, nombre);
  }
  removeAttribute(nombre) {
    delete this.atributos[nombre];
  }
  get checked() {
    return this._checked ?? this.hasAttribute("checked");
  }
  set checked(valor) {
    this._checked = Boolean(valor);
  }
  addEventListener(tipo, f) {
    (this.oyentes[tipo] ??= []).push(f);
  }
  disparar(tipo) {
    for (const f of this.oyentes[tipo] ?? []) f({ type: tipo, target: this });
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

export function documentoFalso(ids = ["ficha", "lista"]) {
  const elementos = {};
  for (const id of ids) elementos[id] = new ElementoFalso("main");
  return {
    elementos,
    getElementById: (id) => elementos[id] ?? null,
    createElement: (tag) => new ElementoFalso(tag),
    createElementNS: (ns, tag) => new ElementoFalso(tag, ns),
  };
}

// Todos los descendientes de `nodo` (sin él), en orden de documento.
export function todos(nodo) {
  return nodo.children.flatMap((h) => [h, ...todos(h)]);
}

export const clases = (nodo) => String(nodo.className ?? "").split(/\s+/).filter(Boolean);

export function porClase(nodo, clase) {
  return todos(nodo).filter((n) => clases(n).includes(clase) || (n.getAttribute?.("class") ?? "").split(/\s+/).includes(clase));
}

export const porEtiqueta = (nodo, tag) => todos(nodo).filter((n) => n.tagName === tag);

export function seccion(nodo, id) {
  return todos(nodo).find((n) => n.getAttribute?.("data-seccion") === id) ?? null;
}
