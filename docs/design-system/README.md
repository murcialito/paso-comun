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

## Páginas de texto y navegación común

Componentes añadidos por la historia #602 (ADR 0108) en `site/css/paginas.css`, la plantilla común de Divulgación y de las páginas informativas (Quiénes somos, Cómo funciona, Colabora y Contacto). No están en el paquete original. Usan solo tokens de `tokens.css`, que no cambia. La única variable nueva es local a la hoja: `--pc-columna: 49rem`, el ancho de lectura (unos 70 caracteres) que comparten el cuerpo y el pie.

- `pc-sitio-cabecera`: logo (lleva al mapa) y navegación. En escritorio, `pc-sitio-nav` muestra los seis enlaces en línea; la página actual lleva `aria-current` en `--color-accent` sobre `--color-accent-soft`.
- `pc-menu`: un `<details>` con `pc-menu__boton` («Menú», píldora con borde `--color-muted`, que da 3:1 frente al fondo) y `pc-menu__lista`. En las páginas de texto solo se ve por debajo de 900 px: se superpone al contenido, con filas de `--tap` + `--space-1` y la actual marcada con una barra de 4 px. El visor usa el mismo componente en su tarjeta (`site/estilo.css`), como icono en móvil, con el panel `pc-menu__panel` flotante.
- `pc-pagina`: el cuerpo, con un solo `h1`, `h2` con ancla y `pc-pagina__entradilla`.
- `pc-nota`: aviso en colores de nota con borde izquierdo de 4 px; nunca rojo.
- `pc-en-esta-pagina`: índice de una página larga (`<nav aria-label="En esta página">`).
- `pc-fuentes` y `pc-fuente`: ficha de una fuente en un `<dl>` (qué aporta, fuente y licencia), sin tablas anchas.
- `pc-tarjetas` y `pc-tarjeta`: rejilla de tarjetas, una columna en móvil y dos en escritorio.
- `pc-estado--proximamente`: etiqueta de texto «Próximamente» en colores de nota. Lo disponible no lleva etiqueta.
- `pc-correo`: bloque con la dirección de correo grande, como `mailto:`.
- `pc-sitio-pie`: entidad, lema, los seis enlaces, correo, GitHub y licencias, en `--color-muted` sobre `--color-surface`.

Las páginas de texto no llevan JavaScript; el menú se abre y se cierra con el propio `<details>`. En el visor, Escape lo cierra y devuelve el foco al botón, y una pulsación fuera también lo cierra.

## Modos del visor

Componentes añadidos en `site/estilo.css` por la historia #856 (ADR 0154). No están en el paquete original. Diseño: [`../diseno/modos-visor.md`](../diseno/modos-visor.md).

- `pc-dock`: barra de modos, fila de ajustes y leyenda. En escritorio va en la tarjeta del panel, bajo el buscador; en móvil, abajo y a todo lo ancho (al alcance del pulgar), con la barra de modos en el borde inferior y el área segura del dispositivo.
- `pc-modos` y `pc-modos__boton`: un botón por modo con `aria-pressed`, en forma de pestaña (barra de 3 px de `--color-accent` en el pulsado). Mínimo `--tap` × `--tap`.
- `pc-ajuste`: interruptor de capas del modo (`role="switch"`), píldora con borde `--color-muted` (3:1) y marca `pc-ajuste__marca` cuando está activo. `pc-ajuste-fondo` y `pc-ajuste-fondo__opcion`: el segmento Mapa/Ortofoto con `aria-pressed`. `pc-mas`: el «+N capas» que abre la hoja (`aria-expanded`, `aria-controls`).
- `pc-leyenda` y `pc-leyenda__item`: leyenda compacta de las capas encendidas, con la muestra de la hoja.
- `pc-grupo--capas`: grupo de la hoja de capas (Oficiales, Actuales, Indicios, Contexto) con su `<legend>`.
- `pc-etiqueta-indicio`: rótulo «Indicio a verificar» del mapa (tooltip permanente de Leaflet, no interactivo, borde discontinuo de `--capa-indicio`).
- Paleta «hilo roto»: tokens `--capa-hilo-camino`, `--capa-hilo-camino-halo`, `--capa-hilo-indicio` y `--capa-hilo-indicio-halo` en `site/css/tokens.css` (claro y oscuro). `body[data-paleta="hiloRoto"]` los asigna a `--capa-vias`, `--capa-indicio` y `--capa-candidato`. Sin rojo ni bermellón; el ámbar es solo de indicios y tramos.

