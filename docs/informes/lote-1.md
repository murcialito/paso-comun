# Lote 1 (Ciempozuelos, Titulcia y Morata de Tajuña): preparación sin publicar

Historia #965, hija B de #961; ADR 0166. La tanda `lote-1` está en `preparacion`: la tubería
interna escribe en `data/derived/` y no se publica ni se cura nada. Este documento solo lleva
recuentos, estados, fechas y URL de servicio: ni ids de indicio, ni referencias catastrales, ni
coordenadas, ni nombres de propietarios.

Estado: **preparado el código y la tabla; falta la pasada local de la tubería** (orden en
«Pasada local»). Las secciones marcadas «pendiente de la pasada» se rellenan con sus cifras.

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

Fecha de la pasada: 2026-12-25 (interna, con red y caché cruda; sin `publicar-*`, `paquete-*`,
`armar-backoffice`, `datos-privados *`, `avisos*`, `imagenes-comparacion*` ni LLM). Además de lo
listado, la pasada ejecutó las capas de contexto del piloto con `--tanda lote-1` (montes,
planeamiento, callejero, SIGPAC, servidumbre de cauces, nomenclátor, barreras OSM), y tras
`discrepancias`: `zona-edificada`, `planeamiento-trozos` y `red-ign-trozos`. `sentinel-ndvi-indicios`
no admite `--tanda` sin `--ambito`: se lanzó con `--municipio` de los tres.

Pasos que fallaron (la pasada siguió; el motivo es el del mensaje del comando):

- `vias-pecuarias-municipios --tanda lote-1`: sale con 1 por «El recorte produjo 1 hueco(s), no
  modelados» (`ClippedGeometryHasHolesError`); no escribe la capa de ningún municipio de la tanda.
  El mismo error aparece al recortar en `sentinel-ndvi-indicios` para Ciempozuelos.
- `callejero-caminos-municipios`: sale con 1 por «formato no válido: CDVIAL sin la forma esperada»
  en un registro del callejero.
- `nomenclator-ngbe-municipios`: sale con 1 porque falta la capa de vías pecuarias.
- `planeamiento-trozos`: falla en Ciempozuelos y Morata de Tajuña por «clasificación urbanizable
  fuera de la tabla»; Titulcia sale con 0 trozos.
- `sentinel-ndvi-indicios`: falla en Ciempozuelos (el hueco de arriba); en los otros dos, 0 tramos.

## 4. Fuentes por municipio

Salida de `resumen-tanda --tanda lote-1` (2026-12-25). Los tres municipios coinciden:

| Fuente | Ciempozuelos | Titulcia | Morata de Tajuña |
| --- | --- | --- | --- |
| Vías pecuarias de IDEM | no legible (sin capa de vías pecuarias) | no legible | no legible |
| Sentinel-2, campaña 2026 | cubre (141 de 141 escenas buscadas; 124 descargadas y 17 solo SCL) | cubre (141; 120 y 21) | cubre (141; 121 y 20) |
| Serie de vuelos v3 (AMS 1956-57, CM 1975, CM 1991, OLISTAT, SIGPAC, 2006 a 2024: 17 canales) | 17 no legibles (sin ventanas probadas) | 17 no legibles | 17 no legibles |

Un canal ilegible es `no legible`, nunca `no cubre`. Las capas históricas y de vía pecuaria
oficial constan como ausentes en las discrepancias de los tres municipios. Las 17 series de vuelo
no se pueden dar por «no cubre»: no hay ventanas porque no hay indicios, y no hay indicios porque
falta la capa de vías pecuarias (ver §3).

A mano, con canales consultados y no legibles (CA2, pendiente): vías comparadas con la
hoja de mayo de 2026 (`data/raw/inventario_vp/`), planimetrías y minutas del IGN, y clasificación
y deslinde en BOE y BOCM (método de #26, #281 y #282; BOCM 1983-2008 con
`bocm-historico-criba --municipio`). Ninguno de estos canales se ha consultado en esta pasada.

## 5. Carga de revisión

Salida de `resumen-tanda` del lote 1 y del piloto con la misma métrica (2026-12-25). Horas al ritmo
declarado, no medido.

| Tanda | Municipio | Discrepancias | Indicios | Tramos de indicio | Candidatos | Horas |
| --- | --- | --- | --- | --- | --- | --- |
| lote 1 | Ciempozuelos | 98 | 0 | 0 | 0 | 0 |
| lote 1 | Titulcia | 61 | 0 | 0 | 0 | 0 |
| lote 1 | Morata de Tajuña | 127 | 0 | 0 | 0 | 0 |
| piloto | Colmenar de Oreja | 357 | 23 | 89 | 19 | 0 |
| piloto | Aranjuez | 320 | 27 | 90 | 12 | 0,5 |
| piloto | Chinchón | 241 | 20 | 84 | 34 | 0 |
| piloto | Belmonte de Tajo | 22 | 0 | 0 | 0 | 0 |
| piloto | Villaconejos | 75 | 4 | 7 | 8 | 0 |
| piloto | Villarejo de Salvanés | 337 | 6 | 9 | 0 | 0 |
| piloto | Valdelaguna | 128 | 0 | 0 | 0 | 0 |

Discrepancias del lote 1 por tipo: Ciempozuelos 89 de solape, 8 de ausencia en la fuente y 1 de
desplazamiento; Titulcia 46 de solape y 15 de ausencia; Morata de Tajuña 116 de solape y 11 de
ausencia. Caminos de Catastro sin asfaltar dentro de la franja (indicador previo a los indicios):
24 en Ciempozuelos, 20 en Titulcia y 5 en Morata de Tajuña.

NDVI de Sentinel-2 por estado de tramo de indicio: 0 tramos en los tres municipios (Ciempozuelos
no se pudo evaluar por el error de recorte; Titulcia y Morata de Tajuña, 0 tramos). Cero de cada
estado (firma como colindantes, firma distinta, no concluyente, sin datos).

**Lectura: la carga del lote 1 es hoy 0 indicios y 0 horas, y no es un resultado.** Los 0 indicios
y 0 candidatos se deben a que `vias-pecuarias-municipios --tanda lote-1` no generó la capa de
vías pecuarias y el método de indicios parte de ella; no son una medida de los tres municipios.
La comparación con la estimación previa de #961 (de 10 a 30 candidatos y de 40 a 80 indicios por
municipio) queda sin hacer hasta repetir la pasada con la capa. Al ritmo declarado, 40 a 80
indicios serían de 0,5 a 1 hora por municipio.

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
