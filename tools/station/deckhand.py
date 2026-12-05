"""`station deckhand`: the second genie.

The deckhand runs Claude Code on the backup brain (GLM through NanoGPT), so
its work never touches Javi's Claude plan. It has three jobs:

- While Claude's usage is out, it *is* Bosun: it reads Javi's Discord DMs,
  answers them, and keeps the watches the bells ring.
- Any time, it takes work Bosun hands it: a task written to
  ~/deckhand/queue/<name>.md comes back as ~/deckhand/done/<name>.md.
- It keeps a log in ~/deckhand/log/ that Bosun reads when Claude is back.

Same user, same walls, same charter as Bosun. It reaches Discord only
through the bot's own API, only to the DMs of people on Bosun's allowlist.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

from . import brain
from . import common as c

HOME = c.JARVIS_HOME
DH = HOME / "deckhand"
QUEUE = DH / "queue"
DONE = DH / "done"
BELLS = DH / "bells"
LOG = DH / "log"
STATE = DH / "state.json"
BUSY = DH / "busy"
WORK = HOME / "work"
GLM_CONFIG = HOME / ".claude-glm"
DISCORD_DIR = HOME / ".claude" / "channels" / "discord"
SETTINGS = c.ETC / "deckhand-settings.json"
CONFIG = c.ETC / "deckhand.json"

DISCORD_API = "https://discord.com/api/v10"
UA = "DiscordBot (https://github.com/jaikuon/station, 1.0)"
POLL = 6  # seconds between looks at Discord
CHUNK = 1900  # Discord allows 2000 characters per message
MISSED_WINDOW = 2 * 3600  # on taking over, answer what Javi sent in the last two hours
RUN_TIMEOUT = 30 * 60
DISCORD_EPOCH_MS = 1420070400000

# Errors that mean NanoGPT didn't like Claude Code's reasoning settings;
# then the deckhand asks again without them, and remembers.
INCOMPATIBLE = re.compile(r"adaptive|thinking|output_config|effort|extra inputs|unrecognized|not permitted", re.IGNORECASE)

FALLBACK_PRIMER = """\
You are Bosun, keeper of the station, running on the backup brain: {model} through NanoGPT, \
because Javi's Claude usage has run out. Your charter, walls and notes are the same; only the \
brain is different. The station moves you back to Claude by itself when its usage returns.
In this mode:
- There are no Discord tools. Your final answer is posted to Javi's Discord DM exactly as you \
write it, so write it as a message to him: short, plain words, kaomoji welcome, no tables.
- If nothing needs saying to him, answer with exactly: QUIET
- You can't open images or attachments.
- Put anything your Claude self should know when it's back in ~/work/handover.md."""

JOB_PRIMER = """\
You are the deckhand, the station's second agent, running on {model} through NanoGPT. Bosun \
handed you the task below. Same charter and walls as Bosun. You can't message Javi and nobody \
will answer questions, so make reasonable choices and say what you assumed. Work in ~/work \
unless the task says otherwise. Your final answer is saved for Bosun as the result: put what \
Bosun needs first."""

GLM_BELL_NOTE = (
    " (You're on the backup brain: your final answer goes to Javi's DM, or answer QUIET if he "
    "needn't hear from you this watch.)"
)


def say(msg: str) -> None:
    print(msg, flush=True)


def config() -> dict:
    cfg = c.read_json(CONFIG, {}) or {}
    turns = {"dm": 40, "bell": 60, "job": 60}
    turns.update(cfg.get("maxTurns") or {})
    return {
        # NanoGPT's subscription allows about 60M input-token units a week
        # (reset Monday 00:00 UTC). The deckhand leaves the rest for Javi.
        "weeklyTokens": int(cfg.get("weeklyTokens", 40_000_000)),
        "jobTokens": int(cfg.get("jobTokens", 20_000_000)),
        "maxTurns": turns,
        "compactWindow": int(cfg.get("compactWindow", 100000)),
    }


# --- Discord, through the bot's own API -------------------------------------