## Recorrido por los vuelos

Componentes de `site/estilo.css` añadidos por la historia #862 (ADR 0157). Diseño: [`../diseno/recorrido-vuelos.md`](../diseno/recorrido-vuelos.md). Sin tokens nuevos.

- `pc-recorrido`: escenario a pantalla completa (`--z-modal`) sobre `--color-surface-2`, con una columna centrada de 52 rem como mucho (`--recorrido-lado`). Cabecera, pie y tarjeta sobre `--color-surface`.
- `pc-recorrido__lienzo`, `pc-recorrido__img` y `pc-recorrido__trazo`: imagen (`object-fit: contain`) y trazo SVG en la misma caja. Trazo en `--capa-hilo-indicio` con halo `--capa-hilo-indicio-halo`, como el ámbar de los indicios.
- `pc-recorrido__cierre`: sello del último paso, píldora con borde discontinuo `--capa-hilo-indicio` y texto `--color-nota-fg` sobre `--color-nota-bg`.
- `pc-recorrido__tarjeta`: año (`--text-md`, `--text-xl` desde 600 px), línea del vuelo en `--color-muted`, botón de reproducir en `--color-accent` (44 px) y deslizador.
- `pc-recorrido__deslizador`, `pc-recorrido__marcas` y `pc-recorrido__tramo`: `input type="range"` transparente de 44 px de alto sobre las marcas (`--color-muted`; las ya vistas, `--color-accent`). `pc-recorrido__tramo--corte` es el hueco con dos rayas oblicuas antes de la serie reciente.
- `pc-ficha__recorrido`: botón de la ficha «Ver cómo ha cambiado», `pc-boton` con un triángulo de reproducir en `--color-accent`.

## Pestañas del visor

Componentes de `site/estilo.css` añadidos o cambiados por la historia #1126 (ADR 0181). Diseño: [`../diseno/pestanas-visor.md`](../diseno/pestanas-visor.md). Sin tokens nuevos.

- `pc-modos`: ahora son las pestañas Conoce, Recorre y Cuida (`aria-label="Pestañas del mapa"`). Usan tabindex itinerante: las flechas izquierda y derecha, Inicio y Fin mueven el foco entre ellas.
- `pc-conoce` y `pc-conoce__enlace`: la tarjeta de Conoce en el dock, tras la leyenda, con «Las vías, una a una» y «La historia de la red». Cada enlace va en `--color-accent`, en negrita, con una flecha detrás. Mínimo `--tap` de alto. Sustituye a la fila de invitación de la cabecera (`pc-invitacion`, retirada).
- `pc-ficha .pc-historia`: la tarjeta de la comparación de vuelos dentro de la ficha, entre la cabecera y el cuerpo, sobre `--color-surface-2`. `pc-historia__cerrar` es el botón de texto «Cerrar la comparación». Con `body[data-comparacion="abierta"]` se ocultan el ajuste de fondo y el botón de la ficha; en móvil, también el cuerpo de la ficha.
- `pc-fuentes__linea`, `pc-fuentes__entidades`, `pc-fuentes__boton` y `pc-fuentes__texto`: el pie de atribución de las hojas en móvil. Llevan las entidades en una línea y un botón «Fuentes» (`aria-expanded`, `aria-controls`) que despliega el texto literal. Escape lo pliega.
- `pc-atrib-entidades`: las entidades delante del botón «Fuentes» del mapa (`pc-atrib-control`, #884) en móvil. Si no caben en una línea pasan a dos, nunca cortados. En escritorio la atribución se ve íntegra.

### Tramos por comprobar sobre la vía pecuaria (#1126)

Punto claro `#f5f5f5` con contorno grafito `#24272a` (tokens `--capa-indicio`, `--capa-candidato`, `--capa-hilo-indicio` y sus `-halo`). Se ve sobre el azul de la vía en los dos temas, sobre la ortofoto y sobre el mapa, y sigue siendo neutro (#1108).
