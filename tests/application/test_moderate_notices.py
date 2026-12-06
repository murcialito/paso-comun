"""Casos de uso de la moderación local de avisos (historia #428)."""

import json
from pathlib import Path

import pytest

from parcel_intel.domain.jpeg_segments import inspect_jpeg
from parcel_intel.domain.notice import RejectionReason
from parcel_intel.domain.notice_moderation import (
    decision_key,
    parse_decision,
    parse_registry_record,
    pending_notice_key,
    pending_photo_key,
)
from parcel_intel.ports.notice_store import (
    NoticeBucket,
    NoticeObjectExists,
    NoticeStoreError,
)
from tests.application.moderation_support import (
    BIG,
    CODE,
    EMAIL,
    MODERATOR,
    OTHER_CODE,
    POINT_TEXT,
    PUBLIC_URL,
    TODAY,
    Case,
    FakeRoster,
    FakeTrails,
    all_output,
    jpeg_with_exif,
    make_case,
    mark_all,
    prepare_ready,
    put_notice,
    synthetic_photo,
    write_zones,
)
from tests.application.notice_store_memory import InMemoryNoticeStore

PENDING = NoticeBucket.PENDIENTES
PUBLISHED = NoticeBucket.PUBLICADAS
THREE_ZONES = "0,0,120,90\n700,500,800,600\n# comentario\n300,200,420,290\n"


def _case(tmp_path: Path, **kwargs: object) -> Case:
    case = make_case(tmp_path, **kwargs)  # type: ignore[arg-type]
    put_notice(case.store)
    return case


# --- listar ---------------------------------------------------------------------------------
def test_listar_una_linea_por_aviso_ordenada_por_dias_y_sin_decididos(tmp_path: Path) -> None:
    case = make_case(tmp_path)
    put_notice(case.store, code=CODE, received="2026-11-20T10:00:00Z")
    put_notice(case.store, code=OTHER_CODE, received="2026-09-10T10:00:00Z", has_contact=False)
    put_notice(case.store, code="ZZZZ-ZZZZ-ZZZZ", received="2026-11-25T10:00:00Z")
    case.store.objects[(PENDING, "decisiones/ZZZZ-ZZZZ-ZZZZ.json")] = b"{}"
    result = case.use_case.list_pending(TODAY)
    assert result.ok
    assert result.lines[0].startswith(f"{OTHER_CODE} municipio=28043 capa=discrepancias ")
    assert "contacto=no" in result.lines[0]
    assert "caduca_en=5 días" in result.lines[0]  # 88 días de ciclo de vida desde el 10-sep
    assert result.lines[1].startswith(f"{CODE} ")
    assert "fotos=2 contacto=sí caduca_en=" in result.lines[1]
    assert not any("ZZZZ" in line for line in result.lines)
    assert result.lines[2].startswith("almacenamiento: 0,00 GB de 10 GB (0,0 %)")


def test_listar_muestra_caducado_si_no_quedan_dias(tmp_path: Path) -> None:
    case = make_case(tmp_path)
    put_notice(case.store, received="2026-08-01T10:00:00Z")
    result = case.use_case.list_pending(TODAY)
    assert result.lines[0].endswith("contacto=sí caducado")


def test_listar_aviso_no_valido_sale_con_1_y_los_demas_se_listan(tmp_path: Path) -> None:
    case = _case(tmp_path)
    case.store.objects[(PENDING, pending_notice_key(OTHER_CODE))] = b'{"contrato": "aviso@1"}'
    result = case.use_case.list_pending(TODAY)
    assert not result.ok
    assert any(line.startswith(f"{CODE} ") for line in result.lines)
    assert f"{OTHER_CODE}: aviso no válido" in result.lines


def test_listar_ignora_las_claves_que_no_son_de_un_codigo(tmp_path: Path) -> None:
    case = _case(tmp_path)
    case.store.objects[(PENDING, "pendientes/uso/ABCD-EFGH-JKMN/aviso.json")] = b"{}"
    case.store.objects[(PENDING, "pendientes/uso/aviso.json")] = b"{}"
    result = case.use_case.list_pending(TODAY)
    assert result.ok
    assert len([line for line in result.lines if "municipio=" in line]) == 1


