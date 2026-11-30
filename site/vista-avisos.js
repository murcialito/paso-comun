// Formulario de aviso con foto (historia #369, ADR 0058; ADR de #369). Recibe el `documento` por
// inyección, como vista.js, y se prueba con un documento falso en Node. Todo con createElement y
// textContent: nada de HTML como cadena. No guarda nada: ni el código, ni el correo, ni el punto.
//
// crearFormularioAviso(documento, textos, acciones) -> {
//   mostrar(modelo), ponerFoto(i, url | null), ponerEstadoFotos(texto), ponerPunto(punto | null),
//   pidiendoPunto(activo), mostrarErrores(errores), mostrarEnviando(), mostrarExito(codigo),
//   mostrarNoDisponible(), contenedorVerificacion(), cerrar()
// }
// `modelo`: {meses: [{valor, rotulo}], plantillas, nombresMes, responsable, informacionCompleta}.
// `acciones`: alElegirFotos(ficheros), alQuitarFoto(i), alPedirPunto(), alQuitarPunto(),
//   alEnviar(valores), alVolver(), alCopiarCodigo(codigo).

import { CONTRATO_VISOR, textoPlantilla } from "./avisos.js";

// Orden en que se muestran los sentidos (diseño de #369).
const ORDEN_SENTIDOS = Object.freeze(["desmiente", "confirma", "no_concluyente"]);

// Ruta relativa dentro del sitio (la página de información completa).
const RUTA_RELATIVA = /^[a-z0-9][a-z0-9/_.-]*$/;

