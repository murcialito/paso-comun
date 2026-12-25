// Vista de la cola de los indicios (historia #567, ADR 0107 §8). Solo createElement y
// textContent; el `documento` se inyecta. El estado de cada tramo sale con texto, no solo con
// color. El filtro «solo pendientes» oculta filas con el atributo `hidden`. Los textos propios del
// indicio llegan en `nuevos` (`TEXTOS_INDICIOS`); los compartidos con los candidatos, en `textos`.

import { TEXTOS_CRUCE_CAUCE_TRANSVERSAL } from "./config.js";
import { enlacePaginaCruces } from "./cruces.js";
import {
  ESTADO_SOLO_PENDIENTES,
  contadorPorTanda,
  estadosOfrecidos,
  filtrar,
  muestraAlAzar,
  precisionPorTanda,
} from "./cola-ambito-indicios.js";
import { ESTADOS_INDICIOS } from "./cola-indicios.js";
import { crearFiltros } from "./filtro-pendientes.js";
import { marcaGrupo } from "./vista-grupos.js";

// `nav` (#760): `TEXTOS_NAVEGACION`, para el calificativo (recuento, filtro y texto del estado).
// `caucesTextos` (#1010): `TEXTOS_CRUCE_CAUCE` o `null` (apagado: el HTML de siempre).
// `gruposTextos` (#1026): `TEXTOS_GRUPOS` o `null` (apagado: el HTML de siempre).
// Rótulo de la fila de cruce de cauce: el del transversal (#1022) si el tramo lo es.
function rotuloDeCauce(caucesTextos, f) {
  return f.tipoCauce === "transversal" ? TEXTOS_CRUCE_CAUCE_TRANSVERSAL.rotulo_cola : caucesTextos.rotulo_cola;
}

