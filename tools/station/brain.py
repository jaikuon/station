"""`station brain`: which brain Bosun thinks with.

Claude, on Javi's plan, is the main brain. When its usage runs out, the
station notices by itself and moves Bosun to the backup brain (GLM through
NanoGPT, run by the deckhand), then moves it back once Claude answers again.
Javi sets it up once (`sudo station brain setup`) and never has to touch it.

Root decides which brain runs. Bosun can read which one it's on, but can't
switch, and can't read the NanoGPT key.
"""

from __future__ import annotations

import datetime as dt
import getpass
import grp
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import common as c

BRAIN = c.STATE / "brain"
MODE_FILE = BRAIN / "mode"  # Javi's choice: auto, claude or glm
ACTIVE_FILE = BRAIN / "active"  # what's running now: claude or glm
MODEL_FILE = BRAIN / "model"  # the backup brain's model id on NanoGPT
KEY_FILE = BRAIN / "nanogpt.key"  # root:jarvis 0640, read only by Claude Code's key helper
STATE_FILE = BRAIN / "state.json"

NANOGPT = "https://nano-gpt.com/api"
SOCKET = "/run/jarvis/tmux.sock"
MODES = ("auto", "claude", "glm")
PROBE_EVERY = 30 * 60  # while on the backup brain, ask Claude every half hour
SLOW_PROBE = 3 * 3600  # ...or every three hours if Claude ran out again within an hour
BUSY_LIMIT = 2 * 3600  # a deckhand run older than this is treated as stuck

# What Claude Code shows when the plan runs out ("You've hit your session
# limit · resets 3pm", "Usage limit reached ..."). Lines starting with an
# arrow are incoming Discord messages, so Javi typing those words doesn't count.
LIMIT_RE = re.compile(r"you(?:'|’)ve hit your [a-z ]*limit|usage limit reached", re.IGNORECASE)
PASTE_MARKERS = re.compile(r"\x1b\[20[01]~")
UA = "station (https://github.com/jaikuon/station, 1.0)"


# --- state --------------------------------------------------------------


def _read(path, default: str) -> str:
    try:
        return path.read_text().strip() or default
    except OSError:
        return default


def mode() -> str:
    m = _read(MODE_FILE, "auto")
    return m if m in MODES else "auto"


def active() -> str:
    return "glm" if _read(ACTIVE_FILE, "claude") == "glm" else "claude"


def model() -> str:
    return _read(MODEL_FILE, "")


def ready() -> bool:
    """Is the backup brain set up (a key and a model)?

    Only whether the key file exists: inside Bosun's sandbox the key is
    swapped for an empty file, so its size would say "not set up"."""
    return KEY_FILE.exists() and bool(model())


def state() -> dict:
    return c.read_json(STATE_FILE, {}) or {}


def limit_line(text: str) -> str | None:
    """The last usage-limit message in Claude Code's screen, if any."""
    found = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("←", "<-")):
            continue
        if LIMIT_RE.search(s):
            found = s
    return found


def decide(mode: str, active: str, ready: bool, limit_seen: bool, claude_back: bool) -> str:
    """Which brain should run. `claude_back` only matters on the backup brain."""
    if not ready or mode == "claude":
        return "claude"
    if mode == "glm":
        return "glm"
    if active == "claude":
        return "glm" if limit_seen else "claude"
    return "claude" if claude_back else "glm"


# --- doing it -----------------------------------------------------------


