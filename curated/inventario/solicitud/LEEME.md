# Revisión jurídica del modelo de solicitud del inventario (historia #249)

La página `site/modelo-solicitud-inventario.html` solo se genera si existe aquí
`revision_juridica.json` con este formato cerrado (lo edita una persona por PR; no se guarda el
nombre de quien revisa):

    {"revisado": true, "fecha": "AAAA-MM-DD", "huella_texto": "<sha256 del texto revisado>"}

La huella vigente sale de `parcel_intel.domain.inventory_request_template.text_hash()`. Si el
texto cambia después de la revisión, `publicar-solicitud-inventario` falla («texto modificado
tras la revisión») hasta que se revise de nuevo. Sin fichero o con `revisado: false`, no hay
página ni enlace.
