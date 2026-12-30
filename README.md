# Paso Común

Mapa abierto de caminos públicos y vías pecuarias, con los tramos donde hoy parecen haber desaparecido o quedar dentro de una finca cerrada.

**Visor:** [pasocomun.org](https://pasocomun.org)

Paso Común reconstruye qué trazados deberían ser públicos a partir de fuentes oficiales: la cartografía de vías pecuarias, la red de caminos del IGN, las ortofotos actuales e históricas y los mapas antiguos. Los compara y señala los tramos donde no cuadran. Así, quien defiende un camino puede llegar al ayuntamiento con indicios ordenados, fechados y con su evidencia, y no con sospechas sueltas.

Es un proyecto sin ánimo de lucro y de código abierto.

## Principios

- **Indicios, nunca acusaciones.** El sistema dice «este tramo debería ser público según tal fuente y en la ortofoto de tal año no se distingue», con su confianza y su evidencia. Nunca dice que algo sea ilegal: eso lo decide la administración y, en su caso, un juez.
- **No se nombra a propietarios.** Ningún dato de titularidad entra en el sistema ni aparece en el mapa.
- **Todo indicio se puede rastrear** hasta sus fuentes, con fecha de descarga y licencia, y hasta la regla que lo produjo.
- **Coste casi cero.** Solo datos públicos, análisis por lotes y un sitio estático. Ninguna consulta del visor llama a un modelo de IA.
- **Revisión humana.** Las reglas propuestas por IA y los tramos que se publican como «a verificar» los aprueba una persona.

Más detalle en [`docs/vision.md`](docs/vision.md).

## Estado

La herramienta es para los caminos públicos en general. Hoy hay datos de diez municipios, todos en la Comunidad de Madrid: Aranjuez, Belmonte de Tajo, Chinchón, Ciempozuelos, Colmenar de Oreja, Morata de Tajuña, Titulcia, Valdelaguna, Villaconejos y Villarejo de Salvanés.

Antes de ampliar a otros territorios, el objetivo es llegar a la máxima precisión posible en esa zona, con todas las fuentes disponibles y comprobaciones sobre el terreno.

## Fuentes

| Fuente | Para qué | ¿Se publica? |
|---|---|---|
| Vías pecuarias de la Comunidad de Madrid (IDEM) | Trazado y franja de cada vía | Sí, CC BY 4.0 |
| Órdenes de clasificación (BOE, BOCM) | Anchura legal de cada vía | Sí, citando la orden |
| Red de transporte del IGN (IGR-RT) | Caminos que existen hoy | Sí, como obra derivada |
| Ortofotos del IGN y de la IDEM (1956–2023) | Comparar el terreno a lo largo del tiempo | Solo enlaces a sus servicios |
| Planimetrías del IGN (1870–1950) | Trazados históricos, digitalizados y revisados a mano | Sí, tras revisión |
| Catastro | Señal interna: si un tramo cae en parcelas que no son camino | Solo el resultado derivado, nunca las parcelas |
| SIGPAC | Señal interna de uso agrícola dentro de la franja | No |

Las licencias y las atribuciones exactas están en [`NOTICE`](NOTICE). La verificación de cada fuente está en [`src/parcel_intel/sources/REGISTRY.md`](src/parcel_intel/sources/REGISTRY.md).

## Cómo funciona

1. Por cada municipio se descargan las fuentes y se guardan en una caché cruda inmutable (`data/`, fuera de git).
2. El análisis compara los trazados de cada fuente con una tolerancia según su precisión, y genera indicios con su confianza y su evidencia.
3. Lo publicable se escribe como ficheros estáticos en `site/datos/`, cada uno con su procedencia.
4. El visor (`site/`, con Leaflet) es una página estática servida desde GitHub Pages.

El código sigue una arquitectura hexagonal: el dominio solo usa la biblioteca estándar de Python, y las fuentes externas viven en adaptadores. Las decisiones de diseño están en [`docs/adr/`](docs/adr/).

## Cómo se trabaja

El backlog vive en las [issues](https://github.com/murcialito/paso-comun/issues). Agentes de Claude Code en GitHub Actions refinan las historias, diseñan las grandes, las desarrollan con sus tests y las revisan. La PR se fusiona sola cuando pasan la CI y la revisión. El fundador decide el producto y aprueba lo que se publica.

El proceso completo está en [`docs/proceso.md`](docs/proceso.md), y las lecciones aprendidas en [`docs/lessons/LESSONS.md`](docs/lessons/LESSONS.md).

## Para desarrollar

Hace falta Python 3.12 o superior, [uv](https://docs.astral.sh/uv/) y, para los tests del visor, Node.js 20 o superior.

```bash
uv sync --extra dev        # instalar dependencias
uv run pytest              # tests (no llaman a la red)
uv run mypy                # tipado estricto
uv run ruff check .        # estilo
uv run lint-imports        # capas de la arquitectura hexagonal
```

Algunos tests de integración necesitan PostGIS en local (`infra/docker-compose.yml`). Los comandos de cada etapa del análisis están en [`CLAUDE.md`](CLAUDE.md).

El paquete de Python se llama `parcel_intel`, el nombre anterior del proyecto. No se ha renombrado.

## Participar

- **¿Has visto un indicio que está mal?** Escribe a contacto@pasocomun.org con el identificador del tramo. Lo revisamos a mano. No abras una issue pública con datos de personas o fincas.
- **¿Un fallo en el visor o una idea?** Abre una [issue](https://github.com/murcialito/paso-comun/issues/new/choose).
- **¿Quieres ayudar?** Lee [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **¿Un fallo de seguridad?** Sigue [`SECURITY.md`](SECURITY.md) y no lo publiques en una issue.

Quien participa acepta el [código de conducta](CODE_OF_CONDUCT.md).

## Licencias

- **Código:** [Apache License 2.0](LICENSE).
- **Datos publicados:** CC BY 4.0, con la atribución de cada fuente según [`NOTICE`](NOTICE). Los datos de Catastro no se redistribuyen.

---

## In English

Paso Común is an open, non-profit map of public paths and drove roads (*vías pecuarias*) in Spain. It rebuilds which routes should be public from official sources: livestock-route cartography, the national road and path network, current and historical aerial imagery, and old maps. It then flags stretches where a route seems to have disappeared or to run inside a fenced property.

It reports **leads to verify, never accusations**, and never names landowners. The pilot covers seven municipalities in the south-east of the Madrid region.

Code is Apache 2.0. Published data is CC BY 4.0, with source attributions in [`NOTICE`](NOTICE). The project works in Spanish. Contact: contacto@pasocomun.org.
