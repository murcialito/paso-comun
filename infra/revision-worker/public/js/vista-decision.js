// Vista de la sección «Tu decisión» de la ficha (historia #464, ADR 0086 y 0089). Solo
// createElement y textContent; el `documento` se inyecta. Los nodos se crean una vez y
// `actualizar` solo cambia textos y `hidden`.

import { contadorTexto, horaTexto } from "./decision.js";

// `decisiones` (historia #567): los botones que lleva; los indicios no tienen «dudoso».
// `extra` (#760): `nav` (`TEXTOS_NAVEGACION`), `calificativos` (los de la lista cerrada que se
// ofrecen; indicios, y tramos desde #839), `motivosRapidos` (claves de los motivos de rechazo rápido, #848) y `ayuda(clave)` del glosario (o una función que devuelve `null`).
// `textosCalificativo` (#839): `{leyenda, nota}` del grupo; por defecto, los de la aprobación de un
// indicio. En los tramos son los del rechazo y el grupo sigue a los motivos rápidos de rechazo.
// `notasPropuestas` (#840, ADR 0158): `{aprobado, rechazado}` del paquete (`notaPropuesta`) o `null`;
// con valor, dos botones que rellenan la nota con ese texto; no envían nada.
// `motivosRechazo` + `textosMotivo` (#1047): la lista cerrada de motivos de rechazo de un indicio y sus
// textos (`TEXTOS_MOTIVO_RECHAZO`); con ambos, un grupo de botones de opción. Solo se pinta con el
// interruptor encendido (`CONFIG.motivoRechazo.activo`); sin él, la ficha es la de siempre.
export function crearVistaDecision(documento, textos, decisiones = ["aprobado", "rechazado", "dudoso"], extra = {}) {
  const { nav = null, calificativos = [], motivosRapidos = [], ayuda = () => null, textosCalificativo = null, notasPropuestas = null, motivosRechazo = [], textosMotivo = null } = extra;
  const leyendaCalificativo = textosCalificativo?.leyenda ?? nav?.calificativo_leyenda;
  const notaDelCalificativo = textosCalificativo?.nota ?? nav?.calificativo_solo_aprobar;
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
  // Tu motivo (#760, CA8): la nota propia tal como se escribió, solo con textContent.
  const motivo = el("div", "pc-decision__motivo");
  motivo.setAttribute("data-motivo", "");
  const motivoRotulo = el("p", "pc-decision__motivo-rotulo", nav?.tu_motivo ?? "");
  const motivoTexto = el("p", "pc-decision__motivo-texto");
  motivo.appendChild(motivoRotulo);
  motivo.appendChild(motivoTexto);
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

  // Calificativos de la aprobación (#760, CA20) o del rechazo de un tramo (#839): casillas de la
  // lista cerrada; solo el estrechamiento lleva «?».
  const cajas = [];
  let grupoCalificativos = null;
  if (calificativos.length > 0 && nav) {
    grupoCalificativos = el("fieldset", "pc-decision__calificativos");
    grupoCalificativos.appendChild(el("legend", null, leyendaCalificativo));
    for (const id of calificativos) {
      const fila = el("div", "pc-decision__calificativo");
      const etiquetaCaja = el("label", "pc-ficha-opcion");
      const caja = documento.createElement("input");
      caja.setAttribute("type", "checkbox");
      caja.setAttribute("id", `calificativo-${id}`);
      caja.setAttribute("value", id);
      caja.setAttribute("data-calificativo", id);
      caja.setAttribute("aria-describedby", "calificativo-nota");
      etiquetaCaja.appendChild(caja);
      etiquetaCaja.appendChild(el("span", null, nav.calificativos[id]));
      fila.appendChild(etiquetaCaja);
      // El glosario aprobado solo explica el estrechamiento (#820): los informativos no llevan «?».
      const a = id === "estrechamiento_requiere_deslinde" ? ayuda("calificativo") : null;
      if (a) fila.appendChild(a);
      grupoCalificativos.appendChild(fila);
      cajas.push(caja);
    }
    const notaCalificativo = el("p", "pc-ficha-nota", notaDelCalificativo);
    notaCalificativo.setAttribute("id", "calificativo-nota");
    grupoCalificativos.appendChild(notaCalificativo);
  }
  // Motivo del rechazo de un indicio (#1047): una opción de la lista cerrada; nunca texto libre.
  const radios = [];
  let grupoMotivoRechazo = null;
  if (motivosRechazo.length > 0 && textosMotivo !== null) {
    grupoMotivoRechazo = el("fieldset", "pc-decision__calificativos pc-decision__motivo-rechazo");
    grupoMotivoRechazo.setAttribute("data-motivo-rechazo", "");
    grupoMotivoRechazo.appendChild(el("legend", null, textosMotivo.leyenda));
    for (const id of motivosRechazo) {
      const fila = el("div", "pc-decision__calificativo");
      const etiquetaRadio = el("label", "pc-ficha-opcion");
      const radio = documento.createElement("input");
      radio.setAttribute("type", "radio");
      radio.setAttribute("name", "motivo-rechazo");
      radio.setAttribute("id", `motivo-rechazo-${id}`);
      radio.setAttribute("value", id);
      radio.setAttribute("data-motivo-rechazo-opcion", id);
      radio.setAttribute("aria-describedby", "motivo-rechazo-ayuda");
      etiquetaRadio.appendChild(radio);
      etiquetaRadio.appendChild(el("span", null, textosMotivo[`motivo.${id}`]));
      fila.appendChild(etiquetaRadio);
      grupoMotivoRechazo.appendChild(fila);
      radios.push(radio);
    }
    const ayudaMotivo = el("p", "pc-ficha-nota", textosMotivo.ayuda);
    ayudaMotivo.setAttribute("id", "motivo-rechazo-ayuda");
    grupoMotivoRechazo.appendChild(ayudaMotivo);
  }
  // Motivos rápidos de rechazo (#848): botones que rellenan la nota; no envían nada.
  const botonesMotivo = {};
  let grupoMotivos = null;
  if (motivosRapidos.length > 0 && nav) {
    grupoMotivos = el("fieldset", "pc-decision__motivos-rapidos");
    grupoMotivos.setAttribute("data-motivos-rapidos", "");
    grupoMotivos.appendChild(el("legend", null, nav.motivos_rapidos_leyenda));
    const fila = el("div", "pc-decision__motivos-botones");
    for (const id of motivosRapidos) {
      const b = el("button", "pc-boton pc-boton--motivo", nav.motivos_rapidos[id]);
      b.setAttribute("type", "button");
      b.setAttribute("data-motivo-rapido", id);
      botonesMotivo[id] = b;
      fila.appendChild(b);
    }
    grupoMotivos.appendChild(fila);
    grupoMotivos.appendChild(el("p", "pc-ficha-nota", nav.motivos_rapidos_ayuda));
  }
  // Texto propuesto (#840): un botón por decisión con texto; van antes de los motivos rápidos.
  const botonesPropuesta = {};
  let grupoPropuestas = null;
  if (notasPropuestas !== null && nav) {
    grupoPropuestas = el("fieldset", "pc-decision__motivos-rapidos pc-decision__notas-propuestas");
    grupoPropuestas.setAttribute("data-notas-propuestas", "");
    grupoPropuestas.appendChild(el("legend", null, nav.notas_propuestas_leyenda));
    const fila = el("div", "pc-decision__motivos-botones");
    const rotulos = { aprobado: nav.nota_propuesta_aprobar, rechazado: nav.nota_propuesta_rechazar };
    for (const id of ["aprobado", "rechazado"]) {
      const b = el("button", "pc-boton pc-boton--motivo", rotulos[id]);
      b.setAttribute("type", "button");
      b.setAttribute("data-nota-propuesta", id);
      botonesPropuesta[id] = b;
      fila.appendChild(b);
    }
    grupoPropuestas.appendChild(fila);
    grupoPropuestas.appendChild(el("p", "pc-ficha-nota", nav.notas_propuestas_ayuda));
  }
  const botonesTodos = [...todos, ...Object.values(botonesPropuesta), ...Object.values(botonesMotivo)];
  const camposMotivo = radios;
  for (const n of [etiqueta, nota, contador, grupoPropuestas, grupoMotivos, grupoMotivoRechazo, grupoCalificativos, botones, mensaje]) if (n) formulario.appendChild(n);

  for (const n of [titulo, intro, estado, motivo, cerrado, desempate, formulario]) raiz.appendChild(n);
  ocultar(motivo, true);
  ocultar(cerrado, true);
  ocultar(desempate, true);
  ocultar(mensaje, true);

  // `modelo`: { propia: {decision, decidido_en, vigente, calificativos?}|null, cerrado,
  //            disputa: [...]|null, enviando, mensaje: {tipo: "error"|"ok", texto}|null,
  //            motivo: {nota, anterior}|null (#760) }
  function actualizar(modelo) {
    const { propia, cerrado: estaCerrado, disputa, enviando, mensaje: aviso, motivo: nota = null } = modelo;
    if (propia === null) estado.textContent = textos.decisionSin;
    else {
      const rotulo = propia.vigente ? textos.decisionPropia : textos.decisionPropiaCaducada;
      const extras = (propia.calificativos ?? []).map((c) => ` · ${nav?.calificativos_cortos[c] ?? c}`).join("");
      estado.textContent = `${rotulo}${textos.estadosCortos[propia.decision]}${extras} · ${horaTexto(propia.decidido_en)}`;
    }
    if (nota === null || !nav) ocultar(motivo, true);
    else {
      motivoRotulo.textContent = nota.anterior ? `${nav.tu_motivo} (${nav.version_anterior})` : nav.tu_motivo;
      motivoTexto.textContent = nota.nota;
      motivo.setAttribute("data-anterior", nota.anterior ? "si" : "no");
      ocultar(motivo, false);
    }
    ocultar(cerrado, !estaCerrado);
    ocultar(formulario, estaCerrado);
    ocultar(desempate, disputa === null);
    desempateLista.replaceChildren(
      ...(disputa ?? []).map((d) =>
        el("li", null, `${d.revisora}: ${textos.estadosCortos[d.decision]} · ${horaTexto(d.decidido_en)}`),
      ),
    );
    for (const b of [...botonesTodos, ...camposMotivo]) {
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
    botonesMotivo,
    textoMotivo: (id) => nav?.motivos_rapidos[id] ?? null,
    botonesPropuesta,
    textoPropuesto: (id) => notasPropuestas?.[id] ?? null,
    // Escribe la nota, actualiza el contador y deja el foco en el botón de `foco` (por defecto,
    // «Rechazar»; el texto propuesto de aprobar lo deja en «Aprobar», #840).
    ponerNota: (texto, foco = "rechazado") => {
      nota.value = texto;
      contador.textContent = contadorTexto(texto.length);
      (foco === "aprobado" ? aprobar : rechazar).focus?.();
    },
    campoNota: nota,
    leerNota: () => nota.value ?? "",
    leerCalificativos: () => cajas.filter((c) => c.checked).map((c) => c.getAttribute("value")),
    leerMotivoRechazo: () => radios.find((r) => r.checked)?.getAttribute("value") ?? null,
    limpiarMotivoRechazo: () => {
      for (const r of radios) r.checked = false;
    },
    limpiarCalificativos: () => {
      for (const c of cajas) c.checked = false;
    },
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
