// Vista de la sección «Tu decisión» de la ficha (historia #464, ADR 0086 y 0089). Solo
// createElement y textContent; el `documento` se inyecta. Los nodos se crean una vez y
// `actualizar` solo cambia textos y `hidden`.

import { contadorTexto, horaTexto } from "./decision.js";

// `decisiones` (historia #567): los botones que lleva; los indicios no tienen «dudoso».
export function crearVistaDecision(documento, textos, decisiones = ["aprobado", "rechazado", "dudoso"]) {
  function el(tag, clase = null, texto = null) {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null && texto !== undefined) nodo.textContent = String(texto);
    return nodo;
  }
  const ocultar = (nodo, oculto) => (oculto ? nodo.setAttribute("hidden", "") : nodo.removeAttribute("hidden"));

  const raiz = el("section", "pc-ficha-seccion pc-decision");
  raiz.setAttribute("data-seccion", "decision");
  raiz.setAttribute("aria-labelledby", "titulo-decision");
  const titulo = el("h2", "pc-ficha-seccion__titulo", textos.decisionTitulo);
  titulo.setAttribute("id", "titulo-decision");
  const intro = el("p", "pc-ficha-nota", textos.decisionIntro);
  const estado = el("p", "pc-decision__estado");
  estado.setAttribute("role", "status");
  const cerrado = el("p", "pc-ficha-sin-datos", textos.cerradoTexto);

  const desempate = el("div", "pc-decision__desempate");
  const desempateTitulo = el("h3", "pc-ficha-subtitulo", textos.desempateTitulo);
  const desempateNota = el("p", "pc-ficha-nota", textos.desempateNota);
  const desempateLista = el("ul", "pc-ficha-lista");
  desempate.appendChild(desempateTitulo);
  desempate.appendChild(desempateNota);
  desempate.appendChild(desempateLista);

  const formulario = el("div", "pc-decision__formulario");
  const etiqueta = el("label", "pc-decision__etiqueta", textos.notaRotulo);
  etiqueta.setAttribute("for", "decision-nota");
  const nota = el("textarea", "pc-decision__nota");
  nota.setAttribute("id", "decision-nota");
  nota.setAttribute("rows", "4");
  nota.setAttribute("maxlength", "2000");
  nota.setAttribute("aria-describedby", "decision-contador");
  const contador = el("p", "pc-decision__contador", contadorTexto(0));
  contador.setAttribute("id", "decision-contador");
  const botones = el("div", "pc-decision__botones");
  const boton = (id, clase, texto) => {
    const b = el("button", `pc-boton ${clase}`, texto);
    b.setAttribute("type", "button");
    b.setAttribute("data-decision", id);
    return b;
  };
  const aprobar = boton("aprobado", "pc-boton--aprobar", textos.aprobar);
  const rechazar = boton("rechazado", "pc-boton--rechazar", textos.rechazar);
  const dudoso = decisiones.includes("dudoso") ? boton("dudoso", "pc-boton--dudoso", textos.dudoso) : null;
  const todos = [aprobar, rechazar, ...(dudoso === null ? [] : [dudoso])];
  for (const b of todos) botones.appendChild(b);
  const mensaje = el("p", "pc-decision__mensaje");
  mensaje.setAttribute("role", "alert");
  for (const n of [etiqueta, nota, contador, botones, mensaje]) formulario.appendChild(n);

  for (const n of [titulo, intro, estado, cerrado, desempate, formulario]) raiz.appendChild(n);
  ocultar(cerrado, true);
  ocultar(desempate, true);
  ocultar(mensaje, true);

  // `modelo`: { propia: {decision, decidido_en, vigente}|null, cerrado, disputa: [...]|null,
  //            enviando, mensaje: {tipo: "error"|"ok", texto}|null }
  function actualizar(modelo) {
    const { propia, cerrado: estaCerrado, disputa, enviando, mensaje: aviso } = modelo;
    if (propia === null) estado.textContent = textos.decisionSin;
    else {
      const rotulo = propia.vigente ? textos.decisionPropia : textos.decisionPropiaCaducada;
      estado.textContent = `${rotulo}${textos.estadosCortos[propia.decision]} · ${horaTexto(propia.decidido_en)}`;
    }
    ocultar(cerrado, !estaCerrado);
    ocultar(formulario, estaCerrado);
    ocultar(desempate, disputa === null);
    desempateLista.replaceChildren(
      ...(disputa ?? []).map((d) =>
        el("li", null, `${d.revisora}: ${textos.estadosCortos[d.decision]} · ${horaTexto(d.decidido_en)}`),
      ),
    );
    for (const b of todos) {
      if (enviando) b.setAttribute("disabled", "");
      else b.removeAttribute("disabled");
    }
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
    botones: Object.fromEntries(todos.map((b) => [b.getAttribute("data-decision"), b])),
    campoNota: nota,
    leerNota: () => nota.value ?? "",
    contarNota: (n) => {
      contador.textContent = contadorTexto(n);
    },
    limpiarNota: () => {
      nota.value = "";
      contador.textContent = contadorTexto(0);
    },
    actualizar,
  };
}