def test_listar_avisa_al_80_por_ciento_de_la_capa_gratuita(tmp_path: Path) -> None:
    case = _case(tmp_path)
    case.store.objects[(PUBLISHED, "fotos/" + "a" * 32 + ".jpg")] = b"x"
    real_list = case.store.list

    def big(bucket: NoticeBucket, prefix: str):  # type: ignore[no-untyped-def]
        objects = real_list(bucket, prefix)
        if bucket is PUBLISHED:
            return (type(objects[0])(key=objects[0].key, size=8_100_000_000),)
        return objects

    case.store.list = big  # type: ignore[method-assign]
    result = case.use_case.list_pending(TODAY)
    assert result.lines[-2].startswith("almacenamiento: 8,10 GB de 10 GB (81,0 %)")
    assert result.lines[-1] == "AVISO: más del 80 % de la capa gratuita de R2"


def test_listar_no_filtra_correo_punto_ni_fotos(tmp_path: Path) -> None:
    case = _case(tmp_path)
    out = all_output(case.use_case.list_pending(TODAY))
    assert EMAIL not in out
    assert not any(text in out for text in POINT_TEXT)


# --- revisar --------------------------------------------------------------------------------
def test_revisar_deja_el_espacio_local_y_no_escribe_en_el_bucket(tmp_path: Path) -> None:
    case = _case(tmp_path)
    before = dict(case.store.objects)
    result = case.use_case.review(CODE)
    assert result.ok, result.errors
    for name in (
        "aviso.json",
        "foto-1.jpg",
        "foto-2.jpg",
        "foto-1.cuadricula.png",
        "foto-2.cuadricula.png",
        "comprobacion.txt",
        "foto-1.zonas.txt",
        "foto-2.zonas.txt",
    ):
        assert (case.folder / name).is_file(), name
    assert case.store.objects == before
    assert not any(op[0] in ("create", "delete") for op in case.store.operations)
    assert "punto marcado: sí" in result.lines
    assert "tramo publicado: sí" in result.lines
    assert sum(line.startswith("  [ ] ") for line in result.lines) == 7
    out = all_output(result)
    assert EMAIL not in out
    assert not any(text in out for text in POINT_TEXT)


def test_revisar_no_pisa_lo_que_la_moderadora_ya_edito(tmp_path: Path) -> None:
    case = _case(tmp_path)
    case.use_case.review(CODE)
    mark_all(case)
    write_zones(case, "foto-1.jpg", "0,0,50,50\n")
    assert case.use_case.review(CODE).ok
    assert "[x] sin_metadatos" in (case.folder / "comprobacion.txt").read_text(encoding="utf-8")
    assert (case.folder / "foto-1.zonas.txt").read_text(encoding="utf-8") == "0,0,50,50\n"


@pytest.mark.parametrize(
    ("trails", "expected"),
    [
        (FakeTrails({("discrepancias", "28043"): frozenset({"0" * 16})}), "tramo publicado: no"),
        (FakeTrails({}), "tramo publicado: capa no publicada"),
    ],
)
def test_revisar_dice_si_el_tramo_esta_publicado(
    tmp_path: Path, trails: FakeTrails, expected: str
) -> None:
    case = _case(tmp_path, trails=trails)
    assert expected in case.use_case.review(CODE).lines


def test_revisar_sin_punto(tmp_path: Path) -> None:
    case = make_case(tmp_path)
    put_notice(case.store, point=None)
    assert "punto marcado: no" in case.use_case.review(CODE).lines


def test_revisar_foto_con_otro_sha256_falla_nombrando_la_foto(tmp_path: Path) -> None:
    case = _case(tmp_path)
    case.store.objects[(PENDING, pending_photo_key(CODE, 2))] = synthetic_photo(seed=9)
    result = case.use_case.review(CODE)
    assert not result.ok
    assert "foto-2.jpg" in result.errors[0] and "sha256" in result.errors[0]
    assert not case.folder.exists()


def test_revisar_foto_con_metadatos_falla_nombrando_la_foto(tmp_path: Path) -> None:
    case = make_case(tmp_path)
    put_notice(case.store, photos=(synthetic_photo(), jpeg_with_exif()))
    result = case.use_case.review(CODE)
    assert not result.ok
    assert "foto-2.jpg" in result.errors[0] and "lista blanca" in result.errors[0]


