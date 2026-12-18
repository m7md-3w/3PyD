import sys
import platform
import logging
from nicegui import ui, run, app
from pathlib import Path
import yt_dlp
from yt_dlp import YoutubeDL
import os
import asyncio
from datetime import datetime, timedelta, timezone, date
from pydantic import BaseModel, ValidationError, Field, ConfigDict, Json
import json
from typing import Literal, Optional, TypedDict
import threading
from itertools import cycle
from yt_dlp.utils import DownloadError
import secrets
from yt_dlp.utils import DownloadCancelled, sanitize_filename
import shutil, tempfile
import subprocess
import asyncio, itertools, json, logging, os, secrets, shutil, sys, threading
from contextlib import contextmanager
from pathlib import Path
import logging.config
import glob
from fastapi import Request
import multiprocessing
from concurrent.futures import ProcessPoolExecutor      # MP:

from common import *
from schemes import AppOpts, Config, CardData
from helpers import LogRedirector, DownloadLogger, CurrentJobCard, AppStatus, RUNNING_JOBS, DOWNLOAD_ROOT
from css_themes import NICEGUI_THEMES, apply_theme, frame
from download_worker import JobDownloadError, DownloadCancelled, init_worker, run_isolated_download

# setup_global_logging()

def my_logger():
    with open('logger.json', 'r', encoding='utf-8') as file:
        logger_config = json.load(file)
    app_log = Path("logs/terminal/")
    app_log.mkdir(parents=True, exist_ok=True)
    logging.config.dictConfig(config=logger_config)
    logging.getLogger('watchfiles').setLevel(logging.WARNING)
my_logger()

logger = logging.getLogger(__name__)

card_logdir = Path(f'./logs/cards/')
card_logdir.mkdir(parents=True, exist_ok=True)

class BinaryNotFoundError(RuntimeError):
    pass

def app_dir() -> Path:
    if getattr(sys, "frozen", False):          # running as a bundled app
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent     # running from source


def find_binary(name: str, *, prefer_system: bool = True) -> Path:
    """Locate a binary in the system PATH and/or the bundled bin dir, or raise."""
    bundled = BASE_DIR / f"{name}{EXT}"
    system = shutil.which(name)  # handles .exe/PATHEXT on Windows

    candidates = [system, bundled] if prefer_system else [bundled, system]
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c).resolve()

    raise BinaryNotFoundError(
        f"'{name}' not found. Looked in PATH and in {BASE_DIR}. "
        f"Install it or place it in the bin folder."
    )


def require_encoders(ffmpeg: Path, *encoders: str) -> None:
    out = subprocess.run(
        [str(ffmpeg), "-hide_banner", "-encoders"],
        capture_output=True, text=True, check=True,
    ).stdout
    missing = [e for e in encoders if e not in out]
    if missing:
        raise BinaryNotFoundError(
            f"ffmpeg at {ffmpeg} lacks required encoders: {', '.join(missing)}"
        )
    else:
        logger.info("HW works!")

# e.g. NVIDIA, or "h264_vaapi" on Linux, "h264_videotoolbox" on macOS
BASE_DIR = app_dir() / "bin"
EXT = ".exe" if sys.platform == "win32" else ""
FFMPEG = find_binary("ffmpeg")                         # system first, for hw accel
FFPROBE = find_binary("ffprobe")
RUNTIME = find_binary("qjs", prefer_system=False)      # bundled first
JS_RUNTIME = {"js_runtimes": {"quickjs": {"path": str(RUNTIME)}}}
MAX_PARALLEL = 4
EXPAND_PARALLEL = 3  # playlist pages queried at once; too many can trigger YouTube rate limits
TEST_VIDEO = "https://www.youtube.com/watch?v=LXb3EKWsInQ"

ffmpeg_location = str(FFMPEG.parent)
REMUX_CONTAINERS = {"mp4", "mkv"}  # accept VP9/AV1/H.264 and opus/aac as they are (A6)

# ----------------------------- network & startup -----------------------------
# --lan : listen on every network interface, so phones/other devices can connect.
# --dev : auto-reload on code changes (development only; the in-app restart needs it off).
APP_SETTINGS = make_config_toml()
LAN_FLAG = "--lan" in sys.argv
DEV_MODE = "--dev" in sys.argv
LAN_ACTIVE = LAN_FLAG or bool(APP_SETTINGS.get("lan", False))
LOCAL_ADDRESSES = {"127.0.0.1", "::1", "localhost"}
_restart_requested = False

