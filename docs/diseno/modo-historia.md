# Modo Historia: cortina entre un vuelo antiguo y la ortofoto (historia #864)

Decisiones técnicas en el [ADR 0161](../adr/0161-modo-historia-cortina-entre-vuelo-historico-y-ortofoto-actual.md). Capturas finales en [`capturas/modo-historia-864/`](capturas/modo-historia-864/).

## Problema
- Para saber si un camino existía antes hay que abrir un tramo y su reproductor (#862): se ve un recorte, vuelo a vuelo, nunca el terreno alrededor ni a la vez que el de hoy.
- Sobre una foto, el trazo de los otros modos (grueso, con halo y relleno) tapa justo lo que se quiere mirar.
- El cambio de fondo de los otros modos no sirve para comparar: o una foto o la otra.

## Principios
1. Una sola comparación, legible de un vistazo: **izquierda, el vuelo; derecha, hoy**. Lo dice una línea en la tarjeta y un rótulo junto al tirador.
2. El mapa manda: la cortina recorre todo el mapa visible y no tapa avisos, atribuciones ni la ficha.
3. Indicio, nunca prueba: aviso fijo («Las imágenes muestran el terreno…; no prueban por sí solas un corte del camino») e indicios apagados al entrar.
4. Nada que no se use: no se piden teselas lejos, fuera del municipio ni en otro modo.

## Pantalla
**Escritorio (1440×900).** Panel izquierdo de siempre; bajo los ajustes, la tarjeta «¿Cómo era antes?» (línea, selector «Vuelo de la izquierda», botón «Ver cómo ha cambiado», pista y aviso). La línea vertical blanca cruza el mapa; el tirador redondo (44 px) va a 2/3 del alto, con el periodo a su izquierda. Ficha de tramo a la derecha, como en los demás modos; la cortina se reparte el hueco entre panel y ficha.

**Móvil (390×844).** Tarjeta compacta encima de los ajustes del dock, los modos abajo. El tirador va justo encima de la hoja y del botón «Fuentes» (64 px por encima del dock), al alcance del pulgar. Con la ficha abierta, la cortina sigue sobre la parte de mapa que queda arriba y el botón del reproductor está en la ficha.

## Componentes
- **Franja de la cortina** (`.pc-cortina`): `input type=range` nativo, pista transparente, tirador oscuro (`--cortina-tirador`) con chevrones y borde blanco (`--cortina-linea`), foco visible en el tirador.
- **Línea** (`.pc-cortina-linea`): 3 px blanca con halo (`--cortina-halo`), del mapa, sin eventos.
- **Rótulo del vuelo** (`.pc-cortina__vuelo`): píldora con el periodo, a la izquierda del tirador.
- **Tarjeta** (`.pc-historia`): título, línea, selector, botón (`.pc-boton`), pista y aviso.
- **Paleta `hiloFino`**: colores de «hilo roto», trazo al 60 % y relleno al 40 %.
- Tokens nuevos en `css/tokens.css` (y en `docs/design-system/`): `--cortina-linea`, `--cortina-halo`, `--cortina-tirador`. El tirador negro con borde blanco contrasta más de 3:1 con cualquier foto (blanco sobre negro, 16:1; el borde es el que separa del fondo).

## Estados
| Estado | Qué se ve |
|---|---|
| Sin municipio o sin tabla de vuelos | Tarjeta con «Acércate a un municipio con datos para comparar vuelos.»; sin línea ni tirador; ninguna tesela pedida. |
| Cargando | «Cargando…» (texto común del visor) mientras llega la colección del municipio. |
| Lejos (zoom < 13) | «Acércate más para ver la cortina.»; sin línea (no diría la verdad). |
| Lista | Línea, tirador, selector con los vuelos del IGN, botón activo si hay tramo abierto. |
| Sin tramo | Botón con `aria-disabled` y la pista «Elige un tramo en el mapa para ver cómo ha cambiado.» |
| Reproductor abierto | La franja se oculta; al cerrar vuelve. |
| Error de teselas | Las del vuelo fallidas dejan ver la ortofoto; desde #912, una línea `role="status"` en la tarjeta (tras la línea izquierda/derecha, sin toast ni bloqueo) dice «No se ha podido cargar el vuelo de la izquierda ahora mismo. La ortofoto actual sigue a la derecha.», una vez por capa y solo con la marca `HISTORIA_AVISO_VUELO_VALIDACION`; se oculta al cambiar de vuelo, modo o municipio. Los rótulos fallidos no avisan. Capturas: `capturas/aviso-vuelo-912/`. |

## Qué resuelve de la issue
- CA1–CA2: cuarto modo, ortofoto de base y vuelo más antiguo por defecto, línea izquierda/derecha.
- CA3: tirador nativo de 44 px, recorte que sigue al mapa, sin desborde (la franja mide lo visible).
- CA4–CA5: una capa del vuelo en curso con su atribución; nada fuera de zoom ni de municipio.
- CA6: el botón abre el reproductor de #862.
- CA7: trazo fino, indicios apagados, avisos y atribuciones visibles.
- CA8: `vuelo=` en el enlace.
- CA9: orden selector → cortina → botón, anuncio «Modo Historia», sin animaciones.
- Pendientes del refinador: IDEM fuera de la cortina (no declara 3857); en móvil, línea vertical con tirador abajo; limitada al municipio (`bounds`).
