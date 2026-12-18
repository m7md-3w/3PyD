# Proposed fixes

For each issue: what is wrong, what it causes, and the suggested fix.
**Nothing here is applied until the owner approves it.** Status: `proposed` -> `approved` -> `done`.

*(tested)* means reproduced, or confirmed in the installed yt-dlp/NiceGUI. The rest come from reading our code.

## A. Downloads do the wrong thing

### A1. "Audio only" downloads the video too *(tested)* - done
- **Issue:** for audio we pass `format: None`. yt-dlp reads that as "use the default", which is best video + best audio.
- **Causes:** the full video is downloaded, the audio is extracted, and the video is deleted. Wasted time and data.
- **Fix:** use `"bestaudio/best"`: the best audio stream, or a combined file if there is no separate audio. One line in `start_download_as`.

### A2. "Playlist items" is ignored *(tested)* - done
- **Issue:** we send `playlistitems`, but the option is called `playlist_items`. yt-dlp ignores unknown names without a warning.
- **Causes:** asking for items `1,3,7` downloads the whole playlist.
- **Fix:** correct the name in `_fetch_info`. Do it together with A3.

### A3. Playlist range is applied twice - done
- **Issue:** for a channel's playlists page, start/end is applied to the list of playlists, then again inside each playlist.
- **Causes:** "start at 3" skips the first 2 playlists and also the first 2 videos of every remaining one. After A2, items would do the same.
- **Fix:** apply the range only to the link the user pasted, and take the playlists inside it whole.

### A4. "Append lyrics" does nothing - done
- **Issue:** the checkbox value is never copied into the job's settings in `_current_config`.
- **Causes:** no subtitles are ever requested.
- **Fix:** add the missing `is_lyric` line. This saves a separate `.srt` file next to the media, in English if available, and only for videos with human-made subtitles. Embedding it or using auto-generated captions would be a later feature.

### A5. "Mono" is sometimes ignored *(ffmpeg behaviour tested)* - done (note on the checkbox)
- **Issue:** ffmpeg can only change the number of channels when it re-encodes. When it copies the audio as is, it ignores the mono option without an error.
- **Causes:** the file stays stereo for "original video", and for audio that is already in the chosen format (often opus).
- **Fix:** smallest option: show a note that mono only works when the audio is converted. Fuller option: force a re-encode when mono is ticked. I suggest the note first.

### A6. Changing the video container always re-encodes *(tested)* - done
- **Issue:** we use yt-dlp's "convert" step, which rebuilds the video. "Remux" only moves the same streams into a new container.
- **Causes:** slow, CPU-heavy conversions and some quality loss.
- **Fix:** remux for `mp4` and `mkv`, which accepted every codec I tried (VP9, AV1, H.264). Keep converting for the rest: `mov` and `avi` rejected VP9 and AV1, and `webm` rejected H.264.
- **Trade-offs:** some older players can't play VP9 or AV1 inside `mp4`. Mono on video must still convert, because of A5.

## B. The app misreports or loses track

### B1. Channel downloads can't be cancelled *(pattern tested)* - done
- **Issue:** `card.task` should point to the whole job, but each "fetch info" step overwrites it with its own short task.
- **Causes:** after a channel's playlists are read, "Remove card?" cancels a finished task. The card goes away but the downloads continue.
- **Fix:** don't let the fetch step replace `card.task` while a job is running.

### B2. After a page reload, cancel doesn't work - done
- **Issue:** reloading builds new cards that have no link to the running job.
- **Causes:** same as B1: the card is removed, but the download continues.
- **Fix:** keep one app-wide list of running jobs by card ID, and have cancel look the job up there. It can be fixed together with B1.

### B3. Failed downloads show "Done" - done
- **Issue:** a failed video is written to the log, but not counted.
- **Causes:** a green "Done" even if every video failed.
- **Fix:** count failures and show, for example, "Done - 8 ok, 2 failed", in red if all failed.

### B4. Cards get stuck on "Loading" or "Extracting info" - done
- **Issue:** when the link is empty or wrong, or fetching fails, the job stops without updating the card.
- **Causes:** it looks like it is still working.
- **Fix:** check the link before creating the card and show a short message. Set the card to "Failed" if fetching fails.

### B5. The "already downloaded" check is unreliable - done (in E1)
- **Issue:** (1) the file's path is never saved, (2) audio and video share one record, (3) the in-progress log stores the folder where the title should be.
- **Causes:** (1) a file you deleted is never downloaded again, (2) after saving the mp3, the video is skipped, (3) a confusing log.
- **Fix:** save the final path and an audio/video tag, and pass the right title. Old records stay valid but have neither, so they keep today's behaviour.

### B6. A `/` in a playlist title creates extra folders - done
- **Issue:** the main playlist title is used as a folder name without cleaning. Inner playlists are already cleaned.
- **Causes:** "Rock / Pop" becomes `Rock /` with ` Pop` inside. On Windows, characters such as `?` or `:` can make the download fail.
- **Fix:** use the same `sanitize_filename` call in both places. Playlists with such titles will use a new folder name from then on.