def test_revisar_codigo_desconocido_o_ya_decidido_sale_con_1(tmp_path: Path) -> None:
    case = _case(tmp_path)
    unknown = case.use_case.review(OTHER_CODE)
    assert not unknown.ok and "no encontrado" in unknown.errors[0]
    assert not case.use_case.review("no-es-un-codigo").ok
    case.use_case.reject(CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY)
    decided = case.use_case.review(CODE)
    assert not decided.ok and "ya decidido" in decided.errors[0]


# --- tapar ----------------------------------------------------------------------------------
def test_tapar_dos_fotos_una_con_tres_zonas_y_otra_sin_zonas(tmp_path: Path) -> None:
    case = make_case(tmp_path)
    put_notice(case.store, photos=(synthetic_photo(BIG, 1), synthetic_photo((800, 600), 2)))
    prepare_ready(case, {"foto-1.jpg": THREE_ZONES})
    first = (case.folder / "foto-1.publicar.jpg").read_bytes()
    second = (case.folder / "foto-2.publicar.jpg").read_bytes()
    assert inspect_jpeg(first).ok and (inspect_jpeg(first).width, inspect_jpeg(first).height) == (
        1024,
        768,
    )
    assert inspect_jpeg(second).ok and inspect_jpeg(second).width == 800
    manifest = json.loads((case.folder / "tapado.json").read_text(encoding="utf-8"))
    assert manifest["contrato"] == "tapado@1"
    assert len(manifest["fotos"]["foto-1.jpg"]["zonas"]) == 3
    assert manifest["fotos"]["foto-2.jpg"]["zonas"] == []
    assert all(v <= 40 for v in manifest["fotos"]["foto-1.jpg"]["max_canal"])


def test_tapar_sin_revisar_pide_revisar(tmp_path: Path) -> None:
    case = _case(tmp_path)
    result = case.use_case.redact(CODE)
    assert not result.ok and "avisos revisar" in result.errors[0]


def test_tapar_zona_demasiado_pequena_falla_nombrando_foto_y_zona_sin_dejar_salida(
    tmp_path: Path,
) -> None:
    case = _case(tmp_path)
    case.use_case.review(CODE)
    write_zones(case, "foto-2.jpg", "10,10,100,100\n200,200,206,206\n")
    result = case.use_case.redact(CODE)
    assert not result.ok
    assert "zona 2 de foto-2.jpg demasiado pequeña" in result.errors[0]
    assert not list(case.folder.glob("*.publicar.jpg"))
    assert not (case.folder / "tapado.json").exists()


def test_tapar_zona_fuera_de_la_foto_falla_con_la_linea(tmp_path: Path) -> None:
    case = _case(tmp_path)
    case.use_case.review(CODE)
    write_zones(case, "foto-1.jpg", "# nada\n0,0,5000,50\n")
    result = case.use_case.redact(CODE)
    assert not result.ok
    assert "foto-1.jpg" in result.errors[0] and "línea 2" in result.errors[0]


def test_tapar_un_fallo_de_opacidad_no_deja_salida(tmp_path: Path) -> None:
    case = _case(tmp_path)
    case.use_case.review(CODE)
    write_zones(case, "foto-1.jpg", "100,100,300,300\n")

    real = case.use_case._redactor

    class Leaky:
        def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
            return getattr(real, name)

        def max_channel(self, jpeg: bytes, boxes):  # type: ignore[no-untyped-def]
            return tuple(255 for _ in boxes)

    case.use_case._redactor = Leaky()
    result = case.use_case.redact(CODE)
    assert not result.ok
    assert "zona 1 de foto-1.jpg no es opaca" in result.errors[0]
    assert not list(case.folder.glob("*.publicar.jpg"))


