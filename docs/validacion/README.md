# Conjunto de validación de caminos cerrados

`casos.json` reúne casos de caminos cerrados ya documentados públicamente. Sirve para comprobar
que el sistema señala esos tramos por sí solo (ver `docs/vision.md`, «Validación»). Se construye
y se congela antes de ajustar umbrales.

El fichero es un objeto con una lista `casos`. Cada caso tiene estos campos:

| Campo | Obligatorio | Contenido |
|---|---|---|
| `id` | sí | Identificador único: minúsculas, dígitos y guiones (`^[a-z0-9][a-z0-9-]*$`). |
| `fuente_url` | sí | Enlace `https://` a la fuente. |
| `fuente_tipo` | sí | `prensa`, `asociación`, `resolución` u `otra`. |
| `fecha_consulta` | sí | Fecha en que se consultó la fuente, `AAAA-MM-DD`. |
| `municipio` | sí | Nombre del municipio. En `ambito: hito`, uno de los 7 del ámbito. |
| `ambito` | sí | `hito` (los 7 municipios) o `comunidad` (resto de la Comunidad de Madrid). |
| `tramo_descripcion` | sí | Descripción neutra del tramo, p. ej. «camino entre X e Y, paraje Z». |
| `cierre_fecha_aproximada` | sí | Fecha aproximada del cierre: `AAAA`, `AAAA-MM` o `AAAA-MM-DD`. |
| `tramo_linea` | no | Línea aproximada en EPSG:25830: lista de al menos 2 puntos `[x, y]`, abierta. Nunca un polígono de parcela. |
| `cierre_fecha_tipo` | no | `explicita` (la fuente da la fecha del cierre; valor por defecto si falta) o `documentado_desde` (fecha de la fuente más antigua que documenta el cierre; el cierre fue anterior o simultáneo). |
| `nota_fecha` | sí si `documentado_desde` | Texto neutro que dice qué documento da la fecha. |
| `sintetico` | no | `true` solo para casos de prueba del validador; no cuentan en los recuentos. |

## Reglas

- **Sin titularidad.** No se incluyen nombres de personas ni de sociedades, aunque la fuente los
  cite. El validador rechaza sociedades (`S.L.`, `S.A.`, `S.L.U.`, `SL`, `SA`) en los textos.
- **Sin referencias catastrales de fincas.** Campos como `propietario`, `titular`,
  `referencia_catastral` o `refcat` son error, y las referencias de 14 o 20 caracteres también
  en el texto.
- **Fecha aproximada, nunca inventada.** Si ninguna fuente da la fecha del corte, el caso lleva
  `cierre_fecha_tipo: documentado_desde` y la fecha de la fuente más antigua que lo documenta.
- **La fuente es el único respaldo.** El proyecto no afirma nada propio sobre el caso.
- **Trazabilidad.** Cada caso enlaza a su fuente y tiene fecha de consulta.

## Validación

El validador es `src/parcel_intel/adapters/validation_cases/casos_schema.py` (`validar_casos`). Para comprobar el fichero:

```bash
uv run pytest tests/validacion tests/acceptance/test_historia_51.py
```

