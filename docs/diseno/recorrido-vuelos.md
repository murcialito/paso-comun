# Recorrido por los vuelos de un tramo (historia #862)

Decisiones técnicas en el [ADR 0157](../adr/0157-reproductor-del-recorrido-escenario-de-fotogramas-deslizador-nativo-a-distancia-fija-ritmo-calculado-sin-estado-y-enlace-historia-1.md). Capturas en [`capturas/recorrido-862/`](capturas/recorrido-862/), hechas con una colección **sintética**: los datos de `recorrido` aún no están publicados (#880) y las imágenes de vuelo de las capturas son dibujos generados (llevan «IMAGEN SINTÉTICA»), no ortofotos.

## Problema
Hoy la ficha enseña las imágenes de comparación en una rejilla plegada: para ver cómo ha cambiado un sitio hay que abrir el desplegable, recorrer siete miniaturas y comparar a ojo. Quien recibe un enlace a un tramo no sabe por dónde empezar, y en el móvil las miniaturas son pequeñas.

## Principios
- **Una cosa cada vez**: un fotograma grande, su año y su atribución. El resto, quieto.
- **Se reproduce solo y se para en cualquier año**: el ritmo sale de los años (más pausa tras un salto largo); la persona toma el control con un toque.
- **Lenguaje de indicio**: nada por vuelo; el último paso cierra con «Indicio a verificar» o «Tramo a verificar».
- **Las fuentes a la vista**: la atribución del vuelo en curso cambia con cada paso; el aviso del indicio y el aviso fijo del visor no se esconden.

## Estructura
Escenario a pantalla completa sobre el mapa, en una columna centrada de 52 rem como mucho:

1. **Cabecera** (fondo sólido): título (desde 600 px), «‹ Parte k de n ›» si el tramo tiene varias ventanas, «Ocultar trazo» (`aria-pressed`) y cerrar. En móvil estrecho, con varias partes, el selector baja a su propia fila.
2. **Aviso fijo del visor**, flotando arriba del escenario, con sitio reservado: no tapa el fotograma.
3. **Fotograma**: la imagen del vuelo (`contain`) y el trazo en ámbar con halo oscuro, exacto en píxeles. Al cargar, barra de progreso y la imagen anterior atenuada; si falla, «Imagen no disponible» en un recuadro discontinuo. En el último paso, el sello del cierre.
4. **Franja del aviso del indicio** (solo indicios), a todo lo ancho, sin truncar.
5. **Pie**: atribución del vuelo y, si la lleva, su aviso de fuente.
6. **Tarjeta** (≈ 75 px en móvil): fila 1, el año en grande y «Vuelo n de N · r m por píxel»; fila 2, reproducir/pausar/repetir (44 px) y el deslizador; desde 600 px, «Vuelo anterior» y «Vuelo siguiente» a sus lados.

El deslizador tiene una marca por vuelo a distancia fija, los tramos ya vistos en verde y un hueco con dos rayas oblicuas antes del primer vuelo reciente (≥ 2004).

## Estados
- **Cargando**: progreso arriba del fotograma; el año y el pie ya son los del paso. La pausa no cuenta hasta que la imagen llega.
- **Sin imagen**: «Imagen no disponible»; el trazo se oculta; la reproducción sigue.
- **Sin recorrido** (datos ausentes o con otra forma): no hay botón ni `historia=1`; la ficha es la de siempre.
- **Movimiento reducido**: abre pausado en el primer vuelo, sin fundidos.
- **Final**: último fotograma con el sello y el botón «Repetir».

## Entrada
- Botón «Ver cómo ha cambiado» en la ficha, encima de las imágenes de comparación.
- Enlace `?municipio=…&tramo=…&historia=1`.

## Qué resuelve de la issue
Decisiones 1–10 de #862: fotograma en vez de capa (1), botón y enlace (2), una ventana con selector de partes (3), deslizador nativo con corte (4), ritmo (5), carga de imágenes (6), atribución y avisos (7), tarjeta baja y dock inerte (8), movimiento y teclado (9) y textos fijos (10). Cambio respecto a la issue: el cierre va como sello sobre el fotograma, no en la fila 1 de la tarjeta (en 375 px no cabe sin partir la línea; ADR 0157 §8).
