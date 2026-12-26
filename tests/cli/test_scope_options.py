"""`--tanda`, clasificación de subcomandos y guarda de tandas en preparación (#963, ADR 0166)."""

from datetime import date
from pathlib import Path

import pytest

from parcel_intel.cli import main as cli
from parcel_intel.domain import cadastre_codes, scope
from parcel_intel.domain.scope import (
    CadastreCodeStatus,
    CadastreMunicipality,
    ScopeBatch,
    ScopeMunicipality,
    ScopeStage,
)

BATCH = "lote-prueba"
INE = "28900"
CADASTRE_CODE = "28777"


@pytest.fixture
def synthetic_batch(monkeypatch: pytest.MonkeyPatch) -> CadastreMunicipality:
    """Tanda `lote-prueba` en preparación con un código de Catastro distinto del INE."""
    entry = CadastreMunicipality(
        ine_code=INE,
        cadastre_code=CADASTRE_CODE,
        name="Sintético",
        cadastre_name="SINTETICO",
        status=CadastreCodeStatus.VERIFIED,
        evidence="prueba",
    )
    monkeypatch.setattr(
        scope,
        "SCOPE_BATCHES",
        (
            *scope.SCOPE_BATCHES,
            ScopeBatch(BATCH, ScopeStage.PREPARATION, date(2026, 12, 24), "test"),
        ),
    )
    monkeypatch.setattr(
        scope,
        "SCOPE_MUNICIPALITIES",
        (*scope.SCOPE_MUNICIPALITIES, ScopeMunicipality(BATCH, entry)),
    )
    monkeypatch.setattr(cadastre_codes, "PREPARATION_CADASTRE_MUNICIPALITIES", (entry,))
    return entry


def test_cada_subcomando_esta_clasificado_una_sola_vez() -> None:
    leaves = {name for name, _ in cli._leaf_parsers(cli._build_parser())}
    assert not cli.INTERNAL_COMMANDS & cli.PUBLISHING_COMMANDS
    assert not cli.INTERNAL_COMMANDS & cli.REVIEW_DEPLOYMENT_COMMANDS
    assert not cli.PUBLISHING_COMMANDS & cli.REVIEW_DEPLOYMENT_COMMANDS
    for group in (cli.INTERNAL_COMMANDS, cli.PUBLISHING_COMMANDS, cli.REVIEW_DEPLOYMENT_COMMANDS):
        assert not group & cli.REVIEW_CLOSURE_COMMANDS
    assert (
        leaves
        == cli.INTERNAL_COMMANDS
        | cli.PUBLISHING_COMMANDS
        | cli.REVIEW_DEPLOYMENT_COMMANDS
        | cli.REVIEW_CLOSURE_COMMANDS
    )


def test_solo_los_internos_tienen_tanda() -> None:
    for name, leaf in cli._leaf_parsers(cli._build_parser()):
        options = {o for a in leaf._actions for o in a.option_strings}
        if name in cli.PUBLISHING_COMMANDS:
            assert "--tanda" not in options, name


def test_tanda_desconocida_sale_con_2_y_lista_las_validas(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        cli._build_parser().parse_args(["discrepancias", "--tanda", "no-existe"])
    assert exit_info.value.code == 2
    assert "piloto" in capsys.readouterr().err


def test_tanda_recorre_sus_municipios(synthetic_batch: CadastreMunicipality) -> None:
    for command in ("discrepancias", "candidatos-corte"):
        args = cli._build_parser().parse_args([command, "--tanda", BATCH])
        assert cli._scope_codes(args) == [INE]
    args = cli._build_parser().parse_args([command, "--ambito", "--tanda", BATCH])
    assert cli._scope_codes(args) == [*scope.published_codes(), INE]


def test_vias_pecuarias_municipios_con_tanda(
    synthetic_batch: CadastreMunicipality, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[list[str]] = []

    def fake_layers(*_args: object, ine_codes: list[str], **_kwargs: object) -> tuple[()]:
        seen.append(list(ine_codes))
        return ()

    monkeypatch.setattr(cli, "build_municipal_layers", fake_layers)
    for argv, expected in (
        (["--tanda", BATCH], [INE]),
        ([], list(cli.AMBITO_HITO_INE)),
    ):
        args = cli._build_parser().parse_args(
            ["vias-pecuarias-municipios", "--salida", str(tmp_path), *argv]
        )
        seen.clear()
        args.func(args)
        # Desde #997 se pide un municipio por llamada, para que uno roto no tumbe a los demás.
        assert [codes for call in seen for codes in call] == expected


@pytest.mark.parametrize(
    "argv",
    [
        ["publicar-capas", "--municipio", INE],
        ["publicar-candidatos", "--municipio", INE],
        ["importar-decisiones", "--municipio", INE],
        ["datos-privados", "subir-paquetes", "--municipio", INE],
        ["paquete-evidencia", "--municipio", INE],
    ],
)
def test_los_comandos_que_publican_rechazan_una_tanda_en_preparacion(
    synthetic_batch: CadastreMunicipality,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    args = cli._build_parser().parse_args(argv)
    assert args.func(args) == 2
    assert capsys.readouterr().err.strip() == cli.UNPUBLISHED_SCOPE_REFUSED.format(
        ine=INE, tanda=BATCH
    )


def test_la_guarda_no_toca_a_los_municipios_publicados(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert cli._reject_preparation(["28043"]) is None


def _publishing_municipality_options() -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for name, leaf in cli._leaf_parsers(cli._build_parser()):
        if name not in cli.PUBLISHING_COMMANDS:
            continue
        for action in leaf._actions:
            for option in action.option_strings:
                if option == "--ine" or option.startswith("--municipio"):
                    found.append((name, option))
    return found


@pytest.mark.parametrize(("command", "option"), _publishing_municipality_options())
def test_cada_opcion_de_municipio_de_un_comando_que_publica_rechaza_la_tanda(
    synthetic_batch: CadastreMunicipality,
    capsys: pytest.CaptureFixture[str],
    command: str,
    option: str,
) -> None:
    parser = cli._build_parser()
    leaf = dict(cli._leaf_parsers(parser))[command]
    # Los argumentos obligatorios se rellenan con valores de prueba; el INE de la tanda va en
    # la opción que se prueba. La guarda corta antes de leer nada.
    extra: list[str] = []
    for action in leaf._actions:
        if action.required and action.option_strings and option not in action.option_strings:
            extra += [action.option_strings[0], *([] if action.nargs == 0 else ["x"])]
    args = parser.parse_args([*command.split(), *extra, option, INE])
    assert leaf.get_default("func")(args) == 2
    assert capsys.readouterr().err.strip() == cli.UNPUBLISHED_SCOPE_REFUSED.format(
        ine=INE, tanda=BATCH
    )
