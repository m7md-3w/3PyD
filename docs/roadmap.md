# 3PyD roadmap

Goal: publish this project as a clean, public GitHub repo, and understand how it works along the way.
The code stays broadly as it is: fixes and light features, no rewrite.

## 1. Project memory
- [x] `CLAUDE.md` as a short map
- [x] This roadmap
- [x] First code review: [findings](review/findings.md)

## 2. Make it safe to publish
- [ ] Sign out of the YouTube sessions whose cookies are in the old git history
- [x] Publish from a clean history (decision 1)
- [x] Stop tracking `.nicegui/`, `metadata.json` and `archieve/`
- [x] Listen on this computer only by default, with `--lan` to open it to the network (C2), and stop hardcoding the storage secret

## 3. Fix the logic
- [x] Explain each issue and its fix: [proposed fixes](review/proposed-fixes.md)
- [ ] Owner reviews and approves the fixes
- [x] Apply the approved fixes in small batches (A to D. E1 and E2 are next)
- [x] Remove unused dependencies (keep `tkinter_main.py`)

## 4. Understand it
- [x] `docs/guides/ffmpeg.md`: what ffmpeg does here, copying vs. re-encoding, what each option changes
- [x] `docs/guides/updating-yt-dlp.md`: how updates work and how to keep up
- [x] `docs/guides/usage.md`: how to use the app

## 5. Light features
To pick from, not a commitment:
- [ ] Show the yt-dlp version and whether a newer one exists
- [ ] Choose a maximum video resolution
- [ ] Choose the output folder and add a cookie file from the UI
- [ ] Failed-download count and a retry button
- [x] "Save to device" button on finished cards, sending files (or a zip for playlists) to the browser. It may only serve files from the download folder
  - Send the files the job recorded, not a folder: single videos from every job share the output root, and a playlist folder is reused when that playlist is downloaded again
  - One file: send it as is. Several: a zip *stored* without compression. Media is already compressed, so deflate saved only 1.6% on real mp3s and took about 28 times longer

Remote use: out of scope for now. Never port forwarding: the app has no login.

## 6. Legal
- [x] Add the MIT `LICENSE` file
- [x] `docs/legal.md` and a short README notice: not affiliated with YouTube, users are responsible for what they download
- [x] Licence texts for the bundled QuickJS and winpthreads DLL in `bin/licenses/`

## 7. Rename and release
- [x] Apply the name 3PyD to `pyproject.toml` and the UI
- [x] Name the new GitHub repo `3PyD`
- [ ] Add a screenshot of the app to the README
- [x] Write `README.md`: install, usage, notice
- [x] Test a fresh clone on Linux
- [ ] Test a fresh clone on Windows
- [x] Make the repo public (2026-12-18): https://github.com/m7md-3w/3PyD

## Decisions (2026-12-18)
1. **Git history**: publish from a new repo with a single first commit. This repo stays private as the archive.
2. **Name**: 3PyD ("3 Python and download"). YouTube's branding guidelines rule out "YT" in app names.
3. **Licence**: MIT.
4. **Working method**: explain each issue and its fix first. Apply only after the owner approves.
5. **Network**: off by default. `--lan` or an in-app switch (with restart) opens it to the network. No password.
6. **Folders**: one per job, `<date>.<rand(4)>.<title>/`, plus a "Save into" dropdown to reuse an existing folder ([E1](review/proposed-fixes.md)).
7. **Logs**: downloads go to `3PyD-Downloads/`. Every download is recorded in both its folder's log and `3PyD-Downloads/logs/`. The checkbox picks which log decides skipping. App logs (terminal, cards) stay in the app's `logs/`.
8. **Old code**: keep `tkinter_main.py` as a record of how the app started.
9. **Platforms**: Linux x86-64 and Windows x64 only for now. No macOS work and no Tailscale docs.
10. **yt-dlp updates**: manual, documented in the update guide. No auto-update, because a fresh release could break things.

## Out of scope
- Bypassing DRM or downloading paid content
- Hosting this as a public website