## C. Startup and safety

### B7. The shared and folder logs don't see each other - done
- **Issue:** "Global logger" decided both where downloads were recorded and where the app looked, and the shared log sat in the app's `logs/` folder.
- **Causes:** a video logged in one place wasn't skipped when checking the other, so it was downloaded again.
- **Fix:**
  - Every download is now recorded in both its folder's log and the shared `3PyD-Downloads/logs/`.
  - The checkbox, now "Skip if downloaded anywhere", only picks which log decides whether to skip.
  - A job that only skips no longer leaves an empty folder.

### B8. Rebuilt cards lose their job settings - done
- **Fix:** pass the saved settings when a card is rebuilt after a reload.

### B9. No JavaScript runtime outside Linux x86-64 and Windows - deferred
- **Issue:** the app refuses to start without the bundled `qjs`, which exists only for Linux x86-64 and Windows x64.
- **Causes:** no macOS or ARM Linux support.
- **Fix (later):** fall back to Deno, Node.js or Bun when installed. The owner has put macOS out of scope for now.

### B10. `qjs.exe` can't start on Windows - done
- **Issue:** `qjs.exe` needs `libwinpthread-1.dll` next to it (checked in its import table). The DLL was bundled before, but it was dropped from `bin/`.
- **Causes:** on Windows, YouTube's JavaScript challenges can't be solved, so downloads fail.
- **Fix:** restored the DLL from git history. Its licence and QuickJS's are in `bin/licenses/`.

### B11. The MP3 quality value is applied to other formats too - done
- **Issue:** the quality box is only enabled for mp3, but its value (320 by default) is still sent for every format.
- **Causes:** aac, vorbis and other lossy formats are re-encoded at 320 kbps. The files are bigger, with no gain: YouTube audio is about 130-160 kbps.
- **Fix:** send the quality only for mp3. Other formats use ffmpeg's defaults.

### B12. With per-job folders, the album tag became the folder name - done
- **Issue:** the default album tag was the folder name, which now looks like `2026-12-18.4821.Title` (a side effect of E1).
- **Fix:** the default album is now the playlist title, and single videos get no default album.

### B13. "Reset defaults" also clears the cards - done
- **Issue:** the saved card list is stored with the form settings, so resetting them resets the list too.
- **Causes:** after a reset and a page reload, all cards are gone. Their log files stay on disk.
- **Fix:** leave `cards` out of the reset.

### B14. Choosing "ac3" makes the download fail - done
- **Issue:** ac3 was in the Audio Format list, but yt-dlp can't convert to it. The supported formats are aac, alac, flac, m4a, mp3, opus, vorbis and wav.
- **Fix:** removed ac3. A saved session that still says ac3 falls back to mp3.

### C1. The app needs NVIDIA support to start - done
- **Issue:** startup stops if ffmpeg lacks the `h264_nvenc` encoder, but nothing uses it.
- **Causes:** the app won't open for anyone whose ffmpeg was built without it, including Mac users.
- **Fix:** remove the check. Bring it back as an optional feature if we add GPU conversion.

### C2. Choose who can reach the app *(default tested)* - done
- **Issue:** NiceGUI listens on all network interfaces by default, and the app has no login.
- **Causes:** today anyone on the same Wi-Fi, firewall permitting, can open the app and start downloads that use your cookies.
- **Fix:** add a choice of who can reach the app:
  - **Off (default):** `uv run main.py` listens on `127.0.0.1`, so only this computer can open it.
  - **LAN on:** `uv run main.py --lan` listens on `0.0.0.0`, so your phone and other devices on the network can open it, and so can Tailscale devices.
  - NiceGUI prints the addresses to use at startup, for example `http://192.168.1.20:12313`.
