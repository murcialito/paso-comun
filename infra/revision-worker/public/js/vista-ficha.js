// Vista de la ficha del candidato (historia #394, ADR 0086). Pinta el modelo de `paquete.js` solo
// con createElement, createElementNS y textContent: nada se interpreta como HTML y no hay estilos
// en línea (CSP `style-src 'self'`). El `documento` se inyecta (lección de #85).

// Espacio de nombres de SVG: un identificador, no un recurso que se pida. Partido en dos como en
// el visor para que no parezca una URL (lección de #178).
const SVG_NS = "http:" + "//www.w3.org/2000/svg";

import { pintarEnlacesExternos } from "./vista-enlaces-externos.js";
import { crearGuia, crearPlegable } from "./vista-guia.js";

// `enlacesTextos`: los textos de los enlaces externos (#682); `null` hasta que el fundador los
// valide, y entonces no hay sección.
// `guia` (#760): lo que da `guiaDeLaFicha()`, o `null` (sin «?»). `nav`: `TEXTOS_NAVEGACION`.
export function crearVistaFicha(documento, textos, enlacesTextos = null, { guia = null, nav = null } = {}) {
  const { ayudaRotulo } = crearGuia(documento, guia);
  function el(tag, clase = null, texto = null) {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null && texto !== undefined) nodo.textContent = String(texto);
    return nodo;
  }

  function hijos(padre, ...nodos) {
    for (const n of nodos) if (n) padre.appendChild(n);
    return padre;
  }

  function sinDatos(texto) {
    return el("p", "pc-ficha-sin-datos", texto);
  }

  // Rótulo de una definición, con su «?» del glosario si lo tiene (#760, CA14).
  // Con «?», el rótulo va en su propio `span` para que la explicación desplegada no lo descoloque.
  const dt = (rotulo) => {
    const ayudaDe = ayudaRotulo(rotulo);
    return ayudaDe === null ? el("dt", null, rotulo) : hijos(el("dt", "pc-dt--guia"), el("span", "pc-dt__rotulo", rotulo), ayudaDe);
  };

  // Lista de definiciones con pares [rótulo, valor]; los valores nulos no salen.
  function definiciones(pares, clase = "pc-ficha-datos") {
    const dl = el("dl", clase);
    for (const [rotulo, valor, claseValor] of pares) {
      if (valor === null || valor === undefined) continue;
      hijos(dl, dt(rotulo), el("dd", claseValor ?? null, valor));
    }
    return dl;
  }

  // Sección con título. Las plegables (6 a 14) van en <details>, abiertas si `abiertas`.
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
    const resumen = el("summary", "pc-ficha-seccion__titulo");
    hijos(resumen, el("h2", "pc-ficha-seccion__h", titulo));
    d.appendChild(resumen);
    return { raiz: d, cuerpo: d };
  }

  function enlaceOTexto(url, enlace) {
    if (!enlace) return el("span", "pc-ficha-mono", url);
    const a = el("a", "pc-ficha-enlace", url);
    a.setAttribute("href", url);
    a.setAttribute("rel", "noopener noreferrer");
    a.setAttribute("referrerpolicy", "no-referrer");
    a.setAttribute("target", "_blank");
    return a;
  }

  // Imagen remota de un servicio oficial, con el aviso fijo si falla o no está admitida (CA10).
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

  // #760 (CA15): enlace de vuelta, título, aviso y datos, en el orden en que se leen.
  function cabecera(c, volverA) {
    const titulo = hijos(el("h1", "pc-ficha-titulo", textos.candidato + " "), el("span", "pc-ficha-mono", c.candidato));
    // La huella corta, con el valor entero en `title` (la que comprobará #396).
    const huella = el("dd", "pc-ficha-mono pc-ficha-huella", c.huellaCorta);
    huella.setAttribute("title", c.huella);
    const datos = el("dl", "pc-ficha-datos pc-ficha-datos--fila");
    hijos(
      datos,
      el("dt", null, textos.municipio),
      el("dd", null, c.municipio),
      dt(textos.huella),
      huella,
      dt(textos.metodo),
      el("dd", "pc-ficha-mono", c.metodo),
    );
    let volver = null;
    if (volverA && nav) {
      const a = el("a", "pc-volver", nav.volver_al_municipio);
      a.setAttribute("href", volverA);
      volver = hijos(el("p", "pc-ficha-migas"), a);
    }
    return hijos(el("header", "pc-ficha-cabecera"), volver, titulo, el("p", "pc-ficha-aviso", c.aviso), datos);
  }

  function resumen(r) {
    const { raiz, cuerpo } = seccion("resumen", textos.secciones.resumen);
    if (r.caso) {
      const caso = el("div", "pc-ficha-caso");
      caso.setAttribute("data-resumen-caso", r.caso.tipo);
      hijos(
        caso,
        el("p", "pc-ficha-caso__que", r.caso.queEs),
        el("p", "pc-ficha-caso__apoya", r.caso.apoya),
        el("p", "pc-ficha-caso__falta", r.caso.falta),
        el("p", "pc-ficha-caso__mirar", r.caso.mirar),
      );
      cuerpo.appendChild(caso);
    }
    const etiquetas = el("ul", "pc-ficha-etiquetas");
    etiquetas.setAttribute("aria-label", textos.condiciones);
    for (const c of r.condiciones) etiquetas.appendChild(el("li", "pc-ficha-etiqueta", c));
    hijos(
      cuerpo,
      etiquetas,
      ayudaRotulo(textos.condiciones),
      definiciones([
        [textos.confianza, r.confianza],
        [textos.longitud, r.longitud],
      ], "pc-ficha-datos pc-ficha-datos--fila"),
    );
    return raiz;
  }

  function mapa(m, fondos, fondoInicial, alCambiarFondo, alCambiarCapa, capasTeselas = []) {
    const { raiz, cuerpo } = seccion("mapa", textos.secciones.mapa);
    const contenedor = el("div", "pc-ficha-mapa");
    contenedor.setAttribute("role", "region");
    contenedor.setAttribute("aria-label", textos.secciones.mapa);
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
    casilla("tramo", textos.capas.tramo, "tramo", false);
    for (const c of m.capas) casilla(c.id, c.titulo, c.id, c.sinDatos !== null || c.elementos.length === 0);
    casilla("zonas", textos.capas.zonas, "zonas", m.zonas.sinDatos !== null || m.zonas.elementos.length === 0);
    // Historia #1004: capas WMS oficiales superpuestas, apagadas por defecto, con su aviso fijo.
    if (capasTeselas.length) {
      for (const c of capasTeselas) casilla(c.id, c.titulo, `wms-${c.id}`, false, false);
      grupoCapas.appendChild(el("p", "pc-ficha-nota-capas", textos.avisoCapasTeselas));
    }
    hijos(controles, grupoFondo, grupoCapas);

    // Leyenda: la procedencia de cada capa, en texto (CA1).
    const leyenda = el("div", "pc-ficha-leyenda");
    leyenda.appendChild(el("h3", "pc-ficha-subtitulo", textos.leyendaProcedencia));
    const lista = el("ul", "pc-ficha-lista");
    lista.appendChild(el("li", null, `${textos.capas.tramo} (${m.tramo.fuente}): ${m.tramo.atribucion ?? "—"}`));
    for (const c of m.capas) {
      lista.appendChild(el("li", null, `${c.titulo}: ${c.sinDatos ?? c.atribucion ?? "—"}`));
    }
    const zonas = m.zonas.sinDatos ?? textos.zonasEnMapa.replace("{n}", String(m.zonas.elementos.length));
    lista.appendChild(el("li", null, `${textos.capas.zonas}: ${zonas}`));
    leyenda.appendChild(lista);

    // #760 (CA3): la leyenda de procedencias, plegada tras un botón; la atribución del mapa sigue
    // a la vista en su control.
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

  function imagenes(m) {
    const { raiz, cuerpo } = seccion("imagenes", textos.secciones.imagenes);
    if (m.sinDatos !== null) {
      cuerpo.appendChild(sinDatos(m.sinDatos));
      return raiz;
    }
    const interruptor = el("label", "pc-ficha-opcion pc-ficha-interruptor");
    const caja = documento.createElement("input");
    caja.setAttribute("type", "checkbox");
    caja.setAttribute("checked", "");
    hijos(interruptor, caja, el("span", null, textos.mostrarTrazo));
    cuerpo.appendChild(interruptor);
    const series = [];
    m.ventanas.forEach((v, i) => {
      if (m.ventanas.length > 1) cuerpo.appendChild(el("h3", "pc-ficha-subtitulo", textos.ventana.replace("{n}", String(i + 1))));
      const tira = el("div", "pc-ficha-serie");
      tira.setAttribute("role", "region");
      tira.setAttribute("aria-label", `${textos.secciones.imagenes} ${i + 1}`);
      tira.setAttribute("tabindex", "0");
      for (const img of v.imagenes) {
        const figura = el("figure", "pc-ficha-figura");
        const marco = imagenRemota(img, { ancho: v.ancho, alto: v.alto, alt: img.alt });
        if (img.admitida) marco.appendChild(trazoSvg(v));
        const pie = el("figcaption", "pc-ficha-pie");
        hijos(
          pie,
          el("strong", "pc-ficha-periodo", img.periodo),
          el("span", "pc-ficha-pie__dato", img.franja),
          img.resolucion ? el("span", "pc-ficha-pie__dato", img.resolucion) : null,
          el("span", "pc-ficha-pie__atribucion", img.atribucion),
          img.aviso ? el("span", "pc-ficha-pie__aviso", img.aviso) : null,
        );
        hijos(figura, marco, pie);
        tira.appendChild(figura);
      }
      cuerpo.appendChild(tira);
      series.push(tira);
      if (v.omitidas.length) {
        const omitidas = el("ul", "pc-ficha-lista pc-ficha-omitidas");
        omitidas.setAttribute("aria-label", textos.omitidas);
        for (const o of v.omitidas) omitidas.appendChild(el("li", null, `${o.franja}: ${o.texto}`));
        cuerpo.appendChild(omitidas);
      }
    });
    caja.addEventListener("change", () => {
      for (const tira of series) {
        tira.className = caja.checked ? "pc-ficha-serie" : "pc-ficha-serie pc-ficha-serie--sin-trazo";
      }
    });
    return raiz;
  }

  function parcelas(m) {
    const { raiz, cuerpo } = seccion("parcelas_camino", textos.secciones.parcelas_camino);
    const tira = el("div", "pc-ficha-serie pc-ficha-serie--catastro");
    tira.setAttribute("role", "region");
    tira.setAttribute("aria-label", textos.secciones.parcelas_camino);
    tira.setAttribute("tabindex", "0");
    for (const img of m.imagenes) {
      const figura = el("figure", "pc-ficha-figura");
      hijos(
        figura,
        imagenRemota(img, { alt: `${textos.secciones.parcelas_camino}: ${img.fecha}` }),
        hijos(el("figcaption", "pc-ficha-pie"), el("strong", "pc-ficha-periodo", img.fecha)),
      );
      tira.appendChild(figura);
    }
    hijos(
      cuerpo,
      el("p", "pc-ficha-cita", m.cita),
      el("p", "pc-ficha-nota", m.aviso),
      tira,
      el("h3", "pc-ficha-subtitulo", textos.historiaParcelas),
      m.historia === null ? null : sinDatos(m.historia),
    );
    return raiz;
  }

  function procedenciaNodo(p) {
    const dl = definiciones([
      [textos.fuente, p.fuente],
      [textos.fechaDescarga, p.fecha],
      [textos.licencia, p.licencia ?? textos.sinLicencia],
      [textos.cita, p.cita],
      [textos.avisoRotulo, p.aviso],
    ]);
    // La URL va como enlace solo si es `https:`; si no, como texto (§2.14). Con varias consultas
    // de la misma fuente (teselas), van todas en un desplegable cerrado con su número.
    const url = el("dd");
    if (p.urls.length === 0) {
      url.appendChild(el("span", null, "—"));
    } else if (p.urls.length === 1) {
      url.appendChild(enlaceOTexto(p.urls[0].url, p.urls[0].enlace));
    } else {
      const d = el("details", "pc-ficha-consultas");
      const ul = el("ul", "pc-ficha-lista");
      for (const u of p.urls) ul.appendChild(hijos(el("li"), enlaceOTexto(u.url, u.enlace)));
      hijos(d, el("summary", null, textos.consultas.replace("{n}", String(p.urls.length))), ul);
      url.appendChild(d);
    }
    hijos(dl, el("dt", null, textos.url), url);
    return hijos(el("li", "pc-ficha-procedencia"), dl);
  }

  function medidas(lista) {
    return definiciones(lista.map((m) => [m.nombre, m.valor]));
  }

  function senales(lista, evidencia, opciones) {
    const { raiz, cuerpo } = seccion("senales", textos.secciones.senales, opciones);
    const ul = el("ul", "pc-ficha-lista");
    for (const s of lista) {
      const li = el("li", "pc-ficha-senal");
      const titulo = el("p", "pc-ficha-senal__titulo");
      hijos(titulo, el("code", "pc-ficha-mono", s.codigo), s.rotulo ? el("span", null, ` — ${s.rotulo}`) : null);
      const procedencias = el("ul", "pc-ficha-lista");
      for (const p of s.procedencias) procedencias.appendChild(procedenciaNodo(p));
      hijos(
        li,
        titulo,
        definiciones([
          [textos.version, s.version],
          [textos.apoya, s.apoya],
          [textos.fraccionApoyo, s.fraccionApoyo],
          [textos.fraccionSinDato, s.fraccionSinDato],
        ]),
        procedencias,
      );
      ul.appendChild(li);
    }
    hijos(cuerpo, ul, el("h3", "pc-ficha-subtitulo", textos.evidencia), medidas(evidencia));
    return raiz;
  }

  function discrepancias(m, opciones) {
    const { raiz, cuerpo } = seccion("discrepancias", textos.secciones.discrepancias, opciones);
    if (m.sinDatos !== null) {
      cuerpo.appendChild(sinDatos(m.sinDatos));
      return raiz;
    }
    if (!m.registros.length) cuerpo.appendChild(el("p", null, textos.sinDiscrepancias));
    if (m.zonaSigue) cuerpo.appendChild(el("p", "pc-ficha-aviso", textos.zonaSigueMasAlla)); // #930
    const ul = el("ul", "pc-ficha-lista");
    for (const r of m.registros) {
      const li = el("li", "pc-ficha-registro");
      hijos(
        li,
        el("p", "pc-ficha-mono", r.tipo),
        el("p", null, r.descripcion),
        definiciones([
          [textos.confianza, r.confianza],
          [textos.contraparte, r.contraparte],
          [textos.zonaOmitida, r.zonaOmitida],
        ]),
        medidas(r.evidencia),
      );
      ul.appendChild(li);
    }
    cuerpo.appendChild(ul);
    return raiz;
  }

  function medicion(m, opciones) {
    const { raiz, cuerpo } = seccion("medicion", textos.secciones.medicion, opciones);
    if (m.sinDatos !== null) {
      cuerpo.appendChild(sinDatos(m.sinDatos));
      return raiz;
    }
    cuerpo.appendChild(definiciones(m.cifras.map((c) => [c.rotulo, c.valor])));
    for (const t of m.texto) cuerpo.appendChild(el("p", null, t));
    return raiz;
  }

  function convergencia(m, opciones) {
    const { raiz, cuerpo } = seccion("convergencia", textos.secciones.convergencia, opciones);
    if (m.sinDatos !== null) {
      cuerpo.appendChild(sinDatos(m.sinDatos));
      return raiz;
    }
    const contenedor = el("div", "pc-ficha-tabla");
    const tabla = el("table", "pc-ficha-convergencia");
    tabla.appendChild(el("caption", null, m.titulo));
    const cuerpoTabla = el("tbody");
    for (const f of m.filas) {
      const tr = el("tr");
      const th = el("th", null, f.rotulo);
      th.setAttribute("scope", "row");
      const valor = el("td");
      hijos(valor, el("strong", `pc-ficha-valor pc-ficha-valor--${f.valor}`, f.texto));
      const anio = el("td", null, [f.anio, f.fechaConsulta ? `${textos.fechaConsulta} ${f.fechaConsulta}` : null].filter(Boolean).join(" · "));
      const fuentes = el("td");
      for (const e of f.enlaces) hijos(fuentes, hijos(el("p", "pc-ficha-celda"), enlaceOTexto(e.url, e.enlace)));
      for (const a of f.atribucion) fuentes.appendChild(el("p", "pc-ficha-celda pc-ficha-pie__atribucion", a));
      hijos(tr, th, valor, anio, fuentes);
      cuerpoTabla.appendChild(tr);
    }
    tabla.appendChild(cuerpoTabla);
    contenedor.appendChild(tabla);
    hijos(
      cuerpo,
      contenedor,
      m.imagenes ? el("p", null, m.imagenes) : null,
      el("p", "pc-ficha-nota", m.aviso),
      definiciones([
        [textos.metodo, m.metodo],
        [textos.criterio, m.criterio],
      ]),
    );
    return raiz;
  }

  function lecturaFranja(l) {
    const f = textos.franja;
    const partes = [f.valores[l.valor] ?? l.valor];
    if (l.confianza) partes.push(`${f.confianza} ${l.confianza}`);
    if (l.fraccion) partes.push(`${f.fraccion} ${l.fraccion}`);
    if (l.motivo) partes.push(l.motivo);
    return partes.join(" · ");
  }

  function parcelasFranja(m, opciones) {
    const { raiz, cuerpo } = seccion("parcelas_franja", textos.secciones.parcelas_franja, opciones);
    if (m.sinDatos !== null) {
      cuerpo.appendChild(sinDatos(m.sinDatos));
      return raiz;
    }
    const f = textos.franja;
    const contenedor = el("div", "pc-ficha-tabla");
    const tabla = el("table", "pc-ficha-franja");
    tabla.appendChild(el("caption", null, m.titulo));
    const cabecera = el("tr");
    for (const rotulo of [f.via, f.catastro, f.sigpac, f.coincidencia]) {
      const th = el("th", null, rotulo);
      th.setAttribute("scope", "col");
      cabecera.appendChild(th);
    }
    tabla.appendChild(hijos(el("thead"), cabecera));
    const cuerpoTabla = el("tbody");
    for (const p of m.piezas) {
      const tr = el("tr");
      const th = el("th", null, `${p.via} (${p.codigo})`);
      th.setAttribute("scope", "row");
      hijos(
        tr,
        th,
        el("td", null, lecturaFranja(p.catastro)),
        el("td", null, lecturaFranja(p.sigpac)),
        el("td", null, f.coincidencias[p.coincidencia] ?? p.coincidencia),
      );
      cuerpoTabla.appendChild(tr);
    }
    tabla.appendChild(cuerpoTabla);
    contenedor.appendChild(tabla);
    hijos(
      cuerpo,
      contenedor,
      el("p", null, `${f.tramo}: ${f.coincidencias[m.coincidencia] ?? m.coincidencia}`),
      el("p", "pc-ficha-nota", m.aviso),
      definiciones([[textos.metodo, m.metodo]]),
    );
    return raiz;
  }

  function prioridad(m, opciones) {
    const { raiz, cuerpo } = seccion("prioridad", textos.secciones.prioridad, opciones);
    if (m.sinDatos !== null) {
      cuerpo.appendChild(sinDatos(m.sinDatos));
      return raiz;
    }
    const tabla = el("table", "pc-ficha-pesos");
    tabla.appendChild(hijos(el("caption", null, textos.pesos), ayudaRotulo(textos.pesos)));
    const cabeza = el("thead");
    const fila = el("tr");
    for (const t of [textos.clave, textos.peso, textos.veces]) {
      const th = el("th", null, t);
      th.setAttribute("scope", "col");
      fila.appendChild(th);
    }
    cabeza.appendChild(fila);
    const cuerpoTabla = el("tbody");
    for (const p of m.pesos) {
      const tr = el("tr");
      const th = el("th", "pc-ficha-mono", p.clave);
      th.setAttribute("scope", "row");
      hijos(tr, th, el("td", null, p.peso), el("td", null, p.veces));
      cuerpoTabla.appendChild(tr);
    }
    hijos(tabla, cabeza, cuerpoTabla);
    hijos(
      cuerpo,
      definiciones([
        [textos.resultado, m.resultado, "pc-ficha-mono"],
        [textos.puntuacion, m.puntuacion],
      ], "pc-ficha-datos pc-ficha-datos--fila"),
      el("p", null, m.descripcion),
      tabla,
    );
    return raiz;
  }

  function desaparicion(m, opciones) {
    const { raiz, cuerpo } = seccion("desaparicion", textos.secciones.desaparicion, opciones);
    if (m.sinDatos !== null) {
      cuerpo.appendChild(sinDatos(m.sinDatos));
      return raiz;
    }
    cuerpo.appendChild(el("p", null, m.texto));
    const extremos = el("div", "pc-ficha-extremos");
    for (const e of m.extremos) {
      const bloque = el("div", "pc-ficha-extremo");
      const tira = el("div", "pc-ficha-miniaturas");
      for (const img of e.imagenes) tira.appendChild(imagenRemota(img, { alt: `${e.rotulo}: ${e.periodo}` }));
      hijos(
        bloque,
        el("h3", "pc-ficha-subtitulo", `${e.rotulo}: ${e.periodo}`),
        el("p", "pc-ficha-pie__dato", e.franja),
        el("p", "pc-ficha-pie__atribucion", e.atribucion),
        tira,
      );
      extremos.appendChild(bloque);
    }
    cuerpo.appendChild(extremos);
    return raiz;
  }

  function conexiones(m, opciones) {
    const { raiz, cuerpo } = seccion("conexiones", textos.secciones.conexiones, opciones);
    if (m.sinDatos !== null) {
      cuerpo.appendChild(sinDatos(m.sinDatos));
      return raiz;
    }
    if (!m.elementos.length) {
      cuerpo.appendChild(el("p", null, textos.sinConexiones));
      return raiz;
    }
    const ul = el("ul", "pc-ficha-lista");
    for (const e of m.elementos) {
      const li = el("li");
      hijos(li, el("span", "pc-ficha-mono", e.tipo), el("span", null, ` — ${e.descripcion}`));
      ul.appendChild(li);
    }
    cuerpo.appendChild(ul);
    return raiz;
  }

  function hojas(m, opciones) {
    const { raiz, cuerpo } = seccion("hojas_renovacion", textos.secciones.hojas_renovacion, opciones);
    if (m.sinDatos !== null) cuerpo.appendChild(sinDatos(m.sinDatos));
    cuerpo.appendChild(el("p", "pc-ficha-nota", textos.hojasRemite));
    return raiz;
  }

  function procedencias(lista, opciones) {
    const { raiz, cuerpo } = seccion("procedencias", textos.secciones.procedencias, opciones);
    const ul = el("ul", "pc-ficha-lista pc-ficha-procedencias");
    for (const p of lista) ul.appendChild(procedenciaNodo(p));
    cuerpo.appendChild(ul);
    return raiz;
  }

  // --- API ------------------------------------------------------------------------------

  // Pinta la ficha entera en `raiz`. Devuelve el contenedor del mapa y el aviso de fondo.
  // #760 (CA15): el resumen llano va antes que la decisión.
  function pintarFicha(raiz, modelo, { fondos, fondoInicial, capasTeselas = [], abiertas = true, alCambiarFondo, alCambiarCapa, decision = null, campo = null, volver = null } = {}) {
    const opciones = { plegable: true, abiertas };
    const m = mapa(modelo.mapa, fondos ?? [], fondoInicial, alCambiarFondo, alCambiarCapa, capasTeselas);
    raiz.replaceChildren(
      cabecera(modelo.cabecera, volver),
      resumen(modelo.resumen),
      ...(decision ? [decision] : []),
      ...(campo ? [campo] : []),
      m.raiz,
      imagenes(modelo.imagenes),
      parcelas(modelo.parcelas),
      senales(modelo.senales, modelo.evidencia, opciones),
      discrepancias(modelo.discrepancias, opciones),
      medicion(modelo.medicion, opciones),
      convergencia(modelo.convergencia, opciones),
      parcelasFranja(modelo.parcelasFranja, opciones),
      prioridad(modelo.prioridad, opciones),
      desaparicion(modelo.desaparicion, opciones),
      conexiones(modelo.conexiones, opciones),
      hojas(modelo.hojas, opciones),
      procedencias(modelo.procedencias, opciones),
    );
    return {
      contenedorMapa: m.contenedor,
      avisarFondo() {
        m.avisoFondo.removeAttribute("hidden");
      },
    };
  }

  // Mensaje fijo, sin ningún valor leído, y enlace a la lista (CA9).
  function pintarError(raiz) {
    const enlace = el("a", null, textos.volverALista);
    enlace.setAttribute("href", "/");
    const aviso = el("p", "pc-ficha-error", textos.errorFicha);
    aviso.setAttribute("role", "alert");
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), aviso, hijos(el("p"), enlace));
  }

  function pintarCargando(raiz) {
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), el("p", "pc-ficha-cargando", textos.cargando));
  }

  return { pintarFicha, pintarError, pintarCargando };
}
