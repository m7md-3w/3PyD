import os
import sys
import json
import yt_dlp
from yt_dlp import YoutubeDL
from common import *
import logging
import asyncio
from nicegui import ui, run, app
from pathlib import Path
import tomllib
import tomli_w
from schemes import AppOpts, Config, CardData
import csv
import platform
import io
import glob
import time
import copy
import threading
import zipfile
from nicegui import run
from yt_dlp.utils import sanitize_filename

# Root of all downloads. "Save to device" refuses any file outside it.
DOWNLOAD_ROOT = Path(AppOpts.model_fields["output_entry"].default).resolve()

class LogRedirector(io.TextIOBase):
    def __init__(self, log_element, original_stream):
        self.log = log_element
        self.original_stream = original_stream

    def write(self, buf):
        # 1. Forward to original stream (terminal/console)
        self.original_stream.write(buf)
        self.original_stream.flush()
        
        # 2. Append non-empty strings to ui.log
        text = buf.strip()
        if text:
            self.log.push(text)
            
    def flush(self):
        self.original_stream.flush()
        
class DownloadLogger:
    """
    Tracks downloads in two CSV files:
      downloads_in_progress.log : id, title, card_id
      downloads_completed.log   : id, title, card_id, filepath, kind
    kind is e.g. "audio/mp3" or "video/mp4": audio and video of one clip are separate.
    filepath is relative to the folder that holds logs/, so a folder can be moved,
    or its log lines copied to another folder's log, and still work.
    A video only counts as "already downloaded" if it is logged as completed
    AND (when a filepath was recorded) that file still exists.
    Old rows have no filepath/kind: they match any kind and are trusted.
    """

    def __init__(self, log_dir: str = "logs"):
        self.log_dir = log_dir  # created on first write, so a job that only skips leaves no empty folder
        self.base_dir = Path(log_dir).resolve().parent
        self.in_progress_file = os.path.join(log_dir, "downloads_in_progress.log")
        self.completed_file = os.path.join(log_dir, "downloads_completed.log")
        self._lock = threading.Lock()

    # ------------------------------ helpers ------------------------------
    @staticmethod
    def _video_id(video_info: dict) -> str | None:
        """None when there is no usable id: such an entry can't be tracked, so it is never logged."""
        vid = video_info.get("id")
        return str(vid) if vid else None

    @staticmethod
    def _read_rows(path: str) -> list[list[str]]:
        if not os.path.exists(path):
            return []
        with open(path, "r", encoding="utf-8", newline="") as f:  # newline="" is required by csv
            return [row for row in csv.reader(f) if row]

    @staticmethod
    def _write_rows(path: str, rows: list[list[str]]) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
        os.replace(tmp, path)  # atomic: a crash can't leave a half-written log

    @staticmethod
    def _append_row(path: str, row: list[str]) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(row)

    @staticmethod
    def _row(vid: str, video_info: dict, title, card_id) -> list[str]:
        return [
            vid,
            str(title if title is not None else video_info.get("title") or ""),
            str(card_id if card_id is not None else video_info.get("card_id") or ""),
        ]

    @staticmethod
    def _kind(row: list[str]) -> str:
        return row[4] if len(row) > 4 else ""

    def _rel(self, filepath) -> str:
        if not filepath:
            return ""
        path = Path(filepath).resolve()
        try:
            return os.path.relpath(path, self.base_dir)
        except ValueError:  # e.g. another drive on Windows
            return str(path)

    def _abs(self, stored: str) -> Path:
        path = Path(stored)
        return path if path.is_absolute() else self.base_dir / path

    # ------------------------------- public -------------------------------
    def log_start(self, video_info: dict, title: str = None, card_id: str = None):
        """Record a video as in progress (replaces any stale row for the same id)."""
        vid = self._video_id(video_info)
        if vid is None:
            return
        row = self._row(vid, video_info, title, card_id)
        with self._lock:
            rows = [r for r in self._read_rows(self.in_progress_file) if r[0] != vid]
            rows.append(row)
            self._write_rows(self.in_progress_file, rows)

    def log_complete(self, video_info: dict, title: str = None, card_id: str = None,
                     filepath: str = None, kind: str = ""):
        """Move a video from in-progress to completed, remembering the final file."""
        vid = self._video_id(video_info)
        if vid is None:
            return
        row = self._row(vid, video_info, title, card_id) + [self._rel(filepath), kind]
        same = lambda r: r[0] == vid and self._kind(r) in ("", kind)
        with self._lock:
            in_progress = self._read_rows(self.in_progress_file)
            remaining = [r for r in in_progress if r[0] != vid]
            if len(remaining) != len(in_progress):
                self._write_rows(self.in_progress_file, remaining)

            completed = self._read_rows(self.completed_file)
            if any(same(r) for r in completed):  # re-download: replace the old record
                completed = [r for r in completed if not same(r)] + [row]
                self._write_rows(self.completed_file, completed)
            else:
                self._append_row(self.completed_file, row)

    def find(self, video_id: str, kind: str = "") -> tuple[bool, Path | None]:
        """(already downloaded?, its file if known). A logged file that is gone doesn't count."""
        if not video_id:
            return False, None
        vid = str(video_id)
        with self._lock:
            rows = self._read_rows(self.completed_file)
        for row in rows:
            if row[0] != vid:
                continue
            row_kind = self._kind(row)
            if row_kind and kind and row_kind != kind:
                continue  # e.g. logged as audio, now asked for video
            filepath = row[3] if len(row) > 3 else ""
            if not filepath:
                return True, None  # older rows have no filepath: trust them
            path = self._abs(filepath)
            if path.exists():
                return True, path
        return False, None

    def already_downloaded(self, video_id: str, kind: str = "") -> bool:
        return self.find(video_id, kind)[0]

    def export_csv(self, path="downloads_completed.csv"):
        """Export completed downloads to a properly formatted CSV file."""
        rows = self._read_rows(self.completed_file)
        if not rows:
            return
        with open(path, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(["Video ID", "Title", "Card ID", "File", "Type"])
            writer.writerows(r + [""] * (5 - len(r)) for r in rows)

class Stored[T]:
    def __init__(self, default=None):
        self.default = default

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, owner=None) -> T:
        if obj is None:
            return self
        if self.name not in obj.store:
            obj.store[self.name] = copy.deepcopy(self.default)
        return obj.store[self.name]
    
    def __set__(self, obj, value):
        obj.store[self.name] = value

