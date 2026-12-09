from __future__ import annotations

import os
import stat
import sys
from pathlib import Path


class PathOutsideAllowedRootsError(PermissionError):
    pass


def _require_allowed_path(path: Path, allowed_roots: list[Path]) -> None:
    if sys.platform == "win32":
        path_parts = _windows_comparison_path(path).parts
        for root in allowed_roots:
            root_parts = _windows_comparison_path(root).parts
            if path_parts[: len(root_parts)] == root_parts:
                return
    elif any(path.is_relative_to(root) for root in allowed_roots):
        return
    raise PathOutsideAllowedRootsError


if sys.platform == "win32":

    def _windows_comparison_path(path: Path) -> Path:
        name = str(path)
        if name.startswith("\\\\?\\UNC\\"):
            return Path("\\\\" + name[8:])
        return Path(name.removeprefix("\\\\?\\"))

    def _windows_handle_path(fd: int) -> Path:
        import ctypes
        import msvcrt
        from ctypes import wintypes

        get_final_path = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
        get_final_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        get_final_path.restype = wintypes.DWORD
        buffer = ctypes.create_unicode_buffer(32768)
        length = get_final_path(msvcrt.get_osfhandle(fd), buffer, len(buffer), 0)
        if length == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        if length >= len(buffer):
            raise OSError("File handle path exceeds the Windows path limit")
        return Path(buffer.value)

else:

    def _open_posix_file(path: Path) -> int:
        directory_access = getattr(os, "O_PATH", getattr(os, "O_SEARCH", os.O_RDONLY))
        directory_flags = directory_access | os.O_DIRECTORY | os.O_NOFOLLOW
        directory_fd = os.open(path.anchor, directory_flags)
        try:
            for part in path.parts[1:-1]:
                next_fd = os.open(part, directory_flags, dir_fd=directory_fd)
                os.close(directory_fd)
                directory_fd = next_fd
            return os.open(
                path.name or ".",
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY,
                dir_fd=directory_fd,
            )
        finally:
            os.close(directory_fd)


def read_file_under_roots(file_path: str, allowed_roots: list[Path]) -> str:
    """Read UTF-8 from a regular file opened within the configured roots."""
    path = Path(file_path).resolve()
    _require_allowed_path(path, allowed_roots)
    if sys.platform == "win32":
        fd = os.open(path, os.O_RDONLY | os.O_BINARY)
    else:
        fd = _open_posix_file(path)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("File is not a regular file")
        if sys.platform == "win32":
            _require_allowed_path(_windows_handle_path(fd), allowed_roots)
        with os.fdopen(fd, encoding="utf-8", closefd=False) as stream:
            return stream.read()
    finally:
        os.close(fd)
