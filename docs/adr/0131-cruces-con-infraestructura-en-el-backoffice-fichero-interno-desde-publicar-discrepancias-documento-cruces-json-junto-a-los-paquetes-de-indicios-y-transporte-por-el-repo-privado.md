# ADR 0131 — Cruces con infraestructura en el backoffice: fichero interno desde publicar-discrepancias, documento cruces.json junto a los paquetes de indicios y transporte por el repo privado

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-10
- Historias: #737 (madre). Hijas: #745 (fichero interno), #746 (documento y armado), #747 (Worker), #748 (transporte).
- Enmienda: ADR 0107 §1 y §3 (paquete-indicios lee además un fichero interno), ADR 0055 §4 (tercera excepción a «de lo derivado interno no se copia nada») y ADR 0122 §2 (el job `preparar` sincroniza también `backoffice_cruces`). Desarrolla el ADR 0130 §4.

## Contexto
#706 (ADR 0130) recorta del visor los cruces de 25 m o más con «Suelo No Urbanizable Protegido. Infraestructuras» y deja la nota «revisar si hay paso habilitado» solo en uso interno. El fundador quiere verlos en el backoffice. Tres hechos condicionan cómo:
1. Los cruces con sus km solo existen en memoria dentro de `publicar-discrepancias` (`resolve_crossings`).
2. El backoffice lo despliega cada hora el CI del repo privado, que genera los paquetes de indicios desde `site/datos/` y no tiene `data/derived/` (ADR 0122). Un despliegue local se pisaría en una hora.
3. Un indicio retirado entero no tiene feature publicada ni `tramo_id`, así que no cabe en `paquete_indicio@1`.

