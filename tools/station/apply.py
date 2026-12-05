"""`station apply` and `station approve`: how merged changes reach the laptop.

Deck changes (deck/, paint/, docs/, README.md) are built, switched to and
health-checked automatically, with a rollback if anything breaks. Keel changes
wait for the captain to approve them on the laptop, except routine updates of
the official NixOS inputs in flake.lock, which are checked against GitHub.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path

from . import common as c

STATE_FILE = c.APPLY_DIR / "state.json"
HELD_FILE = c.APPLY_DIR / "held.json"
APPROVED_FILE = c.APPLY_DIR / "approved.json"
BAD_FILE = c.APPLY_DIR / "bad.json"
HISTORY_FILE = c.APPLY_DIR / "history.jsonl"
LOCK_FILE = Path("/run/station-apply.lock")

# Inputs whose routine updates may pass without the captain: only the official
# repos, only on the release branch already in use, only commits that GitHub
# confirms are on that branch.
OFFICIAL_INPUTS = {
    ("NixOS", "nixpkgs"): re.compile(r"^nixos-\d{2}\.\d{2}$"),
    ("nix-community", "home-manager"): re.compile(r"^release-\d{2}\.\d{2}$"),
}
SHA_RE = re.compile(r"^[0-9a-f]{40}$")

REQUIRED_UNITS = [
    "NetworkManager.service",
    "greetd.service",
    "tailscaled.service",
    "jarvis.service",
    "station-apply.timer",
]


# --- repository helpers ---------------------------------------------------


def tree_entries(repo: Path, rev: str) -> list[tuple[str, str, str]]:
    out = c.git(repo, "ls-tree", "-r", "-z", "--full-tree", rev)
    entries = []
    for rec in out.split("\0"):
        if not rec:
            continue
        meta, path = rec.split("\t", 1)
        mode, _typ, obj = meta.split()
        entries.append((path, mode, obj))
    return entries


def keel_fingerprint(repo: Path, rev: str) -> str:
    """A hash of everything outside the deck at `rev`."""
    h = hashlib.sha256()
    for path, mode, obj in sorted(tree_entries(repo, rev)):
        if c.is_deck_path(path):
            continue
        h.update(f"{mode} {obj} {path}\n".encode())
    return h.hexdigest()


def changed_paths(repo: Path, a: str, b: str) -> list[str]:
    out = c.git(repo, "diff", "--name-only", "-z", "--no-renames", a, b)
    return [p for p in out.split("\0") if p]


def keel_changes(repo: Path, a: str, b: str) -> list[str]:
    return [p for p in changed_paths(repo, a, b) if not c.is_deck_path(p)]


def is_ancestor(repo: Path, a: str, b: str) -> bool:
    return c.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", a, b], check=False).returncode == 0


def commit_subjects(repo: Path, a: str, b: str, limit: int = 20) -> list[str]:
    out = c.git(repo, "log", f"--max-count={limit}", "--format=%s", f"{a}..{b}", check=False)
    return [line for line in out.splitlines() if line.strip()]


def show_file(repo: Path, rev: str, path: str) -> str | None:
    proc = c.run(["git", "-C", str(repo), "show", f"{rev}:{path}"], check=False)
    return proc.stdout if proc.returncode == 0 else None


# --- official lock updates --------------------------------------------------


def commit_on_branch(owner: str, name: str, rev: str, branch: str) -> bool:
    """True if `rev` is the head of, or an ancestor of, owner/name's `branch`."""
    if not SHA_RE.match(rev):
        return False
    url = f"https://github.com/{owner}/{name}.git"
    head = c.run(["git", "ls-remote", url, f"refs/heads/{branch}"], check=False, timeout=60)
    if head.returncode == 0 and head.stdout.split()[:1] == [rev]:
        return True
    api = f"https://api.github.com/repos/{owner}/{name}/compare/{rev}...{branch}"
    proc = c.run(
        ["curl", "-fsSL", "--max-time", "30", "-H", "Accept: application/vnd.github+json", api],
        check=False,
        timeout=60,
    )
    if proc.returncode != 0:
        return False
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return False
    return data.get("status") in ("ahead", "identical") and data.get("base_commit", {}).get("sha") == rev


