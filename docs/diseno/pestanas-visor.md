# Pestañas Conoce, Recorre y Cuida (historia #1126)

Decisiones técnicas: [ADR 0181](../adr/0181-pestanas-conoce-recorre-cuida-y-comparacion-desde-la-ficha.md). Capturas: [`capturas/pestanas-1126/`](capturas/pestanas-1126/).

## Problemas del visor de antes
Se ven en las capturas de antes de la historia (portada, escritorio y móvil):
- Tres modos (Caminos, Ruta, Historia) con nombres que no dicen qué se puede hacer, y un botón de GPS llamado «Recorrer» que se confunde con Ruta.
- En móvil, la cabecera llevaba la fila de invitación («Recorre una vía», «Las vías, una a una»), el botón «Recorrer» y el «Aviso de respeto» flotando sobre el mapa. Antes del mapa había más controles que mapa.
- Dos avisos a la vez: el flotante y el de la hoja. En escritorio se leían uno encima del otro.
- La atribución ocupaba hasta siete líneas en móvil y tapaba el mapa.
- La comparación de vuelos era un modo propio, con un botón desactivado («Elige un tramo…») mientras no había tramo, y dos botones con el mismo nombre (el de la ficha y el de la tarjeta).

## Principios
1. Las pestañas dicen qué hace la persona: conocer la red, recorrerla y cuidarla.
2. Lo que no se usa en una pestaña no está en ella. El GPS solo está en Recorre, o mientras sigue la posición, para poder pararlo desde cualquier pestaña.
3. La comparación de vuelos pertenece a un tramo. Se abre desde su ficha y se cierra con ella.
4. Hay un solo aviso global, siempre a la vista.
5. La atribución está entera y es literal. En móvil cabe en una línea y el texto completo queda a un toque.

## Pantalla
- **Escritorio (1440 × 900):** el panel izquierdo lleva el lema, el buscador, la barra de pestañas y los ajustes de la pestaña activa. Debajo va la leyenda y, en Conoce, la tarjeta «Para saber más» con «Las vías, una a una» y «La historia de la red». La ficha se abre a la derecha. Con la comparación abierta, la tarjeta del vuelo va en la ficha, entre la cabecera y el cuerpo, y la cortina ocupa el mapa que no tapan los paneles.
- **Móvil (375–390 px):** arriba están el buscador, el menú y las tres pestañas con sus ajustes. Lo demás es mapa, con el aviso único bajo la barra. Los pies de atribución son una píldora: las entidades en una línea y el botón «Fuentes». Con la comparación abierta, la ficha se queda en su altura mínima (cabecera, tarjeta del vuelo y atribución) para que el mapa, el selector y la cortina se usen a la vez.

