# Code review findings

Reviewed 2026-12-18 at commit `96fc2bc`. For what is fixed, see the status of each entry in proposed-fixes.md.
Short list only. Causes and suggested fixes are in [proposed-fixes.md](proposed-fixes.md).
"Checked" means tested or confirmed in the installed library's source. "Read" means found by reading our code only.

## Before publishing
| Issue | Where | Basis |
|---|---|---|
| Two old cookie files with YouTube login cookies are in the git history, on both branches. They differ from the current `cookies.txt` | commits up to `7ed3b10` | Checked |
| The app listens on all network interfaces, so other devices on the network may be able to use it | `ui.run` in `main.py` | Checked |
| The storage secret is hardcoded | `ui.run` in `main.py` | Read |
| `.nicegui/`, `metadata.json` and `archieve/` are ignored but still tracked (44 files) | `.gitignore` | Checked |

## Bugs
| Issue | Where | Basis |
|---|---|---|
| "Playlist items" does nothing: the option is `playlist_items`, not `playlistitems` | `_fetch_info` | Checked |
| "Audio only" downloads the video too, then discards it: `format` is `None`, which means best video + audio. Should be `bestaudio/best` | `start_download_as` | Checked |
| "Append lyrics" does nothing: `is_lyric` never reaches the job config | `_current_config` | Read |
| The app won't start if ffmpeg lacks NVIDIA support (`h264_nvenc`), though nothing uses it | `require_encoders` call | Read |
| A job shows "Done" even if downloads failed | `download_one` | Read |
| If fetching info fails, the card stays on "Extracting info". With an empty or bad URL it stays on "Loading..." | `start_download_as` | Read |
| A deleted file is never downloaded again, because its path is never recorded | `log_complete` call | Read |
| A video saved as audio is then skipped when requested as video (tracked by id only) | `DownloadLogger` | Read |
| The in-progress log stores the folder as the title | `log_start` call | Read |
| A playlist title containing `/` creates nested folders | `output_folder_for`, `start_download_as` | Read |
| Playlist start/end also applies to each playlist inside a channel | `_expand_entries` | Read |
| After a channel's playlists are read, "Remove card?" no longer cancels the downloads | `_fetch_info` overwrites `card.task` | Checked |
| "Mono" is ignored when the audio is copied rather than re-encoded | `build_ffmpeg_args` | Checked |
| After a page reload, "Remove card?" can't cancel a running download | `rebuild_card` | Read |

## Worth improving
- Converting video to another container always re-encodes, which is slow and loses quality. Copying the streams (remuxing) is often enough.
- `mypy`, `pyside6`, `pywebview` and `pygments` are not used by the app. `pygments` is used only by the old tkinter UI.
- `common.py` imports tkinter, so the web app fails on systems without it.
- `requirements.txt` duplicates `pyproject.toml`, and `yt-dlp.conf` is not used.
- The bundled `qjs` covers Linux x86_64 and Windows only, so macOS needs its own.
- The web UI has no way to add a cookie file. That existed only in the tkinter version.
