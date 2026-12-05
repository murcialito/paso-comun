// Formulario de aviso con foto (historia #369, ADR 0058; ADR de #369). Recibe el `documento` por
// inyección, como vista.js, y se prueba con un documento falso en Node. Todo con createElement y
// textContent: nada de HTML como cadena. No guarda nada: ni el código, ni el correo, ni el punto.
//
// crearFormularioAviso(documento, textos, acciones) -> {
//   mostrar(modelo), ponerFoto(i, url | null), ponerEstadoFotos(texto), ponerPunto(punto | null),
//   pidiendoPunto(activo), mostrarErrores(errores), mostrarEnviando(), mostrarExito(codigo),
//   mostrarNoDisponible(), mostrarFallo({texto, guardar}), ponerGuardar(estado),
//   mostrarReceptorNoAlcanzable(estadoGuardar), mostrarNoSePuedeGuardar(),
//   contenedorVerificacion(), cerrar()
// }
// `modelo`: {meses: [{valor, rotulo}], plantillas, nombresMes, responsable, informacionCompleta}.
// `acciones`: alElegirFotos(ficheros), alQuitarFoto(i), alPedirPunto(), alQuitarPunto(),
//   alEnviar(valores), alGuardar(valores), alVolver(), alCopiarCodigo(codigo).
// Historia #541 (ADR 0109 y 0111): el fallo dice si fue de conexión y, cuando reenviar más tarde
// puede servir, ofrece «Guardar en este dispositivo» (`estado` de `ponerGuardar`: "oculto",
// "activo" o "lleno"). Lo guarda app.js; esta vista no guarda nada.

import { CONTRATO_USO_VISOR, CONTRATO_VISOR, rotuloDecada, textoPlantilla } from "./avisos.js";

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

    // Historia #541: aviso de que el servicio no responde, antes de rellenar nada.
    const conexion = crear("p", "pc-envio__conexion");
    conexion.setAttribute("id", "aviso-conexion");
    conexion.setAttribute("role", "status");
    conexion.setAttribute("hidden", "");
    formulario.appendChild(conexion);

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

    // Historia #541: «Guardar en este dispositivo», oculto hasta que un fallo o la comprobación
    // previa lo ofrecen.
    const bloqueGuardar = crear("div", "pc-envio__guardar");
    bloqueGuardar.setAttribute("hidden", "");
    const textoGuardar = crear("p", "pc-campo__ayuda", textos.guardarOfrecer);
    textoGuardar.setAttribute("id", "aviso-guardar-texto");
    const guardar = boton("pc-boton", textos.guardar, () => {
      if (r === null || r.enviando || r.guardar.getAttribute("disabled") !== null) return;
      acciones.alGuardar?.(valores());
    });
    guardar.setAttribute("id", "aviso-guardar");
    describir(guardar, "aviso-guardar-texto");
    bloqueGuardar.appendChild(textoGuardar);
    bloqueGuardar.appendChild(guardar);
    formulario.appendChild(bloqueGuardar);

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
      conexion,
      bloqueGuardar,
      textoGuardar,
      guardar,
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

  // Historia #541: «Guardar en este dispositivo» oculto, activo o desactivado por el tope.
  function ponerGuardar(estado) {
    if (r === null) return;
    if (estado !== "activo" && estado !== "lleno") {
      r.bloqueGuardar.setAttribute("hidden", "");
      return;
    }
    r.bloqueGuardar.removeAttribute("hidden");
    if (estado === "lleno") {
      r.textoGuardar.textContent = textos.limiteBorradores;
      r.guardar.setAttribute("disabled", "");
      r.guardar.setAttribute("aria-disabled", "true");
    } else {
      r.textoGuardar.textContent = textos.guardarOfrecer;
      r.guardar.removeAttribute("disabled");
      r.guardar.removeAttribute("aria-disabled");
    }
  }

  // Falla el envío: el texto lo elige app.js según el fallo (sin otro canal) y el formulario se
  // conserva. `guardar`: "oculto" | "activo" | "lleno" (o un booleano: activo u oculto).
  function mostrarFallo({ texto, guardar = "oculto" } = {}) {
    if (r === null) return;
    r.enviando = false;
    r.estado.textContent = texto ?? textos.noDisponible;
    r.enviar.removeAttribute("disabled");
    r.enviar.removeAttribute("aria-disabled");
    ponerGuardar(guardar === true ? "activo" : guardar === false ? "oculto" : guardar);
  }

  function mostrarNoDisponible() {
    mostrarFallo({ texto: textos.noDisponible, guardar: "oculto" });
  }

  // La comprobación previa no llega al servicio: se avisa arriba y se ofrece guardar; el
  // formulario sigue usable.
  function mostrarReceptorNoAlcanzable(estadoGuardar = "activo") {
    if (r === null) return;
    r.conexion.textContent = textos.receptorNoAlcanzable;
    r.conexion.removeAttribute("hidden");
    ponerGuardar(estadoGuardar);
  }

  // El navegador no deja guardar: se dice y el formulario no se toca.
  function mostrarNoSePuedeGuardar() {
    if (r === null) return;
    r.estado.textContent = textos.noSePuedeGuardar;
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
    mostrarFallo,
    ponerGuardar,
    mostrarReceptorNoAlcanzable,
    mostrarNoSePuedeGuardar,
    contenedorVerificacion,
    cerrar,
  };
}

