# 🎼 Ripa

**Ripa** is a terminal app for downloading albums and songs from YouTube and YouTube Music as tagged **320 kbps MP3s**, with cover art, sorted into folders and ready for your music library or media server.

Built on [`yt-dlp`](https://github.com/yt-dlp/yt-dlp).

## ✨ Features

- **Download whole albums or single songs** from YouTube or YouTube Music links
- **Pick what to download**: choose songs from an album with a live preview of each song's cover and details
- **Edit before downloading**: fix the title, artist, album, album artist, track number or year, or **trim** a song to only download part of it
- **Fully tagged MP3s**: title, artist, album, album artist, track number, year and embedded cover art
- **Tidy library**: optional `Artist/Album/` folders, track numbers in filenames, `cover.jpg` for media servers, and "Various Artists" for compilations
- **Handles problem songs**: blocked, private or age-restricted songs are grayed out with the reason instead of crashing, and failed downloads can be retried
- **Skips songs you already have**, so re-running an album only fetches what's missing
- **Updates itself**: an **Update** option appears in the menu when a new release is out

## 📦 Installation

### Option 1: Download the app (recommended)

Grab the latest version for your system from the [**Releases page**](https://github.com/GhostaRica/youtube-music-ripper/releases/latest). ffmpeg is already included.

| System  | File                       |
|---------|----------------------------|
| Windows | `youtube-music-ripper.exe` |
| Linux   | `youtube-music-ripper`     |

On Linux, make the file executable first:

```bash
chmod +x youtube-music-ripper
./youtube-music-ripper
```

The app checks for new releases when it starts. When one is available, choose **Update** in the main menu: it downloads the new version and replaces the old one, then you just start it again.

### Option 2: Run from source

You need **Python 3.10 or newer** and **[ffmpeg](https://ffmpeg.org/download.html)** installed and on your `PATH`.

```bash
git clone https://github.com/GhostaRica/youtube-music-ripper.git
cd youtube-music-ripper

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
pip install windows-curses       # Windows only

python main.py
```

To update, run `git pull` and `pip install -r requirements.txt` again.

## 🚀 Usage

Start the app and use **↑ ↓** and **Enter** to move around. **ESC** goes back.

### Download Album

Paste a link and press **Enter**. Both of these work:

- **An album or playlist**, e.g. `https://music.youtube.com/playlist?list=...` or `https://www.youtube.com/playlist?list=...`
- **A single song**, e.g. `https://music.youtube.com/watch?v=...`, `https://www.youtube.com/watch?v=...` or `https://youtu.be/...`

For albums, every song is checked first, and then you choose what to download:

| Key        | Action                                        |
|------------|-----------------------------------------------|
| ↑ ↓        | Move through the songs                        |
| Space      | Select / deselect a song                      |
| A          | Deselect all songs, or select them all again  |
| →          | Edit the highlighted song                     |
| Enter      | Start downloading                             |
| ESC        | Cancel and go back                            |

The panel on the right shows the highlighted song's cover and details. Press **→** to edit them: use **↑ ↓** to pick a field, **Enter** to change it, and **←** to go back to the list.

A single song opens straight in the editor. Press **←** when you're done, then **Enter** to download.

- **Title, Artist, Album, Album artist, Track, Year** are written to the MP3's tags. Separate multiple artists with commas. The album name applies to every song.
- **Album artist** is linked, so changing it changes every song. To give one song its own, press **L** on that field to unlink it, and **L** again to link it back.
- **Start / End** trim the song, so only that part is downloaded. Type times as `95`, `1:35` or `1:01:30`. Clear End to keep the song until its end.

Songs that can't be downloaded (private, blocked in your country, age-restricted, ...) are grayed out with the reason. While downloading, a progress bar shows how far the current song is (trimmed songs only show a status, not a percentage). If a download fails partway, the others carry on and you get a summary at the end, where **R** retries the failed songs.

> [!TIP]
> The cover preview needs a terminal at least 84 columns wide. Terminals that support the **Kitty graphics protocol** or **Sixel** (kitty, Ghostty, WezTerm, Konsole, foot, iTerm2, ...) show the actual image; other terminals show a coloured block version.

### Download Playlist (Experimental)

Downloads every video in a playlist as a separate single, each with its own cover and details. Unlike **Download Album**, there's no selection step.

## ⚙️ Settings

| Setting | What it does | Default |
|---|---|---|
| **Download Directory** | Where songs are saved | Your `Downloads` folder |
| **Group by Artist Folder** | Put songs in a folder per artist | On |
| **Group by Album Folder** | Put album songs in a folder per album (singles stay in the artist folder) | On |
| **Use "Various Artists" for Compilations** | When no artist appears on every song of an album, file it under `Various Artists` | On |
| **Filename Format** | `Title`, `01 - Title`, `Artist - Title` or `01 - Artist - Title` (singles never get a track number) | `Title` |
| **If File Already Exists** | Skip it, overwrite it, or keep both (`Title (1).mp3`) | Skip |
| **Save cover.jpg in Album Folder** | Save the cover next to the songs, for Jellyfin, Plex, Navidrome and similar | Off |
| **Cookies from Browser** | Use your browser's YouTube login (see below) | Off |
| **Reset to Defaults** | Restore all of the above | |

With the default settings, an album ends up like this:

```
Downloads/
└── Rick Astley/
    └── Whenever You Need Somebody/
        ├── Never Gonna Give You Up.mp3
        └── ...
```

Settings are saved in `Settings.json` in:

- **Windows:** `%LOCALAPPDATA%\yt_ripa\yt_ripa\`
- **Linux:** `~/.config/yt_ripa/`
- **macOS:** `~/Library/Application Support/yt_ripa/`

## 🍪 Cookies from Browser

Under **Settings → YouTube Login**, the app can use your browser's YouTube login. This can unblock songs that otherwise fail, such as age-restricted or members-only songs and YouTube's "confirm you're not a bot" check. With YouTube Music Premium it also gets the higher-quality audio stream.

> [!IMPORTANT]
> **[Deno](https://deno.com) must be installed** for this to work. YouTube makes signed-in requests solve a JavaScript challenge, and Deno is used to run it. The setting checks for Deno when you turn it on.

- Install Deno: see the [installation guide](https://docs.deno.com/runtime/getting_started/installation/) (for example `winget install DenoLand.Deno` on Windows, or your package manager on Linux).
- Sign in to YouTube in the browser you choose.
- **Firefox is recommended.** Chrome and Edge on Windows encrypt their cookies in a way that often can't be read.
- On Windows, close the browser if reading cookies fails, because the cookie database may be locked.

## 🛠️ Troubleshooting

- **Lots of songs fail, or "No formats found"**: YouTube changes often, and an outdated yt-dlp is the most common cause. Update the app (or run `pip install -r requirements.txt` when running from source).
- **"Blocked by YouTube bot check"** or **age-restricted** songs: turn on [Cookies from Browser](#-cookies-from-browser).
- **The menu looks garbled or the preview is missing**: make the terminal window bigger. The cover preview needs at least 84 columns.

The release notes are generated from the commit messages since the previous tag. Commits starting with `feat:` are listed under **New features**, `fix:` under **Bug fixes**, and everything else under **Other changes**.

## ⚖️ Disclaimer

Only download content you have the rights to, and respect YouTube's Terms of Service and the rights of the artists.
