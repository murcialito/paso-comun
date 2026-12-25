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

Fecha de la pasada: pendiente de la pasada.

## 4. Fuentes por municipio

Pendiente de la pasada: la tabla sale de `data/derived/tandas/lote-1/resumen.md` (vías pecuarias
de IDEM, cada vuelo de la serie v3 y Sentinel-2, con estado `cubre`, `no cubre` o `no legible`,
fecha y URL). Un canal ilegible es `no legible`, nunca `no cubre`.

A mano, con canales consultados y no legibles (pendiente de la pasada): vías comparadas con la
hoja de mayo de 2026 (`data/raw/inventario_vp/`), planimetrías y minutas del IGN, y clasificación
y deslinde en BOE y BOCM (método de #26, #281 y #282; BOCM 1983-2008 con
`bocm-historico-criba --municipio`).

## 5. Carga de revisión

Pendiente de la pasada: discrepancias, indicios, tramos de indicio y candidatos por municipio, del
lote y del piloto con la misma métrica (`resumen-tanda`), y la comparación con la estimación previa
de #961 (de 10 a 30 candidatos y de 40 a 80 indicios por municipio).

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
