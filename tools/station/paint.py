"""`station paint`: the Three Watches.

Reads the paint locker (Jarvis's colours, words and wallpapers), checks every
value, works out which watch it is from sunrise and sunset, and writes small
colour files that niri, the bar, the terminal, the launcher, notifications and
the lock screen include. Nothing from the paint locker reaches the desktop
without passing `validate`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

from . import common as c

WATCHES = ("day", "evening", "night")
COLOR_KEYS = ("bg", "surface", "fg", "muted", "accent", "warn", "ok", "ring", "glow", "backdrop")
HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
LABEL_RE = re.compile(r"^[A-Z0-9 ·'\-]{1,24}$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
MAX_WALLPAPER = 8_000_000

DEFAULTS_FILE = Path(os.environ.get("STATION_PAINT_DEFAULTS", Path(__file__).parent / "data" / "watches.json"))

# Flexoki terminal palettes (Steph Ango, MIT): regular 0-7, then bright 0-7.
TERM_DARK = [
    "100F0F", "D14D41", "879A39", "D0A215", "4385BE", "CE5D97", "3AA99F", "878580",
    "575653", "AF3029", "66800B", "AD8301", "205EA6", "A02F6F", "24837B", "CECDC3",
]
TERM_LIGHT = [
    "100F0F", "AF3029", "66800B", "AD8301", "205EA6", "A02F6F", "24837B", "6F6E69",
    "575653", "D14D41", "879A39", "D0A215", "4385BE", "CE5D97", "3AA99F", "CECDC3",
]


# --- checking -------------------------------------------------------------


def _luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _plain_text(value, limit: int) -> bool:
    return (
        isinstance(value, str)
        and 0 < len(value) <= limit
        and all(ch.isprintable() for ch in value)
        and not any(ch in value for ch in '<>&"\\{}')
    )


def _number(value, lo, hi, kind=float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and lo <= value <= hi and (
        kind is float or float(value).is_integer()
    )


def validate(doc) -> tuple[dict | None, list[str]]:
    """Return (clean paint, problems). Clean paint is None if anything is off."""
    errors: list[str] = []
    if not isinstance(doc, dict):
        return None, ["watches.json must be a JSON object"]
    if doc.get("version") != 1:
        errors.append("version must be 1")
    if not (isinstance(doc.get("night_starts"), str) and TIME_RE.match(doc["night_starts"])):
        errors.append("night_starts must be HH:MM")
    if not _number(doc.get("evening_offset_minutes"), -180, 180, int):
        errors.append("evening_offset_minutes must be a whole number from -180 to 180")
    fallback = doc.get("fallback_times")
    if not (
        isinstance(fallback, dict)
        and all(isinstance(fallback.get(k), str) and TIME_RE.match(fallback[k]) for k in ("day", "evening"))
    ):
        errors.append("fallback_times needs day and evening as HH:MM")
    watches = doc.get("watches")
    if not isinstance(watches, dict) or set(watches) != set(WATCHES):
        errors.append("watches must have exactly: day, evening, night")
        return None, errors
    for name in WATCHES:
        w = watches[name]
        where = f"watches.{name}"
        if not isinstance(w, dict):
            errors.append(f"{where} must be an object")
            continue
        if not isinstance(w.get("dark"), bool):
            errors.append(f"{where}.dark must be true or false")
        if not (isinstance(w.get("label"), str) and LABEL_RE.match(w["label"])):
            errors.append(f"{where}.label: up to 24 capitals, digits, spaces or · ' -")
        if not _plain_text(w.get("greeting"), 60):
            errors.append(f"{where}.greeting: plain text up to 60 characters, no < > & \" \\ {{ }}")
        if not (isinstance(w.get("wallpaper"), str) and NAME_RE.match(w["wallpaper"])):
            errors.append(f"{where}.wallpaper: a name like 'night' or 'my-sky'")
        colors = w.get("colors")
        if not isinstance(colors, dict) or set(colors) != set(COLOR_KEYS):
            errors.append(f"{where}.colors needs exactly: {', '.join(COLOR_KEYS)}")
            continue
        bad = [k for k in COLOR_KEYS if not (isinstance(colors[k], str) and HEX_RE.match(colors[k]))]
        if bad:
            errors.append(f"{where}.colors not #RRGGBB: {', '.join(bad)}")
            continue
        if contrast(colors["fg"], colors["bg"]) < 7:
            errors.append(f"{where}: fg on bg must have contrast 7 or more (it's {contrast(colors['fg'], colors['bg']):.1f})")
        for key in ("muted", "accent", "warn"):
            if contrast(colors[key], colors["bg"]) < 3:
                errors.append(f"{where}: {key} on bg must have contrast 3 or more")
        glow = w.get("glow")
        if not (
            isinstance(glow, dict)
            and _number(glow.get("alpha"), 0, 0.7)
            and _number(glow.get("softness"), 0, 60, int)
            and _number(glow.get("spread"), -10, 20, int)
        ):
            errors.append(f"{where}.glow needs alpha 0-0.7, softness 0-60, spread -10-20")
        term = w.get("terminal")
        if term is not None and not (
            isinstance(term, list) and len(term) == 16 and all(isinstance(t, str) and HEX_RE.match(t) for t in term)
        ):
            errors.append(f"{where}.terminal, if given, must be 16 #RRGGBB colours")
    if errors:
        return None, errors
    return json.loads(json.dumps(doc)), []


def load_defaults() -> dict:
    doc = json.loads(DEFAULTS_FILE.read_text())
    clean, problems = validate(doc)
    if clean is None:  # the shipped defaults must always pass; tests enforce it
        raise RuntimeError("default paint is invalid: " + "; ".join(problems))
    return clean


def load_paint(locker: Path = c.PAINT) -> tuple[dict, list[str]]:
    path = locker / "watches.json"
    if not path.exists():
        return load_defaults(), []
    try:
        doc = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as err:
        return load_defaults(), [f"watches.json can't be read: {err}"]
    clean, problems = validate(doc)
    return (clean, []) if clean else (load_defaults(), problems)


# --- which watch is it -------------------------------------------------------


def _hm(text: str) -> dt.time:
    h, m = text.split(":")
    return dt.time(int(h), int(m))


def location() -> dict | None:
    loc = c.read_json(Path.home() / ".config" / "station" / "location.json")
    if isinstance(loc, dict) and _number(loc.get("lat"), -90, 90) and _number(loc.get("lon"), -180, 180):
        return loc
    return None


def sun_times(day: dt.date, lat: float, lon: float, tz) -> tuple[dt.datetime, dt.datetime] | None:
    try:
        from astral import Observer
        from astral.sun import sun
    except ImportError:
        return None
    try:
        s = sun(Observer(latitude=lat, longitude=lon), date=day, tzinfo=tz)
        return s["sunrise"], s["sunset"]
    except ValueError:  # polar day or night
        return None


def boundaries(paint: dict, when: dt.datetime, loc: dict | None) -> dict:
    tz = when.tzinfo
    day = when.date()
    times = sun_times(day, loc["lat"], loc["lon"], tz) if loc else None
    if times:
        day_start = times[0]
        evening_start = times[1] + dt.timedelta(minutes=paint["evening_offset_minutes"])
    else:
        day_start = dt.datetime.combine(day, _hm(paint["fallback_times"]["day"]), tz)
        evening_start = dt.datetime.combine(day, _hm(paint["fallback_times"]["evening"]), tz)
    night = _hm(paint["night_starts"])
    night_start = dt.datetime.combine(day, night, tz)
    if night < dt.time(12, 0):  # e.g. 00:30 means after midnight
        night_start += dt.timedelta(days=1)
    evening_start = min(evening_start, night_start - dt.timedelta(minutes=30))
    day_start = min(day_start, evening_start - dt.timedelta(minutes=30))
    return {"day": day_start, "evening": evening_start, "night": night_start}


def which_watch(paint: dict, when: dt.datetime, loc: dict | None) -> tuple[str, dt.datetime]:
    """The current watch and when the next one begins."""
    b = boundaries(paint, when, loc)
    if when < b["day"]:
        return "night", b["day"]
    if when < b["evening"]:
        return "day", b["evening"]
    if when < b["night"]:
        return "evening", b["night"]
    tomorrow = boundaries(paint, when + dt.timedelta(days=1), loc)
    return "night", tomorrow["day"]


# --- writing the colour files ---------------------------------------------------


def _rgba(hex_color: str, alpha: float) -> str:
    return f"{hex_color.lstrip('#')}{round(alpha * 255):02x}"


def render_files(name: str, w: dict) -> dict[str, str]:
    col = w["colors"]
    g = w["glow"]
    plain = {k: v.lstrip("#") for k, v in col.items()}
    term = [t.lstrip("#") for t in w["terminal"]] if w.get("terminal") else (TERM_DARK if w["dark"] else TERM_LIGHT)
    theme = "dark" if w["dark"] else "light"

    niri = f"""// Written by `station paint` for the {name} watch. Don't edit; it's rewritten.