class AppStatus:
    # ---- persisted state (only what the user actually controls) ----
    type              = Stored('Audio only')       # "Audio only" | "Video"
    audio_format      = Stored('mp3')
    audio_quality     = Stored(320)
    audio_quality_old = Stored(None)               # set => mono preset is active
    video_container   = Stored(None)
    is_mono_checkbox  = Stored(False)
    is_embed_metadata = Stored(False)
    meta_genre       = Stored(None)
    meta_artist       = Stored(None)
    meta_album        = Stored(None)
    is_lyric          = Stored(False)
    save_into         = Stored("")                 # "" = new folder
    url_entry         = Stored(None)
    old_url           = Stored(None)               # set => list was removed
    list_start        = Stored(1)
    list_end          = Stored(None)
    list_items        = Stored(None)
    global_logger     = Stored(True)
    cards = Stored({})

    def __init__(self):
        # Only place app.storage.user is touched. Must run inside a page function.
        self.store = app.storage.user
        
    # ---- derived state (never stored, never out of sync) ----
    @property
    def is_audio_only(self) -> bool:
        return self.type.lower() == "audio only"

    @property
    def is_mp3(self) -> bool:
        return self.audio_format.lower() == "mp3"

    @property
    def audio(self) -> bool:
        return self.is_audio_only

    @property
    def video(self) -> bool:
        return not self.is_audio_only

    is_audio_format    = is_audio_only             # alias for UI binding
    is_video_container = video

    @property
    def is_audio_quality(self) -> bool:
        return self.is_audio_only and self.is_mp3

    @property
    def audio_quality_hint(self) -> str:
        if not self.is_audio_only:
            return "To enable set type to <AUDIO ONLY>"
        if not self.is_mp3:
            return "To enable change Audio Format to mp3"
        return ""

    @property
    def is_audio_quality_hint(self) -> bool:
        return bool(self.audio_quality_hint)

    @property
    def is_mono_button(self) -> bool:
        return self.is_audio_quality and bool(self.is_mono_checkbox)

    @property
    def is_mono_text(self) -> str:
        return "Retrieve last value?" if self.audio_quality_old is not None else "Set MP3 to 160 kbps?"

    @property
    def list_warn_button_text(self) -> str | None:
        url = self.url_entry or ""
        if self.old_url and "&list=" not in url:
            return "Retrieve list?"
        if "&list=" in url:
            return "Remove list?"
        return None

    @property
    def list_warn_button(self) -> bool:
        return self.list_warn_button_text is not None

    @classmethod
    def defaults(cls) -> dict:
        """Default of every Stored field, collected from the class."""
        return {n: d.default for n, d in vars(cls).items() if isinstance(d, Stored)}

    def reset(self, *names, **overrides):
        """
        reset()                          -> everything back to defaults
        reset('audio_format', 'type')    -> only these fields back to defaults
        reset(audio_quality=192)         -> everything to defaults, except this one
        """
        values = self.defaults()
        if not names:
            values.pop("cards", None)  # B13: resetting the form must not delete the job cards
        if names:
            values = {k: v for k, v in values.items() if k in names}
        unknown = (set(names) | set(overrides)) - set(self.defaults())
        if unknown:
            raise AttributeError(f"Not Stored fields: {sorted(unknown)}")
        values.update(overrides)
        for key, value in values.items():
            setattr(self, key, value)
            
    # ---- actions (the only handlers you really need) ----
    def toggle_list(self, _=None):
        if self.list_warn_button_text == "Remove list?":
            self.old_url = self.url_entry
            self.url_entry = self.url_entry.split("&list=")[0]
        else:
            self.url_entry = self.old_url
            self.old_url = None

    def toggle_mono_quality(self, _=None):
        if self.audio_quality_old is None:
            self.audio_quality_old = self.audio_quality
            self.audio_quality = 160
        else:
            self.audio_quality = self.audio_quality_old
            self.audio_quality_old = None

    def toggle_lyrics_and_genre(self, e=None):
        on = bool(getattr(e, "value", False))
        self.is_lyric = on
        self.meta_genre = (self.meta_genre or "music") if self.is_embed_metadata else self.meta_genre

    def on_url_change(self, e):
        if not e.value:
            self.old_url = None   # avoids a stale "Retrieve list?" button

