# Ficha del candidato en el backoffice (historia #394, ADR 0086)

Primera pantalla del backoffice de revisión (#319, ADR 0078). Es una página estática en
`infra/revision-worker/public/` que sirve el Worker de #417 detrás de Cloudflare Access. Su única
fuente es el paquete `paquete@2` y su índice (ADR 0080). Nada de esto va a `site/`.

## Para quién y para qué

Para quien revisa un tramo a verificar. Junta en una vista lo que hoy está repartido entre
`revision-candidatos`, `observaciones-candidatos`, `imagenes-comparacion`, la tabla de
convergencia, `prioridad-red` y las unidades históricas, para decidir sin cruzar ficheros. No
decide por sí sola: la sección «Tu decisión» y la cola se describen en `cola-backoffice.md` (#464).

## Estructura

1. **Cabecera**, siempre arriba: el aviso del paquete («Indicio a verificar, no es un
   dictamen…»), el municipio, el `candidate_id` en mono, la huella corta (12 hexadecimales, el
   valor entero al pasar el ratón) y el método.
2. **Resumen**: condiciones como etiquetas, confianza y longitud (la del índice).
3. **Mapa**: tramo, vías pecuarias (con relleno tenue), camino actual, camino asfaltado
   (discontinuo y gris, por clase CSS) y zonas de discrepancia por nivel de confianza. Todo
   encendido al cargar, con un control de capas y de fondo hecho con casillas y botones de
   opción nativos (accesible por teclado). La atribución del mapa y una leyenda en texto citan
   la procedencia de cada capa; lo que deriva de Catastro, con su cita.
4. **Serie de ortofotos**: una tira por ventana, en el orden del paquete. Cada imagen con su
   periodo destacado, la franja, «≈ N m/píxel», la atribución y el trazo encima (que se puede
   ocultar). En escritorio, rejilla; en móvil, tira horizontal con dos imágenes por pantalla.
5. **Parcelario de Catastro por fecha**: las imágenes del WMS oficial con su fecha, con la cita y
   el aviso encima de la tira. Debajo, la historia de las parcelas de camino («Sin datos» en
   `paquete@2`).
6. a 15. **Señales y evidencia, discrepancias base, medición, convergencia, parcelas dentro de
   la franja (#468: una fila por pieza con Catastro, SIGPAC y su coincidencia, y el aviso de que
   la medida es de la pieza entera), prioridad, intervalo de desaparición, conexiones, hojas de renovación y procedencias**, cada una en un
   `<details>`: abiertas en escritorio, plegadas en móvil.

Todo bloque ausente sale «Sin datos: <motivo>», con el motivo del paquete, en un recuadro de
borde discontinuo: nunca se omite ni queda vacío.

## Capturas

Se sacan en local con `infra/revision-worker/test/capturar-ficha.mjs` (Playwright; ver la cabecera
del script), sobre las fixtures sintéticas de `tests/fixtures/backoffice_ficha/`. Las imágenes de
los servicios oficiales (IGN, IDEM y Catastro) se sustituyen por una imagen neutra con el texto
«imagen de prueba»: así no se ve terreno real bajo un tramo inventado (lección de #185). Se
versionan estas ocho, en `capturas/ficha-backoffice/`:

| Escena | Captura |
|---|---|
| Ficha completa, escritorio, claro | ![](capturas/ficha-backoffice/ficha-backoffice-completa-escritorio-claro.png) |
| Ficha completa, escritorio, oscuro | ![](capturas/ficha-backoffice/ficha-backoffice-completa-escritorio-oscuro.png) |
| Ficha completa, móvil, claro | ![](capturas/ficha-backoffice/ficha-backoffice-completa-movil-claro.png) |
| Serie de ortofotos, escritorio, claro | ![](capturas/ficha-backoffice/ficha-backoffice-serie-escritorio-claro.png) |
| Serie de ortofotos, móvil, claro | ![](capturas/ficha-backoffice/ficha-backoffice-serie-movil-claro.png) |
| Ficha con datos que faltan, escritorio, claro | ![](capturas/ficha-backoffice/ficha-backoffice-faltan-escritorio-claro.png) |
| Ficha con datos que faltan, móvil, oscuro | ![](capturas/ficha-backoffice/ficha-backoffice-faltan-movil-oscuro.png) |
| Lista provisional, escritorio, claro | ![](capturas/ficha-backoffice/ficha-backoffice-inicio-escritorio-claro.png) |

Con `--reales` el script pide los WMS de verdad: esas capturas solo se miran en local y no se
suben. `errores.txt` debe quedar vacío (con la desviación, ninguna petición sale de la máquina).
