// Vista de la cola de los indicios (historia #567, ADR 0107 §8). Solo createElement y
// textContent; el `documento` se inyecta. El estado de cada tramo sale con texto, no solo con
// color. El filtro «solo pendientes» oculta filas con el atributo `hidden`. Los textos propios del
// indicio llegan en `nuevos` (`TEXTOS_INDICIOS`); los compartidos con los candidatos, en `textos`.

import { enlacePaginaCruces } from "./cruces.js";

// `nav` (#760): `TEXTOS_NAVEGACION`, para el calificativo (recuento, filtro y texto del estado).
export function crearVistaColaIndicios(documento, textos, nuevos, crucesTextos = null, nav = null) {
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

  // Casillas de filtro: «solo pendientes» y «solo a revisar de nuevo» (filas «caducada»). Cada una
  // oculta con `hidden` las filas de otro estado; marcar una desmarca la otra (nunca se ocultan todas).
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
    const opciones = [
      [(f) => f.estado === "pendiente", "", textos.soloPendientes],
      [(f) => f.estado === "caducada", "-revisar", textos.soloRevisar],
    ];
    // #760 (CA20): «Solo con calificativo», las aprobaciones propias vigentes con calificativo.
    if (nav) opciones.push([(f) => f.calificativo, "-calificativo", nav.solo_calificativo]);
    for (const [pasa, sufijo, texto] of opciones) {
      const etiqueta = el("label", "pc-ficha-opcion");
      const caja = el("input");
      caja.setAttribute("type", "checkbox");
      caja.setAttribute("id", id + sufijo);
      etiqueta.appendChild(caja);
      etiqueta.appendChild(el("span", null, texto));
      caja.addEventListener("change", () => {
        if (caja.checked) for (const c of cajas) if (c.caja !== caja) c.caja.checked = false;
        aplicar();
      });
      cajas.push({ caja, pasa });
      contenedor.appendChild(etiqueta);
    }
    return contenedor;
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
    tr.setAttribute("data-estado", f.estado ?? "sin_datos");
    tr.appendChild(celda(el("td", "pc-cola__pos", f.posicion), rotulos, 0));
    const th = celda(el("th"), rotulos, 1);
    th.setAttribute("scope", "row");
    const enlace = el("a", null, f.rotulo);
    enlace.setAttribute("href", f.enlace);
    enlace.setAttribute("aria-label", `${textos.verFicha} ${f.tramo}`);
    th.appendChild(enlace);
    th.appendChild(el("span", "pc-ficha-mono pc-cola__id", ` ${f.tramo}`));
    tr.appendChild(th);
    tr.appendChild(celda(el("td", null, f.tipo), rotulos, 2));
    tr.appendChild(celda(el("td", null, f.confianza), rotulos, 3));
    tr.appendChild(celda(el("td", null, f.muyCorto ? `${f.longitud} · ${nuevos.muy_corto}` : f.longitud), rotulos, 4));
    const celdaEstado = celda(el("td"), rotulos, 5);
    const extras = nav ? (f.calificativos ?? []).map((c) => ` · ${nav.calificativos_cortos[c]}`).join("") : "";
    celdaEstado.appendChild(el("span", `pc-estado pc-estado--${f.estado ?? "sin_datos"}`, f.estadoTexto + extras));
    tr.appendChild(celdaEstado);
    return tr;
  }

  // `modelo` es el de `modeloColaIndicios`, o `null` si el índice falta o no vale.
  // `conTitulo` (#760): la página del municipio ya lo nombra; su pestaña rotula la sección.
  function seccionMunicipio(municipio, modelo, { conTitulo = true } = {}) {
    const s = el("section", "pc-ficha-seccion");
    s.setAttribute("data-municipio", municipio);
    const nombre = modelo?.nombreMunicipio ? ` · ${modelo.nombreMunicipio}` : "";
    if (conTitulo) s.appendChild(el("h2", "pc-ficha-seccion__titulo", `${textos.municipio} ${municipio}${nombre}`));
    if (modelo === null || modelo.filas.length === 0) {
      s.appendChild(el("p", "pc-ficha-sin-datos", nuevos.sin_paquetes));
      return s;
    }
    // Cruces con infraestructura (#747): solo con el interruptor encendido.
    if (crucesTextos) s.appendChild(enlaceACruces(municipio));
    if (modelo.decisionesDisponibles) {
      s.appendChild(resumen(modelo));
      if (modelo.huerfanas > 0) s.appendChild(avisoHuerfanas(modelo.huerfanas));
    } else {
      const aviso = el("p", "pc-ficha-error", textos.errorDecisiones);
      aviso.setAttribute("role", "alert");
      s.appendChild(aviso);
    }
    const tabla = el("table", "pc-lista pc-cola");
    tabla.appendChild(el("caption", null, `${nuevos.cola_titulo} · ${municipio}`));
    const cabeza = el("thead");
    const fila = el("tr");
    const columnas = [textos.posicion, nuevos.col_tramo, nuevos.col_tipo, textos.confianza, textos.longitud, textos.estadoRotulo];
    for (const t of columnas) {
      const th = el("th", null, t);
      th.setAttribute("scope", "col");
      fila.appendChild(th);
    }
    cabeza.appendChild(fila);
    const cuerpo = el("tbody");
    const filas = modelo.filas.map((f) => ({ nodo: filaDe(f, columnas), estado: f.estado, calificativo: (f.calificativos ?? []).length > 0 }));
    for (const f of filas) cuerpo.appendChild(f.nodo);
    tabla.appendChild(cabeza);
    tabla.appendChild(cuerpo);
    if (modelo.decisionesDisponibles) s.appendChild(filtros(filas, `solo-pendientes-${municipio}`));
    const contenedor = el("div", "pc-ficha-tabla");
    contenedor.appendChild(tabla);
    s.appendChild(contenedor);
    return s;
  }

  function enlaceACruces(municipio) {
    const p = el("p", "pc-ficha-nota");
    p.setAttribute("data-enlace", "cruces");
    const a = el("a", null, crucesTextos.enlace_cola);
    a.setAttribute("href", enlacePaginaCruces(municipio));
    p.appendChild(a);
    return p;
  }

  function enlaceACandidatos() {
    const p = el("p", "pc-ficha-nota");
    const a = el("a", null, nuevos.enlace_a_candidatos);
    a.setAttribute("href", "/");
    p.appendChild(a);
    return p;
  }

  function pintarCargando(raiz) {
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), el("p", "pc-ficha-cargando", nuevos.cola_cargando));
  }

  // `municipios`: [{ municipio, modelo | null }].
  function pintarCola(raiz, municipios) {
    raiz.replaceChildren(
      el("p", "pc-ficha-aviso", textos.aviso),
      el("h1", "pc-ficha-titulo", nuevos.cola_titulo),
      el("p", "pc-ficha-nota", nuevos.cola_nota),
      enlaceACandidatos(),
      ...municipios.map(({ municipio, modelo }) => seccionMunicipio(municipio, modelo)),
    );
  }

  return { pintarCola, pintarCargando, seccionMunicipio };
}
