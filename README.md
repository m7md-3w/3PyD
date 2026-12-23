# 3PyD

Download videos and audio from YouTube through a simple web page that runs on your own computer.
3PyD is a local interface for [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org), built with [NiceGUI](https://nicegui.io).

## Features
- Videos, playlists and whole channels, as audio (mp3, opus, flac...) or video (mp4, mkv...)
- Up to 4 downloads at once, each job with a live console and progress
- One folder per job, or add to an existing folder and skip what you already have
- Optional tags (artist, album, genre), lyrics files and mono audio
- Use it from your phone on your home network, and save files straight to it
- Extra tools to find and fix audio that plays on one side

## Screenshots
<p>
  <img src="docs/images/home-phone.png" width="23%" alt="Home page on a narrow screen: theme selector and the network (LAN) switch">
</p>

<p>
  <img src="docs/images/downloader.png" width="70%" alt="Downloader page: the download form in the middle, with job cards and their consoles on both sides">
</p>

## Requirements
Supported: **Linux (x86-64)** and **Windows (x64)**.

| What | Why | Install |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | Runs the app, and installs Python 3.14 and every library | Linux: `curl -LsSf https://astral.sh/uv/install.sh \| sh`<br>Windows: `winget install --id=astral-sh.uv -e` |
| FFmpeg (with ffprobe) | Joins, converts and tags files | Linux: your package manager, e.g. `sudo apt install ffmpeg`<br>Windows: `winget install Gyan.FFmpeg` |
| JavaScript runtime | Solves YouTube's download challenges | Included: QuickJS in `bin/` |

Check FFmpeg with `ffmpeg -version`. Open a new terminal after installing, so it's found.

## Install and run
```
git clone https://github.com/m7md-3w/3PyD.git
cd 3PyD
uv run main.py
```
The first run installs everything it needs. Then open **http://localhost:12313**.

To use it from other devices on your network, start it with `uv run main.py --lan`, or use the switch on the Home page.
Read [Using it from your phone](docs/guides/usage.md#using-it-from-your-phone-lan) first: there is no password.

## When downloads stop working
YouTube changes often. Update yt-dlp with:
```
uv sync --upgrade-package yt-dlp
```
More in [Keeping yt-dlp up to date](docs/guides/updating-yt-dlp.md).

## Documentation
- [Using 3PyD](docs/guides/usage.md): every option, folders and logs, phone use, cookies
- [How 3PyD uses FFmpeg](docs/guides/ffmpeg.md): what each audio and video option does to your files
- [Keeping yt-dlp up to date](docs/guides/updating-yt-dlp.md): updates and common errors

## Legal
3PyD is not affiliated with YouTube or Google. You are responsible for what you download:
YouTube's Terms of Service restrict downloading, and copyright applies. Read the [legal notice](docs/legal.md).

## Licence
[MIT](LICENSE). The bundled third-party components and their licences are listed in the [legal notice](docs/legal.md#third-party-software).