# --- aprobar --------------------------------------------------------------------------------
def test_aprobar_sube_las_copias_borra_originales_y_escribe_la_propuesta(tmp_path: Path) -> None:
    case = _case(tmp_path)
    prepare_ready(case, {"foto-1.jpg": "10,10,100,100\n"})
    result = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert result.ok, result.errors

    published = sorted(k for (b, k) in case.store.objects if b is PUBLISHED)
    assert published == [f"fotos/{n:032x}.jpg" for n in (1, 2)]
    assert all(inspect_jpeg(case.store.objects[(PUBLISHED, k)]).ok for k in published)
    # originales y punto fuera; decisión, contacto y nada más en el bucket privado
    assert sorted(k for (b, k) in case.store.objects if b is PENDING) == [
        f"contacto/{CODE}.json",
        f"decisiones/{CODE}.json",
    ]
    decision = parse_decision(case.store.objects[(PENDING, decision_key(CODE))])
    assert decision.public_id == "av-0000000000000001"
    assert decision.moderated_by == MODERATOR
    assert [p.key for p in decision.published_photos] == published

    proposal = case.root / "propuestas" / "28043" / "av-0000000000000001.json"
    record = parse_registry_record(proposal.read_bytes())
    assert [p.url for p in record.photos] == [f"{PUBLIC_URL}/{k}" for k in published]
    assert CODE not in proposal.read_text(encoding="utf-8")
    message = (case.folder / "comunicar.txt").read_text(encoding="utf-8")
    assert EMAIL in message and CODE in message
    assert (case.folder / "comunicar.txt").stat().st_mode & 0o777 == 0o600
    assert sorted(p.name for p in case.folder.iterdir()) == ["comunicar.txt"]
    out = all_output(result)
    assert EMAIL not in out and not any(t in out for t in POINT_TEXT)
    assert "curated/avisos/28043/" in out
    assert any(line.startswith("almacenamiento:") for line in result.lines)
    # las copias subidas llevan el control de caché inmutable (operación create registrada)
    assert [op for op in case.store.operations if op[0] == "create" and op[1] is PUBLISHED]


def test_aprobar_sin_contacto_no_escribe_comunicar(tmp_path: Path) -> None:
    case = make_case(tmp_path)
    put_notice(case.store, has_contact=False)
    prepare_ready(case)
    assert case.use_case.approve(CODE, MODERATOR, TODAY).ok
    assert not (case.folder / "comunicar.txt").exists()


@pytest.mark.parametrize("user", ["intrusa", "", "mur cialito"])
def test_aprobar_exige_estar_en_la_lista_de_moderadoras(tmp_path: Path, user: str) -> None:
    case = _case(tmp_path)
    prepare_ready(case)
    result = case.use_case.approve(CODE, user, TODAY)
    assert not result.ok and "lista de moderadoras" in result.errors[0]
    assert not any(b is PUBLISHED for (b, _) in case.store.objects)


def test_aprobar_acepta_la_moderadora_sin_distinguir_mayusculas(tmp_path: Path) -> None:
    case = _case(tmp_path)
    prepare_ready(case)
    assert case.use_case.approve(CODE, "MurciaLito", TODAY).ok
    decision = parse_decision(case.store.objects[(PENDING, decision_key(CODE))])
    assert decision.moderated_by == MODERATOR


def test_aprobar_con_un_punto_sin_marcar_falla_y_nombra_los_puntos(tmp_path: Path) -> None:
    case = _case(tmp_path)
    assert case.use_case.review(CODE).ok
    mark_all(case)
    path = case.folder / "comprobacion.txt"
    path.write_text(path.read_text(encoding="utf-8").replace("[x] sin_caras", "[ ] sin_caras"))
    assert case.use_case.redact(CODE).ok
    result = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert not result.ok and "sin_caras_ni_matriculas" in result.errors[0]
    assert not any(b is PUBLISHED for (b, _) in case.store.objects)


def test_aprobar_sin_tapar_o_con_tapado_que_no_casa_falla(tmp_path: Path) -> None:
    case = _case(tmp_path)
    assert case.use_case.review(CODE).ok
    mark_all(case)
    assert not case.use_case.approve(CODE, MODERATOR, TODAY).ok  # sin tapado.json
    assert case.use_case.redact(CODE).ok
    write_zones(case, "foto-1.jpg", "10,10,100,100\n")  # zonas cambiadas tras tapar
    stale = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert not stale.ok and "foto-1.jpg" in stale.errors[0] and "tapar" in stale.errors[0]
    assert case.use_case.redact(CODE).ok
    (case.folder / "foto-2.publicar.jpg").write_bytes(synthetic_photo(seed=7))  # salida cambiada
    swapped = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert not swapped.ok and "foto-2.jpg" in swapped.errors[0]
    assert not any(b is PUBLISHED for (b, _) in case.store.objects)


