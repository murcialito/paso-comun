// Vista de la cola de los indicios de franja (historia #774, ADR 0135 §5). Solo createElement y
// textContent; el `documento` se inyecta. El estado de cada franja sale con texto, no solo con
// color. Los textos propios de las franjas llegan en `nuevos` (`TEXTOS_FRANJAS`); los compartidos
// con los candidatos, en `textos`.

export function crearVistaColaFranjas(documento, textos, nuevos) {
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

  function resumen(modelo) {
    const lista = el("ul", "pc-cola-resumen");
    lista.setAttribute("aria-label", textos.resumenTitulo);
    for (const r of modelo.resumen) {
      const li = el("li", `pc-cola-resumen__estado pc-estado pc-estado--${r.estado}`);
      li.setAttribute("data-estado", r.estado);
      hijos(li, el("strong", null, String(r.n)), el("span", null, ` ${textos.estadosCortos[r.estado]}`));
      lista.appendChild(li);
    }
    return lista;
  }

  // Casillas de filtro: «solo pendientes» y «solo a revisar de nuevo» (filas «caducada»).
  function filtros(filas, id) {
    const contenedor = el("div", "pc-cola-filtros");
    const cajas = [];
    const aplicar = () => {
      const activos = cajas.filter((c) => c.caja.checked).map((c) => c.pasa);
      for (const fila of filas) {
        if (activos.length > 0 && !activos.some((pasa) => pasa(fila))) fila.nodo.setAttribute("hidden", "");
        else fila.nodo.removeAttribute("hidden");
      }
    };
    for (const [pasa, sufijo, texto] of [
      [(f) => f.estado === "pendiente", "", textos.soloPendientes],
      [(f) => f.estado === "caducada", "-revisar", textos.soloRevisar],
    ]) {
      const etiqueta = el("label", "pc-ficha-opcion");
      const caja = el("input");
      caja.setAttribute("type", "checkbox");
      caja.setAttribute("id", id + sufijo);
      hijos(etiqueta, caja, el("span", null, texto));
      caja.addEventListener("change", () => {
        if (caja.checked) for (const c of cajas) if (c.caja !== caja) c.caja.checked = false;
        aplicar();
      });
      cajas.push({ caja, pasa });
      contenedor.appendChild(etiqueta);
    }
    return contenedor;
  }

  const celda = (nodo, rotulos, i) => {
    nodo.setAttribute("data-etiqueta", rotulos[i]);
    return nodo;
  };

  function filaDe(f, rotulos) {
    const tr = el("tr");
    tr.setAttribute("data-estado", f.estado ?? "sin_datos");
    tr.appendChild(celda(el("td", "pc-cola__pos", f.posicion), rotulos, 0));
    const th = celda(el("th"), rotulos, 1);
    th.setAttribute("scope", "row");
    const enlace = el("a", null, f.nombre);
    enlace.setAttribute("href", f.enlace);
    enlace.setAttribute("aria-label", `${textos.verFicha} ${f.franja}`);
    hijos(th, enlace, el("span", "pc-ficha-mono pc-cola__id", ` ${f.franja}`));
    if (f.origen === "retirado") {
      // Marca de origen y motivo del índice (#784): nada de esto sale en las franjas.
      tr.setAttribute("data-origen", f.origen);
      const marca = el("div", "pc-estado pc-cola__origen", f.origenTexto);
      marca.setAttribute("data-origen-marca", "");
      const motivo = el("div", "pc-ficha-nota pc-cola__motivo", f.motivo);
      motivo.setAttribute("data-motivo-retirada", "");
      hijos(th, marca, motivo);
    }
    tr.appendChild(th);
    tr.appendChild(celda(el("td", null, f.senalTexto), rotulos, 2));
    tr.appendChild(celda(el("td", null, f.confianza), rotulos, 3));
    tr.appendChild(celda(el("td", null, f.afectada), rotulos, 4));
    const celdaEstado = celda(el("td"), rotulos, 5);
    celdaEstado.appendChild(el("span", `pc-estado pc-estado--${f.estado ?? "sin_datos"}`, f.estadoTexto));
    tr.appendChild(celdaEstado);
    return tr;
  }

  // `modelo` es el de `modeloColaFranjas`, o `null` si el índice falta o no vale. `ficha` es el
  // municipio del ámbito (`{ ine, nombre }`).
  function seccionMunicipio(ficha, modelo) {
    const s = el("section", "pc-ficha-seccion");
    s.setAttribute("data-municipio", ficha.ine);
    s.appendChild(el("h2", "pc-ficha-seccion__titulo", `${textos.municipio} ${ficha.ine} · ${ficha.nombre}`));
    if (modelo === null || modelo.filas.length === 0) {
      s.appendChild(el("p", "pc-ficha-sin-datos", nuevos.sin_paquetes));
      return s;
    }
    if (modelo.decisionesDisponibles) {
      s.appendChild(resumen(modelo));
      if (modelo.huerfanas > 0) {
        const aviso = el("p", "pc-ficha-nota", textos.avisoHuerfanas.replace("{n}", String(modelo.huerfanas)));
        aviso.setAttribute("data-huerfanas", String(modelo.huerfanas));
        s.appendChild(aviso);
      }
    } else {
      const aviso = el("p", "pc-ficha-error", textos.errorDecisiones);
      aviso.setAttribute("role", "alert");
      s.appendChild(aviso);
    }
    if (modelo.hayRetirados) s.appendChild(el("p", "pc-ficha-nota", nuevos.retirado_cola_nota));
    const tabla = el("table", "pc-lista pc-cola");
    tabla.appendChild(el("caption", null, `${nuevos.cola_titulo} · ${ficha.ine}`));
    const columnas = [textos.posicion, nuevos.col_franja, nuevos.col_senal, textos.confianza, nuevos.col_afectada, textos.estadoRotulo];
    const fila = el("tr");
    for (const t of columnas) {
      const th = el("th", null, t);
      th.setAttribute("scope", "col");
      fila.appendChild(th);
    }
    const cuerpo = el("tbody");
    const filas = modelo.filas.map((f) => ({ nodo: filaDe(f, columnas), estado: f.estado }));
    for (const f of filas) cuerpo.appendChild(f.nodo);
    hijos(tabla, hijos(el("thead"), fila), cuerpo);
    if (modelo.decisionesDisponibles) s.appendChild(filtros(filas, `solo-pendientes-franjas-${ficha.ine}`));
    s.appendChild(hijos(el("div", "pc-ficha-tabla"), tabla));
    return s;
  }

  function enlaceAlMunicipio(href) {
    const a = el("a", "pc-volver", nuevos.volver_al_municipio);
    a.setAttribute("href", href);
    return hijos(el("p", "pc-ficha-migas"), a);
  }

  function pintarCargando(raiz) {
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), el("p", "pc-ficha-cargando", nuevos.cola_cargando));
  }

  // Municipio que no está en el ámbito o parámetros que no valen: mensaje fijo, sin repetir nada.
  function pintarDesconocido(raiz) {
    const aviso = el("p", "pc-ficha-error", nuevos.cola_desconocida);
    aviso.setAttribute("role", "alert");
    const volver = el("a", null, nuevos.volver_a_municipios);
    volver.setAttribute("href", "/");
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), aviso, hijos(el("p"), volver));
  }

  function pintarCola(raiz, ficha, modelo, hrefMunicipio) {
    raiz.replaceChildren(
      el("p", "pc-ficha-aviso", textos.aviso),
      enlaceAlMunicipio(hrefMunicipio),
      el("h1", "pc-ficha-titulo", nuevos.cola_titulo),
      el("p", "pc-ficha-nota", nuevos.cola_nota),
      seccionMunicipio(ficha, modelo),
    );
  }

  return { pintarCola, pintarCargando, pintarDesconocido, seccionMunicipio };
}
