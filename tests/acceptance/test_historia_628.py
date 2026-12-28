"""Historia #628: fotogramas históricos encajados en el dossier del tramo (hija C de #621).

Entradas SINTÉTICAS: la fixture de #168 con su candidato `aprobado`, un manifiesto de #626 y
los encajes de #627 producidos con el propio comando `fotogramas-candidatos encaje`. La marca
de textos del fundador se fija con `TextValidation` y `monkeypatch` (el repositorio trae la
real desde el 2026-12-07). Todo en directorios temporales.
"""

import ast
import base64
import hashlib
import html as html_lib
import json
import re
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from parcel_intel.cli import main
from parcel_intel.domain import dossier_frames
from parcel_intel.domain.dossier import (
    DOSSIER_MAX_BYTES,
    SECTION_IMAGES,
    DossierTooLargeError,
)
from parcel_intel.domain.dossier_checks import check_dossier
from parcel_intel.domain.dossier_frames import (
    FRAME_FLIGHT_NONE,
    FRAME_NO_ORTHO,
    FRAME_SECTION_NONE,
    FRAMES_TEXTS_NOT_APPROVED,
    SECTION_HISTORIC_FRAMES,
    compute_historic_frames_text_hash,
)
from parcel_intel.domain.dossier_render import render_dossier
from parcel_intel.domain.public_card import TextValidation
from tests.acceptance.test_historia_404 import Ambito
from tests.domain.test_dossier_frames import base_dossier, make_frames
from tests.fixtures.backoffice.preparar import prepare as backoffice_prepare
from tests.fixtures.backoffice.preparar import ready as backoffice_ready
from tests.fixtures.fotogramas_encaje import montaje as m
from tests.fixtures.fotogramas_encaje.dossier_montaje import DossierMontaje, approved_mark

pytestmark = [pytest.mark.acceptance, pytest.mark.usefixtures("solo_piloto_publicado")]

INTER, NAC = "interministerial", "nacional"
KIT_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "kit_campo" / "datos"
REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    """`fotogramas-candidatos` se niega con CI o GITHUB_ACTIONS y CI las define: se quitan.
    La marca de textos se simula válida (el repositorio no la trae)."""
    for name in main.PRIVATE_DATA_ENV_GUARD:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(dossier_frames, "HISTORIC_FRAMES_TEXT_VALIDATION", approved_mark())


@pytest.fixture
def mt(tmp_path: Path) -> DossierMontaje:
    return DossierMontaje(tmp_path)


