"""Historia #963: ámbito por tandas como dato (hija A de #961, ADR 0166)."""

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

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

ROOT = Path(__file__).resolve().parents[2]
BATCH = "lote-prueba"
INE = "28900"
CADASTRE_CODE = "28777"

# Oráculo grabado del código de `main` antes del cambio (valores y orden de hoy).
ORACLE_INE = ("28043", "28013", "28052", "28019", "28170", "28180", "28157")
ORACLE_NAMES = (
    "Colmenar de Oreja",
    "Aranjuez",
    "Chinchón",
    "Belmonte de Tajo",
    "Villaconejos",
    "Villarejo de Salvanés",
    "Valdelaguna",
)
ORACLE_CATASTRO_NAMES = (
    "COLMENAR DE OREJA",
    "ARANJUEZ",
    "CHINCHON",
    "BELMONTE DE TAJO",
    "VILLACONEJOS",
    "VILLAREJO DE SALVANES",
    "VALDELAGUNA",
)


@pytest.fixture
def synthetic(monkeypatch: pytest.MonkeyPatch) -> CadastreMunicipality:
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


def test_ca1_el_piloto_no_cambia() -> None:
    """Dada la tabla única de ámbito con solo la tanda `piloto` (en estado `publicada`), cuando
    se importan `HITO_MUNICIPALITY_CODES`, `AMBITO_HITO_INE` y `CADASTRE_MUNICIPALITIES`,
    entonces son exactamente los valores de hoy, en el mismo orden."""
    from parcel_intel.domain.municipality import HITO_MUNICIPALITY_CODES

    # Desde #965 hay además la tanda `lote-1` en preparación; el piloto no cambia.
    assert [b.stage for b in scope.SCOPE_BATCHES][0] is ScopeStage.PUBLISHED
    assert HITO_MUNICIPALITY_CODES == ORACLE_INE
    assert cli.AMBITO_HITO_INE == ORACLE_INE
    assert tuple(e.ine_code for e in cadastre_codes.CADASTRE_MUNICIPALITIES) == ORACLE_INE
    assert tuple(e.name for e in cadastre_codes.CADASTRE_MUNICIPALITIES) == ORACLE_NAMES
    assert (
        tuple(e.cadastre_name for e in cadastre_codes.CADASTRE_MUNICIPALITIES)
        == ORACLE_CATASTRO_NAMES
    )
    assert all(e.cadastre_code == e.ine_code for e in cadastre_codes.CADASTRE_MUNICIPALITIES)
    assert tuple(e.ine_code for e in cadastre_codes.PREPARATION_CADASTRE_MUNICIPALITIES) == (
        "28040",
        "28147",
        "28091",
    )


def test_ca2_una_tanda_en_preparacion_se_calcula_pero_no_se_publica(
    synthetic: CadastreMunicipality,
) -> None:
    """Dada una tanda sintética `lote-prueba` en `preparacion` con un municipio cuyo código de
    Catastro difiere del INE, cuando se consultan las funciones del ámbito, entonces
    `batch_codes` y `all_scope_codes()` lo incluyen, `published_codes()` no, las búsquedas lo
    encuentran y `verified_municipality_names()` no lo incluye aunque esté `verificado`."""
    assert scope.batch_codes(BATCH) == (INE,)
    assert INE in scope.all_scope_codes()
    assert INE not in scope.published_codes()
    assert cadastre_codes.cadastre_municipality(INE) is synthetic
    assert cadastre_codes.cadastre_code_for(INE) == CADASTRE_CODE
    assert cadastre_codes.ine_for_cadastre_code(CADASTRE_CODE) == INE
    assert synthetic.status is CadastreCodeStatus.VERIFIED
    assert INE not in cadastre_codes.verified_municipality_names()


