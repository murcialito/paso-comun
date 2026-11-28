# ADR 0062 — Señal «límite de polígono catastral» como corroboración de existencia de los candidatos a corte

- Estado: aceptada
- Fecha: 2026-11-28
- Historia: #218 (feature #199, épica #5). Datos: #217.
- Enmienda el ADR 0039 (§1, §4, §5, §9 y §12). Respeta los ADR 0028, 0041, 0047 y 0048.

> Numeración: el diseño de #218 decía «ADR 00NN, el siguiente libre». Al crear el fichero
> (2026-11-28) el siguiente libre era el 0062.

## Contexto

El ADR 0039 define un candidato a corte como una discrepancia base más una señal que apoya la
condición (i) (no se distingue en la ortofoto actual) o la (ii) (queda dentro de un cierre).
#217 deja en caché los polígonos catastrales rústicos (`CadastralZoning`, `2ndOrder`), de uso
interno. Que un trazado coincida con un límite de polígono no dice nada del cierre. Indica que
el trazado era una línea reconocida al delimitar el catastro rústico, es decir, que el camino
existía. La fuente normativa que se suele citar (una Instrucción de Catastro de 1942) no está
verificada en documento primario y no se cita.

Hay un hecho geométrico. Las parcelas rústicas están dentro de su polígono, así que una muestra
a ≥ m del borde de una parcela ordinaria está a ≥ m del borde de su polígono. Con el mismo
margen, la señal nueva nunca apoya en una muestra donde apoya `parcela_no_camino`, la única
señal de condición que hay hoy.

## Decisión

1. **Corroboración, no condición.** Se añade un tipo de apoyo `existencia_previa`
   (`SignalTarget = CutCondition | Literal["existencia_previa"]` en `SignalRef.condition`). Una
   señal de corroboración nunca entra en las rachas (§3 del ADR 0039), nunca da una condición y
   no puede ser la única señal de un candidato (`CutCandidate.__post_init__`). La definición del
   fundador, (i) o (ii), no cambia.
2. **Señal `limite_poligono_catastral` v1.** Una muestra `apoya` si dista ≤ `hypot(tol(A),
   tol(catastro_vt))` de algún borde de polígono (todos los anillos, como polilíneas cerradas).
   Es `sin_dato` si falta alguna tesela que toca el cuadrado del margen. En otro caso, `no_apoya`.
   Se aplica a vías pecuarias, planimetrías y MTN50, nunca a `catastro_vt`, porque sería circular.
   El dominio solo recibe segmentos: la etiqueta del polígono se descarta en la aplicación.
3. **Entorno.** Para una corroboración, `f_c` y `n_c` se miden sobre el entorno del candidato:
   sus muestras más las del mismo trazado a ≤ `CORROBORATION_CONTEXT_M = 100 m` del tramo. Si se
   midieran solo en el tramo, valdrían 0 con la señal de parcelas, por el hecho del contexto. El
   candidato registra `longitud_entorno_m` cuando concurre una corroboración.
4. **Confianza.** La corroboración entra en el mismo O ruidoso:
   `confianza = min(d, round(d · (1 − Π_s (1 − w_s · f_s)), 3))`, con `w = 0,3` para
   `limite_poligono_catastral`, la mitad que `parcela_no_camino` porque no habla del cierre.
   Mantiene las tres garantías del ADR 0039 §4: una señal que concurre nunca baja la confianza,
   dos ordenan por encima de una, y la confianza nunca supera la de la base.
5. **Versiones e identificador.** `CUT_METHOD` pasa a `candidato_corte@2`. El `candidate_id` deja
   de usar la versión del método y usa la constante congelada `CANDIDATE_ID_METHOD =
   candidato_corte@1`. El id identifica el tramo (método, municipio, fuente, trazado A y tramo);
   la versión vive en `method` y en la huella de revisión (ADR 0047), que sí cambia. Así una
   versión que no mueve tramos no deja huérfanas las revisiones ni los manifiestos de imágenes:
   solo las hace caducar para que se vuelvan a mirar. El identificador público (ADR 0048 §4) no
   cambia en esta decisión.
6. **Publicación.** Ningún texto público cambia, y esta señal no tiene plantilla interna ni
   pública. La confianza en palabras de un candidato publicado puede cambiar, y la revisión humana
   lo cubre: la huella caduca. Si un candidato tiene una corroboración que usa Catastro y no tiene
   `parcela_no_camino`, la ficha no se construye (`UncitedCatastroSignalError`) hasta que el
   fundador apruebe un texto que la cite (ADR 0041 §2).
7. **Medición.** La corroboración no crea, quita ni mueve tramos, y el arnés no lee la confianza
   (ADR 0039 §9). Por eso cobertura y precisión son iguales antes y después, por construcción. Un
   test lo comprueba con el productor real. `docs/validacion/casos.json` no se toca.

