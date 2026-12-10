# Runbook: candidatos, imágenes, paquetes y armado del backoffice en los 7 municipios del piloto

Historia #512 (hija de #503). Procedimiento **local y del fundador**: Catastro (`ovc.catastro.meh.es`)
rechaza a los runners de GitHub Actions (lecciones de #37 y #209), así que ningún workflow ni agente
autónomo hace esta pasada. Los agentes solo mantienen este procedimiento y sus comprobaciones sin red.
Todo lo que sale es **interno**: vive en `data/` (fuera de git), nunca bajo `site/`.

Los resultados se anotan solo como recuentos (§6): nada de propietarios ni de referencias catastrales.

## 1. Los 7 municipios

La tabla sale de `CADASTRE_MUNICIPALITIES` (`src/parcel_intel/domain/cadastre_codes.py`, historia #511).
Un test la compara con ese módulo y falla si falta, sobra o difiere un municipio. Si un municipio pasa
a `verificado`, esta tabla se actualiza en la misma PR.

| Municipio | INE | Límite del IGN | Código de Catastro | Estado | Orden de `catastro-caminos` |
|---|---|---|---|---|---|
| Colmenar de Oreja | 28043 | Colmenar de Oreja | 28043 | verificado | `uv run python -m parcel_intel.cli.main catastro-caminos --provincia MADRID --municipio "COLMENAR DE OREJA" --codigo 28043` |
| Aranjuez | 28013 | Aranjuez | 28013 | verificado | `uv run python -m parcel_intel.cli.main catastro-caminos --provincia MADRID --municipio "ARANJUEZ" --codigo 28013` |
| Chinchón | 28052 | Chinchón | 28052 | verificado | `uv run python -m parcel_intel.cli.main catastro-caminos --provincia MADRID --municipio "CHINCHON" --codigo 28052` |
| Belmonte de Tajo | 28019 | Belmonte de Tajo | 28019 | verificado | `uv run python -m parcel_intel.cli.main catastro-caminos --provincia MADRID --municipio "BELMONTE DE TAJO" --codigo 28019` |
| Villaconejos | 28170 | Villaconejos | 28170 | verificado | `uv run python -m parcel_intel.cli.main catastro-caminos --provincia MADRID --municipio "VILLACONEJOS" --codigo 28170` |
| Villarejo de Salvanés | 28180 | Villarejo de Salvanés | 28180 | verificado | `uv run python -m parcel_intel.cli.main catastro-caminos --provincia MADRID --municipio "VILLAREJO DE SALVANES" --codigo 28180` |
| Valdelaguna | 28157 | Valdelaguna | 28157 | verificado | `uv run python -m parcel_intel.cli.main catastro-caminos --provincia MADRID --municipio "VALDELAGUNA" --codigo 28157` |

`--codigo` es el **INE** del ámbito (el código de Catastro sale de la tabla); `--provincia` y
`--municipio` son opcionales y, si se pasan, mandan en `Consulta_DNPPP`. Sin `--bbox`, la rejilla es
el límite del IGN redondeado hacia fuera.

## 2. Municipios `pendiente_local` (#511)

Desde el 2026-12-10 los siete municipios del piloto están `verificado` (dos pasadas del CA6 de #511 en
local, 2026-12-05 y 2026-12-10; `REGISTRY.md`). Esta sección vale para un municipio nuevo que entre
en la tabla como `pendiente_local`.

Un municipio `pendiente_local` se ejecuta igual, pero:

- Cada comando que usa el código de Catastro imprime en stderr el aviso de #511
  (`código de Catastro … sin verificar (pendiente_local)`). Es lo esperado; no es un fallo.
- **Nada de ese municipio se publica**: `publicar-candidatos` no se ejecuta hasta que el fundador lo
  pase a `verificado` en una PR suya (CA6 de #511). Esta historia no cambia esa tabla ni
  `CANDIDATE_PUBLISHABLE_MUNICIPALITIES`.
- **Se empieza por la tesela de comprobación de #511 CA6**, que debe devolver parcelas del término
  esperado antes de lanzar el municipio entero:

  ```bash
  PASO_COMUN_CATASTRO_REAL=1 uv run pytest -m "integration and fuera_de_ci" tests/acceptance/test_historia_511.py
  ```

  Si la tesela de un municipio no trae parcelas de su término, no sigas con él: anótalo como fallo (§6).

## 3. Orden de la pasada

Por municipio `<ine>` (los comandos con `--ambito` valen para los siete a la vez):

```bash
# 1. Capas previas
uv run python -m parcel_intel.cli.main vias-pecuarias-municipios
uv run python -m parcel_intel.cli.main camino-actual-municipios
# 2. Caminos de Catastro (la orden de la tabla del §1)
uv run python -m parcel_intel.cli.main catastro-caminos --codigo <ine>
# 3. Discrepancias (entrada de los candidatos)
uv run python -m parcel_intel.cli.main discrepancias --ambito
# 4. Candidatos a corte
uv run python -m parcel_intel.cli.main candidatos-corte --ambito
# 5. Imágenes de comparación (el fichero interno de candidatos como --tramos)
uv run python -m parcel_intel.cli.main imagenes-comparacion --municipio <ine> --tramos data/derived/candidatos/interno/<ine>.geojson
# 6. Paquetes de evidencia
uv run python -m parcel_intel.cli.main paquete-evidencia --ambito
# 7. Subir los paquetes al repo privado (#652, ADR 0122): solo local, nunca desde Actions
uv run python -m parcel_intel.cli.main datos-privados subir-paquetes --municipio <ine> [--municipio ...]
# 8. Armado del backoffice
uv run python -m parcel_intel.cli.main armar-backoffice --municipio <ine> [--municipio ...]
```

El orden no se altera: cada paso lee lo que escribió el anterior.

## 4. Verificación por paso (sin red)

| Paso | Comprobación |
|---|---|
| Capas previas | Existen `data/derived/vias_pecuarias/<ine>.geojson`, `camino_actual/<ine>.geojson` y `camino_asfaltado/<ine>.geojson`. |
| `catastro-caminos` | Sale con 0, imprime el resumen (número de parcelas de camino) y existe `data/derived/catastro_caminos/<ine>.geojson`. Con `--sin-red` se repite desde la caché. |
| `discrepancias` | Sale con 0 y existe `data/derived/discrepancias/interno/<ine>.geojson`. |
| `candidatos-corte` | Existe `data/derived/candidatos/interno/<ine>.geojson`; `uv run python -m parcel_intel.cli.main revision-candidatos --municipio <ine>` termina sin fallos. |
| `imagenes-comparacion` | Sale con 0 y existe `data/derived/comparacion/<ine>.json`; anota el número de ventanas. |
| `paquete-evidencia` | Imprime una línea `<ine>: N paquetes -> data/derived/backoffice/paquetes/<ine>/ (<bytes> bytes)`. |
| `datos-privados subir-paquetes` | Por municipio imprime `<ine>: subido <id> (N paquetes, <bytes> bytes)` o `<ine>: sin cambios`; sale con 0. Un `FALLO <ine>: …` solo da recuentos (sin nombres de fichero ni ids) y sale con 1: arregla los paquetes con `armar-backoffice` en local, que da el detalle. Con `CI` o `GITHUB_ACTIONS` definidas se niega. |
| `armar-backoffice` | Sale con 0; existe `data/derived/backoffice/despliegue/public/paquetes/<ine>/`. |

Un municipio **sin candidatos** (`sin candidatos`) **no es un fallo**: no hay imágenes ni paquetes, se
anota 0 y se sigue con el siguiente. Un fallo de un municipio no frena los demás; anótalo con su
motivo y vuelve a lanzar solo ese.

## 5. Despliegue

El despliegue es **solo del fundador**, con la versión de la herramienta fijada: ver
[`docs/runbook-backoffice.md` §11](runbook-backoffice.md#11-despliegue-con-datos-historia-436-adr-0078-6).
Prohibiciones, que se repiten aquí:

- nada de esto va bajo `site/` ni dentro de `infra/`;
- ningún workflow arma ni despliega el backoffice;
- ninguna credencial de Cloudflare en GitHub;
- ningún agente en la política de Access.

Ningún agente lanza el despliegue en ningún caso.

## 6. Anotar el resultado

Tras la pasada, el fundador añade en `src/parcel_intel/sources/REGISTRY.md`, en la sección
«Pasada local del piloto (#512)», un bloque por municipio con esta plantilla:

```
- <Municipio> (<ine>):
  - fecha: AAAA-MM-DD
  - comandos ejecutados: <lista de subcomandos>
  - parcelas de camino: N
  - candidatos: N
  - ventanas de imagen: N
  - paquetes: N
  - bytes del despliegue armado: N
  - fallos: ninguno | <paso>: <motivo>
```

Solo recuentos: nunca referencias catastrales, números de parcela, identificadores internos de
tramo o de candidato ni nombres de personas. Quien anota el resultado quita la etiqueta
`pendiente-local` de la PR de #512.
