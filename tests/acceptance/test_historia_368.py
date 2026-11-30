"""Historia #368: receptor de avisos (Worker de Cloudflare + R2 UE + Turnstile) y ADR de proveedor.

El receptor es JavaScript (`infra/avisos-worker/`). Cada criterio lanza sus casos de Node
(`H368 CA<n>: …`) con `node --test` desde pytest, sin red, y exige el número exacto de casos y
que el prefijo esté en los `.test.mjs` (lección de #208). Lo que se puede comprobar sin Node (la
configuración de `wrangler.toml`, el ADR, el runbook, el README) se comprueba aquí en Python.
"""

from __future__ import annotations

import calendar
import re
import tomllib
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.domain.public_card import BANNED_WORDS, banned_words_in
from tests.infra.nodo_worker import (
    WORKER,
    assert_worker_tests_pass,
    dump_constants,
    source_mentions,
    worker_test_files,
)

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
ADR_DIR = ROOT / "docs" / "adr"
SUFIJO_ADR = (
    "-proveedor-cloudflare-receptor-de-avisos-worker-r2-ue-turnstile-y-contrato-del-envio.md"
)
RUNBOOK = ROOT / "docs" / "runbook-avisos.md"
README = WORKER / "README.md"
WRANGLER = WORKER / "wrangler.toml"
URL_RE = re.compile(r"https://\S+")
FECHA_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _casos(criterio: int, exactos: int) -> None:
    prefijo = f"H368 CA{criterio}:"
    assert source_mentions(prefijo), f"ningún .test.mjs nombra {prefijo!r}"
    assert_worker_tests_pass(f"^{prefijo}", exactos)


def _adr() -> str:
    adrs = sorted(ADR_DIR.glob(f"*{SUFIJO_ADR}"))
    assert len(adrs) == 1, f"debe existir exactamente un ADR con el sufijo {SUFIJO_ADR}"
    return adrs[0].read_text(encoding="utf-8")


def _seccion(texto: str, titulo: str) -> str:
    """Texto de la sección `## titulo` hasta la siguiente `## `."""
    partes = re.split(r"^## ", texto, flags=re.MULTILINE)
    for parte in partes:
        if parte.startswith(titulo):
            return parte
    raise AssertionError(f"falta la sección «{titulo}»")


def _plano(texto: str) -> str:
    return " ".join(texto.split())


def _tabla(seccion: str) -> tuple[list[str], list[list[str]]]:
    filas = [
        [c.strip() for c in linea.strip().strip("|").split("|")]
        for linea in seccion.splitlines()
        if linea.startswith("| ") and "---" not in linea
    ]
    assert filas, "la sección no tiene tabla"
    return filas[0], filas[1:]


def _entornos() -> list[dict[str, Any]]:
    config = tomllib.loads(WRANGLER.read_text(encoding="utf-8"))
    return [config, *config.get("env", {}).values()]


def test_ca1_envio_valido_201_con_codigo_y_turnstile_403() -> None:
    """CA1. Dado un envío válido (`multipart/form-data` con una parte `aviso` —JSON con `contrato`,
    `municipio`, `capa`, `trail_public_id`, `sentido`, `mes_visita`, `mayor_14`, `turnstile` y,
    opcionales, `correo` y `punto`— y 1–2 partes `foto` con JPEG ya reducidos), cuando llega al
    Worker, entonces el Worker **genera** el código de aviso, guarda el aviso en el bucket privado
    de pendientes bajo ese código y responde `201` con el código; sin token de Turnstile válido (o
    con `hostname` o `action` distintos de los configurados) se rechaza con `403` sin escribir nada
    en R2."""
    _casos(1, 9)
    constantes = dump_constants()
    contrato = constantes["CONTRATO"]
    assert contrato["obligatorias"] == [
        "contrato",
        "municipio",
        "capa",
        "trail_public_id",
        "sentido",
        "mes_visita",
        "mayor_14",
        "turnstile",
    ]
    assert contrato["opcionales"] == ["correo", "punto"]
    assert contrato["partes"] == {"aviso": 1, "foto_min": 1, "foto_max": 2}
    assert contrato["codigo_re"] == (
        "^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$"
    )
    assert contrato["codigo_alfabeto"] == "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    # El código no lo elige el cliente: `notice_code` no es una clave del contrato.
    assert "notice_code" not in contrato["obligatorias"] + contrato["opcionales"]


