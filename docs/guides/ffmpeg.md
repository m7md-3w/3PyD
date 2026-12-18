# How 3PyD uses ffmpeg

yt-dlp finds and downloads the media, and ffmpeg turns it into the file you asked for.
This guide explains what ffmpeg does at each step and what every option changes.

## The one idea to know: copy or re-encode

ffmpeg can do two very different things to a stream:

| | Copy (remux) | Re-encode |
|---|---|---|
| What happens | The same audio/video data is moved into a new file or container | The media is decoded and compressed again |
| Speed | Seconds | Slow for video (minutes), quick for audio |
| Quality | Identical to the download | A small loss each time (lossy formats) |
| Can change bitrate, channels or codec | No | Yes |

Copying is always preferred when it's enough. Re-encoding is needed when the format or the sound itself has to change.
**Re-encoding can't add quality**: converting a 130 kbps download to 320 kbps mp3 gives a bigger file, not better sound.

## What YouTube sends

YouTube stores video and audio **separately**. The best audio is usually Opus (about 130-160 kbps, `.webm`) or AAC (128 kbps, `.m4a`).
The best video is usually VP9 or AV1, sometimes H.264.

## Step by step

### Audio only
1. yt-dlp downloads just the best audio stream (`bestaudio`). No video is fetched.
2. ffmpeg converts it to your **Audio Format**:
   - same codec as the download (for example opus to opus): **copied**, no loss
   - different codec (for example opus to mp3): **re-encoded**
   - lossless formats (wav, flac, alac) from a lossy download: re-encoded into a much bigger file. That's useful for editing software, but it doesn't add quality.
3. **MP3 Quality** sets the mp3 bitrate (320 by default). It applies to mp3 only, and 192-256 kbps is usually indistinguishable from the source.
   Other formats use ffmpeg's own default when they have to be re-encoded. Measured on stereo audio: aac about 130 kbps, opus about 110, vorbis about 80. flac, alac and wav are lossless, so they have no bitrate setting.

### Video
1. yt-dlp downloads the best video and the best audio, and ffmpeg **joins** them into one file by copying both.
2. **Video Container** decides what happens next:

| Container | What ffmpeg does | Notes |
|---|---|---|
| original video | Nothing more | yt-dlp picks the container: usually `.webm` or `.mkv`, sometimes `.mp4` |
| mp4, mkv | **Copy** into the new container | Fast and lossless. Some old players can't play VP9/AV1 inside mp4 |
| mov, webm, flv, avi | **Re-encode** | Slow. Needed because these containers don't accept every codec YouTube uses |

Hardware (GPU) encoding is not used.

### Mono Audio
Mixes left and right into one channel, so you hear the same thing in both ears.
It only takes effect when the audio is **re-encoded**: mp3, or a video container that re-encodes.
With "original video", or an audio format matching the download, the file stays stereo.
To fix files you already have, see [extra tools](#extra-tools).

### Embed Metadata
ffmpeg writes tags into the file: title, video id, source URL, duration, channel name and URL, upload date, and the **Genre / Artist / Album** you type.
Album defaults to the playlist title. Ticking it also ticks "Append lyrics" and fills Genre with "music".

### Append lyrics
yt-dlp saves the video's subtitles (English if available, uploaded ones only, not auto-generated) as a separate `.srt` file next to the media.

## Where ffmpeg comes from
3PyD uses `ffmpeg` and `ffprobe` from your system first. If it doesn't find them, it looks in the app's `bin/` folder.
Check that yours works with `ffmpeg -version`.

## Extra tools
- [`extra-tools/check_balance.py`](../../extra-tools/check_balance.py) lists files that play louder on one side. It measures the average loudness (RMS) of each channel.
- [`extra-tools/mono.py`](../../extra-tools/mono.py) converts files to mono in place. It re-encodes only the audio, and copies cover art and video unchanged.

```
uv run extra-tools/check_balance.py "3PyD-Downloads/Some Folder" --fix
```
