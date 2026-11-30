"""Shared, bounded product/banner image validation and WebP conversion."""
from contextlib import ExitStack, asynccontextmanager
from io import BytesIO
from pathlib import Path
import uuid

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from . import database, media_paths


# One-to-one declared MIME -> decoded Pillow format. A payload whose decoded
# format does not equal this entry is refused, even when both the declared MIME
# and the real format belong to the allowed set (for example a PNG sent as
# image/jpeg). The whitelist and the match use the same mapping.
CONTENT_TYPE_FORMATS = {
    'image/jpeg': 'JPEG',
    'image/png': 'PNG',
    'image/webp': 'WEBP',
}


async def save_webp(image: UploadFile, directory: Path, max_bytes: int, max_side: int):
    """Validate and save an image when no dependent DB transaction is needed."""
    async with staged_webp(image, directory, max_bytes, max_side) as result:
        return result


@asynccontextmanager
async def staged_webp(image: UploadFile, directory: Path, max_bytes: int, max_side: int):
    """Yield the public URL and file path with rollback on a failed transaction."""
    if image.content_type not in CONTENT_TYPE_FORMATS:
        raise HTTPException(415, 'اختر صورة JPG أو PNG أو WEBP')
    try:
        try:
            raw = await image.read(max_bytes + 1)
        finally:
            await image.close()
    except OSError:
        raise HTTPException(500, 'تعذر قراءة الصورة المرفوعة') from None
    if not raw or len(raw) > max_bytes:
        raise HTTPException(413, 'حجم الصورة الأقصى 3 ميجابايت')

    # Decode and transform: only genuine image problems become 415.
    try:
        with Image.open(BytesIO(raw)) as source:
            source.verify()
        with Image.open(BytesIO(raw)) as source:
            # One-to-one: the decoded format must equal the one declared by the
            # content type. This refuses a mismatched pair (PNG as image/jpeg,
            # WEBP as image/png, …) as well as any non-JPEG/PNG/WebP payload
            # (GIF/BMP/TIFF/…) before any file is published or DB row updated.
            if source.format != CONTENT_TYPE_FORMATS[image.content_type]:
                raise HTTPException(415, 'الصيغة لا تطابق نوع الملف المصرح به')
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
    with ExitStack() as storage:
        try:
            target = storage.enter_context(media_paths.staged_write(
                directory, filename,
                lambda handle: cleaned.save(handle, format='WEBP', quality=85, method=4),
                # An unconfirmed PostgreSQL commit may have applied: keep the file
                # instead of deleting one a committed row could reference.
                retain=database.commit_outcome_is_unknown,
            ))
        except media_paths.MediaPathError:
            raise HTTPException(500, 'مسار الوسائط غير آمن') from None
        except OSError:
            raise HTTPException(500, 'تعذر حفظ الصورة') from None
        # Keep the DB's failures outside the storage error mapping. ExitStack
        # passes them to staged_write for cleanup using the same directory fd.
        yield '/media/' + filename, target
