"""A small difference descriptor for visual copy candidates only."""

from tempfile import TemporaryDirectory

from .errors import PoolError


def differences(image):
    from PIL import Image, ImageOps

    thumbnail = (
        ImageOps.exif_transpose(image)
        .convert("L")
        .resize((9, 8), Image.Resampling.LANCZOS)
    )
    return [
        0.125 if thumbnail.getpixel((x + 1, y)) > thumbnail.getpixel((x, y)) else -0.125
        for y in range(8)
        for x in range(8)
    ]


def analyze(data):
    from PIL import Image

    from .extended import _file

    with TemporaryDirectory() as folder:
        path = _file(data, folder, {"jpg", "jpeg", "png", "tiff"})
        with Image.open(path) as image:
            if (
                image.format not in {"JPEG", "PNG", "TIFF"}
                or image.width * image.height > 24_000_000
            ):
                raise PoolError("invalid_input", "Expected one image up to 24 MP")
            return {
                "dimension": 64,
                "vector": differences(image),
                "limitations": [
                    "First image only. Similar edge patterns can collide, especially on flat backgrounds.",
                    "A match suggests a possible copy. Confirm independently before any deduplication.",
                ],
            }