def official_lock_update(repo: Path, a: str, b: str, verify=commit_on_branch) -> tuple[bool, str]:
    """Is the a..b keel change only a routine update of official inputs?"""
    keel = keel_changes(repo, a, b)
    if keel != ["flake.lock"]:
        return False, "changes more than flake.lock"
    old_raw, new_raw = show_file(repo, a, "flake.lock"), show_file(repo, b, "flake.lock")
    if old_raw is None or new_raw is None:
        return False, "flake.lock added or removed"
    try:
        old, new = json.loads(old_raw), json.loads(new_raw)
    except json.JSONDecodeError:
        return False, "flake.lock is not valid JSON"
    on, nn = old.get("nodes", {}), new.get("nodes", {})
    if set(on) != set(nn) or on.get("root") != nn.get("root") or old.get("root") != new.get("root"):
        return False, "the set of inputs changed"
    changed = [k for k in nn if k != "root" and on[k] != nn[k]]
    if not changed:
        return False, "flake.lock changed only in formatting"
    for name in changed:
        o, n = on[name], nn[name]
        if {k: v for k, v in o.items() if k != "locked"} != {k: v for k, v in n.items() if k != "locked"}:
            return False, f"input {name} changed more than its pinned commit"
        locked, original = n.get("locked", {}), n.get("original", {})
        key = (locked.get("owner"), locked.get("repo"))
        if locked.get("type") != "github" or key not in OFFICIAL_INPUTS:
            return False, f"input {name} is not an official NixOS input"
        ref = original.get("ref", "")
        if not OFFICIAL_INPUTS[key].match(ref):
            return False, f"input {name} follows an unexpected branch ({ref!r})"
        if (o.get("locked", {}).get("owner"), o.get("locked", {}).get("repo")) != key:
            return False, f"input {name} moved to a different repository"
        if not verify(key[0], key[1], locked.get("rev", ""), ref):
            return False, f"GitHub doesn't confirm {name} {locked.get('rev', '')[:12]} is on {ref}"
    return True, "routine update of " + ", ".join(changed)


# --- state ------------------------------------------------------------------


def load_state() -> dict:
    return c.read_json(STATE_FILE, {}) or {}


def save_state(state: dict) -> None:
    state["updated_at"] = c.now_iso()
    c.write_json(STATE_FILE, state)


def approved() -> set[str]:
    return set(c.read_json(APPROVED_FILE, []) or [])


def approve_fingerprint(fp: str) -> None:
    fps = approved()
    fps.add(fp)
    c.write_json(APPROVED_FILE, sorted(fps))


def bad() -> dict:
    return c.read_json(BAD_FILE, {}) or {}


def mark_bad(rev: str, reason: str) -> None:
    b = bad()
    b[rev] = {"reason": reason, "at": c.now_iso()}
    c.write_json(BAD_FILE, b)


def history(event: dict) -> None:
    c.APPLY_DIR.mkdir(parents=True, exist_ok=True)
    event = {"at": c.now_iso(), **event}
    with open(HISTORY_FILE, "a") as fh:
        fh.write(json.dumps(event) + "\n")


def current_revision(state: dict) -> str | None:
    if state.get("applied"):
        return state["applied"]
    proc = c.run(["nixos-version", "--configuration-revision"], check=False)
    rev = proc.stdout.strip() if proc.returncode == 0 else ""
    return rev if SHA_RE.match(rev) else None


# --- build, switch, check -------------------------------------------------


def flake_ref(rev: str) -> str:
    return f"git+file://{c.REPO_DIR}?ref=refs/heads/station-apply&rev={rev}#station"


def failed_units() -> set[str]:
    out = c.run(["systemctl", "list-units", "--failed", "--plain", "--no-legend"], check=False).stdout
    return {line.split()[0] for line in out.splitlines() if line.strip()}


def active_units(units: list[str]) -> set[str]:
    return {u for u in units if c.run(["systemctl", "is-active", "--quiet", u], check=False).returncode == 0}


def online() -> bool:
    return c.run(["curl", "-fsS", "--max-time", "10", "-o", "/dev/null", "https://github.com"], check=False).returncode == 0


def health_check(before_failed: set[str], before_active: set[str], was_online: bool, wait: int = 120) -> tuple[bool, str]:
    deadline = time.monotonic() + wait
    problem = "unknown"
    while time.monotonic() < deadline:
        new_failed = failed_units() - before_failed - {"station-apply.service"}
        stopped = before_active - active_units(sorted(before_active))
        net_ok = online() if was_online else True
        if not new_failed and not stopped and net_ok:
            return True, "healthy"
        parts = []
        if new_failed:
            parts.append("failed: " + ", ".join(sorted(new_failed)))
        if stopped:
            parts.append("stopped: " + ", ".join(sorted(stopped)))
        if not net_ok:
            parts.append("no internet")
        problem = "; ".join(parts)
        time.sleep(6)
    return False, problem


