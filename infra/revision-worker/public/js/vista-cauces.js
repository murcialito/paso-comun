// Sección «Cruce de cauce» de la ficha del indicio (historia #1010, hija C de #1006). Solo
// createElement y textContent; el `documento` se inyecta. `textos` es `TEXTOS_CRUCE_CAUCE`;
// `textosTransversal` (#1022), `TEXTOS_CRUCE_CAUCE_TRANSVERSAL`.

import { TEXTOS_CRUCE_CAUCE_TRANSVERSAL } from "./config.js";

const FORMATO_METROS = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 0 });

export function crearVistaCauces(documento, textos, textosTransversal = TEXTOS_CRUCE_CAUCE_TRANSVERSAL) {
  function el(tag, clase = null, texto = null) {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null && texto !== undefined) nodo.textContent = String(texto);
    return nodo;
  }

  // `datos`: { tipo, fraccion, metrosDentro, longitudM, cauce } de `tramosCruceCauce`.
  function seccionFicha(datos) {
    const s = el("section", "pc-ficha-seccion");
    s.setAttribute("data-seccion", "cruce-cauce");
    s.setAttribute("aria-labelledby", "titulo-cruce-cauce");
    const h = el("h2", "pc-ficha-seccion__titulo", textos.titulo);
    h.setAttribute("id", "titulo-cruce-cauce");
    s.appendChild(h);
    const transversal = datos.tipo === "transversal";
    const motivo = !transversal
      ? textos.motivo
      : datos.cauce === null
        ? textosTransversal.motivo_sin_nombre
        : textosTransversal.motivo.replace("{cauce}", datos.cauce);
    s.appendChild(el("p", null, motivo));
    s.appendChild(el("p", "pc-ficha-nota", datos.cauce ?? textos.cauce_sin_nombre));
    const metros = textos.metros
      .replace("{metros}", FORMATO_METROS.format(datos.metrosDentro))
      .replace("{porcentaje}", FORMATO_METROS.format(Math.round(datos.fraccion * 100)));
    s.appendChild(el("p", null, metros));
    return s;
  }

  return { seccionFicha };
}
