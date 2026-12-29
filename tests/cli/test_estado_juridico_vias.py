"""Comando `estado-juridico-vias` (historia #390). Sin red: la caché cruda se rellena con
las fixtures reales de IGN e IDEM y el comando se ejecuta con `--sin-red`. Los ficheros
curados son sintéticos y van en `tmp_path` (lección de #315: nunca los valores por
defecto)."""

from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain.public_card import BANNED_WORDS
from tests.legal_status_support import (
    acts,
    colmenar_document,
    document,
    write_both,
    write_statuses,
)
from tests.legal_width_support import real_layers

pytestmark = pytest.mark.usefixtures("solo_piloto_publicado")


@pytest.fixture(scope="module")
def cache_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("cache")
    real_layers(path)
    return path


def _run(
    capsys: pytest.CaptureFixture[str], curated: Path, cache: Path, *argv: str
) -> tuple[int, str, str]:
    args = cli._build_parser().parse_args(
        ["estado-juridico-vias", "--curated", str(curated), "--cache", str(cache), "--sin-red"]
        + list(argv)
    )
    code = int(args.func(args))
    out, err = capsys.readouterr()
    return code, out, err


def test_salida_de_villarejo_linea_a_linea(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_both(tmp_path)
    code, out, err = _run(capsys, tmp_path, cache_dir, "--municipio", "28180")
    assert code == 0, err
    boe69 = "(BOE-A-1969-49149) https://www.boe.es/buscar/doc.php?id=BOE-A-1969-49149"
    bocm = "https://www.bocm.es/boletin/CM_Orden_BOCM"
    survey = [
        f"    acto clasificación el 8 de octubre de 1969 {boe69}",
        "    acto inicio del deslinde el 5 de julio de 2010 (BOCM-20100826-21) "
        f"{bocm}/2010/08/26/BOCM-20100826-21.PDF",
        "    acto información pública del deslinde el 25 de junio de 2012 (BOCM-20120726-25) "
        f"{bocm}/2012/07/26/BOCM-20120726-25.PDF",
        "    acto aprobación del deslinde el 8 de marzo de 2013 (BOCM-20130417-22) "
        f"{bocm}/2013/04/17/BOCM-20130417-22.PDF",
    ]
    boe74 = (
        "    acto clasificación el 20 de mayo de 1974 (BOE-A-1974-44786) "
        "https://www.boe.es/buscar/doc.php?id=BOE-A-1974-44786"
    )
    assert out.splitlines() == [
        "28180 Villarejo de Salvanés",
        "  fichero: sí",
        "  deslindada=3 deslinde_sin_tramo_asignado=0 deslinde_en_tramitacion=0 "
        "clasificada_sin_deslinde_localizado=1 sin_clasificacion_vigente_localizada=0 "
        "antecedente_sin_deslinde_aprobado=0 referencia_clasificacion_bocm=0 sin_datos=0",
        "  casada=4 ambigua=0 sin_casar=0 huerfana=0 otros_municipios=3",
        "  tramo CD_VP=2818001 tipo=Vereda «Vereda del Cañuelo» tramo=-: casada con «Vereda "
        "del Cañuelo» tramo=-: deslindada: deslinde aprobado el 8 de marzo de 2013 "
        "(BOCM-20130417-22)",
        *survey,
        "  tramo CD_VP=2818002 tipo=Vereda «Vereda de San José» tramo=-: casada con «Vereda "
        "de San José» tramo=-: deslindada: deslinde aprobado el 8 de marzo de 2013 "
        "(BOCM-20130417-22)",
        *survey,
        "  tramo CD_VP=2818003,1 tipo=Vereda «Vereda de las Asperillas.(Tramo 1)» tramo=1: "
        "casada con «Vereda de las Asperillas» tramo=1: clasificada_sin_deslinde_localizado: "
        "clasificada por la orden de 20 de mayo de 1974 (BOE-A-1974-44786); deslinde no "
        "localizado en las fuentes consultadas",
        boe74,
        "  tramo CD_VP=2818003,2 tipo=Vereda «Vereda de las Asperillas.(Tramo 2)» tramo=2: "
        "casada con «Vereda de las Asperillas» tramo=2: deslindada: deslinde aprobado el 3 de "
        "diciembre de 2010 (BOCM-20110114-14)",
        boe74,
        "    acto información pública del deslinde el 8 de febrero de 2010 (BOCM-20100420-5) "
        f"{bocm}/2010/04/20/BOCM-20100420-5.PDF",
        "    acto aprobación del deslinde el 3 de diciembre de 2010 (BOCM-20110114-14) "
        f"{bocm}/2011/01/14/BOCM-20110114-14.PDF tramo descrito: «desde la raya "
        "jurisdiccional de Fuentidueña de Tajo hasta la zona concentrada de Villamanrique de "
        "Tajo»",
    ]


def test_colmenar_con_antecedente_y_huerfana(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = colmenar_document()
    vias = doc["vias"]
    assert isinstance(vias, list)
    vias.append({**vias[0], "nombre": "Vereda Inventada"})
    write_statuses(tmp_path, doc, "28043")
    code, out, err = _run(capsys, tmp_path, cache_dir, "--municipio", "28043")
    assert code == 0, err
    lines = out.splitlines()
    assert lines[1] == "  fichero: sí"
    assert lines[3] == "  casada=1 ambigua=0 sin_casar=14 huerfana=1 otros_municipios=4"
    assert (
        "  tramo CD_VP=2804303 tipo=Vereda «Vereda de la Mesa» tramo=-: casada con «Vereda de "
        "la Mesa» tramo=-: antecedente_sin_deslinde_aprobado: antecedente: acuerdo municipal "
        "de deslinde de febrero de 1913 (BOPM de 31 de mayo de 1913, p. 3); deslinde aprobado "
        "no localizado en las fuentes consultadas"
    ) in lines
    assert lines[-1] == "  huerfana «Vereda Inventada» tramo=-"
    assert any(
        ": sin_casar (anejo: el estado jurídico se cura por vía): sin_datos: " in x for x in lines
    )


def test_entrada_hostil_no_filtra_el_nombre(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Lección de #288: un nombre inventado en una clave desconocida y en `tramo_descrito`
    (con «don …» y «S.L.») rechaza el fichero y no sale ni en stdout ni en stderr."""
    invented = "Eustaquio Berrocal Villafañe"
    for variant in ("clave", "don", "sl"):
        doc = document()
        act = acts(doc, 2)[2]
        if variant == "clave":
            act[invented] = invented
        elif variant == "don":
            act["tramo_descrito"] = f"desde la tierra de don {invented}"
        else:
            act["tramo_descrito"] = "hasta Berrocal Villafañe S.L."
        write_both(tmp_path, doc)
        code, out, err = _run(capsys, tmp_path, cache_dir, "--municipio", "28180")
        assert code == 1
        assert out == ""
        assert err.startswith("FALLO 28180: Fichero de estado jurídico no válido")
        for piece in invented.split():
            assert piece not in out and piece not in err


def test_vocabulario_de_la_salida_real(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_both(tmp_path)
    write_statuses(tmp_path, colmenar_document(), "28043")
    code, out, err = _run(capsys, tmp_path, cache_dir, "--ambito")
    assert code == 0, err
    lowered = (out + err).casefold()
    for word in ("no existe", "ilegal", "ocupa", "finca", *BANNED_WORDS):
        assert word.casefold() not in lowered, word
    assert "no localizado" in lowered


def test_fuera_del_ambito_no_repite_el_codigo(
    tmp_path: Path, cache_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _run(capsys, tmp_path, cache_dir, "--municipio", "28999")
    assert code == 1 and out == ""
    assert "28999" not in err and err.startswith("FALLO: ")
