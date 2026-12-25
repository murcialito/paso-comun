import io
from collections.abc import Sequence

from PIL import Image, ImageDraw

from parcel_intel.ports.review_image_composer import Polyline

STROKE_WIDTH_PX = 3
_RED = (255, 0, 0)


class PillowReviewImageComposer:
    """Dibuja el trazo rojo de 3 px y reescribe el JPEG sin EXIF ni otros metadatos."""

    def compose(self, jpeg: bytes, strokes: Sequence[Polyline]) -> bytes:
        with Image.open(io.BytesIO(jpeg)) as source:
            image = source.convert("RGB")
        draw = ImageDraw.Draw(image)
        for stroke in strokes:
            points = [(float(x), float(y)) for x, y in stroke]
            if len(points) >= 2:
                draw.line(points, fill=_RED, width=STROKE_WIDTH_PX)
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=95, subsampling=0)
        return out.getvalue()
