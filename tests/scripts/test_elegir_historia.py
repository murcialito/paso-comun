"""Zonas compartidas del selector de la cola (`.github/scripts/elegir_historia.sh`).

Mejora de la tubería del 2026-11-29: `docs/adr` pasa a ser zona compartida. Sin ella, cualquier
historia que añade un ADR bloqueaba a todas las demás y la cola se paró la noche del 28 al 29-11.
El test extrae `COMPARTIDAS` y `solapan` del script (el resto llama a `gh`) y los ejecuta en bash.
"""

import re
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "elegir_historia.sh"


def _funciones() -> str:
    texto = SCRIPT.read_text(encoding="utf-8")
    compartidas = re.search(r"^COMPARTIDAS=.*$", texto, re.MULTILINE)
    solapan = re.search(r"^solapan\(\) \{\n.*?^\}\n", texto, re.MULTILINE | re.DOTALL)
    assert compartidas and solapan
    return compartidas.group(0) + "\n" + solapan.group(0)


def solapan(a: list[str], b: list[str]) -> bool:
    programa = _funciones() + '\nsolapan "$1" "$2"\n'
    resultado = subprocess.run(
        ["bash", "-c", programa, "bash", "\n".join(a), "\n".join(b)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert resultado.returncode in (0, 1), resultado.stderr
    return resultado.returncode == 0


def test_dos_historias_que_anaden_adr_no_chocan() -> None:
    assert not solapan(["src/parcel_intel/domain/a.py", "docs/adr"], ["src/x.py", "docs/adr"])


def test_docs_entero_no_choca_con_quien_solo_anade_un_adr() -> None:
    # #284 declara `docs/`; #188 declaraba `docs/adr/` (sin la barra final, que el selector quita).
    assert not solapan(["docs", "tests/acceptance/test_historia_284.py"], ["docs/adr", "curated/x"])


def test_un_adr_concreto_si_cuenta() -> None:
    adr = "docs/adr/0047-revision-de-candidatos.md"
    assert solapan([adr], [adr])
    assert solapan(["docs"], [adr])


def test_las_demas_zonas_siguen_contando() -> None:
    assert solapan(["src/parcel_intel/domain"], ["src/parcel_intel/domain/rule.py"])
    assert solapan(["curated/normativa/catalogo.json"], ["curated/normativa"])
    assert not solapan(["CLAUDE.md", "tests/acceptance"], ["CLAUDE.md", "tests/acceptance"])
