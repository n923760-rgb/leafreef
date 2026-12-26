"""Media path confinement and descriptor-relative file access.

The authoritative guard is descriptor-relative: the media root is opened by
walking every path component with ``O_NOFOLLOW | O_DIRECTORY`` from the
filesystem root, so a symlink anywhere in the chain fails with ``ELOOP`` instead
of being followed. Reads and writes then use that directory descriptor
(``dir_fd``), with ``O_NOFOLLOW`` on reads and a no-clobber hard link for upload
publication. Transaction rollback uses the publishing descriptor.

Standard library only, so the whole module is unit-testable without FastAPI.
"""
import errno
import logging
import os
import re
import stat
import uuid
from contextlib import contextmanager
from pathlib import Path

FILENAME_RE = re.compile(r"[a-f0-9]{32}\.webp\Z")
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_DIR_FLAGS = os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW
# The root anchor is only used as a dir_fd for the O_NOFOLLOW component walk, so
# an O_PATH descriptor (search permission only) is enough. This keeps the walk
# working when a confinement profile denies reading directory "/" itself.
_O_PATH = getattr(os, "O_PATH", 0)
_ROOT_FLAGS = (_O_PATH or os.O_RDONLY) | _O_DIRECTORY
# O_NONBLOCK keeps a FIFO/device planted at the media name from blocking the
# open; the entry is rejected right after because it is not a regular file.
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
# Errors that mean "a symlink or a non-directory is in the path".
_LINK_ERRORS = (errno.ELOOP, errno.ENOTDIR)


class MediaPathError(Exception):
    """Raised when a media path is unsafe (symlink component, escape, bad name)."""


def checked_filename(filename: object) -> str:
    """Return the filename when it is a plain generated media name, else raise."""
    if not isinstance(filename, str) or not FILENAME_RE.match(filename):
        raise MediaPathError("media filename is not a generated .webp name")
    return filename


def _absolute(directory) -> Path:
    path = Path(directory)
    if ".." in path.parts:
        raise MediaPathError("parent traversal in media directory")
    return path.absolute()


def _descend(parent_fd: int, name: str, create: bool) -> int:
    """Open ``name`` below ``parent_fd`` without following symlinks."""
    try:
        child = os.open(name, _DIR_FLAGS, dir_fd=parent_fd)
    except FileNotFoundError:
        if not create:
            raise MediaPathError(f"media directory is missing: {name}") from None
        try:
            os.mkdir(name, 0o755, dir_fd=parent_fd)
        except FileExistsError:
            pass
        child = os.open(name, _DIR_FLAGS, dir_fd=parent_fd)
    except OSError as error:
        if error.errno in _LINK_ERRORS:
            raise MediaPathError(f"symlink or non-directory in media path: {name}") from None
        raise
    os.close(parent_fd)
    return child


def open_media_dir(directory, *, create: bool = False) -> int:
    """Return an ``O_DIRECTORY`` descriptor for ``directory``, rejecting symlinks.

    Every component from the filesystem root down is opened relative to its
    parent, so no ancestor symlink is ever traversed.
    """
    if not (_O_DIRECTORY and _O_NOFOLLOW):
        raise MediaPathError("descriptor-relative media access is unsupported")
    path = _absolute(directory)
    parts = path.parts[1:]
    fd = os.open(os.sep, _ROOT_FLAGS)
    try:
        for part in parts:
            fd = _descend(fd, part, create)
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def media_root(directory, *, create: bool = False):
    """Context manager over a symlink-free media root descriptor."""
    fd = open_media_dir(directory, create=create)
    try:
        yield fd
    finally:
        os.close(fd)


def ensure_media_root(directory) -> Path:
    """Create the media root if needed and prove no component is a symlink."""
    with media_root(directory, create=True):
        pass
    return _absolute(directory)


