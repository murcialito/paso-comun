# 0133. Unión de tramos por fuente de contraste en la publicación: id del primero en orden fijo, bloque `union` con huellas de origen y traslado solo de rechazos

- Estado: aceptado
- Fecha: 2026-12-10
- Historia: #759
- Enmienda: ADR 0044 §3 (precisión), 0097 §4-§7, 0102 §6, 0107 §2, §3 y §7, 0129 §3

## Contexto

El id de un indicio lleva la fuente de contraste (ADR 0044 §3). Un tramo de vía pecuaria que falta en el Catastro y en la red de transporte del IGN sale como dos indicios, dos fichas, dos paquetes del backoffice y dos elementos en el visor (8 pares en 28013, 3 en 28052 y 1 en 28170). El fundador decidió unirlos en la publicación (#759). Cambiar el id base cambiaría todos los ids y dejaría huérfanas todas las decisiones. Unir cambia la huella `huella_indicio@1` y quita un id. Ya hay un rechazo en R2 sobre uno de los dos de 28170, y la regla vigente (ADR 0107 §7) no traslada nada. El fundador no quiere pasos manuales que se puedan automatizar.

## Decisión

1. **Dónde.** En `publicar-discrepancias`, después de calcular las features y antes de las marcas de revisión (ADR 0129 §1). `record_id`, el id base, el id público de tramo y `regla_ids_anteriores` no cambian. Solo se pide al sink la colección sin unir (`render`) para calcular las huellas de origen si hay algún grupo con la misma clave.
2. **Qué se une.** Features de tipo `AUSENTE_EN_FUENTE` o `SOLAPE`, con eje o sin él, con contraparte en `CONTRAST_ORDER = (catastro_vt, ign_red_transporte)` y con el mismo criterio, geometría, tramo (vía y km, o vía, motivo y detalle si no tienen eje), sujeto y procedencia del trazado A. Además tienen que coincidir el estado jurídico, la cita del callejero, el planeamiento, los textos fijos de la ficha y las filas de capa de la convergencia. Las imágenes y las filas `ortofoto:*` se calculan por indicio y pueden faltar en uno: se toman del primer origen que tiene ventana. Si algo de lo exigido difiere (en lo publicado hoy, un par de 28013 con `catastro_vt` contradictorio), no se unen y se cuentan. `DESPLAZAMIENTO` no se une: su medida es de cada contraparte.
3. **Identidad.** La feature unida conserva el id de tramo y el `indicio` del origen cuya contraparte va primero en `CONTRAST_ORDER`. En `ids_anteriores` van los suyos y, por cada otro origen, su id de tramo y, si su indicio no conserva otra feature, su id de indicio y sus predecesores (ADR 0102 §6 prohíbe que un id anterior sea de dos indicios). Orden de la cola: ADR 0097 §6.
4. **Ficha.** Evidencia: sujeto y contrapartes en orden. Texto: en `AUSENTE_EN_FUENTE`, `UNION_CARD_TEMPLATE` («… no aparece en A, año ni en B, año»), con marca del fundador (`UNION_TEXT_VALIDATION`); sin marca no se unen y se avisa con la huella que hay que aprobar. En `SOLAPE`, el texto de hoy, que no nombra la fuente B. Confianza: la mayor de los orígenes, nunca la suma. La tabla de convergencia ya lleva las filas de las dos capas (ADR 0057).
5. **Bloque `union`.** `{"metodo": "union_contraste@1", "fuentes": [...], "origenes": [{"tramo", "indicio", "huella_sha256"}]}`, con la huella `huella_indicio@1` de cada origen tal como se habría publicado sin unir. Queda fuera de la huella (ADR 0107 §2). El kit, QField y el GPX lo admiten y no lo exportan. El paquete lo quita de `propiedades`, y el índice lleva `origenes` = [{`tramo_id`, `tramo_sha256`}] en las entradas unidas.
6. **Traslado de decisiones** (enmienda ADR 0107 §7). Solo un `rechazado` sigue al tramo unido, y solo desde un `tramo` de `union.origenes`. Una aprobación nunca: la del origen que conserva el id caduca y la de otro origen queda huérfana `id_anterior`.
   - Worker: exporta un rechazo cuyo (`tramo_id`, huella) es un origen del índice, con su huella de origen.
   - Importación: lo acepta con esa huella y lo guarda con el `tramo` y el `indicio` de origen, sin reescribirlo.
   - Reconciliación: los rechazos de un origen (con su `indicio` de origen) cuentan para el tramo unido. Por persona vale la decisiva más reciente, y en empate la directa. Después, la tabla común.
   - No hay paso manual. Vale para decisiones ya importadas, para las que siguen en R2 y para las futuras sobre un id de origen.
7. **Conflicto.** Si otro origen tiene una aprobación con su huella de origen, el tramo unido resuelve con la tabla común, la aprobación se informa como huérfana, el listado sale con 1 y la feature no lleva marca pública.
8. **Marca pública** (enmienda ADR 0129 §3). `sin_confirmar` también cuando el rechazo lleva la huella de origen de su `tramo` y no hay conflicto.
9. **Procedencia.** `union_fuentes_contraste` = {`metodo`, `regla`, `textos`, `recuento`: {`tramos_unidos`, `tramos_absorbidos`, `pares_no_unidos`}}, sin ids, solo si hubo grupos. Un municipio sin pares no cambia ni un byte.

## Consecuencias

- Una feature menos por par en el visor y en la cola. Las aprobaciones de los tramos unidos caducan una vez, porque la huella incluye ahora la evidencia de las dos fuentes. Los rechazos no se pierden.
- La feature unida publica huellas de origen: son sha256 de datos públicos, sin `record_id` ni ids internos.
- El Worker gana una rama en la exportación de indicios. Las rutas de candidatos no cambian.
- Una tercera fuente de contraste se añade a `CONTRAST_ORDER` después de las actuales, y el id unido no se mueve.
- Las comprobaciones de campo sobre un origen siguen la regla de hoy (huérfanas). Su traslado sería otra historia.
- Mientras el texto de la ficha unida no tenga la marca del fundador, solo se unen los `SOLAPE`; la publicación de hoy de 28170 (un par `AUSENTE_EN_FUENTE`) no cambia hasta entonces.

## Alternativas descartadas

- Quitar la fuente B del id base: cambia todos los ids y deja huérfanas todas las decisiones.
- Unir solo en la cola del backoffice: el visor seguiría mostrando dos.
- Un id nuevo para el tramo unido: rompe el enlace del origen principal, y una tercera fuente volvería a cambiarlo.
- Importar a mano a `curated/` antes de unir: es un paso manual, depende del orden y no cubre decisiones que lleguen después.
- Reescribir en `curated/` la decisión al id unido: falsea lo que se vio y obliga a migrar.
- Trasladar también aprobaciones: aprobaría algo que nadie vio.
- Tabla de unión en un fichero interno: la revisión solo lee lo publicado (ADR 0107 §1).