# Running job of each card, by card ID. Lives outside the card so that a card
# rebuilt after a page reload can still find (and cancel) its job.
RUNNING_JOBS: dict[str, asyncio.Task] = {}

class CurrentJobCard(ui.card):

    def __init__(
        self,
        identity: str,
        title: str,
        description: str,
        status: str = "Waiting",
        log: str | None = None,
        config: AppOpts=None,
        task: asyncio.Task = None,
        color: str = "info",
        tail: asyncio.Task = None,
        files: list[str] | None = None,
        show_save: bool = False,
    ):
        super().__init__()
        # Mark as not initialized yet so setters don't trigger saves during setup
        self._is_initialized = False
        self.files = list(files or [])
        self.show_save = show_save

        self.config = config
        self.identity = identity
        self.tail = tail
        if task is not None:  # a rebuilt card must not clear its running job
            self.task = task
        self.description = f"Card ID:{self.identity}"

        # Apply styling
        self.classes(
            "w-full p-6 shadow-md border-[var(--q-accent)] border-4 rounded-[20px]"
        )

        with self:
            # Header Row: Title & Status Badge
            with ui.row().classes("w-full justify-between items-center mb-2"):
                self.title_label = ui.label("").classes(
                    "text-xl font-bold text-primary"
                )
                self.status_badge = ui.badge("").props("color=info")

            self.description_label = ui.label("").classes("text-sm mb-4")
            ui.separator().classes("mb-4")
            ui.label("Job Console").classes(
                "text-xs font-bold uppercase tracking-wider mb-1"
            )

            # Built-in ui.log component (excluded from auto-save)
            self.console = ui.log(max_lines=100).classes(
                "w-full h-50 bg-bg text-green-400 font-mono text-xs p-3 rounded-lg shadow-inner"
            )

            with ui.row().classes("w-full flex-1 gap-6 mt-2 justify-center"):
                if show_save:
                    ui.button("Save to device", on_click=self.save_to_device
                              ).classes("bg-secondary text-white")
                ui.button(
                    "Remove card?",
                    on_click=lambda: [
                        self.set_status("Completed", color),
                        self.delete_card(5),
                    ],
                ).classes("bg-secondary text-white")

        self.title = title
        self.description = description
        self.status = status
        self.color = color

        self._is_initialized = True

    # ==========================================
    # AUTO-SAVE CORE LOGIC
    # ==========================================
    def save_self(self):
        """Automatically called whenever title, description, or status changes."""
        if not getattr(self, "_is_initialized", False):
            return  # Skip saving while __init__ is still running

        # Build data object (excluding console/log)
        data = CardData(
            id=self.identity,
            title=self.title,
            description=self.description,
            status=self.status,
            color=self.color,
            config=self.config,
            files=self.files,
            show_save=self.show_save,
        )

        # 1. Save to individual JSON file
        try:
            dir = Path(f"./logs/cards/{self.identity}/")
            dir.mkdir(parents=True, exist_ok=True)
            with open(
                f"{dir}/{self.identity}.json", "w", encoding="utf-8"
            ) as f:
                f.write(data.model_dump_json(indent=2))
        except Exception as e:
            print(f"Error saving card file for {self.identity}: {e}")

        # 2. Update user session storage
        cards = dict(app.storage.user.get("cards", {}))
        cards.pop(str(data.id), None)

        dumped = data.model_dump(mode="json")
        cards[str(data.id)] = dumped
        app.storage.user["cards"] = cards

    # ==========================================
    # PROPERTIES & SETTERS (With Auto-Save Hook)
    # ==========================================
    @property
    def task(self) -> asyncio.Task | None:
        return RUNNING_JOBS.get(self.identity)

    @task.setter
    def task(self, value: asyncio.Task | None):
        if value is None:
            RUNNING_JOBS.pop(self.identity, None)
            return
        RUNNING_JOBS[self.identity] = value
        key = self.identity
        # Forget the job when it ends, unless a newer one replaced it.
        value.add_done_callback(
            lambda t: RUNNING_JOBS.pop(key, None) if RUNNING_JOBS.get(key) is t else None)

    @property
    def title(self) -> str:
        return self._title

    @title.setter
    def title(self, value: str):
        self._title = value
        if hasattr(self, "title_label") and self.title_label:
            self.title_label.set_text(value)
        self.save_self()  # Triggers auto-save

    @property
    def description(self) -> str:
        return self._description

    @description.setter
    def description(self, value: str):
        self._description = value
        if hasattr(self, "description_label") and self.description_label:
            self.description_label.text = value
        self.save_self()  # Triggers auto-save

    @property
    def status(self) -> str:
        return self._status

    @status.setter
    def status(self, value: str):
        self._status = value
        if hasattr(self, "status_badge") and self.status_badge:
            self.status_badge.text = value
        self.save_self()  # Triggers auto-save
        
    @property
    def log(self) -> str:
        return self._log

    @log.setter
    def log(self, value: str):
        self._log = value
        if hasattr(self, "console") and self.console:
            self.console.push(
                value
            )
        # Notice: `self.save_self()` is intentionally not used here! As .log files are avail.

    # ==========================================
    # HELPER & ASYNC METHODS
    # ==========================================

    def set_status(self, status: str, color: str = "info"):
        """Convenience method to change status and badge color simultaneously."""
        self.status = (
            status  # Automatically updates text and triggers auto-save via setter
        )
        if hasattr(self, "status_badge") and self.status_badge:
            self.status_badge.props(f"color={color}")

    # ---------------------------- save to device ----------------------------
    def add_file(self, path) -> None:
        """Remember a file of this job (new download, or one found already downloaded)."""
        path = str(Path(path).resolve())
        if path not in self.files:
            self.files.append(path)
            self.save_self()

    def _state_dir(self) -> Path:
        return Path(f"./logs/cards/{self.identity}")

    def _job_files(self) -> list[Path]:
        """Files to send, read from the saved state: after a page reload the job
        keeps updating the old card object, not this one. Only files inside the
        download folder are allowed."""
        files = self.files
        try:
            state = json.loads((self._state_dir() / f"{self.identity}.json").read_text(encoding="utf-8"))
            files = state.get("files") or files
        except (OSError, json.JSONDecodeError):
            pass
        allowed = []
        for f in files:
            path = Path(f).resolve()
            if path.is_relative_to(DOWNLOAD_ROOT) and path.is_file():
                allowed.append(path)
        return allowed

    @staticmethod
    def _build_zip(files: list[Path], dest: Path) -> Path:
        """Stored, not compressed: media is already compressed."""
        base = Path(os.path.commonpath([f.parent for f in files]))
        tmp = dest.with_suffix(".zip.tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
            for f in files:
                z.write(f, f.relative_to(base))
        os.replace(tmp, dest)
        return dest

    async def save_to_device(self):
        files = self._job_files()
        if not files:
            ui.notify("No files to send yet.", type="warning")
            return
        if len(files) == 1:
            ui.download.file(files[0])
            return
        ui.notify(f"Preparing a zip of {len(files)} files...")
        dest = self._state_dir() / f"{self.identity}.zip"
        dest.parent.mkdir(parents=True, exist_ok=True)
        await run.io_bound(self._build_zip, files, dest)
        name = sanitize_filename(self.title or self.identity) + ".zip"
        ui.download.file(dest, filename=name)

    def calculate_future_timestamp(self, seconds_from_now: int) -> float:
        return time.time() + seconds_from_now

    def delete_card(self, time_sec):
        asyncio.create_task(self._delete_card(time_sec))

    async def _delete_card(self, time_seconds: int):
        left = self.calculate_future_timestamp(time_seconds)

        if self.task and not self.task.done():
            self.set_status(f"Cancelling task!", "red")
            self.task.cancel()
        if self.tail:
            self.set_status(f"Cancelling tail!", "red")
            self.tail.cancel()
            
        while True:
            remaining = int(left - time.time())
            if remaining <= 0:
                break
            if self:
                self.set_status(f"Removing in {remaining}s", "red")
            await asyncio.sleep(1)
        if self:
            cards = dict(app.storage.user.get("cards", {}))
            cards.pop(str(self.identity), None) # Removes the key if it exists
            app.storage.user["cards"] = cards # Save it back if using NiceGUI storage
            (self._state_dir() / f"{self.identity}.zip").unlink(missing_ok=True)
            try:
                self.delete()
            except Exception as e:
                pass
