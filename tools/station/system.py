"""Logbook (missed shutdowns), firmware boot order, Restart into Windows,
the freeze switch, and `station status`."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from . import common as c

LOGBOOK = c.STATE / "logbook.json"


# --- logbook -------------------------------------------------------------------


def cmd_logbook(args) -> int:
    c.require_root("logbook")
    book = c.read_json(LOGBOOK, {}) or {}
    if args.event == "shutdown":
        book["clean"] = True
        book["stopped_at"] = c.now_iso()
        c.write_json(LOGBOOK, book)
        return 0

    boot_id = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if book.get("boot_id") == boot_id:
        return 0  # restarted service, same boot
    if book.get("boot_id") and not book.get("clean"):
        tail = c.run(["journalctl", "-b", "-1", "-n", "15", "--no-pager", "-o", "short-iso"], check=False).stdout
        lines = [ln for ln in tail.splitlines() if ln.strip() and not ln.startswith("--")]
        last_seen = lines[-1].split()[0] if lines else "unknown"
        c.note(
            "missed-shutdown",
            "The station went dark without a clean shutdown",
            f"Started {book.get('booted_at', '?')}, last sign of life {last_seen}. "
            "Battery, a freeze, or the power button held down are the usual causes.",
            {"booted_at": book.get("booted_at"), "last_seen": last_seen, "tail": lines[-15:]},
            urgent=False,
        )
    count = int(book.get("boots", 0)) + 1
    c.write_json(LOGBOOK, {"boot_id": boot_id, "booted_at": c.now_iso(), "clean": False, "boots": count})
    return 0


# --- firmware boot entries ------------------------------------------------------


_entry_re = re.compile(r"^Boot([0-9A-Fa-f]{4})(\*?)\s+(.*)$")


def efi_entries() -> tuple[list[str], dict[str, str]]:
    out = c.run(["efibootmgr"], check=True).stdout
    order: list[str] = []
    labels: dict[str, str] = {}
    for line in out.splitlines():
        if line.startswith("BootOrder:"):
            order = [x.strip().upper() for x in line.split(":", 1)[1].split(",") if x.strip()]
            continue
        m = _entry_re.match(line)
        if m:
            label = re.split(r"\t|\s{2,}", m.group(3), maxsplit=1)[0].strip()
            labels[m.group(1).upper()] = label
    return order, labels


def find_entry(labels: dict[str, str], name: str) -> str | None:
    for num, label in labels.items():
        if label == name:
            return num
    return None


def cmd_windows(args) -> int:
    if not c.is_root():
        if args.now:
            # The captain's polkit rule allows starting this one service.
            return c.run(["systemctl", "start", "station-windows.service"], check=False, capture=False).returncode
        c.die("Use: station windows --now")
    _, labels = efi_entries()
    win = find_entry(labels, "Windows Boot Manager")
    if not win:
        c.die("Couldn't find Windows Boot Manager. Restart and press F12 at the Dell logo instead.")
    c.run(["efibootmgr", "--quiet", "--bootnext", win])
    c.note("to-windows", "Javi restarted into Windows", "", {"at": c.now_iso()})
    history = c.STATE / "windows-visits.json"
    visits = c.read_json(history, []) or []
    visits = (visits + [c.now_iso()])[-50:]
    c.write_json(history, visits)
    if args.now:
        c.run(["systemctl", "reboot"], check=False)
    else:
        print("Windows will start on the next restart.")
    return 0


def cmd_bootorder(args) -> int:
    c.require_root("bootorder")
    order, labels = efi_entries()
    linux = find_entry(labels, "Linux Boot Manager")
    if not linux or not order:
        print("No Linux Boot Manager entry; leaving the order alone.")
        return 0
    if order[0] == linux:
        return 0
    new = [linux] + [x for x in order if x != linux]
    c.run(["efibootmgr", "--quiet", "--bootorder", ",".join(new)])
    c.note("bootorder", "Put the station back first in the startup order", f"Was {','.join(order)}")
    return 0


# --- freeze -------------------------------------------------------------------------


def _can_flip() -> bool:
    return c.is_root() or c.in_group("station")


def cmd_freeze(args) -> int:
    if not _can_flip():
        c.die("Only Javi or Jarvis can freeze the station.")
    until = None
    if args.until:
        try:
            day = dt.date.fromisoformat(args.until)
        except ValueError:
            c.die("Use a date like 2026-12-18.")
        until = dt.datetime.combine(day, dt.time(23, 59), c.now().tzinfo)
    elif args.days:
        until = c.now() + dt.timedelta(days=args.days)
    flag = {
        "since": c.now_iso(),
        "until": until.isoformat(timespec="minutes") if until else None,
        "reason": (args.reason or "")[:120],
        "by": c.username(),
    }
    c.write_json(c.FLAGS / "freeze.json", flag, mode=0o664)
    print("Frozen" + (f" until {until:%a %d %b %H:%M}" if until else " until thawed") + ". Nothing new will be applied.")
    return 0


def cmd_thaw(args) -> int:
    if not _can_flip():
        c.die("Only Javi or Jarvis can thaw the station.")
    try:
        (c.FLAGS / "freeze.json").unlink()
        print("Thawed. Merged changes will apply again.")
    except FileNotFoundError:
        print("Not frozen.")
    return 0


# --- status ------------------------------------------------------------------------


def gather() -> dict:
    state = c.read_json(c.APPLY_DIR / "state.json", {}) or {}
    held = c.read_json(c.APPLY_DIR / "held.json")
    fz = c.frozen()
    jarvis = c.run(["systemctl", "is-active", "jarvis.service"], check=False).stdout.strip() or "unknown"
    rollback = state.get("last_rollback")
    recent_rollback = False
    if rollback:
        try:
            recent_rollback = c.now() - dt.datetime.fromisoformat(rollback["at"]) < dt.timedelta(days=2)
        except (KeyError, ValueError):
            pass
    return {
        "applied": state.get("applied"),
        "applied_at": state.get("applied_at"),
        "last_check": state.get("last_check"),
        "waiting": state.get("waiting"),
        "held": held,
        "frozen": fz,
        "jarvis": jarvis,
        "rollback": rollback if recent_rollback else None,
    }


def cmd_status(args) -> int:
    s = gather()
    if args.waybar:
        anchor = "⚓"
        if s["held"]:
            text, cls, tip = f"{anchor} OK?", "held", "A keel change is waiting.\nRun: sudo station approve"
        elif s["frozen"]:
            text, cls, tip = "❄ frozen", "frozen", f"Frozen: {s['frozen'].get('reason') or 'no reason given'}"
        elif s["rollback"]:
            text, cls, tip = f"{anchor} !", "rolledback", f"Rolled back {s['rollback']['rev'][:9]}: {s['rollback']['detail']}"
        else:
            text, cls, tip = anchor, "ok", "All quiet."
        tip += f"\nJarvis: {s['jarvis']}"
        if s["applied"]:
            tip += f"\nRunning {s['applied'][:9]}"
        print(json.dumps({"text": text, "tooltip": tip, "class": cls}))
        return 0
    if args.json:
        print(json.dumps(s, indent=2))
        return 0
    print("The station")
    print(f"  running commit : {(s['applied'] or 'unknown')[:12]}  (applied {s['applied_at'] or '-'})")
    print(f"  last checked   : {s['last_check'] or 'never'}")
    print(f"  Jarvis         : {s['jarvis']}")
    if s["waiting"] == "first-watch":
        print("  first watch    : not pushed to GitHub yet (run the welcome again)")
    if s["frozen"]:
        print(f"  FROZEN         : {s['frozen'].get('reason') or ''} until {s['frozen'].get('until') or 'thawed'}")
    if s["held"]:
        print(f"  WAITING FOR YOU: keel change {s['held']['rev'][:9]}; run: sudo station approve")
    if s["rollback"]:
        print(f"  rolled back    : {s['rollback']['rev'][:9]} ({s['rollback']['detail']})")
    return 0
