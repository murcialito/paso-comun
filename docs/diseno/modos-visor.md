# Modos del visor: barra de modos y modo Caminos

Historia #856 (cierra #821). Decisiones técnicas en el [ADR 0154](../adr/0154-el-visor-se-organiza-por-modos-tabla-modos-pura-barra-solo-con-los-modos-que-existen-hoja-mas-n-y-paleta-hilo-roto.md). Capturas en [`capturas/modos-856/`](capturas/modos-856/).

## Problemas del visor anterior

- Al entrar en un municipio se veía una lista de nueve interruptores con descripción, recuento y estado: en móvil ocupaba media pantalla antes de ver el mapa.
- Los indicios, lo que el visor quiere enseñar, nacían apagados: había que encontrarlos en la lista.
- Vías pecuarias (verde), camino actual (crema) e indicios competían en color; nada decía cuál era «el camino» y cuál «lo que falta».
- No había leyenda compacta: la leyenda era la propia lista de capas.
- Las capas de contexto (montes, cauces, planeamiento, nomenclátor) tenían el mismo peso que las del caso de uso principal.

## Principios

1. **El mapa primero.** Lo que se ve sin tocar nada responde a «¿dónde se rompe un camino público?».
2. **Pocas decisiones a la vista.** Dos o tres ajustes del modo; el resto, detrás de «+N».
3. **El hilo roto.** El camino es el único color (azul); lo que falta es ámbar punteado con su rótulo. Nunca rojo: es un indicio, no una acusación.
4. **La tabla manda.** Un modo es una entrada de `MODOS` (`site/modos.js`); la barra, la fila y el enlace salen de ella. Solo se muestran los modos que existen (sin «próximamente»).
5. **Nada se pierde.** Todos los interruptores, recuentos, estados, avisos y atribuciones de antes siguen en la hoja, agrupados.

## Estructura de pantalla

**Móvil (375–899 px).** Tarjeta superior de siempre (logo, buscador, menú) y aviso fijo «no es un deslinde». Abajo, a todo lo ancho, el *dock*: leyenda compacta, fila de ajustes (Indicios a verificar · Camino actual · Mapa/Ortofoto · +N capas) y la barra de modos en el borde inferior, al alcance del pulgar. La atribución de Leaflet sube por encima del dock (`--modos-alto`). «+N» abre la hoja inferior con los interruptores agrupados; la ficha de un tramo sigue siendo su hoja inferior.

**Escritorio (≥ 900 px).** Panel lateral flotante (23,5 rem): cabecera, buscador, barra de modos (pestañas), fila de ajustes y leyenda; debajo, el ámbito del municipio, el aviso y el pie. Los interruptores se despliegan en el mismo panel con «+N» (encima del ámbito). La ficha sigue en su panel a la derecha; con la ficha abierta, el aviso fijo sube para no tapar «Recorrer».

## Componentes