def test_aprobar_con_foto_local_alterada_o_de_otro_aviso_falla(tmp_path: Path) -> None:
    case = _case(tmp_path)
    prepare_ready(case)
    (case.folder / "foto-1.jpg").write_bytes(synthetic_photo(seed=5))
    result = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert not result.ok and "foto-1.jpg" in result.errors[0]


@pytest.mark.parametrize(
    ("trails", "fragment"),
    [
        (FakeTrails({("discrepancias", "28043"): frozenset({"0" * 16})}), "no figura"),
        (FakeTrails({}), "no está publicada"),
    ],
)
def test_aprobar_exige_el_tramo_en_site_datos(
    tmp_path: Path, trails: FakeTrails, fragment: str
) -> None:
    case = _case(tmp_path, trails=trails)
    prepare_ready(case)
    result = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert not result.ok and fragment in result.errors[0]
    assert not any(b is PUBLISHED for (b, _) in case.store.objects)


def test_aprobar_sin_url_publica_falla_sin_tocar_nada(tmp_path: Path) -> None:
    case = _case(tmp_path, public_url=None)
    prepare_ready(case)
    assert not case.use_case.approve(CODE, MODERATOR, TODAY).ok
    assert not any(op[0] == "create" for op in case.store.operations)


# --- rechazar -------------------------------------------------------------------------------
def test_rechazar_escribe_la_decision_sin_fotos_y_deja_las_fotos(tmp_path: Path) -> None:
    case = _case(tmp_path, public_url=None)
    result = case.use_case.reject(CODE, MODERATOR, RejectionReason.CARAS_O_MATRICULAS, TODAY)
    assert result.ok, result.errors
    decision = parse_decision(case.store.objects[(PENDING, decision_key(CODE))])
    assert decision.reason is RejectionReason.CARAS_O_MATRICULAS
    assert decision.published_photos == ()
    keys = sorted(k for (b, k) in case.store.objects if b is PENDING)
    assert pending_notice_key(CODE) not in keys  # el punto se va con aviso.json
    assert pending_photo_key(CODE, 1) in keys and pending_photo_key(CODE, 2) in keys
    record = parse_registry_record(
        (case.root / "propuestas" / "28043" / f"{decision.public_id}.json").read_bytes()
    )
    assert record.status.value == "rechazado" and record.photos == ()
    message = (case.folder / "comunicar.txt").read_text(encoding="utf-8")
    assert "no cumple este punto de la lista de comprobación" in message
    assert "2026-12-09" in "\n".join(result.lines)
    assert not any(b is PUBLISHED for (b, _) in case.store.objects)
    out = all_output(result)
    assert EMAIL not in out and not any(t in out for t in POINT_TEXT)


def test_rechazar_exige_moderadora_y_aviso_en_el_bucket(tmp_path: Path) -> None:
    case = _case(tmp_path)
    assert not case.use_case.reject(CODE, "intrusa", RejectionReason.CON_METADATOS, TODAY).ok
    unknown = case.use_case.reject(OTHER_CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY)
    assert not unknown.ok and "no encontrado" in unknown.errors[0]


# --- CA7: dos decisiones a la vez y fallos a mitad ------------------------------------------
class RacingStore(InMemoryNoticeStore):
    """Otra moderadora escribe la decisión justo antes que la nuestra."""

    def create(  # type: ignore[no-untyped-def]
        self, bucket, key, data, content_type, cache_control=None
    ) -> None:
        if key == decision_key(CODE) and (bucket, key) not in self.objects:
            self.objects[(bucket, key)] = b"{}"
            self.operations.append(("create", bucket, key))
            raise NoticeObjectExists("ya existe un objeto con esa clave")
        super().create(bucket, key, data, content_type, cache_control)