def safe_media_path(directory, filename) -> Path:
    """Return the media file path, or raise :class:`MediaPathError`.

    Rejects a symlink at any ancestor directory (including the root), a symlink
    at the media file, a filename that is not a generated ``.webp`` name, and
    any path that would resolve outside the media root.
    """
    checked_filename(filename)
    root = _absolute(directory)
    with media_root(root) as fd:
        try:
            info = os.stat(filename, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if stat.S_ISLNK(info.st_mode):
                raise MediaPathError("media file is a symlink")
    return root / filename


def read_media_bytes(directory, filename, max_bytes: int | None = None) -> bytes:
    """Read a media file through a ``dir_fd`` with ``O_NOFOLLOW``.

    A symlink swapped in after any earlier validation is refused here, because
    the open itself never follows it and the descriptor is then ``fstat``-ed to
    confirm a regular file.
    """
    checked_filename(filename)
    with media_root(directory) as dir_fd:
        try:
            file_fd = os.open(filename, os.O_RDONLY | _O_NOFOLLOW | _O_NONBLOCK, dir_fd=dir_fd)
        except OSError as error:
            if error.errno in _LINK_ERRORS + (errno.ENOENT,):
                raise MediaPathError("media file is missing, a symlink, or not a file") from None
            raise
        try:
            info = os.fstat(file_fd)
            if not stat.S_ISREG(info.st_mode):
                raise MediaPathError("media entry is not a regular file")
            if max_bytes is not None and info.st_size > max_bytes:
                raise MediaPathError("media file exceeds the expected size")
        except BaseException:
            os.close(file_fd)
            raise
        with os.fdopen(file_fd, "rb") as handle:
            payload = handle.read() if max_bytes is None else handle.read(max_bytes + 1)
        if max_bytes is not None and len(payload) > max_bytes:
            raise MediaPathError("media file exceeds the expected size")
        return payload


def _identity(info):
    return info.st_dev, info.st_ino


def _remove_published(dir_fd, filename, identity, *, backup=None):
    """Best-effort rollback in the original directory without following a leaf."""
    try:
        current = os.stat(filename, dir_fd=dir_fd, follow_symlinks=False)
        if _identity(current) != identity:
            return True
        if backup is None:
            os.unlink(filename, dir_fd=dir_fd)
        else:
            os.replace(backup, filename, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        os.fsync(dir_fd)
    except FileNotFoundError:
        pass
    except OSError:
        logging.getLogger(__name__).exception("Media publication rollback failed")
        return False
    return True


def _remove_temp(dir_fd, name):
    try:
        os.unlink(name, dir_fd=dir_fd)
    except FileNotFoundError:
        pass
    except OSError:
        logging.getLogger(__name__).exception("Media temporary file cleanup failed")


def atomic_write(directory, filename, writer) -> Path:
    """Publish a synced file atomically, undoing publication on directory sync failure.

    Generated upload names use no-clobber publication. The explicit replacement
    path retains the old directory entry until the new entry has been synced.
    """
    with media_root(directory, create=True) as dir_fd:
        path, _ = _publish(directory, dir_fd, filename, writer, replace=True)
        return path


def _publish(directory, dir_fd, filename, writer, *, replace):
    checked_filename(filename)
    target = _absolute(directory) / filename
    temp_name = ".tmp-" + uuid.uuid4().hex
    temp_fd = os.open(
        temp_name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW,
        0o600,
        dir_fd=dir_fd,
    )
    backup = None
    try:
        with os.fdopen(temp_fd, "wb") as handle:
            identity = _identity(os.fstat(handle.fileno()))
            writer(handle)
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            backup_name = temp_name + "-previous"
            try:
                os.link(filename, backup_name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd,
                        follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                backup = backup_name
            os.replace(temp_name, filename, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        else:
            os.link(temp_name, filename, src_dir_fd=dir_fd, dst_dir_fd=dir_fd,
                    follow_symlinks=False)
        try:
            if not replace:
                os.unlink(temp_name, dir_fd=dir_fd)
            os.fsync(dir_fd)
        except BaseException:
            if not _remove_published(dir_fd, filename, identity, backup=backup):
                # Retain the previous entry for recovery if restoring it failed.
                backup = None
            raise
    finally:
        _remove_temp(dir_fd, temp_name)
        if backup is not None:
            _remove_temp(dir_fd, backup)
    return target, identity


@contextmanager
def staged_write(directory, filename, writer, *, retain=None):
    """Keep the publishing directory open through the caller's transaction.

    ``retain(exc)`` may return True to keep the published file when the failure
    leaves its database reference uncertain. An orphan can be reconciled later;
    a database row pointing at a deleted file cannot.
    """
    with media_root(directory, create=True) as dir_fd:
        path, identity = _publish(directory, dir_fd, filename, writer, replace=False)
        try:
            yield path
        except BaseException as error:
            if not (retain is not None and retain(error)):
                _remove_published(dir_fd, filename, identity)
            raise


def remove_media_file(directory, filename) -> bool:
    """Unlink a media file by name; never follows a symlink, never escapes."""
    checked_filename(filename)
    try:
        dir_fd = open_media_dir(directory)
    except MediaPathError:
        return False
    try:
        os.unlink(filename, dir_fd=dir_fd)
        return True
    except FileNotFoundError:
        return False
    finally:
        os.close(dir_fd)
