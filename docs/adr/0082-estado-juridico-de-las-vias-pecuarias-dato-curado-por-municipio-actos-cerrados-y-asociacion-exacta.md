# ADR 0082 — Estado jurídico de las vías pecuarias: dato curado por municipio, actos cerrados y asociación exacta con la IDEM

- Estado: aceptado
- Fecha: 2026-11-29 (diseño); 2026-11-30 (implementación)
- Historias: #390 (hija de #366, épica #4)
- Extiende: ADR 0073
- Enmendado por: ADR 0139 (clasificación anulada por sentencia, #794)
- Número: el diseño proponía el 0077. En `main` ya están el 0077 (receptor de avisos, #368) y el 0078 (backoffice,
  #391), y las PR abiertas ocupan el 0079 (#422), el 0080 (#424) y el 0081 (#430); la #382 trae otro 0077. Se
  escribe como **0082** (comprobado el 2026-11-30 con `gh pr list --json files` y el historial de las ramas
  `claude/*`).

## Contexto

La IDEM no publica el estado de deslinde de las vías pecuarias. #366 localizó en el BOCM el deslinde aprobado de
tres veredas de Villarejo de Salvanés (Cañuelo y San José, resolución de 8-03-2013; Asperillas, de un tramo, resolución
de 3-12-2010) con sus actos de inicio e información pública, y en el BOPM un acuerdo municipal de 1913 para deslindar la
Vereda de la Mesa de Colmenar de Oreja. Las clasificaciones ya están curadas en `anchuras.json` (ADR 0073). El buscador
del BOCM solo cubre desde 2009 y los archivos municipales y el Archivo Regional no se pueden consultar en línea: no
haber localizado un deslinde no prueba nada sobre su ausencia. Las resoluciones nombran a particulares.

## Decisión

1. **Dato curado en git, un fichero por municipio**, hermano de `anchuras.json`:
   `curated/vias_pecuarias/<ine>/estado_juridico.json`, con `disposiciones` (BOE, BOCM o BOPM: identificador, URL
   canónica, fecha de descarga y licencia literal del boletín) y `vias` (nombre como en la disposición, número de
   tramos de la vía en la IDEM y actos). Bajo la guardia de `curated/**`. Sin fichero: `sin_datos`; fichero no válido:
   fallo del municipio, nunca `sin_datos`.
2. **Actos cerrados**: `clasificacion`, `deslinde_inicio`, `deslinde_informacion_publica`, `deslinde_aprobado`,
   `amojonamiento`, `antecedente_acuerdo_municipal`. Cada acto tiene fecha del acto (distinta de la de publicación; día,
   o mes solo en el BOPM), disposición y alcance. Una `clasificacion` cita por identificador una orden de
   `anchuras.json` y toma de ella fecha y URL: no se copia y no lleva `fecha`.
3. **Alcance por tramo de la IDEM**: `via_completa`, una lista de tramos o `sin_tramo_asignado` cuando la disposición
   describe una parte que quien transcribe no puede asignar a un tramo. El único texto libre es `tramo_descrito`
   (≤ 200 caracteres, lista cerrada de caracteres, sin referencias catastrales, palabras vetadas ni marcas de persona,
   sociedad o terreno). Ningún nombre de particular: los mensajes de error nunca repiten un valor.
4. **Estado por unidad, deducido solo de los actos que la alcanzan**, con prioridad: `deslindada`,
   `deslinde_sin_tramo_asignado`, `deslinde_en_tramitacion`, `clasificada_sin_deslinde_localizado`,
   `antecedente_sin_deslinde_aprobado`, `sin_datos`. Un amojonamiento sin deslinde aprobado de fecha igual o anterior
   que cubra todos sus tramos rechaza el fichero. `describe_legal_status` es la única fuente de texto: cita siempre la
   disposición y dice «no localizado» para la ausencia.
5. **Asociación exacta** con los tramos de la IDEM del mismo `CD_MUNI`, con la normalización y el tramo de ADR 0073
   (`normalize_trail_name`, `split_idem_section`, `livestock_trail_role`); los anejos no reciben estado; nombres
   normalizados únicos en el fichero, así que no hay `ambigua`. Sin `CD_VP`, sin parecido, sin LLM.
6. **Comando `estado-juridico-vias`** de solo lectura, como `anchuras-legales`: imprime, no escribe nada.
7. **Uso interno**: procedencia `INTERNAL_ONLY`. El BOCM no publica condiciones de reutilización en su aviso legal; el
   BOPM digitalizado es de dominio público. Publicar el estado (ficha, visor, kit) es #399, con el visto bueno del
   fundador a los textos.

## Notas de implementación

- La cobertura de un amojonamiento se comprueba tramo a tramo: cada tramo que alcanza debe estar cubierto por algún
  `deslinde_aprobado` de fecha igual o anterior (`via_completa` cuenta como todos los tramos). Un amojonamiento
  `sin_tramo_asignado` exige un `deslinde_aprobado` anterior cualquiera; uno con tramos o de la vía completa no lo
  cubre un deslinde `sin_tramo_asignado`.
- Con precisión de mes, la línea de un acto dice «en febrero de 1913» en lugar de «el febrero de 1913»; el texto del
  estado (`antecedente: acuerdo municipal de deslinde de febrero de 1913 …`) es el del diseño.
- El port `LegalStatusCatalogPort` lleva además `location(ine)`, para que el caso de uso prefije con la ruta del
  fichero el error de una clasificación sin orden (CA12) sin importar el adapter.
- `PERSON_MARKERS` es la única lista del código que nombra las palabras vetadas en `tramo_descrito`; los tests de
  vocabulario sobre el fuente la excluyen.

## Consecuencias

- Se puede citar «deslinde aprobado el 8 de marzo de 2013 (BOCM-20130417-22)» por tramo, sin deducirlo de la franja.
- `anchuras.json` no cambia; una clasificación sin orden curada no se puede declarar (primero se cura la orden).
- Un municipio con orden y sin `estado_juridico.json` sale `sin_datos`: la clasificación no se deduce sola.
- El deslinde no cambia la confianza de ningún indicio (decisión del fundador en #366: solo anotar).
- Si llegan proyectos de deslinde con coordenadas (#284), su geometría será otro adapter con su ADR y su licencia;
  podrá sustituir `sin_tramo_asignado` por un alcance medido.
- Los antecedentes fuera del ámbito (Perales de Tajuña, Titulcia; 1862 y 1904) no se curan como dato de una vía.
- Los datos reales (28180 y 28043) los transcribe una persona contra los PDF de la caché interna; hasta entonces el
  test de CA9 se salta (`pendiente-local`).
