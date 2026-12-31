# ADR 0181 — Pestañas Conoce, Recorre y Cuida, y comparación de vuelos desde la ficha del tramo

- Estado: aceptado al fusionar la PR de #1126 (implementado en la historia #1126)
- Fecha: 2026-12-30
- Historia: #1126 (épica #1136). Enmienda los ADR 0154 (tabla `MODOS`), 0159 (modo Ruta) y 0161 (modo Historia); amplía el 0051 §8 (estado en el enlace). Diseño: [`docs/diseno/pestanas-visor.md`](../diseno/pestanas-visor.md).

## Contexto
El visor tenía tres modos (Caminos, Ruta, Historia), tres botones de invitación en la cabecera, un botón de GPS llamado «Recorrer», dos avisos a la vez y, en móvil, una atribución de siete líneas. Los nombres se parecían y no decían qué se podía hacer. El fundador aprobó el 2026-12-30 organizar el mapa en tres pestañas: Conoce, Recorre y Cuida.

## Decisión
1. **Tres entradas en `MODOS`**: `conoce` (por defecto: vías pecuarias y camino actual; ajustes «Camino actual» y fondo; campo nuevo `enlaces`), `recorre` (la de Ruta con su cinta; campo nuevo `seguimiento`) y `cuida` (tramos por comprobar encendidos al entrar, con confianza en rótulos y leyenda). El id es el valor de `modo=`. `validarModos` rechaza el campo `cortina`.
2. **La cortina deja de ser un modo**: es la comparación de la ficha de un tramo con tabla `recorrido`. Al abrirla se guardan el fondo y la paleta, se pone la ortofoto y `hiloFino` y se bloquea el ajuste de fondo; al cerrarla o cerrar la ficha se restauran; al cambiar de pestaña se cierra y manda la pestaña. La tarjeta vive en la ficha. Lo demás de ADR 0161 (lista blanca del WMS, recorte, control, atribución, zoom mínimo) no cambia.
3. **Una sola puerta a los vuelos**: la ficha ofrece «Ver cómo ha cambiado», que abre la comparación; dentro, «Ver vuelo a vuelo» abre el reproductor de ADR 0157. `historia=1` lo abre directamente.
4. **Sin memoria por pestaña**: cambiar de pestaña aplica sus valores, salvo la capa de la ficha abierta, el seguimiento GPS activo y la ficha misma.
5. **Enlace**: `normalizarEnlace` (pura, `enlace.js`) traduce `caminos`, `evidencia`, `ruta` e `historia` y los `tramo=` de indicio sin modo a la forma nueva. `vuelo=` va con `tramo=` y la comparación abierta, no con un modo. `via=` solo con `modo=recorre`.
6. **Cabecera sin invitaciones**: «Las vías, una a una» y «La historia de la red» pasan a una tarjeta de Conoce. El GPS se llama «Seguir mi posición» y solo se ofrece en Recorre o mientras está activo.
7. **Un solo aviso global**, el flotante (`.pc-avisos`), siempre visible, también sobre la ficha y el reproductor. Los avisos de la evidencia (ficha, imágenes, comparación, reproductor) se quedan.
8. **Atribución compacta en móvil**: una línea con las entidades (campo `entidad` de fondos, capas y cobertura) y un botón «Fuentes» con `aria-expanded` que despliega el texto literal. En escritorio, íntegra.

## Consecuencias
- Solo `site/`: sin datos, red, dependencias ni coste nuevos.
- Ya no se puede comparar un municipio entero sin elegir un tramo.
- Los enlaces antiguos siguen funcionando y se reescriben en la forma nueva. Los ids `caminos`, `ruta` e `historia` ya no están en `MODOS`.
- `HISTORIA_TEXTOS_VALIDACION` se renueva (botón del reproductor y textos nuevos de la comparación). `RECORRIDO_TEXTOS_VALIDACION` no cambia.
- Los tests de marcado de #85, #530, #856, #864, #865, #973, #980, #1108, #1109 y #1122 se reescriben sobre la estructura nueva sin relajarlos.
- #1127 (lista de Cuida) y #1128 (ficha en tres niveles) parten de esta tabla y de la comparación en la ficha.

