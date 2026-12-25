// Casillas de filtro de las listas de la cola (historia #841): «Solo pendientes» (marcada por
// defecto y recordada por navegador), «Solo a revisar de nuevo» y las extra de cada vista. Solo
// createElement y textContent; `documento` y `almacen` (objeto con getItem/setItem) se inyectan.
// Se guarda únicamente el booleano de la casilla, con clave por tipo de lista, nunca datos del caso.

export const CLAVE_PENDIENTES = "pc-solo-pendientes-";

// «Pendiente» = sin decisión propia vigente: nunca decidido o con la decisión caducada. Un grupo de
// tramos en conflicto o con la decisión en uno solo (#1026) cuenta como pendiente.
export const esPendiente = (fila) => fila.estado === "pendiente" || fila.estado === "caducada" || fila.estado === "conflicto" || fila.incompleto === true;

// `localStorage` del navegador, o `null` si no está disponible (modo privado, bloqueado...).
export function almacenNavegador() {
  try {
    return globalThis.localStorage ?? null;
  } catch {
    return null;
  }
}

function leer(almacen, clave) {
  try {
    const v = almacen?.getItem(clave);
    return v === "0" ? false : true;
  } catch {
    return true;
  }
}

function guardar(almacen, clave, valor) {
  try {
    almacen?.setItem(clave, valor ? "1" : "0");
  } catch {
    // Sin almacenamiento: la preferencia vale solo mientras dure la página.
  }
}

// `tipo`: `tramos` | `indicios` | `franjas`. `extra`: [[pasa(fila), sufijo, texto]] de la vista.
// Cada fila es `{ nodo, estado, ... }`. Devuelve el contenedor con las casillas, el recuento y el
// texto de «no queda nada pendiente».
export function crearFiltros({ documento, textos, almacen = null, tipo, filas, id, extra = [] }) {
  const el = (tag, clase = null, texto = null) => {
    const nodo = documento.createElement(tag);
    if (clase) nodo.className = clase;
    if (texto !== null) nodo.textContent = String(texto);
    return nodo;
  };
  const clave = CLAVE_PENDIENTES + tipo;
  const preferencia = leer(almacen, clave);
  const contenedor = el("div", "pc-cola-filtros");
  const recuento = el("p", "pc-cola-recuento");
  const vacio = el("p", "pc-ficha-nota pc-cola-vacio", textos.nadaPendiente);
  const cajas = [];
  const opciones = [
    [esPendiente, "", textos.soloPendientes, true],
    [(f) => f.estado === "caducada", "-revisar", textos.soloRevisar, false],
    ...extra.map(([pasa, sufijo, texto]) => [pasa, sufijo, texto, false]),
  ];

  const aplicar = () => {
    const activos = cajas.filter((c) => c.caja.checked).map((c) => c.pasa);
    let visiblesPendientes = 0;
    for (const fila of filas) {
      const oculta = activos.length > 0 && !activos.some((pasa) => pasa(fila));
      if (oculta) fila.nodo.setAttribute("hidden", "");
      else fila.nodo.removeAttribute("hidden");
      if (!oculta && esPendiente(fila)) visiblesPendientes += 1;
    }
    recuento.textContent = textos.recuentoPendientes.replace("{n}", String(visiblesPendientes)).replace("{m}", String(filas.length));
    const sinPendientes = filas.every((f) => !esPendiente(f));
    if (cajas[0].caja.checked && sinPendientes) vacio.removeAttribute("hidden");
    else vacio.setAttribute("hidden", "");
  };

  for (const [pasa, sufijo, texto, principal] of opciones) {
    const etiqueta = el("label", "pc-ficha-opcion");
    const caja = el("input");
    caja.setAttribute("type", "checkbox");
    caja.setAttribute("id", id + sufijo);
    if (principal) caja.checked = preferencia;
    etiqueta.appendChild(caja);
    etiqueta.appendChild(el("span", null, texto));
    caja.addEventListener("change", () => {
      if (principal) guardar(almacen, clave, caja.checked);
      if (caja.checked) {
        for (const c of cajas) if (c.caja !== caja) c.caja.checked = false;
      } else if (!principal) {
        // Al soltar una casilla excluyente vuelve a valer la preferencia guardada.
        cajas[0].caja.checked = leer(almacen, clave);
      }
      aplicar();
    });
    cajas.push({ caja, pasa });
    contenedor.appendChild(etiqueta);
  }
  contenedor.appendChild(recuento);
  contenedor.appendChild(vacio);
  aplicar();
  return contenedor;
}
