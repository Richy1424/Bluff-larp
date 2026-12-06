<p align="center">
  <img src="assets/logo_1024.png" alt="Bluff logo" width="180">
</p>

# Bluff

**Show any game as your Discord "Playing a game" status.**

Bluff is a small Windows desktop app that lets you pick a game from a list of ~500, add optional details, and display it on your Discord profile as if you were playing it, complete with a "played for" timer.

It uses Discord's **local Rich Presence** only. Bluff never asks for your Discord password or token, and it never logs in to anything.

> ⚠️ Bluff is not affiliated with or endorsed by Discord. Showing a game you aren't playing is purely cosmetic. Use it for fun.

---

## Features

- **Dark, Discord-style UI** with rounded corners, a live preview card and tabs
- **~500 built-in games** with search (type to narrow, Enter to pick the first match, Ctrl+F to focus search)
- **Live preview** of exactly how your status will look
- **Details, State and "Played for (minutes)"** fields, with quick buttons (30m, 1h, 5h, 20h, 100h)
- **Automatic game IDs** from Discord's public list of known games, so most games work with no setup
- **Add your own games** and application IDs (in the app, or by editing `games.json`)
- **Custom logos** per game, shown in the list and the preview
- **Themes** (Discord Dark, Midnight, Ocean, Light) and **5 accent colors**
- **Auto-reconnect** if Discord is closed or restarts
- **Keeps running while minimized**, with optional **system tray** support
- **Startup options:** launch with Windows, start minimized, and auto-start your status when Bluff opens
- **Remembers** your last game and every field between launches

---

## Install (recommended)

