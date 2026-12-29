# Third-party licenses

Lorpbox is distributed under the AGPL-3.0 license (see `LICENSE`). The installer also contains the components below, each under its own license. The full license texts are in the `Licenze` folder of the installed program and, for Node packages, in `dj-claude/node_modules`. None of these projects is affiliated with Lorpbox.

| Component | Used for | License | Source |
|---|---|---|---|
| Python | runs the app | PSF-2.0 | https://www.python.org |
| NumPy (with OpenBLAS) | track analysis | BSD-3-Clause | https://github.com/numpy/numpy |
| ONNX Runtime | runs the genre model | MIT | https://github.com/microsoft/onnxruntime |
| FlatBuffers, Protocol Buffers | required by ONNX Runtime | Apache-2.0, BSD-3-Clause | https://github.com/google/flatbuffers, https://github.com/protocolbuffers/protobuf |
| Chromaprint (fpcalc), with parts of FFmpeg | audio fingerprint for AcoustID | LGPL-2.1-or-later | see [fpcalc](#fpcalc) |
| Mutagen | titles, artists and artwork | GPL-2.0-or-later | https://github.com/quodlibet/mutagen |
| pywebview, proxy_tools | app window | BSD-3-Clause | https://github.com/r0x0r/pywebview, https://github.com/jtushman/proxy_tools |
| pythonnet, clr_loader, bottle, cffi | required by pywebview | MIT, MIT, MIT, MIT-0 | https://github.com/pythonnet/pythonnet, https://github.com/pythonnet/clr-loader, https://github.com/bottlepy/bottle, https://github.com/python-cffi/cffi |
| Microsoft WebView2 libraries | app window | Microsoft license | https://www.nuget.org/packages/Microsoft.Web.WebView2 |
| FFmpeg, with Rubber Band, LAME and zlib | reads and converts audio | GPL-3.0 | see [FFmpeg](#ffmpeg) |
| yt-dlp, yt-dlp-ejs | downloads from YouTube and SoundCloud | Unlicense (yt-dlp-ejs also contains MIT and ISC code) | https://github.com/yt-dlp/yt-dlp, https://github.com/yt-dlp/ejs |
| Node.js | required by dj-claude and yt-dlp | MIT | https://github.com/nodejs/node |
| dj-claude | Loops tab | MIT | https://www.npmjs.com/package/dj-claude |
| Strudel, superdough | music engine of dj-claude | AGPL-3.0-or-later | https://codeberg.org/uzu/strudel |
| PyInstaller | builds the program | GPL-2.0 with exception | https://github.com/pyinstaller/pyinstaller |

The two genre models (Discogs-EffNet and MAEST by the Music Technology Group, Universitat Pompeu Fabra) are **not** included: the app downloads them on first use from https://essentia.upf.edu/models. They are licensed CC BY-NC-SA 4.0, for non-commercial use.

Exact versions are listed in `strumenti/requirements.txt` and `strumenti/dj-claude/package-lock.json`.

## yt-dlp

yt-dlp is developed by the [yt-dlp contributors](https://github.com/yt-dlp/yt-dlp/blob/master/CONTRIBUTORS). Lorpbox includes the official packages without changes, and **Update downloader** replaces them with newer official ones. The code that uses yt-dlp inside Lorpbox (`app/grab.py`) is part of Lorpbox.

## FFmpeg

Lorpbox runs `ffmpeg.exe` as a separate program. [`strumenti/ffmpeg.py`](strumenti/ffmpeg.py) compiles it from the official source code, without changes. The complete source code is in `ffmpeg-sorgenti-9.0.2.zip`, published with every installer from version 1.1 on the [releases page](https://github.com/Lorpi3678/Lorpbox/releases). Versions and licenses of its parts are in [`strumenti/licenze/ffmpeg.txt`](strumenti/licenze/ffmpeg.txt).

## fpcalc

Lorpbox runs `fpcalc.exe` as a separate program. It is the official Windows build of [Chromaprint](https://github.com/acoustid/chromaprint) 1.6.2, without changes, and contains parts of FFmpeg 8.0. Its complete source code, with the scripts used to compile that FFmpeg, is in `fpcalc-sorgenti-1.6.2.zip`, published with every installer from version 1.1 on the [releases page](https://github.com/Lorpi3678/Lorpbox/releases). The licenses are in the `fpcalc-…` files of the `Licenze` folder.
