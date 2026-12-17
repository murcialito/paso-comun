# ADR 0145 — Capa informativa de indicios en el visor: clave `informativo` con texto aprobado, solo aprobaciones vigentes, fuera de la huella y capa derivada desmarcada

- Estado: propuesta (la acepta el fundador al aprobar la PR de #825)
- Fecha: 2026-12-17
- Historias: #825 (sigue a #820). Enmienda de forma acotada el ADR 0134 §7 y amplía el ADR 0129 §2.
- Numeración: el siguiente al mayor de `main` y de las PR abiertas al crearlo.

## Contexto
#820 añadió tres calificativos informativos a la aprobación de un indicio (`desplazado_transitable`, `acceso_dificil_sin_ocupacion`, `desdibujado_sin_ocupacion`), internos según el ADR 0134 §7. El fundador decidió (16-12-2026) mostrarlos en el visor en una capa propia, desmarcada por defecto, y aprobó sus textos. Son casos de prioridad bajísima que hoy se mezclan con los indicios que pueden cortar el paso.

## Decisión
1. **Qué se publica.** Un tramo con marca pública «revisado» (ADR 0129 §3) cuyo estado lleva calificativos informativos vigentes gana la clave opcional `informativo = {"textos": [<texto aprobado>, …]}`, en el orden de `INDICIO_QUALIFIERS`. No se publica el identificador del calificativo ni `estrechamiento_requiere_deslinde`, que sigue interno. `formato` sigue siendo `indicios_por_tramo@1`.
2. **Solo vigentes.** Se reutiliza `ReviewedIndicio.qualifiers` (aprobaciones de `used` con la huella actual). Caducada, en disputa, sin resolver o rechazada: sin clave, y el tramo vuelve a la capa de indicios.
3. **Fuera de la huella y de la revisión ciega.** `huella_indicio@1` es lista blanca y no la incluye; `informativo` entra en `REVIEW_OUTPUT_KEYS`, así que no llega al paquete del backoffice y su barrera la veta. El kit, QField y el GPX la admiten y no la exportan.
4. **Textos con marca.** `domain/indicio_informative_texts.py` con título y nota de la capa y un texto por calificativo informativo, y su `INDICIO_INFORMATIVE_TEXT_VALIDATION` propia (no toca la de #735). Solo se exige si hay un tramo informativo que publicar; sin ella el municipio falla con mensaje fijo. El visor lleva copias literales y `INFORMATIVOS_VALIDACION` con la misma huella, comprobadas por test. La marca cita los comentarios de aprobación de #820 con la huella de los literales tal cual (fecha 2026-12-16).
5. **Procedencia.** Bloque `indicios_informativos = {metodo: "capa_informativa_indicio@1", textos, recuento}` en el `.procedencia.json`, solo si hay alguno. Sin ids ni datos de la revisión. El sink comprueba que el recuento es el de las features con `informativo` y que cada `informativo` va en un tramo `revisado` con textos aprobados, en orden.
6. **Visor: capa derivada.** `discrepancias_informativas` no tiene fichero propio: declara `datosDe: "discrepancias"` y el controlador reparte las features del mismo fichero (una petición). Desmarcada (`visibleInicial: false`), estilo propio `indicioInformativo`, debajo de los indicios. Una forma desconocida o un texto no aprobado deja el tramo en la capa de indicios (falla hacia lo visible). Los hermanos de un tramo y los enlaces cruzan ambas capas; abrir un tramo enciende su capa. Sin GPX ni avisos en esta capa por ahora. Sin tramos informativos en lo cargado, la capa no se dibuja y su estado es «sin indicios publicados».
7. **Panel.** El panel de capas es HTML estático (`site/index.html`), no se genera desde `CONFIG.capas`: se añade una fila con el mismo patrón que las demás (título, nota literal y muestra del trazo), sin rediseñar el panel (lo hace #821).
8. **Hexagonal.** Dominio: `indicio_informative_texts.py` (nuevo), `indicio_public_marks.py` (`PublicInformativeMark`, módulo hoja), `indicio_public_review.py`, `published_discrepancy.py`, `indicio_package.py`, `kit_campo.py`. Sin ports nuevos. Adapter: `published_layers/discrepancy_sink.py`. Composition root: `cli/main.py` (solo el resumen).

## Consecuencias
- Coste 0 €: unos bytes por tramo informativo; sin red, credenciales ni dependencias.
- Un tramo informativo deja de verse con la capa de indicios encendida; se ve encendiendo la informativa. Republicar con la aprobación caducada lo devuelve a la capa de indicios hasta que se vuelva a revisar.
- Cambiar un texto o añadir un calificativo informativo exige nueva aprobación del fundador, nueva huella en Python y en `config.js`.
- `site/datos/` de un municipio sin informativos no cambia ni un byte.

## Alternativas descartadas
- Fichero publicado aparte para los informativos: el backoffice y la huella leen el fichero de indicios; sacarlos dejaría las revisiones huérfanas y caducaría su propia aprobación.
- Publicar el identificador del calificativo: más superficie sin uso; el texto aprobado basta para la ficha.
- Filtrar con un selector dentro de la capa de indicios: el fundador pidió una capa propia desmarcada.
- Meter los textos en la marca de #735: invalidaría la marca vigente de la revisión.
- Fallar cerrado en el visor (no pintar un `informativo` desconocido): ocultaría un indicio.

## Valores iniciales a revisar con el fundador
No bloquean; cambiarlos es tocar una constante y anotarlo aquí.
- Estilo `indicioInformativo` (verde grisáceo `#9db8a4`, 3 px, punteado `2 8`; oscuro `#c4dccb`; relleno 0,05) y `orden: 38`.
- La nota de la capa se aprobó antes de añadir `desdibujado_sin_ocupacion`; si el fundador quiere matizar «difieren del trazado oficial» para ese caso, es un texto nuevo con nueva marca.
- La nota aprobada dice «no son cortes»: es la única aparición de «corte» y es una negación. El test de CA7 la admite solo en esa forma; si el fundador prefiere evitar la palabra del todo, es un texto nuevo con nueva marca.
