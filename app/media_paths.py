"""Media path confinement shared by the upload (write) and serve (read) paths.

Resolves a media file path while rejecting symlinks and any path that escapes
the media root. Kept dependency-free so it can be unit-tested with the standard
library alone.
"""
from pathlib import Path


class MediaPathError(Exception):
    """Raised when a media path is unsafe (symlink component or escape)."""


def safe_media_path(directory: Path, filename: str) -> Path:
    """Return the resolved media file path, or raise MediaPathError.

    Rejects:
      * a symlink at the media root itself (would redirect every read/write),
      * a symlink at the media file (would follow to an arbitrary target),
      * any path whose resolved parent is not the resolved media root.
    """
    if directory.is_symlink():
        raise MediaPathError(f"media root is a symlink: {directory}")
    root = directory.resolve()
    leaf = directory / filename
    if leaf.is_symlink():
        raise MediaPathError(f"media file is a symlink: {leaf}")
    target = leaf.resolve()
    if target.parent != root:
        raise MediaPathError(f"media path escapes root: {target}")
    return target
