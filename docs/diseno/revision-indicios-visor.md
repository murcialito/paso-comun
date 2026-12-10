# Indicios revisados y «sin confirmar» en el visor (historia #736)

Hija de #515 (§7). Contrato de datos: #735 (`revision` y `campo` en cada tramo). El visor solo pinta lo publicado.

## 1. Qué se resuelve

Hoy un tramo revisado a mano se ve igual que uno sin revisar, y un «sin confirmar» (rechazado en la revisión) no tiene
forma de distinguirse. La decisión del fundador (#503, 2026-12-02): el rechazado **no se oculta**; se ve distinto y con
una marca neutra, sin motivo.

## 2. Principios

- **Se ve, no se oculta.** Un «sin confirmar» nunca se filtra y nunca parece un «no se detectó».
- **Sin depender del color.** Cada estado se distingue por patrón de trazo, por texto en la ficha y por la leyenda.
- **Texto, no icono.** Las marcas son texto aprobado; el icono es decorativo (`aria-hidden`).
- **El visor no calcula.** Copia lo publicado y lo valida contra la copia aprobada de `config.js`; si no coincide, el
  tramo se ve como antes (sin marca) y se registra con `console.error` sin el texto.

## 3. Mapa: tres estados de trazo

| Estado | Trazo | Notas |
|---|---|---|
| Sin revisar | Punteado azul (baja/media/alta) | Como hoy |
| Revisado | El de su confianza | No cambia en el mapa; la marca está en la ficha |
| Sin confirmar (`indicioSinConfirmar`) | Gris `#8a9096` (claro) / `#b9c0c6` (oscuro), raya `9 6`, cabo recto, grosor 5, opacidad 0,8, halo oscuro | Distinto del punteado azul y del `atenuado` de #478 (el mismo punteado azul, más fino) |

Solapes: en los datos reales varios tramos de una misma vía se solapan; un «sin confirmar» queda **debajo** del tramo
vivo que lo cubre (orden del fichero). Es lo deseado: un descartado no tapa a uno vigente. Se deja constancia en la PR.

## 4. Ficha (panel en escritorio, hoja inferior en móvil)

Orden: texto del indicio, confianza, **marcas**, aviso del indicio. Las marcas son una lista `<ul>` de «pastillas» con
texto visible:

- «Revisado a mano.»: borde continuo verde y fondo suave, punto lleno.
- «Revisado a mano: sin confirmar.»: borde **discontinuo** gris (repite el patrón del trazo), anillo discontinuo.
- «Comprobado sobre el terreno, <mes> de <año>»: pastilla aparte (rombo), solo si el tramo trae `campo`.

Contraste: texto `--color-fg`; bordes `--color-accent` / `--color-muted` / `--color-line-strong` (≥ 3:1 como el resto de
controles). Tamaño `--text-sm`, igual que la confianza. Las pastillas rompen línea en móvil (390 px) sin desbordar.

Imágenes: un tramo revisado pinta su bloque con el aviso `INDICIO_IMAGES_WARNING_REVIEWED` (copia en
`config.textos.revisionIndicios.avisoImagenes`), además del aviso de siempre.

## 5. Leyenda

Bajo «Confianza: baja media alta» de la capa de indicios, una segunda línea con la muestra gris discontinua y el texto
«Revisado a mano: sin confirmar» (propuesta, la decide el fundador en la PR). La capa sigue naciendo apagada.

## 6. Estados

Sin cambios: cargando, vacío, error y sin cobertura son los de siempre. Un tramo con `revision`/`campo` de forma
desconocida se ve como un tramo sin marca.

## 7. Capturas

En `capturas/revision-*.jpg`: mapa en oscuro (gris discontinuo frente a punteado azul), ficha de revisado con marca de
campo (escritorio oscuro y móvil claro), ficha de «sin confirmar» (escritorio claro y móvil oscuro) y leyenda. Se
hicieron con datos reales de Colmenar marcados en una copia local del sitio (`site/datos` no se toca); los textos de las
marcas son los aprobados en #735.

## 8. Pendiente del fundador

1. Dar `REVISION_INDICIOS_VALIDACION` (leyenda y valores del estilo `indicioSinConfirmar`). Mientras sea `null`, el test
   «H736 CA7» falla a propósito y la PR no se fusiona.
2. Decidir `FIELD_MARK_ON_UNCONFIRMED` (recomendación: no; el visor muestra lo que el dato trae).
3. Aprobar el texto de leyenda propuesto.