### Ejemplo trabajado (oráculo de #218)

- Trazado, base y parcela: los del ADR 0039 §4. Vía pecuaria de (0, 0) a (200, 0), `d = 0,691`,
  parcela ordinaria x ∈ [50, 150], y ∈ [−50, 50] y margen de 11,180 m.
- Polígonos: Z1, el rectángulo x ∈ [−100, 50], y ∈ [3, 103], y Z2, el rectángulo
  x ∈ [150, 300], y ∈ [3, 103].
- Veredictos: apoyan las muestras de x = 2,5…57,5 y de x = 142,5…197,5 (24 de 40; a x = 57,5 la
  esquina (50, 3) dista 8,078 m). No apoyan las de x = 62,5…137,5 (la esquina dista 12,855 m).
- Candidato: de (60, 0) a (140, 0). Entorno de 100 m: las 40 muestras, 200 m. `f_c = 120 / 200 =
  0,6`.
- Confianza: `round(0,691 · (1 − (1 − 0,6) · (1 − 0,3 · 0,6)), 3) = round(0,691 · 0,672, 3) =
  0,464`. Sin la corroboración, 0,415 (ADR 0039).
- Sin la parcela: ningún candidato.

### Límites conocidos (umbrales razonados, no calibrados; a revisar con el fundador)

- `w = 0,3`, `CORROBORATION_CONTEXT_M = 100 m` y el margen del par, sin calibrar. Cada cambio sube
  `CUT_METHOD.version` y la de la señal.
- Un límite de polígono puede seguir un arroyo, una vía de tren o el límite del término, y no solo
  un camino. No se excluyen: la señal nunca crea candidatos y su peso es bajo.
- En una cañada de semianchura mayor que el margen, un límite en el borde de la franja no cuenta.
- Catastro no es fehaciente, y un polígono no prueba la titularidad pública del camino.

## Alternativas descartadas

- **Tercera condición.** Cambia la definición del fundador, y un trazado que sigue un límite sin
  ningún indicio de corte sería candidato.
- **Medir la corroboración solo en las muestras del tramo.** Por el hecho del contexto, valdría
  siempre 0 con la señal de parcelas.
- **Factor aparte que multiplica la confianza.** Podría superar `d` o exigir otra fórmula. El O
  ruidoso ya da las garantías.
- **Subir `CUT_METHOD` sin congelar el id.** Las 40 revisiones de Colmenar y los manifiestos de
  imágenes quedarían huérfanos aunque ningún tramo cambie.
- **No subir `CUT_METHOD`, como #183 (ADR 0050).** Aquí cambia la confianza y la fórmula, no solo
  una capa de entrada, y la medición debe poder distinguir los métodos.
- **Excluir los límites del término.** Exigiría un umbral nuevo sin verificar, porque los límites
  del IGN y de Catastro difieren en metros o decenas de metros. Y un límite de término que sigue un
  camino también indica que el camino existía.

## Consecuencias

- Las aprobaciones de `curated/candidatos/28043/revision.json` caducan: hay que renovar su
  `candidate_sha256` con `revision-candidatos` antes de volver a publicar, y hay que volver a
  ejecutar `medir-candidatos`, porque `publicar-candidatos` exige el mismo método.
- `candidatos-corte` pide también los polígonos (los de `catastro-poligonos`). Sin ellos, la señal
  sale `sin_datos` y los candidatos son los mismos, sin corroboración.
- Las señales de la condición (i) (H4 y H5 del ADR 0039) heredan la corroboración sin cambios. Su
  historia decide el texto público si un candidato sin `parcela_no_camino` llega a tener
  corroboración catastral.
- Sin dependencias nuevas, sin proveedor nuevo, sin coste recurrente y sin LLM.

### Notas de la implementación (#218)

- El identificador público de un tramo publicado (`public_candidate_id`, ADR 0048 §4) sigue
  incluyendo `candidate.method`, como fija ese ADR. Por eso, cuando se vuelvan a publicar los
  tramos de Colmenar con candidatos v2, su id público cambiará aunque su `candidate_id` no. Este
  ADR no lo toca (§5); si se quiere que el id público sobreviva a un cambio de versión, lo decide
  otra historia.
- Las fixtures versionadas de #168 y #170 (`tests/fixtures/candidatos_revision/`,
  `tests/fixtures/candidatos_publicar/`) son ficheros de `candidato_corte@1`, que el lector
  acepta. Su generador fija ese método (`FIXTURE_METHOD`) en vez de leer `CUT_METHOD`, así que
  los ficheros no cambian.
- La ampliación de las zonas al pedir teselas de polígonos es `CORROBORATION_CONTEXT_M` más el
  mayor margen de los pares de `ZONING_SIGNAL_SOURCES` (el de las planimetrías, unos 50 m): en
  total unos 150 m.
