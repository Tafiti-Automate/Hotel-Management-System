"""Bounded server-side product thumbnail encoding; never persist original uploads."""
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from io import BytesIO
import re

from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

MAX_INPUT_CHARS = 2_000_000
MAX_PIXELS = 12_000_000
MAX_THUMBNAIL_BYTES = 24_000
FORMATS = {'jpeg': 'JPEG', 'png': 'PNG', 'webp': 'WEBP'}


def make_thumbnail(value):
    if not isinstance(value, str) or len(value) > MAX_INPUT_CHARS:
        raise ValidationError('Choose an image under 1.5 MB after resizing.')
    match = re.fullmatch(r'data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)', value)
    if not match:
        raise ValidationError('Choose a JPEG, PNG or WebP product photo.')
    try:
        raw = b64decode(match[2], validate=True)
        with Image.open(BytesIO(raw)) as source:
            if source.format != FORMATS[match[1]] or source.width * source.height > MAX_PIXELS or getattr(source, 'n_frames', 1) != 1:
                raise ValidationError('Choose a single JPEG, PNG or WebP photo of up to 12 megapixels.')
            image = ImageOps.exif_transpose(source)
            image.thumbnail((320, 320), Image.Resampling.LANCZOS)
            rgba = image.convert('RGBA')
            rgb = Image.new('RGB', rgba.size, 'white')
            rgb.paste(rgba, mask=rgba.getchannel('A'))
            for size in (320, 240, 180, 120):
                rgb.thumbnail((size, size), Image.Resampling.LANCZOS)
                for quality in (85, 72, 58):
                    buffer = BytesIO()
                    rgb.save(buffer, format='JPEG', quality=quality, optimize=True)
                    data = buffer.getvalue()
                    if len(data) <= MAX_THUMBNAIL_BYTES:
                        return 'data:image/jpeg;base64,' + b64encode(data).decode('ascii')
    except (Base64Error, Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError, SyntaxError) as error:
        raise ValidationError('The selected file is not a readable product photo.') from error
    raise ValidationError('Unable to produce a compact product photo. Try another image.')
