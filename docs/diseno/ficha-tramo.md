# Ficha de un tramo en tres niveles (historia #1128)

Enmienda del ADR 0051 §7 (sin ADR nuevo). Capturas: [`capturas/ficha-1128/`](capturas/ficha-1128/).

## Problema
La ficha apilaba texto, confianza, avisos, tramos, tabla, imágenes, fuentes y cálculo: en móvil había que desplazar mucho para llegar a «qué puedo hacer», y la tabla traía cinco filas «Sin cobertura».

## Principios
1. Primero qué pasa y qué puedo hacer; las pruebas, a quien las pida.
2. Nada se pierde: se pliega, no se quita.
3. «Sin cobertura» no es «No aparece».

## Estructura
| Nivel | Contenido |
| --- | --- |
| 1, a la vista | aviso de km, sellos (confianza, revisado, campo), texto publicado, informativos, invitación (botón relleno), «Ver cómo ha cambiado», «Acercar» y «Copiar enlace» |
| «Tramos de esta zona (n)» | lista y anterior/siguiente, solo con varios tramos |
| 2, «Por qué lo marcamos» | aviso completo, omisión, herencia, planeamiento, desaparición, revisión, tabla con su aviso, imágenes con el suyo |
| 3 | «Fuentes (n)» y «Cómo se ha calculado»; después, el GPX |
| Pie fijo | «Es una marca automática para comprobar, no un dictamen.» y, en móvil, la atribución |

- **Escritorio:** panel lateral de siempre.
- **Móvil:** con la hoja ampliada el primer nivel cabe sin desplazar a 375×812 (medido con los textos publicados más largos). Se compacta el título, el aviso de km y el texto.
- **Estados:** ficha no disponible, como antes, con el aviso completo y sin pie corto; tabla toda sin cobertura: título, línea y aviso.

## Leyenda de Cuida en ventanas bajas
Con menos de 800 px de alto en escritorio la leyenda va plegada tras el botón «Leyenda», encima de la tarjeta (antes quedaba al final de la lista).
