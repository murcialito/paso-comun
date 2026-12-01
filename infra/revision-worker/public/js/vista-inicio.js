// Vista de la lista provisional de tramos (historia #394, ADR 0086). Solo createElement y
// textContent; el `documento` se inyecta. #396 la sustituye por la cola con estados y decisiones.

export function crearVistaInicio(documento, textos) {
  function el(tag, clase = null, texto = null) {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null && texto !== undefined) nodo.textContent = String(texto);
    return nodo;
  }

  function celda(tag, texto, clase = null) {
    return el(tag, clase, texto);
  }

  // `modelo` es el de `modeloInicio`, o `null` si el índice falta o no vale.
  function seccionMunicipio(municipio, modelo) {
    const s = el("section", "pc-ficha-seccion");
    s.setAttribute("data-municipio", municipio);
    s.appendChild(el("h2", "pc-ficha-seccion__titulo", `${textos.municipio} ${municipio}`));
    if (modelo === null || modelo.filas.length === 0) {
      s.appendChild(el("p", "pc-ficha-sin-datos", textos.errorLista));
      return s;
    }
    const contenedor = el("div", "pc-ficha-tabla");
    const tabla = el("table", "pc-lista");
    tabla.appendChild(el("caption", null, `${textos.listaTitulo} · ${municipio}`));
    const cabeza = el("thead");
    const fila = el("tr");
    for (const t of [textos.candidato, textos.puntuacion, textos.confianza, textos.longitud, textos.condiciones]) {
      const th = celda("th", t);
      th.setAttribute("scope", "col");
      fila.appendChild(th);
    }
    cabeza.appendChild(fila);
    const cuerpo = el("tbody");
    for (const f of modelo.filas) {
      const tr = el("tr");
      const th = el("th");
      th.setAttribute("scope", "row");
      const enlace = el("a", "pc-ficha-mono", f.candidato);
      enlace.setAttribute("href", f.enlace);
      th.appendChild(enlace);
      tr.appendChild(th);
      tr.appendChild(celda("td", f.prioridad));
      tr.appendChild(celda("td", f.confianza));
      tr.appendChild(celda("td", f.longitud));
      tr.appendChild(celda("td", f.condiciones));
      cuerpo.appendChild(tr);
    }
    tabla.appendChild(cabeza);
    tabla.appendChild(cuerpo);
    contenedor.appendChild(tabla);
    s.appendChild(contenedor);
    return s;
  }

  // `municipios`: [{ municipio, modelo | null }].
  function pintarLista(raiz, municipios) {
    raiz.replaceChildren(
      el("p", "pc-ficha-aviso", textos.aviso),
      el("h1", "pc-ficha-titulo", textos.listaTitulo),
      el("p", "pc-ficha-nota", textos.listaNota),
      ...municipios.map(({ municipio, modelo }) => seccionMunicipio(municipio, modelo)),
    );
  }

  return { pintarLista };
}