// --- Lista de avisos guardados sin enviar (historia #541, ADR 0109 y ADR 0111) ------------
// Diálogo propio `#borradores` de index.html (patrón del aviso del modo recorrer, #410) y su
// control `#borradores-control` en la cabecera. Todo con createElement y textContent. El correo
// se vuelve a pedir en cada envío (nunca se guarda) y el código de aviso solo vive en la
// pantalla de éxito.
//
// crearListaBorradores(documento, textos, acciones) -> {
//   ponerControl(n), mostrar(items), ponerEstado(texto), mostrarEnviando(clave),
//   mostrarExito(codigo), valores(), contenedorVerificacion(), estaAbierta(), tecla(evento), cerrar()
// }
// `items`: [{clave, resumen (texto ya rotulado), fotos: [url]}].
// `acciones`: alAbrir(), alEnviar(clave, valores), alBorrar(clave), alCerrar(), alCopiarCodigo(codigo).
export function crearListaBorradores(documento, textos, acciones) {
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
  const conN = (plantilla, n) => String(plantilla).replaceAll("{n}", String(n));

  const dialogo = porId("borradores");
  const titulo = porId("borradores-titulo");
  const cuerpo = porId("borradores-cuerpo");
  const cerrarBoton = porId("borradores-cerrar");
  const control = porId("borradores-control");
  cerrarBoton.setAttribute("aria-label", textos.borradoresCerrar);
  cerrarBoton.addEventListener("click", () => acciones.alCerrar?.());
  control.addEventListener("click", () => acciones.alAbrir?.());
  dialogo.addEventListener("keydown", (evento) => tecla(evento));

  let r = null; // referencias de la lista abierta

  function ponerControl(n) {
    if (Number.isInteger(n) && n > 0) {
      control.textContent = conN(textos.borradoresTitulo, n);
      control.removeAttribute("hidden");
    } else {
      control.setAttribute("hidden", "");
    }
  }

  function mostrar(items) {
    titulo.textContent = conN(textos.borradoresTitulo, items.length);
    const estado = crear("p", "pc-borradores__estado");
    estado.setAttribute("role", "status");
    estado.setAttribute("aria-live", "polite");

    // Correo opcional: se vuelve a pedir en cada envío; no se guarda con el borrador.
    const campoCorreo = crear("div", "pc-campo");
    const etiqueta = crear("label", "pc-campo__etiqueta", textos.correoEtiqueta);
    etiqueta.setAttribute("for", "borradores-correo");
    const ayuda = crear("p", "pc-campo__ayuda", textos.correoAyuda);
    ayuda.setAttribute("id", "borradores-ayuda-correo");
    const correo = crear("input", "pc-campo__control");
    correo.setAttribute("type", "email");
    correo.setAttribute("id", "borradores-correo");
    correo.setAttribute("autocomplete", "email");
    correo.setAttribute("maxlength", String(CONTRATO_VISOR.correo_max));
    correo.setAttribute("aria-describedby", "borradores-ayuda-correo");
    campoCorreo.appendChild(etiqueta);
    campoCorreo.appendChild(ayuda);
    campoCorreo.appendChild(correo);

    const verificacion = crear("div", "pc-envio__verificacion");

    const lista = crear("ul", "pc-borradores__lista");
    lista.setAttribute("aria-labelledby", "borradores-titulo");
    const enviar = [];
    for (const item of items) {
      const li = crear("li", "pc-borradores__item");
      const fotos = crear("ul", "pc-fotos");
      item.fotos.forEach((url, k) => {
        const foto = crear("li", "pc-foto");
        const img = crear("img", "pc-foto__imagen");
        img.setAttribute("src", url);
        img.setAttribute("alt", textos.fotoAlt.replaceAll("{n}", String(k + 1)));
        foto.appendChild(img);
        fotos.appendChild(foto);
      });
      li.appendChild(fotos);
      li.appendChild(crear("p", "pc-borradores__resumen", item.resumen));
      const barra = crear("div", "pc-ficha__acciones");
      const botonEnviar = boton("pc-boton pc-boton--principal", textos.enviarBorrador, () => {
        if (r === null || r.enviando) return;
        acciones.alEnviar?.(item.clave, valores());
      });
      enviar.push(botonEnviar);
      barra.appendChild(botonEnviar);
      barra.appendChild(
        boton("pc-boton", textos.borrarBorrador, () => {
          if (r === null || r.enviando) return;
          acciones.alBorrar?.(item.clave);
        }),
      );
      li.appendChild(barra);
      lista.appendChild(li);
    }

    cuerpo.replaceChildren(estado, campoCorreo, verificacion, lista);
    r = { estado, correo, verificacion, enviar, enviando: false };
    dialogo.removeAttribute("hidden");
    titulo.focus?.({ preventScroll: true });
  }

  function habilitar(activos) {
    for (const b of r?.enviar ?? []) {
      if (activos) {
        b.removeAttribute("disabled");
        b.removeAttribute("aria-disabled");
      } else {
        b.setAttribute("disabled", "");
        b.setAttribute("aria-disabled", "true");
      }
    }
  }

  // Texto de estado (guardado, borrado, fallo...). Termina un envío en curso.
  function ponerEstado(texto) {
    if (r === null || r.estado === null) return;
    r.enviando = false;
    r.estado.textContent = texto;
    habilitar(true);
  }

  function mostrarEnviando(_clave) {
    if (r === null || r.estado === null) return;
    r.enviando = true;
    r.estado.textContent = textos.enviando;
    habilitar(false);
  }

  // Éxito: el código solo vive aquí; al cerrar la lista se descarta.
  function mostrarExito(codigo) {
    if (r === null || r.estado === null) return;
    r = { estado: null, correo: null, verificacion: null, enviar: [], enviando: false };
    const exito = crear("div", "pc-envio pc-envio--exito");
    const [antes, despues = ""] = textos.exito.split("{codigo}");
    const texto = crear("p", "ficha-texto");
    texto.setAttribute("role", "status");
    texto.appendChild(crear("span", "", antes));
    texto.appendChild(crear("code", "pc-codigo", codigo));
    texto.appendChild(crear("span", "", despues));
    exito.appendChild(texto);
    const barra = crear("div", "pc-ficha__acciones");
    barra.appendChild(boton("pc-boton", textos.copiarCodigo, () => acciones.alCopiarCodigo?.(codigo)));
    barra.appendChild(boton("pc-boton", textos.borradoresCerrar, () => acciones.alCerrar?.()));
    exito.appendChild(barra);
    titulo.textContent = textos.exitoTitulo;
    cuerpo.replaceChildren(exito);
    titulo.focus?.({ preventScroll: true });
  }

  function valores() {
    return { correo: String(r?.correo?.value ?? "") };
  }

  function contenedorVerificacion() {
    return r?.verificacion ?? null;
  }

  function estaAbierta() {
    return dialogo.getAttribute("hidden") === null;
  }

  // Tab y Mayús+Tab no salen del diálogo mientras está abierto. En el DOM real `children` es un
  // HTMLCollection (sin flatMap) y `tagName` llega en mayúsculas: se normalizan los dos.
  function tecla(evento) {
    if (evento?.key !== "Tab" || !estaAbierta()) return;
    const enfocables = [cerrarBoton, ...todos(cuerpo)].filter(
      (n) =>
        ["button", "input"].includes(String(n.tagName ?? "").toLowerCase()) &&
        n.getAttribute("disabled") === null &&
        n.getAttribute("hidden") === null,
    );
    if (enfocables.length === 0) return;
    const i = enfocables.indexOf(documento.activeElement);
    const ultimo = enfocables.length - 1;
    const siguiente = evento.shiftKey ? (i <= 0 ? ultimo : i - 1) : i === -1 || i === ultimo ? 0 : i + 1;
    evento.preventDefault?.();
    enfocables[siguiente].focus?.();
  }

  function todos(nodo) {
    return Array.from(nodo.children ?? []).flatMap((h) => [h, ...todos(h)]);
  }

  function cerrar() {
    const abierta = estaAbierta();
    r = null;
    cuerpo.replaceChildren();
    dialogo.setAttribute("hidden", "");
    if (abierta) control.focus?.();
  }

  return {
    ponerControl,
    mostrar,
    ponerEstado,
    mostrarEnviando,
    mostrarExito,
    valores,
    contenedorVerificacion,
    estaAbierta,
    tecla,
    cerrar,
  };
}

