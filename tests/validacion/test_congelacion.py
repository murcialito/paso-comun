"""Tests unitarios de la congelación del conjunto de validación (historia #54). Sin red."""

import datetime
import hashlib
import json
from pathlib import Path

import pytest

from parcel_intel.adapters.validation_cases.congelacion import (
    HUELLA_VACIA,
    Congelado,
    ErrorCongelacion,
    OrigenPartes,
    calcular_huella,
    comprobar_integridad,
    congelar,
    contar_casos,
    huella_conjunto,
    huella_parte,
    leer_congelado,
    partes_cambiadas,
    render_congelado,
    version_vigente,
)

FECHA = datetime.date(2026, 12, 1)


def caso(indice: int, ambito: str = "comunidad", **extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": f"caso-{indice}",
        "fuente_url": "https://www.ejemplo.es/noticia",
        "fuente_tipo": "prensa",
        "fecha_consulta": "2026-11-26",
        "municipio": "Colmenar de Oreja" if ambito == "hito" else "El Escorial",
        "ambito": ambito,
        "tramo_descripcion": "camino entre dos puntos",
        "cierre_fecha_aproximada": "2019",
    }
    base.update(extra)
    return base


def escribir_casos(carpeta: Path, total: int = 6, hito: int = 2) -> Path:
    casos = [caso(i, "hito" if i < hito else "comunidad") for i in range(total)]
    ruta = carpeta / "casos.json"
    ruta.write_text(json.dumps({"casos": casos}, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta


def test_huella_es_sha256_de_los_bytes_exactos(tmp_path: Path) -> None:
    ruta = tmp_path / "casos.json"
    ruta.write_bytes(b'{"casos": []}\r\n')
    assert calcular_huella(ruta) == hashlib.sha256(b'{"casos": []}\r\n').hexdigest()


def test_un_byte_distinto_cambia_la_huella(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    antes = calcular_huella(ruta)
    ruta.write_bytes(ruta.read_bytes() + b"\n")
    assert calcular_huella(ruta) != antes


def test_contar_casos_ignora_sinteticos() -> None:
    casos = [caso(1, "hito"), caso(2, "hito", sintetico=True), caso(3)]
    assert contar_casos(casos) == (2, 1)


def test_congelar_devuelve_recuentos_y_huella(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    resultado = congelar(ruta)
    assert (resultado.casos_total, resultado.casos_ambito) == (6, 2)
    assert resultado.sha256 == calcular_huella(ruta)


def test_congelar_sin_destino_no_escribe(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    congelar(ruta, FECHA)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["casos.json"]


@pytest.mark.parametrize(("total", "hito", "fragmento"), [(5, 2, "6"), (6, 1, "2")])
def test_congelar_por_debajo_del_minimo_falla_y_no_escribe(
    tmp_path: Path, total: int, hito: int, fragmento: str
) -> None:
    ruta = escribir_casos(tmp_path, total, hito)
    with pytest.raises(ErrorCongelacion, match="mínimo") as info:
        congelar(ruta, FECHA, tmp_path)
    assert fragmento in str(info.value)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["casos.json"]


def test_los_sinteticos_no_cuentan_para_el_minimo(tmp_path: Path) -> None:
    casos = [caso(i, "hito" if i < 2 else "comunidad") for i in range(5)]
    casos.append(caso(99, "hito", sintetico=True))
    ruta = tmp_path / "casos.json"
    ruta.write_text(json.dumps({"casos": casos}), encoding="utf-8")
    with pytest.raises(ErrorCongelacion, match="6 casos totales"):
        congelar(ruta, FECHA, tmp_path)


def test_congelar_conjunto_invalido_falla_con_el_error_del_validador(tmp_path: Path) -> None:
    casos = [caso(i, "hito" if i < 2 else "comunidad") for i in range(6)]
    casos[0]["fuente_url"] = "http://inseguro.es"
    ruta = tmp_path / "casos.json"
    ruta.write_text(json.dumps({"casos": casos}), encoding="utf-8")
    with pytest.raises(ErrorCongelacion, match="https://"):
        congelar(ruta, FECHA, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["casos.json"]


def test_congelar_json_ilegible_falla(tmp_path: Path) -> None:
    ruta = tmp_path / "casos.json"
    ruta.write_text("{no es json", encoding="utf-8")
    with pytest.raises(ErrorCongelacion):
        congelar(ruta, FECHA, tmp_path)


def test_congelar_con_destino_escribe_v1_y_se_lee_de_vuelta(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    resultado = congelar(ruta, FECHA, tmp_path)
    leido = leer_congelado(tmp_path / "CONGELADO.md")
    assert leido == resultado
    assert leido.etiqueta == "validacion-v1"
    assert leido.fecha == "2026-12-01"
    assert leido.motivo is None


def test_congelar_con_destino_exige_fecha(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    with pytest.raises(ErrorCongelacion, match="fecha"):
        congelar(ruta, None, tmp_path)


def test_render_solo_lleva_los_datos_y_la_nota_fija() -> None:
    texto = render_congelado(1, "2026-12-01", 10, 5, "a" * 64)
    assert "motivo:" not in texto
    assert "No ajustar umbrales de detección antes de esta fecha" in texto
    contenido = [linea for linea in texto.splitlines() if linea and not linea.startswith("#")]
    assert len(contenido) == 7  # 6 claves + nota fija


def test_integridad_sin_congelado_solo_exige_casos_validos(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path, 3, 1)
    assert comprobar_integridad(tmp_path, ruta) == []
    ruta.write_text("{}", encoding="utf-8")
    assert comprobar_integridad(tmp_path, ruta) != []


def test_integridad_pasa_con_huella_vigente(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    congelar(ruta, FECHA, tmp_path)
    assert comprobar_integridad(tmp_path, ruta) == []


def test_integridad_falla_si_cambia_un_byte_y_pide_v2(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    congelar(ruta, FECHA, tmp_path)
    ruta.write_bytes(ruta.read_bytes() + b" ")
    errores = comprobar_integridad(tmp_path, ruta)
    assert any("CONGELADO-v2.md" in e and "motivo" in e for e in errores)


def test_v2_con_motivo_y_huella_actual_pasa_y_es_la_vigente(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    congelar(ruta, FECHA, tmp_path)
    ruta.write_bytes(ruta.read_bytes() + b" ")
    congelar(ruta, FECHA, tmp_path, version=2, motivo="se corrige una fuente")
    assert comprobar_integridad(tmp_path, ruta) == []
    assert version_vigente(tmp_path).version == 2


def test_v2_sin_motivo_falla(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    huella = calcular_huella(ruta)
    congelar(ruta, FECHA, tmp_path)
    (tmp_path / "CONGELADO-v2.md").write_text(
        render_congelado(2, "2026-12-02", 10, 5, huella, motivo=""), encoding="utf-8"
    )
    assert any("motivo" in e for e in comprobar_integridad(tmp_path, ruta))
    with pytest.raises(ErrorCongelacion):
        congelar(ruta, FECHA, tmp_path, version=2)


def test_v3_sin_v2_no_sigue_a_la_anterior(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    huella = calcular_huella(ruta)
    congelar(ruta, FECHA, tmp_path)
    (tmp_path / "CONGELADO-v3.md").write_text(
        render_congelado(3, "2026-12-02", 10, 5, huella, motivo="x"), encoding="utf-8"
    )
    assert any("no sigue" in e for e in comprobar_integridad(tmp_path, ruta))


def test_version_declarada_distinta_de_la_del_nombre_falla(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    congelar(ruta, FECHA, tmp_path)
    (tmp_path / "CONGELADO-v2.md").write_text(
        render_congelado(5, "2026-12-02", 10, 5, calcular_huella(ruta), motivo="x"),
        encoding="utf-8",
    )
    assert comprobar_integridad(tmp_path, ruta) != []


def test_integridad_recalcula_los_minimos_desde_casos_json(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path, 5, 2)
    # Un CONGELADO.md que miente: declara 6/2 y la huella correcta de un casos.json de 5.
    (tmp_path / "CONGELADO.md").write_text(
        render_congelado(1, "2026-12-01", 6, 2, calcular_huella(ruta)), encoding="utf-8"
    )
    errores = comprobar_integridad(tmp_path, ruta)
    assert any("6 casos totales" in e for e in errores)


def test_version_vigente_sin_ficheros_falla(tmp_path: Path) -> None:
    with pytest.raises(ErrorCongelacion):
        version_vigente(tmp_path)


def test_leer_congelado_rechaza_huella_mal_formada(tmp_path: Path) -> None:
    ruta = tmp_path / "CONGELADO.md"
    ruta.write_text(render_congelado(1, "2026-12-01", 10, 5, "zz"), encoding="utf-8")
    with pytest.raises(ErrorCongelacion, match="sha256"):
        leer_congelado(ruta)


def test_congelado_es_inmutable() -> None:
    c = Congelado(1, "2026-12-01", 10, 5, "a" * 64, "validacion-v1")
    with pytest.raises(AttributeError):
        c.version = 2  # type: ignore[misc]


# --- validacion-v2 con partes (historia #549, ADR 0143) ------------------------------------


def _parte(carpeta: Path, ficheros: dict[str, bytes]) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    for nombre, contenido in ficheros.items():
        (carpeta / nombre).write_bytes(contenido)
    return carpeta


def _congelar_v2(tmp_path: Path, geometrias: Path, campo: Path) -> Congelado:
    ruta = escribir_casos(tmp_path)
    congelar(ruta, FECHA, tmp_path)
    return congelar(
        ruta,
        FECHA,
        tmp_path,
        version=2,
        motivo="partes nuevas",
        partes=OrigenPartes(geometrias, campo, 1, 3),
    )


def test_huella_parte_vacia_e_inexistente_es_la_constante(tmp_path: Path) -> None:
    assert HUELLA_VACIA == hashlib.sha256(b"").hexdigest()
    assert huella_parte(tmp_path / "no-existe") == HUELLA_VACIA
    assert huella_parte(_parte(tmp_path / "vacia", {})) == HUELLA_VACIA


def test_huella_parte_es_sha256sum_ordenado(tmp_path: Path) -> None:
    carpeta = _parte(tmp_path / "p", {"28043.json": b"b", "28013.json": b"a"})
    lineas = (
        f"{hashlib.sha256(b'a').hexdigest()}  28013.json\n"
        f"{hashlib.sha256(b'b').hexdigest()}  28043.json\n"
    )
    assert huella_parte(carpeta) == hashlib.sha256(lineas.encode()).hexdigest()
    assert huella_parte(carpeta) != HUELLA_VACIA


def test_huella_parte_ignora_no_json_y_subdirectorios(tmp_path: Path) -> None:
    carpeta = _parte(tmp_path / "p", {"28013.json": b"a"})
    antes = huella_parte(carpeta)
    (carpeta / "LEEME.md").write_text("x", encoding="utf-8")
    _parte(carpeta / "sub", {"28043.json": b"z"})
    assert huella_parte(carpeta) == antes


def test_renombrar_o_cambiar_un_byte_cambia_la_huella(tmp_path: Path) -> None:
    carpeta = _parte(tmp_path / "p", {"28013.json": b"a"})
    antes = huella_parte(carpeta)
    (carpeta / "28013.json").rename(carpeta / "28043.json")
    renombrada = huella_parte(carpeta)
    assert renombrada != antes
    (carpeta / "28043.json").write_bytes(b"a\n")
    assert huella_parte(carpeta) not in (antes, renombrada)


def test_huella_conjunto() -> None:
    a, b, c = "1" * 64, "2" * 64, "3" * 64
    texto = f"casos.json {a}\ngeometrias {b}\ncampo {c}\n"
    assert huella_conjunto(a, b, c) == hashlib.sha256(texto.encode()).hexdigest()
    assert huella_conjunto(a, c, b) != huella_conjunto(a, b, c)


def test_congelar_v2_con_partes_escribe_y_se_lee(tmp_path: Path) -> None:
    geometrias = _parte(tmp_path / "geo", {"28013.json": b"g"})
    campo = _parte(tmp_path / "campo", {"28043.json": b"c"})
    escrito = _congelar_v2(tmp_path, geometrias, campo)
    leido = version_vigente(tmp_path)
    assert leido == escrito
    assert leido.partes is not None
    assert leido.partes.sha256_geometrias == huella_parte(geometrias)
    assert leido.partes.sha256_campo == huella_parte(campo)
    assert leido.partes.geometrias_total == 1
    assert leido.partes.campo_casos == 3
    texto = (tmp_path / "CONGELADO-v2.md").read_text(encoding="utf-8")
    claves = [linea.split(":")[0] for linea in texto.splitlines() if ": " in linea]
    assert claves[-5:] == [
        "sha256_geometrias",
        "sha256_campo",
        "sha256_conjunto",
        "geometrias_total",
        "campo_casos",
    ]


def test_partes_exigen_version_2(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    with pytest.raises(ErrorCongelacion, match="desde la versión 2"):
        congelar(ruta, FECHA, tmp_path, partes=OrigenPartes(tmp_path, tmp_path, 0, 0))
    assert not (tmp_path / "CONGELADO.md").exists()


def _reescribir(ruta: Path, viejo: str, nuevo: str) -> None:
    ruta.write_text(ruta.read_text(encoding="utf-8").replace(viejo, nuevo), encoding="utf-8")


def test_claves_de_partes_todo_o_nada(tmp_path: Path) -> None:
    _congelar_v2(tmp_path, tmp_path / "g", tmp_path / "c")
    fichero = tmp_path / "CONGELADO-v2.md"
    texto = fichero.read_text(encoding="utf-8")
    fichero.write_text(
        "\n".join(linea for linea in texto.splitlines() if not linea.startswith("campo_casos")),
        encoding="utf-8",
    )
    with pytest.raises(ErrorCongelacion, match="incompletas"):
        leer_congelado(fichero)


def test_partes_en_v1_son_error(tmp_path: Path) -> None:
    _congelar_v2(tmp_path, tmp_path / "g", tmp_path / "c")
    texto = (tmp_path / "CONGELADO-v2.md").read_text(encoding="utf-8")
    texto = texto.replace("version: 2", "version: 1")
    (tmp_path / "otro.md").write_text(texto, encoding="utf-8")
    with pytest.raises(ErrorCongelacion, match="desde la versión 2"):
        leer_congelado(tmp_path / "otro.md")


def test_conjunto_que_no_cuadra_es_error(tmp_path: Path) -> None:
    congelado = _congelar_v2(tmp_path, tmp_path / "g", tmp_path / "c")
    assert congelado.partes is not None
    _reescribir(tmp_path / "CONGELADO-v2.md", congelado.partes.sha256_conjunto, "0" * 64)
    with pytest.raises(ErrorCongelacion, match="no cuadra"):
        leer_congelado(tmp_path / "CONGELADO-v2.md")


def test_recuento_negativo_es_error(tmp_path: Path) -> None:
    _congelar_v2(tmp_path, tmp_path / "g", tmp_path / "c")
    _reescribir(tmp_path / "CONGELADO-v2.md", "campo_casos: 3", "campo_casos: -3")
    with pytest.raises(ErrorCongelacion, match="entero no negativo"):
        leer_congelado(tmp_path / "CONGELADO-v2.md")


def test_partes_cambiadas_una_a_una_y_a_la_vez(tmp_path: Path) -> None:
    geometrias = _parte(tmp_path / "geo", {"28013.json": b"g"})
    campo = _parte(tmp_path / "campo", {"28043.json": b"c"})
    vigente = _congelar_v2(tmp_path, geometrias, campo)
    casos = tmp_path / "casos.json"
    assert partes_cambiadas(vigente, casos, geometrias=geometrias, campo=campo) == ()
    (campo / "28043.json").write_bytes(b"c2")
    assert partes_cambiadas(vigente, casos, geometrias=geometrias, campo=campo) == ("campo",)
    assert partes_cambiadas(vigente, casos, geometrias=geometrias, campo=None) == ()
    (geometrias / "28013.json").write_bytes(b"g2")
    casos.write_bytes(casos.read_bytes() + b"\n")
    assert partes_cambiadas(vigente, casos, geometrias=geometrias, campo=campo) == (
        "casos.json",
        "geometrias",
        "campo",
    )


def test_partes_cambiadas_con_vigente_v1_solo_mira_casos(tmp_path: Path) -> None:
    ruta = escribir_casos(tmp_path)
    v1 = congelar(ruta, FECHA, tmp_path)
    otra = _parte(tmp_path / "geo", {"28013.json": b"g"})
    assert partes_cambiadas(v1, ruta, geometrias=otra, campo=otra) == ()


@pytest.mark.parametrize(
    ("con_geometrias", "con_campo"),
    [(True, True), (True, False), (False, True), (False, False)],
)
def test_se_congela_con_cualquier_combinacion_de_partes(
    tmp_path: Path, con_geometrias: bool, con_campo: bool
) -> None:
    geometrias = _parte(tmp_path / "geo", {"28013.json": b"g"} if con_geometrias else {})
    campo = tmp_path / "campo"
    if con_campo:
        _parte(campo, {"28043.json": b"c"})
    congelado = _congelar_v2(tmp_path, geometrias, campo)
    assert congelado.partes is not None
    assert (congelado.partes.sha256_geometrias == HUELLA_VACIA) is not con_geometrias
    assert (congelado.partes.sha256_campo == HUELLA_VACIA) is not con_campo
    assert version_vigente(tmp_path) == congelado


def test_comprobar_integridad_nombra_la_parte_cambiada(tmp_path: Path) -> None:
    geometrias = _parte(tmp_path / "geo", {"28013.json": b"g"})
    campo = _parte(tmp_path / "campo", {"28043.json": b"c"})
    _congelar_v2(tmp_path, geometrias, campo)
    casos = tmp_path / "casos.json"
    assert comprobar_integridad(tmp_path, casos, geometrias=geometrias, campo=campo) == []
    (geometrias / "28013.json").write_bytes(b"g2")
    errores = comprobar_integridad(tmp_path, casos, geometrias=geometrias, campo=campo)
    assert len(errores) == 1
    assert errores[0].startswith("geometrias ha cambiado desde validacion-v2")
    assert str(tmp_path) not in errores[0]
    # Sin partes, la firma de siempre: solo casos.json.
    assert comprobar_integridad(tmp_path, casos) == []
