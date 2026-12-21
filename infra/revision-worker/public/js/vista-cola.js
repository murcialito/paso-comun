// Vista de la cola de revisión (historia #464, ADR 0086 y 0089). Solo createElement y
// textContent; el `documento` se inyecta. El estado de cada tramo sale con texto, no solo con
// color. El filtro «solo pendientes» oculta filas con el atributo `hidden`.

import { crearFiltros } from "./filtro-pendientes.js";

// `nav` (#839): `TEXTOS_NAVEGACION`, para el calificativo del rechazo (recuento, filtro y sufijo) y
// el botón «Buscar mis rechazos provisionales». Sin `nav`, la vista es la de antes.
export function crearVistaCola(documento, textos, almacen = null, nav = null) {
  function el(tag, clase = null, texto = null) {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null && texto !== undefined) nodo.textContent = String(texto);
    return nodo;
  }

  function resumen(modelo) {
    const lista = el("ul", "pc-cola-resumen");
    lista.setAttribute("aria-label", textos.resumenTitulo);
    for (const r of modelo.resumen) {
      const li = el("li", `pc-cola-resumen__estado pc-estado pc-estado--${r.estado}`);
      li.setAttribute("data-estado", r.estado);
      li.appendChild(el("strong", null, String(r.n)));
      li.appendChild(el("span", null, ` ${textos.estadosCortos[r.estado]}`));
      lista.appendChild(li);
    }
    if (nav) {
      const li = el("li", "pc-cola-resumen__estado pc-estado pc-estado--calificativo");
      li.setAttribute("data-estado", "calificativo");
      li.appendChild(el("strong", null, String(modelo.conCalificativo ?? 0)));
      li.appendChild(el("span", null, ` ${nav.con_calificativo.toLowerCase()}`));
      lista.appendChild(li);
    }
    return lista;
  }

  // Casillas de filtro (historia #841): ver `filtro-pendientes.js`. Con `nav` (#839), «Solo con
  // calificativo» y, tras buscar, «Solo rechazos provisionales».
  function filtros(filas, id, conProvisionales = false) {
    const extra = [];
    if (nav) extra.push([(f) => f.calificativo, "-calificativo", nav.solo_calificativo]);
    if (nav && conProvisionales) extra.push([(f) => f.provisional, "-provisionales", nav.rechazos_provisionales_solo]);
    return crearFiltros({ documento, textos, almacen, tipo: "tramos", filas, id, extra });
  }

  // Botón «Buscar mis rechazos provisionales» (#839, ADR 0156 §7). `buscar()` devuelve
  // `{ provisionales: Set, leidos, fallidos }`. Nunca se pinta una nota: solo el recuento.
  function buscador(filas, idFiltros, buscar, reemplazarFiltros) {
    const caja = el("div", "pc-cola-provisionales");
    caja.setAttribute("data-provisionales", "");
    const boton = el("button", "pc-boton", nav.rechazos_provisionales_buscar);
    boton.setAttribute("type", "button");
    const estado = el("p", "pc-ficha-nota");
    estado.setAttribute("role", "status");
    estado.setAttribute("hidden", "");
    const aviso = el("p", "pc-ficha-error", nav.rechazos_provisionales_error);
    aviso.setAttribute("role", "alert");
    aviso.setAttribute("hidden", "");
    boton.addEventListener("click", async () => {
      boton.setAttribute("disabled", "");
      estado.textContent = nav.rechazos_provisionales_buscando;
      estado.removeAttribute("hidden");
      let r;
      try {
        r = await buscar();
      } catch {
        r = { provisionales: new Set(), leidos: 0, fallidos: 1 };
      }
      for (const f of filas) f.provisional = r.provisionales.has(f.candidato);
      estado.textContent = nav.rechazos_provisionales_n.replace("{n}", String(r.provisionales.size));
      estado.setAttribute("data-provisionales-n", String(r.provisionales.size));
      if (r.fallidos > 0) aviso.removeAttribute("hidden");
      else aviso.setAttribute("hidden", "");
      reemplazarFiltros(filtros(filas, idFiltros, true));
      boton.removeAttribute("disabled");
    });
    caja.appendChild(boton);
    caja.appendChild(estado);
    caja.appendChild(aviso);
    return caja;
  }

  // Aviso con recuento (sin ids) de decisiones propias cuyo elemento ya no está en el índice.
  function avisoHuerfanas(n) {
    const p = el("p", "pc-ficha-nota", textos.avisoHuerfanas.replace("{n}", String(n)));
    p.setAttribute("data-huerfanas", String(n));
    return p;
  }

  // `rotulos` son los textos de la cabecera, en el orden de las columnas: cada celda lleva el suyo
  // en `data-etiqueta` (historia #648, lo usa el CSS móvil como rótulo de la tarjeta).
  function celda(nodo, rotulos, i) {
    nodo.setAttribute("data-etiqueta", rotulos[i]);
    return nodo;
  }

  function filaDe(f, rotulos) {
    const tr = el("tr");
    const clave = f.estado ?? "sin_datos";
    tr.setAttribute("data-estado", clave);
    tr.appendChild(celda(el("td", "pc-cola__pos", f.posicion), rotulos, 0));
    const th = celda(el("th"), rotulos, 1);
    th.setAttribute("scope", "row");
    const enlace = el("a", "pc-ficha-mono", f.candidato);
    enlace.setAttribute("href", f.enlace);
    enlace.setAttribute("aria-label", `${textos.verFicha} ${f.candidato}`);
    th.appendChild(enlace);
    tr.appendChild(th);
    tr.appendChild(celda(el("td", null, f.prioridad), rotulos, 2));
    tr.appendChild(celda(el("td", null, f.confianza), rotulos, 3));
    tr.appendChild(celda(el("td", null, f.longitud), rotulos, 4));
    tr.appendChild(celda(el("td", null, f.condiciones), rotulos, 5));
    const celdaEstado = celda(el("td"), rotulos, 6);
    // #839: el rótulo corto del calificativo del rechazo, tras el estado.
    const extras = nav ? (f.calificativos ?? []).map((c) => ` · ${nav.calificativos_cortos[c]}`).join("") : "";
    celdaEstado.appendChild(el("span", `pc-estado pc-estado--${clave}`, f.estadoTexto + extras));
    tr.appendChild(celdaEstado);
    return tr;
  }

  // `modelo` es el de `modeloCola`, o `null` si el índice falta o no vale.
  // `conTitulo` (#760): la página del municipio ya lo nombra; su pestaña rotula la sección.
  // `buscarProvisionales` (#839): función sin argumentos que busca los rechazos provisionales; con
  // ella y `nav`, la sección lleva el botón.
  function seccionMunicipio(municipio, modelo, { conTitulo = true, buscarProvisionales = null } = {}) {
    const s = el("section", "pc-ficha-seccion");
    s.setAttribute("data-municipio", municipio);
    if (conTitulo) s.appendChild(el("h2", "pc-ficha-seccion__titulo", `${textos.municipio} ${municipio}`));
    if (modelo === null || modelo.filas.length === 0) {
      s.appendChild(el("p", "pc-ficha-sin-datos", textos.errorLista));
      return s;
    }
    if (modelo.decisionesDisponibles) {
      s.appendChild(resumen(modelo));
      if (modelo.huerfanas > 0) s.appendChild(avisoHuerfanas(modelo.huerfanas));
    } else {
      const aviso = el("p", "pc-ficha-error", textos.errorDecisiones);
      aviso.setAttribute("role", "alert");
      s.appendChild(aviso);
    }
    const tabla = el("table", "pc-lista pc-cola");
    tabla.appendChild(el("caption", null, `${textos.listaTitulo} · ${municipio}`));
    const cabeza = el("thead");
    const fila = el("tr");
    const columnas = [
      textos.posicion,
      textos.candidato,
      textos.puntuacion,
      textos.confianza,
      textos.longitud,
      textos.condiciones,
      textos.estadoRotulo,
    ];
    for (const t of columnas) {
      const th = el("th", null, t);
      th.setAttribute("scope", "col");
      fila.appendChild(th);
    }
    cabeza.appendChild(fila);
    const cuerpo = el("tbody");
    const filas = modelo.filas.map((f) => ({
      nodo: filaDe(f, columnas),
      estado: f.estado,
      candidato: f.candidato,
      calificativo: (f.calificativos ?? []).length > 0,
      provisional: false,
    }));
    for (const f of filas) cuerpo.appendChild(f.nodo);
    tabla.appendChild(cabeza);
    tabla.appendChild(cuerpo);
    if (modelo.decisionesDisponibles) {
      const idFiltros = `solo-pendientes-${municipio}`;
      const nodoFiltros = filtros(filas, idFiltros);
      if (nav && buscarProvisionales) {
        // Tras buscar, las casillas se rehacen con «Solo rechazos provisionales» en su ranura.
        const ranura = el("div", "pc-cola-filtros-ranura");
        ranura.appendChild(nodoFiltros);
        s.appendChild(buscador(filas, idFiltros, buscarProvisionales, (nuevo) => ranura.replaceChildren(nuevo)));
        s.appendChild(ranura);
      } else s.appendChild(nodoFiltros);
    }
    const contenedor = el("div", "pc-ficha-tabla");
    contenedor.appendChild(tabla);
    s.appendChild(contenedor);
    return s;
  }

  function pintarCargando(raiz) {
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), el("p", "pc-ficha-cargando", textos.colaCargando));
  }

  // `municipios`: [{ municipio, modelo | null, buscarProvisionales? }].
  function pintarCola(raiz, municipios) {
    raiz.replaceChildren(
      el("p", "pc-ficha-aviso", textos.aviso),
      el("h1", "pc-ficha-titulo", textos.listaTitulo),
      el("p", "pc-ficha-nota", textos.listaNota),
      ...municipios.map(({ municipio, modelo, buscarProvisionales = null }) => seccionMunicipio(municipio, modelo, { buscarProvisionales })),
    );
  }

  return { pintarCola, pintarCargando, seccionMunicipio };
}
