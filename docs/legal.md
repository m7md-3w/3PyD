# Legal notice

## Not affiliated with YouTube
3PyD is an independent open-source project. It is not affiliated with, endorsed by or sponsored by YouTube or Google.
"YouTube" is a trademark of Google LLC and is used here only to describe what the software works with.

## Your responsibility
3PyD is a tool, and you are responsible for how you use it.

- [YouTube's Terms of Service](https://www.youtube.com/t/terms) do not allow downloading content except where the service expressly allows it (such as YouTube's own download features), or with YouTube's prior written permission. They also limit use of the service to personal, non-commercial use.
- Respect copyright. Only download content you own, content whose licence allows it (for example Creative Commons or public domain), or content you have permission to download.
- Don't redistribute downloaded content without the rights holder's permission.
- Using account cookies with automated downloads can get that account restricted. See [cookies](guides/usage.md#cookies).

What's allowed differs between countries. If you're unsure, ask someone qualified where you live.

## What 3PyD does not do
- It does not bypass DRM or other copy protection, or download paid content.
- It is not a hosted service. It runs on your own computer, for your own use. Don't expose it to the internet.

## No warranty
3PyD is provided "as is", without warranty of any kind. See [LICENSE](../LICENSE).

## Third-party software
| Component | Licence | Included in this repository |
|---|---|---|
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Unlicense | No, installed by uv |
| [yt-dlp-ejs](https://github.com/yt-dlp/ejs) | Unlicense, MIT, ISC | No, installed by uv |
| [NiceGUI](https://github.com/zauberzeug/nicegui) | MIT | No, installed by uv |
| [FFmpeg](https://ffmpeg.org) | LGPL/GPL | No, you install it yourself |
| [QuickJS](https://bellard.org/quickjs/) (`bin/qjs`, `bin/qjs.exe`) | MIT | Yes: [bin/licenses/QuickJS-LICENSE.txt](../bin/licenses/QuickJS-LICENSE.txt) |
| [mingw-w64 winpthreads](https://www.mingw-w64.org) (`bin/libwinpthread-1.dll`) | MIT and BSD-style | Yes: [bin/licenses/winpthreads-COPYING.txt](../bin/licenses/winpthreads-COPYING.txt) |
