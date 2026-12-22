// Vista de los cruces con infraestructura (historia #747, hija de #737). Solo createElement y
// textContent; el `documento` se inyecta. `textos` es `TEXTOS_CRUCES`; `enlacesTextos`, los textos
// de los enlaces externos ya aprobados o `null` (sin ellos no hay enlaces). Ningún mensaje repite un
// valor leído.

import { pintarEnlacesExternos } from "./vista-enlaces-externos.js";

export function crearVistaCruces(documento, textos, enlacesTextos = null, textosOrigen = null) {
  // Con `textosOrigen` (red del IGN encendida, #852) los cruces `red_ign` llevan su rótulo y su
  // nota; los de planeamiento no cambian de nodo. Sin él no hay cruces `red_ign` que pintar.
  const esRedIgn = (c) => textosOrigen !== null && c.origen === "red_ign";
  function el(tag, clase = null, texto = null) {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null && texto !== undefined) nodo.textContent = String(texto);
    return nodo;
  }
  const hijos = (padre, ...nodos) => {
    for (const n of nodos) if (n) padre.appendChild(n);
    return padre;
  };

  function datosDeCruce(c) {
    const dl = el("dl", "pc-ficha-datos");
    hijos(dl, el("dt", null, textos.rotulo_via), el("dd", null, c.via ?? textos.sin_via));
    if (c.km !== null) hijos(dl, el("dt", null, textos.rotulo_km), el("dd", null, c.km));
    hijos(dl, el("dt", null, textos.rotulo_metros), el("dd", null, c.metros));
    return dl;
  }

  function bloqueCruce(c, { conNota }) {
    const bloque = el("div", "pc-ficha-bloque pc-cruce");
    bloque.setAttribute("data-cruce", c.indicio);
    if (esRedIgn(c)) bloque.appendChild(el("p", "pc-cruce__origen", textosOrigen.origen_red_ign));
    hijos(bloque, datosDeCruce(c));
    if (conNota) bloque.appendChild(el("p", "pc-ficha-nota", esRedIgn(c) ? textosOrigen.nota_red_ign : textos.nota));
    hijos(bloque, pintarEnlacesExternos(documento, c.enlaces, enlacesTextos));
    return bloque;
  }

  // Sección de la ficha del tramo: un bloque por cruce de su indicio, ya ordenados por km.
  function seccionFicha(cruces) {
    const s = el("section", "pc-ficha-seccion");
    s.setAttribute("data-seccion", "cruces");
    s.setAttribute("aria-labelledby", "titulo-cruces");
    const h = el("h2", "pc-ficha-seccion__titulo", textos.titulo);
    h.setAttribute("id", "titulo-cruces");
    hijos(s, h, el("p", null, textos.intro));
    for (const c of cruces) s.appendChild(bloqueCruce(c, { conNota: true }));
    return s;
  }

  // El mismo sitio con el error fijo, cuando el fichero de cruces no vale.
  function seccionError() {
    const s = el("section", "pc-ficha-seccion");
    s.setAttribute("data-seccion", "cruces");
    const aviso = el("p", "pc-ficha-error", textos.error_seccion);
    aviso.setAttribute("role", "alert");
    hijos(s, el("h2", "pc-ficha-seccion__titulo", textos.titulo), aviso);
    return s;
  }

  function filaDe(c, rotulos) {
    const tr = el("tr");
    tr.setAttribute("data-cruce", c.indicio);
    tr.setAttribute("data-retirado-entero", c.retiradoEntero ? "si" : "no");
    const celda = (nodo, i) => {
      nodo.setAttribute("data-etiqueta", rotulos[i]);
      return nodo;
    };
    const via = celda(el("th", null, c.via ?? textos.sin_via), 0);
    via.setAttribute("scope", "row");
    if (esRedIgn(c)) {
      via.appendChild(el("span", "pc-cruce__origen", textosOrigen.origen_red_ign));
      via.appendChild(el("span", "pc-ficha-nota", textosOrigen.nota_red_ign));
    }
    const km = celda(el("td", null, c.km ?? "—"), 1);
    const metros = celda(el("td", null, c.metros), 2);
    const tramos = celda(el("td"), 3);
    if (c.retiradoEntero) {
      tramos.appendChild(el("span", "pc-cruce__retirado", textos.retirado_entero));
    } else {
      for (const t of c.tramos) {
        const a = el("a", null, textos.ver_ficha);
        a.setAttribute("href", t.enlace);
        a.setAttribute("aria-label", `${textos.ver_ficha} ${t.tramo}`);
        hijos(tramos, hijos(el("p", "pc-ficha-celda"), a, el("span", "pc-ficha-mono pc-cola__id", ` ${t.tramo}`)));
      }
    }
    hijos(tr, via, km, metros, tramos);
    return tr;
  }

  // Los nodos de la página del municipio, a partir de `modeloCruces`.
  function pagina(modelo) {
    const titulo = el("h1", "pc-ficha-titulo", `${textos.pagina_titulo} · ${modelo.municipio} · ${modelo.nombreMunicipio}`);
    const nodos = [titulo, el("p", "pc-ficha-nota", textos.pagina_nota), el("p", "pc-ficha-nota", textos.nota)];
    if (modelo.cruces.length === 0) {
      nodos.push(el("p", "pc-ficha-sin-datos", textos.pagina_sin_cruces));
      return nodos;
    }
    const rotulos = [textos.rotulo_via, textos.rotulo_km, textos.rotulo_metros, textos.ver_ficha];
    const tabla = el("table", "pc-lista pc-cola");
    tabla.appendChild(el("caption", null, `${textos.pagina_titulo} · ${modelo.municipio}`));
    const fila = el("tr");
    for (const t of rotulos) {
      const th = el("th", null, t);
      th.setAttribute("scope", "col");
      fila.appendChild(th);
    }
    const cuerpo = el("tbody");
    for (const c of modelo.cruces) cuerpo.appendChild(filaDe(c, rotulos));
    hijos(tabla, hijos(el("thead"), fila), cuerpo);
    nodos.push(hijos(el("div", "pc-ficha-tabla"), tabla));
    return nodos;
  }

  function enlaceAIndicios() {
    const a = el("a", null, textos.volver_a_indicios);
    a.setAttribute("href", "/indicios");
    return hijos(el("p"), a);
  }

  function pintarPagina(raiz, avisoFijo, modelo) {
    raiz.replaceChildren(el("p", "pc-ficha-aviso", avisoFijo), ...pagina(modelo), enlaceAIndicios());
  }

  function pintarMensaje(raiz, avisoFijo, clase, texto) {
    const mensaje = el("p", clase, texto);
    if (clase === "pc-ficha-error") mensaje.setAttribute("role", "alert");
    raiz.replaceChildren(el("p", "pc-ficha-aviso", avisoFijo), mensaje, enlaceAIndicios());
  }

  return {
    seccionFicha,
    seccionError,
    pagina,
    pintarPagina,
    pintarError: (raiz, avisoFijo) => pintarMensaje(raiz, avisoFijo, "pc-ficha-error", textos.pagina_error),
    pintarCargando: (raiz, avisoFijo) => pintarMensaje(raiz, avisoFijo, "pc-ficha-cargando", textos.pagina_cargando),
    pintarSinCruces: (raiz, avisoFijo) => pintarMensaje(raiz, avisoFijo, "pc-ficha-sin-datos", textos.pagina_sin_cruces),
  };
}
