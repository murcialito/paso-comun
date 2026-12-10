# ADR 0132 — Señal de infraestructura en el contexto retirado de la ficha de la vía: texto fijo por vía y formato contexto_retirado@2

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-10
- Historia: #751. Enmienda el ADR 0130 §4. Parte de #730 (`contexto_retirado@1`), #706 y ADR 0131.

## Contexto
#730 explica en la ficha de la vía, con un texto fijo por motivo, los trozos que #416 deja de dibujar. Los recortes por cruce con «Suelo No Urbanizable Protegido. Infraestructuras» (#706) no son motivo de trozo (ADR 0130 §3) y su uso es solo interno (ADR 0130 §4), así que una vía cuyo único recorte es un cruce deja un hueco sin explicación en el visor; hoy, en 28052. Además, `contexto_retirado@1` lleva los textos como cadenas sin clave, y el visor no puede ordenarlos con exactitud al unir municipios (lección de #730).

## Decisión
1. **Señal binaria por vía.** `WithdrawalNotes` gana `infrastructure_routes`: vías pecuarias con al menos un cruce que recorta algo fuera de lo retirado por #416 (el mismo criterio que el recuento `cruces_infraestructura`). Indicios sin vía no aportan. `WithdrawalReason`, `WITHDRAWAL_REASONS` y `by_route` no cambian (ADR 0130 §3 se mantiene).
2. **Enmienda del ADR 0130 §4.** Se publica, por vía y municipio, un único texto fijo («La vía cruza suelo reservado a infraestructuras (una autovía o un ferrocarril); comprobar si hay paso habilitado.»). Nunca km, metros, recuentos, ids de indicio ni de tramo, ni geometría de los cruces: siguen en el fichero interno (ADR 0131). La nota interna del 0130 §4 tampoco se publica.
3. **Formato `contexto_retirado@2`.** Cada texto lleva clave de motivo: `{"motivo", "texto"}`, con la lista cerrada y ordenada `parcelacion_catalogada`, `zona_edificada`, `suelo_urbano_o_urbanizable`, `infraestructura` (una clave por texto, no por `WithdrawalReason`). El sink valida claves, motivos y orden antes de escribir. El visor lee `@1` y `@2`, ordena los de `@2` por motivo y, mezclados, une después los de `@1` con la regla de #730; el encabezado es el de la primera colección `@2` que aporta (si no hay, el de la primera `@1`). El `.procedencia.json` mantiene su bloque con formato `@2` y un recuento de vías que incluye las de infraestructura, sin ids.
4. **Marca por huella.** El encabezado cambia para nombrar la infraestructura y la huella cubre el encabezado y los cuatro textos. La marca de #730 caduca: sin la del fundador no sale el bloque y nada falla (ADR 0124 §4). No se regenera `site/datos/` sin ella.

## Consecuencias
- En 28052 la ficha de las vías con cruces explica el hueco; en los demás municipios solo cambia el formato del bloque.
- Hasta el visto bueno del fundador, una pasada de `publicar-discrepancias` quitaría el bloque ya publicado: la pasada espera a la marca.
- Una clase de infraestructura nueva (ADR 0130 §1) o un texto distinto por tipo de infraestructura es otra historia y otra huella.
- Sin red, sin LLM, sin coste recurrente y sin dependencias nuevas.

## Alternativas descartadas
- Motivo `infraestructura` en `WithdrawalReason`: rompe la decisión por trozo entero (ADR 0130, alternativas).
- Mantener `@1` y añadir el quinto texto como cadena: el orden al unir municipios seguiría sin poder deducirse.
- Clave por `WithdrawalReason` (`suelo_urbano` y `suelo_urbanizable` por separado): repetiría el mismo texto o obligaría a deduplicar en el visor.
- Publicar el recuento o los metros de cruces por vía: situaría el corte y no aporta a quien visita la ficha.
- Ampliar el miembro con el texto interno del 0130 §4: es una nota de trabajo, no un texto revisado para el público.
