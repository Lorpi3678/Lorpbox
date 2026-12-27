# Third-party licenses

Lorpbox is distributed under the AGPL-3.0 license (see `LICENSE`). The installer also contains the components below, each under its own license. The full license texts are in the `Licenze` folder of the installed program and, for Node packages, in `dj-claude/node_modules`.

| Component | Used for | License | Source |
|---|---|---|---|
| Python | runs the app | PSF-2.0 | https://www.python.org |
| NumPy | track analysis | BSD-3-Clause | https://github.com/numpy/numpy |
| Mutagen | titles, artists and artwork | GPL-2.0-or-later | https://github.com/quodlibet/mutagen |
| pywebview, pythonnet | app window | BSD-3-Clause, MIT | https://github.com/r0x0r/pywebview |
| FFmpeg (gyan.dev build) | reads and converts audio | GPL-3.0 | https://ffmpeg.org, https://www.gyan.dev/ffmpeg/builds |
| yt-dlp, yt-dlp-ejs | downloader | Unlicense | https://github.com/yt-dlp/yt-dlp |
| Node.js | required by dj-claude and yt-dlp | MIT | https://github.com/nodejs/node |
| dj-claude | Loops tab | MIT | https://www.npmjs.com/package/dj-claude |
| Strudel, superdough | music engine of dj-claude | AGPL-3.0-or-later | https://codeberg.org/uzu/strudel |
| PyInstaller | builds the program | GPL-2.0 with exception | https://github.com/pyinstaller/pyinstaller |

Exact versions are listed in `strumenti/requirements.txt` and `strumenti/dj-claude/package-lock.json`.