**Catálogos aprobados de otras zonas (historia #279, hija de #271).** El catálogo de caminos públicos de Cáceres (CC BY 4.0, IDE Cáceres; 278 features, 274 caminos) es un conjunto de **trazados**, no de cortes: ni el GeoJSON ni las fichas por camino traen pérdida de traza, cancela u obra de acceso, así que no es verdad conocida de cortes (ver `REGISTRY.md`, «Catálogo de caminos públicos de Cáceres y Extremadura»). Como mucho serviría de control de recall de la capa de trazados. No forma parte de ningún conjunto congelado ni se publica.

## Geometrías curadas de casos sin línea (historia #540)

Un caso sin `tramo_linea` queda `sin_geometria` y `medir-candidatos` no lo evalúa. Una persona
puede aportar una línea **aproximada** sin tocar `casos.json` ni su congelación, en
`curated/validacion/geometrias/<ine>.json` (entrada humana, bajo la guardia de `curated/**`; ningún
agente la escribe ni la aprueba). La línea es una ayuda de medición, es aproximada, no se
publica y **no es un dictamen** ni un deslinde.

**Procedimiento de digitalización**

1. Lee la descripción del tramo en la fuente pública que cita el caso (nota de prensa u otra).
   Si la fuente es un boletín que solo da referencias catastrales, no describe el trazado y no
   sirve: las referencias no entran en el sistema.
2. Dibuja a mano, sobre la ortofoto PNOA como fondo, una polilínea abierta con los puntos en
   EPSG:25830 (`[x, y]`, al menos 2 puntos, máximo 1.000 m en total, dentro del término del
   municipio). Nunca un polígono de parcela.
3. Digitaliza **solo los segmentos que la fuente sitúa con fiabilidad** (p. ej. los metros
   finales de un camino, o el tramo dentro de una finca o un edificio). Lo que no se pueda
   situar con fiabilidad queda `sin_geometria`: es una salida válida y no se fuerza.
4. Cita la fuente de la descripción en `fuente_descripcion` (texto corto, sin nombres de
   propietarios ni referencias catastrales).
5. Aporta el fichero en una PR. Quien lo revisa pone su usuario de GitHub en `reviewed_by` y la
   fecha con zona en `reviewed_at`; sin esos dos campos válidos la línea no se aplica.

**Formato `geometrias_validacion@1`** (cerrado; cualquier clave de más, un `caso_id` inexistente
o repetido, una línea inválida o un campo con forma de referencia catastral, DNI/NIF, correo o
sociedad hace fallar el fichero entero, con campo y motivo, sin repetir el valor):

```json
{
  "formato": "geometrias_validacion@1",
  "municipio": "28013",
  "geometrias": [
    {
      "caso_id": "<id del caso en casos.json>",
      "linea": [[x1, y1], [x2, y2]],
      "metodo": "digitalizada_sobre_ortofoto_pnoa",
      "fuente_descripcion": "texto corto con la cita de la fuente",
      "reviewed_by": "<usuario de GitHub>",
      "reviewed_at": "2026-12-02T10:00:00+01:00",
      "huella_caso": "<sha256 del caso>"
    }
  ]
}
```

`huella_caso` es el SHA-256 del caso de `casos.json` en JSON canónico (claves ordenadas, sin
espacios, UTF-8; `huella_caso` de `adapters/validation_cases/geometrias_curadas.py`). Si el caso
cambia, la huella caduca: la geometría no se aplica, se avisa en stderr y hay que revisarla de
nuevo. El fichero se llama `<ine>.json` y el caso debe ser de ese municipio.

**Uso.** `medir-candidatos` y `calibrar-parcela-franja` leen `--geometrias`
(`curated/validacion/geometrias` por defecto) y comprueban que cada punto cae dentro del término
con el límite del IGN de la caché cruda (`--cache`; con `--sin-red` y límite ausente la
geometría no se aplica y se avisa). Con alguna geometría aplicada, el informe sale
`congelado: false` con el aviso «conjunto no congelado: incluye geometrías de curated/validacion
aún no congeladas», y lleva `geometrias_casos` (casos con línea de `casos.json` y de
`curated/validacion`, solo agregados). La versión congelada nueva que las incluya es otra historia
de #539.

Los mínimos del conjunto (6 casos, 2 de ellos en el ámbito; la meta de 10/5 se alcanzará con nuevas versiones congeladas) los comprueban las
historias #52, #53 y #54, no este formato.

## Casos de campo (historia #547, ADR 0125)

Las comprobaciones de campo que registran las revisoras (`curated/campo/`, ADR 0123) se convierten
en **casos etiquetados** para medir la **precisión** del piloto. Son **circulares**: solo existen en
tramos que señaló el propio sistema, así que miden la precisión y nunca la cobertura. Por eso van
aparte y **no se mezclan con `casos.json`**, que sigue congelado en `validacion-v1` como conjunto
independiente (cobertura).

- **Qué es un caso.** Un indicio o un candidato con estado efectivo `approved` (positivo) o
  `rejected` (negativo) según la tabla común de revisión (simple, doble o desempate) y al menos una
  comprobación vigente `comprobado_en_campo`. Lo demás se cuenta fuera con un motivo cerrado
  (`en_disputa`, `revision_caducada`, `pendiente_segunda_revision`, `sin_revision`,
  `sin_geometria_lineal`, `geometria_no_publicable`, `no_comprobable`, `sin_campo`,
  `sin_comprobar`); las comprobaciones caducadas o huérfanas se cuentan aparte.
- **Formato `casos_campo@1`** en `curated/validacion/campo/<ine>.json`: `formato`, `municipio`,
  `uso: "precision"`, `casos` (colección, id, etiqueta, resultado, mes, rol `revisora` |
  `desempate`, huella del elemento y geometría `MultiLineString` en EPSG:25830 a 0,1 m) y `resumen`
  con los recuentos por colección y motivo. Nunca alias, notas, fotos, día, referencias catastrales
  ni polígonos de parcela. La geometría de un candidato solo entra si su trazado es redistribuible
  y su municipio publica candidatos (ADR 0048).
- **Cómo se regeneran.** El fundador, en su equipo, después de cada importación de campo o de
  revisiones: `uv run python -m parcel_intel.cli.main casos-campo --ambito` y lo sube en su PR
  (guardia de `curated/**`). `--comprobar` dice si algún fichero está desfasado. Un caso cuyo
  elemento cambió de huella queda `caso_caducado` para la medición (#548).
- **Mínimo**: 10 casos (positivos + negativos) por municipio para dar una cifra de precisión; por
  debajo, «no calculable» con el recuento (lo aplica #548).
- **Medición (historia #548, ADR 0142).** `medir-candidatos` y `calibrar-parcela-franja` añaden
  al informe un bloque `campo` con la precisión de campo por municipio y en total, **por
  colección** (`indicios` y `candidatos`, nunca mezcladas). Cada caso es, por este orden,
  `caso_caducado` (huella distinta en la referencia: lo publicado o el informe interno de
  candidatos), `ya_no_senalado` (el método medido ya no lo cubre con `MATCH_CRITERION_V1`) o
  evaluable (verdadero o falso positivo). Precisión = verdaderos / evaluables con 10 evaluables o
  más; por debajo, «no hay casos suficientes para cifrar». La cobertura sigue saliendo solo de
  `casos.json`.