export function crearVistaColaIndicios(documento, textos, nuevos, crucesTextos = null, nav = null, almacen = null, caucesTextos = null, gruposTextos = null) {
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
      li.appendChild(el("span", null, ` ${r.corto ?? textos.estadosCortos[r.estado]}`));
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

  // Casillas de filtro (historia #841): ver `filtro-pendientes.js`. #760 (CA20): «Solo con
  // calificativo», las aprobaciones propias vigentes con calificativo.
  function filtros(filas, id) {
    const extra = nav ? [[(f) => f.calificativo, "-calificativo", nav.solo_calificativo]] : [];
    return crearFiltros({ documento, textos, almacen, tipo: "indicios", filas, id, extra });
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

  // Rótulo «Cruce de cauce» de la fila (#1010).
  function rotuloCauce(f) {
    const r = el("span", "pc-cola__cauce", ` · ${rotuloDeCauce(caucesTextos, f)}`);
    r.setAttribute("data-cruce-cauce", "si");
    return r;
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
    if (caucesTextos && f.cruceCauce) th.appendChild(rotuloCauce(f));
    if (gruposTextos && f.grupo) th.appendChild(marcaGrupo(documento, gruposTextos));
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
    if (caucesTextos && modelo.caucesError === true) s.appendChild(notaCauces(caucesTextos));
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
    const filas = modelo.filas.map((f) => ({ nodo: filaDe(f, columnas), estado: f.estado, incompleto: f.incompleto === true, calificativo: (f.calificativos ?? []).length > 0 }));
    for (const f of filas) cuerpo.appendChild(f.nodo);
    tabla.appendChild(cabeza);
    tabla.appendChild(cuerpo);
    if (modelo.decisionesDisponibles) s.appendChild(filtros(filas, `solo-pendientes-${municipio}`));
    const contenedor = el("div", "pc-ficha-tabla");
    contenedor.appendChild(tabla);
    s.appendChild(contenedor);
    return s;
  }

  function notaCauces(textosCauce) {
    const p = el("p", "pc-ficha-nota", textosCauce.error_cola);
    p.setAttribute("data-cauces", "error");
    return p;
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

// --- Cola única del ámbito (historia #969) -------------------------------------------------------

export const CLAVE_FILTROS_AMBITO = "pc-cola-ambito-indicios";

function leerFiltros(almacen) {
  try {
    const f = JSON.parse(almacen?.getItem(CLAVE_FILTROS_AMBITO) ?? "null");
    const cadena = (v) => (typeof v === "string" ? v : "");
    return f && typeof f === "object" ? { tanda: cadena(f.tanda), municipio: cadena(f.municipio), estado: cadena(f.estado) } : null;
  } catch {
    return null;
  }
}

function guardarFiltros(almacen, filtro) {
  try {
    almacen?.setItem(CLAVE_FILTROS_AMBITO, JSON.stringify(filtro));
  } catch {
    // Sin almacenamiento: los filtros valen solo mientras dure la página.
  }
}

// `ambito`: textos de `TEXTOS_COLA_AMBITO`. Solo createElement y textContent; `almacen` guarda
// únicamente los tres filtros (nunca datos de un caso).
export function crearVistaColaAmbitoIndicios(documento, textos, nuevos, ambito, almacen = null, caucesTextos = null, gruposTextos = null) {
  const el = (tag, clase = null, texto = null) => {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null) nodo.textContent = String(texto);
    return nodo;
  };
  const rellenar = (plantilla, valores) => plantilla.replace(/\{(\w+)\}/g, (_, k) => String(valores[k] ?? ""));

  // Un desplegable con «todas» y las opciones dadas [[valor, texto]]; el valor inicial se
  // comprueba contra las opciones.
  function desplegable(id, rotulo, opciones, inicial) {
    const etiqueta = el("label", "pc-ficha-opcion");
    etiqueta.appendChild(el("span", null, `${rotulo} `));
    const sel = el("select");
    sel.setAttribute("id", id);
    for (const [valor, texto] of opciones) {
      const op = el("option", null, texto);
      op.setAttribute("value", valor);
      sel.appendChild(op);
    }
    sel.value = opciones.some(([v]) => v === inicial) ? inicial : opciones[0][0];
    etiqueta.appendChild(sel);
    return { etiqueta, sel };
  }

  // `datos`: { tandas, filas, sinIndice, sinDecisiones } de `filasDelAmbito`; `muestra`: null o
  // { n, semilla }.
  function pintarColaAmbito(raiz, { tandas, filas, sinIndice, sinDecisiones, caucesError = false }, muestra = null) {
    const nombres = new Map(tandas.flatMap((t) => t.municipios.map((m) => [m.ine, m.nombre])));
    const guardado = leerFiltros(almacen);
    // «En conflicto» (#1026) solo se ofrece si alguna fila lo trae.
    const estados = estadosOfrecidos(filas.some((f) => f.estado === "conflicto") ? [...ESTADOS_INDICIOS, "conflicto"] : ESTADOS_INDICIOS, filas);
    const tanda = desplegable("filtro-tanda", ambito.filtro_tanda, [["", ambito.todas], ...tandas.map((t) => [t.tanda, t.tanda])], guardado?.tanda);
    const muni = desplegable(
      "filtro-municipio",
      ambito.filtro_municipio,
      [["", ambito.todos], ...tandas.flatMap((t) => t.municipios.map((m) => [m.ine, `${m.nombre} (${m.ine})`]))],
      guardado?.municipio,
    );
    const estado = desplegable(
      "filtro-estado",
      ambito.filtro_estado,
      [["", ambito.todos], [ESTADO_SOLO_PENDIENTES, ambito.solo_pendientes], ...estados.map((e) => [e, textos.estadosCortos[e] ?? gruposTextos?.estado_conflicto_corto ?? e])],
      guardado?.estado ?? ESTADO_SOLO_PENDIENTES,
    );
    const columnas = [textos.posicion, nuevos.col_tramo, ambito.col_municipio, ambito.col_tanda, nuevos.col_tipo, textos.confianza, textos.longitud, textos.estadoRotulo];
    const cuerpo = el("tbody");
    const vacio = el("p", "pc-ficha-nota pc-cola-vacio", ambito.sin_filas);

    function filaDe(f, i) {
      const tr = el("tr");
      tr.setAttribute("data-estado", f.estado ?? "sin_datos");
      tr.setAttribute("data-municipio", f.municipio);
      tr.setAttribute("data-tanda", f.tanda);
      const celda = (nodo, k) => {
        nodo.setAttribute("data-etiqueta", columnas[k]);
        return nodo;
      };
      tr.appendChild(celda(el("td", "pc-cola__pos", i + 1), 0));
      const th = celda(el("th"), 1);
      th.setAttribute("scope", "row");
      const enlace = el("a", null, f.rotulo);
      enlace.setAttribute("href", f.enlace);
      enlace.setAttribute("aria-label", `${textos.verFicha} ${f.tramo}`);
      th.appendChild(enlace);
      th.appendChild(el("span", "pc-ficha-mono pc-cola__id", ` ${f.tramo}`));
      if (caucesTextos && f.cruceCauce) {
        const r = el("span", "pc-cola__cauce", ` · ${rotuloDeCauce(caucesTextos, f)}`);
        r.setAttribute("data-cruce-cauce", "si");
        th.appendChild(r);
      }
      if (gruposTextos && f.grupo) th.appendChild(marcaGrupo(documento, gruposTextos));
      tr.appendChild(th);
      tr.appendChild(celda(el("td", null, f.nombreMunicipio), 2));
      tr.appendChild(celda(el("td", null, f.tanda), 3));
      tr.appendChild(celda(el("td", null, f.tipo), 4));
      tr.appendChild(celda(el("td", null, f.confianza), 5));
      tr.appendChild(celda(el("td", null, f.muyCorto ? `${f.longitud} · ${nuevos.muy_corto}` : f.longitud), 6));
      const e = celda(el("td"), 7);
      e.appendChild(el("span", `pc-estado pc-estado--${f.estado ?? "sin_datos"}`, f.estadoTexto));
      tr.appendChild(e);
      return tr;
    }

    function aplicar() {
      const filtro = { tanda: tanda.sel.value, municipio: muni.sel.value, estado: estado.sel.value };
      guardarFiltros(almacen, filtro);
      const visibles = muestra === null ? filtrar(filas, filtro) : muestraAlAzar(filtrar(filas, { ...filtro, estado: "" }), muestra.n, muestra.semilla);
      cuerpo.replaceChildren(...visibles.map(filaDe));
      if (visibles.length === 0) vacio.removeAttribute("hidden");
      else vacio.setAttribute("hidden", "");
    }
    for (const { sel } of [tanda, muni, estado]) sel.addEventListener("change", aplicar);

    const contador = contadorPorTanda(filas, tandas);
    const resumen = el("ul", "pc-cola-resumen");
    resumen.setAttribute("aria-label", ambito.contador_titulo);
    resumen.setAttribute("data-contador", "tandas");
    for (const t of contador.porTanda) {
      const li = el("li", "pc-cola-resumen__estado", rellenar(ambito.contador_tanda, t));
      li.setAttribute("data-tanda", t.tanda);
      resumen.appendChild(li);
    }
    const total = el("p", "pc-cola-recuento", rellenar(ambito.contador_total, contador.total));
    total.setAttribute("data-contador", "total");
    const precision = el("ul", "pc-cola-resumen");
    precision.setAttribute("aria-label", ambito.precision_titulo);
    precision.setAttribute("data-precision", "tandas");
    for (const p of precisionPorTanda(filas, tandas)) {
      const li = el("li", "pc-cola-resumen__estado", rellenar(ambito.precision_tanda, p));
      li.setAttribute("data-tanda", p.tanda);
      precision.appendChild(li);
    }
    const avisos = [
      ...sinIndice.map((ine) => el("p", "pc-ficha-nota", rellenar(ambito.falta_municipio, { municipio: `${nombres.get(ine) ?? ine} (${ine})` }))),
      ...sinDecisiones.map((ine) => {
        const p = el("p", "pc-ficha-error", rellenar(ambito.sin_decisiones, { municipio: `${nombres.get(ine) ?? ine} (${ine})` }));
        p.setAttribute("role", "alert");
        return p;
      }),
    ];
    if (caucesTextos && caucesError) {
      const p = el("p", "pc-ficha-nota", caucesTextos.error_cola);
      p.setAttribute("data-cauces", "error");
      avisos.push(p);
    }
    const notaMuestra = [];
    if (muestra !== null) {
      const p = el("p", "pc-ficha-nota", `${rellenar(ambito.muestra, { n: muestra.n })}. ${rellenar(ambito.muestra_semilla, { semilla: muestra.semilla })} `);
      p.setAttribute("data-muestra", String(muestra.n));
      const salir = el("a", null, ambito.muestra_salir);
      salir.setAttribute("href", "/indicios");
      p.appendChild(salir);
      notaMuestra.push(p);
    }
    const filtros = el("div", "pc-cola-filtros");
    for (const d of [tanda, muni, estado]) filtros.appendChild(d.etiqueta);

    const tabla = el("table", "pc-lista pc-cola");
    tabla.appendChild(el("caption", null, ambito.titulo));
    const cabeza = el("thead");
    const fila = el("tr");
    for (const t of columnas) {
      const th = el("th", null, t);
      th.setAttribute("scope", "col");
      fila.appendChild(th);
    }
    cabeza.appendChild(fila);
    tabla.appendChild(cabeza);
    tabla.appendChild(cuerpo);
    const contenedor = el("div", "pc-ficha-tabla");
    contenedor.appendChild(tabla);

    raiz.replaceChildren(
      el("p", "pc-ficha-aviso", textos.aviso),
      el("h1", "pc-ficha-titulo", ambito.titulo),
      el("p", "pc-ficha-nota", ambito.nota),
      ...avisos,
      resumen,
      total,
      precision,
      ...notaMuestra,
      filtros,
      vacio,
      contenedor,
    );
    aplicar();
  }

  function pintarCargando(raiz) {
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), el("p", "pc-ficha-cargando", nuevos.cola_cargando));
  }

  return { pintarColaAmbito, pintarCargando };
}
