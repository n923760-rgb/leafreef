#!/usr/bin/env python3
"""Standalone static check for image validation (LEAFREEF-004-R2-final).

Verifies, without importing fastapi/PIL, that media_upload.save_webp:
  * whitelists only jpeg/png/webp (others -> 415),
  * enforces the byte size limit (413) and the pixel dimension limit (413),
  * maps genuine image-decode failures — including Pillow's OSError for a
    truncated/corrupt image — to 415,
  * maps filesystem write failures (OSError in the save path) to 500,
  * keeps the decode and write error handling in separate blocks so a decode
    OSError is not mislabeled as a storage failure and vice versa,
  * writes atomically via a temp file + os.replace.
"""
import re
import sys
from pathlib import Path

MEDIA = Path(__file__).resolve().parent.parent / "app" / "media_upload.py"


def main() -> int:
    fails: list[str] = []
    src = MEDIA.read_text(encoding="utf-8")
    lines = src.splitlines()

    if "image.content_type not in ('image/jpeg', 'image/png', 'image/webp')" not in src:
        fails.append("content_type whitelist missing")
    if "HTTPException(413, 'حجم الصورة الأقصى 3 ميجابايت')" not in src:
        fails.append("413 size limit missing")
    if "8_000_000" not in src:
        fails.append("8M pixel dimension limit missing")

    decode_idx = None
    write_idx = None
    for i, line in enumerate(lines):
        if decode_idx is None and line.strip() == "except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):":
            decode_idx = i
        if write_idx is None and line.strip() == "except OSError:":
            write_idx = i

    if decode_idx is None:
        fails.append("decode except clause missing OSError (truncated image would not map to 415)")
    else:
        # The decode clause must be followed by the 415 raise.
        nxt = "\n".join(lines[decode_idx + 1:decode_idx + 2])
        if "415" not in nxt or "ملف الصورة غير صالح" not in nxt:
            fails.append("decode except not followed by 415 invalid-image")

    if write_idx is None:
        fails.append("write except OSError -> 500 missing")
    else:
        nxt = "\n".join(lines[write_idx + 1:write_idx + 3])
        if "500" not in nxt or "تعذر حفظ الصورة" not in nxt:
            fails.append("write except not followed by 500")

    if decode_idx is not None and write_idx is not None and decode_idx >= write_idx:
        fails.append("decode except must precede the separate write except")

    if "os.replace(tmp, target)" not in src:
        fails.append("atomic os.replace write missing")

    print(f"test_image_validation_static: {len(fails)} failures -> {'PASS' if not fails else 'FAIL ' + str(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
