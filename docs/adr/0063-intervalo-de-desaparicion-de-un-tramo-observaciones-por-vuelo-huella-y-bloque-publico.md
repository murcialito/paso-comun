# ADR 0063 — Intervalo de desaparición de un tramo: observaciones humanas por vuelo, huella de la imagen y bloque público con texto fijo

- Estado: aceptada
- Fecha: 2026-11-29 (diseño del 2026-11-27)
- Historias: #210 (feature #201), partida en #252, #253 y #254. Continúa los ADR 0042, 0047, 0048 y 0049.

## Contexto

La ficha de un tramo a verificar (#170, #172) lleva imágenes de comparación de varios vuelos, pero no dice
entre qué vuelos dejó de verse el trazado. La feature #201 pide situarlo en el tiempo como «visible en A, no
visible en B». Mirar una ortofoto es un juicio humano: no hay detector automático y ningún LLM entra en el
cálculo. La serie de un tramo no son todos los años de PNOA: cada franja de `COMPARISON_SLOTS` da un solo vuelo
por ventana, y algunos vuelos (SIGPAC, OLISTAT, AMS) cubren un periodo de varios años. Un tramo largo tiene
hasta cuatro ventanas, cada una con su imagen.

## Decisión

1. **Unidad de observación: el vuelo del manifiesto**, con su etiqueta (`"2009"`, `"OLISTAT"`, `"CM_1975"`).
   Orden y años salen del `period` de `FLIGHTS` (`"AAAA"` o `"AAAA-AAAA"`). Un vuelo nuevo (#208) no cambia
   nada.
2. **Entrada humana en git**: `curated/candidatos/<ine>/observaciones.json`, formato cerrado
   (`candidate_id`, `vuelo`, `estado` ∈ {`visible`, `no_visible`, `no_concluyente`}, `reviewed_by`,
   `reviewed_at` con zona horaria, `imagen_sha256`, `nota` opcional con las reglas de la nota de ADR 0047).
   Se lee con stdlib y se rechaza entero ante cualquier desviación; ningún mensaje repite el valor rechazado.
   Ningún agente escribe observaciones reales.
3. **Huella del vuelo**: sha256 de
   `{"vuelo": etiqueta, "imagenes": [[índice de ventana, sha256 de la imagen], …]}` serializado con
   `sort_keys`, separadores compactos y `ensure_ascii`. Cubre todas las ventanas donde el vuelo tiene imagen y
   nada más: ni URL, ni política, ni fechas.
4. **Caducada y huérfana**: con la huella distinta, la observación está caducada; si el candidato no existe,
   no tiene serie o el vuelo no está en su serie, está huérfana. Las dos hacen salir con 1 a
   `observaciones-candidatos` y fallar a `publicar-candidatos` en ese municipio, sin escribir nada. Se valida el
   fichero entero, también las observaciones de candidatos no aprobados.
5. **Cálculo** (`compute_interval`, puro): sin observaciones, «no observado»; menos de dos concluyentes, no
   concluyente; todas iguales, sin cambio o no visible en toda la serie; un «no visible» seguido de un
   «visible», no concluyente (`reaparece`); un vuelo entre A (último visible) y B (primer no visible) sin
   observación concluyente, no concluyente (`ano_sin_observar`); periodos de A y B solapados, no concluyente
   (`periodos_solapados`). Si no, intervalo `[inicio del periodo de A, fin del periodo de B]`.
   `no_concluyente` cuenta como sin observar.
6. **Publicación** (la implementa #253): solo con intervalo, la feature lleva `desaparicion` con `politica`
   («intervalo_desaparicion v1»), `desde_ano`, `hasta_ano`, `texto` y, por extremo, `periodo`, `franja`,
   `atribucion` («Obra derivada de …») y `urls` (las mismas de `imagenes_comparacion`). El texto es la
   plantilla validada por el fundador con los periodos de A y B:
   «En la ortofoto de {A} el trazado se ve; en la de {B} ya no se ve. Es una observación visual sobre
   imágenes públicas, no dice cuándo ni por qué cambió.» Sin intervalo no hay bloque ni motivo público. Ni el
   usuario ni la nota salen del repo de entrada.
7. **Listado de solo lectura** `observaciones-candidatos`: imprime la serie de cada candidato con la huella
   actual de cada vuelo (la que se copia) y el resultado. Es la única forma práctica de rellenar
   `imagen_sha256`.
8. **Capas**: dominio en `domain/disappearance.py`; port `YearObservationSource`; adapter
   `adapters/curated_candidates/observations.py`; casos de uso `ListYearObservationsUseCase` y
   `PublishCandidatesUseCase` (ampliado en #253); composición en `cli/main.py`.
   `check_comparison_coherent` de `published_comparison.py` pasa a pública para que serie y publicación
   compartan la comprobación de #172.

### Umbrales y decisiones de producto a revisar con el fundador

No bloquean; cambiarlos solo toca este ADR, el dominio y sus tests.

- `{A}` y `{B}` son el **periodo** del vuelo: «En la ortofoto de 1997-1999 el trazado se ve…» para OLISTAT.
- El intervalo publicado es el conservador: desde el primer año del periodo de A hasta el último del de B.
- Sin intervalo no se publica nada (ni «sin cambio» ni el motivo de «no concluyente»).
- Una observación de un candidato propuesto o rechazado también bloquea la publicación si caduca.

### Alternativas descartadas

- **Observar por año**: SIGPAC, OLISTAT y AMS no tienen un año, y con una franja por ventana nunca coinciden
  2006, 2009 y 2011 en un mismo tramo.
- **Huella de una sola imagen**: deja sin cubrir las demás ventanas de un tramo largo.
- **Publicar el motivo cuando no hay intervalo**: textos públicos nuevos sin validar y poco útiles para quien
  abre la ficha.
- **Ensanchar el intervalo saltando vuelos sin observar**: daría una horquilla que nadie ha mirado.
- **Comprobar solo las observaciones de aprobados**: una observación caducada de un propuesto se arrastraría
  hasta que se apruebe. Mejor corregirla en la PR que la detecta, como `revision.json`.
- **Detección automática desde la imagen**: otra historia con su ADR.

## Consecuencias

- `publicar-candidatos` leerá también `observaciones.json` del mismo `--curated` (#253). Sin el fichero, el
  resultado no cambia.
- Regenerar el manifiesto con las mismas imágenes no caduca nada. Cambiar una imagen (otra ventana, otro vuelo
  de la franja, caché borrada y vuelta a bajar) caduca las observaciones de ese vuelo.
- Un vuelo nuevo en la serie entre A y B convierte el intervalo en `ano_sin_observar` hasta que alguien lo
  observe, y el bloque deja de publicarse sin fallar.
- `observaciones.json` es público: deja ver cuántos tramos se han observado y con qué resultado, pero no revela
  geometría ni Catastro.
- El kit de campo (#213) admitirá la clave y no la exportará (#253).
- Nota de implementación para #253: `domain/disappearance.py` importa `published_comparison.py`
  (coherencia del manifiesto), así que el bloque público `PublishedDisappearance` y
  `build_published_disappearance` no pueden vivir en `published_comparison.py` sin un import circular; irán en
  un módulo propio que importe los dos.
- Sin dependencias nuevas, sin proveedor nuevo, sin coste recurrente y sin LLM.
