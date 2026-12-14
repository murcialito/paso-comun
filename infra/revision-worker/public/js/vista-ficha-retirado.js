// Vista de la ficha del trozo retirado por #416 (historia #784, ADR 0138 §5). Reutiliza los
// bloques de `vista-ficha-franja.js` (cabecera, mapa, imágenes, procedencia) y pinta el resumen
// propio del trozo con createElement y textContent: nada se interpreta como HTML y no hay estilos
// en línea (CSP `style-src 'self'`). El texto de la evidencia llega en el paquete, ya aprobado.

import { crearVistaFichaFranja } from "./vista-ficha-franja.js";

export function crearVistaFichaRetirado(documento, textos, nuevos, enlacesTextos = null) {
  const base = crearVistaFichaFranja(documento, textos, nuevos, enlacesTextos);
  const { el, hijos, definiciones, seccion, cabecera, procedencia, imagenes, mapa } = base.bloques;

  function resumen(r, opciones) {
    const { raiz, cuerpo } = seccion("resumen", nuevos.retirado_seccion_resumen, opciones);
    const motivo = hijos(el("p", "pc-ficha-motivo-retirada"), el("strong", null, `${nuevos.rotulo_motivo}: `), el("span", null, r.motivo));
    motivo.setAttribute("data-motivo-retirada", "");
    hijos(
      cuerpo,
      el("h3", "pc-ficha-subtitulo", r.nombre),
      motivo,
      definiciones([
        [nuevos.rotulo_tipo, r.tipo],
        [nuevos.rotulo_longitud, r.longitud],
        [nuevos.rotulo_km, r.km.join(" · ") || "—"],
      ]),
      el("p", "pc-ficha-nota", nuevos.nota_retirado),
    );
    return raiz;
  }

  function senales(lista, opciones) {
    const { raiz, cuerpo } = seccion("senales", nuevos.seccion_senales, opciones);
    for (const s of lista) {
      const bloque = el("div", "pc-ficha-senal");
      bloque.setAttribute("data-senal", s.senal);
      hijos(
        bloque,
        el("h3", "pc-ficha-subtitulo", s.senalTexto),
        el("p", null, s.evidencia),
        definiciones([
          [textos.confianza, s.confianza],
          [nuevos.rotulo_fraccion, s.fraccion],
          [nuevos.rotulo_afectada, s.afectada],
          [textos.metodo, s.metodo],
        ]),
      );
      cuerpo.appendChild(bloque);
    }
    return raiz;
  }

  // La retirada va como una línea más de la procedencia, tras las de las señales y la capa.
  const procedenciaConRetirada = (modelo, opciones) =>
    procedencia(modelo.procedencia, opciones, [
      `${nuevos.procedencia_retirada} · ${nuevos.rotulo_metodo_retirada}: ${modelo.retirada.metodo} · ${nuevos.rotulo_huella_publicacion}: ${modelo.retirada.huella}`,
    ]);

  // `volver` es el enlace a la cola; `decision`, la sección «Tu decisión» ya construida.
  function pintarFicha(raiz, modelo, { fondos, fondoInicial, abiertas = true, alCambiarFondo, decision = null, volver } = {}) {
    const opciones = { plegable: true, abiertas };
    const m = mapa(modelo.mapa, fondos ?? [], fondoInicial, alCambiarFondo);
    raiz.replaceChildren(
      cabecera(modelo.cabecera, volver, nuevos.retirado_ficha_titulo),
      resumen(modelo.resumen, { ...opciones, abiertas: true }),
      senales(modelo.senales, { ...opciones, abiertas: true }),
      ...(decision ? [decision] : []),
      m.raiz,
      imagenes(modelo.imagenes, opciones),
      procedenciaConRetirada(modelo, opciones),
    );
    return {
      contenedorMapa: m.contenedor,
      avisarFondo() {
        m.avisoFondo.removeAttribute("hidden");
      },
    };
  }

  return { pintarFicha, pintarError: base.pintarError, pintarCargando: base.pintarCargando };
}
