// Vista de la ficha del indicio (historia #567, ADR 0107 §8). Pinta el modelo de `paquete-indicio.js`
// solo con createElement, createElementNS y textContent: nada se interpreta como HTML y no hay
// estilos en línea (CSP `style-src 'self'`). El `documento` se inyecta. Los textos de la ficha
// publicada llegan en el paquete, ya aprobados, y se pintan tal cual; los títulos propios, en
// `nuevos` (`TEXTOS_INDICIOS`), y los compartidos con los candidatos, en `textos`.

import { pintarEnlacesExternos } from "./vista-enlaces-externos.js";
import { crearGuia, crearPlegable } from "./vista-guia.js";

const SVG_NS = "http:" + "//www.w3.org/2000/svg";

// `guia` (#760): lo que da `guiaDeLaFicha()`, o `null` (sin «?»). `nav`: `TEXTOS_NAVEGACION`.
export function crearVistaFichaIndicio(documento, textos, nuevos, enlacesTextos = null, { guia = null, nav = null } = {}) {
  const { ayuda, ayudaRotulo } = crearGuia(documento, guia);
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
  const sinDatos = (texto) => el("p", "pc-ficha-sin-datos", texto);

  // Rótulo de una definición, con su «?» del glosario si lo tiene (#760, CA14).
  // Con «?», el rótulo va en su propio `span` para que la explicación desplegada no lo descoloque.
  const dt = (rotulo) => {
    const ayudaDe = ayudaRotulo(rotulo);
    return ayudaDe === null ? el("dt", null, rotulo) : hijos(el("dt", "pc-dt--guia"), el("span", "pc-dt__rotulo", rotulo), ayudaDe);
  };

  function definiciones(pares) {
    const dl = el("dl", "pc-ficha-datos");
    for (const [rotulo, valor] of pares) {
      if (valor === null || valor === undefined) continue;
      hijos(dl, dt(rotulo), el("dd", null, valor));
    }
    return dl;
  }

  function seccion(id, titulo, { plegable = false, abiertas = true } = {}) {
    if (!plegable) {
      const s = el("section", "pc-ficha-seccion");
      s.setAttribute("data-seccion", id);
      s.setAttribute("aria-labelledby", `titulo-${id}`);
      const h = el("h2", "pc-ficha-seccion__titulo", titulo);
      h.setAttribute("id", `titulo-${id}`);
      s.appendChild(h);
      return { raiz: s, cuerpo: s };
    }
    const d = el("details", "pc-ficha-seccion pc-ficha-plegable");
    d.setAttribute("data-seccion", id);
    if (abiertas) d.setAttribute("open", "");
    hijos(d, hijos(el("summary", "pc-ficha-seccion__titulo"), el("h2", "pc-ficha-seccion__h", titulo)));
    return { raiz: d, cuerpo: d };
  }

  function enlaceOTexto(url, enlace, texto = url) {
    if (!enlace) return el("span", "pc-ficha-mono", texto);
    const a = el("a", "pc-ficha-enlace", texto);
    a.setAttribute("href", url);
    a.setAttribute("rel", "noopener noreferrer");
    a.setAttribute("referrerpolicy", "no-referrer");
    a.setAttribute("target", "_blank");
    return a;
  }

  // Imagen remota de un servicio oficial, con el aviso fijo si falla o no está admitida.
  function imagenRemota(img, { ancho = null, alto = null, alt = "" } = {}) {
    const marco = el("div", "pc-ficha-imagen");
    if (!img.admitida) {
      marco.appendChild(el("p", "pc-ficha-imagen__aviso", textos.enlaceNoAdmitido));
      return marco;
    }
    const nodo = documento.createElement("img");
    nodo.setAttribute("src", img.url);
    if (ancho !== null) nodo.setAttribute("width", String(ancho));
    if (alto !== null) nodo.setAttribute("height", String(alto));
    nodo.setAttribute("alt", alt);
    nodo.setAttribute("loading", "lazy");
    nodo.setAttribute("decoding", "async");
    nodo.setAttribute("referrerpolicy", "no-referrer");
    nodo.addEventListener("error", () => {
      marco.replaceChildren(el("p", "pc-ficha-imagen__aviso", textos.imagenNoDisponible));
    });
    marco.appendChild(nodo);
    return marco;
  }

  function trazoSvg(ventana) {
    const svg = documento.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "pc-trazo");
    svg.setAttribute("viewBox", `0 0 ${ventana.ancho} ${ventana.alto}`);
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");
    for (const parte of ventana.trazo) {
      const linea = documento.createElementNS(SVG_NS, "polyline");
      linea.setAttribute("class", "pc-trazo__linea");
      linea.setAttribute("points", parte.map(([x, y]) => `${x},${y}`).join(" "));
      svg.appendChild(linea);
    }
    return svg;
  }

  // --- secciones ------------------------------------------------------------------------

  // Título, y debajo el aviso del paquete, literal (#760, CA15: orden de lectura = orden visual).
  function cabecera(c, volverA) {
    const titulo = hijos(el("h1", "pc-ficha-titulo", `${nuevos.ficha_titulo} `), el("span", "pc-ficha-mono", c.tramo));
    const huella = el("dd", "pc-ficha-mono pc-ficha-huella", c.huellaCorta);
    huella.setAttribute("title", c.huella);
    const datos = el("dl", "pc-ficha-datos pc-ficha-datos--fila");
    hijos(
      datos,
      el("dt", null, textos.municipio),
      el("dd", null, `${c.municipio} · ${c.nombreMunicipio}`),
      dt(textos.huella),
      huella,
      dt(textos.metodo),
      el("dd", "pc-ficha-mono", c.metodo),
    );
    const volver = el("a", "pc-volver", volverA ? nav.volver_al_municipio : nuevos.volver_a_indicios);
    volver.setAttribute("href", volverA ?? "/indicios");
    // #760 (CA13): el aviso del backoffice, como en todas las páginas, y después el del paquete.
    return hijos(
      el("header", "pc-ficha-cabecera"),
      hijos(el("p", "pc-ficha-migas"), volver),
      titulo,
      el("p", "pc-ficha-aviso", textos.aviso),
      el("p", "pc-ficha-aviso pc-ficha-aviso--paquete", c.aviso),
      datos,
    );
  }

  function fichaPublicada(f, opciones) {
    const { raiz, cuerpo } = seccion("ficha", nuevos.seccion_ficha, opciones);
    hijos(
      cuerpo,
      el("h3", "pc-ficha-subtitulo", f.etiqueta),
      el("p", null, f.texto),
      definiciones([
        [textos.confianza, f.confianza],
        [textos.criterio, f.criterio],
      ]),
      f.descripcionCriterio ? el("p", "pc-ficha-nota", f.descripcionCriterio) : null,
      f.avisoOmision ? el("p", "pc-ficha-nota", f.avisoOmision) : null,
      el("p", "pc-ficha-nota", f.aviso),
    );
    return raiz;
  }

  function tramo(t, opciones) {
    const { raiz, cuerpo } = seccion("tramo", nuevos.seccion_tramo, opciones);
    if (!t.conEje) {
      cuerpo.appendChild(
        hijos(el("p", null, nuevos.sin_eje + [t.motivo, t.detalle].filter(Boolean).join(" · ")), ayuda("sin_eje")),
      );
      return raiz;
    }
    hijos(
      cuerpo,
      el("p", null, t.rotulo ?? ""),
      definiciones([
        [nuevos.rotulo_via, t.via],
        [nuevos.rotulo_km, t.km],
        [textos.longitud, t.longitud],
        [nuevos.muy_corto, t.muyCorto ? nuevos.si : null],
      ]),
      t.aviso ? el("p", "pc-ficha-nota", t.aviso) : null,
    );
    return raiz;
  }

  function convergencia(m, opciones) {
    const { raiz, cuerpo } = seccion("convergencia", nuevos.seccion_convergencia, opciones);
    const contenedor = el("div", "pc-ficha-tabla");
    const tabla = el("table", "pc-ficha-convergencia");
    tabla.appendChild(el("caption", null, m.titulo));
    const cuerpoTabla = el("tbody");
    for (const f of m.filas) {
      const tr = el("tr");
      const th = el("th", null, f.rotulo);
      th.setAttribute("scope", "row");
      const valor = el("td");
      valor.appendChild(el("strong", `pc-ficha-valor pc-ficha-valor--${f.valor}`, f.texto));
      const anio = el("td", null, [f.anio, f.fechaConsulta ? `${textos.fechaConsulta} ${f.fechaConsulta}` : null].filter(Boolean).join(" · "));
      const fuentes = el("td");
      for (const e of f.enlaces) fuentes.appendChild(hijos(el("p", "pc-ficha-celda"), enlaceOTexto(e.url, e.enlace)));
      for (const a of f.atribucion) fuentes.appendChild(el("p", "pc-ficha-celda pc-ficha-pie__atribucion", a));
      hijos(tr, th, valor, anio, fuentes);
      cuerpoTabla.appendChild(tr);
    }
    tabla.appendChild(cuerpoTabla);
    contenedor.appendChild(tabla);
    hijos(
      cuerpo,
      contenedor,
      m.aviso ? el("p", "pc-ficha-nota", m.aviso) : null,
      definiciones([
        [textos.metodo, m.metodo],
        [textos.criterio, m.criterio],
      ]),
    );
    return raiz;
  }

  function estadoJuridico(lista, opciones) {
    const { raiz, cuerpo } = seccion("estado_juridico", nuevos.seccion_estado_juridico, opciones);
    if (lista === null) {
      cuerpo.appendChild(sinDatos(nuevos.sin_estado_juridico));
      return raiz;
    }
    for (const e of lista) {
      const bloque = el("div", "pc-ficha-bloque");
      hijos(bloque, e.via ? el("h3", "pc-ficha-subtitulo", e.via) : null, el("p", null, e.texto));
      if (e.actos.length) {
        const ul = el("ul", "pc-ficha-lista");
        for (const a of e.actos) {
          const li = el("li", null, `${a.tipo} · ${a.fecha} · `);
          li.appendChild(enlaceOTexto(a.url, a.enlace, a.cita));
          ul.appendChild(li);
        }
        bloque.appendChild(ul);
      }
      cuerpo.appendChild(bloque);
    }
    return raiz;
  }

  function imagenes(m, opciones) {
    const { raiz, cuerpo } = seccion("imagenes", nuevos.seccion_imagenes, opciones);
    if (m.ventanas.length === 0) {
      cuerpo.appendChild(sinDatos(m.noDisponible ?? nuevos.sin_imagenes));
      if (m.aviso) cuerpo.appendChild(el("p", "pc-ficha-nota", m.aviso));
      return raiz;
    }
    if (m.aviso) cuerpo.appendChild(el("p", "pc-ficha-nota", m.aviso));
    // Imágenes de revisión (#760, CA10 y CA19): aviso fijo y, si se recortó, cuántas se ven.
    if (m.revision) {
      const aviso = hijos(el("p", "pc-ficha-revision"), el("span", null, m.revision.aviso), ayuda("franja"));
      aviso.setAttribute("data-imagenes-revision", "");
      cuerpo.appendChild(aviso);
      if (m.revision.recortado) cuerpo.appendChild(el("p", "pc-ficha-nota", m.revision.recortado));
    }
    m.ventanas.forEach((v, i) => {
      if (m.ventanas.length > 1) cuerpo.appendChild(el("h3", "pc-ficha-subtitulo", textos.ventana.replace("{n}", String(i + 1))));
      const tira = el("div", "pc-ficha-serie");
      tira.setAttribute("role", "region");
      tira.setAttribute("aria-label", `${nuevos.seccion_imagenes} ${i + 1}`);
      tira.setAttribute("tabindex", "0");
      for (const img of v.imagenes) {
        const figura = el("figure", "pc-ficha-figura");
        const marco = imagenRemota(img, { ancho: v.ancho, alto: v.alto, alt: img.alt });
        if (img.admitida) marco.appendChild(trazoSvg(v));
        hijos(
          figura,
          marco,
          hijos(
            el("figcaption", "pc-ficha-pie"),
            el("strong", "pc-ficha-periodo", img.periodo),
            el("span", "pc-ficha-pie__dato", img.franja),
            img.resolucion ? el("span", "pc-ficha-pie__dato", img.resolucion) : null,
            el("span", "pc-ficha-pie__atribucion", img.atribucion),
            img.aviso ? el("span", "pc-ficha-pie__aviso", img.aviso) : null,
          ),
        );
        tira.appendChild(figura);
      }
      cuerpo.appendChild(tira);
      if (v.omitidas.length) {
        const omitidas = el("ul", "pc-ficha-lista pc-ficha-omitidas");
        omitidas.setAttribute("aria-label", textos.omitidas);
        for (const o of v.omitidas) omitidas.appendChild(el("li", null, `${o.franja}: ${o.texto}`));
        cuerpo.appendChild(omitidas);
      }
    });
    return raiz;
  }

  function mapa(m, fondos, fondoInicial, alCambiarFondo, alCambiarCapa, capasTeselas = []) {
    const { raiz, cuerpo } = seccion("mapa", nuevos.seccion_mapa);
    const contenedor = el("div", "pc-ficha-mapa");
    contenedor.setAttribute("role", "region");
    contenedor.setAttribute("aria-label", nuevos.seccion_mapa);
    const avisoFondo = el("p", "pc-ficha-mapa__aviso", textos.mapaBaseNoDisponible);
    avisoFondo.setAttribute("hidden", "");

    const controles = el("div", "pc-ficha-controles");
    const grupoFondo = el("fieldset", "pc-ficha-control");
    grupoFondo.appendChild(el("legend", null, textos.fondo));
    for (const f of fondos) {
      const etiqueta = el("label", "pc-ficha-opcion");
      const radio = documento.createElement("input");
      radio.setAttribute("type", "radio");
      radio.setAttribute("name", "fondo");
      radio.setAttribute("value", f.id);
      if (f.id === fondoInicial) radio.setAttribute("checked", "");
      radio.addEventListener("change", () => alCambiarFondo?.(f.id));
      hijos(etiqueta, radio, el("span", null, f.titulo));
      grupoFondo.appendChild(etiqueta);
    }
    const grupoCapas = el("fieldset", "pc-ficha-control");
    grupoCapas.appendChild(el("legend", null, textos.capasMapa));
    const casilla = (id, titulo, clase, desactivada, marcada = true) => {
      const etiqueta = el("label", "pc-ficha-opcion");
      const caja = documento.createElement("input");
      caja.setAttribute("type", "checkbox");
      caja.setAttribute("value", id);
      if (desactivada) caja.setAttribute("disabled", "");
      else if (marcada) caja.setAttribute("checked", "");
      caja.addEventListener("change", () => alCambiarCapa?.(id, Boolean(caja.checked)));
      hijos(etiqueta, caja, el("span", `pc-ficha-muestra pc-ficha-muestra--${clase}`), el("span", null, titulo));
      grupoCapas.appendChild(etiqueta);
    };
    casilla("tramo", nuevos.capa_tramo, "tramo", false);
    for (const c of m.capas) casilla(c.id, c.titulo, c.id, c.sinDatos !== null || c.elementos.length === 0);
    // Historia #1004: capas WMS oficiales superpuestas, apagadas por defecto, con su aviso fijo.
    if (capasTeselas.length) {
      for (const c of capasTeselas) casilla(c.id, c.titulo, `wms-${c.id}`, false, false);
      grupoCapas.appendChild(el("p", "pc-ficha-nota-capas", textos.avisoCapasTeselas));
    }
    hijos(controles, grupoFondo, grupoCapas);

    // Leyenda: la procedencia de cada capa en texto; una capa sin datos dice «Sin datos: <motivo>».
    // #760 (CA3): plegada tras un botón; la atribución del mapa sigue a la vista en el control.
    const leyenda = el("div", "pc-ficha-leyenda");
    leyenda.appendChild(el("h3", "pc-ficha-subtitulo", textos.leyendaProcedencia));
    const lista = el("ul", "pc-ficha-lista");
    lista.appendChild(el("li", null, `${nuevos.capa_tramo} (${m.tramo.fuente}): ${m.tramo.atribucion ?? "—"}`));
    for (const c of m.capas) lista.appendChild(el("li", null, `${c.titulo}: ${c.sinDatos ?? c.atribucion ?? "—"}`));
    leyenda.appendChild(lista);
    const fuentes = nav ? crearPlegable(documento, { id: "fuentes-mapa", rotulo: nav.mostrar_fuentes, contenido: [leyenda] }) : null;
    hijos(
      cuerpo,
      avisoFondo,
      contenedor,
      controles,
      pintarEnlacesExternos(documento, m.enlaces, enlacesTextos),
      ...(fuentes ? [fuentes.boton, fuentes.panel] : [leyenda]),
    );
    return { raiz, contenedor, avisoFondo };
  }

  function evidencia(lista, opciones) {
    const { raiz, cuerpo } = seccion("evidencia", nuevos.seccion_evidencia, opciones);
    const ul = el("ul", "pc-ficha-lista");
    for (const e of lista) {
      const li = el("li", null, `${e.papel} · ${e.fuente} · ${e.anio} · ${e.origen} · ${textos.licencia}: ${e.licencia} · ${textos.fechaDescarga}: ${e.fecha} · `);
      li.appendChild(enlaceOTexto(e.url, e.enlace));
      if (e.atribucion) li.appendChild(el("span", "pc-ficha-pie__atribucion", ` ${e.atribucion}`));
      ul.appendChild(li);
    }
    cuerpo.appendChild(ul);
    return raiz;
  }

  // --- API ------------------------------------------------------------------------------

  // #760 (CA15): título y aviso, el resumen llano (la ficha publicada) y después la decisión.
  function pintarFicha(raiz, modelo, { fondos, fondoInicial, capasTeselas = [], abiertas = true, alCambiarFondo, alCambiarCapa, decision = null, campo = null, cruces = null, cruceCauce = null, volver = null } = {}) {
    const opciones = { plegable: true, abiertas };
    const m = mapa(modelo.mapa, fondos ?? [], fondoInicial, alCambiarFondo, alCambiarCapa, capasTeselas);
    raiz.replaceChildren(
      cabecera(modelo.cabecera, volver),
      // El resumen llano (CA15) nace abierto también en móvil: es lo primero que se lee.
      fichaPublicada(modelo.ficha, { ...opciones, abiertas: true }),
      ...(decision ? [decision] : []),
      ...(campo ? [campo] : []),
      tramo(modelo.tramo, opciones),
      ...(cruces ? [cruces] : []),
      ...(cruceCauce ? [cruceCauce] : []),
      m.raiz,
      convergencia(modelo.convergencia, opciones),
      estadoJuridico(modelo.estadoJuridico, opciones),
      imagenes(modelo.imagenes, opciones),
      evidencia(modelo.ficha.evidencia, opciones),
    );
    return {
      contenedorMapa: m.contenedor,
      avisarFondo() {
        m.avisoFondo.removeAttribute("hidden");
      },
    };
  }

  // Mensaje fijo, sin ningún valor leído, y enlace a la lista.
  function pintarError(raiz) {
    const enlace = el("a", null, nuevos.volver_a_indicios);
    enlace.setAttribute("href", "/indicios");
    const aviso = el("p", "pc-ficha-error", nuevos.ficha_error);
    aviso.setAttribute("role", "alert");
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), aviso, hijos(el("p"), enlace));
  }

  function pintarCargando(raiz) {
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), el("p", "pc-ficha-cargando", nuevos.ficha_cargando));
  }

  return { pintarFicha, pintarError, pintarCargando };
}