def systemctl(*args: str, timeout: float = 120) -> int:
    try:
        return c.run(["systemctl", *args], check=False, timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        return 124


def pane_text() -> str:
    try:
        proc = c.run(
            ["tmux", "-S", SOCKET, "capture-pane", "-p", "-J", "-t", "jarvis", "-S", "-80"],
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout if proc.returncode == 0 else ""


def deckhand_busy() -> bool:
    busy = c.JARVIS_HOME / "deckhand" / "busy"
    try:
        return time.time() - busy.stat().st_mtime < BUSY_LIMIT
    except OSError:
        return False


def switch_to(target: str, reason: str) -> None:
    st = state()
    previous = active()
    BRAIN.mkdir(parents=True, exist_ok=True)
    c.write_text(ACTIVE_FILE, target + "\n")
    try:
        lasted = time.time() - dt.datetime.fromisoformat(st["since"]).timestamp()
    except (KeyError, TypeError, ValueError):
        lasted = None
    st.update({"since": c.now_iso(), "reason": reason, "lastProbe": time.time()})
    if target == "glm":
        st["glmSince"] = st["since"]
        # Back on Claude for under an hour and out again: one of its limits
        # is still spent, so don't keep flipping; ask less often.
        st["probeEvery"] = SLOW_PROBE if previous == "claude" and lasted is not None and lasted < 3600 else PROBE_EVERY
        systemctl("stop", "jarvis.service")
        print(f"Moved Bosun to the backup brain ({model()}): {reason}")
    else:
        systemctl("start", "jarvis.service")
        if previous == "glm":
            c.note(
                "brain",
                "You're back on Claude",
                f"From {st.get('glmSince', '?')} until now you ran on the backup brain ({model()}) "
                "through the deckhand. Read ~/work/handover.md and ~/deckhand/log/ for what happened.",
            )
        print(f"Moved Bosun back to Claude: {reason}")
    c.write_json(STATE_FILE, st)


def tick() -> int:
    """Run by a timer every two minutes."""
    c.require_root("Switching brains")
    m, act, rdy = mode(), active(), ready()
    st = state()
    limit = None
    back = False
    if m == "auto" and rdy and act == "claude":
        limit = limit_line(pane_text())
        if limit and systemctl("is-active", "--quiet", "jarvis-deckhand.service") != 0:
            systemctl("start", "jarvis-deckhand.service")
            if systemctl("is-active", "--quiet", "jarvis-deckhand.service") != 0:
                print("Claude is out of usage, but the deckhand won't start; staying put.")
                return 1
    if m == "auto" and rdy and act == "glm":
        due = time.time() - float(st.get("lastProbe") or 0) >= float(st.get("probeEvery") or PROBE_EVERY)
        if due and not deckhand_busy():
            st["lastProbe"] = time.time()
            c.write_json(STATE_FILE, st)
            back = systemctl("start", "jarvis-probe.service", timeout=330) == 0
    want = decide(m, act, rdy, bool(limit), back)
    if want != act:
        reason = {
            ("glm", "auto"): f"Claude's usage ran out ({limit})" if limit else "Claude's usage ran out",
            ("claude", "auto"): "Claude answered again" if back else "the backup brain isn't set up",
        }.get((want, m), f"brain set to {m}" if rdy else "the backup brain isn't set up")
        switch_to(want, reason)
    elif act == "glm" and systemctl("is-active", "--quiet", "jarvis.service") == 0:
        systemctl("stop", "jarvis.service")
    return 0


def probe() -> int:
    """Is Claude answering? Runs as Bosun (jarvis-probe.service). Exit 0 if yes.

    One tiny question with no tools, on Bosun's own model (some limits are per
    model). While the plan is out it's refused for free; the first one that
    gets through costs a sliver."""
    bosun_model = (c.read_json(c.ETC / "jarvis.json", {}) or {}).get("model") or "sonnet"
    cmd = [
        "claude",
        "-p",
        "Reply with just: OK",
        "--model",
        bosun_model,
        "--tools",
        "",
        "--strict-mcp-config",
        "--settings",
        str(c.ETC / "jarvis-probe-settings.json"),
        "--max-turns",
        "1",
        "--output-format",
        "json",
    ]
    try:
        proc = subprocess.run(
            cmd,
            cwd=c.JARVIS_HOME / "work",
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"Probe didn't finish: {e}")
        return 1
    data = parse_result(proc.stdout)
    said = str(data.get("result") or proc.stderr.strip()[-300:])
    ok = proc.returncode == 0 and not data.get("is_error") and not LIMIT_RE.search(said)
    print(("Claude answered: " if ok else "Claude isn't answering yet: ") + said[:300])
    return 0 if ok else 1


def parse_result(stdout: str) -> dict:
    for line in reversed(stdout.strip().splitlines()):
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    return {}


# --- setup --------------------------------------------------------------


def clean_key(raw: str) -> str:
    text = PASTE_MARKERS.sub("", raw)
    return "".join(ch for ch in text if ch.isprintable() and not ch.isspace())


SKIP_WORDS = ("flash", "air", "mini", "turbo", "abliterated", "uncensored", "derestricted", "free", "fast")


def pick_model(ids: list[str], want: str = "glm-5.3") -> tuple[str | None, list[str]]:
    """(the obvious choice or None, the GLM models to choose from)."""
    norm = re.sub(r"[^a-z0-9]", "", want.lower())
    glm = sorted({i for i in ids if "glm" in i.lower()}, key=lambda i: (len(i), i))
    exact = [i for i in glm if norm in re.sub(r"[^a-z0-9]", "", i.lower())]
    plain = [i for i in exact if not any(w in i.lower() for w in SKIP_WORDS)]
    if plain:
        return plain[0], exact
    return None, exact or glm


def nanogpt(key: str, path: str, body: dict | None = None):
    """(HTTP status or 0, parsed JSON or None, error text)."""
    headers = {"Authorization": f"Bearer {key}", "x-api-key": key, "User-Agent": UA}
    data = None
    if body is not None:
        headers.update({"content-type": "application/json", "anthropic-version": "2023-06-01"})
        data = json.dumps(body).encode()
    req = urllib.request.Request(NANOGPT + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode() or "null"), ""
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode(errors="replace")[:300]
        except OSError:
            detail = ""
        return e.code, None, detail
    except (urllib.error.URLError, OSError, ValueError) as e:
        return 0, None, str(getattr(e, "reason", e))


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def cmd_setup() -> int:
    c.require_root("Setting up the backup brain")
    print(
        "The backup brain: when Claude's usage runs out, Bosun keeps going on GLM\n"
        "through your NanoGPT account, and comes back to Claude by itself.\n\n"
        "Get your API key from nano-gpt.com (the menu > API), then paste it here.\n"
    )
    sys.stdout.write("\x1b[?2004l")  # bracketed paste off, so no markers ride along
    sys.stdout.flush()
    key = clean_key(getpass.getpass("NanoGPT API key (it stays hidden): "))
    if len(key) < 16:
        c.die("That's too short to be a key. Run `sudo station brain setup` again.")
    status, data, err = nanogpt(key, "/v1/models")
    if status in (401, 403):
        c.die("NanoGPT didn't accept that key. Copy it again and rerun `sudo station brain setup`.")
    ids = [m.get("id", "") for m in (data or {}).get("data", []) if isinstance(m, dict)] if status == 200 else []
    choice, options = pick_model(ids)
    if not choice:
        if options:
            print("Which model should be the backup brain?")
            for n, i in enumerate(options[:9], 1):
                print(f"  {n}. {i}")
            raw = ask("Number (Enter for 1): ") or "1"
            choice = options[int(raw) - 1] if raw.isdigit() and 0 < int(raw) <= min(9, len(options)) else None
        else:
            if status != 200:
                print(f"Couldn't get NanoGPT's model list ({status or err}).")
            choice = ask("Type the model id exactly as NanoGPT shows it: ") or None
    if not choice:
        c.die("No model chosen. Run `sudo station brain setup` again.")
    print(f"Model: {choice}. Checking it answers...")
    status, data, err = nanogpt(
        key,
        "/v1/messages",
        {"model": choice, "max_tokens": 64, "messages": [{"role": "user", "content": "Reply with just: OK"}]},
    )
    if status != 200:
        c.die(f"NanoGPT didn't answer with {choice} ({status or ''} {err}). Nothing was saved.")
    said = " ".join(b.get("text", "") for b in (data or {}).get("content", []) if isinstance(b, dict)).strip()
    print(f"It answered: {said[:80] or '(empty, but no error)'}")

    BRAIN.mkdir(parents=True, exist_ok=True)
    c.write_text(KEY_FILE, key, mode=0o640)
    del key
    os.chown(KEY_FILE, 0, grp.getgrnam("jarvis").gr_gid)
    c.write_text(MODEL_FILE, choice + "\n")
    if not MODE_FILE.exists():
        c.write_text(MODE_FILE, "auto\n")
    systemctl("restart", "jarvis-deckhand.service")
    print(
        "\nDone. Bosun moves to the backup brain by itself when Claude's usage runs out,\n"
        "and back when it returns. It tells you on Discord both times.\n"
        "`station brain` shows which brain is on."
    )
    return 0


# --- commands -----------------------------------------------------------


def cmd_status() -> int:
    st = state()
    names = {"claude": "Claude (your plan)", "glm": f"backup: {model() or 'GLM'} via NanoGPT"}
    print(f"Brain: {names[active()]}" + (f" since {st['since']}" if st.get("since") else ""))
    if st.get("reason"):
        print(f"Why: {st['reason']}")
    print(f"Mode: {mode()}" + ("" if mode() != "auto" else " (switches by itself)"))
    if not ready():
        print("The backup brain isn't set up yet: `sudo station brain setup`.")
    dh = c.JARVIS_HOME / "deckhand"
    try:
        waiting = len(list((dh / "queue").glob("*.md")))
    except OSError:
        waiting = 0
    if waiting:
        print(f"Deckhand jobs waiting: {waiting}")
    try:  # the deckhand's own file: only readable with sudo
        week = (c.read_json(dh / "state.json", {}) or {}).get("week")
    except OSError:
        week = None
    if week:
        cfg = c.read_json(c.ETC / "deckhand.json", {}) or {}
        print(
            f"Deckhand this week (from {week.get('start')}): {week.get('all', 0) / 1e6:.1f}M of "
            f"{cfg.get('weeklyTokens', 40_000_000) / 1e6:.0f}M NanoGPT tokens "
            f"(jobs {week.get('job', 0) / 1e6:.1f}M of {cfg.get('jobTokens', 20_000_000) / 1e6:.0f}M)"
        )
    return 0


def cmd_brain(args) -> int:
    action = args.action or "status"
    if action == "status":
        return cmd_status()
    if action == "setup":
        return cmd_setup()
    if action == "tick":
        return tick()
    if action == "probe":
        return probe()
    if action == "wants-claude":
        # ExecCondition for jarvis.service: 0 lets Claude-Bosun start.
        return 1 if active() == "glm" else 0
    c.require_root("Changing the brain mode")
    if not ready() and action != "claude":
        c.die("Set the backup brain up first: `sudo station brain setup`.")
    c.write_text(MODE_FILE, action + "\n")
    print(f"Mode set to {action}.")
    st = state()
    st["lastProbe"] = 0  # in auto, check Claude right away
    c.write_json(STATE_FILE, st)
    return tick()
