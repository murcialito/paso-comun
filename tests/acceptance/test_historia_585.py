"""Historia #585: verificar el inventario de vías pecuarias de la Comunidad de Madrid.

Verificación documental: sin red, sin código de producción. Comprueba la entrada de
`REGISTRY.md`, la nota del 404 sustituida, la tabla de los 7 municipios y que no hay copias
del inventario bajo `curated/`.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.acceptance

RAIZ = Path(__file__).resolve().parents[2]
REGISTRO = RAIZ / "src" / "parcel_intel" / "sources" / "REGISTRY.md"

TITULO = "## Inventario de vías pecuarias de la Comunidad de Madrid (historia #585)"
NOTA_404_ANTIGUA = "daba la búsqueda web devuelve 404"

URL_PDF_2023 = "https://www.comunidad.madrid/docs/assets/2023/01/31/inventario_vp_enero_2023.pdf"
URL_PDF_2023_404 = (
    "https://www.comunidad.madrid/sites/default/files/doc/medio-ambiente/inventario_vp_enero_2023.pdf"
)
SHA_PDF_2023 = "41ed4d4e691fb98d13273b475880b722da07d171426d91c9d88ef141727b59b4"
URL_HOJA_2026 = (
    "https://www.comunidad.madrid/transparencia/sites/default/files/open-data/downloads/"
    "inventario_vp_mayo_2026.xlsx"
)
SHA_HOJA_2026 = "94744dab14446f069dc8e246d6876acc62c84b14f4d0236d1ab55d5252ad7c94"
LICENCIA_LITERAL = (
    "La Comunidad de Madrid permite la reutilización de todos los contenidos "
    "y datos difundidos por medio de este sitio"
)
AVISO_INFORMATIVO = "AVISO: DATOS CON CARACTER EXCLUSIVAMENTE INFORMATIVO"

MUNICIPIOS = {
    "28043": "Colmenar de Oreja",
    "28013": "Aranjuez",
    "28052": "Chinchón",
    "28170": "Villaconejos",
    "28180": "Villarejo de Salvanés",
    "28019": "Belmonte de Tajo",
    "28157": "Valdelaguna",
}


def _texto_registro() -> str:
    return REGISTRO.read_text(encoding="utf-8")


def _seccion() -> str:
    """Texto de la entrada del inventario, hasta el siguiente encabezado de nivel 2."""
    texto = _texto_registro()
    assert TITULO in texto, "falta la entrada del inventario de vías pecuarias (#585)"
    tras = texto.split(TITULO, 1)[1]
    siguiente = re.search(r"\n## ", tras)
    return tras[: siguiente.start()] if siguiente else tras


def _filas_tabla(seccion: str) -> dict[str, list[str]]:
    """Filas de la tabla de los 7 municipios indexadas por INE, con sus celdas."""
    filas: dict[str, list[str]] = {}
    for linea in seccion.splitlines():
        if not linea.startswith("| "):
            continue
        celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
        if celdas and celdas[0] in MUNICIPIOS:
            filas[celdas[0]] = celdas
    return filas


def test_ca1_fuentes_con_url_fecha_tamano_sha256_licencia_y_decision() -> None:
    """CA1. Dado REGISTRY.md, cuando se lee la entrada del inventario de vías pecuarias,
    entonces la nota del 404 está sustituida y constan, para cada fuente, URL, fecha de
    descarga (2026-12-05), tamaño, sha256, estado y decisión propuesta: PDF de enero de
    2023 (URL, 2.085.964 bytes, sha256, 244 páginas, la URL de sites/default/files da 404
    también en local, licencia «no declara» con el aviso literal, decisión: solo uso
    interno y cita); hoja de mayo de 2026 (URL, 206.852 bytes, sha256, hoja TABLACOMPLETA,
    licencia literal del aviso legal, decisión: fuente vigente para clasificación,
    publicación, deslinde y amojonamiento; sin longitud ni anchura); la hoja de feb. 2025
    queda sustituida por la de mayo de 2026."""
    assert NOTA_404_ANTIGUA not in _texto_registro(), "la nota antigua del 404 sigue"
    seccion = _seccion()
    assert "2026-12-05" in seccion, "falta la fecha de descarga"
    # PDF de enero de 2023
    assert URL_PDF_2023 in seccion
    assert "2.085.964 bytes" in seccion
    assert SHA_PDF_2023 in seccion
    assert "244 páginas" in seccion
    assert URL_PDF_2023_404 in seccion, "debe constar que la URL de sites/default/files da 404"
    assert "404" in seccion
    assert "no declara" in seccion
    assert AVISO_INFORMATIVO in seccion
    assert "solo uso interno" in seccion.lower()
    # Hoja de mayo de 2026
    assert URL_HOJA_2026 in seccion
    assert "206.852 bytes" in seccion
    assert SHA_HOJA_2026 in seccion
    assert "TABLACOMPLETA" in seccion
    assert "20 de mayo de 2026" in seccion
    assert "https://www.comunidad.madrid/transparencia/aviso-legal" in seccion
    assert LICENCIA_LITERAL in seccion, "falta la licencia literal del aviso legal"
    assert "no trae longitud ni anchura" in seccion.lower()
    assert "feb. 2025" in seccion, "debe anotar que la hoja de feb. 2025 queda sustituida"
    assert "sustitu" in seccion.lower()


def test_ca2_tabla_de_los_siete_municipios_y_conclusiones() -> None:
    """CA2. Dado REGISTRY.md, cuando se lee la entrada, entonces hay una tabla de los 7
    municipios (INE, municipio, nº de vías, clasificación, publicación, deslinde) con las dos
    conclusiones: Colmenar de Oreja y Aranjuez tienen fecha de clasificación (1943 y 1935)
    pero sin publicación ni boletín en ninguna de las dos fuentes; Belmonte de Tajo y
    Valdelaguna tienen 0 vías. Consta que los códigos de vía coinciden entre hoja, PDF e IDEM
    sin sobrantes ni faltas. Las anchuras del PDF para Colmenar de Oreja (veredas 20,89 m;
    cañadas 75,22 m; coladas, descansaderos y abrevaderos sin cifra) y las de Aranjuez,
    Chinchón y Villarejo constan como dato del PDF, con la nota de 90/45/25 varas. Consta el
    contraste con `curated/vias_pecuarias/28180`."""
    seccion = _seccion()
    filas = _filas_tabla(seccion)
    assert set(filas) == set(MUNICIPIOS), "la tabla debe tener los 7 municipios del piloto"
    for ine, nombre in MUNICIPIOS.items():
        assert nombre in filas[ine][1], f"fila {ine} sin el nombre del municipio"
        assert len(filas[ine]) == 6, f"fila {ine}: INE, municipio, vías, clasificación, etc."
    assert re.search(r"\b15\b", filas["28043"][2]), "Colmenar de Oreja debe tener 15 vías"
    assert re.search(r"\b19\b", filas["28013"][2]), "Aranjuez debe tener 19 vías"
    assert re.search(r"\b0\b", filas["28019"][2]), "Belmonte de Tajo debe tener 0 vías"
    assert re.search(r"\b0\b", filas["28157"][2]), "Valdelaguna debe tener 0 vías"
    assert "1943" in filas["28043"][3]
    assert "1935" in filas["28013"][3]
    assert "sin publicación ni boletín" in filas["28043"][4]
    assert "sin publicación ni boletín" in filas["28013"][4]
    assert "sin sobrantes" in seccion.lower()
    assert "coinciden" in seccion.lower()
    assert "20,89" in seccion and "75,22" in seccion, "faltan las anchuras de Colmenar"
    assert "sin cifra" in seccion.lower()
    assert "varas" in seccion and "90" in seccion and "45" in seccion and "25" in seccion
    assert "curated/vias_pecuarias/28180" in seccion, "falta el contraste con Villarejo"


def test_ca3_no_hay_copias_del_inventario_bajo_curated() -> None:
    """CA3. Dado el repo, cuando se revisan `curated/` y los ficheros que añade esta PR,
    entonces esta historia no añade copia del PDF ni de la hoja; la procedencia queda en
    REGISTRY.md y en la caché local del fundador. Las fixtures de #604 en
    `tests/fixtures/inventario_vp_2023/` quedan fuera de esta comprobación."""
    curated = RAIZ / "curated"
    if curated.is_dir():
        copias = [
            ruta
            for ruta in curated.rglob("*")
            if ruta.is_file() and "inventario_vp" in ruta.name.lower()
        ]
        assert not copias, "no debe haber copias del inventario bajo curated/"
    assert "no se añade copia" in _seccion().lower()


def test_ca4_intento_desde_actions_y_lectura_local() -> None:
    """CA4. Dado el comentario del fundador, cuando se redacta la entrada, entonces consta qué
    se intentó desde Actions (el dominio entero devuelve 404 de 17.205 bytes al runner, como
    Catastro) y que la lectura real fue local; nada queda pendiente de captcha, así que no
    pasa nada a #531."""
    seccion = _seccion()
    assert "17.205 bytes" in seccion
    assert "GitHub Actions" in seccion
    assert "runner" in seccion.lower()
    assert "en local" in seccion.lower()
    assert "captcha" in seccion.lower()
    assert "#531" in seccion, "debe constar que no pasa nada a #531"


