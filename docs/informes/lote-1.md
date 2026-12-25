# Lote 1 (Ciempozuelos, Titulcia y Morata de Tajuña): preparación sin publicar

Historia #965, hija B de #961; ADR 0166. La tanda `lote-1` está en `preparacion`: la tubería
interna escribe en `data/derived/` y no se publica ni se cura nada. Este documento solo lleva
recuentos, estados, fechas y URL de servicio: ni ids de indicio, ni referencias catastrales, ni
coordenadas, ni nombres de propietarios.

Desde el 2026-12-25 la tanda está en `revision` (decisión del fundador en sesión local, historia
#990, ADR 0168): sus indicios van al backoffice y siguen sin publicarse ni curarse.

Estado: **pasada interna hecha el 2026-12-25 (§3 a §5); sin publicar.** Quedan la consulta manual
de canales (CA2) y el umbral por tanda (§6).

## 1. Los tres municipios

Decisión del fundador: #961, 2026-12-24. Perales de Tajuña (28110) y San Martín de la Vega
(28132) quedan de reserva para la siguiente tanda.

| INE | Nombre del límite del IGN | Código de Catastro | Título de la entrada del feed ATOM (consulta 2026-12-24) | Estado del código | Vecinos del piloto (vértices compartidos) |
| --- | --- | --- | --- | --- | --- |
| 28040 | Ciempozuelos | 28040 | `28040-CIEMPOZUELOS Cadastral Parcels` | verificado | Aranjuez 251, Chinchón 255 (y Titulcia, del lote, 386) |
| 28147 | Titulcia | 28147 | `28147-TITULCIA Cadastral Parcels` | verificado | Aranjuez 193, Chinchón 170 (y Ciempozuelos, del lote, 386) |
| 28091 | Morata de Tajuña | 28091 | `28091-MORATA DE TAJUÑA Cadastral Parcels` | verificado | Chinchón 141, Valdelaguna 10 |

- Feed leído: `https://www.catastro.hacienda.gob.es/INSPIRE/CadastralParcels/28/ES.SDGC.CP.atom_28.xml`
  (codificación ISO-8859-1; el certificado TLS de `curl` falla en el entorno de desarrollo y se
  leyó con `curl -k` solo para esta lectura de datos públicos). El código de Catastro coincide
  con el INE en los tres, pero se leyó del feed, no se supuso.
- Verificación local del 2026-12-24 con el método de #511 (`tests/acceptance/test_historia_965.py`
  con `PASO_COMUN_CATASTRO_REAL=1`): para cada municipio, una tesela de 900 m centrada en un
  punto interior del límite del IGN devuelve del WFS parcelas rústicas con el prefijo del código
  y `Consulta_DNPPP` (provincia `MADRID` y nombre de Catastro) reconoce una. Es una comprobación
  más laxa que la de #511 (no exige que todas las parcelas interiores lleven el prefijo).
- Vértices compartidos: límites del IGN reproyectados a EPSG:25830, vértices redondeados al
  centímetro (la tabla de `REGISTRY.md` cuenta en EPSG:4258).