def build_and_switch(rev: str, kind: str, summary: list[str]) -> bool:
    repo = c.REPO_DIR
    c.git(repo, "update-ref", "refs/heads/station-apply", rev)
    ref = flake_ref(rev)

    build = c.run(["nixos-rebuild", "build", "--flake", ref], check=False, cwd=c.APPLY_DIR)
    if build.returncode != 0:
        tail = "\n".join((build.stderr or "").splitlines()[-25:])
        mark_bad(rev, "build failed")
        history({"rev": rev, "result": "build-failed", "kind": kind})
        c.note("build-failed", f"Couldn't build {rev[:9]}", tail, {"rev": rev, "summary": summary}, urgent=True)
        print(f"Couldn't build {rev[:9]}, so nothing changed. The last lines of the build:\n{tail}")
        return False

    before_failed = failed_units()
    before_active = active_units(REQUIRED_UNITS)
    was_online = online()

    switch = c.run(["nixos-rebuild", "switch", "--flake", ref], check=False, cwd=c.APPLY_DIR)
    ok, detail = (switch.returncode == 0, "switch failed") if switch.returncode != 0 else health_check(
        before_failed, before_active, was_online
    )
    if ok:
        state = load_state()
        state.update({"applied": rev, "applied_at": c.now_iso(), "kind": kind, "waiting": None})
        save_state(state)
        history({"rev": rev, "result": "applied", "kind": kind, "summary": summary})
        c.note("applied", f"Applied {rev[:9]}", "\n".join(f"- {s}" for s in summary), {"rev": rev, "kind": kind})
        print(f"Applied {rev[:9]}: the station is running it now.")
        return True

    rollback = c.run(["nixos-rebuild", "switch", "--rollback"], check=False)
    mark_bad(rev, detail)
    history({"rev": rev, "result": "rolled-back", "kind": kind, "detail": detail, "rollback_ok": rollback.returncode == 0})
    state = load_state()
    state.update({"last_rollback": {"rev": rev, "at": c.now_iso(), "detail": detail}})
    save_state(state)
    c.note(
        "rolled-back",
        f"Rolled back {rev[:9]}",
        f"After switching, the station wasn't healthy ({detail}), so it went back to the previous version.",
        {"rev": rev, "summary": summary},
        urgent=True,
    )
    c.notify_captain("Station rolled back a change", detail, urgent=True)
    print(f"{rev[:9]} didn't come up healthy ({detail}), so the station went back to the previous version.")
    return False


# --- commands ---------------------------------------------------------------


def fetch(repo: Path, cfg: dict) -> None:
    urls = c.repo_urls(cfg)
    env = None
    url = urls["https"]
    if cfg.get("private"):
        url = urls["ssh"]
        env = {"GIT_SSH_COMMAND": c.courier_ssh_command()}
    c.git(repo, "fetch", "--quiet", "--no-tags", url, f"+refs/heads/{cfg['branch']}:refs/remotes/origin/{cfg['branch']}", env=env)


def hold(rev: str, cur: str, fp: str, files: list[str], reason: str) -> None:
    previous = c.read_json(HELD_FILE)
    held = {
        "rev": rev,
        "from": cur,
        "fingerprint": fp,
        "keel_files": files,
        "subjects": commit_subjects(c.REPO_DIR, cur, rev),
        "reason": reason,
        "since": (previous or {}).get("since") if (previous or {}).get("rev") == rev else c.now_iso(),
    }
    c.write_json(HELD_FILE, held)
    if not previous or previous.get("rev") != rev:
        body = "Keel files: " + ", ".join(files[:12]) + "\nApprove on the laptop with: sudo station approve"
        c.note("held", f"A keel change is waiting for Javi ({rev[:9]})", body, held, urgent=True)
        c.notify_captain("A station change needs your OK", "Open a terminal and run: sudo station approve")