def _html(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _text(page: str) -> str:
    """Texto visible del HTML (sin imágenes incrustadas), con los espacios colapsados."""
    bare = re.sub(r"data:image/[a-z]+;base64,[A-Za-z0-9+/=]+", "", page)
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", bare)).split())


def _section(page: str) -> str:
    start = page.index('<section id="fotogramas">')
    return page[start : page.index("</section>", start)]


# ---------------------------------------------------------------------------------------
# CA1. Sección
# ---------------------------------------------------------------------------------------


def test_ca1_seccion_con_una_figura_por_vuelo_en_orden(
    mt: DossierMontaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """Dado un tramo aprobado con encaje vigente de uno o dos vuelos y la marca de textos
    válida, cuando se genera el dossier, entonces, después de «Serie de imágenes», aparece la
    sección «Fotogramas históricos (1977, 1984)». Lleva una figura por vuelo, en orden
    Interministerial y Nacional, con: la evidencia JPEG incrustada como data URI, comprobando
    su sha256 contra el `encaje.json`; el pie «Vuelo {vuelo} ({fecha}), fotograma {código}.»;
    el aviso «sin ortorrectificar, encaje aproximado» con el margen en metros (LOO redondeado
    hacia arriba); la frase que declara la ausencia de ortorrectificación; la atribución
    «Sistema Cartográfico Nacional (SCNE)» y la licencia «CC BY 4.0 scne.es»; la URL de
    descarga del fotograma y la fecha de descarga."""
    mt.encajar()
    code, path = mt.dossier()
    assert code == 0, capsys.readouterr().err
    page = _html(path)
    assert page.index(SECTION_IMAGES) < page.index(SECTION_HISTORIC_FRAMES)
    section = _section(page)
    uris = re.findall(r'src="data:image/jpeg;base64,([A-Za-z0-9+/=]+)"', section)
    assert len(uris) == 2
    for flight, uri in zip((INTER, NAC), uris, strict=True):
        encaje = json.loads(mt.encaje_file(flight).read_text(encoding="utf-8"))
        content = base64.b64decode(uri)
        assert hashlib.sha256(content).hexdigest() == encaje["evidencia"]["sha256"]
        assert content == mt.evidence_file(flight).read_bytes()
    text = _text(section)
    assert text.index("Vuelo Interministerial") < text.index("Vuelo Nacional")
    assert f"Vuelo Interministerial (07/1977), fotograma {m.CODES[INTER]}." in text
    assert f"Vuelo Nacional (29/06/1984), fotograma {m.CODES[NAC]}." in text
    margin = json.loads(mt.encaje_file(INTER).read_text(encoding="utf-8"))["exactitud"]["margen_m"]
    warning = dossier_frames.FRAME_WARNING.format(metros=margin)
    assert warning in text and "sin ortorrectificar, encaje aproximado" in text
    assert FRAME_NO_ORTHO in text
    assert "Sistema Cartográfico Nacional (SCNE)" in text and "CC BY 4.0 scne.es" in text
    assert "http://ftpcdd.cnig.es/Vuelos_Historicos/Vuelo_interministerial/" in text
    assert "6 de diciembre de 2026" in text or "2026-12-06" in text or "06/12/2026" in text
    assert check_dossier(page) == ()


def test_ca1_un_vuelo_sin_encaje_sale_sin_dato(mt: DossierMontaje) -> None:
    """Un vuelo sin encaje sale «Vuelo {vuelo}: sin dato en las fuentes consultadas.»."""
    mt.encajar((NAC,))
    code, path = mt.dossier()
    assert code == 0
    text = _text(_section(_html(path)))
    assert FRAME_FLIGHT_NONE.format(vuelo="Interministerial") in text
    assert "Vuelo Nacional (29/06/1984)" in text


def test_ca1_sin_ningun_encaje_sale_la_frase_de_seccion(mt: DossierMontaje) -> None:
    """Sin ninguno: «Fotogramas históricos: sin dato en las fuentes consultadas.».
    `check_dossier` sigue pasando."""
    (mt.derived / m.INE).mkdir(parents=True)
    code, path = mt.dossier()
    assert code == 0
    page = _html(path)
    assert FRAME_SECTION_NONE in _text(_section(page))
    assert FRAME_FLIGHT_NONE.format(vuelo="Nacional") not in page
    assert check_dossier(page) == ()


# ---------------------------------------------------------------------------------------
# CA2. Textos con visto bueno
# ---------------------------------------------------------------------------------------


def test_ca2_el_repositorio_no_trae_la_marca(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los textos de la sección viven en `domain/dossier_frames.py` con
    `HISTORIC_FRAMES_TEXT_VALIDATION: TextValidation | None = None` y su huella. … La marca la
    pone el fundador en su propia PR."""
    monkeypatch.undo()
    # Marca puesta tras el visto bueno del fundador (2026-12-07): debe casar con los textos de hoy.
    mark = dossier_frames.HISTORIC_FRAMES_TEXT_VALIDATION
    assert mark is not None and mark.text_hash == compute_historic_frames_text_hash()
    assert len(dossier_frames.HISTORIC_FRAMES_TEXTS) == 6
    fingerprint = dossier_frames.historic_frames_text_fingerprint()
    assert all(text in fingerprint for text in dossier_frames.HISTORIC_FRAMES_TEXTS)
    assert hashlib.sha256(fingerprint.encode("utf-8")).hexdigest() == (
        compute_historic_frames_text_hash()
    )


@pytest.mark.parametrize("mark", ["ninguna", "otra_huella"])
def test_ca2_sin_marca_valida_no_hay_seccion_y_stderr_avisa(
    mt: DossierMontaje,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mark: str,
) -> None:
    """Con `None`, o con una huella distinta, el dossier se genera **sin** la sección y stderr
    dice `aviso <id>: fotogramas históricos sin textos aprobados; sección omitida`."""
    mt.encajar()
    wrong = TextValidation(date(2026, 12, 7), "https://example.invalid/x", "0" * 64)
    monkeypatch.setattr(
        dossier_frames, "HISTORIC_FRAMES_TEXT_VALIDATION", None if mark == "ninguna" else wrong
    )
    capsys.readouterr()
    code, path = mt.dossier()
    assert code == 0
    page = _html(path)
    assert SECTION_HISTORIC_FRAMES not in page and 'id="fotogramas"' not in page
    err = capsys.readouterr().err
    assert (
        FRAMES_TEXTS_NOT_APPROVED == "fotogramas históricos sin textos aprobados; sección omitida"
    )
    assert f"aviso {m.CANDIDATE_ID}: {FRAMES_TEXTS_NOT_APPROVED}" in err


# ---------------------------------------------------------------------------------------
# CA3. Coherencia
# ---------------------------------------------------------------------------------------


def _edit_encaje(mt: DossierMontaje, flight: str, **changes: object) -> None:
    file = mt.encaje_file(flight)
    document = json.loads(file.read_text(encoding="utf-8"))
    document.update(changes)
    file.write_text(json.dumps(document), encoding="utf-8")


def _assert_fails(
    mt: DossierMontaje, capsys: pytest.CaptureFixture[str], flight_label: str
) -> None:
    capsys.readouterr()
    code, path = mt.dossier()
    err = capsys.readouterr().err
    assert code == 1
    assert f"fallido {m.CANDIDATE_ID}:" in err
    assert flight_label in err and "fotogramas-candidatos encaje" in err
    assert not path.exists()


def test_ca3_encaje_caducado_falla_el_tramo(
    mt: DossierMontaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """Si el `encaje.json` es de otro `candidate_sha256` (caducado) … ese tramo falla
    nombrando el vuelo y pidiendo `fotogramas-candidatos encaje`, sin escribir."""
    mt.encajar()
    _edit_encaje(mt, INTER, candidato_sha256="0" * 64)
    _assert_fails(mt, capsys, "Interministerial")


def test_ca3_evidencia_ausente_o_alterada_falla_el_tramo(
    mt: DossierMontaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """… la evidencia falta o tiene otro sha256 …"""
    mt.encajar()
    mt.evidence_file(NAC).write_bytes(b"\xff\xd8\xff" + b"otra cosa")
    _assert_fails(mt, capsys, "Nacional")
    mt.evidence_file(NAC).unlink()
    _assert_fails(mt, capsys, "Nacional")


def test_ca3_encaje_de_otro_formato_o_no_valido_falla_el_tramo(
    mt: DossierMontaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """… o el encaje no es `encaje_fotograma@1` o no es válido …"""
    mt.encajar()
    _edit_encaje(mt, NAC, formato="encaje_fotograma@9")
    _assert_fails(mt, capsys, "Nacional")
    mt.encaje_file(NAC).write_text("no es json", encoding="utf-8")
    _assert_fails(mt, capsys, "Nacional")


def test_ca3_un_fallo_no_frena_el_lote(
    mt: DossierMontaje, capsys: pytest.CaptureFixture[str]
) -> None:
    """Todo o nada por tramo, el lote sigue."""
    mt.encajar()
    code, path = mt.dossier("--tramo", "ffffffffffffffff")
    err = capsys.readouterr().err
    assert code == 1 and path.exists()
    assert "fallido ffffffffffffffff" in err and "1 generados, 1 fallidos" in err


def test_ca3_municipio_sin_directorio_es_sin_dato_no_fallo(mt: DossierMontaje) -> None:
    """Un municipio sin directorio `data/derived/fotogramas/<ine>/` cuenta como «sin dato» y
    no es fallo."""
    code, path = mt.dossier()
    assert code == 0
    assert FRAME_SECTION_NONE in _text(_section(_html(path)))


# ---------------------------------------------------------------------------------------
# CA4. Topes y límites
# ---------------------------------------------------------------------------------------


def test_ca4_el_tope_del_dossier_sigue_en_8_millones() -> None:
    """El dossier sigue con el tope de 8.000.000 bytes (`DossierTooLargeError`)."""
    assert DOSSIER_MAX_BYTES == 8_000_000
    big = make_frames(content=b"\xff\xd8\xff" + b"A" * 6_000_000)
    with pytest.raises(DossierTooLargeError):
        render_dossier(replace(base_dossier(), historic_frames=big))


def _espiar_lecturas(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Registra cada lectura de `Path` (`read_bytes`, `read_text`, `open` en lectura)."""
    read: list[str] = []
    original_bytes = Path.read_bytes
    original_text = Path.read_text
    original_open = Path.open

    def spy_bytes(self: Path) -> bytes:
        read.append(str(self))
        return original_bytes(self)

    def spy_text(self: Path, *args: object, **kwargs: object) -> str:
        read.append(str(self))
        return original_text(self, *args, **kwargs)  # type: ignore[arg-type]

    def spy_open(self: Path, mode: str = "r", *args: object, **kwargs: object) -> object:
        if "r" in mode and "+" not in mode:
            read.append(str(self))
        return original_open(self, mode, *args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(Path, "read_bytes", spy_bytes)
    monkeypatch.setattr(Path, "read_text", spy_text)
    monkeypatch.setattr(Path, "open", spy_open)
    return read


@pytest.fixture(scope="module")
def ambito(tmp_path_factory: pytest.TempPathFactory) -> Ambito:
    """Cadena de #404 (caché de #36 -> `publicar-capas` -> `publicar-vias`), construida una vez."""
    return Ambito(tmp_path_factory.mktemp("h628_ambito"))


@pytest.mark.parametrize(
    "comando", ["publicar-kit-campo", "publicar-capas", "publicar-vias", "backoffice"]
)
def test_ca4_ni_el_kit_ni_el_paquete_ni_publicar_leen_el_derivado_de_fotogramas(
    comando: str,
    ambito: Ambito,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Nada va a `site/`. El kit, el paquete del backoffice y `publicar-*` no leen nada de
    `data/derived/fotogramas/` (test que lo comprueba con un fichero plantado)."""
    planted = tmp_path / "data" / "derived" / "fotogramas" / m.INE
    planted.mkdir(parents=True)
    (planted / "manifiesto.json").write_text("CENTINELA", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    curated = REPO / "curated"
    if comando == "backoffice":
        backoffice_ready(capsys, tmp_path, monkeypatch)
        entrada = tmp_path / "pub"
        read = _espiar_lecturas(monkeypatch)
        code, _, err = backoffice_prepare(capsys, tmp_path)
    else:
        salida = tmp_path / "salida"
        if comando == "publicar-kit-campo":
            entrada = tmp_path / "entrada"
            shutil.copytree(KIT_FIXTURES, entrada)
            argv = [comando, "--municipio", "28043", "--entrada", str(entrada)]
        elif comando == "publicar-capas":
            entrada = ambito.derived
            argv = [comando, "--ambito", "--capa", "vias_pecuarias", "--entrada", str(entrada)]
        else:
            entrada = tmp_path / "raw"
            shutil.copytree(ambito.raw, entrada)
            shutil.copytree(ambito.pub, tmp_path / "pub")
            argv = [comando, "--cache", str(entrada), "--publicado", str(tmp_path / "pub")]
            argv += ["--curated-vias", str(curated / "vias_pecuarias")]
            argv += ["--curated-normativa", str(curated / "normativa")]
        argv += ["--salida", str(salida)]
        read = _espiar_lecturas(monkeypatch)
        args = main._build_parser().parse_args(argv)
        code = int(args.func(args))
        err = capsys.readouterr().err
    assert code == 0, err
    assert [p for p in read if str(entrada) in p], "el espía no vio lecturas de la entrada"
    assert not [p for p in read if "fotogramas" in p or str(planted) in p]
    assert not (tmp_path / "site").exists()


def test_ca4_solo_el_dossier_y_los_comandos_de_fotogramas_hablan_del_derivado() -> None:
    """Estático: ningún otro módulo (kit, paquete del backoffice, `publicar-*`) nombra el
    derivado `data/derived/fotogramas`; en `cli/main.py` solo lo nombran la composición del
    dossier y los parsers de `dossier` y `fotogramas-candidatos`."""
    root = REPO / "src" / "parcel_intel"
    offenders = []
    for file in root.rglob("*.py"):
        relative = file.relative_to(root).as_posix()
        if "derived/fotogramas" in file.read_text(encoding="utf-8"):
            offenders.append(relative)
    allowed = {
        "cli/main.py",
        "adapters/historic_frame_files/evidence_reader.py",
        "adapters/historic_frame_files/manifest_reader.py",
        "ports/historic_frames.py",
        "ports/errors.py",
    }
    assert set(offenders) <= allowed
    source = (root / "cli" / "main.py").read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)
    parser_end = next(
        n.lineno
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign)
        and isinstance(n.targets[0], ast.Name)
        and n.targets[0].id == "catastro_historico_parser"
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            body = "\n".join(lines[node.lineno - 1 : node.end_lineno])
            if "derived/fotogramas" in body and node.name != "_build_parser":
                assert "dossier" in node.name, node.name
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
            and "derived/fotogramas" in "\n".join(lines[node.lineno - 1 : node.end_lineno])
        ):
            owner = ast.unparse(node.func.value)
            assert owner in {"dossier_parser", "preparar_parser", "encaje_parser"}, owner
            assert node.lineno < parser_end, node.lineno


def test_ca4_el_dossier_con_fotogramas_pasa_las_comprobaciones_de_texto(
    mt: DossierMontaje,
) -> None:
    """Sin referencias catastrales, titularidad, contactos ni palabras vetadas: el dossier con
    fotogramas pasa `check_dossier`."""
    mt.encajar()
    code, path = mt.dossier()
    assert code == 0 and check_dossier(_html(path)) == ()
