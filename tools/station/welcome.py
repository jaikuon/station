"""`station welcome`: the first-boot wizard.

Runs as Javi in a terminal, opens by itself at the first login, and can be run
again anytime: finished steps are skipped. Each step says what it's for.
"""

from __future__ import annotations

import getpass
import json
import os
import re
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import common as c

STATE = Path.home() / ".local" / "state" / "station" / "welcome.json"
SOCKET = "/run/jarvis/tmux.sock"
SW = "/run/current-system/sw/bin"
DISCORD_ENV = "/var/lib/jarvis/.claude/channels/discord/.env"
STEPS = ["location", "tailscale", "github", "claude", "discord", "selftest", "rulebook"]


def say(text: str = "") -> None:
    print(textwrap.dedent(text).strip("\n"))


def ask(prompt: str, default: str = "") -> str:
    try:
        value = input(f"{prompt} " + (f"[{default}] " if default else "")).strip()
    except EOFError:
        value = ""
    return value or default


def yes(prompt: str) -> bool:
    return ask(prompt + " (y/n)").lower().startswith("y")


def pause(prompt: str = "Press Enter when that's done.") -> None:
    ask(prompt)


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, **kw)


def load() -> dict:
    return c.read_json(STATE, {}) or {}


def mark(state: dict, step: str) -> None:
    state.setdefault("done", [])
    if step not in state["done"]:
        state["done"].append(step)
    c.write_json(STATE, state)


def header(n: int, title: str) -> None:
    print()
    print(f"── {n} of {len(STEPS)} · {title} " + "─" * max(4, 50 - len(title)))


# --- steps --------------------------------------------------------------------


def step_location(state: dict) -> bool:
    say(
        """
        The desktop changes with the time of day: day, evening and night watch.
        To follow real sunrise and sunset it needs a rough location. It stays on
        this laptop and is never put in the GitHub repo.
        """
    )
    city = ask("Which town or city are you near? (Enter to skip and use fixed times)")
    if not city:
        return True
    url = "https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode(
        {"name": city, "count": 5, "language": "en", "format": "json"}
    )
    proc = sh(["curl", "-fsSL", "--max-time", "20", url], capture_output=True)
    results = []
    if proc.returncode == 0:
        try:
            results = json.loads(proc.stdout).get("results", []) or []
        except json.JSONDecodeError:
            results = []
    if not results:
        say("I couldn't look that up. You can run `station welcome` later to try again.")
        return False
    for i, r in enumerate(results, 1):
        print(f"  {i}. {r.get('name')}, {r.get('admin1', '')}, {r.get('country', '')}")
    pick = ask("Which one? (number)", "1")
    try:
        r = results[int(pick) - 1]
    except (ValueError, IndexError):
        return False
    loc = {"name": r.get("name"), "lat": round(float(r["latitude"]), 2), "lon": round(float(r["longitude"]), 2)}
    c.write_json(Path.home() / ".config" / "station" / "location.json", loc, mode=0o600)
    sh(["systemctl", "--user", "start", "station-watch.service"])
    say(f"Saved. Watches will follow the sun over {loc['name']}.")
    return True


def step_tailscale(state: dict) -> bool:
    say(
        """
        Tailscale lets your phone reach the station from anywhere, privately.
        A link will appear: open it on your phone and approve the laptop.
        """
    )
    proc = sh(["sudo", f"{SW}/tailscale", "up", "--ssh", "--hostname=station"])
    if proc.returncode != 0:
        say("That didn't finish. Run `station welcome` again to retry.")
        return False
    ip = sh(["tailscale", "ip", "-4"], capture_output=True).stdout.strip()
    say(
        f"""
        Done. The station's Tailscale address is {ip or '(not shown yet)'}.
        Remote logins (Tailscale SSH) ask you to sign in again in the browser,
        so a stolen device alone can't get in.
        """
    )
    return True


