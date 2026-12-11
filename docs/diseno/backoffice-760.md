# Backoffice: portada por municipio, mapa, motivo y glosario (historia #760)

Diseño de la interfaz del backoffice de revisión tras #760. Las decisiones técnicas están en el
ADR 0134; aquí va lo que se ve y por qué.

## Problemas de antes

Salen de la sesión del fundador revisando Villaconejos:

- La portada era la cola de candidatos de todos los municipios, y los municipios salían por su
  código INE. Con más municipios no escala.
- Los indicios tenían una página aparte, enlazada desde una barra.
- No se podía elegir un caso en un mapa.
- El motivo de un rechazo propio no se volvía a ver.
- Los términos internos no se explicaban: `candidato_corte@2`, «apoya existencia_previa», «conjunto validacion-v1».
- La caja de decisión iba antes que el resumen.
- La franja de fuentes de la ficha ocupaba media pantalla en móvil.
- El aviso de principio era un bloque destacado que empujaba el contenido.
- La mayoría de las fichas de indicio no tenían ninguna ortofoto.

## Principios

- **Primero el municipio, luego el caso.** Se busca un municipio y dentro se elige qué revisar.
- **Lo que hay que leer va antes que lo que hay que decidir.** En la ficha, el resumen en lenguaje
  llano va primero y la caja de decisión después, tanto en el DOM como en pantalla.
- **Nada depende solo del color.** Los estados llevan texto y los marcadores llevan forma y letra.
- **El aviso siempre se lee.** Es una línea pequeña con icono, nunca un botón que lo esconde.
- **Nada de HTML inyectado.** Todo se construye con `createElement` y `textContent`, y el mapa
  no tiene popups. La prueba estática de #394 CA11 los prohíbe.

## Estructura

**Portada (`/`).**

- Arriba van el título y el aviso, y debajo un buscador con recuento anunciado (`aria-live`).
- La lista de municipios lleva su nombre, provincia y comunidad.
- Sin coincidencias dice «Sin resultados».
- En móvil es una sola columna, con el buscador a todo el ancho.

**Municipio (`/municipio?municipio=…`).**

- La miga de pan vuelve a la portada. Debajo van el nombre del municipio (h1) con su provincia y comunidad, y el aviso.
- Hay dos pestañas ARIA: «Indicios» y «Tramos a verificar», cada una con su recuento.
- Un conmutador «Lista / Mapa» (`aria-pressed`) cambia de vista.
- La vista lista son las colas de siempre, con sus filtros.
- En la vista mapa:
  - En escritorio, el mapa ocupa el ancho y la tarjeta del caso elegido va a la derecha.
  - En móvil, el mapa ocupa el 52 % del alto y la tarjeta va debajo.
  - La leyenda de estados va encima, con símbolo y texto corto.
  - La tarjeta muestra el rótulo, el estado, la confianza y el enlace a la ficha.
- Municipio, pestaña, vista, zona del mapa y caso elegido viajan en la URL. La ficha los recibe en `desde`, y «Volver» devuelve al mismo encuadre con el caso resaltado.

**Ficha (candidato e indicio).**

- Primero va el enlace «Volver».
- Después vienen el título y el aviso, el resumen, la ficha publicada (indicios) y la caja de decisión.
- Al final están el mapa, las imágenes y el resto de secciones.
- La franja de fuentes del mapa está plegada tras un botón con icono. Las atribuciones de los fondos siguen dentro del mapa.

**Decisión.**

- Sin cambios en el flujo.
- Debajo de «Tu decisión» sale «Tu motivo», tal como se escribió. Si la huella ha cambiado, va marcado «de una versión anterior».
- En indicios hay una casilla «Estrechamiento: requiere deslinde». Solo vale con «aprobado»; con «rechazado» se avisa y no se envía.

## Componentes

