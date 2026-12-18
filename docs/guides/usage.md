# Using 3PyD

## Start
```
uv run main.py           # only this computer can open it
uv run main.py --lan     # phones and other devices on your network can open it too
uv run main.py --dev     # restarts on code changes (for development)
```
Then open http://localhost:12313. The downloader is the **Downloader** page.

## The downloader form
| Field | What it does |
|---|---|
| **YouTube URL** | A video, playlist or channel link |
| **Remove list? / Retrieve list?** | Shown when a video link also carries a playlist (`&list=`). It removes that part to download just the video, or puts it back |
| **Save into** | **New folder** (default), or one of your existing download folders. Choosing an existing folder adds new videos to it and skips those already there. It goes back to "New folder" after each job starts |
| **Audio only / Video** | Download just the sound, or the video |
| **Audio Format** | mp3, aac, opus, etc. (audio only) |
| **Video Container** | mp4, mkv, etc. Leave on "original video" for the fastest result |
| **Playlist start / end** | Download only part of a playlist, e.g. start 5, end 10 |
| **Playlist items** | Pick items: `1,3,7`, `1-7` or `1,3,5-7` |
| **Skip if downloaded anywhere** | On: skip anything ever downloaded. Off: skip only what's already in the chosen folder. See [folders and logs](#folders-and-logs) (see below)|
| **MP3 Quality** | mp3 bitrate, 320 by default. Other formats are saved as downloaded when possible, otherwise at ffmpeg's default ([details](ffmpeg.md#audio-only)) |
| **Mono Audio** | Mix both sides into one. **Set MP3 to 160 kbps?** is a shortcut that sets a matching bitrate, and clicking it again restores the previous value |
| **Embed Metadata** | Writes tags into the file. Genre, Artist and Album are optional |
| **Append lyrics** | Saves the video's subtitles as an `.srt` file next to it |

What each audio and video option does to the file is explained in the [ffmpeg guide](ffmpeg.md).

### Buttons
- **Check settings**: shows the settings the next job will use.
- **Check download**: lists how many videos a link contains and their total length, without downloading.
- **Validate Cookie**: tests your cookies file (see [cookies](#cookies)).
- **Reset defaults**: puts the form back to its defaults. Job cards are kept.
- **Start Download**: starts the job.

## Job cards
Each job gets a card with a live console and a status. The status reports progress, skipped and failed downloads, and ends with "Done" or "Failed".
- **Save to device**: sends the job's files to the browser you're using: one file as it is, several as a `.zip` (archived, not compressed). Files skipped because you already had them are included. On a phone, they land in Downloads.
- **Remove card?**: cancels the job if it's running, then removes the card after 5 seconds. Files already downloaded stay on disk.

Cards survive page reloads.

## Folders and logs
```
3PyD-Downloads/
├── logs/                                   shared log: every download
├── 2026-12-18.4821.My Playlist/            one folder per job: <date>.<4 random digits>.<title>
│   ├── logs/                               this folder's own log
│   ├── Song one.mp3
│   └── Song two.mp3
└── 2026-12-18.0917.A Channel/
    ├── Playlist A/                         a channel's playlists get subfolders
    └── Playlist B/
```
Every download is recorded in both its folder's log and the shared log.
The logs are plain CSV text: video id, title, card id, file path and type (e.g. `audio/mp3`). Paths are stored relative to the folder, so you can move or rename folders, or copy lines from one log to another.
A logged file that was deleted from disk is downloaded again next time.

The app's own logs (console output, cards) are in the app's `logs/` folder, separate from your downloads.

## Using it from your phone (LAN)
1. Start with `uv run main.py --lan`, or on the **Home** page, under **Network**, turn on "Allow devices on my network" and click **Restart now**. The switch only appears when the page is opened on the computer running the app.
2. At startup the app prints its network address, e.g. `http://192.168.1.20:12313`. Open that on your phone.
3. Your firewall may block the phone. On Linux with ufw, allow only your home network, adjusting the range to yours: `sudo ufw allow from 192.168.1.0/24 to any port 12313 proto tcp`. Windows asks the first time.

There is no password, so anyone on the same network can use the app. Only turn LAN on at home. **Never** expose it to the internet through port forwarding.

## Cookies
Most videos download without cookies. Age-restricted or members-only videos, and "Sign in to confirm you're not a bot" errors, need cookies from a logged-in browser.

1. Export your YouTube cookies in Netscape format. yt-dlp explains how, and how to keep them valid: [Exporting YouTube cookies](https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies).
2. Save the file as `cookies.txt` in the app's folder. It must be in Netscape format (the first line starts with `# Netscape` or `# HTTP`).
3. Click **Validate Cookie**.

Notes:
- `cookies.txt` gives access to your account: never share or commit it. It's already in `.gitignore`.
- Downloading heavily with a logged-in account can get that account flagged. A secondary account is safer.
- yt-dlp may create or update `cookies.txt` by itself. That's normal.

## Extra tools
Standalone scripts in [`extra-tools/`](../../extra-tools/):
- `check_balance.py <folder>` lists files that play louder on one side. `--fix` converts them to mono after asking.
- `mono.py <files or folders>` converts to mono in place, keeping cover art, tags and the file's date.

## Updating
See [Keeping yt-dlp up to date](updating-yt-dlp.md).
