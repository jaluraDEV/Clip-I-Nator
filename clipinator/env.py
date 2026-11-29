"""Environment setup for Clip-I-Nator: CUDA DLL loading and FFmpeg/FFprobe discovery."""

from __future__ import annotations

import os
import shutil
import site
import sys
from pathlib import Path
from typing import Optional

_CUDA_INITIALIZED = False
_FFMPEG_CACHE: dict[str, Optional[Path]] = {}


def setup_cuda_dlls() -> list[Path]:
    """Register all nvidia/*/bin directories from the active environment for CUDA/cuDNN.

    Uses os.add_dll_directory() (Python 3.8+ on Windows) and PATH prepending so
    faster-whisper / CTranslate2 locates cuBLAS, CUDA runtime, and cuDNN 9 without
    requiring a system-wide CUDA Toolkit installation.
    """
    global _CUDA_INITIALIZED
    if _CUDA_INITIALIZED:
        return []

    added: list[Path] = []
    candidates: list[Path] = []
    venv_dir = Path(sys.prefix)
    candidates.append(venv_dir / "Lib" / "site-packages" / "nvidia")

    for sp in site.getsitepackages():
        candidates.append(Path(sp) / "nvidia")

    pkg_root = Path(__file__).resolve().parent.parent
    candidates.append(pkg_root / ".venv" / "Lib" / "site-packages" / "nvidia")

    seen: set[Path] = set()
    path_entries: list[str] = []

    for nvidia_root in candidates:
        if not nvidia_root.is_dir():
            continue
        for bin_dir in sorted(nvidia_root.glob("*/bin")):
            resolved = bin_dir.resolve()
            if resolved in seen or not resolved.is_dir():
                continue
            seen.add(resolved)
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(str(resolved))
                except OSError:
                    pass
            path_entries.append(str(resolved))
            added.append(resolved)

    if path_entries:
        current_path = os.environ.get("PATH", "")
        os.environ["PATH"] = os.pathsep.join(path_entries) + os.pathsep + current_path

    _CUDA_INITIALIZED = True
    return added


def _find_winget_binary(exe_name: str) -> Optional[Path]:
    """Search WinGet Links and Gyan.FFmpeg packages in %LOCALAPPDATA% for exe_name."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        return None
    base = Path(local_app_data) / "Microsoft" / "WinGet"

    links_candidate = base / "Links" / exe_name
    if links_candidate.is_file():
        return links_candidate.resolve()

    packages_dir = base / "Packages"
    if packages_dir.is_dir():
        for pkg in sorted(packages_dir.glob("Gyan.FFmpeg*"), reverse=True):
            for match in pkg.rglob(exe_name):
                if match.is_file():
                    return match.resolve()

    return None


def find_binary(name: str) -> Path:
    """Locate ffmpeg or ffprobe via PATH (or WinGet fallback on Windows), updating PATH."""
    if name in _FFMPEG_CACHE and _FFMPEG_CACHE[name] is not None:
        return _FFMPEG_CACHE[name]  # type: ignore[return-value]

    exe_name = f"{name}.exe" if os.name == "nt" and not name.endswith(".exe") else name

    found = shutil.which(name) or shutil.which(exe_name)
    if found:
        resolved = Path(found).resolve()
        _FFMPEG_CACHE[name] = resolved
        return resolved

    if os.name == "nt":
        winget_path = _find_winget_binary(exe_name)
        if winget_path is not None:
            bin_dir = str(winget_path.parent)
            current_path = os.environ.get("PATH", "")
            if bin_dir not in current_path.split(os.pathsep):
                os.environ["PATH"] = bin_dir + os.pathsep + current_path
            _FFMPEG_CACHE[name] = winget_path
            return winget_path

        raise FileNotFoundError(
            f"'{exe_name}' was not found on PATH, under "
            r"%LOCALAPPDATA%\Microsoft\WinGet\Links, or under "
            r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*."
        )

    raise FileNotFoundError(
        f"'{exe_name}' was not found on PATH. Please install FFmpeg and ensure it is available on PATH."
    )


def get_ffmpeg() -> Path:
    """Return the resolved path to ffmpeg."""
    return find_binary("ffmpeg")


def get_ffprobe() -> Path:
    """Return the resolved path to ffprobe."""
    return find_binary("ffprobe")


def init_environment() -> tuple[list[Path], Path, Path]:
    """Initialize CUDA DLL directories and locate ffmpeg & ffprobe."""
    cuda_dirs = setup_cuda_dlls()
    ffmpeg_path = get_ffmpeg()
    ffprobe_path = get_ffprobe()
    return cuda_dirs, ffmpeg_path, ffprobe_path