def test_ca2_fotos_con_metadatos_o_fuera_de_tope_se_rechazan() -> None:
    """CA2. Dada una foto con cualquier metadato (EXIF, XMP, IPTC, perfil ICC, comentario,
    miniatura JFIF/JFXX, segmento escondido entre barridos o datos tras el EOI) o que no es JPEG, o
    de más de 1.000.000 bytes, o con el lado largo de más de 1600 px, cuando llega, entonces el
    Worker rechaza el envío entero sin guardar nada (R1); la comprobación recorre los segmentos del
    JPEG con una lista blanca de marcadores, no depende de la extensión, del nombre ni del
    `Content-Type` de la parte."""
    _casos(2, 28)
    contrato = dump_constants()["CONTRATO"]
    assert contrato["tope_foto_bytes"] == 1_000_000
    assert contrato["lado_max_px"] == 1600
    jpeg = (WORKER / "src" / "jpeg.js").read_text(encoding="utf-8")
    # Lista blanca: los marcadores admitidos están nombrados y el resto cae en `return NO`.
    for marcador in ("0xc0, 0xc1, 0xc2", "0xdb", "0xc4", "0xdd", "0xda", "0xe0", "0xd8", "0xd9"):
        assert marcador in jpeg, marcador
    assert "Content-Type" not in re.sub(r"^\s*//.*$", "", jpeg, flags=re.MULTILINE)


def test_ca3_campos_fuera_de_contrato_y_partes_de_mas_se_rechazan() -> None:
    """CA3. Dado un envío con un campo fuera del contrato (nombre, teléfono, texto libre, GPS,
    referencia catastral, titular, `notice_code` o cualquier clave no listada, en cualquier nivel),
    una parte de más, o un valor con forma inválida, cuando llega, entonces se
    rechaza entero; el contacto, si viene, es solo un correo con formato válido (R5, R10). El nombre
    de fichero de las partes `foto` no se guarda ni se devuelve."""
    _casos(3, 47)


def test_ca4_limites_diarios_429_sin_revelar_ip() -> None:
    """CA4. Dada una IP que supera el límite diario por IP (`LIMITE_DIARIO_IP`), o un día que
    supera el límite global (`LIMITE_DIARIO_TOTAL`), cuando envía otro aviso, entonces se rechaza
    con `429` y un error que no revela la IP ni cuál de los dos límites saltó; la IP no se guarda en
    claro: solo un HMAC-SHA256 con secreto y fecha, en un objeto que caduca en 1 día."""
    _casos(4, 6)
    for entorno in _entornos():
        assert re.fullmatch(r"[1-9][0-9]*", entorno["vars"]["LIMITE_DIARIO_IP"])
        assert re.fullmatch(r"[1-9][0-9]*", entorno["vars"]["LIMITE_DIARIO_TOTAL"])
        assert "LIMITE_SECRETO" not in entorno["vars"]
    assert dump_constants()["PLAZOS_DIAS"]["limite"] == 1


def _minimo_dias_tres_meses() -> int:
    minimo = 10**6
    dia = date(2000, 1, 1)
    while dia.year < 2101:
        mes = dia.month + 3
        anio = dia.year + (mes - 1) // 12
        mes = (mes - 1) % 12 + 1
        fin = date(anio, mes, min(dia.day, calendar.monthrange(anio, mes)[1]))
        minimo = min(minimo, (fin - dia).days)
        dia += timedelta(days=1)
    return minimo


def test_ca5_bucket_ue_y_ciclo_de_vida_88_119_1() -> None:
    """CA5. Dado el bucket de pendientes, cuando se configura, entonces tiene jurisdicción UE y
    reglas de ciclo de vida que borran `pendientes/` a los 88 días (≤ 3 meses aun con el retraso de
    hasta 24 h de R2), `contacto/` a los 119 días (≤ 120 desde la recepción) y `limite/` a 1 día;
    el contacto se guarda aparte del aviso (R7). Un test fija que 88 + 1 ≤ el mínimo de días de 3
    meses de calendario y que 119 + 1 ≤ 120."""
    _casos(5, 4)
    constantes = dump_constants()
    plazos = constantes["PLAZOS_DIAS"]
    retraso = constantes["RETRASO_BORRADO_DIAS"]
    assert plazos == {"pendientes": 88, "contacto": 119, "limite": 1}
    assert retraso == 1
    minimo = _minimo_dias_tres_meses()
    assert minimo == 89
    assert plazos["pendientes"] + retraso <= minimo
    assert plazos["contacto"] + retraso <= 120
    for entorno in _entornos():
        for bucket in entorno["r2_buckets"]:
            assert bucket["jurisdiction"] == "eu", bucket
    # Las órdenes del README y del runbook usan los mismos días, para los dos buckets.
    for documento in (README, RUNBOOK):
        texto = documento.read_text(encoding="utf-8")
        ordenes = re.findall(
            r"r2 bucket lifecycle add (\S+) (\S+) (\S+)/ --expire-days (\d+) --jurisdiction eu",
            texto,
        )
        assert ordenes, documento.name
        por_bucket: dict[str, dict[str, int]] = {}
        for bucket, _nombre, prefijo, dias in ordenes:
            por_bucket.setdefault(bucket, {})[prefijo] = int(dias)
        for bucket, vistas in por_bucket.items():
            assert vistas == plazos, (documento.name, bucket)
        assert "paso-comun-avisos-pendientes" in por_bucket, documento.name


