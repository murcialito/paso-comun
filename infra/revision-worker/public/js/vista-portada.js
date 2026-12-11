// Vista de la portada (historia #760, ADR 0134 §1). Solo createElement y textContent; el
// `documento` se inyecta. El buscador filtra la lista sin recargar; sin coincidencias dice «Sin
// resultados» (nunca una lista vacía muda). El recuento se anuncia con `aria-live`.

import { buscarMunicipios, enlaceMunicipio } from "./portada.js";

export function crearVistaPortada(documento, textos, nav) {
  function el(tag, clase = null, texto = null) {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null && texto !== undefined) nodo.textContent = String(texto);
    return nodo;
  }

  function tarjeta(m) {
    const li = el("li", "pc-portada__municipio");
    li.setAttribute("data-ine", m.ine);
    const a = el("a", "pc-portada__enlace");
    a.setAttribute("href", enlaceMunicipio(m.ine));
    a.appendChild(el("span", "pc-portada__nombre", m.nombre));
    a.appendChild(el("span", "pc-portada__lugar", `${m.provincia} · ${m.comunidad}`));
    a.appendChild(el("span", "pc-portada__ine pc-ficha-mono", `${nav.codigo_ine} ${m.ine}`));
    li.appendChild(a);
    return li;
  }

  // Pinta la portada en `raiz` y devuelve `buscar(consulta)` para los tests.
  function pintarPortada(raiz, municipios) {
    const campo = el("input", "pc-buscador__campo");
    campo.setAttribute("type", "search");
    campo.setAttribute("id", "buscar-municipio");
    campo.setAttribute("autocomplete", "off");
    campo.setAttribute("aria-describedby", "buscar-ayuda buscar-recuento");
    const rotulo = el("label", "pc-buscador__rotulo", nav.buscar_rotulo);
    rotulo.setAttribute("for", "buscar-municipio");
    const ayuda = el("p", "pc-ficha-nota", nav.buscar_ayuda);
    ayuda.setAttribute("id", "buscar-ayuda");
    const recuento = el("p", "pc-buscador__recuento");
    recuento.setAttribute("id", "buscar-recuento");
    recuento.setAttribute("aria-live", "polite");
    const buscador = el("div", "pc-buscador");
    buscador.setAttribute("role", "search");
    for (const n of [rotulo, campo, ayuda]) buscador.appendChild(n);

    const lista = el("ul", "pc-portada__lista");
    lista.setAttribute("aria-label", nav.portada_titulo);
    const vacio = el("div", "pc-portada__vacio");
    vacio.appendChild(el("p", "pc-portada__vacio-titulo", nav.sin_resultados));
    vacio.appendChild(el("p", "pc-ficha-nota", nav.sin_resultados_ayuda));
    vacio.setAttribute("data-sin-resultados", "");

    function buscar(consulta) {
      const encontrados = buscarMunicipios(municipios, consulta);
      lista.replaceChildren(...encontrados.map(tarjeta));
      if (encontrados.length === 0) {
        lista.setAttribute("hidden", "");
        vacio.removeAttribute("hidden");
        recuento.textContent = nav.sin_resultados;
      } else {
        lista.removeAttribute("hidden");
        vacio.setAttribute("hidden", "");
        recuento.textContent = nav.resultados.replace("{n}", String(encontrados.length)).replace("{total}", String(municipios.length));
      }
      return encontrados;
    }
    campo.addEventListener("input", () => buscar(campo.value ?? ""));

    raiz.replaceChildren(
      el("p", "pc-ficha-aviso", textos.aviso),
      el("h1", "pc-ficha-titulo", nav.portada_titulo),
      el("p", "pc-portada__intro", nav.portada_intro),
      buscador,
      recuento,
      lista,
      vacio,
    );
    buscar("");
    return { buscar, campo };
  }

  return { pintarPortada };
}
