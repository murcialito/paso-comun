# ADR 0143 — Congelación `validacion-v2` con tres partes: `casos.json`, geometrías curadas y casos de campo

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-15
- Historias: #549 (feature #539, épica #5). Amplía la congelación de #54 (historia #125) y cierra el hueco que dejan el ADR 0125 §1 y la historia #540.

## Contexto
`validacion-v1` congela solo `casos.json` (SHA-256 de sus bytes). Desde #540 las geometrías curadas de `curated/validacion/geometrias/` hacen evaluables casos sin línea, y desde #547/#548 los casos de campo de `curated/validacion/campo/` miden la precisión. Ninguno de los dos entra en la huella: con una geometría aplicada el informe sale siempre «no congelado» y los casos de campo cambian sin que la medición lo diga. Hace falta una versión que congele las tres partes por separado sin tocar `casos.json` ni `validacion-v1`.

## Decisión
1. **Tres partes, una huella cada una y otra del conjunto.** `casos.json`: SHA-256 de sus bytes (como v1). Geometrías y campo: SHA-256 de las líneas `"<sha256 del fichero>  <nombre>\n"` de los `*.json` del directorio (sin recursión), ordenados por nombre; el nombre entra en la huella. Parte sin ficheros o sin directorio = SHA-256 de la cadena vacía (constante). Conjunto = SHA-256 de `"casos.json <a>\ngeometrias <b>\ncampo <c>\n"`.
2. **Formato.** `CONGELADO-vN.md` (N ≥ 2) añade `sha256_geometrias`, `sha256_campo`, `sha256_conjunto`, `geometrias_total` y `campo_casos`, todas o ninguna. Un fichero con las seis claves de v1 se lee como hoy; `CONGELADO.md` no cambia.
3. **Qué se congela.** `congelar-validacion` (solo en local, se niega con `CI`/`GITHUB_ACTIONS`) congela solo si todas las geometrías curadas se aplican (aprobadas, vigentes y con el límite del IGN en la caché) y ningún caso de campo está caducado ni es inválido frente a la referencia de #548. `geometrias_total` es el número de geometrías aplicadas.
4. **Qué es «congelado» al medir.** Con una vigente con partes, un informe está congelado si coinciden las huellas de las partes que lee el comando y se aplican tantas geometrías como `geometrias_total`; si no, avisa con los nombres de las partes que cambiaron (nunca ids) y añade `partes_no_congeladas`. Con una vigente sin partes rige la regla de v1.
5. **CI.** El test de integridad del repo sigue comprobando solo `casos.json`. Los cambios en `curated/validacion/` desmarcan el informe, no rompen CI; `comprobar-validacion` dice qué parte cambió.
6. **Hexagonal.** Todo en el adapter `validation_cases/congelacion.py` (stdlib) y la composición en `cli/main.py`; reutiliza sin cambios `cargar_geometrias_curadas`, `CasosCampoFiles` y `MeasureFieldPrecisionUseCase`. Sin ports, fuentes ni dependencias nuevas.

## Consecuencias
- Coste 0 €.
- `validacion-v1` y sus informes no cambian hasta que el fundador congele la v2 con datos reales, en una PR de `docs/` que fusiona él.
- Regenerar los casos de campo con un caso más, o aprobar una geometría nueva, exige una versión nueva (`validacion-v3`, …) con motivo para volver a medir «congelado».
- Los comandos que no leen casos de campo (`medir-barreras-osm`) no comprueban esa parte.

## Alternativas descartadas
- Una sola huella del conjunto: no dice qué parte cambió.
- Copiar geometrías y casos de campo dentro de `casos.json`: rompe `validacion-v1` y mezcla cobertura con precisión (ADR 0125).
- Hashear el contenido parseado en vez de los bytes: depende del parser y oculta cambios de formato; el render de #547 ya es determinista.
- Que CI falle si cambia una parte: cada importación de campo rompería la rama principal.
- Congelar con geometrías sin aplicar: la huella diría que están y la medición no las usaría.
