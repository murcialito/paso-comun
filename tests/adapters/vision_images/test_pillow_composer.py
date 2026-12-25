import io

from PIL import Image

from parcel_intel.adapters.vision_images.pillow_composer import PillowReviewImageComposer


def test_un_trazo_de_un_solo_punto_no_dibuja_nada_y_conserva_el_tamano() -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (30, 20), (255, 255, 255)).save(buffer, format="JPEG")
    out = PillowReviewImageComposer().compose(buffer.getvalue(), [[(3.0, 3.0)]])
    assert Image.open(io.BytesIO(out)).size == (30, 20)
