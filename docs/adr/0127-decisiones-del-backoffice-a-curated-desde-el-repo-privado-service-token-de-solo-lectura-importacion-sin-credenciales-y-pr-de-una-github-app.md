# ADR 0127 — Decisiones del backoffice a curated/ desde el repo privado: service token de solo lectura, importación sin credenciales y PR de una GitHub App

- Estado: propuesta (la acepta el fundador al aprobar la PR)
- Fecha: 2026-12-08
- Historias: #707 (hijas #708, #709, #710 y #711; aparte, #712)
- Enmienda: ADR 0094 §1 (guarda de entorno), ADR 0078 §5 (cómo llegan las decisiones a curated/) y §10 (sin service tokens), ADR 0122 §2 (reparto local/CI) y los ADR de #566 y #658 (guarda de sus importadores)
- Relacionados: ADR 0055 (repo privado), 0059 (sincronización), 0080 (paquete de evidencia), 0123 (comprobaciones de campo)

## Contexto
Llevar las decisiones del backoffice a `curated/` son hoy, por municipio, tres descargas con la sesión de Access, cuatro comandos locales y una PR a mano (runbook §11). El fundador decidió el 2026-12-08 automatizarlo, en línea con el ADR 0122. Hay cuatro restricciones:
1. Los logs públicos no pueden ver nada privado.
2. Ningún workflow del público toca el Worker, R2 ni el privado.
3. En `curated/` solo entra lo que hoy escriben los importadores, que validan todo o nada.
4. La PR la fusiona siempre el fundador.
Además, #703 cambiará los tramos de muchos candidatos y habrá decisiones con huella caducada.

## Opciones
- Comando local que lo haga todo: no añade credenciales, pero el fundador tiene que lanzarlo. No es automático. Se descarta.
- Workflow del privado que lee R2 con un token S3: podría leer notas, nombres de foto e instantes exactos, y duplicaría la puerta de doble revisión del Worker. Se descarta.
- Workflow del privado que llama a las rutas de exportar del Worker con un service token de Access: el Worker ya aplica la huella vigente y la puerta, y omite lo privado. **Elegida.**
- Para escribir en el público, PAT del fundador o GitHub App: el PAT caduca, va ligado a su cuenta y la PR saldría a su nombre. **Elegida la App**, aprobada por el fundador el 2026-12-08.

## Decisión
### 1. Dónde y cuándo
Workflow `exportar-decisiones` en el repo privado (plantilla en `docs/plantillas/paso-comun-datos/`), cada 6 horas y a mano. Municipios: los de `estado/backoffice.json`. Una clave de intento (commit de `main` + huella de las exportaciones sin su instante) evita repetir un fallo en las pasadas programadas.

### 2. Reparto de poderes
- `exportar`: solo el service token. Sin checkout del público ni Python.
- `importar`: sin credenciales, salvo el `github.token` del privado para `datos-privados sincronizar`. Ejecuta código de `main` del público.
- `abrir-pr`: solo el token de la App. Sin checkout del público ni Python.
- `registrar` y `avisar`: el privado, como en el ADR 0122.

### 3. Service token de Access de solo lectura
- Lo crea el fundador. El Worker lo reconoce por `common_name` igual al secreto `SERVICIO_EXPORTAR` en un JWT de Access sin `email`, con `type = app` y `sub` vacío; la firma, `iss`, `aud` y `exp` se comprueban como siempre.
- Esa identidad solo puede hacer `GET` de las tres rutas de exportar; todo lo demás, 403.
- Política Service Auth en la misma aplicación de Access.
- Enmienda el ADR 0078 §10: se admite un service token, solo para exportar.

### 4. Importación en el runner
- Los tres importadores se ejecutan con `CI` si `GITHUB_REPOSITORY` es exactamente el repo privado, la misma excepción que `datos-privados sincronizar` (#651). `subir-paquetes` y `avisos` siguen cerrados. Ningún workflow del público los ejecuta.
- Las huellas de los candidatos salen del `indice.json` del paquete vigente del catálogo privado: es la huella del Worker desplegado. El modo local sigue leyendo el fichero interno; los bytes de `curated/` son los mismos con las dos fuentes.

### 5. Decisiones caducadas
Modo `--caducadas informar`, solo el del workflow: importa las vigentes, salta las de huella caducada o elemento ausente y las lista por id, sin huellas, en el resumen. Las demás validaciones siguen siendo todo o nada. El modo por defecto (`fallar`) no cambia.

### 6. La PR
- Una sola PR abierta en la rama `decisiones-backoffice`, autor el bot de la App.
- Un commit por pasada (API de Git Data) sobre el commit de `main` usado.
- La rama solo se mueve si su cabeza es de la App.
- Solo cambian `curated/(candidatos|indicios)/<ine>/revisiones/<alias>.json` y `curated/campo/<ine>/<alias>.json`, sin borrados.
- El cuerpo solo lleva texto fijo, recuentos, ids y el commit, tras una barrera (ningún `@`, ninguna referencia, lista blanca de caracteres).
- Nadie salvo el fundador fusiona: siguen la protección de `main`, el CI y la guardia de `curated/` de `fusionar.yml`.

- **Enmienda de #832 (2026-12-17, ADR 0146).** La PR de decisiones ya no es el último paso manual: al terminar «Exportar decisiones», el workflow `republicar-decisiones` del privado abre otra PR (rama `republicacion-decisiones`, solo `site/datos/**`) con la misma App, el mismo reparto de poderes y la misma regla de que la fusiona el fundador.

### 7. Credenciales y coste
- En el privado: `BACKOFFICE_EXPORTAR_CLIENT_ID` y `_SECRET`, `DECISIONES_APP_ID` y `DECISIONES_APP_PRIVATE_KEY`.
- En el Worker: `SERVICIO_EXPORTAR`.
- En el público: ninguna.
- Coste: 0 €. Cuatro ejecuciones al día de minutos de Actions de un repo privado dentro de la cuota gratuita (unos pocos minutos por pasada), y peticiones al Worker dentro del plan gratuito.

## Consecuencias
- El fundador solo revisa y fusiona. Los comandos manuales quedan para emergencias.
- Una caducada no frena a las demás: se ve en la PR y en la cola (#712).
- Si el fundador edita la rama a mano, el workflow la deja y avisa. Para retomarlo, cierra la PR y borra la rama.
- Rotación: service token y clave de la App, anual o ante sospecha (runbook §11).
- CLAUDE.md: la línea del backoffice dice que las decisiones llegan a `curated/` también desde el workflow del privado, en una PR que fusiona el fundador.

## No verificado
- La forma exacta de `common_name` (Client ID con sufijo `.access`) se comprueba en la pasada real (CA9 de #707). El Worker no depende de ella: compara la cadena entera con el secreto.