- Las cajas declaradas de los vuelos IDEM de 1956, 1975 y 1991 (REGISTRY, #206) cubren el lote
  con holgura (decenas de km al borde): la cobertura real sale ventana a ventana de la serie v3.

## 2. LiDAR y Catastro histórico

LiDAR (MDT02): no entra en el método (decisión del fundador, #961, 2026-12-24); ningún indicio ni candidato lo usa.

La falta de hojas MDT02 no bloquea el lote. Ningún paso de la pasada pide ni lee
LiDAR. El Catastro histórico es opcional y tampoco bloquea.

## 3. Pasada local (orden y comandos)

Se ejecuta en el checkout con datos, con red y caché cruda; cada paso lee lo que escribió el
anterior. Un paso que falla en un municipio se anota abajo como `no legible` con el motivo y el
resto sigue. No se ejecutan `imagenes-comparacion*`, `paquete-*`, `datos-privados *`,
`armar-backoffice` ni `publicar-*`.

```bash
uv run python -m parcel_intel.cli.main vias-pecuarias-municipios --tanda lote-1
uv run python -m parcel_intel.cli.main camino-actual-municipios --tanda lote-1
uv run python -m parcel_intel.cli.main catastro-caminos --codigo 28040
uv run python -m parcel_intel.cli.main catastro-caminos --codigo 28147
uv run python -m parcel_intel.cli.main catastro-caminos --codigo 28091
# capas de contexto que leyó la última pasada del piloto, cada una con --tanda lote-1
uv run python -m parcel_intel.cli.main discrepancias --tanda lote-1
uv run python -m parcel_intel.cli.main candidatos-corte --tanda lote-1
uv run python -m parcel_intel.cli.main tramos-indicio --tanda lote-1
uv run python -m parcel_intel.cli.main imagenes-serie-indicios --tanda lote-1
uv run python -m parcel_intel.cli.main sentinel-ndvi-municipios --tanda lote-1 --campana 2026
uv run python -m parcel_intel.cli.main resumen-tanda --tanda lote-1 --indicios-por-hora 100
uv run python -m parcel_intel.cli.main resumen-tanda --tanda piloto --indicios-por-hora 100
```

Fecha de la pasada: 2026-12-25 (interna, con red y caché cruda, con el código de #997/#998; sin
`publicar-*`, `paquete-*`, `armar-backoffice`, `datos-privados *`, `avisos*`, `imagenes-comparacion*`
ni LLM). Una primera pasada del mismo día, sin esas correcciones, dio 0 indicios porque
`vias-pecuarias-municipios` no generaba la capa; no vale y se sustituye por esta. Además de lo
listado, se ejecutaron las capas de contexto del piloto con `--tanda lote-1` (montes,
planeamiento, callejero, SIGPAC, servidumbre de cauces, nomenclátor, barreras OSM) y, tras
`discrepancias`: `zona-edificada`, `planeamiento-trozos` y `red-ign-trozos`. Salieron con 0 todos
los pasos salvo los dos siguientes.

Pasos que fallaron: ninguno en la pasada final. Dos incidencias resueltas el mismo día:

- `tramos-indicio --tanda lote-1` fallaba en los tres (construía las capas de vías pecuarias solo de
  los 7 municipios del ámbito). Lo corrigió #1000/#1001; tras él, `tramos-indicio`,
  `imagenes-serie-indicios` y `sentinel-ndvi-indicios --tanda lote-1 --campana 2026` se
  repitieron y salieron con 0.
- `imagenes-serie-indicios` falló una vez en Ciempozuelos por un `HTTPError` del vuelo CM 1991; se
  repitió y salió con 0.

La pasada está completa: todos los pasos de la tubería han salido con 0 sobre los tres municipios.

## 4. Fuentes por municipio

Salida de `resumen-tanda --tanda lote-1` (2026-12-25):

| Fuente | Ciempozuelos | Titulcia | Morata de Tajuña |
| --- | --- | --- | --- |
| Vías pecuarias de IDEM | cubre (12 vías en el término; 17 en la capa recortada, con tramos de vecinos) | cubre (11; 15) | cubre (12; 18) |
| Sentinel-2, campaña 2026 | cubre (141 de 141 escenas) | cubre (141 de 141) | cubre (141 de 141) |
| Vuelos 1956-57, CM 1975, CM 1991, OLISTAT, SIGPAC, 2006, 2009, 2011, 2014, 2017, 2020, 2023 (12 canales) | cubren (36 de 36 ventanas) | cubren (8 de 8) | cubren (22 de 22) |
| Vuelos 2012, 2015, 2018, 2021, 2024 (5 canales) | cubren parcialmente (13, 13, 4, 4 y 4 de 36 ventanas) | no cubre (0 de 8) | no cubre (0 de 22) |

Un canal ilegible es `no legible`, nunca `no cubre`: ninguna fuente de esta pasada quedó
`no legible`. Las capas históricas (minuta y MTN 50, planimetría, plano real sitio, topografía
grabada) constan como ausentes en las discrepancias de los tres municipios.

A mano, con canales consultados y no legibles (CA2, pendiente): vías comparadas con la
hoja de mayo de 2026 (`data/raw/inventario_vp/`), planimetrías y minutas del IGN, y clasificación
y deslinde en BOE y BOCM (método de #26, #281 y #282; BOCM 1983-2008 con
`bocm-historico-criba --municipio`). Ninguno de estos canales se ha consultado en esta pasada.

## 5. Carga de revisión

Salida de `resumen-tanda` del lote 1 y del piloto con la misma métrica (2026-12-25). Horas al ritmo
declarado, no medido, sobre los indicios.

| Tanda | Municipio | Discrepancias | Indicios | Tramos de indicio | Candidatos | Horas |
| --- | --- | --- | --- | --- | --- | --- |
| lote 1 | Ciempozuelos | 129 | 31 | 115 | 37 | 0,5 |
| lote 1 | Titulcia | 70 | 9 | 15 | 2 | 0 |
| lote 1 | Morata de Tajuña | 145 | 18 | 76 | 56 | 0 |
| piloto | Colmenar de Oreja | 357 | 23 | 89 | 19 | 0 |
| piloto | Aranjuez | 320 | 27 | 90 | 12 | 0,5 |
| piloto | Chinchón | 241 | 20 | 84 | 34 | 0 |
| piloto | Belmonte de Tajo | 22 | 0 | 0 | 0 | 0 |
| piloto | Villaconejos | 75 | 4 | 7 | 8 | 0 |
| piloto | Villarejo de Salvanés | 337 | 6 | 9 | 0 | 0 |
| piloto | Valdelaguna | 128 | 0 | 0 | 0 | 0 |

Discrepancias del lote 1 por tipo: Ciempozuelos 111 de solape, 11 de ausencia en la fuente y 7 de
desplazamiento; Titulcia 54 de solape y 16 de ausencia; Morata de Tajuña 132 de solape, 11 de
ausencia y 2 de desplazamiento. Trozos de indicio con planeamiento y red del IGN evaluados: 307
(Ciempozuelos), 24 (Titulcia) y 193 (Morata de Tajuña); suelo urbano en 23, 0 y 5 de ellos.

NDVI de Sentinel-2 por estado de tramo de indicio (campaña 2026, 141 escenas por municipio, 0 fallidas):

| Estado | Ciempozuelos | Titulcia | Morata de Tajuña |
| --- | --- | --- | --- |
| firma como colindantes | 9 | 2 | 0 |
| firma distinta | 18 | 0 | 0 |
| no concluyente | 28 | 4 | 23 |
| sin datos | 60 | 9 | 53 |
| tramos | 115 | 15 | 76 |

Tramos de indicio: de los 31, 9 y 18 indicios, 24, 9 y 16 tienen eje de vía pecuaria; salen 115, 15 y
76 tramos, de ellos muy cortos 33, 8 y 13. Es una señal interna de apoyo a la revisión, no una conclusión.

Comparación con la estimación previa de #961 (de 10 a 30 candidatos y de 40 a 80 indicios por
municipio): los indicios quedan por debajo en los tres (31, 9 y 18 frente a 40-80) y los candidatos
por encima en Ciempozuelos y Morata de Tajuña (37 y 56 frente a 10-30) y por debajo en Titulcia
(2). En total son 58 indicios y 95 candidatos en los tres municipios. La agrupación en tramos no
cambia los indicios (31, 9 y 18), así que la comparación y las horas se mantienen. Al ritmo declarado, 58 indicios son unas 0,6 horas
en total (media hora para Ciempozuelos y menos de media hora para cada uno de los otros dos).

Ritmo de revisión: **unos 100 indicios por hora**, dato declarado por el fundador el 2026-12-24
(#965), no medido. #960 no publica un ritmo medido; no se inventa otro. Con ese ritmo, las horas de
un municipio son sus indicios entre 100, redondeadas a la media hora.

Decisión del fundador (2026-12-24): en el lote 1 se revisan todos los indicios y candidatos; en
general todo acabará revisado, pero la revisión no bloquea avanzar a la siguiente tanda.

## 6. Muestra y umbral por tanda (recomendación, la decide el fundador)

Para dar una cifra de precisión por tanda con un margen razonable basta una muestra al azar sin
reposición. Con confianza del 95 % y el peor caso de proporción (p = 0,5), el tamaño es
n0 = 1,96² · 0,25 / e², corregido por población finita: n = n0 / (1 + (n0 − 1) / N).

| Indicios de la tanda (N) | Margen ±10 % | Margen ±15 % |
| --- | --- | --- |
| 40 | 29 | 21 |
| 80 | 44 | 29 |
| 200 | 66 | 36 |
| 400 | 78 | 39 |

Supuestos: muestreo aleatorio simple sobre los indicios de la tanda; precisión como proporción de
indicios que la revisora confirma (circular, no contra una verdad independiente: ver
`docs/validacion/cierre-piloto.md`); sin estratificar por municipio. Con el ritmo declarado, una
muestra de 44 indicios son unos 26 minutos. El umbral por debajo del cual conviene priorizar
revisar una tanda se propone con las precisiones del piloto y del lote 1 ya revisadas: pendiente de
esas revisiones (hoy el lote 1 no tiene ninguna).

## 7. Despliegue en el backoffice (historia #990)

Anotado por la sesión principal (sin ids de indicio ni referencias catastrales, solo fecha y
recuentos). `estado/backoffice.json` del privado lista `municipios_revision` con los tres INE del
lote. La cola única no se ha podido ver en vivo (Access) ni con `wrangler dev`.

| Fecha | Qué se hizo | Indicios por municipio (28040, 28147, 28091) | Indicios del piloto | Total en la cola | Subido al privado |
| --- | --- | --- | --- | --- | --- |
| 2026-12-25 | `imagenes-comparacion-indicios --tanda lote-1`, `revision-tanda --tanda lote-1` (101, 12 y 55 paquetes de indicios), `datos-privados subir-paquetes-revision --tanda lote-1`, plantillas copiadas al privado y despliegue con `forzar` (run 51754619922, en verde) | 31, 9, 18 indicios (101, 12 y 55 paquetes) | los de los 5 municipios con indicios publicados, sin cambios | no comprobado tras Access | Sí: un adjunto por municipio en `backoffice_paquetes_revision` |
