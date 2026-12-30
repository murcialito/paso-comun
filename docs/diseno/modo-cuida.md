# Modo Cuida: recuento y lista de tramos (historia #1127)

Sigue la pestaña Cuida de #1126 (ADR 0154 y 0181; sin ADR nuevo). Capturas: [`capturas/cuida-1127/`](capturas/cuida-1127/).

## Problema
La pestaña encendía los tramos en el mapa pero no decía cuántos hay ni dejaba elegir uno sin buscarlo a ojo, y de lejos un tramo corto no se veía.

## Principios
1. Primero la frase (qué son y qué hacer) y el recuento; la lista, para elegir.
2. Nunca una cifra que no sea del municipio entero: sin municipio, cargando o con un fichero caído no hay números.
3. Neutro claro con contorno grafito, sin rojo ni ámbar: se ve sobre el azul de las vías y sobre la ortofoto.

## Pantalla
- **Escritorio:** la tarjeta va en el panel, tras la leyenda. Se desplaza el dock entero (pestañas fijas arriba), de modo que con poco alto de ventana se llega a todas las filas. Con menos de 800 px de alto, la leyenda va plegada tras el botón «Leyenda», encima de la tarjeta (#1128). Con la hoja de capas abierta se oculta la lista. La frase de confianza de la leyenda no se repite (cada fila dice la suya), y el resto de la hoja (inventario, pie) queda en «+N» y en Conoce.
- **Móvil (375 px):** frase y recuento a la vista; «Ver la lista» la despliega (30vh, desplazamiento propio) y entonces se esconden la leyenda y los ajustes. Con la ficha abierta la tarjeta se esconde con `visibility` (conserva orden y desplazamiento) para que se vea el tramo.

## Componentes y estados
- `pc-cuida`: título, frase con enlace a `contacto/`, recuento (`role="status"`), «Ver la lista», orden, «Kit de campo» (solo con kit) y `pc-cuida__lista`.
- Estados: sin municipio («Elige un municipio…» y «Buscar municipio»), «Cargando…», sin tramos, fichero caído.
- Puntos: punto medio de cada tramo de la lista con zoom menor que 14 (`pc-puntos`, diana de 28 px). Si la persona apaga una capa, sus puntos se van con ella.

## Decisiones de la issue
Recuento y orden salen de `modeloCuida` (puro, `controlador.js`). Los indicios se piden en Cuida aunque sus interruptores estén apagados (CA2). Los textos viven en `CONFIG.textos.cuida`, con huella `CUIDA_TEXTOS_VALIDACION`.
