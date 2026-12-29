<p>
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/header-dark.svg">
  <img alt="Lorpbox" src="docs/header-light.svg" width="100%">
</picture>
</p>

Lorpbox prepares DJ sets on Windows. It analyzes your tracks, puts them in an order you can mix and lets you hear every transition before you play it.

**[Download for Windows](../../releases/latest)** (64-bit Windows 10 or 11). Free and open source, with no account and no ads. The interface is in English and Italian.

### Build the set

Choose how long you play, the BPM range and how the tempo should rise or fall. Lorpbox picks tracks with compatible keys and tells you which transitions are easy and which ones to check. Lock the tracks you are sure about and regenerate the rest, or replace, move and remove anything by hand.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/set-dark.png">
  <img alt="A one-hour set: BPM curve, colored keys, cover art, waveforms and a note on every transition" src="docs/set-light.png" width="100%">
</picture>

### Know what is in your library

Every track gets its BPM, Camelot key, energy and audio quality. Quality is measured from the sound, so a poor file saved as 320 kbps still shows up as poor. Correct the BPM or the beatgrid when you disagree, find duplicates and look for a better copy of weak files.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/library-dark.png">
  <img alt="The library sorted by BPM, with key, energy, quality, length and size of each track" src="docs/library-light.png" width="100%">
</picture>

### Start from the library you already have

- **Import from other DJ software**: playlists, BPM, beatgrids, keys and cue points from rekordbox (exported XML), Traktor (`collection.nml`) and Serato (`_Serato_` folder). Lorpbox only reads those files. This is new in 1.1 and has been tested with sample libraries only, so check the result on yours.
- **Drop a folder on the window** to use its tracks right away. They leave the library when you close Lorpbox, and the files are not moved or changed.
- **Large libraries**: tested with 10,000 tracks.

### Hear the transition first

Start from any track to see what mixes well with it, best match first, with the BPM difference and the key relation. The preview plays both tracks together, beat on beat.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/mixable-dark.png">
  <img alt="Tracks that mix with the selected one, ranked by score, with a transition loaded on two aligned waveforms" src="docs/mixable-light.png" width="100%">
</picture>

<img alt="The Live window: now playing, up next and five alternatives" src="docs/live-dark.png" width="300" align="right">

### Keep it next to your decks

**Live** is a narrow window that stays on top of your DJ software. It shows what is playing, what comes next and other tracks that would work, in case you change your mind.

### Take the set with you

Export a numbered folder, an M3U8 playlist, a rekordbox file or one continuous mix with its cue sheet.

### Find and add music

