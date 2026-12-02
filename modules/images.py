"""Normalize uploaded and remote images to safe local JPEG files."""
from io import BytesIO
from pathlib import Path
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError

from config import IMAGE_DIR, UPLOAD_DIR
from modules.http import fetch_url

MAX_IMAGE_BYTES = 8 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 20_000_000


def save_image(content, folder, filename=None):
    if not content or len(content) > MAX_IMAGE_BYTES:
        raise ValueError("Images must be smaller than 8 MB.")
    try:
        with Image.open(BytesIO(content)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP", "GIF"}:
                raise ValueError("Upload a JPEG, PNG, WebP or GIF image.")
            if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                raise ValueError("Image dimensions exceed the 20-megapixel limit.")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((1800, 1800))
            filename = filename or f"{uuid.uuid4().hex}.jpg"
            path = Path(folder) / filename
            temporary = path.with_suffix(".tmp")
            image.save(temporary, format="JPEG", quality=88)
            temporary.replace(path)
            return filename
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("The uploaded file is not a valid, supported image.") from exc


def upload_image(upload):
    return save_image(upload.read(MAX_IMAGE_BYTES + 1), UPLOAD_DIR)


def cache_image(story):
    if story.get("image") or not story.get("image_url"):
        return None
    cached = story.get("cached_image")
    if cached and Path(cached).name == cached and (IMAGE_DIR / cached).is_file():
        return None
    try:
        response = fetch_url(story["image_url"], MAX_IMAGE_BYTES)
        story["cached_image"] = save_image(response.content, IMAGE_DIR, f"{story['id']}.jpg")
        story.pop("image_error", None)
        return None
    except Exception as exc:
        story["image_error"] = str(exc)
        return f"Image unavailable for '{story['title']}': {exc}"
