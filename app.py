"""
Bluff - show a custom "Playing a game" status on your Discord profile.

Uses only Discord's local Rich Presence (IPC) through pypresence.
No tokens, no passwords, nothing leaves your PC except an optional public
download of Discord's list of known game application IDs.
"""
import asyncio
import colorsys
import hashlib
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.request
from tkinter import filedialog

import customtkinter as ctk
from pypresence import Presence

from games_list import GAMES

try:  # optional: custom logos, letter icons, tray icon
    from PIL import Image, ImageDraw, ImageFont
    PIL_OK = True
except Exception:  # pragma: no cover
    PIL_OK = False

try:  # optional: system tray
    import pystray
    TRAY_OK = PIL_OK
except Exception:  # pragma: no cover
    TRAY_OK = False

try:  # Windows only: launch with Windows
    import winreg
    WINREG_OK = True
except Exception:  # pragma: no cover
    WINREG_OK = False

# ----------------------------------------------------------------- paths ----
APP_DIR = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
           else os.path.dirname(os.path.abspath(__file__)))
# Installed/exe builds keep user data in %APPDATA%\Bluff (always writable, survives updates);
# running from source keeps everything next to app.py.
DATA_DIR = (os.path.join(os.environ.get("APPDATA") or APP_DIR, "Bluff")
            if getattr(sys, "frozen", False) else APP_DIR)
try:
    os.makedirs(DATA_DIR, exist_ok=True)
except OSError:
    DATA_DIR = APP_DIR
