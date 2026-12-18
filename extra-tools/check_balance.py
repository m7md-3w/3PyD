#!/usr/bin/env python3
"""List media files that play louder on one side (left/right imbalance).

    uv run extra-tools/check_balance.py "3PyD-Downloads/Some Folder" [--threshold 3] [--all] [--fix]

How it works: ffmpeg measures the average loudness (RMS) of the left and right channels
over the whole track, and files are flagged when the two differ by more than --threshold dB
or one side is silent.

Limits: a track that puts instruments hard left/right but is balanced overall is not flagged.

--fix converts the flagged files to mono (see mono.py), after asking first.
Changes nothing without --fix. Needs ffmpeg, on PATH or in the app's bin/ folder.
"""
from __future__ import annotations

import argparse
import math
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mono import convert, find_tool, media_files  # noqa: E402

RMS_RE = re.compile(r"Channel: (\d+)|RMS level dB: (\S+)")
SILENT_DB = -80.0   # quieter than this counts as silent (lossy codecs leave a faint noise floor)


def channel_rms(path: Path, ffmpeg: str) -> list[float] | None:
    """Average loudness (dB) of each channel of the first audio stream; None if unreadable."""
    result = subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-i", str(path), "-map", "0:a:0",
         "-af", "astats=measure_perchannel=RMS_level:measure_overall=none", "-f", "null", "-"],
        capture_output=True, text=True, errors="replace")
    if result.returncode != 0:
        return None
    levels: dict[int, float] = {}
    channel = None
    for ch, value in RMS_RE.findall(result.stderr):
        if ch:
            channel = int(ch)
        elif channel is not None:
            level = float(value)              # "-inf" means silent
            levels[channel] = -math.inf if level < SILENT_DB else level
    return [levels[c] for c in sorted(levels)] or None


def verdict(levels: list[float] | None, threshold: float) -> tuple[bool, str]:
    """(flagged?, description)."""
    if levels is None:
        return False, "could not read"
    if len(levels) == 1:
        return False, "mono"
    left, right = levels[0], levels[1]
    if math.isinf(left) and math.isinf(right):
        return False, "silent"
    if math.isinf(right):
        return True, "LEFT ONLY (right is silent)"
    if math.isinf(left):
        return True, "RIGHT ONLY (left is silent)"
    diff = left - right
    if abs(diff) > threshold:
        return True, f"leans {'LEFT' if diff > 0 else 'RIGHT'} by {abs(diff):.1f} dB"
    return False, f"balanced ({abs(diff):.1f} dB)"


def fmt(db: float) -> str:
    return "     -" if math.isinf(db) else f"{db:6.1f}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="+", help="files or folders (searched recursively)")
    parser.add_argument("--threshold", type=float, default=3.0,
                        help="flag when left and right differ by more than this many dB (default 3)")
    parser.add_argument("--all", action="store_true", help="list every file, not only flagged ones")
    parser.add_argument("--fix", action="store_true", help="convert flagged files to mono (asks first)")
    parser.add_argument("--bitrate", default="160k", help="bitrate used by --fix (default 160k)")
    args = parser.parse_args()

    files = media_files(args.paths)
    if not files:
        print("No media files found.")
        return 1
    ffmpeg = find_tool("ffmpeg")
    print(f"Checking {len(files)} file(s)...\n")
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:   # ffmpeg does the work
        results = list(pool.map(lambda f: channel_rms(f, ffmpeg), files))

    flagged = []
    for f, levels in zip(files, results):
        is_flagged, text = verdict(levels, args.threshold)
        if is_flagged:
            flagged.append(f)
        if is_flagged or args.all:
            lr = (f"L {fmt(levels[0])} dB  R {fmt(levels[1])} dB" if levels and len(levels) > 1
                  else " " * len(f"L {fmt(0)} dB  R {fmt(0)} dB"))
            print(f"{'!' if is_flagged else ' '} {lr}  {text:<28} {f}")

    print(f"\n{len(flagged)} of {len(files)} file(s) play louder on one side.")
    if flagged and args.fix:
        print()
        return 1 if convert(flagged, bitrate=args.bitrate) else 0
    if flagged:
        print("Run again with --fix to convert them to mono.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