| Componente | Módulo | Notas |
|---|---|---|
| Buscador de municipios | `vista-portada.js`, `portada.js` | Coincidencia sin tildes ni mayúsculas, por nombre y por INE. |
| Pestañas | `vista-municipio.js` | `role=tablist`; flechas izquierda/derecha; recuento o «—» mientras carga. |
| Marcador de estado | `mapa-municipio.js` | `divIcon` con nodo propio: un símbolo por estado (• pendiente, ✓ aprobado, ✕ rechazado, ? dudoso, ! en disputa, ↻ caducada, ■ completo) además del color; `title` con el estado en texto. |
| Tarjeta del caso | `vista-municipio.js` | `aside` con `aria-live`; vacía dice «Elige un caso en el mapa para ver su resumen.». |
| «?» del glosario | `vista-guia.js` | Botón con `aria-expanded` que muestra una nota (`role=note`) en la misma línea del término. |
| Plegable | `vista-guia.js` | Botón con icono y `aria-expanded`; panel `hidden`. |
| Aviso de principio | CSS `.pc-ficha-aviso` | Texto `--text-sm` con un «i» en círculo (`::before`, sin leerse dos veces). |

Solo se usan tokens de `css/tokens.css`, que es una copia de `site/`. No hay colores literales.

## Estados

- **Cargando:** «Cargando la lista de municipios…», y las pestañas muestran «—».
- **Vacío:** «Sin resultados» en el buscador, y en el municipio «sin paquetes desplegados» por colección, sin romper la otra.
- **Error:** el mensaje fijo de la cola de siempre, por colección.
- **Sin posiciones:** con un índice sin `centro`, la vista mapa lo dice y deja la lista.
- **Sin imágenes:** un indicio sin ventana publicada enseña las imágenes de revisión con su aviso. Un hueco que no carga dice «Imagen no disponible». Un tramo largo avisa de que solo se ven cuatro ventanas.

## Textos con marca

El glosario (`GLOSARIO`) y los dos avisos de las imágenes de revisión (`TEXTOS_GUIA`) explican la
evidencia, así que llevan la marca del fundador por huella (`GUIA_VALIDACION`) y un interruptor
(`GUIA_VALIDADA`). Sin marca, la ficha queda como antes: sin «?» y sin imágenes de revisión. Los
rótulos de navegación (`TEXTOS_NAVEGACION`) no llevan marca.

## Capturas

Se sacan con `infra/revision-worker/test/capturar-municipio.mjs` y el glosario encendido solo en el guion (`GUIA=1`). Los paquetes son sintéticos y los WMS se desvían a una imagen neutra.

| | |
|---|---|
| ![Portada, escritorio claro](capturas/backoffice-760/backoffice-760-portada-escritorio-claro.png) | ![Buscador, móvil oscuro](capturas/backoffice-760/backoffice-760-portada-buscar-movil-oscuro.png) |
| ![Municipio en mapa, escritorio claro](capturas/backoffice-760/backoffice-760-municipio-mapa-escritorio-claro.png) | ![Municipio en lista, móvil claro](capturas/backoffice-760/backoffice-760-municipio-lista-movil-claro.png) |
| ![Ficha de indicio, escritorio oscuro](capturas/backoffice-760/backoffice-760-ficha-indicio-escritorio-oscuro.png) | ![Decisión con motivo y calificativo, móvil claro](capturas/backoffice-760/backoffice-760-ficha-indicio-decision-movil-claro.png) |
| ![Imágenes de revisión, escritorio claro](capturas/backoffice-760/backoffice-760-ficha-revision-escritorio-claro.png) | ![Franja de fuentes plegada, móvil oscuro](capturas/backoffice-760/backoffice-760-ficha-mapa-fuentes-movil-oscuro.png) |

## Qué resuelve de la issue

| Criterio | Dónde |
|---|---|
| CA1, CA2, CA7 | Vista mapa del municipio, `centro` en los índices, vuelta con `desde` |
| CA3 | Plegable de la franja de fuentes |
| CA4–CA6 | Portada, pestañas y estados vacíos |
| CA8, CA9, CA18 | «Tu motivo» y `…/mi-nota` |
| CA10–CA12, CA19 | Imágenes de revisión |
| CA13 | Aviso en línea |
| CA14 | Glosario con marca |
| CA15 | Orden de la ficha |
| CA20–CA22 | Calificativo |