## Componentes
- `pc-modos`: barra `role="toolbar"`, `aria-label="Pestañas del mapa"`, con botones `aria-pressed` y tabindex itinerante (flechas, Inicio y Fin). El cambio se anuncia como «Pestaña {nombre}».
- `pc-conoce`: la tarjeta de enlaces de Conoce, en el dock tras la leyenda. Está oculta en las otras pestañas.
- `pc-historia` dentro de `.pc-ficha`: el selector del vuelo, la cortina, «Ver vuelo a vuelo» (el reproductor) y «Cerrar la comparación» (`pc-historia__cerrar`, botón de texto).
- `pc-fuentes`: el pie de las hojas, con `pc-fuentes__linea` (entidades y botón «Fuentes» con `aria-expanded` y `aria-controls`) y `pc-fuentes__texto`, el literal, plegado. Escape lo pliega y devuelve el foco al botón.
- `pc-atrib-entidades`: la línea de entidades delante del botón «Fuentes» del mapa (#884) en móvil.

## Estados
- **Cargando:** la tarjeta de la comparación dice «Cargando…» mientras llega el fichero del municipio. El vuelo del enlace no se pisa (CA13).
- **Vacío o sin vuelos:** «No hay vuelos antiguos del IGN para comparar aquí. Puedes verlos vuelo a vuelo.». No hay selector ni cortina, y el botón del reproductor sigue disponible.
- **Lejos:** «Acércate más para ver la cortina.». Al abrir la comparación el mapa se acerca al tramo si hace falta.
- **Error del vuelo:** el aviso de #912 en la tarjeta. La capa se queda.
- **Sin cobertura (España):** Conoce, con la cobertura en gris y sin comparación, porque no hay tramo.

## Qué resuelve cada cosa de la issue
- CA1, CA11: `MODOS` con `conoce`, `recorre` y `cuida`; la barra con teclado; «Pestaña {nombre}».
- CA2: Conoce con vías y camino; la tarjeta `pc-conoce`. La cabecera ya no tiene la fila de invitación.
- CA3: Recorre con la cinta (`cinta`) y el seguimiento (`seguimiento`). El GPS se llama «Seguir mi posición» y fuera de Recorre solo se ve mientras está activo (`body[data-recorrer="activo"]`).
- CA4: Cuida enciende las dos capas de tramos, con su confianza. Al salir se apagan, salvo la de la ficha abierta.
- CA5, CA6, CA12: la comparación de la ficha (`abrirComparacion` y `cerrarComparacion`) guarda y restaura el fondo y la paleta. En móvil la ficha se queda en su altura mínima.
- CA7, CA13: `normalizarEnlace` traduce los enlaces antiguos. `vuelo=` solo va con el tramo y la comparación.
- CA8: un solo aviso, el flotante. Se quita la caja de aviso de la hoja. El aviso obligatorio de la licencia de vías pecuarias (`NOTICE`, «cartografía de carácter informativo, no un deslinde») va literal en la línea de licencias del pie, como parte de la atribución de la capa, sin rótulo «Aviso:».
- CA9: `entidad` en fondos, capas, cobertura y vuelo; `entidadesVisibles`; el pie «Fuentes».
- CA10: en móvil, antes del mapa solo están el buscador, el menú y las pestañas con sus ajustes.

## Recorrer una vía (historia #1147)
La barra lisa no decía nada. La tarjeta de Recorre muestra ahora la vía (tipo, municipios, longitud si hay eje), «Seguir esta vía», «Ver la ficha de la vía» y cómo ver los tramos. Sin vía elegida y con una cerca, ofrece «Recorrer esta vía». En móvil, mientras se sigue, el mensaje queda en una franja baja que se desplaza y se pliegan leyenda, ayuda y datos secundarios para que entre ambos quede mapa con la posición. Capturas en [`capturas/recorre-1147/`](capturas/recorre-1147/).

## Km y extremos de la vía (historia #1150)
Quien va por una vía pregunta dos cosas: dónde estoy y cuánto queda. La tarjeta de la vía gana «Extremos del trazado en la cartografía, no siempre los del camino; sin hitos», dos botones gemelos («Noroeste · km 0», «Sureste · km 5,2») que llevan el mapa a cada punta y la marcan; son las puntas del elemento cartográfico, no necesariamente las del camino. Siguiendo la posición, bajo el mensaje aparece «Km aproximado 1,9 de 5,2», lo que falta hasta cada extremo y una línea que dice que es orientativo. El eje nunca se dibuja. Sin km lejos de la vía, en un hueco, en zona urbanizada o con precisión baja.

En móvil la tarjeta de la vía se desplaza y la leyenda queda en «+N capas» (solo en Recorre; «Cómo leer el mapa» sigue a la vista sin seguir). Siguiendo, el mensaje encoge y el selector de fondo queda en «+N capas». La posición se mantiene encuadrada; si se mira otra cosa (un extremo, la vía entera, o se arrastra el mapa) aparece «Volver a mi posición». En escritorio la tarjeta de posición queda por encima de la atribución (CC BY). Capturas en [`capturas/recorre-1150/`](capturas/recorre-1150/).