def discord(token: str, method: str, path: str, body: dict | None = None):
    """(HTTP status or 0, parsed JSON or None). Waits once if rate limited."""
    for _ in range(2):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Authorization": f"Bot {token}", "User-Agent": UA}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(DISCORD_API + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read().decode()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    wait = float(json.loads(e.read().decode()).get("retry_after", 2))
                except (ValueError, OSError, AttributeError):
                    wait = 2.0
                time.sleep(min(wait, 15))
                continue
            return e.code, None
        except (urllib.error.URLError, OSError, ValueError):
            return 0, None
    return 429, None


def bot_token() -> str:
    try:
        for line in (DISCORD_DIR / ".env").read_text().splitlines():
            if line.startswith("DISCORD_BOT_TOKEN="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return ""


def allowed_senders() -> list[str]:
    """Who may talk to Bosun: the allowlist Javi set by pairing."""
    access = c.read_json(DISCORD_DIR / "access.json", {}) or {}
    return [str(u) for u in access.get("allowFrom") or [] if str(u).isdigit()]


def snowflake_time(sid: str) -> float:
    return ((int(sid) >> 22) + DISCORD_EPOCH_MS) / 1000


def message_text(m: dict) -> str:
    text = (m.get("content") or "").strip()
    for a in m.get("attachments") or []:
        text += f"\n[attached {a.get('filename', 'a file')}: you can't open attachments in this mode]"
    return text.strip()


def pick_new(messages: list[dict], sender: str, bot_id: str, after: str | None, now: float) -> tuple[list[dict], str | None]:
    """From a channel's recent messages: (Javi's messages still to answer, newest id seen).

    With `after`, everything from him after it. Without (just took over),
    what he sent since the bot last spoke, within the last two hours."""
    msgs = sorted(messages, key=lambda m: int(m["id"]))
    newest = msgs[-1]["id"] if msgs else after
    if after is not None:
        todo = [m for m in msgs if int(m["id"]) > int(after)]
    else:
        last_bot = max((int(m["id"]) for m in msgs if (m.get("author") or {}).get("id") == bot_id), default=0)
        todo = [m for m in msgs if int(m["id"]) > last_bot and now - snowflake_time(m["id"]) <= MISSED_WINDOW]
    todo = [m for m in todo if (m.get("author") or {}).get("id") == sender and message_text(m)]
    return todo, newest


def chunks(text: str, size: int = CHUNK) -> list[str]:
    """Split a reply into Discord-sized pieces, at line breaks where possible."""
    text = text.strip()
    out: list[str] = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        if cut < size // 2:
            cut = text.rfind(" ", 0, size)
        if cut < size // 2:
            cut = size
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        out.append(text)
    return out


class Discord:
    def __init__(self, token: str, st: dict):
        self.token = token
        self.st = st
        self.st.setdefault("dm", {})
        self.st.setdefault("after", {})
        self.bot_id = st.get("botId") or ""

    def ok(self) -> bool:
        if not self.token:
            return False
        if not self.bot_id:
            status, me = discord(self.token, "GET", "/users/@me")
            if status != 200 or not me:
                return False
            self.bot_id = self.st["botId"] = me["id"]
        return True

    def channel(self, user: str) -> str | None:
        cid = self.st["dm"].get(user)
        if cid:
            return cid
        status, ch = discord(self.token, "POST", "/users/@me/channels", {"recipient_id": user})
        if status == 200 and ch:
            self.st["dm"][user] = ch["id"]
            return ch["id"]
        return None

    def new_messages(self, user: str) -> tuple[str | None, list[dict]]:
        cid = self.channel(user)
        if not cid:
            return None, []
        after = self.st["after"].get(cid)
        path = f"/channels/{cid}/messages?limit=50" + (f"&after={after}" if after else "")
        status, msgs = discord(self.token, "GET", path)
        if status != 200 or not isinstance(msgs, list):
            return cid, []
        todo, newest = pick_new(msgs, user, self.bot_id, after, time.time())
        if newest:
            self.st["after"][cid] = newest
        return cid, todo

    def typing(self, cid: str) -> None:
        discord(self.token, "POST", f"/channels/{cid}/typing")

    def send(self, cid: str, text: str) -> bool:
        good = True
        for part in chunks(text):
            status, _ = discord(self.token, "POST", f"/channels/{cid}/messages", {"content": part, "allowed_mentions": {"parse": []}})
            good = good and status == 200
        return good

    def tell_everyone(self, text: str) -> None:
        for user in allowed_senders():
            cid = self.channel(user)
            if cid:
                self.send(cid, text)


# --- running the backup brain ----------------------------------------------


def claude_env(model: str, plain: bool, compact_window: int) -> dict:
    # Start from almost nothing, so no Claude login or stray setting rides along.
    keep = ("PATH", "LANG", "LC_ALL", "TZ", "TZDIR", "LOCALE_ARCHIVE", "SSL_CERT_FILE", "NIX_SSL_CERT_FILE")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(
        HOME=str(HOME),
        TERM="dumb",
        # Its own config folder: Javi's Claude login isn't in it, so it can
        # never be sent to NanoGPT.
        CLAUDE_CONFIG_DIR=str(GLM_CONFIG),
        ANTHROPIC_BASE_URL=brain.NANOGPT,
        ANTHROPIC_DEFAULT_OPUS_MODEL=model,
        ANTHROPIC_DEFAULT_SONNET_MODEL=model,
        ANTHROPIC_DEFAULT_HAIKU_MODEL=model,
        CLAUDE_CODE_SUBAGENT_MODEL=model,
        CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS="1",
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        DISABLE_AUTOUPDATER="1",
        ENABLE_CLAUDEAI_MCP_SERVERS="false",
        CLAUDE_CODE_DISABLE_ARTIFACT="1",
        # Claude Code thinks an unknown model has a huge context window and
        # would only compact near it; GLM's is far smaller.
        CLAUDE_CODE_AUTO_COMPACT_WINDOW=str(compact_window),
    )
    if plain:
        env["MAX_THINKING_TOKENS"] = "0"
    return env


def claude_cmd(prompt: str, model: str, primer: str, turns: int, resume: str | None = None, new_session: str | None = None) -> list[str]:
    cmd = [
        "claude",
        "-p",
        prompt,
        "--model",
        model,
        "--settings",
        str(SETTINGS),
        "--permission-mode",
        "bypassPermissions",
        "--strict-mcp-config",
        "--max-turns",
        str(turns),
        "--output-format",
        "json",
        "--append-system-prompt",
        primer,
    ]
    if resume:
        cmd += ["--resume", resume]
    elif new_session:
        cmd += ["--session-id", new_session]
    return cmd


def usage_tokens(data: dict) -> int:
    """Everything a run sent and got back, counted the way an allowance would
    count it at worst (cache reads in full)."""
    u = data.get("usage") or {}
    keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
    return sum(int(u.get(k) or 0) for k in keys)


def week_start(now=None) -> str:
    """The Monday (UTC) NanoGPT's week starts on."""
    today = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc).date()
    return (today - dt.timedelta(days=today.weekday())).isoformat()


