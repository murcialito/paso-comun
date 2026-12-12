// Vista de la página de un municipio (historia #760, CA2, CA5, CA6 y CA7, ADR 0134 §4). Solo
// createElement y textContent; el `documento` se inyecta. Pestañas con el patrón ARIA (flechas
// para cambiar), la vista lista/mapa con `aria-pressed` y el resumen del caso elegido en el mapa
// junto a él (nunca un popup). El estado se dice siempre con texto.

import { nodoSimbolo } from "./mapa-municipio.js";
import { PESTANAS, VISTAS } from "./municipio.js";

export function crearVistaMunicipio(documento, textos, nav) {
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
  const enlace = (texto, href, clase = null) => {
    const a = el("a", clase, texto);
    a.setAttribute("href", href);
    return a;
  };

  function cabecera(m) {
    return hijos(
      el("header", "pc-municipio__cabecera"),
      hijos(el("p", "pc-ficha-migas"), enlace(nav.todos_los_municipios, "/", "pc-volver")),
      el("h1", "pc-ficha-titulo", m.nombre),
      el("p", "pc-municipio__lugar", `${m.provincia} · ${m.comunidad} · ${nav.codigo_ine} ${m.ine}`),
      el("p", "pc-ficha-aviso", textos.aviso),
    );
  }

  function pintarCargando(raiz, m) {
    raiz.replaceChildren(cabecera(m), el("p", "pc-ficha-cargando", nav.municipio_cargando));
  }

  // Municipio fuera de la tabla o parámetros que no valen: mensaje fijo, sin repetir nada leído.
  function pintarDesconocido(raiz) {
    const aviso = el("p", "pc-ficha-error", nav.municipio_desconocido);
    aviso.setAttribute("role", "alert");
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), aviso, hijos(el("p"), enlace(nav.todos_los_municipios, "/")));
  }

  const ROTULO_PESTANA = { indicios: () => nav.pestana_indicios, candidatos: () => nav.pestana_candidatos };
  const ROTULO_VISTA = { lista: () => nav.vista_lista, mapa: () => nav.vista_mapa };

  // `recuentos`: { indicios: n|null, candidatos: n|null }. Devuelve el panel y `marcar(estado)`.
  function pintarMunicipio(raiz, m, { estado, recuentos, alPestana, alVista, franjas = null }) {
    const lista = el("div", "pc-pestanas");
    lista.setAttribute("role", "tablist");
    lista.setAttribute("aria-label", nav.pestanas_rotulo);
    const pestanas = {};
    for (const id of PESTANAS) {
      const b = el("button", "pc-pestana");
      b.setAttribute("type", "button");
      b.setAttribute("role", "tab");
      b.setAttribute("id", `pestana-${id}`);
      b.setAttribute("aria-controls", "panel-municipio");
      b.setAttribute("data-pestana", id);
      const n = recuentos[id];
      hijos(b, el("span", null, ROTULO_PESTANA[id]()), el("span", "pc-pestana__n", n === null ? "—" : String(n)));
      b.addEventListener("click", () => alPestana(id));
      b.addEventListener("keydown", (e) => {
        if (e?.key !== "ArrowRight" && e?.key !== "ArrowLeft") return;
        const otra = PESTANAS[(PESTANAS.indexOf(id) + 1) % PESTANAS.length];
        alPestana(otra);
        pestanas[otra].focus?.();
      });
      pestanas[id] = b;
      lista.appendChild(b);
    }
    const opciones = el("div", "pc-vista__opciones");
    opciones.setAttribute("role", "group");
    opciones.setAttribute("aria-label", nav.vista_rotulo);
    const vistas = {};
    for (const id of VISTAS) {
      const b = el("button", "pc-vista__boton", ROTULO_VISTA[id]());
      b.setAttribute("type", "button");
      b.setAttribute("data-vista", id);
      b.addEventListener("click", () => alVista(id));
      vistas[id] = b;
      opciones.appendChild(b);
    }
    const conmutador = hijos(el("div", "pc-vista"), el("span", "pc-vista__rotulo", nav.vista_rotulo), opciones);
    const panel = el("div", "pc-municipio__panel");
    panel.setAttribute("id", "panel-municipio");
    panel.setAttribute("role", "tabpanel");

    function marcar(e) {
      for (const id of PESTANAS) {
        const activa = id === e.pestana;
        pestanas[id].setAttribute("aria-selected", activa ? "true" : "false");
        pestanas[id].setAttribute("tabindex", activa ? "0" : "-1");
      }
      panel.setAttribute("aria-labelledby", `pestana-${e.pestana}`);
      for (const id of VISTAS) vistas[id].setAttribute("aria-pressed", id === e.vista ? "true" : "false");
    }
    marcar(estado);
    // Historia #774: enlace a la cola de franjas solo si hay índice desplegado.
    let enlaceFranjas = null;
    if (franjas) {
      enlaceFranjas = hijos(el("p", "pc-ficha-nota"), enlace(franjas.texto, franjas.href));
      enlaceFranjas.setAttribute("data-enlace", "franjas");
    }
    raiz.replaceChildren(cabecera(m), ...(enlaceFranjas ? [enlaceFranjas] : []), hijos(el("div", "pc-municipio__barra"), lista, conmutador), panel);
    return { panel, marcar };
  }

  function sinPaquetes(panel) {
    panel.replaceChildren(el("p", "pc-ficha-sin-datos", nav.sin_paquetes));
  }

  // Leyenda de los estados del mapa: símbolo y texto, nunca solo color.
  function leyenda(estados, textosEstado) {
    const ul = el("ul", "pc-municipio__leyenda");
    ul.setAttribute("aria-label", nav.mapa_leyenda);
    for (const e of estados) {
      const muestra = el("span", `pc-marca pc-marca--${e}`);
      muestra.appendChild(nodoSimbolo(documento, e));
      ul.appendChild(hijos(el("li"), muestra, el("span", null, textosEstado[e])));
    }
    return ul;
  }

  // Panel del mapa: leyenda, el contenedor y la tarjeta del caso elegido. Devuelve el contenedor y
  // `mostrarCaso(caso, enlaceConVuelta)`.
  function pintarMapa(panel, { estados, textosEstado, fondos, fondoInicial, alCambiarFondo }) {
    const contenedor = el("div", "pc-municipio__mapa");
    contenedor.setAttribute("role", "region");
    contenedor.setAttribute("aria-label", nav.mapa_region);
    const tarjeta = el("aside", "pc-municipio__seleccion");
    tarjeta.setAttribute("aria-live", "polite");
    tarjeta.setAttribute("data-seleccion", "");
    tarjeta.appendChild(el("p", "pc-ficha-nota", nav.mapa_elige));
    const grupoFondo = el("fieldset", "pc-ficha-control");
    grupoFondo.appendChild(el("legend", null, textos.fondo));
    for (const f of fondos) {
      const etiqueta = el("label", "pc-ficha-opcion");
      const radio = el("input");
      radio.setAttribute("type", "radio");
      radio.setAttribute("name", "fondo-municipio");
      radio.setAttribute("value", f.id);
      if (f.id === fondoInicial) radio.setAttribute("checked", "");
      radio.addEventListener("change", () => alCambiarFondo?.(f.id));
      hijos(etiqueta, radio, el("span", null, f.titulo));
      grupoFondo.appendChild(etiqueta);
    }
    const lateral = hijos(el("div", "pc-municipio__lateral"), tarjeta);
    panel.replaceChildren(
      leyenda(estados, textosEstado),
      hijos(el("div", "pc-municipio__mapa-zona"), contenedor, lateral),
      hijos(el("div", "pc-ficha-controles"), grupoFondo),
    );
    let enlaceFicha = null;
    function mostrarCaso(caso, href) {
      const datos = el("dl", "pc-ficha-datos");
      hijos(datos, el("dt", null, nav.caso_estado), el("dd", null, caso.estadoTexto));
      hijos(datos, el("dt", null, nav.caso_confianza), el("dd", null, caso.confianza));
      enlaceFicha = enlace(nav.abrir_ficha, href, "pc-ficha-boton");
      enlaceFicha.setAttribute("data-caso", caso.id);
      tarjeta.replaceChildren(
        el("h2", null, caso.titulo),
        el("p", "pc-ficha-mono pc-cola__id", caso.id),
        datos,
        enlaceFicha,
      );
    }
    const actualizarEnlace = (href) => enlaceFicha?.setAttribute("href", href);
    return { contenedor, mostrarCaso, actualizarEnlace };
  }

  function avisoSinPosiciones() {
    const p = el("p", "pc-ficha-sin-datos", nav.mapa_sin_posiciones);
    p.setAttribute("data-sin-posiciones", "");
    return p;
  }

  return { pintarCargando, pintarDesconocido, pintarMunicipio, sinPaquetes, pintarMapa, avisoSinPosiciones };
}
