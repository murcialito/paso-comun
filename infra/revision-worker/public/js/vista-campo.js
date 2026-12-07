// Vista de la sección «Comprobación de campo» de las fichas (historia #657, ADR 0123 §5). Solo
// createElement y textContent; el `documento` se inyecta. Los nodos se crean una vez y `actualizar`
// solo cambia textos y `hidden`. Los textos son `TEXTOS_CAMPO` (copia de los aprobados).

import { RESULTADOS_CAMPO } from "./campo.js";

export function crearVistaCampo(documento, textos, { hoy }) {
  function el(tag, clase = null, texto = null) {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null && texto !== undefined) nodo.textContent = String(texto);
    return nodo;
  }
  const ocultar = (nodo, oculto) => (oculto ? nodo.setAttribute("hidden", "") : nodo.removeAttribute("hidden"));
  const contadorTexto = (n) => textos.nota_contador.replace("{n}", String(n));

  const raiz = el("section", "pc-ficha-seccion pc-decision pc-campo");
  raiz.setAttribute("data-seccion", "campo");
  raiz.setAttribute("aria-labelledby", "titulo-campo");
  const titulo = el("h2", "pc-ficha-seccion__titulo", textos.titulo);
  titulo.setAttribute("id", "titulo-campo");
  const intro = el("p", "pc-ficha-nota", textos.intro);
  const estado = el("p", "pc-decision__estado");
  estado.setAttribute("role", "status");

  const formulario = el("div", "pc-decision__formulario");

  // Resultado: dos botones de radio en un fieldset con su leyenda.
  const grupo = el("fieldset", "pc-campo__grupo");
  grupo.appendChild(el("legend", "pc-decision__etiqueta", textos.resultado_rotulo));
  const radios = {};
  for (const valor of RESULTADOS_CAMPO) {
    const etiqueta = el("label", "pc-campo__opcion");
    const radio = el("input", "pc-campo__radio");
    radio.setAttribute("type", "radio");
    radio.setAttribute("name", "campo-resultado");
    radio.setAttribute("value", valor);
    radio.setAttribute("data-resultado", valor);
    etiqueta.appendChild(radio);
    etiqueta.appendChild(el("span", null, textos[`resultado_${valor}`]));
    grupo.appendChild(etiqueta);
    radios[valor] = radio;
  }

  const etiquetaFecha = el("label", "pc-decision__etiqueta", textos.fecha_rotulo);
  etiquetaFecha.setAttribute("for", "campo-fecha");
  const fecha = el("input", "pc-campo__fecha");
  fecha.setAttribute("id", "campo-fecha");
  fecha.setAttribute("type", "date");
  fecha.setAttribute("min", "2026-01-01");
  fecha.value = hoy;

  const etiquetaNota = el("label", "pc-decision__etiqueta", textos.nota_rotulo);
  etiquetaNota.setAttribute("for", "campo-nota");
  const nota = el("textarea", "pc-decision__nota");
  nota.setAttribute("id", "campo-nota");
  nota.setAttribute("rows", "4");
  nota.setAttribute("maxlength", "2000");
  nota.setAttribute("aria-describedby", "campo-contador");
  const contador = el("p", "pc-decision__contador", contadorTexto(0));
  contador.setAttribute("id", "campo-contador");

  const etiquetaFotos = el("label", "pc-decision__etiqueta", textos.fotos_rotulo);
  etiquetaFotos.setAttribute("for", "campo-fotos");
  const fotos = el("textarea", "pc-decision__nota pc-campo__fotos");
  fotos.setAttribute("id", "campo-fotos");
  fotos.setAttribute("rows", "3");
  fotos.setAttribute("autocapitalize", "off");
  fotos.setAttribute("spellcheck", "false");
  fotos.setAttribute("aria-describedby", "campo-fotos-aviso");
  const avisoFotos = el("p", "pc-ficha-nota", textos.fotos_aviso);
  avisoFotos.setAttribute("id", "campo-fotos-aviso");

  const botones = el("div", "pc-decision__botones");
  const guardar = el("button", "pc-boton pc-boton--aprobar", textos.guardar);
  guardar.setAttribute("type", "button");
  guardar.setAttribute("data-accion", "guardar-campo");
  botones.appendChild(guardar);
  const mensaje = el("p", "pc-decision__mensaje");
  mensaje.setAttribute("role", "alert");

  for (const n of [grupo, etiquetaFecha, fecha, etiquetaNota, nota, contador, etiquetaFotos, fotos, avisoFotos, botones, mensaje]) {
    formulario.appendChild(n);
  }
  for (const n of [titulo, intro, estado, formulario]) raiz.appendChild(n);
  ocultar(mensaje, true);

  // `modelo`: { propia: {resultado, mes, vigente}|null, lecturaFallida, enviando,
  //            mensaje: {tipo: "error"|"ok"|"info", texto}|null }
  function actualizar(modelo) {
    const { propia, lecturaFallida, enviando, mensaje: aviso } = modelo;
    if (propia !== null) {
      const rotulo = propia.vigente ? textos.propio_vigente : textos.propio_caducada;
      estado.textContent = `${rotulo}${textos[`resultado_${propia.resultado}`]} · ${propia.mes}`;
    } else {
      estado.textContent = lecturaFallida ? textos.error_lectura : textos.propio_sin;
    }
    if (enviando) guardar.setAttribute("disabled", "");
    else guardar.removeAttribute("disabled");
    if (aviso === null) {
      mensaje.textContent = "";
      ocultar(mensaje, true);
    } else {
      mensaje.textContent = aviso.texto;
      mensaje.className = `pc-decision__mensaje pc-decision__mensaje--${aviso.tipo}`;
      ocultar(mensaje, false);
    }
  }

  return {
    raiz,
    boton: guardar,
    radios,
    campoFecha: fecha,
    campoNota: nota,
    campoFotos: fotos,
    leerResultado: () => RESULTADOS_CAMPO.find((v) => radios[v].checked) ?? null,
    leerFecha: () => fecha.value ?? "",
    leerNota: () => nota.value ?? "",
    leerFotos: () => fotos.value ?? "",
    contarNota: (n) => {
      contador.textContent = contadorTexto(n);
    },
    limpiar: () => {
      nota.value = "";
      fotos.value = "";
      for (const v of RESULTADOS_CAMPO) radios[v].checked = false;
      contador.textContent = contadorTexto(0);
    },
    actualizar,
  };
}