- **Downloads**: download tracks and playlists from YouTube and SoundCloud with [yt-dlp](https://github.com/yt-dlp/yt-dlp), sort new files by genre, convert audio and video files. Read [Downloads and copyright](#downloads-and-copyright) first.
- **Discover**: charts by genre, new releases, suggested artists, Creative Commons music and a wishlist.
- **Loops**: drums, bass and melody generated in the BPM and key of a track.

<br clear="right">

## Installation

You need about 1 GB of free space. No administrator rights, Python or other software.

1. Open the **[latest release](../../releases/latest)** and download `Lorpbox-Setup-….exe`.
2. Open the file. If **Windows protected your PC** appears, select **More info**, then **Run anyway**. Windows shows this because the installer has no paid code-signing certificate. You can [verify the file](#verify-the-download) first.
3. Keep the suggested folder or choose another one with **Browse…** Only the app goes there: you choose the folders for music and data on first run.
4. Select **Install**, then **Open Lorpbox**.

The installer and the app are in Italian on Italian Windows and in English everywhere else. To change the app language, open **Language** (**Lingua** in Italian).

### First run

1. Choose your folders: your music library, new tracks, upgraded tracks, exported sets, downloads, trash and app data. Every name and path is a suggestion you can change, and nothing is created until you confirm. Your library is only read. The one exception is a track you move to the app's trash, which is moved out of the folder.
2. Wait for the analysis to finish. The sidebar shows the progress.
3. In **Set**, choose length, BPM and curve, then select **Create set**.

### Folders

New tracks are saved as `Genre/Artist/Artist - Title.mp3`. In **Settings → Folders** you can remove the artist level, rename the folder for tracks without a genre and change any path.

- Lorpbox uses the genre folders you already have and recognizes other spellings, such as `DnB` for Drum & Bass. It asks before creating a folder for a new genre.
- Changing the app language never renames or moves an existing folder.
- **Reorganize new tracks…** brings several folders into one. It shows a full preview, moves nothing until you confirm and can be undone.
- App data is in `%APPDATA%\Lorpbox` unless you choose another folder. Installations from version 1.0 keep their data next to the app.

### Update

From version 1.1, Lorpbox checks GitHub for a new version when it opens and once a day, and downloads it in the background. When it is ready, **Restart and update** appears in the sidebar; nothing is installed until you press it. The new version is tried on a copy of your library first, and the current one stays if it doesn't open. Turn this off, or check yourself, in **Settings → Updates**.

To update by hand (needed once from 1.0), close Lorpbox, then download and open the new installer. It finds the existing folder and replaces only the program.

Music, sets and data are kept either way.

### Uninstall

Go to **Windows Settings → Apps → Lorpbox → Uninstall**, or run `Disinstalla.exe` in the program folder. Music, sets and data are not deleted. Delete the folder yourself if you no longer need them.

### Troubleshooting

| Message or problem | Solution |
|---|---|
| “WebView2 … is missing” | Use the link in the installer window or download it from [Microsoft](https://developer.microsoft.com/microsoft-edge/webview2/). |
| “Lorpbox is open” | Close the app and try again. |
| “That folder already contains other files” | Choose an empty folder. |
| Downloads stop working | In **Settings → Downloads**, select **Update downloader**. |

### Verify the download

Each release lists the SHA-256 hash of its installer. Compare it with the output of this PowerShell command:

```powershell
Get-FileHash .\Lorpbox-Setup-1.1.exe
```

### Silent install

```powershell
.\Lorpbox-Setup-1.1.exe /silenzioso /cartella="D:\Lorpbox"
```

## Privacy

Music, data and preferences stay on your computer. The app goes online only to look up genres, artwork, charts and new releases, to search for and download tracks, and to check GitHub for app updates (this can be turned off). ListenBrainz history is used only if you enter your username.

## Downloads and copyright

Downloads from YouTube and SoundCloud are carried out by **[yt-dlp](https://github.com/yt-dlp/yt-dlp)**, an open source project developed by its own authors and included in the installer without changes. The search, the queue and the choice of the version to download are part of Lorpbox. Lorpbox is not affiliated with or endorsed by yt-dlp, YouTube, SoundCloud or Spotify.

- The terms of YouTube and SoundCloud do not allow downloads without permission. Download only music you have the right to download, such as your own tracks or music released under a free license. You are responsible for how you use this feature.
- Links to Spotify are used only to read the titles, which are then searched for on YouTube and SoundCloud. Lorpbox does not download audio from Spotify.
- Lorpbox does not use your accounts and does not download DRM-protected tracks.
- Lorpbox does not host or distribute any music.

## Development

Requires [Python 3.13](https://www.python.org/downloads/) and [Node.js](https://nodejs.org). Code comments are in Italian.

Run from source:

```powershell
python -m venv strumenti\venv
strumenti\venv\Scripts\pip install -r strumenti\requirements.txt
strumenti\venv\Scripts\python app\main.py
```

Build the installer (output in `uscita`). The first time it also downloads the source code of FFmpeg and compiles it:

```powershell
powershell -ExecutionPolicy Bypass -File strumenti\installatore.ps1
```

Pushing a tag such as `v1.0` makes GitHub Actions build the installer and publish the release.

| Folder | Contents |
|---|---|
| `app/` | Application |
| `app/web/` | Interface |
| `test/` | Tests |
| `strumenti/` | Build tools |

## License

[AGPL-3.0](LICENSE). Third-party components: [LICENZE-DI-TERZI.md](LICENZE-DI-TERZI.md). The tracks, artists and covers in the screenshots are invented.
