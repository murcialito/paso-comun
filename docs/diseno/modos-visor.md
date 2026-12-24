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

## Modo Evidencia (historia #866): retirado por #980

Evidencia tenía las mismas capas y el mismo fondo que Caminos; solo cambiaban un color por fuente (paleta «hebras») y la confianza en palabras. Nada lo explicaba en pantalla («el modo evidencia es el que no entiendo», fundador, 24-12-2026) y dos colores para el mismo camino complicaban la leyenda. Se quita: la barra vuelve a tener **Caminos, Ruta e Historia**. Las capturas de [`capturas/evidencia-866/`](capturas/evidencia-866/) quedan como historia.

## Caminos con confianza y con ortofoto en el municipio (historia #980)

Capturas en [`capturas/ortofoto-980/`](capturas/ortofoto-980/). Decisiones técnicas en la «Enmienda #980» del [ADR 0154](../adr/0154-el-visor-se-organiza-por-modos-tabla-modos-pura-barra-solo-con-los-modos-que-existen-hoja-mas-n-y-paleta-hilo-roto.md).

- **Confianza en Caminos.** El rótulo del mapa dice «Indicio a verificar · confianza alta|media|baja» y la leyenda lleva, bajo las capas, el bloque «Confianza del indicio» con las tres muestras del punteado y la frase «La confianza indica cuánta evidencia respalda el indicio. No es un dictamen.» (solo si el indicio está encendido y cargado). Ruta e Historia, sin ello.
- **Qué se apoya en qué.** La tabla de fuentes de la ficha sigue en cualquier modo (qué fuentes apoyan el indicio, cuáles no, con su fecha); ya no lleva muestra de color. La paleta de Caminos es la de siempre: vía pecuaria azul, indicios en ámbar.
- **Ortofoto al entrar en un municipio.** En España, Caminos sigue en «Mapa» (al 72 %, base casi monocroma); al elegir un municipio pasa a la ortofoto con los rótulos `IGNBaseOrto`, para ver sobre el terreno real lo que se señala. Si la persona elige fondo (Mapa/Ortofoto), manda hasta cambiar de modo. Ruta mantiene «Mapa»; Historia, la ortofoto.
- **Legibilidad sobre la foto (comprobada con capturas).** En escritorio (1440 px) y móvil (390 px), en claro y oscuro: la vía pecuaria azul con su halo oscuro se lee en todo tipo de terreno, el ámbar de los indicios se distingue del terreno de labor y de las tejas gracias al halo oscuro, y los rótulos son botones con fondo opaco. No hay rojo en la paleta (test de tono de #856). No hizo falta tocar `hiloRoto`; si algún día se pierde en una zona concreta, la salida es el grosor o el halo de esa paleta, no volver a «Mapa».
- **Pendiente.** El ámbar de un indicio muy corto (menos de 50 m) a zoom bajo es un punto pequeño sobre labor; la leyenda y el rótulo a zoom 15 lo compensan.

| Criterio | Dónde |
|---|---|
| CA1–CA2 barra y enlace antiguo | `MODOS`; `modo=evidencia` cae en Caminos |
| CA3 confianza | `caminos.confianza`; `rotuloConConfianza`; `confianzaEnLeyenda` |
| CA4 tabla de fuentes | `fichaConvergencia` (sin muestra) |
| CA5 fondo | `caminos.fondoMunicipio`; `fondoAutomatico(enMunicipio)` |
| CA6 legibilidad | `capturas/ortofoto-980/` |
| CA7 sin hebras | tokens (4 copias), `estilo.css`, `estilos-capas.js` |
| CA8 | ADR 0154 y este documento; `tests/acceptance/test_historia_980.py` |
