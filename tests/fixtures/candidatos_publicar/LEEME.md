# Fixtures de la publicación de tramos a verificar (historias #170 y #172)

**Todo es sintético.** Ningún fichero viene de una consulta real. Reutiliza los
candidatos de `tests/fixtures/candidatos_revision/` (#168): la persona revisora
(`revisora-sintetica`) es inventada y el `trail_id` con forma de referencia catastral
(`99999A00109101`) usa el prefijo de municipio inexistente `99999`.

Se regeneran con:

```bash
uv run python -m tests.fixtures.candidatos_publicar.generar
```

Un test (`tests/adapters/published_layers/test_candidate_sink.py`) comprueba que los
ficheros versionados son los que genera el módulo.

| Fichero | Contenido |
|---|---|
| `candidatos/28043.geojson` | El fichero interno de candidatos de #168 (5 candidatos; uno con el tramo en dos piezas y otro con sujeto de Catastro). |
| `curated/28043/revision.json` | Aprobados con su huella vigente `aprobado`, `propuesto` (dos piezas) y `caducado`; `rechazado` rechazado; `sin_revision` sin entrada (propuesto); sin huérfana. 3 aprobados, 1 propuesto y 1 rechazado. |
| `medicion.json` | Informe de `medir-candidatos` con la forma real (`build_measurement_report`): 6 casos, 4 fuera del ámbito, ninguno evaluable; cocientes no calculables. |
| `medicion_calculable.json` | La misma forma con cobertura 1 de 2 y precisión 1 de 3. |
| `capas/{vias_pecuarias,camino_actual,camino_asfaltado,catastro_caminos}/28043.geojson` | Capas derivadas en el formato común (ADR 0030) para la tabla de convergencia (#315), escritas por `capas_documents()`: las tres vías aprobadas tal cual; un camino sin asfaltar que solapa el 60 % del tramo de `aprobado` (x de 0 a 120 de 200 m: «Aparece» con el umbral 0,5 y «No aparece» con 0,8); una carretera lejos de los tramos (la capa complementaria debe existir); y un polígono VT de Catastro alrededor del tramo de `caducado`, con id con forma de referencia sintética (`99999A00109102`) y atributos (`area_m2`, `clases`) que nunca deben publicarse. Las vías llevan `codigo_via`, `tipo` (`Vereda`) y `municipio_tramo` (historia #399), como la capa de #83. |
| `comparacion/28043.json` | Manifiesto de `imagenes-comparacion` (#172) escrito con el productor real (`read_stretches` + `build_comparison_use_case`) sobre `candidatos/28043.geojson` y un WMS falso (`fake_wms`): respuesta blanca para `AMS_1956-1957`, `SIGPAC` y `PNOA2009`, imagen «con contenido» para el resto. Por ventana: `1956-1957` omitida, `1997-2003` con OLISTAT, `2006-2011` con 2006, `2014-2020` con 2017 y `reciente` con 2023. Las imágenes falsas viven en un temporal; solo se versiona el manifiesto. Las URL son las reales del WMS histórico del IGN. Desde #208 (política v2) la IDEM responde siempre su PNG blanco real (`tests/fixtures/idem_vuelos/tesela_1956_fuera_cobertura_z18.png`): `1975` y `1991` quedan omitidas y los literales del IGN no cambian. |

Caso de los vuelos de Madrid (#208, CA13): `generar_idem.py` encadena `imagenes-comparacion` y
`publicar-candidatos` sobre un tramo de dos ventanas (1975 en las dos, 1991 solo en la primera) y
regenera la fixture del visor `tests/fixtures/site/candidatos_comparacion_idem_28043.geojson`:

```bash
uv run python -m tests.fixtures.candidatos_publicar.generar_idem
```

Oráculos de id público (Bloque 0, `public_candidate_id`): `aprobado` → `980ea673dbc2917f`,
`propuesto` → `fe4fe6c2754e854f`, `caducado` → `9cdd209df9143b26`.