def test_ca5_solo_documentacion_y_tests_en_el_diff() -> None:
    """CA5. Dado el diff de la PR, cuando se revisa, entonces solo cambia documentación y tests
    de aceptación: sin código en `src/parcel_intel/` salvo REGISTRY.md, sin tocar capas ni
    mapa, sin titularidad ni nombres de personas."""
    try:
        salida = subprocess.run(
            ["git", "diff", "--name-only", "origin/main...HEAD"],
            cwd=RAIZ,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("no hay git con origin/main disponible")
    cambios = [linea for linea in salida.splitlines() if linea.strip()]
    if not cambios:
        pytest.skip("sin diff contra origin/main")
    permitidos = {
        "src/parcel_intel/sources/REGISTRY.md",
        "tests/acceptance/test_historia_585.py",
    }
    if "tests/acceptance/test_historia_585.py" not in cambios:
        # Solo describe el diff de la PR de #585; en la de cualquier otra historia no aplica.
        pytest.skip("el diff no es el de la historia #585")
    for ruta in cambios:
        assert ruta.startswith("docs/") or ruta in permitidos, f"fuera de alcance: {ruta}"
        assert not ruta.startswith("site/"), f"el mapa no debe tocarse: {ruta}"


def test_ca6_aclara_que_el_inventario_no_dice_donde_se_publicaron() -> None:
    """CA6. Dados #281 y #282, cuando se cierra la historia, entonces la entrada de
    REGISTRY.md deja constatado que el inventario confirma las fechas de clasificación de
    Colmenar de Oreja y Aranjuez pero no dice dónde se publicaron."""
    seccion = _seccion()
    assert "#281" in seccion and "#282" in seccion
    assert "confirma" in seccion.lower()
    assert "no dice dónde se publicaron" in seccion