## Decisión
1. **Fichero interno `cruces_infraestructura@1`.** `publicar-discrepancias` escribe, después de publicar y solo si no falla ningún municipio, `data/derived/cruces_infraestructura/interno/<ine>.json` por municipio publicado (`--cruces` cambia el directorio): un elemento por cruce aplicado (`indicio` público, `via`, `km` sobre el eje o `[]`, `metros` y `punto` en EPSG:25830, 2 decimales), el número de cruces sin proyección (`sin_proyeccion`) y `huella_publicacion` = sha256 de la lista canónica `[tramo_id, huella_indicio@1]` (orden por `tramo_id`) de la colección escrita, calculada tras la marca de revisión de #735. Ni `record_id`, ni ids `ti-…`, ni geometría de planeamiento: lista cerrada de claves y validación del id público antes de escribir. Sin cruces, el fichero se escribe con `cruces: []`. No se recalcula en otro comando: sería otra tubería de retirada que podría no casar con lo publicado. El fichero se escribe siempre dentro de `publicar-discrepancias`: no hay un paso manual para generarlo.
2. **Documento `cruces_backoffice@1`.** `paquete-indicios` escribe `cruces.json` junto a `indice.json` cuando el fichero interno casa con lo publicado de hoy (misma `huella_publicacion`) y tiene cruces. Cada cruce lleva `indicio`, `via`, `km` y `metros` en metros enteros, `punto` en EPSG:4326 y `tramos`: los `tramo_id` publicados de su indicio (`[]` si se retiró entero). Paquetes, índice y huella `huella_indicio@1` no cambian. Sin fichero, desfasado o ilegible: aviso, nunca fallo, y sin `cruces.json`. Barrera de lista blanca propia antes de escribir y en `armar-backoffice`, con la casación `tramos` ⊆ índice.
3. **Solo se ven.** No son un elemento revisable: sin decisiones, sin huella propia, sin rutas de la API ni prefijo de R2. La ficha del tramo muestra los cruces de su indicio; la página `cruces.html` lista todos los del municipio. Los textos van en `domain/crossing_review_texts.py` y `TEXTOS_CRUCES` de `config.js`, con la marca en `None` y la sección apagada (`CONFIG.cruces.activo`) hasta el visto bueno del fundador; el armado no consulta la marca.
4. **Transporte por el repo privado, sin pasos manuales para el fundador.** `datos-privados subir-cruces` (local, cerrado con `CI`) sube el fichero interno como adjunto de release del privado (catálogo `backoffice_cruces`, disposición `fichero`, destino `derived/backoffice/cruces_infraestructura/<ine>.json`), con la misma pieza que `subir-paquetes` parametrizada por fuente. La ejecuta la sesión local de Claude Code que publica, dentro de la misma pasada, cuando el fundador pide en esa sesión publicar o republicar (CLAUDE.md y enmienda del ADR 0055 §5); la plantilla del workflow del repo privado la copia esa misma sesión cuando él lo pide. Ningún workflow ni agente del repo público toca el repo privado. El job `preparar` de `desplegar-backoffice` sincroniza ese catálogo si existe y pasa `--cruces` a `preparar-despliegue-backoffice`. Tercera excepción del ADR 0055 §4: es derivado interno sin titularidad ni Catastro en claro, necesario para desplegar. (Detalle en #748.)
5. **Nada al visor.** Publicar la nota o los cruces sigue exigiendo la marca del fundador (ADR 0124, ADR 0130 §4).

## Consecuencias
- Tras `publicar-discrepancias` de un municipio con cruces, la misma pasada de publicación en local sube el fichero (#748); el despliegue de la hora siguiente los lleva. Si falta la subida, el backoffice sigue sin cruces o con los de antes descartados por desfasados, nunca con unos que no casan.
- Sin cruces, lo publicado y lo desplegado es byte a byte lo de antes: el fichero interno es un efecto lateral de `publicar-discrepancias` y no cambia nada de `site/datos/`.
- Si la publicación se escribe y el fichero interno no, `publicar-discrepancias` sale con 1 y un mensaje fijo sin rutas ni valores; si falla un municipio, no se escribe ningún fichero (como la publicación).
- Coste 0 €: unos KB por municipio en una release del privado y un fichero estático más por despliegue.
- Sin red, sin LLM, sin proveedor ni dependencias nuevas.

## Alternativas descartadas
- Recalcular los cruces en `paquete-indicios` desde los ficheros internos: rompe «se revisa lo publicado» (ADR 0107 §1), duplica la tubería de retirada y en el CI del privado no hay ficheros internos.
- Una clave nueva en `paquete_indicio@1`: cambia todos los paquetes o los deja sin forma fija, y no sirve para los indicios retirados enteros.
- Hacer de cada cruce un elemento revisable con decisión: otra colección, otra huella y otro prefijo de R2 para algo que la historia solo pide ver.
- Publicar los cruces en `site/` y leerlos de ahí: contradice el uso interno del ADR 0130 §4.
- Desplegar los cruces solo en local: el despliegue automático los borraría en una hora.
- Fallar `paquete-indicios` con un fichero de cruces desfasado: tumbaría el despliegue de cada hora por un dato accesorio.

## Valores iniciales a revisar con el fundador
No bloquean.
- Los textos de `TEXTOS_CRUCES` (los decide en la PR de #747).
- Caja de validez del `punto` (lon [-10, 5], lat [35, 44,5]).

## Anotaciones de #746
- `cruces.json` lo valida el Worker con `validarCruces` (#747) y los tests de #746 comprueban con Node que el documento de `paquete-indicios` pasa por él: el formato casa.
- El tercer aviso de `paquete-indicios` (fichero interno ilegible o de otro formato: «fichero de cruces no legible; vuelve a publicar con publicar-discrepancias») completa los dos de la historia; sigue sin ser un fallo.
- `preparar-despliegue-backoffice` lee el fichero interno con el mismo lector, desde `--cruces` (`data/derived/backoffice/cruces_infraestructura`).

## No verificado
- Que la sincronización del privado acepte una entrada `fichero` con destino `.json` dentro de `derived/backoffice/` en el CI (lo prueban los tests de `private_catalog`; no se ha ejecutado en el privado).
- El fichero interno con datos reales de los 7 municipios (28052 es el único con la clase de infraestructuras): los tests usan fixtures sintéticas de #706.

## Enmienda 2026-12-21 (historia #844): ver ADR 0150
