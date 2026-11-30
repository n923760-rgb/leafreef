#!/usr/bin/env python3
"""pytest-discoverable static check for image validation controls.

Verifies, without importing fastapi/PIL, that media_upload.staged_webp:
  * whitelists only jpeg/png/webp (others -> 415),
  * enforces the byte size limit (413) and the pixel dimension limit (413),
  * maps genuine image-decode failures — including Pillow's OSError for a
    truncated/corrupt image — to 415,
  * maps filesystem write failures (OSError in the save path) to 500,
  * keeps the decode and write error handling in separate blocks,
and that the write itself (app/media_paths.py) is descriptor-relative and atomic:
  * O_NOFOLLOW on the leaf and on every directory component,
  * a temporary file in the media directory published with os.link(dir_fd),
  * fsync of the file and the directory, and temp cleanup on failure.

The atomic-write assertions moved from media_upload.py to media_paths.py when the
write became descriptor-relative; they are stricter than the old text check.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "app" / "media_upload.py"
PATHS = ROOT / "app" / "media_paths.py"


def _upload_checks() -> list[str]:
    fails: list[str] = []
    src = MEDIA.read_text(encoding="utf-8")
    lines = src.splitlines()

    if "image.content_type not in CONTENT_TYPE_FORMATS" not in src:
        fails.append("content_type whitelist missing")
    if "'image/jpeg': 'JPEG'" not in src or "'image/png': 'PNG'" not in src or "'image/webp': 'WEBP'" not in src:
        fails.append("one-to-one MIME-to-format mapping missing")
    if "HTTPException(413, 'حجم الصورة الأقصى 3 ميجابايت')" not in src:
        fails.append("413 size limit missing")
    if "8_000_000" not in src:
        fails.append("8M pixel dimension limit missing")

    decode_idx = None
    write_idx = None
    for i, line in enumerate(lines):
        if decode_idx is None and line.strip() == "except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):":
            decode_idx = i
        if write_idx is None and line.strip() == "except OSError:" and decode_idx is not None:
            write_idx = i

    if decode_idx is None:
        fails.append("decode except clause missing OSError (truncated image would not map to 415)")
    else:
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

    if "media_paths.staged_write(" not in src or "storage.enter_context(" not in src:
        fails.append("upload must retain the shared publishing context through the DB update")
    if "source.format != CONTENT_TYPE_FORMATS[image.content_type]" not in src:
        fails.append("decoded image format is not matched one-to-one against the declared MIME")
    if "retain=database.commit_outcome_is_unknown" not in src:
        fails.append("upload does not retain media on an unknown commit outcome")
    paths = PATHS.read_text(encoding="utf-8")
    if "with media_root(directory, create=True) as dir_fd:" not in paths:
        fails.append("upload does not open a symlink-free media root")
    if "_publish(directory, dir_fd, filename, writer, replace=False)" not in paths:
        fails.append("upload does not use descriptor-relative no-clobber publication")

    return fails


def _atomic_write_checks() -> list[str]:
    fails: list[str] = []
    src = PATHS.read_text(encoding="utf-8")
    if "os.O_NOFOLLOW" not in src and "O_NOFOLLOW" not in src:
        fails.append("O_NOFOLLOW missing from the media path guard")
    if "os.replace(temp_name, filename, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)" not in src:
        fails.append("descriptor-relative os.replace publish missing")
    if "os.link(temp_name, filename, src_dir_fd=dir_fd, dst_dir_fd=dir_fd," not in src:
        fails.append("descriptor-relative no-clobber publish missing")
    if "_remove_published(dir_fd, filename, identity, backup=backup)" not in src:
        fails.append("published-file rollback missing")
    if "os.fsync(handle.fileno())" not in src:
        fails.append("file fsync missing before publish")
    if "os.fsync(dir_fd)" not in src:
        fails.append("directory fsync missing after publish")
    if "_remove_temp(dir_fd, temp_name)" not in src or "os.unlink(name, dir_fd=dir_fd)" not in src:
        fails.append("temp-file cleanup on failure missing")
    if "os.O_EXCL" not in src:
        fails.append("temp file is not created exclusively")
    return fails


def _checks() -> list[str]:
    return _upload_checks() + _atomic_write_checks()


def test_image_validation_decode_vs_write_errors():
    fails = _upload_checks()
    assert not fails, fails


def test_atomic_write_is_descriptor_relative():
    fails = _atomic_write_checks()
    assert not fails, fails


def main() -> int:
    fails = _checks()
    print(f"test_image_validation_static: {len(fails)} failures -> {'PASS' if not fails else 'FAIL ' + str(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
