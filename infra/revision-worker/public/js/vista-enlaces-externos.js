// Sección de enlaces a servicios externos de la ficha (historia #682). Solo createElement y
// textContent. La comparten la ficha del candidato y la del indicio. Devuelve `null` (no hay
// sección) sin textos aprobados o sin enlaces.

import { esUrlEnlaceAdmitida } from "./enlaces-externos.js";

const CLAVES = Object.freeze({
  google: "enlaces_google",
  streetview: "enlaces_streetview",
  bing: "enlaces_bing",
  copernicus: "enlaces_copernicus",
});

export function pintarEnlacesExternos(documento, enlaces, textos) {
  if (!textos || !Array.isArray(enlaces) || enlaces.length === 0) return null;
  const el = (tag, clase, texto) => {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    nodo.textContent = texto;
    return nodo;
  };
  const raiz = el("div", "pc-ficha-enlaces");
  raiz.setAttribute("data-seccion", "enlaces-externos");
  raiz.appendChild(el("h3", "pc-ficha-subtitulo", textos.enlaces_titulo));
  raiz.appendChild(el("p", "pc-ficha-nota", textos.enlaces_privacidad));
  const botones = el("div", "pc-ficha-enlaces__botones");
  for (const e of enlaces) {
    if (!(e.id in CLAVES) || !esUrlEnlaceAdmitida(e.url)) continue;
    const a = el("a", "pc-ficha-boton", textos[CLAVES[e.id]]);
    a.setAttribute("href", e.url);
    a.setAttribute("target", "_blank");
    a.setAttribute("rel", "noopener noreferrer");
    a.setAttribute("referrerpolicy", "no-referrer");
    botones.appendChild(a);
  }
  raiz.appendChild(botones);
  raiz.appendChild(el("p", "pc-ficha-nota", textos.enlaces_streetview_nota));
  raiz.appendChild(el("p", "pc-ficha-nota", textos.enlaces_terceros));
  return raiz;
}
