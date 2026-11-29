"""Shared, bounded product/banner image validation and WebP conversion."""
from io import BytesIO
import os
from pathlib import Path
import uuid

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from . import media_paths


async def save_webp(image: UploadFile, directory: Path, max_bytes: int, max_side: int):
    """Return (public media URL, local file path); never expose source filenames.

    The caller still owns its domain-specific DB update and must remove the
    saved file if that update fails. Limits and transforms match legacy routes.
    """
    if image.content_type not in ('image/jpeg', 'image/png', 'image/webp'):
        raise HTTPException(415, 'اختر صورة JPG أو PNG أو WEBP')
    raw = await image.read(max_bytes + 1)
    await image.close()
    if not raw or len(raw) > max_bytes:
        raise HTTPException(413, 'حجم الصورة الأقصى 3 ميجابايت')

    target = None
    # Decode and transform: only genuine image problems become 415.
    try:
        with Image.open(BytesIO(raw)) as source:
            source.verify()
        with Image.open(BytesIO(raw)) as source:
            if source.width * source.height > 8_000_000:
                raise HTTPException(413, 'أبعاد الصورة كبيرة جدًا')
            oriented = ImageOps.exif_transpose(source)
            oriented.thumbnail((max_side, max_side))
            rgba = oriented.convert('RGBA')
            cleaned = Image.new('RGB', rgba.size, 'white')
            cleaned.paste(rgba, mask=rgba.getchannel('A'))
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(415, 'ملف الصورة غير صالح') from None

    filename = uuid.uuid4().hex + '.webp'
    try:
        target = media_paths.safe_media_path(directory, filename)
    except media_paths.MediaPathError:
        raise HTTPException(500, 'مسار الوسائط غير آمن') from None
    tmp = target.with_name(target.name + '.tmp-' + uuid.uuid4().hex)
    # Atomic write: a filesystem error here is a storage problem, not a bad image.
    try:
        directory.mkdir(parents=True, exist_ok=True)
        cleaned.save(tmp, format='WEBP', quality=85, method=4)
        os.replace(tmp, target)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise HTTPException(500, 'تعذر حفظ الصورة') from None
    return '/media/' + filename, target