def apply_once() -> int:
    cfg = c.repo_config()
    repo = c.REPO_DIR
    if not (repo / ".git").exists():
        print("No repo yet; nothing to apply.")
        return 0
    state = load_state()
    fz = c.frozen()
    if fz:
        print(f"Frozen ({fz.get('reason', 'no reason given')}); not applying anything.")
        return 0

    fetch(repo, cfg)
    new = c.git(repo, "rev-parse", f"refs/remotes/origin/{cfg['branch']}").strip()
    cur = current_revision(state)
    state["last_check"] = c.now_iso()
    save_state(state)

    if cur is None:
        print("Can't tell which commit is running; waiting for the first watch.")
        return 0
    if new == cur:
        if HELD_FILE.exists():
            HELD_FILE.unlink()
        print(f"Up to date at {cur[:9]}.")
        return 0
    if new in bad():
        print(f"{new[:9]} is marked bad ({bad()[new]['reason']}); waiting for a newer commit.")
        return 0
    if c.run(["git", "-C", str(repo), "cat-file", "-e", f"{cur}^{{commit}}"], check=False).returncode != 0:
        state["waiting"] = "first-watch"
        save_state(state)
        print("The running commit isn't on GitHub yet: waiting for the first watch to be pushed.")
        return 0
    if not is_ancestor(repo, cur, new):
        if is_ancestor(repo, new, cur):
            state["waiting"] = "first-watch"
            save_state(state)
            print("GitHub is behind the laptop: waiting for the first watch to be pushed.")
            return 0
        hold(new, cur, keel_fingerprint(repo, new), ["(history was rewritten)"], "main no longer contains the running commit")
        return 0

    summary = commit_subjects(repo, cur, new)
    fp_new = keel_fingerprint(repo, new)
    kind = "deck"
    if fp_new != keel_fingerprint(repo, cur):
        kind = "keel"
        if fp_new not in approved():
            ok, why = official_lock_update(repo, cur, new)
            if ok:
                approve_fingerprint(fp_new)
                kind = "update"
                c.note("auto-approved", "Routine NixOS update passed the checks", why, {"rev": new})
            else:
                hold(new, cur, fp_new, keel_changes(repo, cur, new), why)
                print(f"Holding {new[:9]}: keel change needs approval ({why}).")
                return 0
    if HELD_FILE.exists():
        HELD_FILE.unlink()
    print(f"Applying {new[:9]} ({kind}).")
    return 0 if build_and_switch(new, kind, summary) else 1


def cmd_apply(args) -> int:
    c.require_root("apply")
    c.APPLY_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOCK_FILE, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another apply is already running.")
            return 0
        try:
            return apply_once()
        except subprocess.CalledProcessError as err:
            msg = (err.stderr or "").strip().splitlines()[-1:] or [str(err)]
            print(f"apply: {msg[0]}")
            return 1


def cmd_approve(args) -> int:
    c.require_root("approve")
    held = c.read_json(HELD_FILE)
    if not held:
        print("Nothing is waiting for approval.")
        return 0
    repo = c.REPO_DIR
    print("A change to the keel (the protected core) is waiting.\n")
    print(f"  commit : {held['rev']}")
    print(f"  waiting: since {held.get('since', '?')}")
    print(f"  why    : {held.get('reason', '')}\n")
    print("What the commits say:")
    for s in held.get("subjects", []) or ["(no messages)"]:
        print(f"  - {s}")
    print("\nKeel files touched:")
    for f in held.get("keel_files", []):
        print(f"  - {f}")
    if getattr(args, "diff", False):
        print()
        print(c.git(repo, "diff", "--stat", held["from"], held["rev"], "--", ".", *[f":(exclude){p}" for p in c.DECK_PREFIXES]))
        print(c.git(repo, "diff", held["from"], held["rev"], "--", *held.get("keel_files", [])))
    else:
        print("\n(Add --diff to see the exact changes.)")
    if held.get("keel_files") == ["(history was rewritten)"]:
        print("\nGitHub's main no longer contains the commit this laptop is running, so applying")
        print("it would throw away what was added here, like this laptop's own disk details.")
        print("Not approving that. Ask Claude to look at the repo's history first.")
        return 1
    print("\nIf you didn't expect this change, say no and ask Jarvis or Claude about it.")
    try:
        answer = input("Type YES to approve and apply it now: ").strip()
    except EOFError:
        answer = ""
    if answer != "YES":
        print("Not approved. Nothing changed.")
        return 1
    approve_fingerprint(held["fingerprint"])
    history({"rev": held["rev"], "result": "approved", "by": "captain"})
    print("Approved. Applying now (this can take a while)...")
    return cmd_apply(args)
