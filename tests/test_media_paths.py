#!/usr/bin/env python3
"""pytest-discoverable stdlib test for app.media_paths.safe_media_path."""
import sys
import tempfile
import shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.media_paths import safe_media_path, MediaPathError  # noqa: E402


def _checks() -> list[str]:
    fails: list[str] = []
    root = Path(tempfile.mkdtemp(prefix="mediapath-"))
    try:
        media = root / "media"
        media.mkdir()

        # 1. normal filename resolves under the media root
        p = safe_media_path(media, "a" * 32 + ".webp")
        if p != (media / ("a" * 32 + ".webp")).resolve():
            fails.append("normal path did not resolve under root")

        # 2. symlinked media root rejected
        linkroot = root / "media-link"
        linkroot.symlink_to(media)
        try:
            safe_media_path(linkroot, "b" * 32 + ".webp")
            fails.append("symlink root accepted")
        except MediaPathError:
            pass

        # 3. symlinked media file rejected (target outside media root)
        secret = root / "secret.txt"
        secret.write_text("secret", encoding="utf-8")
        linkname = media / ("c" * 32 + ".webp")
        linkname.symlink_to(secret)
        try:
            safe_media_path(media, "c" * 32 + ".webp")
            fails.append("symlink file accepted")
        except MediaPathError:
            pass

        # 4. parent traversal rejected
        try:
            safe_media_path(media, "../escape.webp")
            fails.append("parent traversal accepted")
        except MediaPathError:
            pass
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return fails


def test_media_path_symlink_and_traversal_rejection():
    fails = _checks()
    assert not fails, fails


def main() -> int:
    fails = _checks()
    print(f"test_media_paths: {len(fails)} failures -> {'PASS' if not fails else 'FAIL ' + str(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
