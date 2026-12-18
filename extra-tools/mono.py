#!/usr/bin/env python3
"""Convert audio to mono in place, so it plays equally in both ears.

Python version of mono-160kps.sh that also runs on Windows and macOS.

    uv run extra-tools/mono.py "song.mp3" "Some Folder" [--bitrate 160k] [--yes] [--force]

- Folders are searched recursively. You see the list and confirm first (or pass --yes).
- Files that are already mono are skipped, so running it twice doesn't lower quality (--force to redo them).
- Tags, cover art, video and subtitles are copied unchanged. Only the audio is re-encoded.
- The original is replaced only if ffmpeg succeeds, and its modified time is kept.

Needs ffmpeg and ffprobe, on PATH or in the app's bin/ folder.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

MEDIA_EXTS = {".mp3", ".m4a", ".aac", ".opus", ".ogg", ".flac", ".wav",
              ".webm", ".mp4", ".mkv", ".mov"}
APP_BIN = Path(__file__).resolve().parent.parent / "bin"


def find_tool(name: str) -> str:
    """ffmpeg/ffprobe from PATH, else from the app's bin/ folder."""
    found = shutil.which(name)
    if found:
        return found
    bundled = APP_BIN / (name + (".exe" if sys.platform == "win32" else ""))
    if bundled.is_file():
        return str(bundled)
    sys.exit(f"{name} not found. Install ffmpeg or put {name} in {APP_BIN}.")


def media_files(paths: list[str]) -> list[Path]:
    """The given files, plus media files found in the given folders (recursively), sorted."""
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.rglob("*")
                            if f.is_file() and f.suffix.lower() in MEDIA_EXTS
                            and not f.name.startswith(".tmp_mono_"))
        elif p.is_file():
            files.append(p)
        else:
            print(f"Not found: {p}", file=sys.stderr)
    return files


def audio_channels(path: Path, ffprobe: str) -> int | None:
    """Channels of the first audio stream; None if there is no audio or it can't be read."""
    out = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=channels", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    try:
        return int(out.stdout.strip().splitlines()[0])
    except (ValueError, IndexError):
        return None


def to_mono(path: Path, ffmpeg: str, bitrate: str = "160k") -> tuple[bool, str]:
    """Re-encode the audio as mono, copying everything else. Returns (ok, message)."""
    path = path.resolve()
    tmp = path.with_name(f".tmp_mono_{path.name}")
    stat = path.stat()
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(path),
           "-map", "0", "-dn",                              # every stream, in order (data streams dropped)
           "-c:v", "copy", "-c:s", "copy", "-c:t", "copy", # cover art / video / subtitles / fonts untouched
           "-ac", "1", "-b:a", bitrate,                    # audio: mono at the given bitrate
           str(tmp)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        tmp.unlink(missing_ok=True)
        return False, (result.stderr.strip().splitlines() or ["ffmpeg failed"])[-1]
    os.replace(tmp, path)                                  # only now is the original replaced
    os.utime(path, (stat.st_atime, stat.st_mtime))         # keep the original modified time
    return True, "converted"


def confirm(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def convert(files: list[Path], *, bitrate: str = "160k", force: bool = False,
            assume_yes: bool = False) -> int:
    """Convert files to mono after one confirmation. Returns the number of failures."""
    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    todo, skipped = [], 0
    for f in files:
        channels = audio_channels(f, ffprobe)
        if channels is None:
            print(f"  skip (no readable audio): {f}")
            skipped += 1
        elif channels == 1 and not force:
            print(f"  skip (already mono):      {f}")
            skipped += 1
        else:
            todo.append(f)
    if not todo:
        print("Nothing to convert.")
        return 0
    print(f"\nWill convert {len(todo)} file(s) to mono at {bitrate}, replacing the originals:")
    for f in todo:
        print(f"  {f}")
    if not assume_yes and not confirm("Continue?"):
        print("Cancelled. Nothing changed.")
        return 0
    failed = 0
    for i, f in enumerate(todo, 1):
        ok, msg = to_mono(f, ffmpeg, bitrate)
        failed += not ok
        print(f"[{i}/{len(todo)}] {'OK  ' if ok else 'FAIL'} {f}" + ("" if ok else f"  ({msg})"))
    print(f"\nDone: {len(todo) - failed} converted, {failed} failed, {skipped} skipped.")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="+", help="files or folders")
    parser.add_argument("--bitrate", default="160k", help="audio bitrate (default 160k; ignored for flac/wav)")
    parser.add_argument("--force", action="store_true", help="also re-encode files that are already mono")
    parser.add_argument("--yes", "-y", action="store_true", help="don't ask for confirmation")
    args = parser.parse_args()
    files = media_files(args.paths)
    if not files:
        print("No media files found.")
        return 1
    return 1 if convert(files, bitrate=args.bitrate, force=args.force, assume_yes=args.yes) else 0


if __name__ == "__main__":
    sys.exit(main())
