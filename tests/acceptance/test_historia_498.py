"""Historia #498: ADR y contrato del aviso de uso «aquí se pasaba» (receptor, campos cerrados y
consentimiento).

El receptor es JavaScript (`infra/avisos-worker/`). Cada criterio lanza sus casos de Node
(`H498 CA<n>: …`) con `node --test` desde pytest, sin red, y exige el número exacto de casos y que
el prefijo esté en los `.test.mjs` (lección de #208). Lo que se comprueba sin Node (el ADR 0098, el
README, `wrangler.toml`, `REGISTRY.md`) se comprueba aquí en Python.
"""

# ruff: noqa: E501
# Las docstrings copian el criterio literal y pasan de 100 columnas (lección de #284).

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path

import pytest

from parcel_intel.domain.public_card import banned_words_in
from tests.infra.nodo_worker import (
    WORKER,
    assert_worker_tests_pass,
    dump_constants,
    dump_usage_constants,
    source_mentions,
    written_usage_notices,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
ADR_DIR = ROOT / "docs" / "adr"
SUFIJO_ADR = (
    "-aviso-de-uso-contrato-aviso-uso-1-en-el-mismo-receptor-campos-cerrados-y-registro-privado.md"
)
README = WORKER / "README.md"
REGISTRY = ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md"
SRC = WORKER / "src"

TEXTO_AVISO = (
    "Que la gente pasara por aquí no hace público un camino: también se pasa, con permiso, por "
    "caminos privados. Lo que cuentas es una pista para buscar documentos, no una prueba. No se "
    "publica ningún aviso uno a uno ni quién lo envía."
)
TEXTO_CASILLA = "Puede citarse, sin mi nombre, en un expediente."

CLAVES_AVISO_JSON = [
    "contrato",
    "codigo",
    "recibido",
    "municipio",
    "capa",
    "trail_public_id",
    "decada_desde",
    "decada_hasta",
    "modo",
    "estado_actual",
    "mayor_14",
    "consentimiento_cita",
    "fotos",
    "tiene_contacto",
]


def _casos(criterio: int, exactos: int) -> None:
    prefijo = f"H498 CA{criterio}:"
    assert source_mentions(prefijo), f"ningún .test.mjs nombra {prefijo!r}"
    assert_worker_tests_pass(f"^{prefijo}", exactos)


def _adr() -> str:
    adrs = sorted(ADR_DIR.glob(f"*{SUFIJO_ADR}"))
    assert len(adrs) == 1, f"debe existir exactamente un ADR con el sufijo {SUFIJO_ADR}"
    return adrs[0].read_text(encoding="utf-8")


def _seccion(texto: str, titulo: str) -> str:
    partes = re.split(r"^## ", texto, flags=re.MULTILINE)
    for parte in partes:
        if parte.startswith(titulo):
            return parte
    raise AssertionError(f"falta la sección «{titulo}»")


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def test_ca1_adr_fija_contrato_valores_retencion_y_coste() -> None:
    """CA1. Dado el ADR nuevo (siguiente número libre en `docs/adr/`), cuando se lee, entonces fija: el contrato elegido (`aviso_uso@1` como tipo aparte o `aviso@2`, con el porqué), los valores cerrados de cada campo, la política de retención y borrado, el almacenamiento privado, cómo se distingue en moderación de un aviso con foto y qué se registra para el agregado de #500; y declara que no se añade proveedor ni coste recurrente (con estimación según el ADR 0064)."""
    adr = _adr()
    assert adr.startswith("# ADR 0098 — ")
    numero = int(sorted(ADR_DIR.glob(f"*{SUFIJO_ADR}"))[0].name[:4])
    assert len(list(ADR_DIR.glob(f"{numero:04d}-*.md"))) == 1
    decision = _plano(_seccion(adr, "Decisión"))
    # Contrato elegido y porqué.
    assert "Tipo aparte, `aviso_uso@1`, en el mismo receptor" in decision
    assert "No es `aviso@2` porque no sustituye a `aviso@1`" in decision
    # Valores cerrados de cada campo, con la fuente única.
    assert "`CONTRATO_USO`" in decision
    for valor in (
        '`["a_pie", "bici", "caballo", "ganado", "vehiculo"]`',
        '`["valla", "cancela", "cartel", "cultivo", "nada", "no_se"]`',
        '`"antes"` \\| `"ahora"`',
        '`"discrepancias"` \\| `"candidatos"`',
        "`1900 ≤ d ≤ década actual`",
    ):
        assert valor in decision, valor
    # Retención y borrado, almacenamiento privado, moderación y registro.
    assert "**Retención**" in decision and "Registro de decisión del aviso de uso" in decision
    assert "**Almacenamiento privado**" in decision
    assert "`pendientes/uso/<código>/`" in decision and "`contacto/uso/<código>.json`" in decision
    assert "**Moderación**" in decision and "`pendientes/uso/`" in decision
    assert "**Registro para el agregado (#500)**" in decision
    # Sin proveedor ni coste recurrente, con estimación.
    coste = _plano(_seccion(adr, "Coste"))
    assert "0 €, sin proveedor nuevo ni coste recurrente" in coste
    assert "ADR 0064" in coste
    assert "≈ 5,35 GB" in coste
    assert 30 * (2 * 1_000_000 + 4_096) * 89 == 5_350_936_320
    assert "≤ 6.510 de clase A" in coste and 7 * 30 * 31 == 6_510
    assert "≤ 4.650 de clase B" in coste and 5 * 30 * 31 == 4_650
    # El ADR no usa palabras vetadas (lección de #104).
    assert banned_words_in(adr) == ()


def test_ca2_contrato_solo_con_las_claves_cerradas() -> None:
    """CA2. Dado el contrato, cuando se define, entonces lleva solo: id público del tramo, `decada_desde`, `decada_hasta` (década, no año; `desde` ≤ `hasta`), `modo` (valores cerrados: a pie, bici, caballo, ganado, vehículo; el ADR decide si admite varios y cuántos), `estado_actual` (valla, cancela, cartel, cultivo, nada, no_se), hasta 2 fotos con su rol (`antes`/`ahora`), `consentimiento_cita` (booleano, por defecto falso, independiente de la casilla del aviso), correo opcional solo si el ADR 0077 lo admite para el aviso con foto, y el token de Turnstile. Ningún campo de texto libre ni coordenadas.
    - *Precisión del arquitecto*: «id público del tramo» son tres claves, `municipio`, `capa` y `trail_public_id`, porque el id público solo es único dentro de un municipio y una capa (el sufijo `-N` de colisión se numera por municipio en `published_candidate.py` y `published_discrepancy.py`, y el id de un indicio no lleva el municipio). Además van `contrato` (`"aviso_uso@1"`, para despachar) y `mayor_14` (`true`, LOPDGDD art. 7 y ADR 0058 «Base legal» §8: el aviso de uso también trata datos personales). Valores y formas exactos: §1 del Diseño."""
    _casos(2, 3)
    contrato = dump_usage_constants()["CONTRATO_USO"]
    assert contrato["version"] == "aviso_uso@1"
    assert set(contrato["obligatorias"]) == {
        "contrato",
        "municipio",
        "capa",
        "trail_public_id",
        "decada_desde",
        "decada_hasta",
        "modo",
        "estado_actual",
        "fotos",
        "mayor_14",
        "consentimiento_cita",
        "turnstile",
    }
    assert contrato["opcionales"] == ["correo"]
    # El correo opcional lo admite el ADR 0077 para `aviso@1`, con la misma validación.
    aviso_1 = dump_constants()["CONTRATO"]
    assert "correo" in aviso_1["opcionales"]
    for clave in ("correo_re", "correo_max", "municipio_re", "trail_public_id_re", "capas"):
        assert contrato[clave] == aviso_1[clave], clave
    assert contrato["modos"] == ["a_pie", "bici", "caballo", "ganado", "vehiculo"]
    assert contrato["modo_max"] == 5
    assert contrato["estados"] == ["valla", "cancela", "cartel", "cultivo", "nada", "no_se"]
    assert contrato["roles_foto"] == ["antes", "ahora"]
    assert contrato["partes"] == {"aviso": 1, "foto_min": 0, "foto_max": 2}


def test_ca3_envio_valido_aceptado_y_guardado_en_privado() -> None:
    """CA3. Dado un envío válido, cuando llega al receptor, entonces se acepta, se guarda en el almacenamiento privado (R2 UE) con los mismos tratamientos de foto del ADR 0077 y se responde sin eco de valores."""
    _casos(3, 3)
    config = tomllib.loads((WORKER / "wrangler.toml").read_text(encoding="utf-8"))
    for entorno in [config, *config.get("env", {}).values()]:
        assert all(b["jurisdiction"] == "eu" for b in entorno["r2_buckets"])


def test_ca4_rechazos_con_codigo_fijo_y_sin_eco() -> None:
    """CA4. Dado un envío con una clave fuera de la lista, un valor fuera de los cerrados, una década no válida o `desde` > `hasta`, un id de tramo con forma incorrecta, más de 2 fotos, una foto no JPEG o > 1 MB, o sin Turnstile, cuando llega al receptor, entonces se rechaza con un código fijo y sin repetir el valor recibido."""
    _casos(4, 7)
    # Sin códigos de error nuevos: `respuestas.js` es el de #368.
    assert "aviso_uso" not in (SRC / "respuestas.js").read_text(encoding="utf-8")


def test_ca5_limite_por_tramo_y_dia() -> None:
    """CA5. Dado un envío de aviso de uso para el mismo tramo y el mismo día desde el mismo origen (según el mecanismo de límites de #368), cuando supera el límite por tramo y día, entonces se rechaza; los límites de #368 siguen vigentes."""
    _casos(5, 4)
    assert dump_usage_constants()["LIMITE_USO_TRAMO_DIA"] == 1


def test_ca6_aviso_1_se_comporta_igual() -> None:
    """CA6. Dado un envío `aviso@1` actual, cuando llega al receptor, entonces se comporta exactamente igual que antes (los tests de #368 pasan sin cambios).
    - *Precisión del arquitecto*: la PR no modifica `infra/avisos-worker/test/receptor.test.mjs`, `test/cpu383.test.mjs`, `src/contrato.js`, `src/almacen.js`, `src/respuestas.js`, `src/multipart.js`, `src/jpeg.js`, `src/turnstile.js`, `src/plazos.js`, `wrangler.toml` ni `tests/acceptance/test_historia_{368,369,383,427}.py`. En `tests/infra/test_avisos_worker.py` solo cambia `CASOS_TOTALES` (cuenta todos los casos de Node) y se añaden comprobaciones. Además, un test nuevo graba las operaciones de R2 (método y clave, en orden) de un `aviso@1` válido con dos fotos y correo, y de uno con Turnstile rechazado, y las compara con una lista fija: son las mismas que antes del cambio."""
    _casos(6, 2)
    # Los casos de #368 y #383, con el mismo número que antes.
    assert_worker_tests_pass("^H368 CA", 114)
    assert_worker_tests_pass("^H383 CA4:", 4)
    assert_worker_tests_pass("^unidad:", 16)
    # El contrato `aviso@1` sigue igual y los casos de #498 no viven en los ficheros de #368.
    assert dump_constants()["CONTRATO"]["version"] == "aviso@1"
    for nombre in ("receptor.test.mjs", "cpu383.test.mjs"):
        texto = (WORKER / "test" / nombre).read_text(encoding="utf-8")
        assert "H498" not in texto and "aviso_uso" not in texto, nombre


def test_ca7_sin_candidate_id_record_id_ni_geometria() -> None:
    """CA7. Dado el id público de un tramo, cuando llega un aviso de uso, entonces el receptor no necesita ni guarda el candidate_id, ni el record_id, ni geometría; el ADR dice si valida la existencia del id contra una lista publicada o solo su forma."""
    _casos(7, 1)
    decision = _plano(_seccion(_adr(), "Decisión"))
    assert "**Tramo**: se valida solo la forma del id" in decision
    assert "no recibe ni guarda `candidate_id`, `record_id` ni geometría" in decision
    for nombre in ("contrato_uso.js", "almacen_uso.js"):
        codigo = (SRC / nombre).read_text(encoding="utf-8")
        assert "candidate_id" not in codigo and "record_id" not in codigo, nombre


def test_ca8_sin_campo_para_nombrar_y_texto_propuesto_pendiente() -> None:
    """CA8. Dado el contrato, cuando se revisa, entonces ningún campo ni mensaje permite nombrar un propietario, señalar una finca o un punto libre, y el texto fijo que acompañe al formulario («que pasara gente no hace público un camino») queda propuesto en el ADR para el visto bueno del fundador, con su marca de validación pendiente (el texto lo consume #499)."""
    _casos(8, 1)
    contrato = dump_usage_constants()["CONTRATO_USO"]
    claves = {*contrato["obligatorias"], *contrato["opcionales"]}
    # Todas las claves con valor de usuario son de lista cerrada, booleanas, enteras o con forma
    # fija; el token y el correo no se guardan en `aviso.json`.
    assert claves.isdisjoint({"punto", "nota", "texto", "nombre", "comentario", "coordenadas"})
    decision = _seccion(_adr(), "Decisión")
    assert f"- Aviso: «{TEXTO_AVISO}»" in decision
    assert f"- Casilla: «{TEXTO_CASILLA}»" in decision
    assert "- Validación del fundador: pendiente" in decision
    canonica = f"aviso|{TEXTO_AVISO}\nconsentimiento|{TEXTO_CASILLA}"
    huella = hashlib.sha256(canonica.encode("utf-8")).hexdigest()
    assert f"`{huella}`" in decision
    for texto in (TEXTO_AVISO, TEXTO_CASILLA):
        assert banned_words_in(texto) == ()
        assert "denuncia" not in texto.lower()
    assert "no hace público un camino" in TEXTO_AVISO


def test_ca9_registro_para_500_y_lo_que_nunca_se_guarda() -> None:
    """CA9. Dado el ADR, cuando se lee, entonces enumera qué se registra por aviso para #500 (tramo, décadas, modo, estado, rol de las fotos, consentimiento, fecha de recepción) y qué nunca (IP, correo en claro fuera de lo que diga el ADR 0058, identificadores del navegador)."""
    _casos(9, 1)
    decision = _plano(_seccion(_adr(), "Decisión"))
    registro = decision.split("**Registro para el agregado (#500)**", 1)[1].split("10. **", 1)[0]
    lleva, nunca = registro.split("Nunca:", 1)
    for dato in (
        "tramo (municipio, capa, id)",
        "décadas",
        "modo",
        "estado actual",
        "roles de las fotos",
        "consentimiento",
        "día de recepción",
    ):
        assert dato in lleva, dato
    for dato in (
        "IP ni su huella",
        "correo (solo en `contacto/uso/`)",
        "agente de usuario ni identificadores del navegador",
        "token",
        "coordenadas",
        "texto libre",
    ):
        assert dato in nunca, dato
    assert "nunca en `curated/`, git ni `site/`" in registro


def test_ca10_claves_bajo_prefijos_con_ciclo_de_vida() -> None:
    """CA10 (añadido por el arquitecto). Dado un aviso de uso aceptado, cuando se guarda, entonces todas sus claves caen bajo los prefijos con ciclo de vida que ya existen (`pendientes/uso/<código>/foto-<n>.jpg` y `aviso.json`, `contacto/uso/<código>.json`, `limite/<día>/uso/<huella>`), ninguna bajo `pendientes/<código>/` ni `contacto/<código>.json` (donde la moderación de #370/#428 espera solo `aviso@1`), y `PLAZOS_DIAS`, las órdenes de ciclo de vida del README y del runbook y `wrangler.toml` no cambian. Un test recorre las claves que escribe `guardarAvisoUso` y comprueba cada prefijo contra `PLAZOS_DIAS`."""
    _casos(10, 2)
    constantes = dump_constants()
    assert constantes["PLAZOS_DIAS"] == {"pendientes": 88, "contacto": 119, "limite": 1}
    ordenes = re.findall(
        r"r2 bucket lifecycle add (\S+) (\S+) (\S+)/ --expire-days (\d+) --jurisdiction eu",
        README.read_text(encoding="utf-8"),
    )
    assert {prefijo: int(dias) for _b, _n, prefijo, dias in ordenes} == constantes["PLAZOS_DIAS"]
    escritos = written_usage_notices()
    for nombre, variante in escritos["avisos"].items():
        for clave in variante["claves"]:
            assert any(clave.startswith(f"{p}/uso/") for p in constantes["PLAZOS_DIAS"]), (
                nombre,
                clave,
            )


def test_ca11_codigo_no_compartido_entre_tipos() -> None:
    """CA11 (añadido). Dado un código de aviso generado que ya existe como `pendientes/<código>/aviso.json` **o** como `pendientes/uso/<código>/aviso.json`, cuando se guarda un aviso de uso, entonces se descarta y se genera otro (máximo 3 intentos, como #368; si no, `503 no_disponible`), para que el código —credencial de borrado— y `contacto/` no se compartan nunca entre un aviso con foto y uno de uso."""
    _casos(11, 2)


def test_ca12_fallo_de_r2_deshace_y_turnstile_sin_operaciones() -> None:
    """CA12 (añadido). Dado un fallo de R2 a mitad de guardar un aviso de uso (en una foto, en el contacto, en `aviso.json` o en cualquiera de los tres contadores), cuando ocurre, entonces se borra lo ya escrito de ese código y se responde `503 no_disponible`; y dado un aviso de uso con Turnstile rechazado, entonces no hay ninguna operación de R2 (doble que las graba)."""
    _casos(12, 2)


def test_ca13_orden_de_roles_listas_canonicas_y_decadas_limite() -> None:
    """CA13 (añadido, caso no trivial de las lecciones). Dado un envío con dos fotos de roles `["ahora", "antes"]`, `modo` `["vehiculo", "a_pie"]` y `estado_actual` `["cartel", "valla"]`, cuando se guarda, entonces `aviso.json` lleva `fotos[0].rol = "ahora"` (el rol sigue el orden de las partes) y `modo`/`estado_actual` en el orden canónico de la lista cerrada (`["a_pie", "vehiculo"]`, `["valla", "cartel"]`); y se aceptan `decada_desde = decada_hasta`, la década 1900 y la década actual, y se rechazan 1890, la década siguiente a la actual, `1975`, `"1970"`, `nada` o `no_se` junto a otro estado y un valor repetido."""
    _casos(13, 3)
    aviso = json.loads(
        written_usage_notices()["avisos"]["dos_fotos_con_contacto_y_listas"]["aviso"]
    )
    assert [f["rol"] for f in aviso["fotos"]] == ["ahora", "antes"]
    assert aviso["modo"] == ["a_pie", "vehiculo"]
    assert aviso["estado_actual"] == ["valla", "cartel"]
    assert (aviso["decada_desde"], aviso["decada_hasta"]) == (1900, 2020)


def test_ca14_ayudantes_para_comparar_con_500() -> None:
    """CA14 (añadido). Dado `tests/infra/nodo_worker.py`, entonces gana `dump_usage_constants()` (`CONTRATO_USO` y `LIMITE_USO_TRAMO_DIA`) y `written_usage_notices()` (lo que `guardarAvisoUso` escribe de verdad: `aviso.json` y `contacto/uso/<código>.json` de varias variantes, y las claves), para que #500 compare su dominio Python con los bytes del Worker (lección de #427); un test los ejecuta. Ningún ayudante empieza por `test_` (lección de #368)."""
    import tests.infra.nodo_worker as nodo

    assert not [n for n in vars(nodo) if n.startswith("test_")]
    constantes = dump_usage_constants()
    assert set(constantes) == {"CONTRATO_USO", "LIMITE_USO_TRAMO_DIA"}
    escritos = written_usage_notices()
    codigo = escritos["claves"]["codigo"]
    assert escritos["claves"] == {
        "aviso": f"pendientes/uso/{codigo}/aviso.json",
        "foto1": f"pendientes/uso/{codigo}/foto-1.jpg",
        "foto2": f"pendientes/uso/{codigo}/foto-2.jpg",
        "contacto": f"contacto/uso/{codigo}.json",
        "codigo": codigo,
    }
    assert len(escritos["avisos"]) >= 4
    for nombre, variante in escritos["avisos"].items():
        aviso = json.loads(variante["aviso"])
        assert list(aviso) == CLAVES_AVISO_JSON, nombre
        assert aviso["contrato"] == "aviso_uso@1"
        assert aviso["codigo"] == codigo
        assert aviso["tiene_contacto"] is (variante["contacto"] is not None)
        if variante["contacto"] is not None:
            contacto = json.loads(variante["contacto"])
            assert list(contacto) == ["codigo", "correo", "recibido"]
            assert "correo" not in variante["aviso"]
        assert variante["claves"][-1] == escritos["claves"]["aviso"], nombre
    con_fotos = json.loads(escritos["avisos"]["una_foto_con_consentimiento"]["aviso"])
    assert con_fotos["consentimiento_cita"] is True
    assert list(con_fotos["fotos"][0]) == ["nombre", "rol", "sha256", "bytes", "ancho", "alto"]


def test_documentacion_del_worker_y_del_registro() -> None:
    """Notas de desarrollo: README del Worker con los módulos nuevos, `REGISTRY.md` con los datos que
    trata el aviso de uso y `CLAUDE.md` con el ADR nuevo."""
    readme = README.read_text(encoding="utf-8")
    assert "| `src/contrato_uso.js` |" in readme
    assert "| `src/almacen_uso.js` |" in readme
    registro = REGISTRY.read_text(encoding="utf-8")
    assert "aviso_uso@1" in registro
    claude = (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    assert "aviso_uso@1" in claude and "ADR 0098" in claude