def test_ca3_los_comandos_internos_aceptan_tanda(
    synthetic: CadastreMunicipality,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Dada esa tanda, cuando se lanza un comando interno con `--tanda lote-prueba`, entonces
    recorre sus municipios; con una tanda que no existe sale con 2 y lista las tandas válidas."""
    for command in ("discrepancias", "candidatos-corte"):
        args = cli._build_parser().parse_args([command, "--tanda", BATCH])
        assert cli._scope_codes(args) == [INE]
    seen: list[list[str]] = []

    def fake_layers(*_a: object, ine_codes: list[str], **_k: object) -> tuple[()]:
        seen.append(list(ine_codes))
        return ()

    monkeypatch.setattr(cli, "build_municipal_layers", fake_layers)
    args = cli._build_parser().parse_args(
        ["vias-pecuarias-municipios", "--tanda", BATCH, "--salida", str(tmp_path)]
    )
    args.func(args)
    assert seen == [[INE]]
    with pytest.raises(SystemExit) as exit_info:
        cli._build_parser().parse_args(["discrepancias", "--tanda", "no-existe"])
    assert exit_info.value.code == 2
    assert BATCH in capsys.readouterr().err


def test_ca4_los_comandos_que_publican_rechazan_la_tanda(
    synthetic: CadastreMunicipality, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dada esa tanda, cuando se lanza cualquier comando que publica o cura con
    `--municipio <INE de la tanda>`, entonces sale con 2 antes de leer o escribir nada, con el
    mensaje fijo que nombra el municipio y la tanda; y esos comandos no tienen `--tanda`."""
    for command in ("publicar-capas", "publicar-candidatos", "importar-decisiones"):
        args = cli._build_parser().parse_args([command, "--municipio", INE])
        assert args.func(args) == 2
        assert capsys.readouterr().err.strip() == cli.UNPUBLISHED_SCOPE_REFUSED.format(
            ine=INE, tanda=BATCH
        )
    for name, leaf in cli._leaf_parsers(cli._build_parser()):
        if name in cli.PUBLISHING_COMMANDS:
            assert "--tanda" not in {o for a in leaf._actions for o in a.option_strings}, name


def test_ca5_cada_subcomando_esta_clasificado() -> None:
    """Dado el árbol de subcomandos del CLI, cuando se ejecuta el test de clasificación,
    entonces cada subcomando está en exactamente una de dos listas; un subcomando nuevo sin
    clasificar hace fallar el test."""
    leaves = [name for name, _ in cli._leaf_parsers(cli._build_parser())]
    for name in leaves:
        # Desde #988 (ADR 0168) hay una tercera clase: los del despliegue de revisión.
        assert [
            name in cli.INTERNAL_COMMANDS,
            name in cli.PUBLISHING_COMMANDS,
            name in cli.REVIEW_DEPLOYMENT_COMMANDS,
            name in cli.REVIEW_CLOSURE_COMMANDS,  # #1081 (ADR 0179)
        ].count(True) == 1, name


def test_ca6_la_tabla_incoherente_falla_al_importar() -> None:
    """Dada la tabla, cuando una tanda no existe, un INE o un código de Catastro se repite
    entre tandas, o una tanda queda sin municipios, entonces `check_scope` falla con un
    `ValueError` que dice cuál."""
    batch = ScopeBatch("a", ScopeStage.PUBLISHED, date(2026, 12, 24), "x")
    empty = ScopeBatch("vacia", ScopeStage.PREPARATION, date(2026, 12, 24), "x")

    def entry(batch_id: str, ine: str, code: str) -> ScopeMunicipality:
        return ScopeMunicipality(
            batch_id,
            CadastreMunicipality(ine, code, "N", "N", CadastreCodeStatus.VERIFIED, "p"),
        )

    with pytest.raises(ValueError, match="no declarada fantasma"):
        scope.check_scope([batch], [entry("fantasma", "28001", "28001")])
    with pytest.raises(ValueError, match="INE repetido 28001"):
        scope.check_scope([batch], [entry("a", "28001", "28001"), entry("a", "28001", "28002")])
    with pytest.raises(ValueError, match="Catastro repetido 28002"):
        scope.check_scope([batch], [entry("a", "28001", "28002"), entry("a", "28003", "28002")])
    with pytest.raises(ValueError, match="vacia no tiene municipios"):
        scope.check_scope([batch, empty], [entry("a", "28001", "28001")])


def test_ca7_la_documentacion_esta_actualizada() -> None:
    """`docs/adr/0166-...md`, `docs/comandos.md` (opción `--tanda`) y `REGISTRY.md` («Ámbito del
    hito»: el ámbito es la tabla de `domain/scope.py`) están actualizados."""
    adr = next((ROOT / "docs" / "adr").glob("0166-*.md")).read_text(encoding="utf-8")
    assert "Ámbito por tandas" in adr
    assert "--tanda" in (ROOT / "docs" / "comandos.md").read_text(encoding="utf-8")
    registry = (ROOT / "src" / "parcel_intel" / "sources" / "REGISTRY.md").read_text(
        encoding="utf-8"
    )
    assert "domain/scope.py" in registry
