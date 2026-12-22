"""Historia #393 — paquete de evidencia por candidato para el backoffice (ADR 0080).

Un test por criterio sobre la fixture SINTÉTICA `tests/fixtures/backoffice/` (cuatro candidatos
de 28043, ver su `generar.py`). Todas las opciones del comando apuntan a la fixture o a
`tmp_path` (lección de #315). CA15 es `pendiente-local`: lo pasa el fundador con sus datos.
"""

import argparse
import json
import re
import shutil
from pathlib import Path

import pytest

from parcel_intel.adapters.cut_candidate_files import GeoJsonCutCandidateReader
from parcel_intel.adapters.cut_candidate_files.geojson_writer import report_to_geojson_text
from parcel_intel.adapters.published_layers.projection import to_lonlat
from parcel_intel.application import list_candidate_reviews
from parcel_intel.application.list_candidate_reviews import MunicipalReviewListing, ReviewPriority
from parcel_intel.cli import main as cli
from parcel_intel.domain.candidate_review import (
    CandidateReviewSet,
    candidate_fingerprint,
    reconcile,
)
from parcel_intel.domain.evidence_package import (
    CATASTRO_NOTICE,
    CATASTRO_WMS_DATES,
    CATASTRO_WMS_URL,
    DISCREPANCIES_DO_NOT_MATCH,
    NO_DISCREPANCY_REPORT,
    NO_LAYER,
    NO_PUBLISHED_LAYERS,
    RENOVATION_SHEETS_PENDING,
    ROAD_PARCEL_HISTORY,
    ZONE_OMITTED,
    package_document_problems,
)
from parcel_intel.domain.network_priority import review_queue_key
from parcel_intel.domain.parcel_identifiers import CADASTRAL_REFERENCE_RE
from parcel_intel.domain.published_comparison import NOT_IN_MANIFEST
from tests.fixtures.backoffice import generar
from tests.fixtures.backoffice.ayudantes import (
    FIXTURE,
    REPO,
    FakeLegalWidths,
    digests,
    legal_width_match,
    load,
    package_files,
    run,
    use_case,
)

pytestmark = pytest.mark.acceptance

INE = generar.INE
X0, Y0 = generar.X0, generar.Y0
IGN_SERVER = "https://www.ign.es/wms/pnoa-historico"
IDEM_SERVER = "https://idem.comunidad.madrid/"


def _packages(tmp_path: Path) -> Path:
    return tmp_path / "paquetes" / INE


def _ids() -> dict[str, str]:
    return {role: c.candidate_id for role, c in generar.candidates().items()}


def _generated(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> Path:
    code, out, err = run(capsys, tmp_path)
    assert code == 0, err
    assert f"{INE}: 4 paquetes -> " in out
    return _packages(tmp_path)


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for key, item in value.items() for s in [key, *_strings(item)]]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    return []


def _provenances(value: object) -> list[dict[str, object]]:
    found: list[dict[str, object]] = []
    if isinstance(value, dict):
        if {"fuente", "url", "fecha_descarga", "licencia", "redistribucion"} <= set(value):
            found.append(value)
        for item in value.values():
            found += _provenances(item)
    elif isinstance(value, list):
        for item in value:
            found += _provenances(item)
    return found


