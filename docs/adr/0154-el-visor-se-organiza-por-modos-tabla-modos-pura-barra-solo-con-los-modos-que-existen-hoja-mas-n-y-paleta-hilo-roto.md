# ADR 0154 — El visor se organiza por modos: tabla `MODOS` pura, barra solo con los modos que existen, hoja «+N» con las capas agrupadas y paleta «hilo roto» del modo Caminos

- Estado: propuesta (la acepta el fundador al aprobar la PR de #856)
- Fecha: 2026-12-21
- Historias: #856 (cierra #821). Hermanas que la amplían: #864 (Historia), #865 (Ruta), #866 (Evidencia). Enmienda el ADR 0051 §3 y amplía los ADR 0046 y 0145 §7. Diseño: [`docs/diseno/modos-visor.md`](../diseno/modos-visor.md).
- Número: 0147–0151 están reservados por issues abiertas; el 0152 lo usa #860 (PR #869) y el 0153 la historia #870 (PR #873); se toma el 0154.

## Contexto

La lista de interruptores del visor crece con cada fuente (nueve capas más el fondo) y en el móvil se come el mapa (#821). El fundador quiere elegir qué ver con un modo: Caminos, Historia, Ruta y Evidencia. El 21-12-2026 decidió: la barra muestra solo los modos que existen; las capas de contexto no pertenecen a ningún modo y solo se encienden desde la hoja «+N»; el modo Caminos enciende vías pecuarias, camino actual e indicios (`discrepancias` y `candidatos`). Ese mismo día aceptó los dos cambios visuales: en Caminos la vía pecuaria pasa a azul y los tramos e indicios a ámbar, y el fondo sigue en «Mapa» al entrar en un municipio.

## Decisión

1. **Tabla pura.** `site/modos.js` (sin DOM ni imports) define `MODOS` y `MODO_POR_DEFECTO = "caminos"`. Cada entrada: `id`, `nombre`, `capas` que enciende, `ajustes` de la fila, `fondo`, `paleta` y `etiquetas`. La barra se construye desde la tabla: un modo existe cuando tiene entrada. `validarModos` prohíbe capas de grupo `contexto` en cualquier modo, ajustes que nombran capas que el modo no enciende y fondos o paletas inexistentes. `app.js` la valida al arrancar (si falla, solo `console.error` y el visor sigue sin modos) y la inyecta en el controlador.
2. **Modo y cambios de la persona.** Elegir un modo aplica sus capas por la misma vía que el interruptor, su fondo, su paleta y sus rótulos. Lo que la persona cambie en la hoja o en la fila se conserva mientras no cambie de modo; al cambiar, se vuelve a lo del modo. Sin memoria entre sesiones.
3. **Fila y «+N».** Cada modo declara dos o tres ajustes (en Caminos: «Indicios a verificar», que enciende y apaga `discrepancias` y `candidatos` a la vez; «Camino actual»; y Mapa/Ortofoto). N = capas ofrecidas sin ajuste en la fila; no cambia al encender o apagar.
4. **Hoja de capas.** Es el panel `.pc-cuerpo` de siempre, HTML estático, con los interruptores agrupados por `grupo` (Oficiales, Actuales, Históricas, Indicios, Contexto; un grupo sin capas ofrecidas no se muestra; Históricas no tiene capas hoy y no está en el HTML). Ids, textos, recuentos y estados de cada fila no cambian; el formulario de capas pasa al principio de la hoja. En móvil la hoja plegada no se ve y se abre desde «+N»; en escritorio el panel sigue visible y solo se pliegan los interruptores.
5. **Leyenda** compacta fuera de la hoja: solo las capas visibles y cargadas, con la muestra de su fila.
6. **Enlace.** `modo=<id>` solo si no es el de por defecto; uno desconocido abre el de por defecto y el enlace se reescribe sin él. Sin `modo`, el enlace es el de siempre, byte a byte. La medición de visitas no lo lee.
7. **Paleta «hilo roto».** `estilos-capas.js` gana `PALETAS` (sustituciones de color y opacidad por clave; nunca de patrón ni grosor), y `BASE` sigue siendo la del sistema de diseño. En `hiloRoto` el camino (vía pecuaria) es el único color y lo que falta (indicios y tramos a verificar) es ámbar con su patrón de siempre; ningún color con croma ≥ 0,25 tiene tono < 35° o ≥ 330° (croma y tono de HSV, como el test). El ámbar (35°–75°) es solo de indicios y tramos. Las muestras de la hoja, la leyenda y la ficha siguen la paleta: `body[data-paleta="hiloRoto"]` de `estilo.css` reasigna `--capa-vias`, `--capa-indicio` y `--capa-candidato` (y sus halos) a cuatro tokens nuevos, `--capa-hilo-camino`, `--capa-hilo-camino-halo`, `--capa-hilo-indicio` y `--capa-hilo-indicio-halo`, en claro y oscuro, añadidos también al original de `docs/design-system/site/css/tokens.css` (copia idéntica, #114 CA4). Los demás tokens no cambian. Rótulo «Indicio a verificar» / «Tramo a verificar» en el mapa desde el zoom 15, no interactivo, uno por zona (se omiten los que caerían encima de otro) y no en los rasgos atenuados de los municipios vecinos.
8. **Fondo por modo (enmienda del ADR 0051 §3; matizado por la enmienda #980).** El fondo automático es el del modo, en España y en un municipio; en Caminos, «Mapa» (`IGNBase-gris`) al 72 % de opacidad sobre el fondo neutro, por CSS. La elección de la persona manda hasta cambiar de modo. Sin capa de fondo ni atribución nuevas.
9. **Accesibilidad.** Botones de modo con `aria-pressed` en un `role="toolbar"`; ajustes `role="switch"` con `aria-checked`; segmento de fondo con `aria-pressed`; objetivos ≥ 44 × 44 px; foco a la hoja al abrir (asa en móvil, primer interruptor en escritorio) y de vuelta a «+N» al cerrar; Escape cierra la hoja antes que la ficha; tocar fuera la cierra en móvil; el cambio de modo se anuncia en una región `aria-live` fuera de la hoja. Orden del DOM: modos, ajustes, leyenda (en móvil se pintan de abajo arriba).
10. **Hexagonal y aislamiento.** Solo `site/`. `mapa.js` sigue siendo el único que usa Leaflet; `controlador.js` y `config.js` no importan nada.

## Consecuencias

- Coste 0 €: sin datos, red, dependencias ni ficheros publicados nuevos.
- En el modo Caminos los indicios se ven de entrada (antes nacían apagados, #95): `visibleInicial` sigue `false` y el HTML sin `checked`; lo que los enciende es el modo. Las vías pecuarias pasan de ámbar a azul y los tramos a verificar de bermellón a ámbar solo en esa paleta; el kit, el GPX y QField no cambian.
- Al entrar en un municipio ya no se pasa solo a ortofoto en Caminos.
- El panel de escritorio pasa de 22rem a 23,5rem para que la fila quepa en dos líneas, como en el móvil.
- Un modo nuevo es una entrada en `MODOS` y, si hace falta, su paleta en `PALETAS` y su componente. Un campo nuevo de la tabla lo añade la historia que lo usa.
- Los tests de marcado de #85, #95, #114, #165, #166, #171, #185, #226, #355, #402, #633 y #825 se reescriben sobre la estructura nueva sin relajarlos.

## Enmienda (historia #866, 2026-12-21): modo Evidencia — sustituida por la enmienda #980

> La entrada `evidencia`, la paleta `hebras`, `FUENTE_CAPA` y el ajuste «Fuentes del mapa» ya no existen (ver «Enmienda #980»). Se deja el texto como historia; solo sigue vivo el campo `confianza`, que ahora lee Caminos.

- **Segunda entrada de `MODOS`**: `evidencia`, «Evidencia», mismas capas que Caminos, ajustes «Fuentes del mapa» (`vias_pecuarias` y `camino_actual` a la vez), «Indicios a verificar» y fondo; fondo «Mapa» (al 72 %, como Caminos); paleta `hebras`; rótulos en `discrepancias` y `candidatos`. Campo nuevo `confianza: true` (booleano; `validarModos` lo comprueba): el rótulo del mapa lleva la confianza en palabras y la leyenda, el bloque «Confianza del indicio».
- **Paleta `hebras`**: la de `hiloRoto` más el Camino actual en violeta (`#8f33ff` claro, `#ad33ff` oscuro; decisión del fundador del 22-12-2026, que descartó el verde azulado inicial `#009e73`/`#2fc3a0` porque se confundía con la cobertura a poco zoom). Elegido por la mayor distancia de color (ΔE en CIELAB, peor caso entre visión normal, deuteranopía, protanopía y tritanopía) con la vía azul, el ámbar, la cobertura, los montes y los fondos, en claro y oscuro, con contraste ≥ 3:1 con su halo. Solo color; patrón y grosor de siempre; mismo test de tono (sin rojo) y contraste 3:1 con el halo. Token nuevo `--capa-hebra-camino` (y `-halo`) en las tres copias de `tokens.css`; `body[data-paleta="hebras"]` reasigna `--capa-camino`. `BASE` no cambia.
- **Rótulo con confianza**: `Mapa.ponerEtiquetas` acepta, por capa, un texto o una función de las propiedades del rasgo; el controlador da `rotuloConConfianza(nombre, propiedades, "{nombre} · confianza {nivel}")`, que solo añade el sufijo con `baja|media|alta` (los mismos `CONFIANZAS` de la ficha). El reparto (uno por zona, no en atenuados, desde el zoom 15) no cambia.
- **Fuente → capa**: tabla literal `FUENTE_CAPA` en `controlador.js` (`via_pecuaria_oficial → vias_pecuarias`, `ign_red_transporte → camino_actual`). `hebrasConvergencia` da, alineada con las filas de `fichaConvergencia`, la muestra de la capa o `null`; la lista blanca de la tabla (#248) no cambia y la clave `fuente` nunca se muestra. La muestra se pinta en el `th` y solo se ve con `body[data-paleta="hebras"]`.
- **Frase de la leyenda**: «La confianza indica cuánta evidencia respalda el indicio. No es un dictamen.» Comprobada contra `descripcion_criterio` (compara trazados con una tolerancia según la precisión de cada fuente: la confianza mide cuánto respaldan las fuentes la diferencia) y contra la metodología publicada («resume cuánta evidencia lo respalda»): encaja, se mantiene la de la issue.
- **Ajuste «Fuentes del mapa»** (decisión del fundador, 22-12-2026): no «Fuentes», para no repetir el nombre accesible del botón «Fuentes» de la atribución plegada en móvil (#884), que es otro control.
- Sin datos, red ni ficheros publicados nuevos; coste 0 €.

## Enmienda (historia #865, 2026-12-22): modo Ruta

- **Tercera entrada de `MODOS`**: `ruta`, «Ruta», capas `vias_pecuarias`, `camino_actual` y `discrepancias`; ajustes «Indicios a verificar» y fondo; paleta `hiloRoto`. Campo nuevo `cinta: true` (booleano; `validarModos` exige que el modo incluya `vias_pecuarias` y `discrepancias`): el modo muestra la tarjeta de vía y la cinta de tramos. Detalle en el ADR 0159.

## Enmienda #980 (2026-12-24): se quita Evidencia y Caminos entra en el municipio con la ortofoto

Decisión del fundador (opción 1): «el modo evidencia es el que no entiendo» y «el modo caminos [...] creo que sea mejor con ortofoto una vez que se selecciona un área o municipio».

- **Evidencia queda sustituida.** `MODOS` vuelve a tres entradas, `caminos`, `ruta` e `historia`. Evidencia tenía las mismas capas y el mismo fondo que Caminos; solo cambiaban la paleta `hebras` (un color por fuente) y `confianza: true`, y nada lo explicaba en la interfaz. Dos colores para el mismo camino complicaban la leyenda. Se borran `PALETAS.hebras`, `body[data-paleta="hebras"]`, `--capa-hebra-camino*` (las tres copias de `tokens.css` y la del original del sistema de diseño siguen idénticas), `FUENTE_CAPA`, `hebrasConvergencia` y la muestra de color en el `th` de la tabla, y el ajuste «Fuentes del mapa». Si se echa de menos el color por fuente, es una historia aparte.
- **La confianza pasa a Caminos.** `caminos` lleva ahora `confianza: true`: el rótulo del mapa dice «· confianza alta|media|baja» y la leyenda lleva el bloque «Confianza del indicio» con su frase aprobada en #866. Ruta e Historia no. Un enlace antiguo con `modo=evidencia` cae por el camino de modo desconocido (§6): abre Caminos y se reescribe sin `modo`.
- **La tabla de la ficha no cambia.** `fichaConvergencia` sigue diciendo qué fuentes apoyan el indicio y cuáles no, con su fecha, en cualquier modo; solo desaparece la muestra de color.
- **Fondo de Caminos (§8).** Campo opcional nuevo `fondoMunicipio` (`validarModos` comprueba que el fondo exista). En Caminos vale `"ortofoto"`: al entrar en un municipio el fondo automático es la ortofoto con los rótulos `IGNBaseOrto` (ADR 0051 §10), y en la vista de España sigue «Mapa» al 72 %. Sin `fondoMunicipio`, el de municipio es `fondo` (Ruta mantiene «Mapa»; Historia, la ortofoto de siempre). La elección de la persona manda hasta cambiar de modo. El 72 % es solo del fondo «Mapa», por CSS: la ortofoto va al 100 %. Esto revierte la decisión del 21-12-2026 de que el fondo siguiera en «Mapa» en un municipio, por decisión del fundador del 24-12-2026. Sin capas, atribuciones ni licencias nuevas (la ortofoto y sus rótulos ya estaban, con su atribución junto al mapa).
- **Rojo sobre la ortofoto.** Los indicios (ámbar) y la vía pecuaria (azul) sobre la ortofoto se comprobaron con capturas en escritorio y móvil, en claro y oscuro (`docs/diseno/capturas/ortofoto-980/`); el resultado y el ajuste, si lo hubo, están en [`docs/diseno/modos-visor.md`](../diseno/modos-visor.md).

## Alternativas descartadas

- Mostrar los cuatro modos con «próximamente»: botones vacíos en un sitio público (decisión del fundador).
- Capas de contexto dentro de un modo: la barra crecería con cada fuente.
- Generar el panel desde `CONFIG.capas`: rompe la lección de #825 y decenas de tests sin ganar nada; el panel sigue estático.
- Cambiar `BASE`: rompería la copia fiel del sistema de diseño (#165) y cambiaría el aspecto de los modos futuros.
- `role="tablist"`: no hay paneles de pestaña; `aria-pressed` es más simple y correcto. Se pinta como pestañas, pero se anuncia como botones conmutables.
- Una capa de fondo monocroma nueva: proveedor y atribución nuevos para lo que ya da `IGNBase-gris`.
- Fila de ajustes con desplazamiento horizontal en el móvil: ocultaba el segmento de fondo; se prefiere que la fila salte a dos líneas.

## Valores iniciales a revisar con el fundador

No bloquean; cambiarlos es tocar una constante y anotarlo aquí.
- Colores de `hiloRoto` (azul `#0072b2`/`#56b4e9` para la vía pecuaria, ámbar `#e69f00`/`#f2b33d` para indicios y tramos) y la atenuación del fondo «Mapa» (opacidad 0,72).
- Zoom 15 para los rótulos del mapa y separación mínima entre rótulos (150 × 30 px).
- Qué muestra la tarjeta mínima en móvil (hoy, el aviso fijo).
- Ancho del panel de escritorio (23,5rem).
- (#866) Violeta del Camino actual en `hebras`; se parece algo a la capa de contexto de planeamiento (gris violáceo, apagada por defecto), de la que la separan el patrón y el relleno.

## Enmienda 2026-12-29 (historia #1108): el visor abre en conocer y recorrer

Decisión del fundador (épica #1107): al entrar, el visor invita a conocer y recorrer, no a vigilar.

1. **Capas por defecto.** Caminos y Ruta listan `discrepancias` y `candidatos` en `apagadas`, como ya hacía Historia. Un enlace a un tramo enciende su capa; como las capas por zona solo se piden encendidas (#878), al abrir un enlace con `tramo` se pide además el fichero de indicios del municipio.
2. **Un solo control**, «Estado de los caminos», el mismo objeto de ajuste en los tres modos. Lleva `cualquiera: true`: se muestra encendido si alguna de sus capas lo está y entonces las apaga todas. Sustituye a «Indicios a verificar» (§ de la tabla de modos). Ruta suma `candidatos` a sus capas. Con el control apagado, la cinta de Ruta es un trazo liso, sin leyenda ni «sin nada por comprobar», con una frase que dice cómo verlos. La hoja «+N» conserva un interruptor por capa como desglose, agrupados bajo el mismo nombre.
3. **Color neutro.** Indicios y tramos pasan a un gris neutro `#666c72` con halo blanco (contraste 5:1 con el halo y 3:1 con la superficie oscura, así las muestras sirven en los dos temas) en `BASE`, en los tokens y en el original del sistema de diseño; desaparecen el ámbar de `hiloRoto`/`hiloFino` y el bermellón de `candidato`. Se distinguen de vías y camino por patrón (puntos; raya y punto). Los tokens son los mismos en el backoffice (copia idéntica).
4. **Portada.** Lema, título, metadatos y dos entradas («Recorre una vía», «Las vías de la comarca»). En móvil se pliegan al entrar en un municipio, en Ruta o Historia o con una hoja abierta.
5. **Invitación** «¿Has pasado por aquí? Cuéntanos cómo está» en las fichas: enlace a `contacto/`, o el formulario existente si el aviso es posible. No guarda ni promete publicar nada.
6. **Grosor según el zoom** (petición del fundador en la PR de #1108). Los grosores de `BASE` son los de cerca (zoom 15 o más); de lejos se multiplican por un factor interpolado (`GROSOR_ZOOM`: 0,3 a zoom 9, 0,4 a 11, 0,65 a 13), con un mínimo de línea y de halo para conservar el contraste. El patrón y el orden de grosor entre capas no cambian. `mapa.js` repinta al terminar cada zoom. La zona de toque no adelgaza: las capas pulsables llevan una diana invisible de 16 px como mínimo (`dianaPulsables`).
7. **Cinta y revisados** (revisión de la PR). Los tramos revisados a mano no llevan km, así que la cinta no puede pintarlos: su gris dice «Sin marcas automáticas en las fuentes consultadas», no «nada», y una frase avisa de que los revisados se miran en el mapa. La cinta está encendida si lo está el control (cualquiera de sus dos capas).
