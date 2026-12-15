"""Escenario SINTÉTICO de `validacion-v2` (historia #549): `casos.json` congelado en v1, una
geometría curada aprobada de Aranjuez y un fichero de campo vigente frente a lo publicado.
Nada es real; sin red (el límite del IGN es el cuadrado de `FakeBoundaries`)."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from parcel_intel.adapters.validation_cases.congelacion import congelar
from parcel_intel.cli import main
from parcel_intel.domain.field_case import FieldCase
from tests.field_precision_support import (
    EJE_COLMENAR,
    caso_indicio,
    escribir_campo,
    escribir_publicado,
    fichero,
)
from tests.geometrias_validacion_support import (
    CASO_A,
    CASO_B,
    LINEA_A,
    LINEA_B,
    FakeBoundaries,
    copiar_casos,
    entrada,
    escribir_geometrias,
)
from tests.medir_candidatos_support import CONGELADO_EN

FECHA_V2 = "2026-12-15"


@dataclass(frozen=True)
class Escenario:
    casos: Path
    geometrias: Path
    campo: Path
    publicado: Path
    referencia: Path
    cache: Path

    @property
    def validacion(self) -> Path:
        return self.casos.parent


def preparar(
    tmp_path: Path,
    *,
    con_geometrias: bool = True,
    con_campo: bool = True,
) -> Escenario:
    """`casos.json` congelable (sin `sintetico`, con 3 casos fuera del ámbito) y congelado en v1."""
    casos = copiar_casos(tmp_path)
    datos = json.loads(casos.read_text(encoding="utf-8"))
    for caso in datos["casos"]:
        caso.pop("sintetico")
    for k, municipio in enumerate(("El Escorial", "Segovia", "Toledo")):
        datos["casos"].append(
            {**datos["casos"][0], "id": f"fuera-{k}", "municipio": municipio, "ambito": "comunidad"}
        )
    casos.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    congelar(casos, CONGELADO_EN, casos.parent)
    geometrias = (
        escribir_geometrias(tmp_path, [entrada(casos, CASO_A, LINEA_A)])
        if con_geometrias
        else tmp_path / "geometrias"
    )
    publicado = tmp_path / "site"
    escribir_publicado(publicado)
    campo = tmp_path / "campo"
    if con_campo:
        escribir_campo(campo, fichero([caso_indicio(EJE_COLMENAR)]))
    referencia = tmp_path / "candidatos"
    referencia.mkdir(exist_ok=True)
    return Escenario(casos, geometrias, campo, publicado, referencia, tmp_path / "cache")


def anadir_geometria_b(escenario: Escenario, **cambios: object) -> None:
    escribir_geometrias(
        escenario.geometrias.parent,
        [
            entrada(escenario.casos, CASO_A, LINEA_A),
            entrada(escenario.casos, CASO_B, LINEA_B, **cambios),
        ],
    )


def regenerar_campo(escenario: Escenario, casos: list[FieldCase]) -> None:
    escribir_campo(escenario.campo, fichero(casos))


def _ejecutar(argv: list[str]) -> int:
    args = main._build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


def _limites(monkeypatch: pytest.MonkeyPatch, disponibles: bool) -> None:
    fake = FakeBoundaries(available=disponibles)
    monkeypatch.setattr(main, "_validation_boundaries", lambda args: fake)


def congelar_v2(
    escenario: Escenario,
    monkeypatch: pytest.MonkeyPatch,
    *,
    motivo: str = "geometrías de Aranjuez y casos de campo",
    limites: bool = True,
) -> int:
    _limites(monkeypatch, limites)
    return _ejecutar(
        [
            "congelar-validacion",
            "--motivo",
            motivo,
            "--fecha",
            FECHA_V2,
            "--casos",
            str(escenario.casos),
            "--geometrias",
            str(escenario.geometrias),
            "--campo",
            str(escenario.campo),
            "--publicado",
            str(escenario.publicado),
            "--referencia-candidatos",
            str(escenario.referencia),
            "--cache",
            str(escenario.cache),
            "--sin-red",
        ]
    )


def comprobar(escenario: Escenario) -> int:
    return _ejecutar(
        [
            "comprobar-validacion",
            "--casos",
            str(escenario.casos),
            "--geometrias",
            str(escenario.geometrias),
            "--campo",
            str(escenario.campo),
        ]
    )


def _opciones_comunes(escenario: Escenario) -> list[str]:
    return [
        "--casos",
        str(escenario.casos),
        "--geometrias",
        str(escenario.geometrias),
        "--cache",
        str(escenario.cache),
        "--sin-red",
        "--campo",
        str(escenario.campo),
        "--publicado",
        str(escenario.publicado),
        "--referencia-candidatos",
        str(escenario.referencia),
    ]


def medir(
    escenario: Escenario, monkeypatch: pytest.MonkeyPatch, *, limites: bool = True
) -> dict[str, Any]:
    _limites(monkeypatch, limites)
    salida = escenario.validacion.parent / "salida" / "medicion.json"
    codigo = _ejecutar(
        [
            "medir-candidatos",
            *_opciones_comunes(escenario),
            "--entrada",
            str(escenario.referencia),
            "--salida",
            str(salida),
        ]
    )
    assert codigo == 0
    informe: dict[str, Any] = json.loads(salida.read_text(encoding="utf-8"))
    return informe


def calibrar(
    escenario: Escenario, monkeypatch: pytest.MonkeyPatch, *, limites: bool = True
) -> dict[str, Any]:
    _limites(monkeypatch, limites)
    salida = escenario.validacion.parent / "salida" / "parcela_franja.json"
    codigo = _ejecutar(
        [
            "calibrar-parcela-franja",
            "--municipio",
            "28013",
            *_opciones_comunes(escenario),
            "--entrada",
            str(escenario.validacion.parent / "parcela_franja"),
            "--salida",
            str(salida),
        ]
    )
    assert codigo == 0
    informe: dict[str, Any] = json.loads(salida.read_text(encoding="utf-8"))
    return informe
