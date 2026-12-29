# Conocer y recorrer antes que vigilar (historia #1108)

Decisiones técnicas: [ADR 0154, enmienda de #1108](../adr/0154-el-visor-se-organiza-por-modos-tabla-modos-pura-barra-solo-con-los-modos-que-existen-hoja-mas-n-y-paleta-hilo-roto.md).

## Problema
La primera pantalla encendía los indicios en ámbar y decía «Señala indicios a verificar»: un mapa de vigilancia. No había por dónde empezar a recorrer.

## Principios
1. Primero el camino (la vía en azul, el camino actual en crema). El estado se pide.
2. El estado es información, no alarma: neutro y distinto por patrón.
3. «Por comprobar», nunca «indicio», «candidato» o «corte» como etiqueta.
4. El aviso permanente, en una frase.

## Pantalla
- **Escritorio:** el panel lleva lema, «Recorre una vía» (principal) y «Las vías de la comarca», y el buscador; debajo, modos y ajustes como antes.
- **Móvil (390 px):** la barra superior gana dos filas (lema y los dos botones) solo en la primera pantalla; el aviso y «Recorrer» se colocan bajo su altura medida (`--barra-bajo`). La ficha ampliada deja el aviso a la vista.

## Estados
- Control apagado (por defecto): sin tramos en mapa ni leyenda.
- Control encendido: puntos o raya y punto neutros, leyenda con la confianza en palabras.
- Ruta apagada: cinta lisa y «Para ver los tramos por comprobar de esta vía, enciende «Estado de los caminos».»
- Ficha: la invitación a contar cómo está, tras las acciones.

## Cómo resuelve la issue
- CA1 y CA2: capas apagadas y un solo control. CA3: gris neutro y patrón. CA4: lema, metadatos y dos entradas. CA5: «por comprobar». CA6: invitación. CA7: aviso en una frase. CA8: ADR y capturas en `capturas/conocer-1108/`.
- Los textos que vienen en `site/datos/` (ficha, etiqueta del tramo, GPX, avisos) siguen diciendo «indicio» o «a verificar»; no se tocan en esta historia.
- Grosor: fino de lejos para que se vea el mapa de fondo y el de siempre desde zoom 15; toque de 16 px (ADR 0154, enmienda §6).
