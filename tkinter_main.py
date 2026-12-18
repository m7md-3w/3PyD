import os
import sys
import threading
import json
import yt_dlp
from yt_dlp import YoutubeDL
import tkinter as tk
from tkinter import filedialog, messagebox, ttk, font
import ctypes
import platform
from pygments.styles.dracula import background, foreground
from common import *
import csv
import glob
import time
from pathlib import Path
import logging
import asyncio

try:
    GLOBAL_LOGGING_LEVEL = logging.INFO
    def setup_global_logging():
        """Call this ONCE at the absolute start of your main program.
        Sets up global console logging and isolates file logs for each bot.
        """
        
        log_format = '%(asctime)s - %(levelname)s - [%(name)s] [%(filename)s:%(lineno)d] - %(message)s'
        
        # 1. Set up the root logger to handle CONSOLE ONLY
        logging.basicConfig(
            level=GLOBAL_LOGGING_LEVEL,
            format=log_format,
            handlers=[logging.StreamHandler(sys.stderr)]
        )
    setup_global_logging()
    logger = logging.getLogger(__name__)
except Exception as e:
    print(f"Logger error: {e}")

try:
    BASE_DIR = Path(__file__).resolve().parent
    SYSTEM = platform.system() + platform.release()
    if SYSTEM !="Windows11":
        RUNTIME = BASE_DIR / "bin" / "quickjs-linux-x86_64-2026-06-04" / "qjs"
    else:
        RUNTIME = BASE_DIR / "bin" / "quickjs-win-x86_64-2026-06-04" / "qjs.exe"
    logger.info(f"Runtime path: {RUNTIME}")
    logger.info(f"System: {SYSTEM}")
    logger.info(f"Base Dir: {BASE_DIR}")
except Exception as e:
    logger.error(f"Error: {e}")

class StderrWrapper:
    def __init__(self, logger):
        self.logger = logger

    def write(self, text):
        self.logger.write(text, tag="ERROR")

    def flush(self):
        pass