- **Barra de modos** (`pc-modos`): un botón por modo, `aria-pressed`, estilo pestaña. Con un solo modo (hoy) ya cumple su papel: dice en qué modo estás y deja sitio a las hermanas (#864, #865, #866).
- **Fila de ajustes** (`pc-ajustes`): interruptores del modo (`role="switch"`), segmento de fondo y «+N capas» (`aria-expanded`, `aria-controls="panel-contenido"`). N = capas con datos que no están en un ajuste del modo.
- **Leyenda** (`pc-leyenda`): solo las capas encendidas y cargadas, con la misma muestra que la hoja.
- **Hoja de capas**: los interruptores de siempre, en grupos Oficiales, Actuales, Indicios y Contexto (Históricas existe en `CONFIG.grupos`, pero un grupo sin capas no se pinta). Se cierra con el asa, Escape, tocando fuera o al abrir una ficha; el foco entra en el asa (móvil) o en el primer interruptor (escritorio) y vuelve a «+N».
- **Rótulo de indicio** (`pc-etiqueta-indicio`): «Indicio a verificar» / «Tramo a verificar» desde el zoom 15, no interactivo, uno por zona.
- **Anuncio** (`#anuncio-modo`, `aria-live="polite"`): «Modo Caminos» al cambiar de modo (no al cargar).

## Estados

- **Cargando:** el dock aparece con la barra y la fila; la leyenda está oculta hasta que llega la primera capa; los estados de cada capa siguen en la hoja.
- **Vacío:** una capa sin trazados en el municipio no entra en la leyenda; si ninguna fila de un grupo está disponible, el grupo se oculta; «+N» cuenta solo las disponibles.
- **Error:** el mensaje de error de siempre; la capa fallida no entra en la leyenda.
- **Sin cobertura (vista de España):** el modo sigue activo; la leyenda queda vacía y oculta; el fondo es el del modo.

## Qué resuelve cada cosa (criterios de la issue)

| Criterio | Cómo |
|---|---|
| CA1 barra de modos | `pc-modos` abajo en móvil, `aria-pressed`, 44 px |
| CA2 Caminos enciende lo suyo | `MODOS.caminos.capas`; `visibleInicial` no cambia |
| CA3 hilo roto | `PALETAS.hiloRoto`, fondo «Mapa» atenuado, rótulos de indicio |
| CA4 fila de ajustes | `estadoAjustes` + `vista.ponerAjustes` + «+N» |
| CA5 hoja agrupada | `fieldset.pc-grupo--capas`; Escape, asa, toque fuera; foco |
| CA6 memoria dentro del modo | el controlador reaplica el modo solo al cambiarlo |
| CA7 contexto solo en la hoja | `validarModos` lo rechaza en un modo |
| CA8 leyenda | `leyendaDe` |
| CA9 enlaces | `?municipio=&tramo=` igual; `modo=` solo si no es el de por defecto |
| CA10 teclado y lector | botones nativos, orden del DOM, `#anuncio-modo` |
| CA11 escritorio | dock en el panel, sin desbordes a 375 ni a 1280 px |
| CA12 capturas | `capturas/modos-856/` |
| CA13–CA15 | ver el ADR 0154 y `tests/acceptance/test_historia_856.py` |

## Pendiente o a revisar

- Valores iniciales (zoom del rótulo, opacidad del fondo, tonos exactos) son los de la issue y se pueden ajustar sin tocar la estructura.
- En escritorio, el control de zoom de Leaflet queda muy pegado a «Recorrer» (ya pasaba antes de esta historia).

## Modo Evidencia (historia #866)

Capturas en [`capturas/evidencia-866/`](capturas/evidencia-866/). Decisiones técnicas en la enmienda #866 del [ADR 0154](../adr/0154-el-visor-se-organiza-por-modos-tabla-modos-pura-barra-solo-con-los-modos-que-existen-hoja-mas-n-y-paleta-hilo-roto.md).

**Problema.** En Caminos, el camino actual del IGN se pinta en crema y la tabla de la ficha no dice qué trazo del mapa corresponde a cada fuente: para responder «¿en qué se apoya este indicio?» hay que cruzar a ojo el mapa, la leyenda y la tabla. La confianza solo se lee al abrir la ficha.

**Principios.**
1. **Una hebra, un color, en todas partes.** Cada fuente que el mapa dibuja (vía pecuaria oficial en azul, Camino actual del IGN en violeta) tiene el mismo color en el mapa, en la leyenda y en su fila de la tabla de la ficha. Patrón y grosor de siempre: la hebra se distingue también sin color.
2. **Lo que falta, en ámbar y con su confianza escrita.** El indicio es lo único ámbar; su rótulo dice «Indicio a verificar · confianza alta» (en palabras, nunca un número).
3. **Mostrar, no juzgar.** El modo enseña qué fuentes aparecen y cuáles no; nunca quién tiene razón. La leyenda lo recuerda: «No es un dictamen.»

**Estructura.** La misma de Caminos: en móvil, el dock abajo (barra de modos, fila de ajustes y leyenda); en escritorio, el panel lateral. La fila tiene «Fuentes del mapa» (las dos hebras a la vez), «Indicios a verificar» y Mapa/Ortofoto, más «+N». La leyenda añade, bajo las hebras, el bloque «Confianza del indicio» con las tres muestras del punteado (alta, media, baja) y la frase; solo si la capa de indicios está encendida y cargada. La ficha no cambia salvo la muestra de la hebra encima del rótulo de las filas «Vía pecuaria oficial» y «Camino actual (IGN)».

**Estados.** Cargando y vacío: como en Caminos (sin indicio cargado no hay bloque de confianza). Error: la capa fallida no entra en la leyenda. Sin cobertura (España): leyenda vacía. Confianza ausente o desconocida: el rótulo dice solo «Indicio a verificar» y el trazo, el nivel menos enfático (como siempre).

| Criterio | Cómo |
|---|---|
| CA1 barra | segunda entrada de `MODOS`; `?modo=evidencia` |
| CA2 capas | las de Caminos; `validarModos` |
| CA3 hebras | `PALETAS.hebras`, tokens `--capa-hebra-camino*`, `body[data-paleta="hebras"]` |
| CA4 rótulo | `rotuloConConfianza` y `Mapa.ponerEtiquetas` con función por rasgo |
| CA5 leyenda | `confianzaEnLeyenda` + `vista.ponerLeyenda(entradas, confianza)` |
| CA6 tabla | `FUENTE_CAPA`, `hebrasConvergencia`, `.pc-convergencia__hebra` |
| CA7 ajustes | «Fuentes del mapa», «Indicios a verificar», fondo |
| CA8–CA11 | `tests/acceptance/test_historia_866.py` |
| CA12 capturas | `capturas/evidencia-866/` |

**Decisiones del fundador (22-12-2026).** El ajuste se llama «Fuentes del mapa», distinto del botón «Fuentes» de la atribución plegada en móvil (#884). El Camino actual pasa del verde azulado inicial, que a poco zoom se confundía con el contorno verde de la cobertura, a violeta (`#8f33ff` claro, `#ad33ff` oscuro): es el tono con más distancia de color, en el peor caso con y sin daltonismo, respecto de la vía azul, el ámbar, la cobertura, los montes y el fondo.
