# ADR 0120 — Fotogramas de la Fototeca del CNIG como evidencia interna de los candidatos: recorte por el WMS de imágenes, encaje por puntos de control y sección del dossier

- Estado: aceptado
- Fecha: 2026-12-06
- Historia: #621 (hijas #626, #627, #628; fuente verificada en #588). En código y en `CLAUDE.md` se cita como «el ADR de #621».

## Contexto

Entre la ortofoto de 1975 (IDEM) y la de 1991 hay un hueco en la serie de imágenes; los vuelos
Interministerial (A-0004, 1977 en el ámbito) y Nacional (A-0005, 1984) lo cubren, pero solo como
fotogramas sueltos, sin ortorrectificar, en la Fototeca Digital del CNIG (proveedor nuevo). Los
ficheros de descarga son ECW (Interministerial) y COG GeoTIFF (Nacional); el proyecto no tiene
decodificador ECW. Ambos traen una georreferencia del CNIG que su metadato declara aproximada
(fotocentro interpolado). El visor oficial pinta cada fotograma con un WMS de imágenes
(`imagen<capa>` más el parámetro propio `IMAGEN`).

## Decisión

1. **Proveedor**: Fototeca Digital del CNIG. Licencia leída el 2026-12-06 (#626 CA1, REGISTRY.md):
   metadato ISO del Nacional «VueloNacional 1981-1986 CC-BY 4.0 ign.es», del Interministerial
   CC BY 4.0 con las condiciones del IGN (texto del PDF leído), y WMS «CC BY 4.0 scne.es»: pasa de
   `asumido` a `confirmado`. Atribución «Sistema Cartográfico Nacional (SCNE)».
2. **Obtención**: un `GetMap` del WMS `https://wms-fototeca.idee.es/fototeca` por candidato y vuelo,
   en EPSG:25830 a 0,5 m/px, con `LAYERS=imagen<capa>` e
   `IMAGEN=/var/www/apps/fototeca/data<ruta del ruta_ftp>` (ruta en lista blanca: host
   `ftpcdd.cnig.es`, prefijo del vuelo y nombre `<cod>.ecw` o `<cod>_cog.tif`), cacheado inmutable en
   `data/raw/fototeca_cnig/`. No se descarga el fotograma entero ni se lee ECW; ninguna dependencia
   nueva. El servicio acepta 3.072 × 3.072 px (medido en #626 CA2): la ventana va de 512 a 1.536 m.
3. **Selección**: solo candidatos aprobados vigentes; por vuelo, el fotograma cuya huella (recortada un
   12 % por lado) contiene la ventana del tramo (caja + 200 m, lado de 512 a 1.536 m en múltiplos de
   64) y cuyo centro está más cerca del de la ventana; empate por código. Sin fotograma: motivo
   cerrado (`sin_huella_que_contenga_el_tramo`, `tramo_demasiado_largo`, `fuera_del_fotograma`,
   `servicio_no_sirve_el_fotograma`), no fallo. Un píxel transparente del recorte es
   `fuera_del_fotograma`.
4. **Encaje** (hija #627, no implementado en #626): puntos de control humanos sobre PNOA (formato del
   ADR 0079) en `curated/fotogramas/`, una afín píxel → EPSG:25830 sin descarte automático, perfil
   `fotograma_aproximada@1` (≥ 8 retenidos, ≥ 3 cuadrantes, LOO ≤ 10 m, residuo ≤ 15 m,
   comprobación ≤ 10/15 m; valores iniciales no validados), huella `huella_encaje_fotograma@1` y
   aprobación humana con esa huella. La georreferencia del CNIG solo sirve para pedir la ventana.
5. **Uso**: imagen de evidencia (trazado y banda ± LOO) en `data/derived/fotogramas/` y sección
   «Fotogramas históricos (1977, 1984)» del dossier local (hija #628), con textos bajo marca del
   fundador. Nada va a `site/`, al kit ni al paquete del backoffice; el bloque del paquete sería otra
   historia. La licencia permite redistribuir, pero los fotogramas están sin ortorrectificar: la
   decisión del proyecto es uso interno.
6. **Todo local**: `fotogramas-candidatos` se niega con `CI` o `GITHUB_ACTIONS` definidas, y con una
   salida bajo `site/` o `curated/`. Topes: recorte 25.000.000 bytes, manifiesto 3.000.000,
   `encaje.json` 200.000, evidencia 2.000.000.

## Consecuencias

- La serie gana 1977 y 1984 para acotar cuándo cambió un camino, con un margen de error explícito.
- Depende de un parámetro no documentado (`IMAGEN`). Si el CNIG lo retira, el fotograma sale
  `servicio_no_sirve_el_fotograma`. Plan B, no implementado: leer las teselas JPEG del COG del
  Nacional con tifffile y Pillow (BigTIFF, `ModelTransformation`, EPSG:25830; sin dependencias
  nuevas); el Interministerial (ECW) quedaría sin imagen.
- Encajar cuesta trabajo humano (≈ 8 + 3 puntos por candidato y vuelo); solo se hace para los
  aprobados.
- Sin ortorrectificar: en zonas de relieve el encaje puede no ser aceptable; entonces no hay imagen.
- Coste recurrente: cero (peticiones puntuales a un servicio público, caché local).
- Un recorte de 3.072 px pesa 8–11 MB; con muchos candidatos aprobados la caché local crece (fuera de
  git).

## Enmienda (2026-12-06, historia #628)

La procedencia de los recortes (`FrameCrop.provenance`, y `redistribucion` en el manifiesto) es
`solo_uso_interno`, no `publicable`: los recortes están atados a candidatos que derivan de Catastro
y la decisión del proyecto es uso interno (punto 5). El manifiesto sube a `fotogramas_candidatos@2`
y el lector rechaza el `@1` (y cualquier valor distinto de `solo_uso_interno`) pidiendo regenerar
con `fotogramas-candidatos preparar`. La sección del dossier no pasa por la puerta de imágenes
publicables de `DossierImage`, que sigue rechazando esta procedencia.