def test_ca6_errores_genericos_deshace_y_sin_registros() -> None:
    """CA6. Dado un fallo del receptor, de Turnstile o del bucket, cuando responde, entonces
    devuelve un error genérico de una lista cerrada que no incluye contenido del envío; si falla a
    mitad, borra lo ya escrito de ese código; los registros del Worker están desactivados en la
    configuración y el código no escribe en la consola (ni fotos, ni correos, ni IPs)."""
    _casos(6, 4)
    for entorno in _entornos():
        observabilidad = entorno["observability"]
        assert observabilidad["enabled"] is False
        assert observabilidad["logs"]["enabled"] is False
        assert observabilidad["logs"]["invocation_logs"] is False
        assert "logpush" not in entorno and "tail_consumers" not in entorno
    for fichero in sorted((WORKER / "src").glob("*.js")):
        assert "console." not in fichero.read_text(encoding="utf-8"), fichero.name


def test_ca7_adr_con_capas_gratuitas_releidas_y_medida_de_cpu() -> None:
    """CA7. Dadas las cifras de capa gratuita de Cloudflare (Workers, R2, Turnstile, registros de
    Workers), cuando se escribe el ADR de proveedor, entonces cada cifra se relee en su página
    primaria con fecha, se mide si 10 ms de CPU bastan para CA2 (en local con el peor caso y, en la
    prueba manual, en el panel de Cloudflare), y consta que ningún plan de pago se activa sin
    decisión del fundador, que el almacenamiento de pendientes queda acotado por diseño por debajo
    del 80 % de la capa gratuita y que se avisa al 80 % del límite."""
    _casos(7, 1)
    adr = _adr()
    cabecera, filas = _tabla(_seccion(adr, "Capas gratuitas releídas"))
    assert cabecera == ["Producto", "Límite", "Precio al salir", "Fuente primaria", "Leída"]
    productos = {fila[0] for fila in filas}
    for producto in (
        "Workers",
        "Workers Logs",
        "R2",
        "Ciclo de vida de R2",
        "Jurisdicción de R2",
        "Turnstile",
    ):
        assert producto in productos, producto
    for fila in filas:
        assert len(fila) == len(cabecera), fila
        assert URL_RE.search(fila[3]), fila[0]
        assert FECHA_RE.fullmatch(fila[4]), fila[0]
    cpu = _plano(_seccion(adr, "Medida de CPU"))
    assert "medir-cpu.mjs" in cpu
    assert re.search(r"node v\d+\.\d+\.\d+", cpu)
    assert FECHA_RE.search(cpu)
    assert re.search(r"mediana \d+,\d+ ms", cpu) and re.search(r"p99 \d+,\d+ ms", cpu)
    assert "panel" in cpu
    decision = _plano(_seccion(adr, "Decisión"))
    assert "Ningún plan de pago se activa sin decisión del fundador" in decision
    assert "80 %" in decision
    assert "avisa al 80 %" in decision