// --- Formulario del aviso de uso «aquí se pasaba» (historia #499, ADR 0098) --------------
// Vista hermana de `crearFormularioAviso`: mismo panel de la ficha, mismos componentes (campos,
// errores por campo con `aria-describedby` y `aria-invalid`, resumen en `role="alert"`, foco),
// sin texto libre ni punto. Todo con createElement y textContent. No guarda nada.
//
// crearFormularioUso(documento, textos, acciones) -> {
//   mostrar(modelo), ponerFoto(rol, url | null), ponerEstadoFoto(texto), mostrarErrores(errores),
//   mostrarEnviando(), mostrarExito(codigo), mostrarNoDisponible(texto), contenedorVerificacion(),
//   cerrar()
// }
// `modelo`: {decadas: [1990, 1980, ...], responsable, informacionCompleta}.
// `acciones`: alElegirFoto(rol, fichero), alQuitarFoto(rol), alEnviar(valores), alVolver(),
//   alCopiarCodigo(codigo).
// `valores`: {decada_desde, decada_hasta (enteros o null), modo, estado_actual (listas en el orden
//   de la lista cerrada), consentimiento_cita, mayor_14, correo}; las fotos las lleva app.js.
export function crearFormularioUso(documento, textos, acciones) {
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
  const sustituir = (plantilla, rol) => String(plantilla).replaceAll("{rol}", textos.roles[rol]);

  let r = null;

  function campoError(id) {
    const p = crear("p", "pc-campo__error");
    p.setAttribute("id", `uso-error-${id}`);
    p.setAttribute("hidden", "");
    return p;
  }

  function buscar(nodo, id) {
    if (nodo.getAttribute?.("id") === id) return nodo;
    for (const hijo of nodo.children ?? []) {
      const encontrado = buscar(hijo, id);
      if (encontrado) return encontrado;
    }
    return null;
  }

  function nodoInformacion(modelo) {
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

  // Un `<select>` de décadas con su etiqueta y su error.
  function campoDecada(modelo, clave, etiqueta) {
    const campo = crear("div", "pc-campo");
    const rotulo = crear("label", "pc-campo__etiqueta", etiqueta);
    rotulo.setAttribute("for", `uso-${clave}`);
    const select = crear("select", "pc-campo__control");
    select.setAttribute("id", `uso-${clave}`);
    select.setAttribute("aria-describedby", `uso-error-${clave}`);
    const vacia = crear("option", "", textos.decadaElige);
    vacia.setAttribute("value", "");
    select.appendChild(vacia);
    for (const decada of modelo.decadas) {
      const opcion = crear("option", "", rotuloDecada(decada, textos.decadaRotulo));
      opcion.setAttribute("value", String(decada));
      select.appendChild(opcion);
    }
    select.value = "";
    campo.appendChild(rotulo);
    campo.appendChild(select);
    campo.appendChild(campoError(clave));
    return { campo, select };
  }

  // Un grupo de casillas (selección múltiple) en un fieldset con leyenda.
  function grupoCasillas(clave, leyenda, valores, rotulos) {
    const grupo = crear("fieldset", "pc-campo pc-opciones");
    grupo.setAttribute("id", `uso-${clave}`);
    grupo.setAttribute("aria-describedby", `uso-error-${clave}`);
    grupo.appendChild(crear("legend", "pc-campo__etiqueta", leyenda));
    const casillas = {};
    for (const valor of valores) {
      const opcion = crear("div", "pc-opciones__opcion");
      const casilla = crear("input");
      casilla.setAttribute("type", "checkbox");
      casilla.setAttribute("id", `uso-${clave}-${valor}`);
      casilla.setAttribute("value", valor);
      const etiqueta = crear("label", "", rotulos[valor]);
      etiqueta.setAttribute("for", `uso-${clave}-${valor}`);
      opcion.appendChild(casilla);
      opcion.appendChild(etiqueta);
      grupo.appendChild(opcion);
      casillas[valor] = casilla;
    }
    grupo.appendChild(campoError(clave));
    return { grupo, casillas };
  }

  function mostrar(modelo) {
    const cuerpo = porId("ficha-cuerpo");
    const formulario = crear("form", "pc-envio");
    formulario.setAttribute("novalidate", "");
    formulario.setAttribute("aria-labelledby", "uso-titulo");
    const titulo = crear("h3", "pc-envio__titulo", textos.titulo);
    titulo.setAttribute("id", "uso-titulo");
    titulo.setAttribute("tabindex", "-1");
    formulario.appendChild(titulo);
    formulario.appendChild(crear("p", "ficha-aviso", textos.introduccion));

    const resumenErrores = crear("div", "pc-envio__errores");
    resumenErrores.setAttribute("role", "alert");
    resumenErrores.setAttribute("tabindex", "-1");
    resumenErrores.setAttribute("hidden", "");
    formulario.appendChild(resumenErrores);

    const desde = campoDecada(modelo, "decada_desde", textos.decadaDesdeEtiqueta);
    const hasta = campoDecada(modelo, "decada_hasta", textos.decadaHastaEtiqueta);
    formulario.appendChild(desde.campo);
    formulario.appendChild(hasta.campo);

    const modos = grupoCasillas("modo", textos.modoLeyenda, CONTRATO_USO_VISOR.modos, textos.modos);
    formulario.appendChild(modos.grupo);
    const estados = grupoCasillas(
      "estado_actual",
      textos.estadoLeyenda,
      CONTRATO_USO_VISOR.estados,
      textos.estados,
    );
    formulario.appendChild(estados.grupo);

    // Fotos: una por rol (antes y ahora), cada una opcional por separado.
    const campoFotos = crear("fieldset", "pc-campo");
    campoFotos.setAttribute("id", "uso-fotos");
    campoFotos.setAttribute("aria-describedby", "uso-ayuda-fotos uso-estado-fotos uso-error-fotos");
    campoFotos.appendChild(crear("legend", "pc-campo__etiqueta", textos.fotosLeyenda));
    const ayudaFotos = crear("p", "pc-campo__ayuda", textos.fotosAyuda);
    ayudaFotos.setAttribute("id", "uso-ayuda-fotos");
    campoFotos.appendChild(ayudaFotos);
    const entradas = {};
    const previas = {};
    for (const rol of CONTRATO_USO_VISOR.roles_foto) {
      const bloque = crear("div", "pc-campo");
      const etiqueta = crear("label", "pc-campo__etiqueta", sustituir(textos.fotoEtiqueta, rol));
      etiqueta.setAttribute("for", `uso-foto-${rol}`);
      const entrada = crear("input", "pc-campo__control");
      entrada.setAttribute("type", "file");
      entrada.setAttribute("id", `uso-foto-${rol}`);
      entrada.setAttribute("accept", "image/*");
      entrada.addEventListener("change", () => {
        const elegidos = Array.from(entrada.files ?? []);
        entrada.value = "";
        if (elegidos.length > 0) acciones.alElegirFoto?.(rol, elegidos[0]);
      });
      const previa = crear("div", "pc-fotos");
      bloque.appendChild(etiqueta);
      bloque.appendChild(entrada);
      bloque.appendChild(previa);
      campoFotos.appendChild(bloque);
      entradas[rol] = entrada;
      previas[rol] = previa;
    }
    const estadoFotos = crear("p", "pc-campo__ayuda");
    estadoFotos.setAttribute("id", "uso-estado-fotos");
    estadoFotos.setAttribute("aria-live", "polite");
    campoFotos.appendChild(estadoFotos);
    campoFotos.appendChild(campoError("fotos"));
    formulario.appendChild(campoFotos);

    // Correo opcional (el contrato lo admite).
    const campoCorreo = crear("div", "pc-campo");
    const etiquetaCorreo = crear("label", "pc-campo__etiqueta", textos.correoEtiqueta);
    etiquetaCorreo.setAttribute("for", "uso-correo");
    const ayudaCorreo = crear("p", "pc-campo__ayuda", textos.correoAyuda);
    ayudaCorreo.setAttribute("id", "uso-ayuda-correo");
    const correo = crear("input", "pc-campo__control");
    correo.setAttribute("type", "email");
    correo.setAttribute("id", "uso-correo");
    correo.setAttribute("autocomplete", "email");
    correo.setAttribute("maxlength", String(CONTRATO_USO_VISOR.correo_max));
    correo.setAttribute("aria-describedby", "uso-ayuda-correo uso-error-correo");
    campoCorreo.appendChild(etiquetaCorreo);
    campoCorreo.appendChild(ayudaCorreo);
    campoCorreo.appendChild(correo);
    campoCorreo.appendChild(campoError("correo"));
    formulario.appendChild(campoCorreo);

    // Edad y consentimiento: dos casillas separadas, las dos desmarcadas por defecto.
    const campoEdad = crear("div", "pc-campo pc-opciones__opcion");
    const edad = crear("input");
    edad.setAttribute("type", "checkbox");
    edad.setAttribute("id", "uso-mayor14");
    edad.setAttribute("aria-describedby", "uso-error-mayor_14");
    const etiquetaEdad = crear("label", "", textos.edad);
    etiquetaEdad.setAttribute("for", "uso-mayor14");
    campoEdad.appendChild(edad);
    campoEdad.appendChild(etiquetaEdad);
    campoEdad.appendChild(campoError("mayor_14"));
    formulario.appendChild(campoEdad);

    const campoConsentimiento = crear("div", "pc-campo pc-opciones__opcion");
    const consentimiento = crear("input");
    consentimiento.setAttribute("type", "checkbox");
    consentimiento.setAttribute("id", "uso-consentimiento");
    consentimiento.setAttribute("aria-describedby", "uso-ayuda-consentimiento");
    const etiquetaConsentimiento = crear("label", "", textos.consentimiento);
    etiquetaConsentimiento.setAttribute("for", "uso-consentimiento");
    const ayudaConsentimiento = crear("p", "pc-campo__ayuda", textos.consentimientoAyuda);
    ayudaConsentimiento.setAttribute("id", "uso-ayuda-consentimiento");
    campoConsentimiento.appendChild(consentimiento);
    campoConsentimiento.appendChild(etiquetaConsentimiento);
    campoConsentimiento.appendChild(ayudaConsentimiento);
    formulario.appendChild(campoConsentimiento);

    formulario.appendChild(nodoInformacion(modelo));

    const verificacion = crear("div", "pc-envio__verificacion");
    formulario.appendChild(verificacion);

    const estado = crear("p", "pc-envio__estado");
    estado.setAttribute("aria-live", "polite");
    formulario.appendChild(estado);

    // El aviso fijo, visible junto al botón de enviar (nunca en un desplegable).
    formulario.appendChild(crear("p", "ficha-aviso pc-envio__aviso-fijo", textos.avisoFijo));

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
      resumenErrores,
      desde: desde.select,
      hasta: hasta.select,
      modos: modos.casillas,
      estados: estados.casillas,
      entradas,
      previas,
      estadoFotos,
      correo,
      edad,
      consentimiento,
      verificacion,
      estado,
      enviar,
      enviando: false,
      controles: {
        decada_desde: desde.select,
        decada_hasta: hasta.select,
        modo: modos.casillas[CONTRATO_USO_VISOR.modos[0]],
        estado_actual: estados.casillas[CONTRATO_USO_VISOR.estados[0]],
        fotos: entradas[CONTRATO_USO_VISOR.roles_foto[0]],
        correo,
        mayor_14: edad,
      },
      descritos: {
        decada_desde: desde.select,
        decada_hasta: hasta.select,
        modo: modos.grupo,
        estado_actual: estados.grupo,
        fotos: campoFotos,
        correo,
        mayor_14: edad,
      },
      urls: {},
    };
    titulo.focus?.({ preventScroll: true });
  }

  const marcados = (casillas) =>
    Object.keys(casillas).filter((valor) => casillas[valor].checked === true);

  function entero(valor) {
    return valor === "" || valor === undefined || valor === null ? null : Number(valor);
  }

  function valores() {
    return {
      decada_desde: entero(r.desde.value),
      decada_hasta: entero(r.hasta.value),
      modo: marcados(r.modos),
      estado_actual: marcados(r.estados),
      consentimiento_cita: r.consentimiento.checked === true,
      mayor_14: r.edad.checked === true,
      correo: String(r.correo.value ?? ""),
    };
  }

  function ponerFoto(rol, url) {
    if (r === null || !CONTRATO_USO_VISOR.roles_foto.includes(rol)) return;
    r.urls[rol] = url;
    const previa = r.previas[rol];
    previa.replaceChildren();
    if (url === null) return;
    const item = crear("div", "pc-foto");
    const img = crear("img", "pc-foto__imagen");
    img.setAttribute("src", url);
    img.setAttribute("alt", sustituir(textos.fotoAlt, rol));
    item.appendChild(img);
    item.appendChild(
      boton("pc-boton pc-boton--texto", sustituir(textos.quitarFoto, rol), () =>
        acciones.alQuitarFoto?.(rol),
      ),
    );
    previa.appendChild(item);
  }

  function ponerEstadoFoto(texto) {
    if (r !== null) r.estadoFotos.textContent = texto;
  }

  function limpiarError(campo) {
    const p = r?.formulario && buscar(r.formulario, `uso-error-${campo}`);
    if (!p) return;
    p.textContent = "";
    p.setAttribute("hidden", "");
    r.descritos[campo]?.removeAttribute("aria-invalid");
  }

  // Errores con `aria-invalid` y `aria-describedby` por campo, un resumen en `role="alert"` y el
  // foco en el primer campo con error. Nunca repiten lo escrito.
  function mostrarErrores(errores) {
    if (r === null) return;
    for (const campo of Object.keys(r.descritos)) limpiarError(campo);
    r.resumenErrores.replaceChildren();
    if (errores.length === 0) {
      r.resumenErrores.setAttribute("hidden", "");
      return;
    }
    r.resumenErrores.appendChild(crear("p", "", textos.erroresResumen));
    const lista = crear("ul", "");
    for (const { campo, texto } of errores) {
      lista.appendChild(crear("li", "", texto));
      const p = buscar(r.formulario, `uso-error-${campo}`);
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

  function mostrarEnviando() {
    if (r === null) return;
    r.enviando = true;
    r.estado.textContent = textos.enviando;
    r.enviar.setAttribute("disabled", "");
    r.enviar.setAttribute("aria-disabled", "true");
  }

  // Falla el envío: el texto lo elige app.js según el motivo; el formulario se conserva.
  function mostrarNoDisponible(texto) {
    if (r === null) return;
    r.enviando = false;
    r.estado.textContent = texto ?? textos.noDisponible;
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
    ponerEstadoFoto,
    mostrarErrores,
    mostrarEnviando,
    mostrarExito,
    mostrarNoDisponible,
    contenedorVerificacion,
    cerrar,
  };
}
