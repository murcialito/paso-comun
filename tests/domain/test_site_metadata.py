import json

import pytest

from parcel_intel.domain import site_metadata as sm


def _municipalities(n: int, prefix: str = "28") -> list[sm.CoveredMunicipality]:
    return [sm.CoveredMunicipality(f"{prefix}{i:03d}", f"Pueblo {i:03d}") for i in range(n)]


@pytest.mark.parametrize(
    ("total", "text"),
    [
        (1, "un municipio"),
        (2, "dos municipios"),
        (16, "dieciséis municipios"),
        (21, "veintiún municipios"),
        (31, "treinta y un municipios"),
        (99, "noventa y nueve municipios"),
        (100, "100 municipios"),
    ],
)
def test_cardinal(total: int, text: str) -> None:
    assert sm.build_coverage(_municipalities(total)).count == text


def test_orden_sin_tildes_ni_mayusculas() -> None:
    names = ["zarza", "Ávila", "Belmonte"]
    items = [sm.CoveredMunicipality(f"2800{i}", n) for i, n in enumerate(names)]
    assert sm.build_coverage(items).listing == "Ávila, Belmonte y zarza"


def test_marcadores_sin_sustituir_fallan() -> None:
    data = sm.SiteMetadataInput(
        municipalities=(sm.CoveredMunicipality("28001", "Raro {lista}"),),
        pages=(),
        index_html=f"<head>{sm.BLOCK_START}{sm.BLOCK_END}</head>",
    )
    with pytest.raises(sm.InvalidSiteMetadataError):
        sm.render_site_metadata(data)


def test_nombre_hostil_no_rompe_el_jsonld_ni_el_html() -> None:
    name = 'A "B" </script> & C'
    block = sm.render_metadata_block(sm.build_coverage([sm.CoveredMunicipality("28001", name)]))
    assert block.count("</script>") == 1
    body = block.split('<script type="application/ld+json">\n')[1].split("\n</script>")[0]
    assert json.loads(body)["@graph"][1]["spatialCoverage"][0]["name"] == name


def test_huella_de_la_marca_vigente() -> None:
    assert sm.compute_text_hash() == sm.SITE_METADATA_TEXT_VALIDATION_HASH
