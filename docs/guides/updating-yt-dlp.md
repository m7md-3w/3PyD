# Keeping yt-dlp up to date

YouTube changes often, and yt-dlp releases fixes to keep up.
**When downloads that used to work start failing, update yt-dlp first.** That fixes most problems.

3PyD doesn't update yt-dlp by itself, because a fresh release could occasionally break something. You update it when you choose to.

## Update
Stop the app, then run this from the app's folder:

```
uv sync --upgrade-package yt-dlp
```

Start the app again. This also updates `yt-dlp-ejs`, the scripts yt-dlp uses to solve YouTube's JavaScript challenges. It must match the yt-dlp version, and installing yt-dlp with the `[default]` extra keeps the two in step.

## Check versions
```
uv run yt-dlp --version          # installed version
uv tree --outdated --depth 1     # shows "(latest: ...)" next to anything outdated
```

If you work on the code, the update changes `uv.lock`. Commit it, for example as "Update yt-dlp".

## Common errors
| Message (or similar) | Likely cause | What to do |
|---|---|---|
| `Requested format is not available`, `HTTP Error 403`, `n challenge solving failed` | yt-dlp is behind a YouTube change | Update yt-dlp |
| `Sign in to confirm you're not a bot` | YouTube is rate-limiting you | Wait, download less at once, or use cookies (see the [usage guide](usage.md#cookies)) |
| A message about a missing or unsupported JavaScript runtime | `bin/qjs` is missing or too old | See below |
| `ffmpeg not found` | ffmpeg is not installed | Install it (see the README) |

If updating doesn't help, check [yt-dlp's issue tracker](https://github.com/yt-dlp/yt-dlp/issues). YouTube problems usually appear there within hours.

## The JavaScript runtime (`bin/qjs`)
YouTube makes downloaders run a piece of JavaScript before it serves the media. 3PyD bundles **QuickJS** for this:

- `bin/qjs`: Linux x86-64
- `bin/qjs.exe` plus `bin/libwinpthread-1.dll`: Windows x64. The DLL must stay next to the exe.

QuickJS rarely needs updating. If yt-dlp ever reports it as too old, download a newer build from the [QuickJS binary releases](https://bellard.org/quickjs/binary_releases/) and replace these files. Their licences are in `bin/licenses/`.