def courier_key() -> str:
    proc = sh(["sudo", f"{SW}/cat", "/var/lib/courier/.ssh/id_ed25519.pub"], capture_output=True)
    return proc.stdout.strip() if proc.returncode == 0 else ""


def step_github(state: dict) -> bool:
    cfg = c.repo_config()
    web = c.repo_urls(cfg)["web"]
    key = courier_key()
    if not key:
        say("The courier's key isn't ready yet. Wait a minute and run `station welcome` again.")
        return False
    say(
        f"""
        The station keeps its whole setup in your GitHub repo, {web}.
        Its courier needs permission to deliver proposals there. You'll paste
        one key into the repo's settings. It only works for this one repo.

          1. Open: {web}/settings/keys/new
          2. Title: station courier
          3. Key: paste this line

        {key}

          4. Tick "Allow write access", then press "Add key".
        """
    )
    pause()
    say("Sending the first watch: this laptop's disk details and pinned versions...")
    proc = sh(["sudo", f"{SW}/station", "propose", "--repo", str(c.REPO_DIR), "--first-watch"])
    if proc.returncode != 0:
        say(
            "The courier couldn't deliver it; the reason is just above. If the checklist's\n"
            "first-watch fix applies, run that; otherwise ask Claude. Then run `station welcome` again."
        )
        return False
    say(
        f"""
        Delivered. Last GitHub step: protect main, so nothing reaches the station
        without your merge and a passing check.

          1. Open: {web}/settings/rules/new?target=branch
          2. Name: protect main. Enforcement: Active.
          3. Target branches: Add target > Include default branch.
          4. Tick: Restrict deletions, Block force pushes,
             Require a pull request before merging (required approvals: 0),
             Require status checks to pass > Add checks > type "checks".
          5. Leave the bypass list empty. Press Create.

        (Or import docs/ruleset.json from the repo on the Rulesets page.)
        """
    )
    pause()
    return True


def step_claude(state: dict) -> bool:
    say(
        """
        Now Jarvis needs its own Claude login (your Claude account, but its own
        session in its own cabin). Claude Code will open below:

          - pick any text style
          - choose your Claude account (subscription) and sign in; it shows a
            link, open it, then paste the code back
          - say yes to trusting the folder, and accept the "bypass permissions"
            warning: Jarvis's limits come from the operating system walls instead
          - when you see the prompt box, type /exit
        """
    )
    pause("Press Enter to start Claude Code as Jarvis.")
    sh(
        [
            "sudo", "-u", "jarvis", "-H", f"{SW}/bash", "-c",
            f"cd /var/lib/jarvis/work && {SW}/claude --settings /etc/station/jarvis-settings.json --permission-mode bypassPermissions",
        ]
    )
    say("Installing the Discord connection for Jarvis...")
    install = ["sudo", "-u", "jarvis", "-H", f"{SW}/claude", "plugin", "install", "discord@claude-plugins-official"]
    if sh(install).returncode != 0:
        sh(["sudo", "-u", "jarvis", "-H", f"{SW}/claude", "plugin", "marketplace", "add", "anthropics/claude-plugins-official"])
        if sh(install).returncode != 0:
            say("The Discord plugin didn't install. Run `station welcome` again in a minute.")
            return False
    return yes("Did the Claude sign-in work?")


DISCORD_API = "https://discord.com/api/v10"
# Application flags: GATEWAY_MESSAGE_CONTENT, and the _LIMITED one that small
# (unverified) bots get when the switch is on in the Developer Portal.
MESSAGE_CONTENT_FLAGS = (1 << 18) | (1 << 19)


