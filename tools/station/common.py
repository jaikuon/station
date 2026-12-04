"""Shared paths and helpers for the station command."""

from __future__ import annotations

import datetime as dt
import grp
import json
import os
import pwd
import re
import subprocess
import sys
from pathlib import Path

STATE = Path(os.environ.get("STATION_STATE", "/var/lib/station"))
APPLY_DIR = STATE / "apply"
REPO_DIR = STATE / "repo"
FLAGS = STATE / "flags"
NOTES = STATE / "notes"
PAINT = STATE / "paint"
COURIER = Path(os.environ.get("STATION_COURIER", "/var/lib/courier"))
ETC = Path(os.environ.get("STATION_ETC", "/etc/station"))
JARVIS_HOME = Path("/var/lib/jarvis")

# Everything outside these paths is keel: Jarvis can't propose changes to it,
# and changes to it wait for the captain's approval on the laptop.
DECK_PREFIXES = ("deck/", "paint/", "docs/")
DECK_FILES = ("README.md",)


def is_deck_path(path: str) -> bool:
    return path.startswith(DECK_PREFIXES) or path in DECK_FILES


def repo_config() -> dict:
    cfg = {
        "owner": "jaikuon",
        "name": "station",
        "branch": "main",
        "private": False,
        "captain": "javi",
    }
    cfg.update(read_json(ETC / "repo.json", {}))
    return cfg


def repo_urls(cfg: dict | None = None) -> dict:
    cfg = cfg or repo_config()
    slug = f"{cfg['owner']}/{cfg['name']}"
    return {
        "https": f"https://github.com/{slug}.git",
        "ssh": f"git@github.com:{slug}.git",
        "web": f"https://github.com/{slug}",
    }


def courier_ssh_command() -> str:
    return (
        f"ssh -i {COURIER}/.ssh/id_ed25519 -o IdentitiesOnly=yes "
        f"-o UserKnownHostsFile={ETC}/github_known_hosts "
        "-o StrictHostKeyChecking=yes -o BatchMode=yes"
    )


def run(
    cmd: list[str],
    *,
    check: bool = True,
    cwd: str | Path | None = None,
    env: dict | None = None,
    timeout: float | None = None,
    input: str | None = None,
    capture: bool = True,
) -> subprocess.CompletedProcess:
    full_env = None
    if env:
        full_env = dict(os.environ)
        full_env.update(env)
    return subprocess.run(
        cmd,
        check=check,
        cwd=cwd,
        env=full_env,
        timeout=timeout,
        input=input,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )


def git(repo: Path, *args: str, check: bool = True, env: dict | None = None) -> str:
    return run(["git", "-C", str(repo), *args], check=check, env=env).stdout


def now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def now_iso() -> str:
    return now().isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, NotADirectoryError):
        return default
    except (json.JSONDecodeError, UnicodeDecodeError):
        return default


def write_json(path: Path, data, mode: int = 0o644) -> None:
    write_text(path, json.dumps(data, indent=2, sort_keys=True) + "\n", mode)


def write_text(path: Path, text: str, mode: int = 0o644) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
    tmp.write_text(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def is_root() -> bool:
    return os.geteuid() == 0


def require_root(what: str) -> None:
    if not is_root():
        die(f"{what} needs admin rights. Run it as: sudo station {what}")


def username() -> str:
    return pwd.getpwuid(os.geteuid()).pw_name


def in_group(group: str) -> bool:
    try:
        gid = grp.getgrnam(group).gr_gid
    except KeyError:
        return False
    return gid in os.getgroups() or os.getegid() == gid


def die(msg: str, code: int = 1) -> None:
    print(msg, file=sys.stderr)
    raise SystemExit(code)


_slug_re = re.compile(r"[^a-z0-9]+")


def slugify(text: str, limit: int = 40) -> str:
    slug = _slug_re.sub("-", text.lower()).strip("-")
    return (slug[:limit].rstrip("-")) or "change"


def note(kind: str, title: str, body: str = "", data: dict | None = None, urgent: bool = False) -> Path | None:
    """Leave a note for Jarvis (and the bar). Never fails loudly."""
    try:
        NOTES.mkdir(parents=True, exist_ok=True)
        stamp = now().strftime("%Y%m%d-%H%M%S")
        path = NOTES / f"{stamp}-{kind}-{os.getpid()}.json"
        write_json(
            path,
            {
                "kind": kind,
                "title": title,
                "body": body,
                "data": data or {},
                "urgent": urgent,
                "at": now_iso(),
            },
            mode=0o640,
        )
        return path
    except OSError:
        return None


def notify_captain(title: str, body: str, urgent: bool = False) -> None:
    """Desktop notification for the captain, if they're logged in. Best effort."""
    captain = repo_config()["captain"]
    cmd = [
        "systemd-run",
        "--quiet",
        "--user",
        f"--machine={captain}@.host",
        "notify-send",
        "--app-name=Station",
    ]
    if urgent:
        cmd.append("--urgency=critical")
    cmd += [title, body]
    try:
        run(cmd, check=False, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        pass


def frozen() -> dict | None:
    flag = read_json(FLAGS / "freeze.json")
    if not flag:
        return None
    until = flag.get("until")
    if until:
        try:
            if dt.datetime.fromisoformat(until) <= now():
                return None
        except ValueError:
            pass
    return flag
