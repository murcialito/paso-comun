# Sistema de diseño

Entregado por Claude Design el 2026-11-26 a partir del encargo del fundador. Es la fuente de verdad del diseño del visor: las historias lo integran en `site/`. Este directorio no se publica tal cual.

- `site/GUIA-DE-MARCA.md`: nombre, logo, color, capas del mapa, lenguaje y avisos obligatorios. La guía vigente del proyecto es [`../marca/GUIA-DE-MARCA.md`](../marca/GUIA-DE-MARCA.md) (copia idéntica).
- `site/css/tokens.css` y `site/css/tokens.json`: tokens de color, tipografía, espaciado y radios, en claro y oscuro.
- `site/css/componentes.css` y `site/componentes.html`: componentes del visor (cabecera, panel de capas, leyenda, atribución, avisos, ficha de evidencia y estados).
- `site/js/estilos-capas.js`: estilos de las capas para Leaflet (color, grosor, patrón y halo).
- `site/img/`, `site/favicon.svg`, iconos PNG, `site/og-image.png` y `site/site.webmanifest`: logo, favicons, iconos e imagen para redes.
- `site/fonts/LEEME.md`: cómo generar los WOFF2 de Atkinson Hyperlegible (SIL OFL 1.1). Los ficheros de fuente no vienen incluidos.

Licencia de los recursos de diseño: CC BY 4.0.

## Formulario

Componentes añadidos en `site/estilo.css` por la historia #369 (formulario de aviso con foto, ADR 0081). No están en el paquete original; usan solo tokens de `tokens.css`, que no cambia.

- `pc-envio`: el formulario dentro de la ficha (título, introducción, campos, información por capas y acciones). `pc-envio__errores` es el resumen de errores (`role="alert"`, colores de nota, nunca rojo); `pc-envio__estado`, el estado del envío (`aria-live="polite"`). No se llama `pc-aviso`: ese nombre es la nota fija «no es un deslinde» del sistema de diseño, que ninguna regla puede ocultar (#166 CA3).
- `pc-campo`: un campo con su `pc-campo__etiqueta` (siempre un `<label for>` o un `<legend>`), `pc-campo__ayuda` (texto de ayuda en `--color-muted`), `pc-campo__control` (selector, fichero y correo: alto mínimo `--tap`, borde `--color-muted`, que da 3:1 frente al fondo; `--color-line-strong` no) y `pc-campo__error` (asociado con `aria-describedby`; el control lleva `aria-invalid`).
- `pc-opciones`: radios y casillas con su etiqueta en una fila de alto mínimo `--tap` (`pc-opciones__opcion`), marcados con `--color-accent`.
- `pc-fotos` y `pc-foto`: vista previa de las fotos ya preparadas, con «Quitar la foto n».
- `pc-codigo`: el código de aviso en la pantalla de éxito, en `--font-mono` sobre `--color-accent-soft`.
- `pc-capas-info`: la información por capas (resumen visible y `<details>` con el resto).
- `pc-boton--principal`: el botón «Enviar» (`--color-on-accent` sobre `--color-accent`). `pc-boton[aria-pressed="true"]` marca el modo punto activo.
- Historia #541 (ADR 0111): `pc-envio__conexion` es el aviso de que el servicio no responde, arriba del formulario (`role="status"`, colores de nota); `pc-envio__guardar`, el bloque «Guardar en este dispositivo» con su explicación (el botón se desactiva con `disabled` y `aria-disabled` cuando hay 5 guardados). `pc-borradores` es el diálogo de los avisos guardados sin enviar (patrón del aviso del modo recorrer: caja `pc-borradores__caja`, cerrar con `aria-label`, Tab no sale del diálogo, Escape lo cierra), con `pc-borradores__lista`, `pc-borradores__item`, `pc-borradores__resumen` y `pc-borradores__estado`; `pc-borradores__control` es su botón en la cabecera, oculto sin borradores.

El foco es el anillo del sistema (`:focus-visible`, 3 px de `--color-focus`). Todo se maneja con teclado: Escape cancela el modo punto antes de cerrar la ficha.