def test_ca8_tests_sin_red_con_node_y_prueba_manual_en_runbook() -> None:
    """CA8. Los tests del Worker (contrato, metadatos, límites, rechazos, plazos, configuración)
    corren sin red con `node --test`, lanzados desde pytest, con JPEG sintéticos construidos en el
    test y dobles de R2 y de Turnstile; ningún test usa el `fetch` global. [integración] Un envío
    real contra un bucket de pruebas se pasa a mano y consta en `docs/runbook-avisos.md`."""
    _casos(8, 1)
    nombres = {f.name for f in worker_test_files()}
    assert "receptor.test.mjs" in nombres
    dobles = (WORKER / "test" / "dobles.mjs").read_text(encoding="utf-8")
    assert "crearBucketMemoria" in dobles and "crearTurnstileFalso" in dobles
    assert (WORKER / "test" / "jpeg-sintetico.mjs").exists()
    # Ningún binario versionado en el Worker (los JPEG se construyen en el test).
    binarios = [
        p for p in WORKER.rglob("*") if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bin"}
    ]
    assert binarios == []
    patron = re.compile(r"(?<![.\w])fetch\s*\(")
    for fichero in worker_test_files():
        sin_comentarios = re.sub(r"^\s*//.*$", "", fichero.read_text(encoding="utf-8"), flags=re.M)
        assert not patron.search(sin_comentarios), fichero.name
    runbook = _plano(RUNBOOK.read_text(encoding="utf-8"))
    for paso in (
        "env pruebas",
        "un envío válido",
        "uno con EXIF",
        "uno sin token",
        "lifecycle list",
        "CPU",
        "wrangler tail",
    ):
        assert paso in runbook, paso


def _registro_de_pruebas() -> list[list[str]]:
    texto = RUNBOOK.read_text(encoding="utf-8")
    _, filas = _tabla(_seccion(texto, "Registro de pruebas manuales"))
    return filas


@pytest.mark.integration
@pytest.mark.fuera_de_ci
def test_ca8_integracion_envio_real_anotado_en_el_runbook() -> None:
    """CA8 [integración]. Un envío real contra un bucket de pruebas se pasa a mano y consta en
    `docs/runbook-avisos.md`: la tabla «Registro de pruebas manuales» tiene una fila con fecha y
    los resultados del envío válido, el de EXIF y el de sin token, las reglas de ciclo de vida y la
    CPU del panel."""
    filas = [fila for fila in _registro_de_pruebas() if FECHA_RE.fullmatch(fila[0])]
    assert filas, "falta anotar la prueba manual en el runbook"
    for fila in filas:
        assert all(celda and celda != "pendiente" for celda in fila), fila


def test_ca9_ninguna_operacion_de_r2_antes_de_turnstile_ni_al_rechazar() -> None:
    """CA9. Dado un envío rechazado por cualquier motivo de CA1–CA4, cuando se resuelve, entonces
    no se ha hecho ninguna escritura en R2, y antes de validar Turnstile no se ha hecho ninguna
    operación de R2 (ni lectura)."""
    _casos(9, 12)


def test_ca10_almacenamiento_acotado_por_diseno() -> None:
    """CA10. Dada la configuración del Worker, cuando se revisa, entonces
    `LIMITE_DIARIO_TOTAL × (2 × 1.000.000 + 4.096) × 89` bytes es ≤ 0,8 × 10⁹ × 10 menos la reserva
    para fotos publicadas fijada en el ADR, y un test lo calcula desde las constantes (si alguien
    sube el límite o el tope de foto sin rehacer la cuenta, el test falla)."""
    _casos(10, 2)
    constantes = dump_constants()
    contrato = constantes["CONTRATO"]
    total = max(int(entorno["vars"]["LIMITE_DIARIO_TOTAL"]) for entorno in _entornos())
    por_aviso = (
        contrato["partes"]["foto_max"] * contrato["tope_foto_bytes"] + contrato["tope_aviso_bytes"]
    )
    dias = constantes["PLAZOS_DIAS"]["pendientes"] + constantes["RETRASO_BORRADO_DIAS"]
    assert por_aviso == 2 * 1_000_000 + 4_096
    assert dias == 89
    reserva = constantes["RESERVA_PUBLICADAS_BYTES"]
    assert constantes["CAPA_GRATUITA_BYTES"] == 10 * 10**9
    assert constantes["UMBRAL_AVISO"] == 0.8
    assert total * por_aviso * dias <= 0.8 * 10**9 * 10 - reserva
    # La reserva del código es la que fija el ADR.
    assert reserva == 2.5e9
    assert "2,5 GB reservados para las fotos publicadas" in _plano(_seccion(_adr(), "Decisión"))
    # El tope del envío deja sitio a dos fotos y la parte `aviso`, con las cabeceras multipart.
    assert constantes["TOPE_ENVIO"] >= por_aviso


def test_lenguaje_del_adr_sin_palabras_vetadas() -> None:
    """El ADR no usa palabras de `BANNED_WORDS` (lección de #104: búsqueda por subcadena)."""
    assert BANNED_WORDS
    assert banned_words_in(_adr()) == ()
    assert banned_words_in(RUNBOOK.read_text(encoding="utf-8")) == ()