1. Download **`Bluff-Setup-x.y.z.exe`** from the [Releases](../../releases) page.
2. Run it. By default Bluff installs for your user only (no admin needed) into `%LocalAppData%\Programs\Bluff`. You can pick any other folder in the wizard.
3. Choose whether you want a desktop shortcut and whether Bluff should launch when Windows starts.
4. Open the **Discord desktop app** (the browser version doesn't work), start Bluff from the Start menu, pick a game, and press **Start status**.

To uninstall, use *Settings → Apps → Installed apps → Bluff*. You'll be asked whether to also delete your saved settings and logos.

> If Windows SmartScreen or your antivirus complains, see [Antivirus warnings](#antivirus-warnings).

---

## Run from source

Requires **Python 3.10+** on Windows.

```bash
git clone https://github.com/Richardthepalyer/Bluff.git
cd Bluff
pip install -r requirements.txt
python app.py
```

### Build the installer yourself

1. Install [Python 3.10+](https://www.python.org/) and [Inno Setup 6](https://jrsoftware.org/isdl.php).
2. Double-click **`build.bat`**. It installs the requirements, builds the app with PyInstaller, then builds the installer.
3. Your installer appears in `installer_output\Bluff-Setup-<version>.exe`. Change the version at the top of `installer.iss`.

Or build just the app by hand:

```bash
python -m PyInstaller --noconfirm --onedir --windowed --name Bluff --icon assets/icon.ico --add-data "assets;assets" --collect-all customtkinter --hidden-import pystray._win32 app.py
```

The app is in `dist/Bluff/`. (`--onedir` starts faster and triggers fewer antivirus false positives than `--onefile`. `--icon` sets the exe icon and `--add-data` bundles the `assets` folder so the logo shows inside the app.)

---

## How it works

Discord shows "Playing **X**" using the registered name of the application whose ID you connect with. So every game needs a Discord **Application ID**.

Bluff handles this in three ways, in this order:

1. **Custom Application ID** (Activity tab): if you fill this in, it's always used. Discord then shows *that application's* name.
2. **`games.json`**: IDs you've added yourself.
3. **Automatic:** Bluff downloads Discord's public "detectable applications" list (real game IDs, no login needed), caches it in `detectable_cache.json`, and matches games by name.

Games with no matching ID show **dimmed** in the list. Give them an ID with *+ Add game*, `games.json`, or the Custom Application ID box.

### Using your own application ID

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and create a **New Application**.
2. Name it exactly what you want to appear after "Playing" (this is the name shown on your profile).
3. Copy the **Application ID** from the General Information page.
4. Paste it into **Custom Application ID** in Bluff's Activity tab (or save it to a game in `games.json`).

### `games.json`

Created on first run (see [Files Bluff creates](#files-bluff-creates)). Add games as `"Name": "application id"`. Leave the ID empty to auto-detect it.

```json
{
  "My Cool Game": "123456789012345678",
  "Minecraft": ""
}
```

Press **Refresh IDs** in Bluff to reload this file and re-download Discord's game list.

---

## Using the app

| Tab | What it does |
| --- | --- |
| **Activity** | Details, State, "Played for (minutes)" (starts the elapsed timer that far in the past) and the optional Custom Application ID |
| **Logo** | Upload a logo for the selected game, plus an optional Discord image (see below) |
| **Settings** | Theme, accent color, launch with Windows, start minimized, auto-start status, system tray |

Changes to Details, State, minutes or the game apply live while your status is running.

### Custom logos

Uploaded logos are center-cropped to a square and stored in a `logos` folder in Bluff's data folder. They show in Bluff's game list and preview.

Discord can't read image files from your PC, so an uploaded logo doesn't appear on your Discord profile by itself. To show an image there, paste a public `https://` link to it into the **Discord image** box, or the key of an image uploaded to your own Discord application (used together with that application's ID).

### Startup options

- **Launch Bluff when Windows starts:** adds or removes a per-user startup entry (no admin rights needed).
- **Start minimized to tray when launched with Windows:** only affects that automatic launch.
- **Start my status automatically when Bluff opens:** starts your last game for you. Bluff waits for Discord, so it connects the moment Discord opens.

---

## Files Bluff creates

Installed builds save these in `%AppData%\Bluff` (paste that into Explorer's address bar). When running from source they sit next to `app.py`. The **games.json** button in the app opens the right file for you.

| File / folder | Purpose |
| --- | --- |
| `settings.json` | Your last game, fields, theme and options |
| `games.json` | Your own games and application IDs |
| `detectable_cache.json` | Cached copy of Discord's public game ID list |
| `logos/` | Your uploaded logos |

---

## Troubleshooting

| Problem | Fix |
| --- | --- |
| "Discord isn't open" | Start the **Discord desktop app**. Bluff keeps retrying. |
| Nothing shows on my profile | In Discord, go to *Settings → Activity Privacy* and turn on **Share my detected activity**. |
| "Discord rejected that Application ID" | Check the ID in the Custom Application ID box or `games.json`. IDs are numbers only. |
| Game is dimmed / "No Application ID found" | Click **Refresh IDs**, or add the ID yourself (see [How it works](#how-it-works)). |
| Status doesn't update while I'm in a call or fullscreen | Make sure Bluff is still running (check the system tray). |
| Can't see my own status | Discord sometimes hides your own activity from your sidebar. Check your profile card or ask a friend. |

---

## Antivirus warnings

Single-file Python executables built with PyInstaller are often flagged by a few antivirus engines using generic, heuristic detections (not a specific malware name). This is a known false-positive problem with PyInstaller, not something specific to Bluff.

- The full source is in this repo. You can read it and build the exe yourself.
- Bluff only talks to Discord's **local** Rich Presence pipe, plus one optional public download (Discord's list of game IDs).
- The installer build uses `--onedir`, which usually avoids most of the warnings. Running from source avoids them entirely.

---

## Privacy & safety

- No Discord login, token or password is ever requested or stored.
- No analytics or telemetry.
- The only network request is the optional download of `https://discord.com/api/v10/applications/detectable` (public, no account needed).

---

## Built with

- [Python](https://www.python.org/)
- [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter): UI
- [pypresence](https://github.com/qwertyquerty/pypresence): Discord Rich Presence
- [pystray](https://github.com/moses-palmer/pystray) and [Pillow](https://python-pillow.org/): tray icon and images
- [PyInstaller](https://pyinstaller.org/): packaging

---

## License

The License for this app will be in  [LICENSE](https://github.com/Richy1424/Bluff-larp/blob/main/LICENSE)