GAMES_FILE = os.path.join(DATA_DIR, "games.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
CACHE_FILE = os.path.join(DATA_DIR, "detectable_cache.json")
LOGO_DIR = os.path.join(DATA_DIR, "logos")


def migrate_old_data():
    """Copy settings from an older portable install (files next to the exe) once."""
    if DATA_DIR == APP_DIR:
        return
    import shutil
    for fname in ("settings.json", "games.json", "detectable_cache.json"):
        old, new = os.path.join(APP_DIR, fname), os.path.join(DATA_DIR, fname)
        if os.path.exists(old) and not os.path.exists(new):
            try:
                shutil.copy2(old, new)
            except OSError:
                pass
    old_logos = os.path.join(APP_DIR, "logos")
    if os.path.isdir(old_logos) and not os.path.isdir(LOGO_DIR):
        try:
            shutil.copytree(old_logos, LOGO_DIR)
        except OSError:
            pass


migrate_old_data()
DETECTABLE_URL = "https://discord.com/api/v10/applications/detectable"
STARTUP_LAUNCH = "--startup" in sys.argv


def resource_path(rel):
    """Path to a bundled file, both when running from source and inside the PyInstaller exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


ICON_ICO = resource_path(os.path.join("assets", "icon.ico"))
ICON_PNG = resource_path(os.path.join("assets", "logo.png"))
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

# ---------------------------------------------------------------- themes ----
THEMES = {
    "Discord Dark": dict(mode="dark", BG="#1E1F22", PANEL="#2B2D31", INPUT="#1E1F22",
                         ITEM_HOVER="#35373C", CHIP_HOVER="#404249", CARD_BORDER="#3F4147",
                         TEXT="#F2F3F5", SUBTEXT="#DBDEE1", MUTED="#B5BAC1", DIM="#80848E"),
    "Midnight": dict(mode="dark", BG="#000000", PANEL="#0B0B0F", INPUT="#000000",
                     ITEM_HOVER="#1A1B20", CHIP_HOVER="#26272D", CARD_BORDER="#2A2B31",
                     TEXT="#F2F3F5", SUBTEXT="#DBDEE1", MUTED="#A3A6AD", DIM="#6D6F78"),
    "Ocean": dict(mode="dark", BG="#0F1B2D", PANEL="#16263D", INPUT="#0F1B2D",
                  ITEM_HOVER="#1F3351", CHIP_HOVER="#2A4266", CARD_BORDER="#2A4266",
                  TEXT="#EAF2FF", SUBTEXT="#CFE0F7", MUTED="#9DB4D3", DIM="#6F86A6"),
    "Light": dict(mode="light", BG="#E3E5E8", PANEL="#F2F3F5", INPUT="#FFFFFF",
                  ITEM_HOVER="#E3E5E8", CHIP_HOVER="#D4D7DC", CARD_BORDER="#D4D7DC",
                  TEXT="#060607", SUBTEXT="#2E3338", MUTED="#5C5E66", DIM="#8B8F96"),
}
ACCENTS = {"Blurple": "#5865F2", "Pink": "#EB459E", "Teal": "#1ABC9C",
           "Orange": "#F57731", "Purple": "#9B59B6"}

# defaults (overwritten by apply_theme)
BG = PANEL = INPUT = ITEM_HOVER = CHIP_HOVER = CARD_BORDER = ""
TEXT = SUBTEXT = MUTED = DIM = ""
BLURPLE = "#5865F2"   # accent / selected color
BLURPLE_H = "#4752C4"
GREEN, GREEN_H = "#23A55A", "#1A8748"
RED, RED_H = "#DA373C", "#B82C30"
YELLOW = "#F0B232"
FONT = "Segoe UI"
MAX_SHOWN = 60


def shade(hex_color, factor=0.82):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % (int(r * factor), int(g * factor), int(b * factor))


def apply_theme(theme, accent):
    t = THEMES.get(theme, THEMES["Discord Dark"])
    g = globals()
    for k in ("BG", "PANEL", "INPUT", "ITEM_HOVER", "CHIP_HOVER", "CARD_BORDER",
              "TEXT", "SUBTEXT", "MUTED", "DIM"):
        g[k] = t[k]
    g["BLURPLE"] = accent
    g["BLURPLE_H"] = shade(accent)
    ctk.set_appearance_mode(t["mode"])


apply_theme("Discord Dark", ACCENTS["Blurple"])


# --------------------------------------------------------------- helpers ----
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except OSError:
        pass


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def color_for(name):
    h = int(hashlib.md5(name.encode("utf-8")).hexdigest()[:6], 16) % 360
    r, g, b = colorsys.hsv_to_rgb(h / 360, 0.55, 0.78)
    return "#%02X%02X%02X" % (int(r * 255), int(g * 255), int(b * 255))


def fmt_elapsed(sec):
    sec = int(sec)
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def clean_text(s):
    s = s.strip()[:128]
    return s + " " if len(s) == 1 else s  # Discord rejects 1-char strings


# ---- logos -------------------------------------------------------------------
def logo_file(name):
    return os.path.join(LOGO_DIR, hashlib.md5(name.lower().encode("utf-8")).hexdigest()[:16] + ".png")


def save_logo(name, src):
    """Center-crop to a square, resize to 256px and store as PNG."""
    os.makedirs(LOGO_DIR, exist_ok=True)
    img = Image.open(src).convert("RGBA")
    w, h = img.size
    m = min(w, h)
    left, top = (w - m) // 2, (h - m) // 2
    img = img.crop((left, top, left + m, top + m)).resize((256, 256), Image.Resampling.LANCZOS)
    img.save(logo_file(name), "PNG")


def _ctk_image(img, size):
    return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))


def rounded_logo(path, size):
    scale = 4
    s = size * scale
    img = Image.open(path).convert("RGBA").resize((s, s), Image.Resampling.LANCZOS)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.26), fill=255)
    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return _ctk_image(out, size)


def letter_image(letter, color, size):
    """Rounded colored square with a letter (drawn 4x for smooth edges)."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.26), fill=color)
    font = None
    for f in ("segoeuib.ttf", "seguisb.ttf", "arialbd.ttf"):
        try:
            font = ImageFont.truetype(f, int(s * 0.52))
            break
        except OSError:
            continue
    if font is None:
        try:
            font = ImageFont.load_default(size=int(s * 0.52))
        except TypeError:
            font = None
    try:
        d.text((s / 2, s / 2), letter, fill="white", font=font, anchor="mm")
    except ValueError:
        d.text((s // 3, s // 4), letter, fill="white", font=font)
    return _ctk_image(img, size)


# ---- launch with Windows -------------------------------------------------------
def startup_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --startup'
    pyw = sys.executable
    if pyw.lower().endswith("python.exe"):
        pyw = pyw[:-10] + "pythonw.exe"
    return f'"{pyw}" "{os.path.abspath(__file__)}" --startup'


def is_autostart():
    if not WINREG_OK:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, "Bluff")
            return True
    except OSError:
        return False


def set_autostart(enabled):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, "Bluff", 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(k, "Bluff")
            except FileNotFoundError:
                pass


def explain(exc):
    """Turn an exception into (kind, friendly message). kind: retry | fatal."""
    n = type(exc).__name__
    if n == "DiscordNotFound":
        return "retry", "Discord isn't open. Start the Discord desktop app - I'll keep trying."
    if n == "InvalidID":
        return "fatal", "Discord rejected that Application ID. Check games.json or the Custom Application ID box."
    if n in ("PipeClosed", "InvalidPipe", "ConnectionTimeout", "ResponseTimeout") or isinstance(exc, OSError):
        return "retry", "Lost connection to Discord. Reconnecting..."
    return "retry", f"Discord error ({n}). Retrying..."


# ------------------------------------------------------ game ID resolver ----
class IdResolver:
    """Maps game names to Discord application IDs using Discord's public
    'detectable applications' list (cached locally)."""

    def __init__(self):
        self.index = {}
        self._build(load_json(CACHE_FILE, []))

    def _build(self, apps):
        idx = {}
        for a in apps:
            for n in [a.get("name", "")] + list(a.get("aliases") or []):
                if n and norm(n) not in idx:
                    idx[norm(n)] = str(a.get("id", ""))
        self.index = idx

    def refresh(self):
        req = urllib.request.Request(DETECTABLE_URL, headers={"User-Agent": "Mozilla/5.0 Bluff"})
        with urllib.request.urlopen(req, timeout=25) as r:
            apps = json.load(r)
        slim = [{"id": a["id"], "name": a["name"], "aliases": a.get("aliases", [])}
                for a in apps if "id" in a and "name" in a]
        save_json(CACHE_FILE, slim)
        self._build(slim)
        return len(slim)

    def lookup(self, name):
        return self.index.get(norm(name))

    @property
    def empty(self):
        return not self.index


# -------------------------------------------------------- Rich Presence -----
class RPCWorker:
    """Runs pypresence on its own thread; reconnects automatically."""

    def __init__(self, report):
        self.report = report  # report(kind, message)
        self.thread = None
        self.stop_evt = threading.Event()
        self.wake = threading.Event()
        self.payload = None

    def start(self, payload):
        self.stop()
        self.payload = payload
        self.stop_evt = threading.Event()
        self.wake = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(self.stop_evt, self.wake), daemon=True)
        self.thread.start()

    def update(self, payload):
        self.payload = payload
        self.wake.set()

    def stop(self):
        if self.thread and self.thread.is_alive():
            self.stop_evt.set()
            self.wake.set()
            self.thread.join(timeout=3)
        self.thread = None

    @staticmethod
    def _close(rpc):
        for fn in (rpc.clear, rpc.close):
            try:
                fn()
            except Exception:
                pass

    def _run(self, stop, wake):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        rpc, cur_id = None, None
        try:
            while not stop.is_set():
                p = dict(self.payload)
                try:
                    if rpc is not None and cur_id != p["client_id"]:
                        self._close(rpc)
                        rpc = None
                    if rpc is None:
                        self.report("connecting", "Connecting to Discord...")
                        rpc = Presence(p["client_id"], loop=loop)
                        rpc.connect()
                        cur_id = p["client_id"]
                    kwargs = {"start": p["start"]}
                    if p["details"]:
                        kwargs["details"] = p["details"]
                    if p["state"]:
                        kwargs["state"] = p["state"]
                    if p.get("image"):
                        kwargs["large_image"] = p["image"]
                        kwargs["large_text"] = p["name"]
                    rpc.update(**kwargs)
                    self.report("running", p["name"])
                    wake.wait(15)  # heartbeat; also wakes on live edits
                    wake.clear()
                except Exception as exc:  # noqa: BLE001
                    kind, msg = explain(exc)
                    if rpc is not None:
                        self._close(rpc)
                        rpc = None
                    if kind == "fatal":
                        self.report("fatal", msg)
                        return
                    self.report("retry", msg)
                    stop.wait(5)
        finally:
            if rpc is not None:
                self._close(rpc)
            loop.close()


# ------------------------------------------------------------------ GUI -----
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.settings = load_json(SETTINGS_FILE, {})
        self.theme = self.settings.get("theme", "Discord Dark")
        if self.theme not in THEMES:
            self.theme = "Discord Dark"
        self.accent = self.settings.get("accent", ACCENTS["Blurple"])
        apply_theme(self.theme, self.accent)

        self.title("Bluff")
        self.geometry("1000x740")
        self.minsize(940, 700)
        self.configure(fg_color=BG)
        self.after(250, self._set_window_icon)  # CustomTkinter sets its own icon first

        self.user_games = self._load_user_games()
        self.resolver = IdResolver()
        self.q = queue.Queue()
        self.worker = RPCWorker(lambda k, m: self.q.put((k, m)))
        self.running = False
        self.start_ts = None
        self.applied_minutes = None
        self.tray = None
        self.selected = self.settings.get("game")
        self.buttons = {}
        self.shown = []
        self._timers = {}
        self._icons = {}
        self.status_text, self.status_color = "Idle", None
        self._pending_autostart = False

        self._init_vars()
        self._build_ui()
        self.rebuild_list()
        self.update_preview()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind("<Unmap>", self._on_unmap)
        self.bind("<Control-f>", lambda _e: self.search_entry.focus_set())
        self.after(200, self._poll)
        self.after(1000, self._tick)

        if self.resolver.empty:
            self.set_status("Downloading game IDs from Discord's public list...", YELLOW)
            self.refresh_ids()
        if self.var_auto.get() and self.selected:
            self._pending_autostart = True
            if not self.resolver.empty:
                self.after(900, self._do_autostart)
        if STARTUP_LAUNCH and self.var_start_min.get():
            self.after(400, self._startup_minimize)

    # -- variables ----------------------------------------------------------
    def _init_vars(self):
        s = self.settings
        self.var_search = ctk.StringVar()
        self.var_details = ctk.StringVar(value=s.get("details", ""))
        self.var_state = ctk.StringVar(value=s.get("state", ""))
        self.var_minutes = ctk.StringVar(value=str(s.get("minutes", "0")))
        self.var_appid = ctk.StringVar(value=s.get("app_id", ""))
        self.var_image = ctk.StringVar()
        self.var_theme = ctk.StringVar(value=self.theme)
        self.var_tray = ctk.BooleanVar(value=bool(s.get("tray", False)) and TRAY_OK)
        self.var_winstart = ctk.BooleanVar(value=is_autostart())
        self.var_start_min = ctk.BooleanVar(value=bool(s.get("start_minimized", False)))
        self.var_auto = ctk.BooleanVar(value=bool(s.get("auto_start", False)))
        self.game_images = dict(s.get("game_images", {}))
        self._loading_image = False
        self._load_game_image()

        self.var_search.trace_add("write", lambda *_: self._on_search())
        for v in (self.var_details, self.var_state, self.var_minutes, self.var_appid):
            v.trace_add("write", lambda *_: self._on_field_change())
        self.var_image.trace_add("write", lambda *_: self._on_image_change())

    def _load_game_image(self):
        self._loading_image = True
        self.var_image.set(self.game_images.get(self.selected, "") if self.selected else "")
        self._loading_image = False

    def _on_image_change(self):
        if self._loading_image:
            return
        if self.selected:
            self.game_images[self.selected] = self.var_image.get().strip()
        self._schedule_save()
        self._schedule_push()

    # -- data ---------------------------------------------------------------
    def _load_user_games(self):
        data = load_json(GAMES_FILE, None)
        if not isinstance(data, dict):
            data = {"_help": "Add games as \"Game Name\": \"application id\". "
                             "Leave the id empty (\"\") to auto-detect it."}
            save_json(GAMES_FILE, data)
        return {k: str(v).strip() for k, v in data.items() if not k.startswith("_")}

    def _save_user_games(self):
        data = load_json(GAMES_FILE, {})
        help_text = data.get("_help") if isinstance(data, dict) else None
        out = {"_help": help_text} if help_text else {}
        out.update(self.user_games)
        save_json(GAMES_FILE, out)

    def all_games(self):
        seen, out = set(), []
        for n in list(self.user_games) + GAMES:
            if n.lower() not in seen:
                seen.add(n.lower())
                out.append(n)
        return out

    def resolve_id(self, name):
        return self.user_games.get(name) or self.resolver.lookup(name)

    def refresh_ids(self):
        def job():
            try:
                n = self.resolver.refresh()
                self.q.put(("ids_ready", f"Loaded {n} game IDs from Discord."))
            except Exception:  # noqa: BLE001
                self.q.put(("ids_fail", "Couldn't download game IDs (offline?). Using cached / games.json IDs."))
        threading.Thread(target=job, daemon=True).start()

    # -- widget helpers -----------------------------------------------------
    def _entry(self, parent, var, placeholder, **kw):
        e = ctk.CTkEntry(parent, textvariable=var, placeholder_text=placeholder, height=40,
                         corner_radius=10, fg_color=INPUT, border_width=1, border_color=INPUT,
                         text_color=TEXT, placeholder_text_color=DIM, font=(FONT, 13), **kw)
        e.bind("<FocusIn>", lambda _e: e.configure(border_color=BLURPLE), add="+")
        e.bind("<FocusOut>", lambda _e: e.configure(border_color=INPUT), add="+")
        return e

    @staticmethod
    def _caption(parent, text):
        return ctk.CTkLabel(parent, text=text, font=(FONT, 11, "bold"), text_color=MUTED, anchor="w")

    @staticmethod
    def _switch(parent, text, var, command=None):
        return ctk.CTkSwitch(parent, text=text, variable=var, command=command, font=(FONT, 12),
                             text_color=TEXT, progress_color=BLURPLE, fg_color=CHIP_HOVER,
                             button_color="#FFFFFF", button_hover_color="#E6E6E6")

    def get_icon(self, name, size):
        if not PIL_OK:
            return None
        key = (name, size)
        if key not in self._icons:
            img = None
            if name and os.path.exists(logo_file(name)):
                try:
                    img = rounded_logo(logo_file(name), size)
                except Exception:  # noqa: BLE001
                    img = None
            if img is None:
                img = letter_image(name[0].upper(), color_for(name), size) if name \
                    else letter_image("?", BLURPLE, size)
            self._icons[key] = img
        return self._icons[key]

    def _drop_icons(self, name):
        for k in [k for k in self._icons if k[0] == name]:
            del self._icons[k]

    def _debounce(self, key, ms, fn):
        if key in self._timers:
            try:
                self.after_cancel(self._timers[key])
            except Exception:
                pass
        self._timers[key] = self.after(ms, fn)

    # -- UI -----------------------------------------------------------------
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_left()
        self._build_right()

    def _build_left(self):
        left = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=16, width=360)
        left.grid(row=0, column=0, sticky="nsew", padx=(16, 8), pady=16)
        left.grid_propagate(False)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(2, weight=1)

        title = ctk.CTkFrame(left, fg_color="transparent")
        title.grid(row=0, column=0, sticky="w", padx=18, pady=(18, 10))
        logo = self._logo_image(34)
        if logo is not None:
            ctk.CTkLabel(title, text="", image=logo).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(title, text="Choose a game", font=(FONT, 22, "bold"), text_color=TEXT
                     ).pack(side="left")

        sf = ctk.CTkFrame(left, fg_color="transparent")
        sf.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))
        self.search_entry = self._entry(sf, self.var_search, "Search games...   (Ctrl+F)")
        self.search_entry.pack(fill="x")
        self.search_entry.bind("<Return>", self._search_enter)
        self.search_entry.bind("<Escape>", lambda _e: self.var_search.set(""))
        self.clear_btn = ctk.CTkButton(sf, text="\u2715", width=26, height=26, corner_radius=13,
                                       fg_color="transparent", hover_color=ITEM_HOVER, text_color=MUTED,
                                       font=(FONT, 12), command=lambda: self.var_search.set(""))
        if self.var_search.get():
            self.clear_btn.place(relx=1.0, x=-8, rely=0.5, anchor="e")

        self.list = ctk.CTkScrollableFrame(left, fg_color="transparent",
                                           scrollbar_button_color=ITEM_HOVER,
                                           scrollbar_button_hover_color=CHIP_HOVER)
        self.list.grid(row=2, column=0, sticky="nsew", padx=(6, 2))

        self.footer = ctk.CTkLabel(left, text="", font=(FONT, 12), text_color=MUTED, anchor="w")
        self.footer.grid(row=3, column=0, sticky="w", padx=18, pady=(8, 0))
        ctk.CTkLabel(left, text="Dimmed games have no Application ID yet.", font=(FONT, 11),
                     text_color=DIM, anchor="w").grid(row=4, column=0, sticky="w", padx=18, pady=(0, 6))

        btns = ctk.CTkFrame(left, fg_color="transparent")
        btns.grid(row=5, column=0, sticky="ew", padx=14, pady=(0, 14))
        btns.grid_columnconfigure((0, 1, 2), weight=1)
        for i, (label, cmd) in enumerate((("+ Add game", self.add_game),
                                          ("Refresh IDs", self._manual_refresh),
                                          ("games.json", self.open_games_file))):
            ctk.CTkButton(btns, text=label, height=34, corner_radius=8, font=(FONT, 12, "bold"),
                          fg_color=ITEM_HOVER, hover_color=CHIP_HOVER, text_color=TEXT, command=cmd
                          ).grid(row=0, column=i, sticky="ew", padx=3)

    def _build_right(self):
        right = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=16)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 16), pady=16)

        head = ctk.CTkFrame(right, fg_color="transparent")
        head.pack(fill="x", padx=22, pady=(16, 8))
        ctk.CTkLabel(head, text="Preview", font=(FONT, 22, "bold"), text_color=TEXT).pack(side="left")
        self.pill = ctk.CTkLabel(head, text="PREVIEW", font=(FONT, 10, "bold"), text_color=MUTED,
                                 fg_color=ITEM_HOVER, corner_radius=11, width=78, height=22)
        self.pill.pack(side="right")

        # activity card (mimics Discord's profile card)
        card = ctk.CTkFrame(right, fg_color=INPUT, corner_radius=14, border_width=1, border_color=CARD_BORDER)
        card.pack(fill="x", padx=20, pady=(0, 4))
        ctk.CTkLabel(card, text="PLAYING A GAME", font=(FONT, 11, "bold"), text_color=MUTED
                     ).pack(anchor="w", padx=16, pady=(12, 8))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 14))
        self.icon = ctk.CTkLabel(row, text="", width=76, height=76, corner_radius=14, fg_color="transparent",
                                 font=(FONT, 32, "bold"), text_color="white")
        self.icon.pack(side="left")
        self.info = ctk.CTkFrame(row, fg_color="transparent")
        self.info.pack(side="left", padx=16, fill="x", expand=True)
        self.p_name = ctk.CTkLabel(self.info, text="", font=(FONT, 17, "bold"), text_color=TEXT,
                                   anchor="w", justify="left", wraplength=380)
        self.p_details = ctk.CTkLabel(self.info, text="", font=(FONT, 13), text_color=SUBTEXT,
                                      anchor="w", justify="left", wraplength=380)
        self.p_state = ctk.CTkLabel(self.info, text="", font=(FONT, 13), text_color=MUTED,
                                    anchor="w", justify="left", wraplength=380)
        self.p_time = ctk.CTkLabel(self.info, text="", font=(FONT, 13, "bold"), text_color=GREEN, anchor="w")

        self.id_hint = ctk.CTkLabel(right, text="", font=(FONT, 12), anchor="w", justify="left",
                                    wraplength=520)
        self.id_hint.pack(fill="x", padx=24, pady=(2, 2))

        # ---- tabs
        self.tabview = tv = ctk.CTkTabview(
            right, height=290, corner_radius=12, fg_color=PANEL,
            segmented_button_fg_color=INPUT, segmented_button_selected_color=BLURPLE,
            segmented_button_selected_hover_color=BLURPLE_H, segmented_button_unselected_color=INPUT,
            segmented_button_unselected_hover_color=ITEM_HOVER, text_color=TEXT)
        tv.pack(fill="x", padx=14, pady=(0, 2))
        for name in ("Activity", "Logo", "Settings"):
            tv.add(name)
        self._build_activity_tab(tv.tab("Activity"))
        self._build_logo_tab(tv.tab("Logo"))
        self._build_settings_tab(tv.tab("Settings"))

        # ---- start / stop
        self.btn = ctk.CTkButton(right, text="Start status", height=56, corner_radius=14,
                                 font=(FONT, 17, "bold"), fg_color=GREEN, hover_color=GREEN_H,
                                 text_color="white", command=self.toggle)
        self.btn.pack(fill="x", padx=20, pady=(10, 8))

        srow = ctk.CTkFrame(right, fg_color=INPUT, corner_radius=10)
        srow.pack(fill="x", padx=20, pady=(0, 14))
        self.status_dot = ctk.CTkLabel(srow, text="\u25CF", font=(FONT, 12), text_color=MUTED, width=20)
        self.status_dot.pack(side="left", padx=(12, 0), pady=9)
        self.status = ctk.CTkLabel(srow, text="Idle", font=(FONT, 12), text_color=MUTED, anchor="w",
                                   justify="left", wraplength=500)
        self.status.pack(side="left", fill="x", expand=True, padx=(4, 12), pady=9)

    def _build_activity_tab(self, tab):
        two = ctk.CTkFrame(tab, fg_color="transparent")
        two.pack(fill="x", padx=4)
        two.grid_columnconfigure((0, 1), weight=1, uniform="cols")
        for col, (label, var, ph) in enumerate((("DETAILS (OPTIONAL)", self.var_details, "e.g. Ranked match"),
                                                ("STATE (OPTIONAL)", self.var_state, "e.g. In a lobby"))):
            box = ctk.CTkFrame(two, fg_color="transparent")
            box.grid(row=0, column=col, sticky="ew", padx=(0, 6) if col == 0 else (6, 0))
            self._caption(box, label).pack(anchor="w", pady=(0, 3))
            self._entry(box, var, ph).pack(fill="x")

        self._caption(tab, "PLAYED FOR (MINUTES)").pack(anchor="w", padx=6, pady=(10, 3))
        prow = ctk.CTkFrame(tab, fg_color="transparent")
        prow.pack(fill="x", padx=4)
        self._entry(prow, self.var_minutes, "0", width=100).pack(side="left")
        for label, mins in (("30m", 30), ("1h", 60), ("5h", 300), ("20h", 1200), ("100h", 6000), ("Reset", 0)):
            ctk.CTkButton(prow, text=label, width=48, height=30, corner_radius=15, font=(FONT, 12, "bold"),
                          fg_color=ITEM_HOVER, hover_color=CHIP_HOVER, text_color=TEXT,
                          command=lambda m=mins: self.var_minutes.set(str(m))
                          ).pack(side="left", padx=(8, 0))

        self._caption(tab, "CUSTOM APPLICATION ID (OPTIONAL)").pack(anchor="w", padx=6, pady=(10, 3))
        self._entry(tab, self.var_appid, "Paste your own Discord application ID").pack(fill="x", padx=4)

    def _build_logo_tab(self, tab):
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=4, pady=(2, 0))
        ctk.CTkButton(row, text="Upload logo...", height=36, corner_radius=10, font=(FONT, 13, "bold"),
                      fg_color=BLURPLE, hover_color=BLURPLE_H, text_color="white",
                      command=self.upload_logo).pack(side="left")
        ctk.CTkButton(row, text="Remove", height=36, width=80, corner_radius=10, font=(FONT, 13, "bold"),
                      fg_color=ITEM_HOVER, hover_color=CHIP_HOVER, text_color=TEXT,
                      command=self.remove_logo).pack(side="left", padx=8)
        self.logo_status = ctk.CTkLabel(tab, text="", font=(FONT, 12), text_color=DIM, anchor="w")
        self.logo_status.pack(anchor="w", padx=8, pady=(6, 0))

        self._caption(tab, "DISCORD IMAGE (OPTIONAL)  -  https link or asset key").pack(anchor="w", padx=6, pady=(12, 3))
        self._entry(tab, self.var_image, "https://example.com/logo.png").pack(fill="x", padx=4)
        ctk.CTkLabel(tab, justify="left", anchor="w", wraplength=500, font=(FONT, 11), text_color=DIM,
                     text="Your uploaded logo shows inside Bluff (list + preview). Discord can't read files "
                          "from your PC, so to show an image on your profile paste a public https:// link to "
                          "it here, or the key of an image uploaded to your own Discord application "
                          "(use that application's ID in the Activity tab)."
                     ).pack(anchor="w", padx=8, pady=(6, 0))

    def _build_settings_tab(self, tab):
        r1 = ctk.CTkFrame(tab, fg_color="transparent")
        r1.pack(fill="x", padx=4, pady=(0, 6))
        ctk.CTkLabel(r1, text="Theme", font=(FONT, 12, "bold"), text_color=MUTED, width=60, anchor="w"
                     ).pack(side="left")
        ctk.CTkOptionMenu(r1, values=list(THEMES), variable=self.var_theme, command=self.on_theme,
                          width=170, height=32, corner_radius=8, font=(FONT, 12), dropdown_font=(FONT, 12),
                          fg_color=INPUT, button_color=ITEM_HOVER, button_hover_color=CHIP_HOVER,
                          text_color=TEXT, dropdown_fg_color=PANEL, dropdown_hover_color=ITEM_HOVER,
                          dropdown_text_color=TEXT).pack(side="left", padx=(8, 0))

        r2 = ctk.CTkFrame(tab, fg_color="transparent")
        r2.pack(fill="x", padx=4, pady=(0, 8))
        ctk.CTkLabel(r2, text="Accent", font=(FONT, 12, "bold"), text_color=MUTED, width=60, anchor="w"
                     ).pack(side="left")
        for c in ACCENTS.values():
            ctk.CTkButton(r2, text="", width=26, height=26, corner_radius=13, fg_color=c, hover_color=shade(c),
                          border_width=2 if c == self.accent else 0, border_color=TEXT,
                          command=lambda c=c: self.on_accent(c)).pack(side="left", padx=(8, 0))

        self._switch(tab, "Launch Bluff when Windows starts", self.var_winstart,
                     self._toggle_winstart).pack(anchor="w", padx=6, pady=3)
        self._switch(tab, "Start minimized to tray when launched with Windows", self.var_start_min,
                     self._schedule_save).pack(anchor="w", padx=6, pady=3)
        self._switch(tab, "Start my status automatically when Bluff opens", self.var_auto,
                     self._schedule_save).pack(anchor="w", padx=6, pady=3)
        ctk.CTkLabel(tab, text="Bluff waits for Discord, so it connects the moment Discord opens.",
                     font=(FONT, 11), text_color=DIM, anchor="w").pack(anchor="w", padx=50, pady=(0, 3))
        tray = self._switch(tab, "Minimize to system tray", self.var_tray, self._schedule_save)
        tray.pack(anchor="w", padx=6, pady=3)
        if not TRAY_OK:
            tray.configure(state="disabled", text="Minimize to system tray (needs pystray + Pillow)")

    # -- branding -----------------------------------------------------------
    def _set_window_icon(self):
        try:
            self.iconbitmap(ICON_ICO)
        except Exception:  # noqa: BLE001
            pass

    def _logo_image(self, size):
        if not PIL_OK or not os.path.exists(ICON_PNG):
            return None
        try:
            return _ctk_image(Image.open(ICON_PNG).convert("RGBA"), size)
        except Exception:  # noqa: BLE001
            return None

    # -- theme --------------------------------------------------------------
    def on_theme(self, choice):
        self.theme = choice
        self.after(50, self.rebuild_ui)

    def on_accent(self, color):
        self.accent = color
        self.after(50, self.rebuild_ui)

    def rebuild_ui(self):
        try:
            current_tab = self.tabview.get()
        except Exception:  # noqa: BLE001
            current_tab = "Activity"
        apply_theme(self.theme, self.accent)
        self.configure(fg_color=BG)
        for w in self.winfo_children():
            w.destroy()
        self._icons.clear()
        self.buttons = {}
        self._build_ui()
        try:
            self.tabview.set(current_tab)
        except Exception:  # noqa: BLE001
            pass
        self.rebuild_list()
        self.update_preview()
        self.set_button()
        self.set_status(self.status_text, self.status_color)
        self._schedule_save()

    # -- logos --------------------------------------------------------------
    def upload_logo(self):
        if not self.selected:
            self.set_status("Pick a game first.", RED)
            return
        if not PIL_OK:
            self.set_status("Install Pillow (pip install Pillow) to use custom logos.", RED)
            return
        path = filedialog.askopenfilename(
            title=f"Choose a logo for {self.selected}",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.ico"), ("All files", "*.*")])
        if not path:
            return
        try:
            save_logo(self.selected, path)
        except Exception as exc:  # noqa: BLE001
            self.set_status(f"Couldn't use that image: {exc}", RED)
            return
        self._refresh_logo_views()

    def remove_logo(self):
        if self.selected and os.path.exists(logo_file(self.selected)):
            try:
                os.remove(logo_file(self.selected))
            except OSError:
                pass
        self._refresh_logo_views()

    def _refresh_logo_views(self):
        name = self.selected
        if not name:
            return
        self._drop_icons(name)
        if name in self.buttons:
            icon = self.get_icon(name, 26)
            if icon is not None:
                self.buttons[name].configure(image=icon)
        self.update_preview()

    # -- search / list ------------------------------------------------------
    def _on_search(self):
        if self.var_search.get():
            self.clear_btn.place(relx=1.0, x=-8, rely=0.5, anchor="e")
            self.clear_btn.lift()
        else:
            self.clear_btn.place_forget()
        self._debounce("search", 180, self.rebuild_list)

    def _search_enter(self, _event=None):
        self.rebuild_list()
        if self.shown:
            self.select(self.shown[0])

    def rebuild_list(self):
        q = self.var_search.get().strip().lower()
        names = self.all_games()
        if q:
            starts = [n for n in names if n.lower().startswith(q)]
            rest = [n for n in names if q in n.lower() and n not in starts]
            matches = starts + rest
        else:
            matches = names
        self.shown = matches[:MAX_SHOWN]

        for b in self.buttons.values():
            b.destroy()
        self.buttons = {}
        for n in self.shown:
            sel = n == self.selected
            kw = {}
            icon = self.get_icon(n, 26)
            if icon is not None:
                kw = {"image": icon, "compound": "left"}
            b = ctk.CTkButton(
                self.list, text="  " + n, anchor="w", height=42, corner_radius=10, font=(FONT, 13),
                fg_color=BLURPLE if sel else "transparent",
                hover_color=BLURPLE_H if sel else ITEM_HOVER,
                text_color="white" if sel else (TEXT if self.resolve_id(n) else DIM),
                command=lambda n=n: self.select(n), **kw)
            b.pack(fill="x", pady=1, padx=4)
            self.buttons[n] = b
        try:
            self.list._parent_canvas.yview_moveto(0)
        except Exception:
            pass
        self.footer.configure(text=f"{len(names)} games - showing {len(self.shown)} (type to narrow)")

    def select(self, name):
        old = self.selected
        self.selected = name
        if old in self.buttons:
            self.buttons[old].configure(fg_color="transparent", hover_color=ITEM_HOVER,
                                        text_color=TEXT if self.resolve_id(old) else DIM)
        if name in self.buttons:
            self.buttons[name].configure(fg_color=BLURPLE, hover_color=BLURPLE_H, text_color="white")
        self._load_game_image()
        self.update_preview()
        self._schedule_save()
        self._schedule_push()

    def add_game(self):
        name = ctk.CTkInputDialog(text="Game name to show on your profile:", title="Add game").get_input()
        if not name or not name.strip():
            return
        name = name.strip()
        cid = ctk.CTkInputDialog(
            text="Discord Application ID for it\n(leave empty to auto-detect from Discord's list):",
            title="Application ID").get_input()
        self.user_games[name] = (cid or "").strip()
        self._save_user_games()
        self.var_search.set("")
        self.selected = name
        self._load_game_image()
        self.rebuild_list()
        self.update_preview()
        self._schedule_save()

    def open_games_file(self):
        self._save_user_games()
        try:
            os.startfile(GAMES_FILE)  # Windows
        except Exception:  # noqa: BLE001
            self.set_status(f"games.json is here: {GAMES_FILE}", YELLOW)

    def _manual_refresh(self):
        self.user_games = self._load_user_games()  # pick up edits made to games.json
        self.rebuild_list()
        self.update_preview()
        self.set_status("Reloaded games.json. Downloading game IDs from Discord...", YELLOW)
        self.refresh_ids()

    # -- preview ------------------------------------------------------------
    def _minutes(self):
        try:
            return max(0.0, min(float(self.var_minutes.get().strip() or 0), 525600.0))
        except ValueError:
            return None

    def update_preview(self):
        name = self.selected
        if PIL_OK:
            self.icon.configure(image=self.get_icon(name, 76), text="")
        else:
            self.icon.configure(text=name[0].upper() if name else "?",
                                fg_color=color_for(name) if name else BLURPLE)
        details = self.var_details.get().strip()
        state = self.var_state.get().strip()
        self.p_name.configure(text=name or "No game selected", text_color=TEXT if name else DIM)
        self.p_details.configure(text=details)
        self.p_state.configure(text=state)
        for w in (self.p_name, self.p_details, self.p_state, self.p_time):
            w.pack_forget()
        self.p_name.pack(anchor="w")
        if details:
            self.p_details.pack(anchor="w", pady=(2, 0))
        if state:
            self.p_state.pack(anchor="w", pady=(2, 0))
        if name:
            self.p_time.pack(anchor="w", pady=(4, 0))
        self._update_time()

        if not name:
            self.id_hint.configure(text="Pick a game on the left to get started.", text_color=DIM)
        elif self.var_appid.get().strip():
            self.id_hint.configure(text="\u2713  Using your custom Application ID.", text_color=GREEN)
        elif self.resolve_id(name):
            self.id_hint.configure(text="\u2713  Application ID found - ready to start.", text_color=GREEN)
        else:
            self.id_hint.configure(
                text="\u26A0  No Application ID found for this game yet. Paste one under Custom "
                     "Application ID (Activity tab), or add it with + Add game.", text_color=YELLOW)

        if not name:
            self.logo_status.configure(text="Pick a game first.", text_color=DIM)
        elif os.path.exists(logo_file(name)):
            self.logo_status.configure(text=f"\u2713  Custom logo set for {name}.", text_color=GREEN)
        else:
            self.logo_status.configure(text="No custom logo - using the auto-generated icon.", text_color=DIM)

    def _update_time(self):
        if self.running and self.start_ts:
            sec = time.time() - self.start_ts
        else:
            sec = (self._minutes() or 0) * 60
        self.p_time.configure(text=f"{fmt_elapsed(sec)} elapsed")

    def _tick(self):
        self._update_time()
        self.after(1000, self._tick)

    def _on_field_change(self):
        self.update_preview()
        self._schedule_save()
        self._schedule_push()

    # -- status / start / stop ---------------------------------------------
    def set_status(self, text, color=None):
        self.status_text, self.status_color = text, color
        self.status.configure(text=text, text_color=color or MUTED)
        self.status_dot.configure(text_color=color or MUTED)

    def set_button(self):
        if self.running:
            self.btn.configure(text="Stop status", fg_color=RED, hover_color=RED_H)
            self.pill.configure(text="\u25CF  LIVE", fg_color=GREEN, text_color="white")
        else:
            self.btn.configure(text="Start status", fg_color=GREEN, hover_color=GREEN_H)
            self.pill.configure(text="PREVIEW", fg_color=ITEM_HOVER, text_color=MUTED)

    def build_payload(self, reset_timer):
        name = self.selected
        if not name:
            return None, "Pick a game first."
        cid = self.var_appid.get().strip() or self.resolve_id(name)
        if not cid:
            return None, (f"No Discord Application ID known for \"{name}\". Paste one in "
                          "Custom Application ID (Activity tab), or add it to games.json.")
        if not cid.isdigit():
            return None, "Application IDs are numbers only (about 18 digits)."
        mins = self._minutes()
        if mins is None:
            return None, "\"Played for\" must be a number of minutes."
        if reset_timer or self.start_ts is None or mins != self.applied_minutes:
            self.start_ts = int(time.time() - mins * 60)
            self.applied_minutes = mins
        return {"client_id": cid, "name": name, "start": self.start_ts,
                "details": clean_text(self.var_details.get()),
                "state": clean_text(self.var_state.get()),
                "image": self.game_images.get(name, "").strip()[:256]}, None

    def toggle(self):
        if self.running:
            self.stop_status()
            return
        payload, err = self.build_payload(reset_timer=True)
        if err:
            self.set_status(err, RED)
            return
        self.running = True
        self.set_button()
        self.set_status("Connecting to Discord...", YELLOW)
        self.worker.start(payload)

    def stop_status(self):
        self.worker.stop()
        self.running = False
        self.start_ts = None
        self.set_button()
        self.set_status("Idle")
        self._update_time()

    def _schedule_push(self):
        if self.running:
            self._debounce("push", 800, self._push_live)

    def _push_live(self):
        if not self.running:
            return
        payload, err = self.build_payload(reset_timer=False)
        if err:
            self.set_status(err, RED)
            return
        self.worker.update(payload)

    def _poll(self):
        try:
            while True:
                kind, msg = self.q.get_nowait()
                if kind == "running" and self.running:
                    self.set_status(f"Running: {msg}", GREEN)
                elif kind in ("connecting", "retry") and self.running:
                    self.set_status(msg, YELLOW)
                elif kind == "fatal":
                    self.running = False
                    self.start_ts = None
                    self.set_button()
                    self.set_status(msg, RED)
                elif kind in ("ids_ready", "ids_fail"):
                    if kind == "ids_ready":
                        self.rebuild_list()
                        self.update_preview()
                    if not self.running:
                        self.set_status(msg, None if kind == "ids_ready" else YELLOW)
                    if self._pending_autostart:
                        self.after(300, self._do_autostart)
        except queue.Empty:
            pass
        self.after(200, self._poll)

    # -- startup behavior ---------------------------------------------------
    def _toggle_winstart(self):
        if not WINREG_OK:
            self.var_winstart.set(False)
            self.set_status("Launch with Windows only works on Windows.", RED)
            return
        try:
            set_autostart(bool(self.var_winstart.get()))
        except Exception as exc:  # noqa: BLE001
            self.var_winstart.set(not self.var_winstart.get())
            self.set_status(f"Couldn't change the Windows startup setting: {exc}", RED)

    def _do_autostart(self):
        if self._pending_autostart and not self.running:
            self._pending_autostart = False
            self.toggle()

    def _startup_minimize(self):
        if TRAY_OK:
            self.hide_to_tray()
        else:
            self.iconify()

    # -- settings -----------------------------------------------------------
    def _schedule_save(self):
        self._debounce("save", 500, self.save_settings)

    def save_settings(self):
        save_json(SETTINGS_FILE, {
            "game": self.selected,
            "details": self.var_details.get(),
            "state": self.var_state.get(),
            "minutes": self.var_minutes.get(),
            "app_id": self.var_appid.get(),
            "tray": bool(self.var_tray.get()),
            "theme": self.theme,
            "accent": self.accent,
            "start_minimized": bool(self.var_start_min.get()),
            "auto_start": bool(self.var_auto.get()),
            "game_images": {k: v for k, v in self.game_images.items() if v},
        })

    # -- tray / closing -----------------------------------------------------
    def _tray_image(self):
        try:
            return Image.open(ICON_PNG).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
        except Exception:  # noqa: BLE001
            pass
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((2, 2, 62, 62), radius=16, fill=(88, 101, 242, 255))
        try:
            font = ImageFont.load_default(size=40)
        except TypeError:
            font = None
        d.text((32, 32), "B", fill="white", font=font, anchor="mm")
        return img

    def hide_to_tray(self):
        self.withdraw()
        if self.tray is None:
            menu = pystray.Menu(
                pystray.MenuItem("Open Bluff", lambda *_: self.after(0, self.show_window), default=True),
                pystray.MenuItem("Quit", lambda *_: self.after(0, self.quit_app)))
            self.tray = pystray.Icon("Bluff", self._tray_image(), "Bluff", menu)
            self.tray.run_detached()

    def show_window(self):
        if self.tray is not None:
            self.tray.stop()
            self.tray = None
        self.deiconify()
        self.lift()

    def _on_unmap(self, event):
        if (TRAY_OK and self.var_tray.get() and event.widget is self
                and self.state() == "iconic"):
            self.after(50, self.hide_to_tray)

    def on_close(self):
        if TRAY_OK and self.var_tray.get():
            self.hide_to_tray()
        else:
            self.quit_app()

    def quit_app(self):
        self.save_settings()
        self.worker.stop()
        if self.tray is not None:
            self.tray.stop()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
