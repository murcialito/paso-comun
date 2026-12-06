# ruff: noqa: E501
"""Rescate de ramas sin subir (`.github/scripts/rescatar_rama.sh`, historia #517). Sin red: remoto bare y `gh` simulado."""

from pathlib import Path

from tests.rescate_support import (
    TOKEN,
    commit_en_rama,
    crear_entorno,
    llamadas_gh,
    ramas_remotas,
    rescatar,
)


def escenario_sube_y_abre_borrador(tmp: Path) -> None:
    env = crear_entorno(tmp)
    commit_en_rama(env, "claude/historia-517-algo", "uno")
    commit_en_rama(env, "claude/historia-517-algo", "dos")
    r = rescatar(env)
    assert r.returncode == 0, r.stderr
    assert "claude/historia-517-algo" in r.stdout and "2 commits" in r.stdout
    assert "claude/historia-517-algo" in ramas_remotas(env)
    crear = [x for x in llamadas_gh(env) if x.startswith("pr create")]
    assert len(crear) == 1
    assert "--draft" in crear[0]
    assert "Historia #517" in crear[0] and "Rescate automático" in crear[0]
    assert "https://example.test/run/1" in crear[0]
    assert "Closes" not in crear[0]


def escenario_pr_existente(tmp: Path) -> None:
    env = crear_entorno(tmp)
    commit_en_rama(env, "claude/historia-517-algo")
    r = rescatar(env, pr_existe="42")
    assert r.returncode == 0
    assert "claude/historia-517-algo" in ramas_remotas(env)
    gh = llamadas_gh(env)
    assert not any(x.startswith("pr create") for x in gh)
    assert not any(x.startswith("pr ready") or x.startswith("pr edit") for x in gh)


def escenario_nada_que_subir(tmp: Path) -> None:
    env = crear_entorno(tmp)
    r = rescatar(env)  # sin ramas
    assert r.returncode == 0 and "nada que rescatar" in r.stdout
    commit_en_rama(env, "claude/historia-517-algo")
    assert rescatar(env).returncode == 0
    antes = llamadas_gh(env)
    r = rescatar(env)  # ya subida: sin commits nuevos
    assert r.returncode == 0 and "sin commits nuevos" in r.stdout
    assert not any(x.startswith("pr create") for x in llamadas_gh(env)[len(antes) :])


def escenario_varias_ramas(tmp: Path) -> None:
    env = crear_entorno(tmp)
    commit_en_rama(env, "claude/historia-517-a", "a1")
    commit_en_rama(env, "claude/historia-517-b", "b1")
    commit_en_rama(env, "claude/historia-5170-otra", "o1")
    commit_en_rama(env, "claude/historia-99-ajena", "z1")
    assert rescatar(env).returncode == 0
    remotas = ramas_remotas(env)
    assert {"claude/historia-517-a", "claude/historia-517-b"} <= remotas
    assert "claude/historia-99-ajena" not in remotas
    assert "claude/historia-5170-otra" not in remotas
    assert remotas - {"claude/historia-517-a", "claude/historia-517-b"} == {"main"}


def escenario_push_falla(tmp: Path) -> None:
    env = crear_entorno(tmp)
    commit_en_rama(env, "claude/historia-517-algo")
    r = rescatar(env, remoto=f"https://x-access-token:{TOKEN}@127.0.0.1:1/o/r.git")
    assert r.returncode == 0
    assert TOKEN not in r.stdout and TOKEN not in r.stderr
    assert "No se pudo rescatar" in r.stderr
    comentarios = [x for x in llamadas_gh(env) if x.startswith("issue comment 517")]
    assert len(comentarios) == 1 and "trabajo local sin subir" in comentarios[0]
    assert TOKEN not in comentarios[0]
    assert not any(x.startswith("pr create") for x in llamadas_gh(env))


def test_sube_y_abre_borrador(tmp_path: Path) -> None:
    escenario_sube_y_abre_borrador(tmp_path)