## Notas de la implementación (#1126)
- El seguimiento GPS activo se marca con el `body[data-recorrer="activo"]` que ya ponía `vista.ponerRecorrer` (#408), no con un atributo nuevo `data-seguimiento`: es el mismo estado y no hacía falta otro nombre. `.pc-recorrer` se ve con `body[data-modo="recorre"]` o con ese atributo.
- Con la tabla de vuelos ya cargada, el enlace lleva el vuelo que se ve (el más antiguo por defecto), no solo el elegido: así el enlace copiado abre la misma comparación.
- Abrir otra ficha, volver a España o cambiar de municipio también cierra la comparación y restaura el fondo y la paleta de antes (`restaurar: true`), sin anunciarlo (`avisar: false`); después manda lo que viene.
- El aviso obligatorio de la licencia de vías pecuarias (`NOTICE`, ADR 0036: «es cartografía de carácter informativo, no un deslinde») no puede desaparecer del HTML. Va literal en la línea de licencias del pie del panel, como parte de la atribución de la capa («Vías pecuarias (Comunidad de Madrid, CC BY 4.0): es cartografía de carácter informativo, no un deslinde.»), sin rótulo «Aviso:» ni aspecto de aviso. Así el único aviso visible es `.pc-avisos` (CA8). Decisión de la revisión.
- Entidad del vuelo de la comparación (CA9, revisión): sale de su atribución por el dominio con que acaba, con la tabla cerrada `CONFIG.historia.entidades` (`ejercito.defensa.gob.es` → «Ejército de Tierra»; `scne.es` e `ign.es` → «IGN»). Un vuelo sin dominio conocido muestra su atribución entera. El vuelo por defecto (Orto-AMS 1956-1957) no es del IGN: la línea compacta dice «Ejército de Tierra · IGN …».
- La copia de los fondos del backoffice (`infra/revision-worker/public/js/config.js`) gana el mismo campo `entidad`, porque un test exige que sea copia fiel (#394).
- Color de los tramos por comprobar (comentario del fundador sobre las capturas): el gris grafito `#666c72` con halo blanco no se leía sobre el azul de la vía pecuaria. Ahora es un punto claro `#f5f5f5` con contorno grafito `#24272a`. Sigue siendo neutro (sin rojo ni ámbar, #1108), con contraste 4,6:1 sobre el azul `#0072b2`, 13:1 entre punto y contorno, y un contorno de 6:1 sobre el azul claro `#56b4e9` del tema oscuro. Patrón y grosor no cambian. Cambian igual los tokens `--capa-indicio`, `--capa-candidato` y `--capa-hilo-indicio` (y sus halos), en `site/`, en `docs/design-system/` y en las copias del backoffice, que los tests exigen idénticas.

## Enmienda (2026-12-31, historia #1129)
La tarjeta de Conoce lleva además el resumen del municipio elegido (vías, km, relatos y tramos por comprobar). Para contar, pide los indicios de ese municipio aunque su capa esté apagada, sin mostrarla.

## Enmienda (2026-12-31, historia #1147)
Recorre sirve sin tramos por comprobar a la vista. Sustituye a la barra lisa de #1108.
- Con «Estado de los caminos» apagado no hay cinta: tipo, municipios, longitud del eje si la hay, «Seguir esta vía», «Ver la ficha de la vía» y una línea que dice cómo ver los tramos. Encendido, la cinta va debajo, como antes.
- El seguimiento (`recorrer.js`) recibe la vía elegida y mide solo sus trozos. Sin vía elegida devuelve la cercana, nunca de una zona excluida, y la tarjeta la ofrece; no se elige sola.
- El controlador sabe si se sigue y qué vía está cerca, pero no la posición. La última posición se guarda solo en memoria, para volver a medir al cambiar de vía, y se olvida al dejar de seguir.
- Fuera: km en que se está, extremos, sentido y cruces (necesitan publicar la geometría del eje).
