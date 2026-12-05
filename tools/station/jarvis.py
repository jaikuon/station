"""`station bell` and `station usage`: the ship's bells and the quartermaster.

Three times a day a bell asks Bosun to keep its watch. Before ringing, the
quartermaster checks how much of Javi's Claude plan Bosun has used today;
past the budget, Bosun's own scheduled work stops until tomorrow. Javi's
messages are always answered.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import common as c

SOCKET = "/run/jarvis/tmux.sock"
PROJECTS = c.JARVIS_HOME / ".claude" / "projects"
QUARTERMASTER = c.JARVIS_HOME / "work" / ".quartermaster.json"

BELLS = {
    "morning": (
        "[bell · morning watch] Morning. Run the morning checklist in CLAUDE.md: read new notes in "
        "/var/lib/station/notes, check the logbook, then send Javi a short handover on Discord."
    ),
    "evening": "[bell · evening watch] Run the evening checklist in CLAUDE.md.",
    "night": (
        "[bell · night watch] Run the night checklist in CLAUDE.md. Javi is probably asleep: "
        "only message him if something is urgent."
    ),
}


def usage_on(day: dt.date, projects: Path = PROJECTS) -> dict:
    """Tokens Bosun used on `day` (local time), counted from Claude Code's own logs."""
    totals = {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0, "messages": 0}
    seen: set[tuple[str, str]] = set()
    if not projects.is_dir():
        return totals
    start = dt.datetime.combine(day, dt.time.min).astimezone()
    for path in projects.rglob("*.jsonl"):
        try:
            if dt.datetime.fromtimestamp(path.stat().st_mtime).astimezone() < start:
                continue
            fh = path.open(errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"usage"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                msg = rec.get("message") or {}
                usage = msg.get("usage") if isinstance(msg, dict) else None
                stamp = rec.get("timestamp")
                if not usage or not stamp:
                    continue
                try:
                    when = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()
                except ValueError:
                    continue
                if when.date() != day:
                    continue
                key = (str(msg.get("id", "")), str(rec.get("requestId", "")))
                if key != ("", "") and key in seen:
                    continue
                seen.add(key)
                totals["input"] += int(usage.get("input_tokens", 0) or 0)
                totals["output"] += int(usage.get("output_tokens", 0) or 0)
                totals["cache_write"] += int(usage.get("cache_creation_input_tokens", 0) or 0)
                totals["cache_read"] += int(usage.get("cache_read_input_tokens", 0) or 0)
                totals["messages"] += 1
    totals["counted"] = totals["input"] + totals["output"] + totals["cache_write"]
    return totals


def budget() -> int:
    cfg = c.read_json(c.ETC / "jarvis.json", {}) or {}
    return int(cfg.get("dailyBudgetTokens", 600000))


def send(text: str) -> bool:
    if c.run(["tmux", "-S", SOCKET, "has-session", "-t", "jarvis"], check=False).returncode != 0:
        return False
    c.run(["tmux", "-S", SOCKET, "send-keys", "-t", "jarvis", "-l", text])
    c.run(["tmux", "-S", SOCKET, "send-keys", "-t", "jarvis", "Enter"])
    return True


def cmd_usage(args) -> int:
    day = dt.date.fromisoformat(args.date) if args.date else c.now().date()
    totals = usage_on(day)
    totals["budget"] = budget()
    totals["left"] = max(0, totals["budget"] - totals["counted"])
    if args.json:
        print(json.dumps(totals, indent=2))
    else:
        print(
            f"{day}: {totals['counted']:,} of {totals['budget']:,} tokens "
            f"({totals['messages']} replies; cache reads {totals['cache_read']:,} not counted)"
        )
    return 0


def cmd_bell(args) -> int:
    name = args.name
    if name not in BELLS:
        c.die(f"Unknown bell {name!r}; choose from {', '.join(BELLS)}.")
    from . import brain, deckhand

    if brain.active() == "glm":
        # Claude's usage is out: the deckhand keeps this watch on the backup
        # brain, which costs nothing from Javi's plan, so no budget check.
        text = BELLS[name]
        fz = c.frozen()
        if fz:
            text += f" The station is frozen ({fz.get('reason') or 'no reason given'}): watch, but don't propose anything."
        deckhand.enqueue_bell(name, text)
        print(f"Handed the {name} bell to the deckhand (backup brain).")
        return 0
    today = c.now().date()
    used = usage_on(today)["counted"]
    limit = budget()
    qm = c.read_json(QUARTERMASTER, {}) or {}
    if used >= limit:
        if qm.get("warned") != today.isoformat():
            send(
                f"[quartermaster] Today's budget for your own work is used up ({used:,} of {limit:,} tokens). "
                f"Skip the {name} checklist; still answer Javi if he writes."
            )
            qm["warned"] = today.isoformat()
            c.write_json(QUARTERMASTER, qm, mode=0o640)
        print(f"Over budget ({used} of {limit}); bell not rung.")
        return 0
    text = BELLS[name] + f" (Used today: {used:,} of {limit:,} tokens.)"
    fz = c.frozen()
    if fz:
        text += f" The station is frozen ({fz.get('reason') or 'no reason given'}): watch, but don't propose anything."
    if not send(text):
        print("Bosun isn't running; bell not rung.")
        return 0
    print(f"Rang the {name} bell.")
    return 0
