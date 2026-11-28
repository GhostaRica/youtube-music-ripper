import io
import tempfile
import requests
from PIL import Image

def download_thumbnail(thumbnail_url: str) -> str:
    """Downloads a thumbnail, crops it to a square and saves it as a JPEG. Returns the file path."""
    response = requests.get(thumbnail_url, timeout=15)
    if not response.ok:
        raise Exception(f"Failed to download thumbnail: {response.status_code}")

    # Decode from memory: the URL's extension (often with a ?query) says nothing reliable
    # about the format, and YouTube serves jpg, webp and png.
    with Image.open(io.BytesIO(response.content)) as img:
        square = crop_to_square(img).convert("RGB")

    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp_file:
        square.save(tmp_file, format="JPEG", quality=95)
        return tmp_file.name

def crop_to_square(img: Image.Image) -> Image.Image:
    width, height = img.size
    min_dim = min(width, height)
    left = (width - min_dim) // 2
    top = (height - min_dim) // 2
    return img.crop((left, top, left + min_dim, top + min_dim))
