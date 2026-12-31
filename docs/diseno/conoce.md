# «Conoce» (historia #1131)

## Problemas
`divulgacion/` era una lista de cinco enlaces, «Cómo leer el mapa» vivía lejos del mapa y «Cómo se protegen» era una columna de citas literales.

## Principios
La imagen invita y el texto se despliega. Lo que explica el mapa está junto al mapa. Lo general primero; Madrid, en recuadro.

## Pantallas
- `/conoce/`: cuatro tarjetas en 2 × 2 (una columna en móvil): imagen, atribución visible, título y entradilla. Toda la tarjeta es el enlace (el enlace es el título, con `::after`). Debajo, el enlace a «Fuentes de la historia».
- «Cómo se protegen»: por cada acto, una frase llana y un `<details>` con las citas. Todo lo madrileño, en recuadro o dentro del desplegable.
- Visor: «Cómo leer el mapa» (`<details>`) bajo la leyenda, con desplazamiento propio (45vh; 34vh en móvil). Con la lista de Cuida desplegada en móvil, se oculta como la leyenda.
- Panel «La historia de la red»: termina con «Fuentes de la historia».

## Estados
Sin JavaScript nuevo en las páginas. Sin relato publicado, el panel de la red no se ofrece (como antes).

## Imágenes
Recortes de 800 × 450 del WMS de ortofotos del IGN (vuelos de 1956-1957, 2006 y PNOA actual), elegidos en ventanas sin tramos por comprobar el día de la descarga y sin centrarse en una finca. Cada una con su `.procedencia.json`.
