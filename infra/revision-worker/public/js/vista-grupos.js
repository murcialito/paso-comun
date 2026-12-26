// Marca de un grupo de tramos en la fila de la cola de indicios (historia #1026, hija C de
// #1018). Solo createElement y textContent; el `documento` se inyecta. Los textos llegan en
// `gruposTextos` (`TEXTOS_GRUPOS`); con el interruptor apagado no se llama.

export function marcaGrupo(documento, gruposTextos) {
  const marca = documento.createElement("span");
  marca.className = "pc-cola__grupo";
  marca.textContent = ` · ${gruposTextos.marca_fila}`;
  marca.setAttribute("data-grupo", "si");
  return marca;
}
