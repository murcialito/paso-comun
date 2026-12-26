"""Adaptadores de ficheros de la moderación de avisos (historia #428)."""

import json
from pathlib import Path

import pytest

from parcel_intel.adapters.notice_files import (
    CuratedModeratorRoster,
    LocalModerationWorkspace,
    SitePublishedTrailIds,
)
from parcel_intel.domain.notice_moderation import RosterError
from parcel_intel.ports.moderation_workspace import WorkspaceMissing
from parcel_intel.ports.published_trail_ids import PublishedTrailsError

CODE = "ABCD-EFGH-JKMN"


def test_save_received_y_read_received(tmp_path: Path) -> None:
    ws = LocalModerationWorkspace(tmp_path)
    folder = ws.save_received(
        CODE, b"{}", {"foto-1.jpg": b"a", "foto-2.jpg": b"b"}, {"foto-1.cuadricula.png": b"p"}
    )
    assert folder == tmp_path / CODE
    notice, photos = ws.read_received(CODE)
    assert notice == b"{}" and photos == {"foto-1.jpg": b"a", "foto-2.jpg": b"b"}
    assert (folder / "foto-1.cuadricula.png").read_bytes() == b"p"


def test_read_received_sin_revisar_es_workspace_missing(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceMissing):
        LocalModerationWorkspace(tmp_path).read_received(CODE)


def test_ensure_editable_crea_y_nunca_sobrescribe(tmp_path: Path) -> None:
    ws = LocalModerationWorkspace(tmp_path)
    ws.ensure_editable(CODE, "lista\n", ("foto-1.jpg", "foto-2.jpg"))
    assert ws.read_checklist(CODE) == "lista\n"
    assert ws.read_zones(CODE, "foto-1.jpg") == ""
    (tmp_path / CODE / "foto-1.zonas.txt").write_text("1,1,9,9\n", encoding="utf-8")
    (tmp_path / CODE / "comprobacion.txt").write_text("[x] editada\n", encoding="utf-8")
    ws.ensure_editable(CODE, "lista\n", ("foto-1.jpg", "foto-2.jpg"))
    assert ws.read_zones(CODE, "foto-1.jpg") == "1,1,9,9\n"
    assert ws.read_checklist(CODE) == "[x] editada\n"


def test_save_redacted_todo_o_nada_y_sustituye_las_copias_anteriores(tmp_path: Path) -> None:
    ws = LocalModerationWorkspace(tmp_path)
    ws.save_redacted(CODE, {"foto-1.jpg": b"1", "foto-2.jpg": b"2"}, b"m1")
    ws.save_redacted(CODE, {"foto-1.jpg": b"x"}, b"m2")
    outputs, manifest = ws.read_redacted(CODE)
    assert outputs == {"foto-1.jpg": b"x"} and manifest == b"m2"
    assert [p.name for p in (tmp_path / CODE).iterdir() if p.name.startswith(".")] == []
    with pytest.raises(ValueError):
        ws.save_redacted(CODE, {"../x.jpg": b"1"}, b"m")
    assert ws.read_redacted(CODE)[0] == {"foto-1.jpg": b"x"}  # lo anterior no se tocó


def test_write_message_es_0600_y_clear_lo_conserva(tmp_path: Path) -> None:
    ws = LocalModerationWorkspace(tmp_path)
    ws.save_received(CODE, b"{}", {"foto-1.jpg": b"a"}, {})
    path = ws.write_message(CODE, "hola")
    assert path.stat().st_mode & 0o777 == 0o600
    ws.clear(CODE)
    assert [p.name for p in (tmp_path / CODE).iterdir()] == ["comunicar.txt"]


def test_clear_borra_la_carpeta_si_no_hay_mensaje_y_si_no_existe_no_falla(tmp_path: Path) -> None:
    ws = LocalModerationWorkspace(tmp_path)
    ws.clear(CODE)
    ws.save_received(CODE, b"{}", {"foto-1.jpg": b"a"}, {})
    ws.clear(CODE)
    assert not (tmp_path / CODE).exists()


def test_write_proposal_en_propuestas_ine_id(tmp_path: Path) -> None:
    ws = LocalModerationWorkspace(tmp_path)
    path = ws.write_proposal("28043", "av-0123456789abcdef", b"{}")
    assert path == tmp_path / "propuestas" / "28043" / "av-0123456789abcdef.json"
    for bad in (("../x", "av-0123456789abcdef"), ("28043", "../../x")):
        with pytest.raises(ValueError):
            ws.write_proposal(*bad, b"{}")


@pytest.mark.parametrize("code", ["../x", "abcd-efgh-jkmn", "ABCD-EFGH", ""])
def test_los_codigos_no_validos_no_tocan_el_disco(tmp_path: Path, code: str) -> None:
    ws = LocalModerationWorkspace(tmp_path)
    with pytest.raises(ValueError):
        ws.save_received(code, b"{}", {}, {})
    assert list(tmp_path.iterdir()) == []


def test_roster_lee_el_fichero_real_del_repo() -> None:
    roster = CuratedModeratorRoster(Path("curated/avisos/moderadoras.json")).read()
    assert roster.moderators == ("murcialito",)


def test_roster_ausente_o_roto_es_roster_error(tmp_path: Path) -> None:
    with pytest.raises(RosterError):
        CuratedModeratorRoster(tmp_path / "no.json").read()
    broken = tmp_path / "m.json"
    broken.write_text('{"moderadoras": [], "otra": 1}', encoding="utf-8")
    with pytest.raises(RosterError):
        CuratedModeratorRoster(broken).read()


def _site(tmp_path: Path, features: object) -> SitePublishedTrailIds:
    folder = tmp_path / "discrepancias"
    folder.mkdir()
    (folder / "28043.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8"
    )
    return SitePublishedTrailIds(tmp_path)


def test_trails_lee_el_id_de_cada_feature(tmp_path: Path) -> None:
    site = _site(tmp_path, [{"id": "4bb7d47423d242f7"}, {"id": "aaaaaaaaaaaaaaaa"}, {"x": 1}])
    assert site.ids("discrepancias", "28043") == frozenset({"4bb7d47423d242f7", "aaaaaaaaaaaaaaaa"})


def test_trails_capa_o_municipio_sin_publicar_es_none(tmp_path: Path) -> None:
    site = _site(tmp_path, [])
    assert site.ids("discrepancias", "28043") == frozenset()
    assert site.ids("discrepancias", "28013") is None
    assert site.ids("candidatos", "28043") is None


def test_trails_json_roto_o_argumentos_raros_son_error(tmp_path: Path) -> None:
    site = SitePublishedTrailIds(tmp_path)
    (tmp_path / "discrepancias").mkdir()
    (tmp_path / "discrepancias" / "28043.geojson").write_text("no json", encoding="utf-8")
    with pytest.raises(PublishedTrailsError):
        site.ids("discrepancias", "28043")
    with pytest.raises(PublishedTrailsError):
        site.ids("../x", "28043")
    with pytest.raises(PublishedTrailsError):
        site.ids("discrepancias", "../../x")


def test_trails_lee_el_sitio_real_del_repo() -> None:
    ids = SitePublishedTrailIds(Path("site/datos")).ids("discrepancias", "28043")
    # Un tramo publicado por la pasada @5 (#1034); los de antes («1b96a80b1b59278f» y
    # «f2c6c7dde6d63e9c», de las pasadas @3 y @4) ya no salen.
    assert ids is not None and "05a548d29594a3bc" in ids
    assert "f2c6c7dde6d63e9c" not in ids