class DownloadLogger:
    def __init__(self, log_dir: str = "logs"):
        self.log_dir = log_dir
        os.makedirs(log_dir, exist_ok=True)
        self.in_progress_file = os.path.join(log_dir, "downloads_in_progress.log")
        self.completed_file = os.path.join(log_dir, "downloads_completed.log")

    def log_start(self, video_info):
        """Add video info to in-progress log"""
        video_id = video_info.get("id", "unknown")
        title = video_info.get("title", "unknown")
        entry = f"""{video_id},{title}\n"""
        with open(self.in_progress_file, "a", encoding="utf-8") as f:
            f.write(entry)

    def log_complete(self, video_info):
        """Move video from in-progress to completed"""
        video_id = video_info.get("id", "unknown")
        title = video_info.get("title", "unknown")
        entry = f"""{video_id},{title}\n"""

        # Remove from in-progress
        if os.path.exists(self.in_progress_file):
            with open(self.in_progress_file, "r", encoding="utf-8") as f:
                lines = f.readlines()
            with open(self.in_progress_file, "w", encoding="utf-8") as f:
                for line in lines:
                    if not line.startswith(video_id):
                        f.write(line)

        # Add to completed
        with open(self.completed_file, "a", encoding="utf-8") as f:
            f.write(entry)

    def already_downloaded(self, video_id):
        """Check if a video is already in completed log"""
        if not os.path.exists(self.completed_file):
            return False
        with open(self.completed_file, "r", encoding="utf-8") as f:
            return any(line.startswith(video_id) for line in f)

    def export_csv(self, path="downloads_completed.csv"):
        """Export completed downloads to CSV"""
        if not os.path.exists(self.completed_file):
            return
        with open(self.completed_file, "r", encoding="utf-8") as f:
            entries = [line.strip().split(" | ") for line in f]

        with open(path, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(["Video ID", "Title"])
            writer.writerows(entries)

class UIHelpers:
    saved_cookie_path = os.path.join(os.getcwd(), "cookies.txt")

    @staticmethod
    def browse_folder(output_entry=None):
        folder = filedialog.askdirectory()
        if folder:
            if output_entry:
                output_entry.delete(0, tk.END)
                output_entry.insert(0, folder)
            return folder
        else:
            print("No folder has been selected!\n", file=sys.stderr)
        return None

    @classmethod
    def ask_for_cookie(cls):
        """Ask user to select a cookie file and save it in project root."""
        cookie_path = filedialog.askopenfilename(
            title="Please provide a cookie file (Netscape format preferred)."
        )
        if not cookie_path:
            print("3wsh_YT_downloader Error: No cookie file has been selected!", file=sys.stderr)
            return None
        # Save in project root
        with open(cookie_path, "rb") as src, open(cls.saved_cookie_path, "wb") as dst:
            dst.write(src.read())
        # Convert if necessary
        if not cls.is_netscape_format(cls.saved_cookie_path):
            cls.convert_to_netscape(cls.saved_cookie_path)
        return cls.saved_cookie_path

    @staticmethod
    def is_netscape_format(file_path):
        """Check if the cookie file is in Netscape format."""
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            first_line = f.readline()
        return "Netscape" in first_line

    @staticmethod
    def convert_to_netscape(file_path):
        """Convert JSON-style cookies to Netscape format."""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError:
            raise ValueError("Unsupported cookie format.")

        with open(file_path, "w", encoding="utf-8") as f:
            f.write("# Netscape HTTP Cookie File\n")
            for cookie in data:
                domain = cookie.get("domain") or cookie.get("host") or ""
                flag = "TRUE" if domain.startswith(".") else "FALSE"
                path = cookie.get("path", "/")
                secure = "TRUE" if cookie.get("secure") else "FALSE"
                expires = str(cookie.get("expiry") or cookie.get("expirationDate") or 0)
                name = cookie.get("name")
                value = cookie.get("value")
                f.write(f"{domain}\t{flag}\t{path}\t{secure}\t{expires}\t{name}\t{value}\n")

    @classmethod
    def validate_cookie(cls, url="https://www.youtube.com/watch?v=LXb3EKWsInQ"):
        """Simple cookie validation."""
        print("Validating cookies...\n")

        if not os.path.exists(cls.saved_cookie_path):
            print("Error: Cookie file not found!\n", file=sys.stderr)
            return False

        # Read cookie file to check basic validity
        try:
            with open(cls.saved_cookie_path, 'r', encoding='utf-8') as f:
                content = f.read()
            # Check if it looks like a Netscape format cookie
            if "# Netscape" not in content and "# HTTP" not in content:
                print("Error: Cookie file format appears invalid\n", file=sys.stderr)
                return False
            # Check for YouTube domain cookies
            if ".youtube.com" not in content and "youtube.com" not in content:
                print("Warning: Cookie file doesn't contain YouTube cookies\n", file=sys.stderr)
                return False
        except Exception:
            print("Error: Could not read cookie file\n", file=sys.stderr)
            return False

        try:
            ydl_opts = {
                "cookies": cls.saved_cookie_path,
                "quiet": True,
                "skip_download": True,
                "ignoreerrors": False,
                "js_runtimes": {
                    "quickjs": {
                        "path": str(RUNTIME)
                    }
                }
            }
            with YoutubeDL(ydl_opts) as ydl:
                # Test with a YouTube video
                info = ydl.extract_info(url, download=False)
                # Filter out None/0 resolutions
                formats = info.get('formats', [])
                real_formats = []
                for f in formats:
                    vcodec = f.get('vcodec', 'none')
                    # Skip storyboards and non-video
                    if vcodec == 'none' or 'images' in str(vcodec).lower():
                        continue
                    # Skip MHTML formats
                    if f.get('ext') == 'mhtml':
                        continue
                    # Skip formats with height < 144 (usually audio-only or invalid)
                    if f.get('height', 0) < 144:
                        continue
                    real_formats.append(f)
                
                # Now analyze the filtered formats
                if not real_formats:
                    print("⚠️ No valid video formats found\n")
                    return False
                
                # Get unique resolutions
                resolutions = {f.get('height', 0) for f in real_formats}
                resolutions = {r for r in resolutions if r > 0}
                if not resolutions:
                    print("⚠️ No valid resolutions found\n")
                    return False
                max_res = max(resolutions)
                print(f"Available resolutions: {sorted(resolutions)} \n")
                print(f"Maximum resolution: {max_res}p\n")

                # If we get here without 403 error, cookies are likely working
                print("Cookies validated successfully, and you can download every video you want!\n")
                return True
                    
        except Exception as e:
            print(f"Error: Failed to validate cookies. {e}\n", file=sys.stderr)
            return False

class UI:
    def __init__(self, root):
        self.root = root
        self._setup_window()
        self._setup_styles()

        # Build UI Sections
        self._build_header()
        self._build_options()
        self._build_download_options()
        self._build_post_process_options()
        self._build_metadata_options()
        self._build_actions()
        self._build_logs()

    def _setup_window(self):
        print("Loading title...")
        self.root.title("3wsh YouTube Downloader 2.0")
        if self.root.title:
            print("Title loaded successfully!")

        try:
            print("Loading icon...")
            icon_file = tk.PhotoImage(file="Icons/Screenshot 2025-08-20 130801.png")
            self.root.iconphoto(False, icon_file)
            if icon_file:
                print("Icon loaded successfully!")
        except tk.TclError as e:
            tk.PhotoImage(None)
            print(f"Couldn't find an icon. Defaulting to Tkinter's icon. Error info: {e}")

        self.root.configure(bg=Awsh_Theme.bg)

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure(
            "Dark.TCombobox",
            fieldbackground=Awsh_Theme.entry_bg,
            background=Awsh_Theme.entry_bg,
            foreground=Awsh_Theme.fg
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[('disabled', Awsh_Theme.entry_bg)],
            background=[('disabled', Awsh_Theme.entry_bg)],
            foreground=[('disabled', Awsh_Theme.entry_bg)],
            selectbackground=[('readonly', Awsh_Theme.entry_bg)],
            selectforeground=[('readonly', Awsh_Theme.entry_fg)],
            bordercolor=[('focus', Awsh_Theme.entry_fg)]
        )

    def _build_header(self):
        # YouTube URL Label & Entry
        url_label = tk.Label(
            self.root,
            text="YouTube URL:",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
        )
        url_label.grid(row=0, column=0, sticky="we")

        self.url_entry = tk.Entry(
            self.root,
            width=50,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.fg,
            insertbackground=Awsh_Theme.entry_cursor
        )
        self.url_entry.grid(row=0, column=1, columnspan=2, pady=5, sticky="w")

        # Playlist detector
        self.list_detector = tk.Label(
            self.root,
            text="",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.warning,
        )
        self.list_detector.grid(row=0, column=3, columnspan=2, sticky="w")

        def detect_lists(event=None):
            url = str(self.url_entry.get().strip())
            if "list=" in url:
                self.list_detector.config(text="Playlist detected!", fg=Awsh_Theme.warning)
                self.count_list.config(state="normal")
            else:
                self.list_detector.config(text="")
                self.count_list.config(state="disabled")

        self.url_entry.bind("<KeyRelease>", detect_lists)

    def _build_options(self):
        type_label = tk.Label(
            self.root,
            text="Type:",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
            justify="left",
        )
        type_label.grid(row=1, column=0, sticky="we")

        self.mode = tk.StringVar(value="audio")

        audio_radio_button = tk.Radiobutton(
            self.root,
            text="Audio only",
            variable=self.mode,
            value="audio",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
            selectcolor=Awsh_Theme.bg
        )
        audio_radio_button.grid(row=1, column=1, sticky="w")

        video_radio_button = tk.Radiobutton(
            self.root,
            text="Video",
            variable=self.mode,
            value="video",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
            selectcolor=Awsh_Theme.bg
        )
        video_radio_button.grid(row=1, column=2, sticky="w")

        audio_video_description_label = tk.Label(
            self.root,
            text="Video or audio.",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.notes
        )
        audio_video_description_label.grid(row=1, column=3, sticky="w")

        output_folder_label = tk.Label(
            self.root,
            text="Output Folder:",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg
        )
        output_folder_label.grid(row=2, column=0, sticky="we")

        self.output_entry = tk.Entry(
            self.root,
            width=50,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.fg,
            insertbackground=Awsh_Theme.entry_cursor
        )
        self.output_entry.grid(row=2, column=1, columnspan=2, sticky="w")

        browse_button = tk.Button(
            self.root,
            text="Browse",
            command=lambda: UIHelpers.browse_folder(self.output_entry),
            bg=Awsh_Theme.buttons,
            fg=Awsh_Theme.fg
        )
        browse_button.grid(row=2, column=3, padx=20, sticky="w")

    def _build_download_options(self):
        self.dl_frame = tk.LabelFrame(
            self.root,
            text="Download Options",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg
        )
        self.dl_frame.grid(row=3, column=0, columnspan=4, padx=5, pady=5, sticky="w")

        playlist_start = tk.Label(
            self.dl_frame,
            text="Playlist Start:",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg
        )
        playlist_start.grid(row=1, column=0, sticky="w")

        self.playlist_start_entry = tk.Entry(
            self.dl_frame,
            width=5,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.fg,
            insertbackground=Awsh_Theme.entry_cursor
        )
        self.playlist_start_entry.insert(0, "1")
        self.playlist_start_entry.grid(row=1, column=1, sticky="w", padx=5)

        playlist_start_description_label = tk.Label(
            self.dl_frame,
            text="Default is (1).",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.notes
        )
        playlist_start_description_label.grid(row=1, column=2, sticky="w")

        playlist_end_label = tk.Label(
            self.dl_frame,
            text="Playlist End:",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg
        )
        playlist_end_label.grid(row=2, column=0, sticky="w")

        self.playlist_end_entry = tk.Entry(
            self.dl_frame,
            width=5,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.fg,
            insertbackground=Awsh_Theme.entry_cursor
        )
        self.playlist_end_entry.grid(row=2, column=1, sticky="w", padx=5)

        playlist_end_description = tk.Label(
            self.dl_frame,
            text="Default is None",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.notes,
            justify="left",
            anchor="w"
        )
        playlist_end_description.grid(row=2, column=2, sticky="w")

        playlist_items = tk.Label(
            self.dl_frame,
            text="Playlist items:",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
        )
        playlist_items.grid(row=3, column=0, sticky="w")

        self.playlist_items_entry_var = tk.StringVar(value=None)
        self.playlist_items_entry = tk.Entry(
            self.dl_frame,
            width=30,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.fg,
            insertbackground=Awsh_Theme.entry_cursor,
            textvariable=self.playlist_items_entry_var
        )
        self.playlist_items_entry.grid(row=3, column=1, sticky="w", padx=5)
        self.playlist_items_entry_var.trace_add("write", self.toggle_playlist_items)
        self.toggle_playlist_items()

        playlist_items_description = tk.Label(
            self.dl_frame,
            text="Example: 1,3,7 or 5-14 or 1,3,5-7",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.notes,
            justify="left",
            anchor="w",
        )
        playlist_items_description.grid(row=3, column=2, sticky="w")

    def _build_post_process_options(self):
        self.pp_frame = tk.LabelFrame(
            self.root,
            text="Post-Process Options",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg
        )
        self.pp_frame.grid(row=4, column=0, columnspan=6, pady=5, sticky="w")

        video_container = tk.Label(
            self.pp_frame,
            text="Video container: ",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg
        )
        video_container.grid(row=0, column=0, sticky="w")

        self.container_options = {
            "original video (auto)": "original video",
            "mp4 - Recommended": "mp4",
            "mkv - High quality": "mkv",
            "mov - Apple format": "mov",
            "webm - Smaller size": "webm",
            "flv - Legacy format": "flv",
            "avi - Old format": "avi",
        }
        self.container_choice = tk.StringVar(value="original video (auto)")

        self.container_combo = ttk.Combobox(
            self.pp_frame,
            textvariable=self.container_choice,
            values=list(self.container_options.keys()),
            state="readonly",
            width=24,
            style="Dark.TCombobox"
        )
        self.container_combo.grid(row=0, column=1, padx=5, sticky="w")
        self.mode.trace_add("write", self.toggle_container)
        self.toggle_container()

        video_container_description = tk.Label(
            self.pp_frame,
            text="Default is (original video).",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.notes
        )
        video_container_description.grid(row=0, column=2, sticky="w")

        video_container_requirements_label = tk.Label(
            self.pp_frame,
            text="* Type -> Video ",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.warning
        )
        video_container_requirements_label.grid(row=0, column=3, sticky="w")

        # Audio format
        pp_frame_audio_format_label = tk.Label(
            self.pp_frame,
            text="Audio Format:",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg
        )
        pp_frame_audio_format_label.grid(row=1, column=0, sticky="w")

        self.audio_formats_options = {
            "mp3 - Widely supported": "mp3",
            "wav - Loseless (More space!)": "wav",
            "aac": "aac",
            "opus": "opus",
            "vorbis - (.ogg)": "vorbis",
            "flac": "flac",
            "alac": "alac",
            "ac3": "ac3",
        }
        self.audio_format_menu_choice = tk.StringVar(value="mp3 - Widely supported")
        self.audio_format_menu = ttk.Combobox(
            self.pp_frame,
            textvariable=self.audio_format_menu_choice,
            values=list(self.audio_formats_options.keys()),
            state="readonly",
            width=24,
            style="Dark.TCombobox"
        )
        self.audio_format_menu.grid(row=1, column=1, padx=5, pady=2, sticky="w")
        self.mode.trace_add("write", self.toggle_audio_format)
        self.toggle_audio_format()

        audio_format_description_label = tk.Label(
            self.pp_frame,
            text="Default is (mp3).",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.notes
        )
        audio_format_description_label.grid(row=1, column=2, sticky="w")

        audio_format_requirements_label = tk.Label(
            self.pp_frame,
            text="* Type -> Audio only",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.warning
        )
        audio_format_requirements_label.grid(row=1, column=3, sticky="w")

        audio_quality = tk.Label(
            self.pp_frame,
            text="Audio quality (kbps):",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg
        )
        audio_quality.grid(row=2, column=0, sticky="w")

        self.audio_quality_var = tk.StringVar(value="320")
        self.audio_quality_entry = tk.Entry(
            self.pp_frame,
            textvariable=self.audio_quality_var,
            width=5,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.fg,
            insertbackground=Awsh_Theme.entry_cursor,
            disabledforeground=Awsh_Theme.notes,
            disabledbackground=Awsh_Theme.entry_bg
        )
        self.audio_quality_entry.grid(row=2, column=1, padx=5, pady=2, sticky="w")
        self.audio_format_menu_choice.trace_add("write", self.toggle_audio_quality)
        self.toggle_audio_quality()

        audio_quality_description_label = tk.Label(
            self.pp_frame,
            text="Max & default is 320.",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.notes,
            justify="left"
        )
        audio_quality_description_label.grid(row=2, column=2, sticky="w")

        self.audio_quality_requirements_label = tk.Label(
            self.pp_frame,
            text="* mp3",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.warning
        )
        self.audio_quality_requirements_label.grid(row=2, column=3, sticky="w")

        # Mono Audio
        self.mono_audio = tk.BooleanVar(value=False)
        mono_audio_button = tk.Checkbutton(
            self.pp_frame,
            text="Mono audio",
            variable=self.mono_audio,
            command=self.mono_audio_report,
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
            selectcolor=Awsh_Theme.bg,
            activebackground=Awsh_Theme.entry_bg,
            activeforeground=Awsh_Theme.entry_cursor,
            cursor="hand2"
        )
        mono_audio_button.grid(row=3, column=0, sticky="w", padx=5, pady=2)

        bold_font = font.Font(family="Segoe UI", size=9, weight="bold")
        self.mono_audio_suggest = tk.Frame(
            self.pp_frame,
            bg=Awsh_Theme.warning,
            background=Awsh_Theme.entry_bg,
        )
        self.mono_audio_suggest.grid(
            row=2,
            column=3,
            columnspan=2,
            sticky="w",
            padx=5,
            pady=2,
        )

        tk.Label(
            self.mono_audio_suggest, text="i: ", bg=Awsh_Theme.bg, fg=Awsh_Theme.warning
        ).pack(side="left")
        tk.Label(
            self.mono_audio_suggest, text="Audio quality", bg=Awsh_Theme.bg, fg=Awsh_Theme.warning, font=bold_font
        ).pack(side="left")
        tk.Label(
            self.mono_audio_suggest, text=" -> 160", bg=Awsh_Theme.bg, fg=Awsh_Theme.warning
        ).pack(side="left")

        self.mono_audio.trace_add("write", self.toggle_mono_suggest)
        self.toggle_mono_suggest()
        self.mono_audio.trace_add("write", self.toggle_audio_format_requirements_label)
        self.toggle_audio_format_requirements_label()

    def _build_metadata_options(self):
        self.meta_data_frame = tk.LabelFrame(
            self.root,
            text="Metadata Options",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
        )
        self.meta_data_frame.grid(
            row=0,
            column=5,
            rowspan=4,
            columnspan=1,
            padx=5, pady=5,
            sticky="nswe"
        )

        test_label = tk.Label(
            self.meta_data_frame,
            text="Post-Process metadata extracted\nfrom the donwloaded video",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.notes,
        )
        test_label.grid(row=0, column=0, columnspan=2, padx=5, pady=5, sticky="w")

        meta_genere = tk.Label(
            self.meta_data_frame,
            text="genere",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
        )
        meta_genere.grid(row=1, column=0, padx=5, pady=5, sticky="w")

        self.meta_genere_entry = tk.Entry(
            self.meta_data_frame,
            width=45,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.entry_fg,
            insertbackground=Awsh_Theme.entry_cursor,
        )
        self.meta_genere_entry.grid(row=1, column=1, padx=5, pady=5, sticky="w")

        meta_artist = tk.Label(
            self.meta_data_frame,
            text="Artist",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
        )
        meta_artist.grid(row=2, column=0, padx=5, pady=5, sticky="w")

        self.meta_artist_entry = tk.Entry(
            self.meta_data_frame,
            width=45,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.entry_fg,
            insertbackground=Awsh_Theme.entry_cursor
        )
        self.meta_artist_entry.grid(row=2, column=1, padx=5, pady=5, sticky="w")

        meta_album = tk.Label(
            self.meta_data_frame,
            text="Album",
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
        )
        meta_album.grid(row=3, column=0, padx=5, pady=5, sticky="w")

        self.meta_album_entry = tk.Entry(
            self.meta_data_frame,
            width=45,
            bg=Awsh_Theme.entry_bg,
            fg=Awsh_Theme.entry_fg,
            insertbackground=Awsh_Theme.entry_cursor
        )
        self.meta_album_entry.grid(row=3, column=1, padx=5, pady=5, sticky="w")

        self.embed_meta = tk.BooleanVar(value=False)
        embed_meta_button = tk.Checkbutton(
            self.pp_frame,
            text="Embed Metadata",
            variable=self.embed_meta,
            command=self.embed_meta_report,
            bg=Awsh_Theme.bg,
            fg=Awsh_Theme.fg,
            selectcolor=Awsh_Theme.bg,
            activebackground=Awsh_Theme.entry_bg,
            activeforeground=Awsh_Theme.entry_cursor,
            cursor="hand2"
        )
        embed_meta_button.grid(row=3, column=1, sticky="w", padx=5, pady=2)

    def _build_actions(self):
        start_button = tk.Button(
            self.root,
            text="Start Download",
            command=self.download,
            bg=Awsh_Theme.buttons,
            fg=Awsh_Theme.fg
        )
        start_button.grid(row=5, column=1)

        self.count_list = tk.Button(
            self.root,
            text="Count playlist items",
            command=self.count_list_command,
            bg=Awsh_Theme.buttons,
            fg=Awsh_Theme.fg,
            state="disabled"
        )
        self.count_list.grid(row=5, column=3)

        add_cookie_button = tk.Button(
            self.root,
            text="Add cookie",
            command=UIHelpers.ask_for_cookie,
            bg=Awsh_Theme.buttons,
            fg=Awsh_Theme.fg
        )
        add_cookie_button.grid(row=5, column=0)

        validate_cookie_button = tk.Button(
            self.root,
            text="Validate cookie",
            command=self.validate_cookie_button,
            bg=Awsh_Theme.buttons,
            fg="white"
        )
        validate_cookie_button.grid(row=5, column=2)

    def _build_logs(self):
        logs_window = tk.Text(
            self.root,
            width=102,
            height=20,
            bg=Awsh_Theme.dark_grey,
        )
        logs_window.grid(row=6, column=0, columnspan=6, pady=5, sticky="w")
        self.logger = LogWindow(logs_window)
        sys.stdout = self.logger
        sys.stderr = StderrWrapper(self.logger)

    def get_audio_format(self):
        return self.audio_formats_options[self.audio_format_menu_choice.get()]

    def get_video_container(self):
        return self.container_options[self.container_choice.get()]

    async def download(self):
        async def task():
            url = self.url_entry.get().strip()
            if not url:
                print("No URL provided!\n", file=sys.stderr)
                return
            probable_urls = ["www", "youtube", "https"]
            if not any(probable in url for probable in probable_urls):
                print(f"Bad URL '{url}'\n", file=sys.stderr)
                return

            async def wait():
                print("Please wait", flush=True)
                await asyncio.sleep(0.5)
                print(".", flush=True)
                await asyncio.sleep(0.5)
                print(".", flush=True)
                await asyncio.sleep(0.5)
                print(".\n\n")
                
            asyncio.create_task(wait())

            postprocessors = []
            ffmpeg_args = []

            output_folder = self.output_entry.get() or "3wsh-YT_downloads"
            downloads_logger = DownloadLogger(log_dir=os.path.join(output_folder, "logs"))
            os.makedirs(output_folder, exist_ok=True)
            outtmpl = os.path.join(output_folder, "%(title)s.%(ext)s")

            audio_format = str(self.get_audio_format())
            audio_quality = int(self.audio_quality_entry.get() or 320)
            audio_only = True if self.mode.get() == "audio" else False
            if audio_only:
                audio_pp = {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": audio_format.lower(),
                    "preferredquality": str(audio_quality),
                }
                audio_pp = {k: v for k, v in audio_pp.items() if v is not None}
                postprocessors.append(audio_pp)

            mono = self.mono_audio.get()
            if mono:
                ffmpeg_args.extend(["-ac", "1"])

            container_format = self.get_video_container()
            if container_format == "original video" and not audio_only:
                container_format = None

            format_opt = None if audio_only else "bestvideo+bestaudio"

            if not audio_only and ffmpeg_args:
                postprocessors.append({
                    "key": "FFmpegVideoConvertor",
                    "ffmpeg_args": ffmpeg_args
                })

            try:
                playlist_start = int(self.playlist_start_entry.get() or 1)
            except ValueError as e:
                print(f"Value error! playlist_start will be set to 1. Error log: {e}")
                playlist_start = 1
            try:
                playlist_end = int(self.playlist_end_entry.get()) if self.playlist_end_entry.get() else None
            except ValueError as e:
                print(f"Value error! playlist_end will be set to None. Error log: {e}")
                playlist_end = None
            try:
                playlist_items = str(self.playlist_items_entry.get()) if self.playlist_items_entry.get() else None
            except ValueError as e:
                print(f"Value error! playlist_items will be set to None. Error log: {e}")
                playlist_items = None

            print("Setting ydl_opts_preview.\n")
            ydl_opts_extra = {}
            ydl_opts_preview = {
                "quiet": True,
                "no_warnings": True,
                "extract_flat": False,
                "playliststart": playlist_start,
                "playlistend": playlist_end,
                "playlistitems": playlist_items,
            }
            embed_metadata = self.embed_meta.get() or None
            genere = self.meta_genere_entry.get() or None
            artist = self.meta_artist_entry.get() or None
            album = self.meta_album_entry.get() or None

            try:
                with yt_dlp.YoutubeDL(ydl_opts_preview) as ydl:
                    info = ydl.extract_info(url, download=False)
                    entries = info.get("entries") or [info]

                for entry in entries:
                    if not entry:
                        continue

                    video_id = entry.get("id")
                    if downloads_logger.already_downloaded(video_id):
                        print(f"skipping {entry['title']} (already downloaded).\n\
                                Tip: remove .log files to redownload\n")
                        continue

                    if embed_metadata:
                        metadata = {
                            'title': entry.get('title'),
                            'VIDEO_ID': entry.get('id'),
                            'Source URL': entry.get('url'),
                            'DURATION_(HH:MM:SS)': entry.get('duration_string'),
                            'Was live?': entry.get('was_live'),
                            'Publisher': entry.get('channel'),
                            'PUBLISHER_ID': entry.get('channel_id'),
                            'PUBLISHER_URL': entry.get('channel_url'),
                            'UPLOAD_DATE': entry.get('upload_date'),
                            'Unix': entry.get('timestamp'),
                            'genre': str(genere),
                            'artist': str(artist),
                            'album': str(album),
                            'encoded_by': '3wsh YT_Downloader'
                        }
                        video_ffmpeg_args = ffmpeg_args.copy()
                        for key, value in metadata.items():
                            if value:
                                video_ffmpeg_args.extend(['-metadata', f'{key}={value}'])
                                print(f'{key} = {value}\n')

                        ydl_opts_extra = {}
                        if video_ffmpeg_args:
                            ydl_opts_extra["postprocessor_args"] = video_ffmpeg_args

                    ydl_opts = {
                        "outtmpl": outtmpl,
                        "postprocessors": postprocessors,
                        "format": format_opt,
                        "playliststart": playlist_start,
                        "playlistend": playlist_end,
                        "playlistitems": playlist_items,
                        "quite": False,
                        "no_warnings": False,
                        **ydl_opts_extra
                    }

                    downloads_logger.log_start(entry)

                    try:
                        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                            ydl.download([entry.get('webpage_url' or url)])

                        if not glob.glob(os.path.join(output_folder, f"*{video_id}*.part")):
                            downloads_logger.log_complete(entry)
                            print(f"Successfully downloaded: {entry.get('title', 'Unknown')}")
                        else:
                            print(f"Incomplete download for {entry.get('title', 'Unknown')}.\n\
                                This video is not marked as downloaded\n")
                    except Exception as e:
                        print(f"Failed: {entry.get('title', 'Unknown')}.\nError details: {e}\n", file=sys.stderr)
                        continue

                print("Finished downloading!\n")
                return 0

            except yt_dlp.DownloadError as e:
                print(f"Download failed: {e}\n", file=sys.stderr)
                return 1
            except KeyboardInterrupt:
                print("Operation canceled by user\n", file=sys.stderr)
                return 130
            except Exception as e:
                print(f"Unexpected error: {e}", file=sys.stderr)
                return 2

        threading.Thread(target=task, daemon=True).start()

    def count_list_command(self):
        url = str(self.url_entry.get().strip())
        if not url:
            print("No URL provided!\n", file=sys.stderr)
            return
        probable_urls = ["www", "youtube", "https"]
        if not any(probable in url for probable in probable_urls):
            print("This may not be a valid url!\n", file=sys.stderr)
            return
        if "list=" not in url:
            print("No playlist detected in the provided URL!", file=sys.stderr)
            return

        def task():
            try:
                ydl_opts = {
                    'quiet': True,
                    'no_warnings': True,
                }
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    print("Please wait, loading playlist items count...\n")
                    list_items = ydl.extract_info(url, download=False)
                    res_list = {
                        'list count': list_items.get('playlist_count'),
                        'list entries': list_items.get('n_entries'),
                        'list title': list_items.get('title'),
                    }
                    for key, value in res_list.items():
                        print(f"{key} : {value}\n")
                    return True
            except Exception as e:
                print(f"Unexpected error: {e}\n", file=sys.stderr)

        threading.Thread(target=task, daemon=True).start()

    def toggle_audio_format_requirements_label(self, *_):
        if self.mono_audio.get():
            self.audio_quality_requirements_label.grid_remove()
        else:
            self.audio_quality_requirements_label.grid()

    def mono_audio_report(self):
        print(f"Mono audio set to {self.mono_audio.get()}\n")

    def embed_meta_report(self):
        print(f"Embed metadata is set to {self.embed_meta.get()}\n")

    def toggle_mono_suggest(self, *_):
        if self.mono_audio.get():
            self.mono_audio_suggest.grid()
        else:
            self.mono_audio_suggest.grid_remove()

    def toggle_audio_quality(self, *args):
        keyword = ["mp3", "wav"]
        choice = self.audio_format_menu_choice.get()
        found = any(word in choice for word in keyword)

        if not found:
            self.audio_quality_entry.config(state="disabled")
        else:
            self.audio_quality_entry.config(state="normal")

    def toggle_playlist_items(self, *_):
        is_playlist_items = self.playlist_items_entry_var.get()

        if is_playlist_items:
            self.playlist_start_entry.delete(0, tk.END)
            self.playlist_start_entry.insert(0, "0")

            self.playlist_end_entry.delete(0, tk.END)
            self.playlist_end_entry.insert(0, "0")
        else:
            self.playlist_start_entry.delete(0, tk.END)
            self.playlist_start_entry.insert(0, "1")

            self.playlist_end_entry.delete(0, tk.END)

    def toggle_container(self, *_):
        if self.mode.get() == "audio":
            self.container_combo.config(state="disabled")
        else:
            self.container_combo.config(state="readonly")

    def toggle_audio_format(self, *args):
        if self.mode.get() == "video":
            self.audio_format_menu.config(state="disabled")
        else:
            self.audio_format_menu.config(state="readonly")

    def start_button(self):
        print("I am the start button!\n")
        self.download()

    def validate_cookie_button(self):
        def task():
            UIHelpers.validate_cookie()

        threading.Thread(target=task, daemon=True).start()

#if __name__ == "__main__":
async def main():
    if SYSTEM == "Windows11":
        ctypes.windll.shcore.SetProcessDpiAwareness(True)
        print("System is Windows 11. DpiAwareness is set to True.")
    else:
        root_temp = tk.Tk()
        root_temp.tk.call('tk', 'scaling', 1.5)
        root_temp.destroy()

    root = tk.Tk()
    ui = UI(root)
    root.mainloop()

asyncio.run(main())