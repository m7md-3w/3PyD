# 3PyD

Local web UI (NiceGUI) around yt-dlp and ffmpeg. Personal project being prepared for a public GitHub release.

**Read [docs/roadmap.md](docs/roadmap.md) first**: it holds the plan, the current phase and open decisions.

## Run
`uv run main.py`, then open http://localhost:12313 (downloader at `/downloader`).
- `--lan`: also accept other devices on the network. Saved alternative: the switch on the home page (`lan` in `config.toml`).
- `--dev`: auto-reload on code changes. Without it, the home page switch can restart the app.
- On first run the app creates `config.toml` and `.storage_secret`. Both are git-ignored.
Needs Python 3.14+, and ffmpeg + ffprobe on PATH or in `bin/`. There are no automated tests yet.

## Code map
| File | Role |
|---|---|
| `main.py` | Entry point, pages, UI layout, job flow (`UIHelpers.start_download_as`), yt-dlp/ffmpeg options |
| `download_worker.py` | Runs one download in a child process. Keep it free of UI imports |
| `helpers.py` | `AppStatus` (per-user form state), `CurrentJobCard`, `DownloadLogger` (skip already downloaded) |
| `common.py` | Format lists, payload logging, leftovers from the tkinter UI |
| `schemes.py` | Pydantic models: `AppOpts` (one job's settings), `CardData` |
| `css_themes.py` | Themes and page frame |
| `extra-tools/` | Standalone scripts: `check_balance.py` (find one-sided audio, `--fix`), `mono.py` (and the original `mono-160kps.sh`) |
| `tkinter_main.py`, `archieve/` | Old code, not used by the app |

Flow: form -> `AppOpts` -> fetch info -> expand playlists -> up to 4 worker processes -> yt-dlp -> ffmpeg -> job folder `3PyD-Downloads/<date>.<rand4>.<title>/` (or the "Save into" folder). Each card keeps its job's file list for "Save to device".

## Docs map
- [docs/roadmap.md](docs/roadmap.md): plan and decisions
- [docs/review/findings.md](docs/review/findings.md): short list of known issues
- [docs/review/proposed-fixes.md](docs/review/proposed-fixes.md): each issue explained, with its suggested fix and status
- [docs/guides/usage.md](docs/guides/usage.md): user guide (form, folders/logs, LAN, cookies, extra tools)
- [docs/guides/ffmpeg.md](docs/guides/ffmpeg.md): copy vs re-encode, what each option does
- [docs/guides/updating-yt-dlp.md](docs/guides/updating-yt-dlp.md): manual updates, common errors, bundled QuickJS
- [docs/legal.md](docs/legal.md): notice and third-party licences (also `bin/licenses/`)

## Rules
- Explain before changing: describe the issue, its effect and the fix, then wait for the owner's approval.
- The owner is happy with the code as it is: make small, targeted changes, no rewrites.
- Never print, commit or log the contents of `cookies.txt`. It is a live login session.
- Keep the README and guides in step when behaviour changes. Supported platforms: Linux x86-64 and Windows x64.
- Keep this file short. Details go in `docs/`, with one line here for each main entry.
- yt-dlp silently ignores option names it doesn't know. Check names against the installed version.