def test_ca1_un_fichero_por_candidato_con_todos_los_bloques(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA1. Dado un municipio con candidatos cuando se genera el paquete entonces hay un fichero
    por `candidate_id` con: geometría del tramo y de las capas propias (vía pecuaria con su
    anchura legal, camino actual, discrepancia, parcelas de camino y su historia solo en forma
    transformada), señales y medición, convergencia, prioridad y huella actual
    (`candidate_sha256`)."""
    directory = _generated(capsys, tmp_path)
    ids = _ids()
    assert set(package_files(directory)) == {f"{i}.json" for i in ids.values()} | {"indice.json"}
    for candidate_id in ids.values():
        document = load(directory / f"{candidate_id}.json")
        assert document["candidate_id"] == candidate_id
        tramo = document["tramo"]
        assert isinstance(tramo, dict) and tramo["geometria"]
        capas = document["capas"]
        assert isinstance(capas, dict)
        assert set(capas) == {"vias_pecuarias", "camino_actual", "camino_asfaltado"}
        for layer in capas.values():
            assert layer["estado"] == "con_datos"
        discrepancias = document["discrepancias"]
        assert isinstance(discrepancias, dict) and discrepancias["estado"] == "con_datos"
        parcelas = document["parcelas_camino"]
        assert isinstance(parcelas, dict)
        assert parcelas["historia"] == {"estado": "sin_datos", "motivo": ROAD_PARCEL_HISTORY}
        assert document["senales"] and document["evidencia"]
        for block in ("medicion", "convergencia", "imagenes"):
            value = document[block]
            assert isinstance(value, dict) and value["estado"] == "con_datos", block
        assert isinstance(document["candidate_sha256"], str)
        assert document["hojas_renovacion"] == {
            "estado": "sin_datos",
            "motivo": RENOVATION_SHEETS_PENDING,
        }
    # Prioridad: calculada en tres y «sin datos» con su motivo en el que no consta.
    assert load(directory / f"{ids['simple']}.json")["prioridad"]["puntuacion"] == 3  # type: ignore[index]
    assert load(directory / f"{ids['sin_prioridad']}.json")["prioridad"] == {
        "estado": "sin_datos",
        "motivo": "no consta en el informe de prioridad",
    }
    # Vía pecuaria con su anchura legal (asociación casada de #283 sobre el CD_VP del tramo).
    out = tmp_path / "con_anchura"
    results = use_case(
        tmp_path, legal_widths=FakeLegalWidths([legal_width_match("VP-BO-1")]), salida=out
    ).execute([INE], ())
    assert results[0].outcome == "escrito"
    document = load(out / INE / f"{ids['dos_partes']}.json")
    vias = document["capas"]["vias_pecuarias"]["elementos"]  # type: ignore[index]
    widths = {e["nombre"]: e["anchura_legal"] for e in vias}
    casada = widths["Vereda sintética de dos partes"]
    assert casada["estado"] == "con_datos" and casada["resultado"] == "casada"
    assert re.search(r"m según la orden BOE-A-\d{4}-\d+", casada["texto"])
    assert widths["Vereda sintética en U"] == {
        "estado": "sin_datos",
        "motivo": "sin orden de clasificación localizada",
    }


def test_ca2_imagenes_como_enlaces_sin_copias_ni_titularidad(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA2. Las imágenes van como enlaces a los WMS oficiales (IGN, Catastro con fecha) con
    atribución; el paquete no aloja copias ni lleva datos de titularidad ni referencias
    catastrales."""
    directory = _generated(capsys, tmp_path)
    for name, data in package_files(directory).items():
        text = data.decode("utf-8")
        assert "base64" not in text and "data:image" not in text
        assert CADASTRAL_REFERENCE_RE.search(text) is None, name
        assert "titular" not in text.casefold() and "propietari" not in text.casefold()
        assert not package_document_problems(
            json.loads(text), "indice" if name == "indice.json" else "paquete"
        )
        if name == "indice.json":
            continue
        document = json.loads(text)
        for window in document["imagenes"]["ventanas"]:
            assert window["imagenes"]
            for image in window["imagenes"]:
                assert image["url"].startswith((IGN_SERVER, IDEM_SERVER))
                assert image["atribucion"].startswith("Obra derivada de")
        wms = document["parcelas_camino"]["wms"]
        assert [w["fecha"] for w in wms] == [None, *(d.isoformat() for d in CATASTRO_WMS_DATES)]
        for link in wms:
            assert link["url"].startswith(CATASTRO_WMS_URL + "?")
            if link["fecha"] is None:
                assert "TIME=" not in link["url"]
            else:
                assert link["url"].endswith(f"&TIME={link['fecha']}")
        assert document["parcelas_camino"]["cita"].startswith("Dirección General del Catastro")
        assert document["parcelas_camino"]["aviso"] == CATASTRO_NOTICE


def test_ca3_lo_que_deriva_de_catastro_lleva_cita_y_procedencia(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA3. Cada elemento lleva la cita «Dirección General del Catastro, fecha de acceso» cuando
    deriva de Catastro, y su procedencia."""
    directory = _generated(capsys, tmp_path)
    catastro = 0
    for name, data in package_files(directory).items():
        if name == "indice.json":
            continue
        document = json.loads(data)
        assert document["tramo"]["procedencia"]
        for signal in document["senales"]:
            assert signal["procedencia"]
        for key, layer in document["capas"].items():
            assert layer["procedencia"], key
        for provenance in _provenances(document):
            if str(provenance["fuente"]).startswith("catastro"):
                catastro += 1
                assert provenance["cita"] == "Dirección General del Catastro, 26/11/2026"
                assert provenance["aviso"] == CATASTRO_NOTICE
            else:
                assert "cita" not in provenance and "aviso" not in provenance
    assert catastro >= 5  # la señal de los cuatro y el tramo del de Catastro


def test_ca4_fuente_ausente_sin_datos_y_todo_o_nada(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA4. Una fuente ausente se declara «sin datos» con motivo; nunca se rellena. Todo o nada
    por municipio; reproducible byte a byte."""
    empty = tmp_path / "vacio"
    empty.mkdir()
    code, out, err = run(
        capsys,
        tmp_path,
        discrepancias=empty,
        capas=empty,
        comparacion=empty,
        prioridad=empty,
        medicion=empty / "medicion.json",
        publicado=empty,
    )
    assert code == 0, err
    ids = _ids()
    for candidate_id in ids.values():
        document = load(_packages(tmp_path) / f"{candidate_id}.json")
        assert document["discrepancias"] == {"estado": "sin_datos", "motivo": NO_DISCREPANCY_REPORT}
        capas = document["capas"]
        assert isinstance(capas, dict)
        for key in ("vias_pecuarias", "camino_actual", "camino_asfaltado"):
            assert capas[key] == {"estado": "sin_datos", "motivo": NO_LAYER.format(fuente=key)}
        assert document["prioridad"] == {
            "estado": "sin_datos",
            "motivo": "sin fichero de prioridad",
        }
        assert document["conexiones"] == {"estado": "sin_datos", "motivo": NO_PUBLISHED_LAYERS}
        for block in ("imagenes", "desaparicion"):
            value = document[block]
            assert isinstance(value, dict) and value["estado"] == "sin_datos"
            assert value["motivo"].startswith("sin manifiesto de imágenes de comparación")
        medicion = document["medicion"]
        assert isinstance(medicion, dict) and medicion["estado"] == "sin_datos"
        assert medicion["motivo"].startswith("informe de medición no disponible: ")
        convergencia = document["convergencia"]
        assert isinstance(convergencia, dict) and convergencia["estado"] == "sin_datos"
    # Un candidato cuyos registros base no están en el informe: «sin datos», no se inventa.
    other = tmp_path / "otro"
    (other / "interno").mkdir(parents=True)
    report = generar.discrepancy_report()
    from dataclasses import replace

    from parcel_intel.adapters.discrepancy_files.geojson_writer import report_to_geojson_text as t

    trimmed = replace(report, records=report.records[1:])
    (other / "interno" / f"{INE}.geojson").write_text(t(trimmed), encoding="utf-8")
    code, _, err = run(capsys, tmp_path, discrepancias=other / "interno", salida=tmp_path / "s2")
    assert code == 0, err
    missing = next(
        c
        for c in generar.candidates().values()
        if c.discrepancy_ids[0] == report.records[0].record_id
    )
    document = load(tmp_path / "s2" / INE / f"{missing.candidate_id}.json")
    assert document["discrepancias"] == {
        "estado": "sin_datos",
        "motivo": DISCREPANCIES_DO_NOT_MATCH,
    }
    # Todo o nada: un fichero roto (prioridad) hace fallar el municipio y no escribe nada.
    broken = tmp_path / "rota"
    broken.mkdir()
    (broken / f"{INE}.json").write_text("{no es json", encoding="utf-8")
    code, out, err = run(capsys, tmp_path, prioridad=broken, salida=tmp_path / "s3")
    assert code == 1
    assert f"FALLO {INE}: " in err
    assert not (tmp_path / "s3" / INE).exists()
    # Reproducible byte a byte.
    first = digests(_packages(tmp_path))
    code, _, _ = run(
        capsys,
        tmp_path,
        discrepancias=empty,
        capas=empty,
        comparacion=empty,
        prioridad=empty,
        medicion=empty / "medicion.json",
        publicado=empty,
    )
    assert code == 0 and digests(_packages(tmp_path)) == first


def test_ca5_rechaza_claves_fuera_de_lista_y_lo_que_parece_titularidad(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA5. Un test rechaza el paquete si contiene una clave fuera de lista blanca o algo que
    parezca titularidad."""
    directory = _generated(capsys, tmp_path)
    ids = _ids()
    good = load(directory / f"{ids['simple']}.json")
    assert package_document_problems(good, "paquete") == ()
    secrets = {
        "titular": "Fulanita De Tal Sintética",
        "ref14": "28043A00109101",
        "ref20": "28043A001091010000AB",
        "nif": "12345678Z",
        "refcat": "https://example.invalid/x?refcat=SECRETO",
        "palabra": "el propietario sintético",
    }
    hostile = json.loads(json.dumps(good))
    hostile["titular"] = secrets["titular"]
    hostile["tramo"]["fuente"] = secrets["ref14"]
    hostile["discrepancias"]["registros"][0]["descripcion"] = secrets["ref20"]
    hostile["senales"][0]["senal"] = secrets["nif"]
    hostile["parcelas_camino"]["wms"][0]["url"] = secrets["refcat"]
    hostile["prioridad"]["descripcion"] = secrets["palabra"]
    problems = package_document_problems(hostile, "paquete")
    expected = {
        "titular: clave fuera de la lista blanca",
        "tramo.fuente: tiene la forma de una referencia catastral",
        "discrepancias.registros[0].descripcion: tiene la forma de una referencia catastral",
        "senales[0].senal: tiene la forma de un DNI, NIE o NIF",
        "parcelas_camino.wms[0].url: lleva un localizador de parcela",
        "prioridad.descripcion: lleva una palabra vetada",
    }
    assert expected <= set(problems)
    joined = "\n".join(problems)
    for value in secrets.values():
        assert value not in joined
    for secret in ("Fulanita", "SECRETO", "12345678Z", "28043A00109101"):
        assert secret not in joined
    # Y por el comando: un candidato con un texto hostil no escribe nada del municipio.
    found = generar.candidates()
    from dataclasses import replace

    from parcel_intel.domain.discrepancy import Measurement

    simple = found["simple"]
    found["simple"] = replace(
        simple, evidence=(*simple.evidence, Measurement("titular_de_la_finca", 1.0, "m"))
    )
    entrada = tmp_path / "candidatos_hostiles"
    entrada.mkdir()
    (entrada / f"{INE}.geojson").write_text(
        report_to_geojson_text(generar.report(found)), encoding="utf-8"
    )
    code, out, err = run(capsys, tmp_path, entrada=entrada, salida=tmp_path / "hostil")
    assert code == 1
    assert "lleva una palabra vetada" in err and "titular_de_la_finca" not in err
    assert not (tmp_path / "hostil" / INE).exists()


def test_ca6_nada_se_escribe_en_site(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA6. Nada se escribe en `site/`."""
    site = REPO / "site"
    before = {p: p.stat().st_mtime_ns for p in site.rglob("*")}
    _generated(capsys, tmp_path)
    after = {p: p.stat().st_mtime_ns for p in site.rglob("*")}
    assert after == before
    written = {p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file()}
    assert all(p.parts[0] == "paquetes" for p in written)
    with pytest.raises(ValueError, match="nunca bajo site/"):
        from parcel_intel.adapters.evidence_packages import JsonEvidencePackageSink

        JsonEvidencePackageSink(REPO / "site" / "datos" / "backoffice")


def _write_reviews(curated: Path) -> list[str]:
    """Revisiones de dos personas (una aprobada y una rechazada) con cadenas centinela."""
    found = generar.candidates()
    simple, catastro = found["simple"], found["catastro"]
    secrets = ["ana-sintetica", "luis-sintetico", "Nota centinela 4471", "Motivo centinela 9902"]
    reviews = curated / INE / "revisiones"
    reviews.mkdir(parents=True)
    (reviews / "ana-sintetica.json").write_text(
        json.dumps(
            {
                "municipio": INE,
                "revisiones": [
                    {
                        "candidate_id": simple.candidate_id,
                        "review": "aprobado",
                        "reviewed_at": "2026-11-29T10:00:00+01:00",
                        "candidate_sha256": candidate_fingerprint(simple),
                        "review_note": secrets[2],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (reviews / "luis-sintetico.json").write_text(
        json.dumps(
            {
                "municipio": INE,
                "revisiones": [
                    {
                        "candidate_id": catastro.candidate_id,
                        "review": "rechazado",
                        "reviewed_at": "2026-11-29T11:00:00+01:00",
                        "review_note": secrets[3],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (curated / INE / "revision.json").write_text(
        json.dumps(
            {
                "municipio": INE,
                "revisiones": [
                    {
                        "candidate_id": simple.candidate_id,
                        "review": "aprobado",
                        "reviewed_by": "ana-sintetica",
                        "reviewed_at": "2026-11-29T10:00:00+01:00",
                        "candidate_sha256": candidate_fingerprint(simple),
                        "review_note": secrets[2],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (curated / "revisoras.json").write_text(
        json.dumps({"revisoras": secrets[:2], "vigente_desde": "2026-11-29"}), encoding="utf-8"
    )
    return secrets


def test_ca7_revision_ciega(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA7. **Revisión ciega.** Ni los paquetes ni el índice llevan estado de revisión,
    revisoras, notas, `reviewed_*`, código de inventario ni nada leído de `revision.json` o
    `revisiones/`. Test: con revisiones de dos personas en `curated/` (una aprobada y una
    rechazada) los ficheros son byte a byte los mismos que sin ellas, y ninguna cadena de las
    revisiones aparece en la salida."""
    without = tmp_path / "sin"
    code, _, err = run(capsys, tmp_path, curated=tmp_path / "curated_vacio", salida=without)
    assert code == 0, err
    curated = tmp_path / "curated_con_revisiones"
    secrets = _write_reviews(curated)
    with_reviews = tmp_path / "con"
    code, _, err = run(capsys, tmp_path, curated=curated, salida=with_reviews)
    assert code == 0, err
    assert package_files(with_reviews / INE) == package_files(without / INE)
    for data in package_files(with_reviews / INE).values():
        text = data.decode("utf-8")
        for secret in secrets:
            assert secret not in text
        # #840 (ADR 0158): las claves `aprobado`/`rechazado` de `nota_propuesta` son el nombre de
        # la decisión a la que se propone cada texto, no un estado de revisión; sus textos sí se
        # revisan.
        document = json.loads(text)
        proposal = document.pop("nota_propuesta", {})
        scanned = json.dumps(document, ensure_ascii=False) + " ".join(proposal.values())
        for word in ("reviewed_", "revisora", "aprobado", "rechazado", "inventario", "COL-"):
            assert word not in scanned


def test_ca8_huella_es_candidate_fingerprint(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA8. **Huella.** `candidate_sha256` de cada paquete y de su entrada del índice es
    exactamente `candidate_fingerprint(candidate)` (ADR 0047). Test con el fichero de
    candidatos de la fixture: se recalcula y se compara; y un candidato cuya señal cambia en el
    fichero da otra huella en el paquete regenerado."""
    directory = _generated(capsys, tmp_path)
    report = GeoJsonCutCandidateReader(FIXTURE / "candidatos").get_report(INE)
    assert report is not None
    index = load(directory / "indice.json")["candidatos"]
    assert isinstance(index, list)
    by_id = {entry["candidate_id"]: entry["candidate_sha256"] for entry in index}
    for candidate in report.candidates:
        expected = candidate_fingerprint(candidate)
        assert load(directory / f"{candidate.candidate_id}.json")["candidate_sha256"] == expected
        assert by_id[candidate.candidate_id] == expected
    found = generar.candidates()
    from dataclasses import replace

    simple = found["simple"]
    found["simple"] = replace(simple, signals=(replace(simple.signals[0], support_fraction=0.5),))
    entrada = tmp_path / "otra_senal"
    entrada.mkdir()
    (entrada / f"{INE}.geojson").write_text(
        report_to_geojson_text(generar.report(found)), encoding="utf-8"
    )
    code, _, err = run(capsys, tmp_path, entrada=entrada)
    assert code == 0, err
    regenerated = load(directory / f"{simple.candidate_id}.json")["candidate_sha256"]
    assert regenerated == candidate_fingerprint(found["simple"])
    assert regenerated != candidate_fingerprint(simple)


def test_ca9_orden_de_la_cola(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CA9. **Orden de la cola.** El índice lista los candidatos con la clave
    `review_queue_key` (prioridad calculada primero por `score` desc, luego `confidence` desc y
    `candidate_id` asc; sin prioridad calculable, al final con su motivo). Oráculo: (score 3,
    0,4, `a…`), (score 3, 0,5, `b…`), (score 0, 0,9, `c…`), (sin prioridad, 0,95, `d…`) → b,
    a, c, d. `revision-candidatos --prioridad` imprime el mismo orden que antes (sus tests de
    #215 pasan sin tocarlos) porque usa la misma función."""
    oracle = [(3, 0.4, "a" * 16), (3, 0.5, "b" * 16), (0, 0.9, "c" * 16), (None, 0.95, "d" * 16)]
    ordered = sorted(oracle, key=lambda item: review_queue_key(*item))
    assert [item[2][0] for item in ordered] == ["b", "a", "c", "d"]
    directory = _generated(capsys, tmp_path)
    ids = _ids()
    index = load(directory / "indice.json")["candidatos"]
    assert isinstance(index, list)
    assert [e["candidate_id"] for e in index] == [
        ids["simple"],
        ids["dos_partes"],
        ids["catastro"],
        ids["sin_prioridad"],
    ]
    assert index[-1]["puntuacion"] is None
    assert index[-1]["sin_prioridad"] == "no consta en el informe de prioridad"
    # `revision-candidatos` ordena con la misma función.
    calls: list[tuple[int | None, float, str]] = []

    def spy(score: int | None, confidence: float, candidate_id: str) -> tuple[int, int, float, str]:
        calls.append((score, confidence, candidate_id))
        return review_queue_key(score, confidence, candidate_id)

    monkeypatch.setattr(list_candidate_reviews, "review_queue_key", spy)
    report = generar.report()
    listing = MunicipalReviewListing(
        INE,
        "listado",
        state=reconcile(report, CandidateReviewSet(())),
        priorities={c.candidate_id: ReviewPriority(None, "sin fichero") for c in report.candidates},
    )
    assert len(listing.ranked_candidates) == 4 and len(calls) == 4


def test_ca10_candidato_con_sujeto_de_catastro(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA10. **Candidato con sujeto de Catastro.** Para un candidato cuyo trazado A es
    `catastro_vt`: el tramo sale (es el candidato, obra transformada según #319), lleva la cita y
    el aviso de Catastro, la zona de sus discrepancias sale `null` con `zona_omitida` y `capas` no
    tiene ninguna clave de Catastro. Ningún paquete lleva la geometría de una parcela ni el
    `trail_id` de ningún trazado."""
    directory = _generated(capsys, tmp_path)
    catastro = generar.candidates()["catastro"]
    document = load(directory / f"{catastro.candidate_id}.json")
    tramo = document["tramo"]
    assert isinstance(tramo, dict)
    assert tramo["geometria"] == {
        "type": "LineString",
        "coordinates": to_lonlat(catastro.stretch.lines[0]),
    }
    assert tramo["procedencia"]["cita"] == "Dirección General del Catastro, 26/11/2026"
    assert tramo["procedencia"]["aviso"] == CATASTRO_NOTICE
    for record in document["discrepancias"]["registros"]:  # type: ignore[index]
        assert record["zona"] is None and record["zona_omitida"] == ZONE_OMITTED
    capas = document["capas"]
    assert isinstance(capas, dict)
    assert set(capas) == {"vias_pecuarias", "camino_actual", "camino_asfaltado"}
    parcel_ring = generar._ring(generar._band(1000, -5, 125))
    parcel_lonlat = to_lonlat(tuple((x, y) for x, y in parcel_ring))
    trail_ids = [
        generar.CATASTRO_TRAIL_ID,
        generar.CATASTRO_LAYER_TRAIL_ID,
        "VP-BO-",
        "IGN-BO-",
        *generar.RECORD_IDS.values(),
    ]
    for data in package_files(directory).values():
        text = data.decode("utf-8")
        for trail_id in trail_ids:
            assert trail_id not in text
        for point in parcel_lonlat:
            assert json.dumps(point, separators=(",", ":")) not in text
        assert "catastro_caminos" not in text


def _parts(geometry: dict[str, object]) -> list[object]:
    coordinates = geometry["coordinates"]
    assert isinstance(coordinates, list)
    return coordinates


def test_ca11_caso_no_trivial_multiparte(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA11. **Caso no trivial (lección 0001-0002).** Un tramo de dos partes sale como
    `MultiLineString`; una vía pecuaria que entra y sale de la ventana sale recortada en varias
    partes (`MultiPolygon`) y una línea del IGN en varias (`MultiLineString`); un elemento que
    no toca la ventana no sale. Test con geometrías sintéticas y la salida en EPSG:4326
    comprobada contra `to_lonlat`."""
    directory = _generated(capsys, tmp_path)
    candidate = generar.candidates()["dos_partes"]
    document = load(directory / f"{candidate.candidate_id}.json")
    assert document["tramo"]["geometria"] == {  # type: ignore[index]
        "type": "MultiLineString",
        "coordinates": [to_lonlat(line) for line in candidate.stretch.lines],
    }
    capas = document["capas"]
    assert isinstance(capas, dict)
    vias = {e["nombre"]: e["geometria"] for e in capas["vias_pecuarias"]["elementos"]}
    assert "Vereda sintética lejana" not in vias
    u_shape = vias["Vereda sintética en U"]
    assert u_shape["type"] == "MultiPolygon" and len(_parts(u_shape)) == 2
    # Cada brazo, recortado a y de -200 a 200 (la ventana), comparado contra `to_lonlat`.
    expected_arms = {
        frozenset(
            tuple(p)
            for p in to_lonlat(
                ((X0 + x0, Y0 - 200), (X0 + x1, Y0 - 200), (X0 + x1, Y0 + 200), (X0 + x0, Y0 + 200))
            )
        )
        for x0, x1 in ((250, 270), (340, 360))
    }
    arms = {frozenset(tuple(p) for p in part[0]) for part in _parts(u_shape)}  # type: ignore[index]
    assert arms == expected_arms
    lines = capas["camino_actual"]["elementos"]
    assert len(lines) == 1
    zigzag = lines[0]["geometria"]
    assert zigzag["type"] == "MultiLineString"
    expected = [
        to_lonlat(((X0 - 200, Y0 + 50), (X0, Y0 + 50), (X0, Y0 + 200))),
        to_lonlat(((X0 + 200, Y0 + 200), (X0 + 200, Y0 + 50), (X0 + 300, Y0 + 50))),
    ]
    assert zigzag["coordinates"] == expected
    # Un candidato lejos de la U y del zigzag no los lleva.
    far = load(directory / f"{generar.candidates()['simple'].candidate_id}.json")
    far_names = {e["nombre"] for e in far["capas"]["vias_pecuarias"]["elementos"]}  # type: ignore[index]
    assert far_names == {"Vereda sintética simple"}
    assert far["capas"]["camino_actual"]["elementos"] == []  # type: ignore[index]


def test_ca12_reproducible_y_sin_restos(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    """CA12. **Reproducible y sin restos.** Dos ejecuciones seguidas dan los mismos bytes
    (sha256 de cada fichero). Si un candidato desaparece del fichero de candidatos, su paquete
    viejo ya no está tras regenerar; si el municipio falla, el directorio anterior queda
    intacto byte a byte."""
    directory = _generated(capsys, tmp_path)
    first = digests(directory)
    _generated(capsys, tmp_path)
    assert digests(directory) == first
    found = generar.candidates()
    gone = found.pop("sin_prioridad")
    entrada = tmp_path / "tres"
    entrada.mkdir()
    (entrada / f"{INE}.geojson").write_text(
        report_to_geojson_text(generar.report(found)), encoding="utf-8"
    )
    code, out, err = run(capsys, tmp_path, entrada=entrada)
    assert code == 0, err
    assert f"{INE}: 3 paquetes -> " in out
    assert not (directory / f"{gone.candidate_id}.json").exists()
    assert len(package_files(directory)) == 4
    before = package_files(directory)
    broken = tmp_path / "rota"
    broken.mkdir()
    (broken / f"{INE}.json").write_text("[]", encoding="utf-8")
    code, _, err = run(capsys, tmp_path, entrada=entrada, prioridad=broken)
    assert code == 1 and f"FALLO {INE}" in err
    assert package_files(directory) == before
    assert not (tmp_path / "paquetes" / ".preparacion").exists()


@pytest.mark.parametrize("relative", [False, True])
def test_ca13_salida_en_site_sale_con_1_sin_leer_ni_escribir(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    relative: bool,
) -> None:
    """CA13. **`--salida` dentro de `site/`** (o `site/` mismo) sale con 1 sin leer nada ni
    escribir nada; un test lo prueba con `tmp_path/site/…` y con la ruta relativa
    `site/datos`."""
    monkeypatch.chdir(tmp_path)

    def no_read(*args: object, **kwargs: object) -> None:
        raise AssertionError("no debe leer nada")

    monkeypatch.setattr(cli, "build_evidence_packages_use_case", no_read)
    monkeypatch.setattr(cli, "build_historic_coverage_source", no_read)
    monkeypatch.setattr(cli, "build_municipal_layers", no_read)
    targets = [Path("site/datos"), Path("site")] if relative else [tmp_path / "site" / "paq"]
    for target in targets:
        code, out, err = run(capsys, tmp_path, salida=target)
        assert code == 1
        assert "ERROR --salida: los paquetes son internos; nunca bajo site/" in err
        assert out == ""
    assert not (tmp_path / "site").exists()


def _claude_command() -> str:
    text = (REPO / "docs" / "comandos.md").read_text(encoding="utf-8")
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith("uv run python -m parcel_intel.cli.main paquete-evidencia")
    ]
    assert lines, "CLAUDE.md no documenta paquete-evidencia"
    return lines[0]


def test_ca14_claude_md_documenta_el_comando_y_sale_con_0(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """CA14. `CLAUDE.md` documenta el comando con sus opciones; el comando de CLAUDE.md,
    ejecutado tal cual sobre las fixtures (con las rutas de la fixture), sale con 0."""
    command = _claude_command()
    documented = re.findall(r"(--[a-z-]+)", command)
    subparsers = next(
        action
        for action in cli._build_parser()._actions
        if isinstance(action, argparse._SubParsersAction)
    )
    parser_options = {
        option
        for action in subparsers.choices["paquete-evidencia"]._actions
        for option in action.option_strings
        if option.startswith("--") and option != "--help"
    }
    assert set(documented) == parser_options
    from tests.fixtures.backoffice.ayudantes import options

    paths = {key: str(value) for key, value in options(tmp_path).items()}
    argv: list[str] = []
    tokens = command.replace("[", " ").replace("]", " ").split()[5:]
    position = 0
    while position < len(tokens):
        token = tokens[position]
        if token == "--ambito" or token == "...":
            position += 1
            continue
        if token.startswith("--") and token in paths:
            argv += [token, paths[token]]
            position += 2
            continue
        if token == "--municipio":
            argv += [token, INE]
            position += 2
            continue
        position += 1
    args = cli._build_parser().parse_args(["paquete-evidencia", *argv])
    code = int(args.func(args))
    out, err = capsys.readouterr()
    assert code == 0, err
    assert f"{INE}: 4 paquetes -> " in out


def test_ca15_pendiente_local_paquetes_reales_de_colmenar() -> None:
    """CA15. [pendiente-local] El fundador genera los paquetes de Colmenar (28043) con sus datos
    reales y anota en la PR: número de paquetes, el mayor tamaño en bytes y que un enlace del
    WMS de Catastro con fecha y uno sin fecha dibujan el parcelario de la ventana (el agente no
    llega a `ovc.catastro.meh.es` desde Actions; lección de #37)."""
    pytest.skip(
        "pendiente-local: lo pasa el fundador con sus datos reales de 28043 y anota el "
        "resultado en la PR (el agente no llega a ovc.catastro.meh.es desde Actions)"
    )


def test_sin_red_el_comando_no_llama_a_ningun_servicio(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Diseño §7: sin red. La caché de vías pecuarias se lee con un `http_get` que falla si se
    llama; el resto son ficheros."""
    original = cli.build_municipal_layers

    def fail(*args: object, **kwargs: object) -> bytes:
        raise AssertionError("no debe llamarse a la red")

    monkeypatch.setattr(
        cli,
        "build_municipal_layers",
        lambda cache, offline: original(cache, offline, ign_http_get=fail, idem_http_get=fail),
    )
    code, _, err = run(capsys, tmp_path)
    assert code == 0, err
    assert NOT_IN_MANIFEST  # el módulo de imágenes se importa sin red


def test_la_fixture_versionada_es_la_que_genera_su_modulo(tmp_path: Path) -> None:
    """Lección de #295: lo versionado en `tests/fixtures/backoffice/` es lo que da `generar.py`."""
    for relative, text in generar.texts().items():
        assert (FIXTURE / relative).read_text(encoding="utf-8") == text, relative
    shutil.rmtree(tmp_path, ignore_errors=True)