def test_pr_existente_no_se_toca(tmp_path: Path) -> None:
    escenario_pr_existente(tmp_path)


def test_sin_commits_nuevos_no_hace_nada(tmp_path: Path) -> None:
    escenario_nada_que_subir(tmp_path)


def test_varias_ramas_solo_de_la_historia(tmp_path: Path) -> None:
    escenario_varias_ramas(tmp_path)


def test_fallo_de_push_sale_con_cero_sin_token(tmp_path: Path) -> None:
    escenario_push_falla(tmp_path)


def test_argumento_invalido_sale_con_cero(tmp_path: Path) -> None:
    env = crear_entorno(tmp_path)
    assert rescatar(env, historia="x").returncode == 0


RAMA = "claude/historia-561-algo"


def escenario_rama_sube_sin_crear_pr(tmp: Path) -> None:
    env = crear_entorno(tmp)
    commit_en_rama(env, RAMA, "uno")
    commit_en_rama(env, RAMA, "dos")
    r = rescatar(env, rama=RAMA, pr_existe="7")
    assert r.returncode == 0, r.stderr
    assert RAMA in r.stdout and "2 commits" in r.stdout
    assert RAMA in ramas_remotas(env)
    gh = llamadas_gh(env)
    assert not any(x.startswith(("pr create", "pr ready", "pr edit")) for x in gh)
    # Sin commits nuevos no hace nada.
    r = rescatar(env, rama=RAMA, pr_existe="7")
    assert r.returncode == 0 and "sin commits nuevos" in r.stdout


def escenario_rama_sin_pr_no_la_abre(tmp: Path) -> None:
    env = crear_entorno(tmp)
    commit_en_rama(env, RAMA)
    r = rescatar(env, rama=RAMA)
    assert r.returncode == 0
    assert RAMA in ramas_remotas(env)
    assert not any(x.startswith("pr create") for x in llamadas_gh(env))


def escenario_rama_ajena_no_se_toca(tmp: Path) -> None:
    env = crear_entorno(tmp)
    commit_en_rama(env, "claude/historia-99-ajena", "z1")
    r = rescatar(env, rama=RAMA)
    assert r.returncode == 0 and "nada que rescatar" in r.stdout
    assert "claude/historia-99-ajena" not in ramas_remotas(env)


def escenario_rama_push_falla_comenta_en_la_pr(tmp: Path) -> None:
    env = crear_entorno(tmp)
    commit_en_rama(env, RAMA)
    r = rescatar(
        env, rama=RAMA, pr_existe="7", remoto=f"https://x-access-token:{TOKEN}@127.0.0.1:1/o/r.git"
    )
    assert r.returncode == 0
    assert TOKEN not in r.stdout and TOKEN not in r.stderr
    assert "No se pudo rescatar" in r.stderr
    gh = llamadas_gh(env)
    comentarios = [x for x in gh if x.startswith("pr comment 7")]
    assert len(comentarios) == 1 and "trabajo local sin subir" in comentarios[0]
    assert TOKEN not in comentarios[0]
    assert not any(x.startswith(("issue comment", "pr create")) for x in gh)


def test_rama_sube_los_commits_sin_tocar_la_pr(tmp_path: Path) -> None:
    escenario_rama_sube_sin_crear_pr(tmp_path)


def test_rama_sin_pr_no_abre_ninguna(tmp_path: Path) -> None:
    escenario_rama_sin_pr_no_la_abre(tmp_path)


def test_rama_ajena_no_se_sube(tmp_path: Path) -> None:
    escenario_rama_ajena_no_se_toca(tmp_path)


def test_rama_fallo_de_push_comenta_en_la_pr(tmp_path: Path) -> None:
    escenario_rama_push_falla_comenta_en_la_pr(tmp_path)


def test_rama_argumento_invalido_sale_con_cero(tmp_path: Path) -> None:
    env = crear_entorno(tmp_path)
    assert rescatar(env, rama="main").returncode == 0
    assert rescatar(env, rama="").returncode == 0
