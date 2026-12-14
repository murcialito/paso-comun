// Vista de la ficha del indicio de franja (historia #774, ADR 0135 §5). Pinta el modelo de
// `paquete-franja.js` solo con createElement, createElementNS y textContent: nada se interpreta
// como HTML y no hay estilos en línea (CSP `style-src 'self'`). El `documento` se inyecta. El texto
// de la evidencia llega en el paquete, ya aprobado, y se pinta tal cual; los títulos propios, en
// `nuevos` (`TEXTOS_FRANJAS`), y los compartidos con los candidatos, en `textos`.

import { pintarEnlacesExternos } from "./vista-enlaces-externos.js";

const SVG_NS = "http:" + "//www.w3.org/2000/svg";

export function crearVistaFichaFranja(documento, textos, nuevos, enlacesTextos = null) {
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

  function definiciones(pares) {
    const dl = el("dl", "pc-ficha-datos");
    for (const [rotulo, valor] of pares) {
      if (valor === null || valor === undefined) continue;
      hijos(dl, el("dt", null, rotulo), el("dd", null, valor));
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

  function cabecera(c, volverA, rotuloTitulo = nuevos.ficha_titulo) {
    const titulo = hijos(el("h1", "pc-ficha-titulo", `${rotuloTitulo} `), el("span", "pc-ficha-mono", c.id));
    const huella = el("dd", "pc-ficha-mono pc-ficha-huella", c.huellaCorta);
    huella.setAttribute("title", c.huella);
    const datos = el("dl", "pc-ficha-datos pc-ficha-datos--fila");
    hijos(
      datos,
      el("dt", null, textos.municipio),
      el("dd", null, c.municipio),
      el("dt", null, textos.huella),
      huella,
      el("dt", null, textos.metodo),
      el("dd", "pc-ficha-mono", c.metodo),
    );
    const volver = el("a", "pc-volver", nuevos.volver_a_franjas);
    volver.setAttribute("href", volverA);
    return hijos(el("header", "pc-ficha-cabecera"), hijos(el("p", "pc-ficha-migas"), volver), titulo, el("p", "pc-ficha-aviso", textos.aviso), datos);
  }

  function resumen(r, c, opciones) {
    const { raiz, cuerpo } = seccion("resumen", nuevos.seccion_resumen, opciones);
    hijos(
      cuerpo,
      el("h3", "pc-ficha-subtitulo", r.nombre),
      el("p", null, r.evidencia),
      definiciones([
        [nuevos.rotulo_senal, nuevos[`senal_${c.senal}`] ?? c.senal],
        [nuevos.rotulo_tipo, r.tipo],
        [textos.confianza, r.confianza],
        [nuevos.rotulo_fraccion, r.fraccion],
        [nuevos.rotulo_afectada, r.afectada],
      ]),
      el("p", "pc-ficha-nota", nuevos.nota_indicio),
    );
    return raiz;
  }

  // `lineas` (#784): textos de más líneas de la lista (la retirada del trozo).
  function procedencia(lista, opciones, lineas = []) {
    const { raiz, cuerpo } = seccion("procedencia", nuevos.seccion_procedencia, opciones);
    const ul = el("ul", "pc-ficha-lista");
    for (const p of lista) {
      const li = el(
        "li",
        null,
        `${p.rotulo === "senal" ? nuevos.procedencia_senal : nuevos.procedencia_capa} · ${p.fuente} · ${textos.licencia}: ${p.licencia} · ${nuevos.rotulo_redistribucion}: ${p.redistribucion} · ${textos.fechaDescarga}: ${p.fecha} · `,
      );
      li.appendChild(enlaceOTexto(p.url, p.enlace));
      ul.appendChild(li);
    }
    for (const texto of lineas) ul.appendChild(el("li", null, texto));
    cuerpo.appendChild(ul);
    return raiz;
  }

  function imagenes(m, opciones) {
    const { raiz, cuerpo } = seccion("imagenes", nuevos.seccion_imagenes, opciones);
    if (m.ventanas.length === 0) {
      cuerpo.appendChild(sinDatos(nuevos.sin_imagenes));
      return raiz;
    }
    const aviso = el("p", "pc-ficha-revision", m.revision.aviso);
    aviso.setAttribute("data-imagenes-revision", "");
    cuerpo.appendChild(aviso);
    if (m.revision.recortado) cuerpo.appendChild(el("p", "pc-ficha-nota", m.revision.recortado));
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

  function mapa(m, fondos, fondoInicial, alCambiarFondo) {
    // `m.titulo` y `m.leyenda` (#784): la ficha del trozo retirado pinta dos capas con su rótulo.
    const tituloMapa = m.titulo ?? nuevos.seccion_mapa;
    const { raiz, cuerpo } = seccion("mapa", tituloMapa);
    const contenedor = el("div", "pc-ficha-mapa");
    contenedor.setAttribute("role", "region");
    contenedor.setAttribute("aria-label", tituloMapa);
    const avisoFondo = el("p", "pc-ficha-mapa__aviso", textos.mapaBaseNoDisponible);
    avisoFondo.setAttribute("hidden", "");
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
    const leyenda = el("div", "pc-ficha-leyenda");
    leyenda.appendChild(el("h3", "pc-ficha-subtitulo", textos.leyendaProcedencia));
    const lineasLeyenda = m.leyenda ?? [`${nuevos.capa_pieza} (${m.tramo.fuente}): ${m.tramo.atribucion ?? "—"}`];
    leyenda.appendChild(hijos(el("ul", "pc-ficha-lista"), ...lineasLeyenda.map((t) => el("li", null, t))));
    hijos(cuerpo, avisoFondo, contenedor, hijos(el("div", "pc-ficha-controles"), grupoFondo), pintarEnlacesExternos(documento, m.enlaces, enlacesTextos), leyenda);
    return { raiz, contenedor, avisoFondo };
  }

  // --- API ------------------------------------------------------------------------------

  // `volver` es el enlace a la cola; `decision`, la sección «Tu decisión» ya construida.
  function pintarFicha(raiz, modelo, { fondos, fondoInicial, abiertas = true, alCambiarFondo, decision = null, volver } = {}) {
    const opciones = { plegable: true, abiertas };
    const m = mapa(modelo.mapa, fondos ?? [], fondoInicial, alCambiarFondo);
    raiz.replaceChildren(
      cabecera(modelo.cabecera, volver),
      resumen(modelo.resumen, modelo.cabecera, { ...opciones, abiertas: true }),
      ...(decision ? [decision] : []),
      m.raiz,
      imagenes(modelo.imagenes, opciones),
      procedencia(modelo.procedencia, opciones),
    );
    return {
      contenedorMapa: m.contenedor,
      avisarFondo() {
        m.avisoFondo.removeAttribute("hidden");
      },
    };
  }

  // Mensaje fijo, sin ningún valor leído, y enlace a la portada.
  function pintarError(raiz) {
    const enlace = el("a", null, nuevos.volver_a_municipios);
    enlace.setAttribute("href", "/");
    const aviso = el("p", "pc-ficha-error", nuevos.ficha_error);
    aviso.setAttribute("role", "alert");
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), aviso, hijos(el("p"), enlace));
  }

  function pintarCargando(raiz) {
    raiz.replaceChildren(el("p", "pc-ficha-aviso", textos.aviso), el("p", "pc-ficha-cargando", nuevos.ficha_cargando));
  }

  // Las piezas que comparte la ficha del trozo retirado (`vista-ficha-retirado.js`, #784).
  const bloques = { el, hijos, definiciones, seccion, cabecera, procedencia, imagenes, mapa, sinDatos };
  return { pintarFicha, pintarError, pintarCargando, bloques };
}