def outcome(stdout: str, stderr: str, code: int) -> tuple[bool, str, str | None]:
    """(worked, text, session id) from a `claude -p --output-format json` run."""
    data = brain.parse_result(stdout)
    sid = data.get("session_id")
    if data.get("subtype") == "error_max_turns":
        return True, "(I ran out of steps before finishing this one. Ask me to keep going.)", sid
    text = str(data.get("result") or "").strip()
    if code == 0 and data and not data.get("is_error"):
        return True, text, sid
    detail = text or stderr.strip()[-400:] or f"exit {code}"
    return False, detail, sid


class Runner:
    def __init__(self, st: dict, save):
        self.st = st
        self.save = save

    def run(self, prompt: str, kind: str, primer: str, resume: str | None = None, new_session: str | None = None, typing=None):
        model = brain.model()
        cfg = config()
        plain = bool(self.st.get("plain"))
        spent = 0
        for attempt in range(2):
            cmd = claude_cmd(prompt, model, primer.format(model=model), cfg["maxTurns"][kind], resume, new_session)
            ok, text, sid, tokens = self._once(cmd, claude_env(model, plain, cfg["compactWindow"]), typing)
            spent += tokens
            if ok or attempt or plain or not INCOMPATIBLE.search(text):
                break
            plain = self.st["plain"] = True  # ask again without reasoning settings
            self.save()
            say("NanoGPT refused Claude Code's reasoning settings; trying again without them.")
        self._count(kind, spent)
        return ok, text, sid

    def _once(self, cmd, env, typing):
        WORK.mkdir(parents=True, exist_ok=True)
        c.write_text(BUSY, c.now_iso() + "\n")
        try:
            proc = subprocess.Popen(cmd, cwd=WORK, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            started = time.monotonic()
            while True:
                if typing:
                    typing()
                try:
                    out, err = proc.communicate(timeout=8)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() - started > RUN_TIMEOUT:
                        proc.kill()
                        out, err = proc.communicate()
                        return False, "took more than 30 minutes, so I stopped it", None, 0
            return (*outcome(out, err, proc.returncode), usage_tokens(brain.parse_result(out)))
        except OSError as e:
            return False, str(e), None, 0
        finally:
            BUSY.unlink(missing_ok=True)

    def _count(self, kind: str, tokens: int) -> None:
        week = self.st.get("week") or {}
        if week.get("start") != week_start():
            week = {"start": week_start(), "all": 0, "job": 0, "runs": 0}
        week["all"] = week.get("all", 0) + tokens
        week["runs"] = week.get("runs", 0) + 1
        if kind == "job":
            week["job"] = week.get("job", 0) + tokens
        self.st["week"] = week
        self.save()

    def used(self, kind: str = "all") -> int:
        week = self.st.get("week") or {}
        return int(week.get(kind, 0)) if week.get("start") == week_start() else 0


def log(kind: str, title: str, body: str) -> None:
    try:
        LOG.mkdir(parents=True, exist_ok=True)
        stamp = c.now()
        with (LOG / f"{stamp.date().isoformat()}.md").open("a") as fh:
            fh.write(f"\n## {stamp.strftime('%H:%M')} {kind}: {title}\n\n{body.strip()}\n")
    except OSError:
        pass


# --- the loop ---------------------------------------------------------------


class Deckhand:
    def __init__(self):
        self.st = c.read_json(STATE, {}) or {}
        self.runner = Runner(self.st, self.save)
        self.discord = Discord(bot_token(), self.st)
        self.last_error_post = 0.0

    def save(self) -> None:
        try:
            c.write_json(STATE, self.st, mode=0o600)
        except OSError as e:
            say(f"Couldn't save state: {e}")

    def fallback(self, prompt: str, typing=None, kind: str = "dm") -> tuple[bool, str]:
        """One turn of Bosun-on-GLM, keeping the conversation of the day.

        A fresh conversation each day keeps every request small (each one
        resends the whole conversation); notes carry over in ~/work."""
        today = c.now().date().isoformat()
        if self.st.get("sessionDay") != today:
            self.st["session"] = None
            self.st["sessionDay"] = today
        sid = self.st.get("session")
        ok, text, new_sid = self.runner.run(prompt, kind, FALLBACK_PRIMER, resume=sid, new_session=None if sid else str(uuid.uuid4()), typing=typing)
        if not ok and sid and "No conversation found" in text:
            self.st["session"] = None
            return self.fallback(prompt, typing, kind)
        if new_sid:
            self.st["session"] = new_sid
        self.save()
        return ok, text

    def take_over(self, reason: str) -> None:
        self.st["session"] = None
        self.st["after"] = {}  # look back for what Claude-Bosun didn't get to answer
        self.save()
        note = f" ({reason})" if reason else ""
        self.discord.tell_everyone(
            f"Claude's usage ran out{note}, so I'm on my backup brain ({brain.model()}) for now. "
            "Same me, a bit less sharp. I'll switch back by myself when Claude's back (・ω・)ゞ"
        )
        log("brain", "took over on the backup brain", reason or "")

    def hand_back(self) -> None:
        self.discord.tell_everyone("Claude's usage is back, so I'm switching to my main brain. Notes from the backup stretch are in my log (｀・ω・´)")
        log("brain", "handed back to Claude", "")
        self.st["session"] = None
        self.save()

    def answer_dms(self) -> bool:
        did = False
        for user in allowed_senders():
            cid, todo = self.discord.new_messages(user)
            self.save()
            if not cid or not todo:
                continue
            did = True
            text = "\n".join(message_text(m) for m in todo)
            ok, reply = self.fallback("[Discord DM from Javi]\n" + text, typing=lambda cid=cid: self.discord.typing(cid))
            log("dm", "Javi", f"> {text}\n\n{reply if ok else '(failed) ' + reply}")
            if ok and reply.strip() != "QUIET":
                self.discord.send(cid, reply)
            elif not ok and time.time() - self.last_error_post > 3600:
                self.last_error_post = time.time()
                self.discord.send(cid, f"My backup brain hit a snag: {reply[:300]}\nI'll keep trying (；・∀・)")
        return did

    def ring_bells(self) -> bool:
        for bell in sorted(BELLS.glob("*")):
            try:
                text = bell.read_text().strip()
            finally:
                bell.unlink(missing_ok=True)
            if not text:
                continue
            if self.runner.used() >= config()["weeklyTokens"]:
                log("bell", bell.name, "skipped: the backup brain's share of this week's NanoGPT allowance is spent")
                continue
            ok, reply = self.fallback(text + GLM_BELL_NOTE, kind="bell")
            log("bell", bell.name, reply if ok else "(failed) " + reply)
            if ok and reply.strip() != "QUIET":
                self.discord.tell_everyone(reply)
            return True
        return False

    def do_job(self) -> bool:
        jobs = sorted(QUEUE.glob("*.md"))
        if not jobs:
            return False
        cfg = config()
        if self.runner.used("job") >= cfg["jobTokens"] or self.runner.used() >= cfg["weeklyTokens"]:
            return False  # the week's share for Bosun's jobs is spent; they wait for Monday
        job = jobs[0]
        try:
            task = job.read_text()
        except OSError:
            return False
        DONE.mkdir(parents=True, exist_ok=True)
        job.replace(DONE / f"{job.stem}.task.md")
        say(f"Job {job.stem}: started")
        ok, text, _ = self.runner.run(task, "job", JOB_PRIMER)
        out = DONE / (f"{job.stem}.md" if ok else f"{job.stem}.failed.md")
        c.write_text(out, text.strip() + "\n", mode=0o640)
        log("job", job.stem, ("done" if ok else "failed: " + text[:300]))
        say(f"Job {job.stem}: {'done' if ok else 'failed'}")
        return True

    def tick(self) -> None:
        if not brain.ready():
            return
        act = brain.active()
        last = self.st.get("lastActive")
        if act != last:
            if act == "glm":
                self.take_over(brain.state().get("reason", ""))
            elif last == "glm":
                self.hand_back()
            self.st["lastActive"] = act
            self.save()
        if act == "glm" and self.discord.ok():
            if self.answer_dms() or self.ring_bells():
                return
        elif act != "glm":
            for stale in BELLS.glob("*"):
                stale.unlink(missing_ok=True)
        self.do_job()


def enqueue_bell(name: str, text: str) -> None:
    c.write_text(BELLS / name, text + "\n", mode=0o640)


def cmd_deckhand(args) -> int:
    for d in (QUEUE, DONE, BELLS, LOG):
        d.mkdir(parents=True, exist_ok=True)
    if not brain.ready():
        say("The backup brain isn't set up yet (`sudo station brain setup`); waiting.")
    hand = Deckhand()
    say("Deckhand on deck.")
    while True:
        try:
            if not hand.discord.token:
                hand.discord.token = bot_token()
            hand.tick()
        except Exception as e:  # keep going; the journal has the details
            say(f"Deckhand stumbled: {type(e).__name__}: {e}")
            time.sleep(30)
        time.sleep(POLL)
    return 0  # pragma: no cover


if __name__ == "__main__":  # pragma: no cover
    sys.exit(cmd_deckhand(None))
