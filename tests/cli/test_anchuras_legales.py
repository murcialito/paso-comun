"""Comando `anchuras-legales` (historia #283). Sin red: la caché cruda se rellena con las
fixtures reales de IGN e IDEM y el comando se ejecuta con `--sin-red`."""

from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from tests.legal_width_support import CURATED, SENTINEL, document, real_layers, write_catalog

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")


@pytest.fixture(scope="module")
def cache_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("cache")
    real_layers(path)
    return path


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    args = cli._build_parser().parse_args(["anchuras-legales", *argv])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_sin_municipio_sale_con_1(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = _run(capsys)
    assert code == 1 and out == ""
    assert "--municipio" in err


def test_salida_de_villarejo_campo_a_campo(
    cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _run(capsys, "--municipio", "28180", "--sin-red", "--cache", str(cache_dir))
    assert code == 0, err
    assert out.splitlines() == [
        "28180 Villarejo de Salvanés",
        "  orden curada: sí",
        "  casada=4 ambigua=0 sin_casar=0 huerfana=2 otros_municipios=3",
        "  tramo CD_VP=2818001 tipo=Vereda «Vereda del Cañuelo» tramo=-: casada con "
        "BOE-A-1969-49149 «Vereda del Cañuelo» tramo=-: 20,89 m según la orden "
        "BOE-A-1969-49149; la orden dice que la anchura quedará definitivamente fijada al "
        "practicarse el deslinde",
        "  tramo CD_VP=2818002 tipo=Vereda «Vereda de San José» tramo=-: casada con "
        "BOE-A-1969-49149 «Vereda de San José» tramo=-: 20,89 m según la orden "
        "BOE-A-1969-49149; la orden dice que la anchura quedará definitivamente fijada al "
        "practicarse el deslinde",
        "  tramo CD_VP=2818003,1 tipo=Vereda «Vereda de las Asperillas.(Tramo 1)» tramo=1: "
        "casada con BOE-A-1974-44786 «Vereda de las Asperillas» tramo=1: 33,43 m según la "
        "orden BOE-A-1974-44786",
        "  tramo CD_VP=2818003,2 tipo=Vereda «Vereda de las Asperillas.(Tramo 2)» tramo=2: "
        "casada con BOE-A-1974-44786 «Vereda de las Asperillas» tramo=2: la orden "
        "BOE-A-1974-44786 no da anchura",
        "  huerfana BOE-A-1969-49149 «Vereda de las Esperillas» tramo=-",
        "  huerfana BOE-A-1974-44786 «Colada Toledana» tramo=-",
    ]


def test_ambigua_y_discrepancia_en_la_salida(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sintético: Villarejo con la Vereda de San José en dos órdenes y un CD_VP curado
    distinto para el Cañuelo."""
    doc = document()
    vias = doc["vias"]
    assert isinstance(vias, list)
    vias[0]["cd_vp_idem"] = "2818077"
    vias.append(
        {
            "nombre": "Vereda de San José",
            "clase": "vereda",
            "orden": "BOE-A-1969-49149",
            "anchuras": [{"tramo": 1, "estado": "pendiente_de_deslinde", "metros": 20.89}],
        }
    )
    vias.append(
        {
            "nombre": "Vereda de San José",
            "clase": "vereda",
            "orden": "BOE-A-1974-44786",
            "anchuras": [{"tramo": 1, "estado": "fijada_en_orden", "metros": 10}],
        }
    )
    write_catalog(tmp_path, doc)
    code, out, err = _run(
        capsys,
        "--municipio",
        "28180",
        "--sin-red",
        "--cache",
        str(cache_dir),
        "--curated",
        str(tmp_path),
    )
    assert code == 0, err
    assert "casada=3 ambigua=1 sin_casar=0 huerfana=1 otros_municipios=3" in out
    assert (
        "  tramo CD_VP=2818002 tipo=Vereda «Vereda de San José» tramo=-: ambigua entre "
        "BOE-A-1969-49149 «Vereda de San José» tramo=-; BOE-A-1974-44786 «Vereda de San José» "
        "tramo=-"
    ) in out
    assert "practicarse el deslinde [discrepancia CD_VP]" in out


def test_fichero_roto_y_codigo_fuera_del_ambito_fallan_sin_repetir_valores(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = document()
    doc["municipio"] = SENTINEL
    write_catalog(tmp_path, doc)
    code, out, err = _run(
        capsys,
        "--municipio",
        "28180",
        "--municipio",
        SENTINEL,
        "--municipio",
        "28170",
        "--sin-red",
        "--cache",
        str(cache_dir),
        "--curated",
        str(tmp_path),
    )
    assert code == 1
    assert "FALLO 28180: Fichero de anchuras legales no válido" in err
    assert "municipio no coincide con el directorio" in err
    assert "FALLO: código de municipio no válido o fuera del ámbito" in err
    assert SENTINEL not in out + err
    assert "28170 Villaconejos\n  orden curada: no\n" in out


def test_caché_vacía_con_sin_red_sale_con_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _run(capsys, "--ambito", "--sin-red", "--cache", str(tmp_path))
    assert code == 1 and out == ""
    assert err


def test_curated_por_defecto_es_el_del_repo() -> None:
    args = cli._build_parser().parse_args(["anchuras-legales", "--ambito"])
    assert args.curated == Path("curated/vias_pecuarias")
    assert (Path(__file__).resolve().parents[2] / args.curated) == CURATED