layout {{
    focus-ring {{
        active-color "{col['ring']}"
        inactive-color "{col['muted']}"
    }}
    shadow {{
        on
        softness {g['softness']}
        spread {g['spread']}
        color "#{_rgba(col['glow'], g['alpha'])}"
        inactive-color "#{_rgba(col['glow'], g['alpha'] / 3)}"
    }}
}}
overview {{
    backdrop-color "{col['backdrop']}"
}}
"""
    waybar = "/* Written by `station paint`. */\n" + "".join(
        f"@define-color {k} {col[k]};\n" for k in ("bg", "surface", "fg", "muted", "accent", "warn", "ok")
    )
    foot_colors = "\n".join(
        [f"background={plain['bg'] if w['dark'] else plain['surface']}", f"foreground={plain['fg']}"]
        + [f"regular{i}={term[i]}" for i in range(8)]
        + [f"bright{i}={term[8 + i]}" for i in range(8)]
        + [f"cursor={plain['bg']} {plain['accent']}", f"selection-background={plain['muted']}", f"selection-foreground={plain['bg']}"]
    )
    foot = f"# Written by `station paint`.\n[main]\ninitial-color-theme={theme}\n\n[colors-{theme}]\n{foot_colors}\n"
    fuzzel = (
        "# Written by `station paint`.\n[colors]\n"
        f"background={plain['surface']}f2\ntext={plain['fg']}ff\nprompt={plain['accent']}ff\n"
        f"placeholder={plain['muted']}ff\ninput={plain['fg']}ff\nmatch={plain['accent']}ff\n"
        f"selection={plain['muted']}55\nselection-text={plain['fg']}ff\nselection-match={plain['accent']}ff\n"
        f"border={plain['ring']}ff\n"
    )
    mako = (
        "# Written by `station paint`.\n"
        f"background-color={col['surface']}\ntext-color={col['fg']}\nborder-color={col['ring']}\n"
        f"progress-color=over {col['accent']}\n\n[urgency=critical]\nborder-color={col['warn']}\n"
    )
    swaylock = "\n".join(
        [
            f"color={plain['bg']}",
            f"inside-color={plain['surface']}",
            f"ring-color={plain['muted']}",
            f"key-hl-color={plain['accent']}",
            f"bs-hl-color={plain['warn']}",
            f"text-color={plain['fg']}",
            f"inside-ver-color={plain['surface']}",
            f"ring-ver-color={plain['accent']}",
            f"inside-wrong-color={plain['surface']}",
            f"ring-wrong-color={plain['warn']}",
            "line-color=00000000",
            "separator-color=00000000",
            "font=DM Mono",
            "indicator-radius=90",
            "indicator-thickness=6",
            "show-failed-attempts",
        ]
    ) + "\n"
    return {
        "niri.kdl": niri,
        "waybar.css": waybar,
        "foot.ini": foot,
        "fuzzel.ini": fuzzel,
        "mako.ini": mako,
        "swaylock.conf": swaylock,
    }


def watch_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "station" / "watch"


def write_if_changed(path: Path, text: str) -> bool:
    try:
        if path.read_text() == text:
            return False
    except FileNotFoundError:
        pass
    c.write_text(path, text, mode=0o644)
    return True


# --- wallpaper ---------------------------------------------------------------


def wallpaper_path(name: str, fallback: str, locker: Path = c.PAINT) -> Path | None:
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "station" / "wallpapers"
    for ext in ("png", "svg"):
        p = locker / "wallpapers" / f"{name}.{ext}"
        if p.is_file() and 0 < p.stat().st_size <= MAX_WALLPAPER:
            if ext == "png":
                with open(p, "rb") as fh:
                    if fh.read(8) == b"\x89PNG\r\n\x1a\n":
                        return p
                continue
            digest = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            out = cache / f"{name}-{digest}.png"
            if out.exists():
                return out
            out.parent.mkdir(parents=True, exist_ok=True)
            res = c.run(["resvg", "--width", "1920", "--height", "1080", str(p), str(out)], check=False, timeout=60)
            if res.returncode == 0 and out.exists():
                return out
    builtin = os.environ.get("STATION_WALLPAPERS")
    if builtin:
        for candidate in (name, fallback):
            p = Path(builtin) / f"{candidate}.png"
            if p.is_file():
                return p
    return None


# --- commands -----------------------------------------------------------------


def _signal_waybar(sig: str) -> None:
    c.run(["pkill", f"-{sig}", "-x", "waybar"], check=False)


def _apply_effects(changed: set[str], w: dict, wall: Path | None, state: dict) -> None:
    if "waybar.css" in changed:
        _signal_waybar("USR2")  # reload style
    _signal_waybar("RTMIN+8")  # refresh the watch label
    if "mako.ini" in changed:
        c.run(["makoctl", "reload"], check=False)
    scheme = "'prefer-dark'" if w["dark"] else "'default'"
    c.run(["dconf", "write", "/org/gnome/desktop/interface/color-scheme", scheme], check=False)
    if wall and shutil.which("awww"):
        shown = c.run(["awww", "query"], check=False).stdout
        if str(wall) not in shown:
            c.run(
                ["awww", "img", str(wall), "--transition-type", "fade", "--transition-duration", "2"],
                check=False,
                timeout=30,
            )
            state["wallpaper"] = str(wall)


def cmd_render(args) -> int:
    out = watch_dir()
    if args.defaults_only:
        paint, problems = load_defaults(), []
    else:
        paint, problems = load_paint()
    when = c.now()
    name, next_at = which_watch(paint, when, location())
    if args.watch:
        name = args.watch
    w = paint["watches"][name]
    files = render_files(name, w)
    changed = {fname for fname, text in files.items() if write_if_changed(out / fname, text)}
    status = {
        "watch": name,
        "label": w["label"],
        "greeting": w["greeting"],
        "next": next_at.isoformat(timespec="minutes"),
        "next_label": paint["watches"][WATCHES[(WATCHES.index(name) + 1) % 3]]["label"],
        "problems": problems,
    }
    if write_if_changed(out / "status.json", json.dumps(status, indent=2) + "\n"):
        changed.add("status.json")
    if args.defaults_only:
        return 0
    state_path = out / "state.json"
    state = c.read_json(state_path, {}) or {}
    wall = wallpaper_path(w["wallpaper"], name)
    _apply_effects(changed, w, wall, state)
    if problems:
        digest = hashlib.sha256("\n".join(problems).encode()).hexdigest()
        if state.get("reported") != digest:
            c.note("paint-rejected", "Paint locker didn't pass the checks; using the defaults", "\n".join(problems))
            state["reported"] = digest
    else:
        state.pop("reported", None)
    c.write_json(state_path, state)
    print(f"{w['label']} (next watch at {next_at:%H:%M})" + (f"; {len(problems)} paint problem(s)" if problems else ""))
    return 0


def cmd_check(args) -> int:
    path = Path(args.path) if args.path else c.PAINT / "watches.json"
    try:
        doc = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as err:
        print(f"Can't read {path}: {err}")
        return 1
    clean, problems = validate(doc)
    if clean is None:
        print("Not OK:")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("OK: this paint will be accepted.")
    return 0


def cmd_status(args) -> int:
    status = c.read_json(watch_dir() / "status.json", {}) or {}
    label = status.get("label", "THE STATION")
    if args.waybar:
        tip = status.get("greeting", "")
        if status.get("next"):
            try:
                at = dt.datetime.fromisoformat(status["next"]).strftime("%H:%M")
                tip += f"\n{status.get('next_label', 'Next watch')} at {at}"
            except ValueError:
                pass
        if status.get("problems"):
            tip += "\nPaint problems: using the defaults"
        print(json.dumps({"text": label, "tooltip": tip, "class": status.get("watch", "day")}))
        return 0
    print(json.dumps(status, indent=2))
    return 0