- **How it is applied:** one argument check before `ui.run`, which picks the `host` value. It uses `--lan` because the address is fixed at startup, so turning LAN on or off means restarting the app. Auto-reload keeps the flag across restarts (tested).
- **Firewall:** the computer may still block other devices. On Linux with ufw, allow your home network only: `sudo ufw allow from 192.168.1.0/24 to any port 12313 proto tcp` (adjust to your network). Windows asks the first time.
- **Decide:**
  1. Password in LAN mode: **no** (owner's decision).
  2. In-app switch: **yes**, as well as the flag. Design:
     - The switch saves `lan = true/false` to `config.toml` and offers a "Restart now" button. `--lan` still overrides the file.
     - Restart: cancel running jobs and shut down the worker processes, then `os.execv` replaces the app with a fresh copy of itself, keeping its arguments. Without the first step, downloads would keep running with no app attached.
     - Requires `reload=False`. In reload mode the outer process opens the network port and keeps it, so a reload cannot change the address (checked in uvicorn). Auto-reload is for development only anyway, so it moves behind a `--dev` flag.
     - The switch shows only when the page is opened on the host computer, so nobody on the network can turn LAN on or off.
     - The phone loses its connection during the restart. Turning LAN off cuts it off for good, as intended.
     - Test on Windows: `os.execv` there starts a new process instead of replacing the old one.

### C3. The storage secret is written in the code - done
- **Issue:** this secret signs the browser session cookie. In a public repo, everyone would know it.
- **Causes:** in a public repo anyone can forge sessions. It matters most with LAN on.
- **Fix:** create a random secret on first run, in a git-ignored file. Saved settings and cards will reset once.

### C4. The web app needs tkinter - done
- **Issue:** `common.py` still loads tkinter for the old UI.
- **Causes:** the app crashes on systems without it, which is common on Linux.
- **Fix:** keep `tkinter_main.py` as it is, to show how the app started (owner's decision). Load tkinter in `common.py` only when the old UI uses it, so the web app no longer needs it.

## D. Cleanup

### D1. Unused dependencies - done
- **Issue:** `pyside6`, `pywebview`, `mypy` and `pygments` are installed but the web app doesn't use them.
- **Causes:** a larger, slower install.
- **Fix:** remove them, and delete the duplicate `requirements.txt` and the unused `yt-dlp.conf`. Keep `pygments` if `tkinter_main.py` should still run.

### D2. Private files are still tracked - approved, applies when the new repo is made (`Icons/` was deleted: only the old tkinter UI used it, and it falls back to the default icon. No logos for now)
- **Issue:** `.gitignore` doesn't affect files that were already committed: `.nicegui/`, `metadata.json` and `archieve/`.
- **Causes:** your saved settings, links and old code would be published.
- **Fix:** leave them out of the new repo. The files stay on your disk.

## E. Requested changes

### E1. A folder per job, a tracker that knows where files are, and "Save into" - done
- **Request:** every download goes into its own folder, so a job's files never mix with another's. Repeat downloads of a playlist still skip what you already have, and a phone can get any job's files.
- **Folder layout:** `<date>.<rand(4)>.<title>/<title>.<ext>`, for example `2026-12-18.4821.Warda Concert/Warda - Dandana.mp3`.
  - The date is `YYYY-MM-DD`, and the number is 4 random digits. The card ID is not used: it is for development tracking only.
  - The job title is cleaned like B6 and cut to about 80 characters.
  - A channel job puts each playlist in a subfolder of its job folder.
- **"Save into" dropdown:** "New folder" (the default), or one of the existing folders in the download folder, newest first.
  - The host reads its own folders. The page sends back only a folder name, and the host looks it up inside the download folder. The phone never uploads anything.
  - Picking an existing folder reuses its log, so the job skips what is already there and adds only new videos.
- **Tracker:** edit the existing `DownloadLogger`. No new one.
  - Record the file path, relative to the folder that holds the log, so folders can be moved and logs copied between them.
  - Add a type column (`audio/mp3`, `video/mp4`, etc.), so audio and video of one clip are tracked separately.
  - Pass the real title to `log_start` (B5).
  - Per-folder logs stay: the owner uses them. The shared log moved to `3PyD-Downloads/logs/` (B7).
  - Old rows have no path or type, so they keep today's behaviour.
- **Job file list:** each job saves the files it produced, plus the paths of the files it skipped, with its card. "Save to device" (roadmap) sends this list: one file as is, several in a stored zip. It refuses any path outside the download folder.
- **Also:** choosing a folder applies to one job. The dropdown goes back to "New folder" after a job starts. Zips are kept in the card's log folder and deleted with the card.
- **Not planned:** a "sent to device" mark. Skipping still requires the file to still exist on the host.

### E2. Find files that play louder on one side *(method tested)* - done
- **Request:** some downloads play louder in one ear, which is tiring. List the files where that happens.
- **How:** ffmpeg's `astats` filter measures the average loudness (RMS) of each channel. Compare left and right:
  - one side silent: **one side only**
  - a difference above 3 dB (the threshold is adjustable): **leans left/right**
  - Test results: a file made to lean left showed L -21.5 dB / R -33.6 dB (12 dB apart). A left-only file showed R as silent. Two real downloads were within 0.3 dB.
- **Form:** first, a standalone script, `extra-tools/check_balance.py <folder>`, that prints a list and changes nothing. Later it could run automatically after each job and add a note to the card.
- **Limits:** this measures the whole track. Old stereo recordings that put instruments hard left or right, but are balanced overall, won't show. A check per few seconds could catch those later.
- **Built:** `extra-tools/check_balance.py` (`--all` lists every file, `--fix` converts flagged ones after asking) and `extra-tools/mono.py`, a Python version of `mono-160kps.sh` that runs on any OS. It skips files that are already mono and keeps cover art, video, tags and the modified time. Lossy codecs leave a faint noise floor, so anything under -80 dB counts as silent.
- **Fixing a file:** the Mono option mixes both sides into one, so you hear it in both ears. Mono only works when the audio is re-encoded (A5), which is true for mp3. A "fix balance" action that boosts the quiet side could come later.

## Suggested order
1. A1 to A4 and C1: small changes with the most benefit
2. B1 to B4: honest status and working cancel
3. C2 to C4, then D1 and D2: before publishing
4. A5, A6 and B6: these change behaviour, so decide on each
5. E1, then the "Save to device" button