def discord_get(token: str, path: str):
    """One Discord API call: (HTTP status or 0, parsed JSON or None, error text)."""
    req = urllib.request.Request(
        DISCORD_API + path,
        headers={
            "Authorization": f"Bot {token}",
            # Discord asks bots to say who they are; its firewall may refuse
            # Python's default user agent.
            "User-Agent": "DiscordBot (https://github.com/jaikuon/station, 1.0)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode() or "null"), ""
    except urllib.error.HTTPError as e:
        return e.code, None, ""
    except (urllib.error.URLError, OSError, ValueError) as e:
        return 0, None, str(getattr(e, "reason", e))


def discord_problems(token: str, get=discord_get) -> tuple[list[str], list[str]]:
    """Ask Discord about a bot token: (what's fine, what's wrong), in plain words."""
    fine: list[str] = []
    wrong: list[str] = []
    status, me, err = get(token, "/users/@me")
    if status == 0:
        wrong.append(f"Couldn't reach Discord ({err}). Check the internet connection and try again.")
        return fine, wrong
    if status == 401:
        wrong.append(
            "Discord says this bot token is wrong or out of date. In the Developer Portal: "
            "Bot > Reset Token, copy the new one, then run `station welcome --redo discord`."
        )
        return fine, wrong
    if status != 200 or not isinstance(me, dict):
        wrong.append(f"Discord answered {status} when asked who the bot is. Try again in a minute.")
        return fine, wrong
    fine.append(f"The token works: the bot is \"{me.get('username', '?')}\".")

    status, app, err = get(token, "/applications/@me")
    if status == 200 and isinstance(app, dict):
        if int(app.get("flags") or 0) & MESSAGE_CONTENT_FLAGS:
            fine.append("Message Content Intent is on.")
        else:
            wrong.append(
                "Message Content Intent is off. Developer Portal > Bot > turn on "
                "Message Content Intent > Save Changes (the bar at the bottom)."
            )
    else:
        wrong.append(f"Couldn't read the bot's settings (Discord answered {status or err}).")

    status, guilds, err = get(token, "/users/@me/guilds")
    if status == 200 and isinstance(guilds, list):
        if guilds:
            names = ", ".join(str(g.get("name", "?")) for g in guilds[:3])
            fine.append(f"It's in your server: {names}.")
        else:
            wrong.append(
                "The bot isn't in any server yet, so you can't DM it. Open the OAuth2 "
                "URL Generator link and add it to your server."
            )
    return fine, wrong


# A terminal in "bracketed paste" mode wraps whatever you paste in these
# markers. Some programs (Claude Code's screen, for one) turn that mode on and
# leave it on, so the next hidden prompt saves the markers into the token, and
# Discord answers 400 to anything that sends it.
PASTE_MARKERS = re.compile(r"\x1b\[20[01]~")
TOKEN_SHAPE = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
NOT_A_TOKEN = (
    "That doesn't look like a bot token. It should be one long line of letters and\n"
    "numbers in three parts, with dots between them."
)


def clean_token(raw: str) -> str:
    """A pasted token without what can come along with it: paste markers,
    other invisible characters, spaces and line breaks."""
    text = PASTE_MARKERS.sub("", raw)
    return "".join(ch for ch in text if ch.isprintable() and not ch.isspace())


def looks_like_token(token: str) -> bool:
    return len(token) >= 50 and TOKEN_SHAPE.fullmatch(token) is not None


def saved_discord_token(path: str | None = None) -> str:
    """The saved token exactly as it is in the file, junk included."""
    try:
        for line in Path(path or DISCORD_ENV).read_text().splitlines():
            if line.startswith("DISCORD_BOT_TOKEN="):
                return line.split("=", 1)[1]
    except OSError:
        pass
    return ""


def resave_discord_token(token: str, path: str | None = None) -> None:
    """Put a cleaned token back in place of the saved one, keeping the file's
    other lines. Written in place, so it keeps its owner (jarvis) and mode."""
    p = Path(path or DISCORD_ENV)
    lines = [
        f"DISCORD_BOT_TOKEN={token}" if line.startswith("DISCORD_BOT_TOKEN=") else line
        for line in p.read_text().splitlines()
    ]
    with open(p, "w") as f:
        f.write("\n".join(lines) + "\n")


def cmd_discord_check(args) -> int:
    """`sudo station discord-check`: is the keeper's bot set up right on Discord's side?"""
    if not os.access(DISCORD_ENV, os.R_OK):
        if not c.is_root():
            c.die("Run it with sudo:  sudo station discord-check")
        say("No bot token is saved yet. `station welcome` asks for it in the Discord step.")
        return 1
    raw = saved_discord_token()
    token = clean_token(raw)
    if not token:
        say("The saved bot token is empty. Run `station welcome --redo discord`.")
        return 1
    if token != raw:
        try:
            resave_discord_token(token)
        except OSError as err:
            c.die(f"The saved token has invisible characters in it, and they couldn't be removed ({err}).")
        print("  ✓ Took out invisible characters that came along when the token was pasted.")
    if not looks_like_token(token):
        print("  ✗ " + NOT_A_TOKEN.replace("\n", " ") + " Run `station welcome --redo discord`.")
        return 1
    fine, wrong = discord_problems(token)
    for line in fine:
        print(f"  ✓ {line}")
    for line in wrong:
        print(f"  ✗ {line}")
    return 1 if wrong else 0


def step_discord(state: dict) -> bool:
    have_token = sh(["sudo", f"{SW}/test", "-s", DISCORD_ENV]).returncode == 0
    if not (have_token and yes("A bot token is already saved. Keep using it?")):
        say(
            """
            Jarvis talks to you through a Discord bot that only you can message.

              1. Open https://discord.com/developers/applications > New Application,
                 name it "station" (a placeholder: the keeper picks its own name).
              2. Bot (left menu): turn on "Message Content Intent", Save Changes,
                 then Reset Token and copy the token.
              3. OAuth2 > URL Generator: tick "bot", then View Channels, Send Messages,
                 Send Messages in Threads, Create Public Threads, Read Message History,
                 Attach Files, Add Reactions. Open the link at the bottom and add the
                 bot to your server (make a private one first if you need to).
            """
        )
        # Turn bracketed paste off first, in case a program left it on.
        sys.stdout.write("\x1b[?2004l")
        sys.stdout.flush()
        token = clean_token(getpass.getpass("Paste the bot token (it stays hidden): "))
        if not looks_like_token(token):
            say(NOT_A_TOKEN + "\nRun `station welcome` again to retry.")
            return False
        proc = sh(
            ["sudo", f"{SW}/install", "-o", "jarvis", "-g", "jarvis", "-m", "600", "/dev/stdin", DISCORD_ENV],
            input=f"DISCORD_BOT_TOKEN={token}\n",
        )
        del token
        if proc.returncode != 0:
            return False
    say("Checking the bot with Discord...")
    while sh(["sudo", f"{SW}/station", "discord-check"]).returncode != 0:
        if not yes("Fixed that? Check again?"):
            return False
    sh(["sudo", f"{SW}/systemctl", "restart", "jarvis.service"])
    say("Jarvis is starting (about 20 seconds)...")
    time.sleep(20)
    say("Now DM your bot on Discord (say hi). It answers with a pairing code.")
    code = ask("Type the pairing code here:").lower()
    if not re.fullmatch(r"[0-9a-f]{6}", code):
        say("That code doesn't look right: it's 6 letters and numbers, like 2fb615. Run `station welcome` again to retry.")
        return False
    # Pairing is done here, not by asking Jarvis: who may talk to it is a wall
    # it can't move (and a Discord message must never talk it into moving it).
    if sh(["sudo", f"{SW}/station-discord-pair", code]).returncode != 0:
        return False
    return yes("The bot said \"Paired!\"? Now DM it something. Did Jarvis answer?")


def step_selftest(state: dict) -> bool:
    say("Checking that Jarvis can work inside its walls...")
    marker = "/var/lib/jarvis/work/.selftest"
    sh(["sudo", "-u", "jarvis", f"{SW}/rm", "-f", marker])
    prompt = (
        "[welcome] Self-test: use your Bash tool to run `echo sandbox-ok > /var/lib/jarvis/work/.selftest`, "
        "then tell Javi on Discord that the self-test ran."
    )
    sh(["sudo", "-u", "jarvis", f"{SW}/tmux", "-S", SOCKET, "send-keys", "-t", "jarvis", "-l", prompt])
    sh(["sudo", "-u", "jarvis", f"{SW}/tmux", "-S", SOCKET, "send-keys", "-t", "jarvis", "Enter"])
    for _ in range(45):
        if sh(["sudo", "-u", "jarvis", f"{SW}/test", "-s", marker]).returncode == 0:
            say("Self-test passed: Jarvis can run commands in its sandbox.")
            return True
        time.sleep(2)
    say(
        """
        The self-test didn't come back. Jarvis may still be busy, or its sandbox
        can't start on this system. Look with:  sudo -u jarvis tmux -S /run/jarvis/tmux.sock attach
        (leave with Ctrl+B then D). Run `station welcome` again to retest.
        """
    )
    return False


def step_rulebook(state: dict) -> bool:
    say(
        """
        Last step: the rulebook. It's short and says what Jarvis may and may not
        do. The full text is /etc/station/RULES.md (and RULES.md in the repo).
        In one breath: Jarvis paints freely, proposes desk changes for you to
        merge, never touches the keel, Windows, your files, your passwords or
        anything outside this laptop, and stops itself at its daily budget.
        """
    )
    if yes("Show the whole rulebook now?"):
        sh(["less", "/etc/station/RULES.md"])
    name = ask("Type your name to sign it:")
    if not name:
        return False
    signature = {"name": name[:60], "at": c.now_iso()}
    c.note("rulebook-signed", f"{signature['name']} signed the rulebook", "", signature)
    say("Signed. Welcome aboard, Captain (｀・ω・´)ゞ")
    return True


RUNNERS = {
    "location": ("Where the sun is", step_location),
    "tailscale": ("Reaching the station from your phone", step_tailscale),
    "github": ("GitHub and the courier", step_github),
    "claude": ("Jarvis's Claude login", step_claude),
    "discord": ("Jarvis on Discord", step_discord),
    "selftest": ("Jarvis's self-test", step_selftest),
    "rulebook": ("Signing the rulebook", step_rulebook),
}


def cmd_welcome(args) -> int:
    state = load()
    done = set(state.get("done", []))
    if args.autostart:
        if done >= set(STEPS):
            return 0
        os.execvp("foot", ["foot", "--title", "Welcome aboard", "station", "welcome"])
    if c.is_root():
        c.die("Run this as yourself, not with sudo. It asks for your password when needed.")
    say(
        """
        Welcome aboard. This sets up the station in about 15 minutes; keep your
        phone nearby. You can stop anytime and run `station welcome` again:
        finished steps are skipped.
        """
    )
    sh(["sudo", "-v"])
    for n, step in enumerate(STEPS, 1):
        if step in done and not args.redo == step:
            continue
        title, runner = RUNNERS[step]
        header(n, title)
        try:
            ok = runner(state)
        except KeyboardInterrupt:
            print("\nStopped. Run `station welcome` to continue later.")
            return 1
        if ok:
            mark(state, step)
        else:
            say("Skipping for now; `station welcome` picks up here next time.")
    left = [s for s in STEPS if s not in set(load().get("done", []))]
    if left:
        say(f"\nStill to do: {', '.join(left)}. Run `station welcome` when ready.")
        return 1
    say(
        """

        All set. A few things worth knowing:
          Super+Shift+/   all the keyboard shortcuts
          Super+X         station menu: Restart into Windows, freeze for exams, status
          sudo station approve   approve a protected (keel) change when one is waiting
        """
    )
    try:
        input("Press Enter to close.")
    except EOFError:
        pass
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(cmd_welcome(None))