def load_storage_secret() -> str:
    """Random secret that signs browser sessions, created on first run (never committed)."""
    path = Path(__file__).resolve().parent / ".storage_secret"
    if path.is_file() and (secret := path.read_text(encoding="utf-8").strip()):
        return secret
    secret = secrets.token_urlsafe(32)
    path.write_text(secret, encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return secret

def request_restart() -> None:
    """Stop the server; the code after ui.run() then starts a fresh copy of the app."""
    global _restart_requested
    _restart_requested = True
    app.shutdown()

# ----------------------------- pure helpers -----------------------------

async def tail_log_file(card: CurrentJobCard, yt_dlp_file: Path, state_file: Path | None = None):
    last_mtime = None
    last_applied = None

    def sync_status():
        """Apply the job's status to the card, only when the file changed."""
        nonlocal last_mtime, last_applied
        if state_file is None:
            return
        try:
            mtime = state_file.stat().st_mtime_ns
            if mtime == last_mtime:
                return  # nothing new, skip the read
            data = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return  # missing or half-written, retry next tick
        last_mtime = mtime  # only after a successful parse
        new = (data.get("status"), data.get("color"))
        if new[0] and new != last_applied:
            last_applied = new
            card.set_status(*new)
        if new[0] == "Removing in 1s":
            card.delete_card(1)

    try:
        if not yt_dlp_file.exists():
            card.console.push('Waiting to start...')
            while not yt_dlp_file.exists():
                sync_status()
                await asyncio.sleep(0.5)
        card.console.push('--- Log Stream Connected ---')
        with open(yt_dlp_file, 'r', encoding='utf-8') as f:
            while True:
                sync_status()
                while line := f.readline():  # drain everything available
                    card.console.push(line.rstrip('\n'))
                await asyncio.sleep(0.3)
    except asyncio.CancelledError:
        sync_status()  # last status before stopping
        card.console.push('--- Log Stream Stopped ---')
        raise

def _int_or(value, default):
    try:
        return (int(value) or default) if value else default
    except ValueError:
        logger.error(f"Bad int {value!r}, using {default}")
        return default

def build_postprocessors(c: AppOpts) -> list[dict]:
    container = None if c.video_container == "original video" else c.video_container
    audio = {"key": "FFmpegExtractAudio", "preferredcodec": c.audio_format.lower()}
    # B11: the bitrate is an MP3 setting. Other formats are copied when the codec matches
    # the download, otherwise ffmpeg's own default bitrate is used.
    if c.audio_quality is not None and (c.audio_format or "").lower() == "mp3":
        audio["preferredquality"] = str(c.audio_quality)
    return [
        *([audio] if c.audio_only else []),
        *([{"key": "FFmpegSubtitlesConvertor", "format": "srt"}] if c.is_lyric else []),
        *([{"key": "FFmpegVideoRemuxer"
                   if container.lower() in REMUX_CONTAINERS and not c.is_mono
                   else "FFmpegVideoConvertor",
            "preferedformat": container.lower()}]
          if container and not c.audio_only else []),
        {"key": "FFmpegMetadata", "add_metadata": True},
    ]

def build_ffmpeg_args(entry: dict, c: AppOpts, info, folder: Path = None) -> list[str]:
    # Default album: the playlist's title (folder names now carry a date and number).
    album = info.get("title") if info and info.get("_type") == "playlist" else None
    meta = {
        "title": entry.get("title"), "id": entry.get("id"),
        "SOURCE_URL": entry.get("url"), "duration": entry.get("duration"),
        "was live": entry.get("was_live"), "publisher": entry.get("channel"),
        "publisher_id": entry.get("channel_id"), "publisher_url": entry.get("channel_url"),
        "date": entry.get("upload_date"), "unix": entry.get("timestamp"),
        "genre": c.meta_genre_entry, "artist": c.meta_artist_entry,
        "album": c.meta_album_entry or album, "encoded_by": "3PyD",
    } if c.is_embed_metadata else {}
    return [
        *(["-ac", "1"] if c.is_mono else []),
        *(a for k, v in meta.items() if v for a in ("-metadata", f"{k}={v}")),
    ]

def video_heights(info: dict) -> set[int]:
    """Heights of real video formats (skips audio-only, storyboards, mhtml)."""
    heights = set()
    for f in info.get("formats") or []:
        vcodec = str(f.get("vcodec") or "none").lower()
        if vcodec == "none" or "images" in vcodec or f.get("ext") == "mhtml":
            continue
        if (f.get("height") or 0) >= 144:
            heights.add(f["height"])
    return heights

def is_playlist_entry(entry: dict) -> bool:
    # e.g. https://www.youtube.com/playlist?list=PLxxxx
    return "/playlist?" in (entry.get("url") or "").lower()

def new_job_folder(root: Path, title: str) -> Path:
    """<date>.<4 random digits>.<title> inside root, never an existing folder."""
    clean = sanitize_filename(title or "download").strip()[:80].rstrip(" .") or "download"
    date = datetime.now().strftime("%Y-%m-%d")
    while True:
        folder = root / f"{date}.{secrets.randbelow(10000):04d}.{clean}"
        if not folder.exists():
            return folder

def existing_folders(root: Path) -> list[str]:
    """Folder names offered by "Save into", newest first."""
    if not root.is_dir():
        return []
    dirs = [d for d in root.iterdir()
            if d.is_dir() and d.name != "logs" and not d.name.startswith(".")]
    return [d.name for d in sorted(dirs, key=lambda d: d.stat().st_mtime, reverse=True)]

def resolve_save_into(root: Path, name: str) -> Path | None:
    """Only a direct, existing subfolder of root, given by name; anything else is refused."""
    if not name or name in (".", "..") or Path(name).name != name:
        return None
    folder = root / name
    return folder if folder.is_dir() else None

def output_folder_for(config, info: dict) -> Path | None:
    """The job's folder: the chosen existing one, or a new one. None if the choice is invalid."""
    root = Path(config.output_entry)
    if config.save_into:
        return resolve_save_into(root, config.save_into)
    return new_job_folder(root, str(info.get("title") or info.get("id") or "download"))

def job_kind(config: AppOpts) -> str:
    """What the tracker records, so audio and video of one clip are tracked apart."""
    if config.audio_only:
        return f"audio/{(config.audio_format or 'mp3').lower()}"
    container = config.video_container
    return f"video/{'original' if not container or container == 'original video' else container.lower()}"

def final_filepath(result: dict) -> str | None:
    """Path of the finished file, after conversion."""
    for d in result.get("requested_downloads") or []:
        if d.get("filepath"):
            return d["filepath"]
    return result.get("filepath")

SUBTITLE_EXTS = {".srt", ".vtt", ".lrc", ".ass"}

def subtitle_files(media: Path) -> list[Path]:
    """Subtitles written next to a media file, e.g. "<title>.en.srt"."""
    return [p for p in media.parent.glob(glob.escape(media.stem) + ".*")
            if p.suffix.lower() in SUBTITLE_EXTS]

def format_duration(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m {s:02d}s"

@contextmanager
def job_logging(card: CurrentJobCard):
    """Per-card file logger + live tail into the card; always cleaned up."""
    sid = card.identity
    path = Path(f"./logs/cards/{sid}") / f"{sid}.out"
    path.parent.mkdir(parents=True, exist_ok=True)
    state_file = Path(f"./logs/cards/{sid}/{sid}.json")
    log = logging.getLogger(f"yt-dlp_logger.{sid}")
    log.propagate = False
    log.setLevel(logging.DEBUG)
    handler = logging.FileHandler(path, encoding="utf-8")
    log.addHandler(handler)
    tail = asyncio.create_task(tail_log_file(card, path, state_file))
    try:
        yield log
    finally:
        tail.cancel()
        log.removeHandler(handler)
        handler.close()

# --------------------------------- class ---------------------------------

class EntryLogger(logging.LoggerAdapter):
    """Prefixes every line with the video id so the 4 parallel streams stay readable."""
    def process(self, msg, kwargs):
        return f"[{self.extra['vid']}] {msg}", kwargs
   
class UIHelpers:
    saved_cookie_path = os.path.join(os.getcwd(), "cookies.txt")

    def __init__(self, status: AppStatus):
        self.ui: UI = None
        self.status = status
        self.lyrics = None
        self.config = None
        self.chooser = itertools.cycle((False, True))  # alternates first/second column

    # ---------------------------- cookies ----------------------------
    @staticmethod
    def is_netscape_format(file_path) -> bool:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return "Netscape" in f.readline()

    @staticmethod
    def convert_to_netscape(file_path):
        """Convert JSON-style cookies to Netscape format (in place)."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError:
            raise ValueError("Unsupported cookie format.")

        with open(file_path, "w", encoding="utf-8") as f:
            f.write("# Netscape HTTP Cookie File\n")
            for c in data:
                domain = c.get("domain") or c.get("host") or ""
                flag = "TRUE" if domain.startswith(".") else "FALSE"
                secure = "TRUE" if c.get("secure") else "FALSE"
                expires = c.get("expiry") or c.get("expirationDate") or 0
                f.write(f"{domain}\t{flag}\t{c.get('path', '/')}\t{secure}\t{expires}\t"
                        f"{c.get('name')}\t{c.get('value')}\n")

    @classmethod
    def ask_for_cookie(cls):
        """Ask the user for a cookie file and save it in the project root."""
        cookie_path = filedialog.askopenfilename(
            title="Please provide a cookie file (Netscape format preferred)."
        )
        if not cookie_path:
            print("3PyD error: no cookie file was selected.", file=sys.stderr)
            return None
        shutil.copyfile(cookie_path, cls.saved_cookie_path)
        if not cls.is_netscape_format(cls.saved_cookie_path):
            cls.convert_to_netscape(cls.saved_cookie_path)
        return cls.saved_cookie_path

    @classmethod
    def _cookie_file_problem(cls) -> str | None:
        """Returns a description of what's wrong with the cookie file, or None if it looks fine."""
        path = Path(cls.saved_cookie_path)
        if not path.is_file():
            return "Cookie file not found!"
        try:
            content = path.read_text(encoding="utf-8")
        except Exception as e:
            return f"Could not read cookie file: {e}"
        if "# Netscape" not in content and "# HTTP" not in content:
            return "Cookie file format appears invalid"
        if "youtube.com" not in content:  # also matches ".youtube.com"
            return "Cookie file doesn't contain YouTube cookies"
        return None

    async def validate_cookie(self, card: CurrentJobCard, url: str = TEST_VIDEO) -> bool:
        """Returns True if the cookies can fetch real video formats."""
        ok = False
        with job_logging(card) as log:
            try:
                log.info("Validating cookies...")
                if problem := self._cookie_file_problem():
                    log.error(problem)
                    return False

                opts = {"cookiefile": self.saved_cookie_path, "quiet": True,
                        "logger": log, "ignoreerrors": False, **JS_RUNTIME}

                def fetch():
                    with yt_dlp.YoutubeDL(opts) as ydl:
                        return ydl.extract_info(url, download=False)

                try:
                    info = await asyncio.to_thread(fetch)  # keeps loop + tail task alive
                except Exception as e:
                    log.error(f"Failed to validate cookies. {e}")
                    return False

                heights = video_heights(info)
                if not heights:
                    log.warning("⚠️ No valid video formats found")
                    return False

                log.info(f"Available resolutions: {sorted(heights)}")
                log.info(f"Maximum resolution: {max(heights)}p")
                log.info("Cookies validated successfully, and you can download every video you want!")
                ok = True
                return True
            finally:  # every exit path, including cancellation
                card.set_status("Valid" if ok else "Invalid", "positive" if ok else "negative")

    # ------------------------- config / card helpers -------------------------
    def _current_config(self) -> AppOpts:
        s = self.status
        return AppOpts.model_validate({
            "url_entry": s.url_entry or None,
            "audio_format": s.audio_format or "mp3",
            "audio_quality": s.audio_quality or 320,
            "audio_only": s.is_audio_only,
            "is_mono": s.is_mono_checkbox,
            "video_container": s.video_container or None,
            "list_start": s.list_start or None,
            "list_end": s.list_end or None,
            "list_items": s.list_items or None,
            "is_embed_metadata": s.is_embed_metadata or False,
            "is_lyric": bool(s.is_lyric),
            "meta_genre_entry": s.meta_genre.lower() if s.meta_genre else None,
            "meta_artist_entry": s.meta_artist or None,
            "meta_album_entry": s.meta_album or None,
            "global_logger": s.global_logger,
            "save_into": s.save_into or None,
        })

    def _new_card(self, first_col, second_col, config=None, *,
                  title="Loading...", status="Loading...", show_save=False) -> CurrentJobCard:
        short_id = secrets.token_hex(4)
        page = second_col if next(self.chooser) else first_col
        with page:
            return CurrentJobCard(
                identity=short_id, config=config, title=title,
                description=f"Card ID:{short_id}", status=status, show_save=show_save,
            ).classes("grid")

    @staticmethod
    def _fill_card(card: CurrentJobCard, info: dict) -> list[dict]:
        """Writes title/description from extracted info; returns the real entries."""
        entries = [e for e in (info.get("entries") or [info]) if e]
        if info.get("_type") == "playlist":
            kind = f"Playlist ({len(entries)})"
        else:
            kind = "Single video"
        card.title = info.get("title")
        card.description = f"{kind}. Card ID:{card.identity}"
        return entries

    # ------------------------ info extraction ------------------------
    @staticmethod
    def _extract_info(opts, url):
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return info

    async def _fetch_info(self, config: AppOpts, card: CurrentJobCard, log, url: str,
                          apply_range: bool = True) -> dict | None:
        """Cancellable playlist/video info extraction. None on failure.
        apply_range: False for playlists found inside the pasted link, which are taken whole."""
        card.set_status("Extracting info", "info")
        playlist_range = {
            "playliststart": _int_or(config.list_start, None),
            "playlistend": _int_or(config.list_end, None),
            "playlist_items": str(config.list_items) if config.list_items else None,
        } if apply_range else {}
        opts = {
            "cookiefile": self.saved_cookie_path,
            "quiet": True, "no_warnings": True, "skip_download": True,
            "extract_flat": "in_playlist",
            "ignoreerrors": True, "logger": log,
            **playlist_range,
            **JS_RUNTIME,
        }
        try:
            info = await asyncio.to_thread(self._extract_info, opts, url)
        except asyncio.CancelledError:
            log.info("Info extraction was cancelled.")
            raise
        except Exception as e:
            log.error(f"Info extraction failed: {e}\n")
            return None
        if not info:
            log.error("Info extraction returned nothing.\n")
        return info or None

    async def _expand_entries(self, config, card, log, info: dict,
                              entries: list, output_folder: Path) -> list[tuple]:
        """Expand playlist entries in parallel and return every video as
        (entry, info, folder), in the original order. No queue, no counters:
        callers decide what to do with the result."""
        sem = asyncio.Semaphore(EXPAND_PARALLEL)
        n_playlists = sum(is_playlist_entry(e) for e in entries)
        expanded = 0

        async def resolve(entry: dict) -> list:
            nonlocal expanded
            if not is_playlist_entry(entry):
                return [(entry, info, output_folder)]

            playlist_url = entry["url"]
            try:
                async with sem:
                    info2 = await self._fetch_info(config, card, log, playlist_url, apply_range=False)
            except Exception as e:
                log.error(f"Could not extract playlist {playlist_url}: {e}")
                return []

            expanded += 1
            card.set_status(f"Extracted playlist {expanded}/{n_playlists}", "info")
            if not info2:
                return []
            log_payload(info2.get("id"), "PLAYLIST_INFO", info2,
                        card.identity, playlist_log_folder(info2))
            # Per-playlist folder. Do NOT mutate output_folder: it is shared by every task.
            title = str(info2.get("title") or info2.get("id"))
            folder = output_folder / sanitize_filename(title)
            return [(e, info2, folder) for e in (info2.get("entries") or []) if e]

        results = await asyncio.gather(*(resolve(e) for e in entries))
        return [item for items in results for item in items]


    
    @staticmethod
    def _url_problem(url) -> str | None:
        if not url:
            return "No link entered"
        if not any(p in url for p in ("www", "youtube", "https")):
            return "That doesn't look like a link"
        return None

    @staticmethod
    def _fail(card: CurrentJobCard, title: str, status: str) -> int:
        card.title = title
        card.set_status(status, "negative")
        return 1

    # --------------------------- UI entry points ---------------------------
    async def run_cookie_validation(self, first_col, second_col) -> bool:
        card = self._new_card(first_col, second_col, title="Validate Cookie", status="null")
        card.task = asyncio.create_task(self.validate_cookie(card))
        return await card.task

    async def check_settings(self, button, first_col, second_col):
        self.config = config = self._current_config()
        card = self._new_card(first_col, second_col, config,
                              title="Current settings:", status="null")
        sid = card.identity
        card.status = "noll"
        card.color = "negative"
        stuff = config.model_dump_json(indent=2)
        card.console.push(stuff)
        with job_logging(card) as log:
            log.info(stuff)
  
    async def check_download(self, first_col, second_col) -> int:
        config = self._current_config()
        card = self._new_card(first_col, second_col, config)
        card.task = asyncio.create_task(self._check_download_as(config, card))
        return await card.task

    async def _check_download_as(self, config: AppOpts, card: CurrentJobCard) -> int:
        url_entry = config.url_entry
        if problem := self._url_problem(url_entry):
            return self._fail(card, url_entry or "No link", problem)

        # Everything stays inside the `with`: expansion logs through `log`,
        # and the card's log tail must stay alive while it runs.
        with job_logging(card) as log:
            info = await self._fetch_info(config, card, log, url_entry)
            if info is None:
                return self._fail(card, url_entry, "Failed: couldn't read the link (see console)")
            entries = self._fill_card(card, info)
            items = await self._expand_entries(
                config, card, log, info, entries,
                output_folder_for(config, info) or Path(config.output_entry))

        durations = [e.get("duration") for e, _, _ in items]
        known = [d for d in durations if d]
        summary = f"Found {len(items)} videos"
        if known:
            summary += f" · {format_duration(sum(known))}"
            if len(known) < len(items):
                summary += f" ({len(items) - len(known)} with unknown length)"
        card.set_status(summary, "positive")
        return 0

    async def start_download(self, first_col, second_col) -> int:
        config = self._current_config()
        card = self._new_card(first_col, second_col, config, show_save=True)
        self.status.save_into = ""  # next job goes to a new folder unless chosen again
        card.task = asyncio.create_task(self.start_download_as(config, card))
        return await card.task

    # ------------------------------ download ------------------------------
    async def start_download_as(self, config: AppOpts, card: CurrentJobCard) -> int:
        url = config.url_entry
        if problem := self._url_problem(url):
            return self._fail(card, url or "No link", problem)

        downloads_loggers: dict = {}

        def get_downloads_logger(log_dir: Path) -> DownloadLogger:
            """One DownloadLogger per log dir, shared by every item that uses it."""
            if log_dir not in downloads_loggers:
                downloads_loggers[log_dir] = DownloadLogger(log_dir=str(log_dir))
            return downloads_loggers[log_dir]

        shared_log_dir = Path(config.output_entry) / "logs"   # 3PyD-Downloads/logs

        with job_logging(card) as log:
            info = await self._fetch_info(config, card, log, url)
            if info is None:
                return self._fail(card, url, "Failed: couldn't read the link (see console)")
            log_payload(info.get("id"), "TOP_LEVEL_INFO", info, card.identity, playlist_log_folder(info))
            output_folder = output_folder_for(config, info)
            if output_folder is None:
                return self._fail(card, url, f"Folder '{config.save_into}' not found")
            kind = job_kind(config)
            entries = self._fill_card(card, info)

            # MP: the .out file the children write to (same one tail_log_file reads).
            log_path = str(Path(f"./logs/cards/{card.identity}/{card.identity}.out").resolve())

            # MP: no "logger" here; a live logger can't cross the process boundary.
            # Every value must be plain data (str / list / dict / Path).
            base_opts = {
                "cookiefile": self.saved_cookie_path,
                "outtmpl": str(output_folder / "%(title)s.%(ext)s"),
                "postprocessors": build_postprocessors(config),
                "format": "bestaudio/best" if config.audio_only else "bestvideo+bestaudio",
                "writesubtitles": config.is_lyric,
                "ffmpeg_location": ffmpeg_location,
                "quiet": False, "no_warnings": False,
                **JS_RUNTIME,
            }

            # MP: spawn everywhere, so Linux and Windows behave the same.
            ctx = multiprocessing.get_context("spawn")
            cancel_event = ctx.Event()
            pool: ProcessPoolExecutor | None = None   # created once total is known
            loop = asyncio.get_running_loop()

            progress = {"done": 0, "active": 0, "skipped": 0, "failed": 0}

            async def download_one(tupled: tuple):
                entry, info, folder = tupled

                vid = entry.get("id")
                title = entry.get("title", "Unknown")
                elog = EntryLogger(log, {"vid": vid})   # parent-side logging only
                # Both logs record every download (B7). The checkbox only picks which
                # one decides "already downloaded": every folder, or just this one.
                folder_log = get_downloads_logger(folder / "logs")
                shared_log = get_downloads_logger(shared_log_dir)
                logs = (folder_log, shared_log)
                checked = shared_log if config.global_logger else folder_log
                found, existing = checked.find(vid, kind)
                if found:
                    elog.info(f"skipping {title} (already downloaded).\n"
                                "Tip: remove .log files to redownload\n")
                    if existing:  # still part of this job, for "Save to device"
                        card.add_file(existing)
                        for sub in subtitle_files(existing):
                            card.add_file(sub)
                    progress["skipped"] += 1
                    update_status()
                    return
                for dl_log in logs:
                    dl_log.log_start(entry, title, card.identity)

                args = build_ffmpeg_args(entry, config, info, folder)
                target = entry.get("url") or entry.get("webpage_url") or url

                # MP: ignore_cleanup_errors, because on Windows a child may still hold the
                # cookie file for a moment after a cancel, which would raise PermissionError.
                with tempfile.TemporaryDirectory(prefix="ytdl_", ignore_cleanup_errors=True) as tmp:
                    cookie_copy = None
                    src = Path(self.saved_cookie_path)
                    if src.is_file():
                        cookie_copy = str(Path(tmp) / "cookies.txt")
                        shutil.copyfile(src, cookie_copy)

                    opts = {
                        **base_opts,
                        "cookiefile": cookie_copy,
                        "outtmpl": str(folder / "%(title)s.%(ext)s"),
                        **({"postprocessor_args": args} if args else {}),
                    }
                    try:
                        # MP: run_in_executor takes positional args only.
                        result = await loop.run_in_executor(
                            pool, run_isolated_download,
                            target, opts, log_path, str(vid), title)
                    except Exception as e:   # includes BrokenProcessPool
                        elog.error(f"Process execution error for {title}: {e}\n")
                        progress["failed"] += 1
                        return

                if result:
                    log_payload(result.get("id"), "VIDEO_INFO", result, card.identity, playlist_log_folder(info))
                    final = final_filepath(result)
                    for dl_log in logs:
                        dl_log.log_complete(entry, title, card.identity, final, kind)
                    if final:
                        card.add_file(final)
                        for sub in subtitle_files(Path(final).resolve()):
                            card.add_file(sub)

            queue: asyncio.Queue = asyncio.Queue()

            total = 0

            def update_status(totale=None):
                card.set_status(
                    f"Downloading {progress['done']}/{totale or total} · "
                    f"{progress['active']} active · skipped {progress['skipped']}"
                    + (f" · failed {progress['failed']}" if progress["failed"] else ""),
                    "info",
                )


            async def fill_queue():
                nonlocal total
                items = await self._expand_entries(
                    config, card, log, info, entries, output_folder)
                for item in items:
                    queue.put_nowait(item)
                total = len(items)
                update_status(totale=total)
    
            # async def fill_queue():
            #     nonlocal total
            #     """Expand playlist entries in parallel, then enqueue every video as (entry, info, folder)."""
            #     sem = asyncio.Semaphore(EXPAND_PARALLEL)
            #     n_playlists = sum(is_playlist_entry(e) for e in entries)
            #     expanded = 0

            #     async def resolve(entry: dict) -> list:
            #         nonlocal expanded
            #         if not is_playlist_entry(entry):
            #             return [(entry, info, output_folder)]

            #         playlist_url = entry["url"]
            #         try:
            #             async with sem:
            #                 info2 = await self._fetch_info(config, card, log, playlist_url)
            #         except Exception as e:
            #             log.error(f"Could not extract playlist {playlist_url}: {e}")
            #             return []

            #         expanded += 1
            #         card.set_status(f"Extracted playlist {expanded}/{n_playlists}", "info")
            #         if not info2:
            #             return []
            #         log_payload(info2.get("id"), "PLAYLIST_INFO", info2, card.identity, playlist_log_folder(info2))
            #         # Per-playlist folder. Do NOT mutate output_folder: it is shared by every task.
            #         title = str(info2.get("title") or info2.get("id"))
            #         folder = output_folder / sanitize_filename(title)
            #         return [(e, info2, folder) for e in (info2.get("entries") or []) if e]

            #     results = await asyncio.gather(*(resolve(e) for e in entries))
            #     for items in results:
            #         for item in items:
            #             total += 1
            #             queue.put_nowait(item)
            #         update_status(totale=total)

            async def worker():
                while True:
                    try:
                        tupled: tuple = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    progress["active"] += 1
                    update_status()
                    try:
                        await download_one(tupled)
                    finally:
                        progress["active"] -= 1
                        progress["done"] += 1
                        update_status()

            async def process_downloads():
                nonlocal pool
                workers = []
                try:
                    await fill_queue()
                    if total == 0:
                        log.info("No items found to download.")
                        return
                    max_parallel = min(getattr(config, "parallel_downloads", MAX_PARALLEL), total)

                    # MP: one pool per job. The event reaches the children through the
                    # initializer, because it can't be sent as a normal task argument.
                    pool = ProcessPoolExecutor(
                        max_workers=max_parallel,
                        mp_context=ctx,
                        initializer=init_worker,
                        initargs=(cancel_event,),
                    )
                    workers = [asyncio.create_task(worker()) for _ in range(max_parallel)]
                    await asyncio.gather(*workers)
                except asyncio.CancelledError:
                    log.info("Download task was cancelled or interrupted.")
                    cancel_event.set()   # children see this in their progress hook
                    raise
                finally:
                    for w in workers:
                        w.cancel()
                    if pool is not None:
                        # MP: drop queued tasks; running ones stop at their next progress tick.
                        pool.shutdown(wait=False, cancel_futures=True)

            await process_downloads()

        failed, skipped = progress["failed"], progress["skipped"]
        ok = progress["done"] - failed - skipped
        if total == 0:
            card.set_status("Nothing found to download", "warning")
        elif failed:
            color = "negative" if ok == 0 and skipped == 0 else "warning"
            card.set_status(f"Done · {ok} ok, {failed} failed, {skipped} skipped", color)
            return 1
        else:
            card.set_status("Done", "positive")
        return 0

class OnEvents:
    def __init__(self, backend: UIHelpers, status: AppStatus) -> None:
        self.backend = backend
        self.status = status
        self.chooser = cycle([0, 1])
    
    @staticmethod
    def find_current_job(children: ui.column.default_slot.children, button: ui.button, appopts: AppOpts) -> bool:
        found = False
        for child in children:
            if isinstance(child, CurrentJobCard):
                if child.config.url_entry == appopts.url_entry:
                    button.props('color=red')
                    found = True
                    break

        if found:
            button.props('color=red')
            return False
        else:
            button.props('color=third')
            return True

    @ui.refreshable
    def render_cards(self, left_cont, right_cont):
        """Render all cards stored in user storage on page load/refresh."""
        
        cards: dict = app.storage.user.get("cards", {})
        for card in cards.values():
            data = CardData(**card)
            self.rebuild_card(data, left_cont, right_cont)
        
    def rebuild_card(
        self,
        data: CardData,
        first_col: ui.column,
        second_col: ui.column,
    ):
        # Alternating column logic (assuming self.chooser exists)
        turns = next(self.chooser) if hasattr(self, "chooser") else 0
        page = second_col if turns else first_col

        try:
            path = Path(f"./logs/cards/{data.id}/")
            with open(f"{path}/{data.id}.json", "r", encoding="utf-8") as f:
                card_data = json.load(f)
                
            with open(f"{path}/{data.id}.out", "r", encoding="utf-8") as f:
                lines = f.readlines()  # Returns a list where each element is a line
        except Exception as e:
            lines = False
            logger.error(f'{e}')

        with page:
            card = CurrentJobCard(
                identity=data.id,
                title=data.title,
                description=data.description,
                status=data.status,
                color=data.color,
                config=data.config,   # B8: keep the job's settings in its saved state
                files=data.files,
                show_save=data.show_save,
            )
            
        yt_dlp_file = Path(f'{path}/{data.id}.out')
        state_file = Path(f"./logs/cards/{card.identity}/{card.identity}.json")
        card.tail = asyncio.create_task(tail_log_file(card, yt_dlp_file, state_file))

class UI:
    def __init__(self, on_events: OnEvents, status: AppStatus, backend: UIHelpers):
        self.on_events = on_events
        self.on_events.ui = self
        self.status = status
        self.backend = backend

        ui.query('.q-page').classes('bg-bg flex items-center justify-center')
        with ui.row().classes('w-full'):
            ui.button(
                text="Home",
                on_click=lambda: ui.navigate.to('/')
                ).classes('flex-1 bg-accent text-lg items-center border-[var(--q-accent)] border-4 rounded-[10px]')
            ui.button(
                text="Downloader",
                on_click=lambda: ui.navigate.to('/downloader')
                ).classes('flex-1 bg-accent text-lg items-center border-[var(--q-accent)] border-4 rounded-[10px]')

    def awsh_yt_card(self):
        status = self.status  # AppStatus instance, created inside the page function
        
        with ui.element('div').classes('w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4'):
            
            self.left_cont = ui.column().classes(
                'h-full bg-bg gap-2 flex items-center justify-center min-w-80 '
                'col-start-1    row-start-2 '
                'md:col-start-2 md:row-start-1 '
                'lg:col-start-1 lg:row-start-1 lg:row-span-2'
            )
            mid_cont = ui.column().classes(
                'h-full bg-bg flex items-center justify-center min-w-80 '
                'col-start-1 row-start-1 '
                'md:row-span-2 md:col-start-1 md:row-start-1 '
                'lg:col-span-1 lg:col-start-2 lg:row-start-1'
            )
            self.right_cont = ui.column().classes(
                'h-full bg-bg flex items-center justify-center min-w-80 '
                'col-start-1 row-start-3 '
                'md:col-start-2 md:row-start-2 '
                'lg:col-start-3 lg:row-start-1 lg:row-span-2'
            )
        
        classes_pref = "w-full flex-col md:flex-row lg:flex-row"
        with mid_cont:
            with ui.card().classes('w-full flex flex-col p-6 shadow-md border-[var(--q-accent)] border-4 rounded-[20px]'):
                ui.label('3PyD').classes('text-primary text-xl font-sans font-semibold mb-2')

                self.url_entry = ui.input(
                    label="YouTube URL",
                    placeholder='e.g., https://www.youtube.com/watch...',
                    on_change=status.on_url_change,
                ).classes('w-full'
                ).props('color=secondary input-class="text-secondary"'
                ).bind_value(status, 'url_entry')

                self.list_warn_button = ui.button(
                    on_click=status.toggle_list,
                ).classes('font-sans bg-secondary w-full my-2'
                ).bind_visibility_from(status, 'list_warn_button'
                ).bind_text_from(status, 'list_warn_button_text')

                # "Save into": a new folder, or an existing one (reuses its log, so repeats are skipped).
                # The host lists its own folders; the page only sends back a name.
                def folder_options() -> dict:
                    return {"": "New folder", **{n: n for n in existing_folders(DOWNLOAD_ROOT)}}
                options = folder_options()
                if status.save_into not in options:  # the folder was deleted or renamed
                    status.save_into = ""
                self.save_into = ui.select(options=options, label='Save into',
                ).classes('w-full'
                ).props('color=secondary'
                ).bind_value(status, 'save_into')
                self.save_into.on('popup-show', lambda: self.save_into.set_options(
                    folder_options(),
                    value=self.save_into.value if self.save_into.value in folder_options() else ""))

                with ui.row().classes("w-full grid grid-cols-1 gap-2"):
                    self.type = ui.toggle(
                        options=["Audio only", "Video"],
                    ).classes('w-full justify-center text-sm font-sans my-2'
                    ).props('spread color=third toggle-color=secondary'
                    ).bind_value(status, 'type')

                # Audio & Video Container Row (Side-by-side on desktop using flex-1)
                if status.audio_format not in NICEGUI_AUDIO_FORMATS.values():  # e.g. "ac3", no longer offered (B14)
                    status.audio_format = 'mp3'
                with ui.row().classes(f'{classes_pref} grid grid-cols-2'):
                    self.audio_format = ui.select(
                        options={v: k for k, v in NICEGUI_AUDIO_FORMATS.items()},
                        label='Audio Format',
                    ).classes('w-full'
                    ).props('color=secondary text-lg'
                    ).bind_value(status, 'audio_format'
                    ).bind_enabled_from(status, 'is_audio_format')

                    self.video_container = ui.select(
                        options={v: k for k, v in NICEGUI_VIDEO_CONTAINER.items()},
                        label='Video Container',
                    ).classes('w-full'
                    ).props('color=secondary text-lg'
                    ).bind_value(status, 'video_container'
                    ).bind_enabled_from(status, 'is_video_container')

                # Playlist Start & End Row
                with ui.row().classes(f'{classes_pref} flex-row'):
                    self.playlist_start = ui.input(
                        label='Playlist start',
                        placeholder='Default is 1',
                    ).classes('w-full flex-1'
                    ).props('color=secondary input-class="text-secondary"'
                    ).bind_value(status, 'list_start')

                    self.playlist_end = ui.input(
                        label='Playlist end',
                        placeholder="Default's empty",
                    ).classes('w-full flex-1'
                    ).props('color=secondary input-class="text-secondary"'
                    ).bind_value(status, 'list_end')

                with ui.row().classes(f'{classes_pref} flex-row items-center justify-center'):
                    self.playlist_items = ui.input(
                        label='Playlist items',
                        placeholder='1,3,7 or 1-7 or 1,3,5-7 (Default is None)',
                    ).classes('w-full flex-1'
                    ).props('color=secondary input-class="text-secondary"'
                    ).bind_value(status, 'list_items')
                    
                    self.global_logger = ui.checkbox(
                        text='Skip if downloaded anywhere',
                        ).classes('w-full items-center justify-center flex-1'
                        ).props('color=secondary'
                        ).bind_value(status, 'global_logger'
                        ).tooltip('On: skip anything already in 3PyD-Downloads/logs. '
                                  'Off: skip only what is already in the chosen folder.')

                # Audio Quality & Hint Row
                with ui.row().classes(f'{classes_pref} flex-row'):
                    self.audio_quality = ui.number(
                        label="MP3 Quality",
                        placeholder="Default & Max is 320 Kbps",
                        min=0, max=320, precision=0,
                    ).classes('w-full flex-1 pb-2 pt-2'
                    ).props('color=secondary input-class="text-secondary"'
                    ).bind_value(status, 'audio_quality'
                    ).bind_enabled_from(status, 'is_audio_quality')

                    self.audio_quality_hint = ui.label(
                    ).classes('w-40 font-sans font-normal text-info text-center'
                    ).bind_visibility_from(status, 'is_audio_quality_hint'
                    ).bind_text_from(status, 'audio_quality_hint')

                # Mono Audio & Metadata Row
                with ui.row().classes(f'w-full grid grid-cols-2 items-center '):
                    self.is_mono_checkbox = ui.checkbox(
                        'Mono Audio',
                    ).classes('w-full justify-center pt-2 pb-2'
                    ).props('color=secondary'
                    ).bind_value(status, 'is_mono_checkbox'
                    ).tooltip('Mono only applies when the audio is converted, e.g. to mp3. '
                              '"Original video" and audio already in the chosen format stay stereo.')

                    self.is_mono_button = ui.button(
                        color='third',
                        on_click=status.toggle_mono_quality,
                    ).classes('w-full justify-center'
                    ).bind_visibility_from(status, 'is_mono_button'
                    ).bind_text_from(status, 'is_mono_text')

                with ui.card().classes('w-full md:flex-1 gap-2 p-4'):
                    with ui.row().classes('items-center justify-center w-full'):
                        self.is_embed_metadata = ui.checkbox(
                            text='Embed Metadata',
                            on_change=status.toggle_lyrics_and_genre,
                        ).props('color=secondary'
                        ).bind_value(status, 'is_embed_metadata')

                        self.lyrics = ui.checkbox(
                            'Append lyrics',
                        ).props('color=secondary'
                        ).bind_value(status, 'is_lyric')

                    for attr, label in (('meta_genre', 'Genere'),
                                        ('meta_artist', 'Artist'),
                                        ('meta_album',  'Album')):
                        setattr(self, attr, ui.input(
                            label=label,
                            placeholder="Default's empty",
                        ).classes('w-full'
                        ).props('color=secondary input-class="text-secondary"'
                        ).bind_value(status, attr
                        ).bind_enabled_from(status, 'is_embed_metadata'))

                # Browse & Count Buttons Row
                with ui.row().classes(f'{classes_pref}'):
                    self.check_settings = ui.button(
                        text="Check settings",
                        on_click=lambda e: self.backend.check_settings(self.check_settings, self.left_cont, self.right_cont)
                    ).classes('w-full md:flex-1 font-sans').props('no-caps color=third')
                    
                    self.check_download = ui.button(
                        text="Check download",
                        on_click=lambda e: self.backend.check_download(self.left_cont, self.right_cont)
                    ).classes('w-full md:flex-1 font-sans').props('no-caps color=third')

                # Validate & Reset Buttons Row
                with ui.row().classes(f'{classes_pref}'):
                    self.validate_cookie_button = ui.button(
                        'Validate Cookie', on_click=lambda e: self.backend.run_cookie_validation(self.left_cont, self.right_cont)
                    ).classes('w-full md:flex-1 font-sans').props('no-caps color=third')
                    
                    self.reset_pref = ui.button(
                        'Reset defaults', on_click=lambda e: status.reset()
                    ).classes('w-full md:flex-1 font-sans').props('no-caps color=third')

                self.download_button = ui.button(
                    text='Start Download',
                    on_click=lambda e: self.backend.start_download(self.left_cont, self.right_cont)
                ).classes('w-full mt-2 font-sans').props('color=secondary')
                
            return self.left_cont, self.right_cont
    
    def theme_selector_card(self):
        def _on_theme_changed(e):
            app.storage.user['theme_key'] = e.value
            ui.notification(f"Theme changed to {e.value} Reloading...")
            new_theme = e.value
            apply_theme(new_theme)
        
        with ui.card().classes('w-100 p-6 space-y-4 shadow-lg border-[var(--q-accent)] border-4 rounded-[20px]'):
            ui.label('NiceGUI Theme Selector').classes('text-xl text-primary font-bold')

            ui.label('Sample Elements:').classes('text-sm font-semibold')
            with ui.row():
                ui.button('Primary', color='primary')
                ui.button('Secondary', color='secondary')
                ui.button('Third', color='third')
                ui.button('Accent', color='accent')
                ui.button('background', color='bg').props('text-color=primary')
                ui.button('dark', color='dark')
                ui.button('info', color='info')
                ui.button('warning', color='warning')

            with ui.row().classes('items-center gap-2'):
                ui.checkbox('Enable option').props('color=secondary')
                ui.switch('Status toggle').props('color=secondary')

            with ui.row():
                ui.input(
                    label='Sample Entry Field',
                    placeholder='Type something...'
                    ).props('color=secondary input-class="text-secondary"'
                    ).bind_value(app.storage.user, 'Sample Entry Field')
                ui.radio(
                    options=["Option 1", "Option 2"],
                    value="Option 1"
                ).props('color=secondary')
                
            with ui.row():
                ui.button('Success', color='positive', on_click=lambda: ui.notify('Job completed!', type='positive'))
                ui.button('Danger', color='negative', on_click=lambda: ui.notify('Error occurred!', type='negative'))

            # Theme Switcher Dropdown
            ui.separator().props('color=accent')
            ui.select(
                options={k: v['name'] for k, v in NICEGUI_THEMES.items()},
                value=app.storage.user['theme_key'],
                label='Select Theme',
                on_change=_on_theme_changed
            ).classes('w-full'
            ).props('color=secondary popup-content-class="bg-bg text-secondary border-[var(--q-accent)] border-4 rounded-[10px]" input-class="text-red" '
            )

    def network_card(self, is_local: bool):
        """LAN switch. Only usable from the host computer itself."""
        with ui.card().classes('w-100 p-6 space-y-4 shadow-lg border-[var(--q-accent)] border-4 rounded-[20px]'):
            ui.label('Network').classes('text-xl text-primary font-bold')
            ui.label(f"Now: {'open to devices on the network' if LAN_ACTIVE else 'this computer only'}")
            if LAN_FLAG:
                ui.label('Started with --lan, so LAN stays on until the app is started without it.')
                return
            if not is_local:
                ui.label('Open this page on the host computer to change this.').classes('text-info')
                return

            switch = ui.switch('Allow devices on my network (LAN)',
                               value=bool(make_config_toml().get('lan', False))).props('color=secondary')
            note = ui.label().classes('text-info')
            restart = ui.button('Restart now', color='third',
                                on_click=lambda: (ui.notify('Restarting...'),
                                                  ui.timer(0.5, request_restart, once=True)))

            def refresh():
                pending = switch.value != LAN_ACTIVE
                running = sum(not t.done() for t in RUNNING_JOBS.values())
                if not pending:
                    note.text = ''
                elif DEV_MODE:
                    note.text = 'Saved. Restart the app by hand to apply (--dev mode).'
                else:
                    note.text = 'Saved. Restart to apply.' + (
                        f' {running} running job(s) will be stopped.' if running else '')
                restart.set_visibility(pending and not DEV_MODE)

            def on_change(e):
                edit_toml_key(key='lan', value=bool(e.value))
                refresh()

            switch.on_value_change(on_change)
            refresh()

def main():
    """Helper function to initialize the backend and UI stack for the current page session."""
    user_status = AppStatus()
    backend = UIHelpers(user_status)
    on_events = OnEvents(backend, user_status)
    return UI(on_events, user_status, backend)

@ui.page('/downloader')
def downloader():
    with frame('3PyD · Downloader'):
        ui = main()
        left_cont, right_cont = ui.awsh_yt_card()
        ui.on_events.render_cards(left_cont=left_cont, right_cont=right_cont)

@ui.page('/')
def index(request: Request):
    with frame('3PyD'):
        ui = main()
        ui.theme_selector_card()
        ui.network_card(is_local=request.client is not None and request.client.host in LOCAL_ADDRESSES)

ui.run(
    host="0.0.0.0" if LAN_ACTIVE else "127.0.0.1",
    port=12313,
    reload=DEV_MODE,
    storage_secret=load_storage_secret(),
    )

if _restart_requested:  # set by the network switch's "Restart now"
    os.execv(sys.executable, [sys.executable, *sys.argv])