def test_dos_aprobar_el_segundo_sale_con_1_y_borra_las_copias_subidas(tmp_path: Path) -> None:
    store = RacingStore()
    case = make_case(tmp_path, store=store)
    put_notice(store)
    prepare_ready(case)
    result = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert not result.ok and "otra moderadora" in result.errors[0]
    assert not any(b is PUBLISHED for (b, _) in store.objects)
    assert any(op[0] == "delete" and op[1] is PUBLISHED for op in store.operations)
    assert (PENDING, pending_notice_key(CODE)) in store.objects  # nada se borró


class FailingDeleteStore(InMemoryNoticeStore):
    def __init__(self) -> None:
        super().__init__()
        self.fail_on: str | None = None

    def delete(self, bucket: NoticeBucket, key: str) -> None:
        if self.fail_on is not None and key.startswith(self.fail_on):
            raise NoticeStoreError("R2 respondió 500 a delete")
        super().delete(bucket, key)


def test_aprobar_con_fallo_al_borrar_se_reanuda_repitiendo_el_comando(tmp_path: Path) -> None:
    store = FailingDeleteStore()
    case = make_case(tmp_path, store=store)
    put_notice(store)
    prepare_ready(case)
    store.fail_on = "pendientes/"
    failed = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert not failed.ok and "repite el mismo comando" in failed.errors[0]
    assert (PENDING, decision_key(CODE)) in store.objects
    assert (
        not list((case.root / "propuestas").glob("*/*.json"))
        if (case.root / "propuestas").exists()
        else True
    )

    store.fail_on = None
    resumed = case.use_case.approve(CODE, MODERATOR, TODAY)
    assert resumed.ok and f"{CODE}: reanudado" in resumed.lines
    assert sorted(k for (b, k) in store.objects if b is PENDING) == [
        f"contacto/{CODE}.json",
        f"decisiones/{CODE}.json",
    ]
    assert len(list((case.root / "propuestas").glob("*/*.json"))) == 1
    assert (case.folder / "comunicar.txt").exists()
    assert len([k for (b, k) in store.objects if b is PUBLISHED]) == 2  # no se sube otra vez


def test_rechazar_un_aprobado_y_aprobar_un_rechazado_salen_con_1(tmp_path: Path) -> None:
    approved = _case(tmp_path / "a")
    prepare_ready(approved)
    assert approved.use_case.approve(CODE, MODERATOR, TODAY).ok
    back = approved.use_case.reject(CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY)
    assert not back.ok and "ya está aprobado" in back.errors[0]

    rejected = _case(tmp_path / "r")
    assert rejected.use_case.reject(CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY).ok
    forward = rejected.use_case.approve(CODE, MODERATOR, TODAY)
    assert not forward.ok and "ya está rechazado" in forward.errors[0]


def test_rechazar_con_fallo_al_borrar_el_punto_se_reanuda(tmp_path: Path) -> None:
    store = FailingDeleteStore()
    case = make_case(tmp_path, store=store)
    put_notice(store)
    store.fail_on = "pendientes/"
    failed = case.use_case.reject(CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY)
    assert not failed.ok
    store.fail_on = None
    resumed = case.use_case.reject(CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY)
    assert resumed.ok and f"{CODE}: reanudado" in resumed.lines
    assert (PENDING, pending_notice_key(CODE)) not in store.objects


def test_lista_de_moderadoras_vacia_o_rota_sale_con_1(tmp_path: Path) -> None:
    case = _case(tmp_path, roster=FakeRoster(()))
    result = case.use_case.reject(CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY)
    assert not result.ok and "moderadoras.json" in result.errors[0]


def test_ningun_mensaje_repite_el_correo_ni_el_punto(tmp_path: Path) -> None:
    case = _case(tmp_path)
    results = [
        case.use_case.list_pending(TODAY),
        case.use_case.review(CODE),
        case.use_case.redact("ABCD-EFGH-JKMN"),
        case.use_case.approve(CODE, "intrusa", TODAY),
        case.use_case.reject(CODE, MODERATOR, RejectionReason.CON_METADATOS, TODAY),
    ]
    out = all_output(*results)
    assert EMAIL not in out and not any(t in out for t in POINT_TEXT)
