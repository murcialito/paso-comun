# Comprobación de campo en las fichas del backoffice (historia #657, ADR 0123 §5)

Hija C de #514. Una sección nueva en la ficha del candidato (`/ficha`) y en la del tramo de indicio
(`/ficha-indicio`) para registrar desde el móvil lo que la revisora ha visto sobre el terreno. La
API es la de #656 (`POST /api/campo/registros`, `GET /api/campo/mis-registros`); aquí solo se
consume. Todo en `infra/revision-worker/public/`; nada va a `site/`.

## Interruptor apagado

`CONFIG.campo.activo` de `config.js` es `false`. Con él apagado la ficha **no pinta la sección ni
pide `mis-registros`**: el árbol del documento y las rutas pedidas son idénticos a los de antes
(un test compara los dos volcados). Solo se puede poner a `true` con la marca
`FIELD_CHECK_REVIEW_TEXT_VALIDATION` del fundador vigente (patrón `TextValidation`, huella de los
textos); mientras la marca sea `None`, el interruptor sigue apagado y un test lo exige. Los textos
exactos se presentan al fundador en la PR.

## Pantalla

Va justo después de «Tu decisión», con las mismas clases (`pc-decision`, `pc-boton`), una columna a
cualquier ancho (390 px y escritorio) y los tokens de siempre, en claro y oscuro:

1. Título «Comprobación de campo» y una frase: es un dato aparte de la decisión y solo lo ve ella.
2. Tu última comprobación de **este** elemento (resultado y mes, o «todavía no has registrado
   ninguna»; con otro texto si ya no vale porque la evidencia cambió).
3. Resultado, en un `fieldset` con dos botones de radio de 1,5 rem y filas de 44 px: «Comprobado en
   campo» y «No se pudo comprobar». Sin opción marcada por defecto.
4. Fecha de la visita (`<input type="date">`, hoy por defecto). Se envía a las 12:00:00 con el
   desfase del navegador.
5. Nota opcional (contador «n de 1000») y nombres de foto opcionales, uno por línea.
6. El aviso de que las fotos no se suben: se guardan en el móvil o en el repositorio privado y aquí
   solo se anota su nombre.
7. Botón «Guardar comprobación» y, debajo, el mensaje de resultado o de error (texto fijo por
   código de la API; nunca se repite la nota ni lo recibido).

Estados: sin registro, con registro vigente, con registro caducado, lectura fallida (se puede
registrar igualmente), enviando (botón desactivado), registrada y cada error (`huella_caducada`,
`nota_no_valida`, `fotos_no_validas`, `fecha_no_valida`, sin permiso, conflicto, red, otro).

## Reglas

- Nunca se ven registros de otras personas ni notas ni fotos guardadas: solo se pide
  `mis-registros` y solo se lee `coleccion`, `id`, `resultado`, `mes` y `vigente`.
- El cliente valida lo que no necesita la lista de palabras (resultado elegido, fecha real, tope de
  1000, hasta 10 nombres de foto con la forma del Worker). El contenido de la nota y de los nombres
  lo valida solo el Worker (`422`), así que `public/` no lleva palabras vetadas.
- Sin lenguaje de dictamen: ningún texto dice «confirmado» ni «cerrado».
- Módulos: `campo.js` (puro), `vista-campo.js` (DOM) y `pagina-campo.js` (flujo con `pedir`
  inyectado), enganchados desde `pagina-ficha.js` y `pagina-ficha-indicio.js` con la colección como
  parámetro. Sin dependencias.

## Capturas

Las saca `infra/revision-worker/test/capturar-campo.mjs` en local (Playwright), con la sección
encendida solo en la copia de `config.js` que sirve el guion, datos sintéticos y la API simulada:

| Escena | Captura |
|---|---|
| Candidato, formulario relleno, escritorio | ![](capturas/comprobacion-campo-backoffice/comprobacion-campo-candidato-escritorio-claro.png) |
| Candidato, formulario relleno, móvil | ![](capturas/comprobacion-campo-backoffice/comprobacion-campo-candidato-movil-claro.png) |
| Indicio, tras guardar, escritorio | ![](capturas/comprobacion-campo-backoffice/comprobacion-campo-indicio-escritorio-claro.png) |
| Indicio, tras guardar, móvil | ![](capturas/comprobacion-campo-backoffice/comprobacion-campo-indicio-movil-claro.png) |
