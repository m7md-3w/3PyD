try:  # only the old tkinter UI needs these; the web app runs without tkinter
    import tkinter as tk
    from tkinter import filedialog
except ImportError:
    tk = filedialog = None
import sys
import os
import threading
from yt_dlp import YoutubeDL
from yt_dlp.utils import sanitize_filename
from datetime import datetime, timedelta, timezone, date
from pydantic import BaseModel, ValidationError, Field, ConfigDict, Json
from pathlib import Path
import tomllib
import tomli_w
import json
import logging
import time

BASE_DIR = Path(__file__).resolve().parent
JSON_PATH = BASE_DIR / "config.json"
TOML_PATH = BASE_DIR / "config.toml"
ENV_PATH = BASE_DIR / ".env"

GLOBAL_LOGGING_LEVEL = logging.INFO

def setup_global_logging():
    """Call this ONCE at the absolute start of your main program.
    Sets up global console logging and isolates file logs.
    """
    
    log_format = '%(asctime)s - %(levelname)s - [%(name)s] [%(filename)s:%(lineno)d] - %(message)s'
    
    logging.basicConfig(
        level=GLOBAL_LOGGING_LEVEL,
        format=log_format,
        handlers=[logging.StreamHandler(sys.stderr)],
    )

logger = logging.getLogger(__name__)

# Needs: json, time, Path, BaseModel, sanitize_filename (yt_dlp.utils), logger

def playlist_log_folder(info: dict) -> str | None:
    """Folder name for a playlist's JSON files; None for a single video (file goes in the card root)."""
    if info.get("_type") != "playlist":
        return None
    return sanitize_filename(f"{info.get('title')}")

def log_payload(
        id: str,
        action: str,
        data: dict | str | BaseModel | list | None,
        card_id,
        folder=None,
):
    """Writes payload data to ./logs/cards/<card_id>[/<folder>]/<id>.json (overwrites)."""
    logs_dir = Path(f"./logs/cards/{card_id}")
    if folder:
        logs_dir /= folder
    logs_dir.mkdir(parents=True, exist_ok=True)

    if id in (None, ""):
        # A missing id would otherwise collapse every such payload into "None.json".
        logger.warning(f"log_payload({action}): no id, using a unique name")
        id = f"unknown_{time.time_ns()}"
    filepath = logs_dir / f"{sanitize_filename(str(id))}.json"

    if isinstance(data, BaseModel):
        data = data.model_dump()

    text = json.dumps(data, indent=2, default=str) if isinstance(data, (dict, list)) else str(data)

    try:
        filepath.write_text(text, encoding="utf-8")  # "w": one valid JSON document per file
    except Exception as e:
        logger.error(f"Failed to write to log file {filepath}: {e}")


# ---------------- call sites ----------------

# 1) In resolve(), after `if not info2: return []`  (log info2, not the top-level info):
#
#       log_payload(info2.get("id"), "PLAYLIST_INFO", info2, card.identity, playlist_log_folder(info2))
#
#    (drop the old `if info2:` wrapper, it is redundant after the early return)

# 2) In download_one(), where `info` is the playlist info from the tuple:
#
#       log_payload(result.get("id"), "VIDEO_INFO", result, card.identity, playlist_log_folder(info))

# 3) Optional, once in start_download_as() right after the first _fetch_info succeeds:
#
#       log_payload(info.get("id"), "TOP_LEVEL_INFO", info, card.identity, playlist_log_folder(info))


def log_terminal(
    id: str,
    data: str
    ):
    logs_dir = "./logs/jobs/"
    os.makedirs(logs_dir, exist_ok=True)  # Ensures directory exists
    clean_order_id = str(id or "unknown_order")
    filepath = os.path.join(logs_dir, f"{clean_order_id}.json")
    
    try:
        with open(filepath, "a", encoding="utf-8") as f:
            f.write(data)
    except Exception as e:
        logger.error(f"Failed to write to log file {filepath}: {e}")

NICEGUI_VIDEO_CONTAINER = {
    "original video (auto)": "original video",
    "mp4 - Recommended": "mp4",
    "mkv - High quality": "mkv",
    "mov - Apple format": "mov",
    "webm - Smaller size": "webm",
    "flv - Legacy format": "flv",
    "avi - Old format": "avi",
}
NICEGUI_AUDIO_FORMATS = {
    "mp3 - Widely supported": "mp3",
    "wav - Lossless (More space!)": "wav",
    "aac": "aac",
    "opus": "opus",
    "vorbis - (.ogg)": "vorbis",
    "flac": "flac",
    "alac": "alac",
}

def make_world_writable(path: Path, is_directory: bool = False):
    """Gives read and write permissions to all users on the system."""
    try:
        # 0o777 for folders (needs execute permission to enter them)
        # 0o666 for files (read/write only)
        mode = 0o777 if is_directory else 0o777
        os.chmod(path, mode)
    except Exception as e:
        pass  # Fail silently if permissions can't be modified

def make_config_toml():
    try:
        if not TOML_PATH.exists():
            raise FileNotFoundError

        with open(TOML_PATH, "rb") as f:
            toml_config = tomllib.load(f)
        logger.info("✅ Successfully loaded 'config.toml'.")
        return toml_config

    except FileNotFoundError:
        logger.warning("⚠️ 'config.toml' not found. Generating default template...")
        
        default_toml = (
            'last_theme = "ocean_dark"\n'
        )
        try:
            with open(TOML_PATH, "w", encoding="utf-8") as f:
                f.write(default_toml)
            logger.info(f"📁 Created default template at: {TOML_PATH}")
            
            # Parse it into a dict to return right away
            return tomllib.loads(default_toml)
        except Exception as e:
            logger.error(f"Failed to create config.toml: {e}")
            return {}
            
    except Exception as e:
        logger.error(f"Cannot find a config file, or the config is faulty! {e}")
        return {}

def edit_toml_key(file_path: str | Path = TOML_PATH, key: str = "last_theme", value: str = "ocean_dark") -> None:
    """Edits or adds a key-value pair in an existing TOML file."""
    path = Path(file_path)
    
    # Read existing config (or start empty if file missing)
    data = make_config_toml() if path.exists() else {}
    
    # Update key
    data[key] = value
    
    # Write updated config back
    with open(path, "wb") as f:
        tomli_w.dump(data, f)
    logger.info(f"Updated '{key}' to '{value}' in '{path}'")

# Tkinator stuff

class Awsh_Theme:
    warning = "#fff170"
    bg = "#2e2e2e" # Was called Grey
    fg = "#ffffff"
    entry_bg = "#3e3e3e" # Should be a bit lighter than bg color. @ Was called light_grey
    entry_fg = "#ffffff"
    entry_cursor = "#ffffff"
    buttons = "#555555"
    notes = "#707070"

    dark_grey = "#1e1e1e"

class LogWindow:
    def __init__(self, logs_window):
        self.text_widget = logs_window
        # Define tags for colors
        self.text_widget.tag_config("INFO", foreground=Awsh_Theme.fg)
        self.text_widget.tag_config("ERROR", foreground="red")
        self.text_widget.tag_config("DEBUG", foreground="blue")

    def write(self, text, tag="INFO"):
        if text.strip():  # Avoid empty lines
            self.text_widget.insert(tk.END, text, tag)
            self.text_widget.see(tk.END)

    def flush(self):
        pass  # Required for sys.stdout/sys.stderr
    
class StderrWrapper:
    def __init__(self, logger):
        self.logger = logger
    def write(self, text):
        self.logger.write(text, tag="ERROR")
    def flush(self):
        pass