export function crearFormularioAviso(documento, textos, acciones) {
  const porId = (id) => {
    const elemento = documento.getElementById(id);
    if (!elemento) throw new Error(`falta el elemento #${id}`);
    return elemento;
  };
  const crear = (tag, clase, texto) => {
    const e = documento.createElement(tag);
    if (clase) e.className = clase;
    if (texto !== undefined) e.textContent = texto;
    return e;
  };
  const boton = (clase, texto, alPulsar) => {
    const b = crear("button", clase, texto);
    b.setAttribute("type", "button");
    b.addEventListener("click", () => alPulsar());
    return b;
  };

  // Referencias del formulario abierto (se descartan al cerrar).
  let r = null;

  function campoError(id) {
    const p = crear("p", "pc-campo__error");
    p.setAttribute("id", `aviso-error-${id}`);
    p.setAttribute("hidden", "");
    return p;
  }

  function describir(control, ...ids) {
    control.setAttribute("aria-describedby", ids.join(" "));
  }

  function nodoCapasInfo(modelo) {
    const bloque = crear("div", "pc-capas-info");
    const resumen = crear("p", "pc-capas-info__resumen");
    const conResponsable = textos.capasResumen.replaceAll("{responsable}", modelo.responsable ?? "");
    const [antes, despues = ""] = conResponsable.split("{enlace}");
    resumen.appendChild(crear("span", "", antes));
    const ruta = modelo.informacionCompleta;
    if (typeof ruta === "string" && RUTA_RELATIVA.test(ruta) && !ruta.split("/").includes("..")) {
      const enlace = crear("a", "ficha-enlace", textos.capasEnlace);
      enlace.setAttribute("href", ruta);
      resumen.appendChild(enlace);
    } else {
      resumen.appendChild(crear("span", "", textos.capasEnlace));
    }
    resumen.appendChild(crear("span", "", despues));
    bloque.appendChild(resumen);
    const mas = crear("details", "pc-detalle pc-capas-info__detalle");
    mas.appendChild(crear("summary", "pc-detalle__titulo", textos.capasMas));
    mas.appendChild(crear("p", "", textos.capasDetalle));
    bloque.appendChild(mas);
    return bloque;
  }

  function actualizarPlantilla() {
    if (r === null) return;
    const sentido = ORDEN_SENTIDOS.find((s) => r.radios[s].checked);
    const texto = sentido
      ? textoPlantilla(sentido, r.mes.value, r.modelo.plantillas, r.modelo.nombresMes)
      : "";
    r.plantilla.textContent = texto;
    if (texto === "") r.bloquePlantilla.setAttribute("hidden", "");
    else r.bloquePlantilla.removeAttribute("hidden");
  }

  function mostrar(modelo) {
    const cuerpo = porId("ficha-cuerpo");
    const formulario = crear("form", "pc-envio");
    formulario.setAttribute("novalidate", "");
    formulario.setAttribute("aria-labelledby", "aviso-titulo");
    const titulo = crear("h3", "pc-envio__titulo", textos.titulo);
    titulo.setAttribute("id", "aviso-titulo");
    titulo.setAttribute("tabindex", "-1");
    formulario.appendChild(titulo);
    formulario.appendChild(crear("p", "ficha-aviso", textos.introduccion));

    const resumenErrores = crear("div", "pc-envio__errores");
    resumenErrores.setAttribute("role", "alert");
    resumenErrores.setAttribute("tabindex", "-1");
    resumenErrores.setAttribute("hidden", "");
    formulario.appendChild(resumenErrores);

    // Sentido: tres radios en un fieldset, con la plantilla pública del elegido debajo.
    const sentido = crear("fieldset", "pc-campo pc-opciones");
    const errorSentido = campoError("sentido");
    sentido.setAttribute("id", "aviso-sentido");
    describir(sentido, "aviso-error-sentido");
    sentido.appendChild(crear("legend", "pc-campo__etiqueta", textos.sentidoLeyenda));
    const radios = {};
    for (const s of ORDEN_SENTIDOS) {
      const opcion = crear("div", "pc-opciones__opcion");
      const radio = crear("input");
      radio.setAttribute("type", "radio");
      radio.setAttribute("name", "aviso-sentido");
      radio.setAttribute("id", `aviso-sentido-${s}`);
      radio.setAttribute("value", s);
      radio.addEventListener("change", actualizarPlantilla);
      const etiqueta = crear("label", "", textos.sentidos[s]);
      etiqueta.setAttribute("for", `aviso-sentido-${s}`);
      opcion.appendChild(radio);
      opcion.appendChild(etiqueta);
      sentido.appendChild(opcion);
      radios[s] = radio;
    }
    const bloquePlantilla = crear("div", "pc-envio__plantilla");
    bloquePlantilla.setAttribute("hidden", "");
    bloquePlantilla.appendChild(crear("p", "pc-campo__ayuda", textos.plantillaPrevia));
    const plantilla = crear("p", "ficha-texto");
    plantilla.setAttribute("aria-live", "polite");
    bloquePlantilla.appendChild(plantilla);
    sentido.appendChild(bloquePlantilla);
    sentido.appendChild(errorSentido);
    formulario.appendChild(sentido);

    // Mes de la visita (sin día).
    const campoMes = crear("div", "pc-campo");
    const etiquetaMes = crear("label", "pc-campo__etiqueta", textos.mesEtiqueta);
    etiquetaMes.setAttribute("for", "aviso-mes");
    const mes = crear("select", "pc-campo__control");
    mes.setAttribute("id", "aviso-mes");
    describir(mes, "aviso-error-mes_visita");
    for (const [k, m] of modelo.meses.entries()) {
      const opcion = crear("option", "", m.rotulo);
      opcion.setAttribute("value", m.valor);
      if (k === 0) opcion.setAttribute("selected", "");
      mes.appendChild(opcion);
    }
    mes.value = modelo.meses[0]?.valor ?? "";
    mes.addEventListener("change", actualizarPlantilla);
    campoMes.appendChild(etiquetaMes);
    campoMes.appendChild(mes);
    campoMes.appendChild(campoError("mes_visita"));
    formulario.appendChild(campoMes);

    // Fotos: el selector y la vista previa de las fotos YA preparadas.
    const campoFotos = crear("div", "pc-campo");
    const etiquetaFotos = crear("label", "pc-campo__etiqueta", textos.fotosEtiqueta);
    etiquetaFotos.setAttribute("for", "aviso-fotos");
    const ayudaFotos = crear("p", "pc-campo__ayuda", textos.fotosAyuda);
    ayudaFotos.setAttribute("id", "aviso-ayuda-fotos");
    const fotos = crear("input", "pc-campo__control");
    fotos.setAttribute("type", "file");
    fotos.setAttribute("id", "aviso-fotos");
    fotos.setAttribute("accept", "image/*");
    fotos.setAttribute("multiple", "");
    describir(fotos, "aviso-ayuda-fotos", "aviso-estado-fotos", "aviso-error-fotos");
    fotos.addEventListener("change", () => {
      const elegidos = Array.from(fotos.files ?? []);
      fotos.value = "";
      if (elegidos.length > 0) acciones.alElegirFotos?.(elegidos);
    });
    const estadoFotos = crear("p", "pc-campo__ayuda");
    estadoFotos.setAttribute("id", "aviso-estado-fotos");
    estadoFotos.setAttribute("aria-live", "polite");
    const previas = crear("ul", "pc-fotos");
    campoFotos.appendChild(etiquetaFotos);
    campoFotos.appendChild(ayudaFotos);
    campoFotos.appendChild(fotos);
    campoFotos.appendChild(estadoFotos);
    campoFotos.appendChild(previas);
    campoFotos.appendChild(campoError("fotos"));
    formulario.appendChild(campoFotos);

    // Punto opcional sobre el tramo: lo marca la persona en el mapa, nunca el GPS.
    const campoPunto = crear("div", "pc-campo");
    const marcar = boton("pc-boton", textos.puntoMarcar, () => acciones.alPedirPunto?.());
    marcar.setAttribute("id", "aviso-punto");
    describir(marcar, "aviso-estado-punto", "aviso-error-punto");
    const estadoPunto = crear("p", "pc-campo__ayuda");
    estadoPunto.setAttribute("id", "aviso-estado-punto");
    estadoPunto.setAttribute("aria-live", "polite");
    const quitarPunto = boton("pc-boton pc-boton--texto", textos.puntoQuitar, () =>
      acciones.alQuitarPunto?.(),
    );
    quitarPunto.setAttribute("hidden", "");
    campoPunto.appendChild(marcar);
    campoPunto.appendChild(estadoPunto);
    campoPunto.appendChild(quitarPunto);
    campoPunto.appendChild(campoError("punto"));
    formulario.appendChild(campoPunto);

    // Correo opcional.
    const campoCorreo = crear("div", "pc-campo");
    const etiquetaCorreo = crear("label", "pc-campo__etiqueta", textos.correoEtiqueta);
    etiquetaCorreo.setAttribute("for", "aviso-correo");
    const ayudaCorreo = crear("p", "pc-campo__ayuda", textos.correoAyuda);
    ayudaCorreo.setAttribute("id", "aviso-ayuda-correo");
    const correo = crear("input", "pc-campo__control");
    correo.setAttribute("type", "email");
    correo.setAttribute("id", "aviso-correo");
    correo.setAttribute("autocomplete", "email");
    correo.setAttribute("maxlength", String(CONTRATO_VISOR.correo_max));
    describir(correo, "aviso-ayuda-correo", "aviso-error-correo");
    campoCorreo.appendChild(etiquetaCorreo);
    campoCorreo.appendChild(ayudaCorreo);
    campoCorreo.appendChild(correo);
    campoCorreo.appendChild(campoError("correo"));
    formulario.appendChild(campoCorreo);

    // Edad.
    const campoEdad = crear("div", "pc-campo pc-opciones__opcion");
    const edad = crear("input");
    edad.setAttribute("type", "checkbox");
    edad.setAttribute("id", "aviso-mayor14");
    describir(edad, "aviso-error-mayor_14");
    const etiquetaEdad = crear("label", "", textos.edad);
    etiquetaEdad.setAttribute("for", "aviso-mayor14");
    campoEdad.appendChild(edad);
    campoEdad.appendChild(etiquetaEdad);
    campoEdad.appendChild(campoError("mayor_14"));
    formulario.appendChild(campoEdad);

    // Cesión de la foto e información por capas, junto al botón de enviar.
    formulario.appendChild(crear("p", "pc-campo__ayuda", textos.cesion));
    formulario.appendChild(nodoCapasInfo(modelo));

    // Verificación contra abusos (Turnstile la pinta aquí, solo si hace falta interacción).
    const verificacion = crear("div", "pc-envio__verificacion");
    formulario.appendChild(verificacion);

    const estado = crear("p", "pc-envio__estado");
    estado.setAttribute("aria-live", "polite");
    formulario.appendChild(estado);

    const barra = crear("div", "pc-ficha__acciones");
    const enviar = crear("button", "pc-boton pc-boton--principal", textos.enviar);
    enviar.setAttribute("type", "submit");
    barra.appendChild(enviar);
    barra.appendChild(boton("pc-boton", textos.volver, () => acciones.alVolver?.()));
    formulario.appendChild(barra);

    formulario.addEventListener("submit", (evento) => {
      evento?.preventDefault?.();
      if (r === null || r.enviando) return;
      acciones.alEnviar?.(valores());
    });

    cuerpo.replaceChildren(formulario);
    r = {
      modelo,
      formulario,
      titulo,
      resumenErrores,
      radios,
      plantilla,
      bloquePlantilla,
      mes,
      fotos,
      estadoFotos,
      previas,
      marcar,
      estadoPunto,
      quitarPunto,
      correo,
      edad,
      verificacion,
      estado,
      enviar,
      enviando: false,
      controles: {
        sentido: radios[ORDEN_SENTIDOS[0]],
        mes_visita: mes,
        fotos,
        punto: marcar,
        correo,
        mayor_14: edad,
      },
      descritos: { sentido, mes_visita: mes, fotos, punto: marcar, correo, mayor_14: edad },
      urls: [null, null],
    };
    titulo.focus?.({ preventScroll: true });
  }

  // Valores que la persona ha escrito o elegido (fotos y punto los guarda app.js).
  function valores() {
    return {
      sentido: ORDEN_SENTIDOS.find((s) => r.radios[s].checked) ?? null,
      mes_visita: r.mes.value,
      correo: String(r.correo.value ?? ""),
      mayor_14: r.edad.checked === true,
    };
  }

  function ponerFoto(i, url) {
    if (r === null) return;
    r.urls[i] = url;
    r.previas.replaceChildren();
    r.urls.forEach((u, k) => {
      if (u === null) return;
      const n = String(k + 1);
      const item = crear("li", "pc-foto");
      const img = crear("img", "pc-foto__imagen");
      img.setAttribute("src", u);
      img.setAttribute("alt", textos.fotoAlt.replaceAll("{n}", n));
      item.appendChild(img);
      item.appendChild(
        boton("pc-boton pc-boton--texto", textos.quitarFoto.replaceAll("{n}", n), () =>
          acciones.alQuitarFoto?.(k),
        ),
      );
      r.previas.appendChild(item);
    });
  }

  function ponerEstadoFotos(texto) {
    if (r !== null) r.estadoFotos.textContent = texto;
  }

  function ponerPunto(punto) {
    if (r === null) return;
    if (punto === null) {
      r.estadoPunto.textContent = "";
      r.quitarPunto.setAttribute("hidden", "");
    } else {
      r.estadoPunto.textContent = textos.puntoMarcado;
      r.quitarPunto.removeAttribute("hidden");
    }
    limpiarError("punto");
  }

  function pidiendoPunto(activo) {
    if (r === null) return;
    r.marcar.setAttribute("aria-pressed", String(Boolean(activo)));
    if (activo) r.estadoPunto.textContent = textos.puntoInstrucciones;
  }

  function limpiarError(campo) {
    const p = r?.formulario && buscar(r.formulario, `aviso-error-${campo}`);
    if (!p) return;
    p.textContent = "";
    p.setAttribute("hidden", "");
    r.descritos[campo]?.removeAttribute("aria-invalid");
  }

  // Busca por id dentro del formulario (no en el documento: el formulario es nuestro).
  function buscar(nodo, id) {
    if (nodo.getAttribute?.("id") === id) return nodo;
    for (const hijo of nodo.children ?? []) {
      const encontrado = buscar(hijo, id);
      if (encontrado) return encontrado;
    }
    return null;
  }

  // Errores con `aria-invalid` y `aria-describedby` por campo, un resumen en `role="alert"` y el
  // foco en el primer campo con error.
  function mostrarErrores(errores) {
    if (r === null) return;
    for (const campo of Object.keys(r.controles)) limpiarError(campo);
    r.resumenErrores.replaceChildren();
    if (errores.length === 0) {
      r.resumenErrores.setAttribute("hidden", "");
      return;
    }
    r.resumenErrores.appendChild(crear("p", "", textos.erroresResumen));
    const lista = crear("ul", "");
    for (const { campo, texto } of errores) {
      lista.appendChild(crear("li", "", texto));
      const p = buscar(r.formulario, `aviso-error-${campo}`);
      if (p) {
        p.textContent = texto;
        p.removeAttribute("hidden");
      }
      r.descritos[campo]?.setAttribute("aria-invalid", "true");
    }
    r.resumenErrores.appendChild(lista);
    r.resumenErrores.removeAttribute("hidden");
    r.controles[errores[0].campo]?.focus?.();
  }

  function mostrarErrorFoto(texto) {
    mostrarErrores([{ campo: "fotos", texto }]);
  }

  function mostrarEnviando() {
    if (r === null) return;
    r.enviando = true;
    r.estado.textContent = textos.enviando;
    r.enviar.setAttribute("disabled", "");
    r.enviar.setAttribute("aria-disabled", "true");
  }

  // Falla el envío: el mismo mensaje siempre, sin otro canal, y el formulario se conserva.
  function mostrarNoDisponible() {
    if (r === null) return;
    r.enviando = false;
    r.estado.textContent = textos.noDisponible;
    r.enviar.removeAttribute("disabled");
    r.enviar.removeAttribute("aria-disabled");
  }

  // Pantalla de éxito: el código solo vive aquí; al cerrarla se descarta.
  function mostrarExito(codigo) {
    const cuerpo = porId("ficha-cuerpo");
    r = null;
    const exito = crear("div", "pc-envio pc-envio--exito");
    const titulo = crear("h3", "pc-envio__titulo", textos.exitoTitulo);
    titulo.setAttribute("tabindex", "-1");
    exito.appendChild(titulo);
    const [antes, despues = ""] = textos.exito.split("{codigo}");
    const texto = crear("p", "ficha-texto");
    texto.setAttribute("role", "status");
    texto.appendChild(crear("span", "", antes));
    texto.appendChild(crear("code", "pc-codigo", codigo));
    texto.appendChild(crear("span", "", despues));
    exito.appendChild(texto);
    const barra = crear("div", "pc-ficha__acciones");
    barra.appendChild(boton("pc-boton", textos.copiarCodigo, () => acciones.alCopiarCodigo?.(codigo)));
    barra.appendChild(boton("pc-boton", textos.volver, () => acciones.alVolver?.()));
    exito.appendChild(barra);
    cuerpo.replaceChildren(exito);
    titulo.focus?.({ preventScroll: true });
  }

  function contenedorVerificacion() {
    return r?.verificacion ?? null;
  }

  function cerrar() {
    r = null;
  }

  return {
    mostrar,
    ponerFoto,
    ponerEstadoFotos,
    ponerPunto,
    pidiendoPunto,
    mostrarErrores,
    mostrarErrorFoto,
    mostrarEnviando,
    mostrarExito,
    mostrarNoDisponible,
    contenedorVerificacion,
    cerrar,
  };
}
