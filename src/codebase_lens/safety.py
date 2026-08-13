"""Descriptor-bound reads and writes for untrusted repository boundaries."""

import errno
import os
import secrets
import stat
import tempfile
from pathlib import Path
from typing import Union


def prepare_output_directory(
    repository: Path, output: Path, implicit: bool = False
) -> Path:
    """Create an output directory without accepting repository symlink redirects."""
    repository_lexical = Path(os.path.abspath(str(repository.expanduser())))
    repository = repository_lexical.resolve(strict=True)
    output = Path(os.path.abspath(str(output.expanduser())))
    if implicit:
        if output.parent not in {repository_lexical, repository}:
            raise ValueError("implicit output must be a direct child of the repository")
        output = repository / output.name
    if output.is_symlink():
        raise ValueError("output directory must not be a symlink: %s" % output)
    output.mkdir(parents=not implicit, exist_ok=True)
    if output.is_symlink() or not output.is_dir():
        raise ValueError("output directory must be a real directory: %s" % output)
    resolved = output.resolve(strict=True)
    if implicit:
        try:
            resolved.relative_to(repository)
        except ValueError as error:
            raise ValueError("implicit output escapes the repository") from error
    return resolved


def read_regular_file(
    path: Path,
    max_bytes: int,
    expected_device: int = -1,
    expected_inode: int = -1,
    expected_size: int = -1,
) -> bytes:
    """Open once, validate that descriptor, and read no more than max_bytes."""
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(str(path), flags)
    except OSError as error:
        if error.errno in {errno.ELOOP, errno.ENOENT, errno.ENOTDIR}:
            raise ValueError("source changed after validation: %s" % path) from error
        raise
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("source is not a regular file: %s" % path)
        if expected_device >= 0 and (info.st_dev != expected_device or info.st_ino != expected_inode):
            raise ValueError("source changed after validation: %s" % path)
        if expected_size >= 0 and info.st_size != expected_size:
            raise ValueError("source changed after validation: %s" % path)
        if info.st_size > max_bytes:
            raise ValueError("source exceeds the file-size limit: %s" % path)
        chunks = []
        remaining = max_bytes + 1
        while remaining:
            chunk = os.read(descriptor, min(65_536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        content = b"".join(chunks)
        if len(content) > max_bytes:
            raise ValueError("source exceeded the file-size limit while reading: %s" % path)
        final = os.fstat(descriptor)
        if final.st_dev != info.st_dev or final.st_ino != info.st_ino or final.st_size != info.st_size:
            raise ValueError("source changed during analysis: %s" % path)
        return content
    finally:
        os.close(descriptor)


def read_bounded_json_file(path: Path, max_bytes: int) -> str:
    content = read_regular_file(path, max_bytes)
    return content.decode("utf-8")


def atomic_write_text(path: Path, content: str, mode: int = 0o600) -> None:
    atomic_write_bytes(path, content.encode("utf-8"), mode=mode)


def atomic_write_bytes(path: Path, content: bytes, mode: int = 0o600) -> None:
    """Atomically replace a leaf without following a pre-existing leaf symlink."""
    path = Path(os.path.abspath(str(path)))
    directory = path.parent
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("output parent must be a real directory: %s" % directory)

    if os.open in os.supports_dir_fd and os.replace in os.supports_dir_fd:
        directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
        directory_fd = os.open(str(directory), directory_flags)
        temporary_name = ".codebase-lens-%s.tmp" % secrets.token_hex(8)
        descriptor = -1
        try:
            descriptor = os.open(
                temporary_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                mode,
                dir_fd=directory_fd,
            )
            with os.fdopen(descriptor, "wb", closefd=True) as handle:
                descriptor = -1
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(
                temporary_name,
                path.name,
                src_dir_fd=directory_fd,
                dst_dir_fd=directory_fd,
            )
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            try:
                os.unlink(temporary_name, dir_fd=directory_fd)
            except OSError:
                pass
            os.close(directory_fd)
        return

    descriptor, temporary = tempfile.mkstemp(prefix=".codebase-lens-", suffix=".tmp", dir=str(directory))
    try:
        os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, str(path))
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
