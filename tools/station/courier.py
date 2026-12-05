"""`station propose` and `station courier`.

Bosun (or the captain, with sudo) packs a change into a git bundle plus a
short plain-English note and drops both in the courier's inbox. The courier,
the only user holding the GitHub deploy key, checks the change and pushes it
as a branch. A GitHub ruleset keeps main closed to direct pushes, so merging
is always the captain's tap.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
import urllib.parse
from pathlib import Path

from . import common as c

INBOX = c.COURIER / "inbox"
OUTBOX = c.COURIER / "outbox"
MIRROR = c.COURIER / "mirror.git"

ID_RE = re.compile(r"^\d{8}-\d{6}-[a-z0-9-]{1,40}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
MAX_FILE = 2_000_000
MAX_ASSET = 8_000_000  # images in paint/ and deck/art/
JARVIS_PER_DAY = 6
FIELDS = ("what", "why", "risk", "undo")


class Reject(Exception):
    pass


# --- shared checks ----------------------------------------------------------


def _clean_text(value, limit: int, name: str, required: bool) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise Reject(f"{name} must be text")
    value = value.strip()
    if required and not value:
        raise Reject(f"{name} is missing")
    if len(value) > limit:
        raise Reject(f"{name} is longer than {limit} characters")
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in value):
        raise Reject(f"{name} contains control characters")
    return value


def validate_meta(meta: dict, source: str, stem: str) -> dict:
    if not isinstance(meta, dict):
        raise Reject("note is not a JSON object")
    if meta.get("id") != stem or not ID_RE.match(stem):
        raise Reject("note id doesn't match its file name")
    slug = meta.get("slug", "")
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise Reject("slug must be lowercase letters, digits and dashes")
    first_watch = bool(meta.get("first_watch"))
    if first_watch and source != "captain":
        raise Reject("only the captain can push the first watch")
    need_story = source == "jarvis"
    clean = {
        "id": stem,
        "slug": slug,
        "first_watch": first_watch,
        "title": _clean_text(meta.get("title"), 80, "title", True),
    }
    for field in FIELDS:
        clean[field] = _clean_text(meta.get(field), 1500, field, need_story)
    return clean


def check_paths(repo: Path, base: str, head: str, source: str) -> list[str]:
    out = c.git(repo, "diff", "--name-only", "-z", "--no-renames", base, head)
    files = [p for p in out.split("\0") if p]
    if not files:
        raise Reject("the proposal doesn't change anything")
    if source == "jarvis":
        keel = [p for p in files if not c.is_deck_path(p)]
        if keel:
            raise Reject("Bosun can't propose keel changes: " + ", ".join(keel[:8]))
    count = int(c.git(repo, "rev-list", "--count", f"{base}..{head}").strip())
    if count > 30:
        raise Reject(f"too many commits ({count}); squash them first")
    for path in files:
        listing = c.git(repo, "ls-tree", "-z", head, "--", path)
        if not listing:
            continue  # deleted
        mode, _typ, obj = listing.split("\t", 1)[0].split()
        if mode in ("120000", "160000"):
            raise Reject(f"{path}: symlinks and submodules aren't allowed")
        size = int(c.git(repo, "cat-file", "-s", obj).strip())
        limit = MAX_ASSET if path.startswith(("paint/", "deck/art/")) else MAX_FILE
        if size > limit:
            raise Reject(f"{path} is too big ({size} bytes)")
    return files


def pr_body(meta: dict, source: str) -> str:
    who = "Bosun" if source == "jarvis" else "Javi (from the laptop)"
    body = "\n\n".join(
        f"**{label}:** {meta[key]}"
        for key, label in (("what", "What"), ("why", "Why"), ("risk", "Risk"), ("undo", "How to undo"))
        if meta.get(key)
    )
    body += f"\n\n_Proposed by {who} through the station courier. Checks must pass before merging._"
    return body[:4000]


def compare_url(cfg: dict, branch: str, meta: dict, source: str) -> str:
    web = c.repo_urls(cfg)["web"]
    query = urllib.parse.urlencode({"expand": "1", "title": meta["title"], "body": pr_body(meta, source)})
    return f"{web}/compare/{cfg['branch']}...{urllib.parse.quote(branch)}?{query}"


# --- the courier (runs as `courier`) ------------------------------------------


def _hand_to_courier(path: Path) -> None:
    """Make an inbox file readable by the courier's group. The inboxes are
    setgid, so this is already true; when root files a proposal it makes sure."""
    if not c.is_root():
        return
    try:
        import grp

        os.chown(path, -1, grp.getgrnam("courier").gr_gid)
    except (KeyError, OSError):
        pass


def _mirror_env() -> dict:
    return {"GIT_SSH_COMMAND": c.courier_ssh_command()}


def _ensure_mirror(cfg: dict) -> None:
    if not (MIRROR / "HEAD").exists():
        c.run(["git", "init", "--quiet", "--bare", str(MIRROR)])
    c.git(
        MIRROR,
        "fetch",
        "--quiet",
        "--no-tags",
        c.repo_urls(cfg)["ssh"],
        f"+refs/heads/{cfg['branch']}:refs/remotes/origin/{cfg['branch']}",
        env=_mirror_env(),
    )


def _jarvis_deliveries_today() -> int:
    cutoff = time.time() - 86400
    count = 0
    for receipt in OUTBOX.glob("*.json"):
        data = c.read_json(receipt, {}) or {}
        if data.get("source") == "jarvis" and data.get("status") == "delivered" and receipt.stat().st_mtime > cutoff:
            count += 1
    return count


def deliver(meta_path: Path, source: str, cfg: dict) -> dict:
    stem = meta_path.stem
    bundle = meta_path.with_suffix(".bundle")
    receipt = {"id": stem, "source": source, "at": c.now_iso()}
    try:
        meta = validate_meta(c.read_json(meta_path), source, stem)
        receipt["title"] = meta["title"]
        if not bundle.exists():
            raise Reject("the bundle file is missing")
        if source == "jarvis" and _jarvis_deliveries_today() >= JARVIS_PER_DAY:
            raise Reject(f"Bosun already sent {JARVIS_PER_DAY} proposals today")
        _ensure_mirror(cfg)
        base_ref = f"refs/remotes/origin/{cfg['branch']}"
        verify = c.run(["git", "-C", str(MIRROR), "bundle", "verify", "--quiet", str(bundle)], check=False)
        if verify.returncode != 0:
            raise Reject("the bundle doesn't apply to GitHub's history (fetch and rebase first)")
        c.git(MIRROR, "fetch", "--quiet", str(bundle), f"HEAD:refs/proposals/{stem}")
        head = c.git(MIRROR, "rev-parse", f"refs/proposals/{stem}").strip()
        base = c.git(MIRROR, "rev-parse", base_ref).strip()
        push_env = _mirror_env()
        ssh_url = c.repo_urls(cfg)["ssh"]

        if meta["first_watch"]:
            ok = c.run(["git", "-C", str(MIRROR), "merge-base", "--is-ancestor", base, head], check=False)
            if ok.returncode != 0:
                raise Reject("the first watch must build on GitHub's main")
            c.git(MIRROR, "push", "--quiet", ssh_url, f"{head}:refs/heads/{cfg['branch']}", env=push_env)
            receipt.update(status="delivered", branch=cfg["branch"], head=head, url=c.repo_urls(cfg)["web"])
            return receipt

        merge_base = c.git(MIRROR, "merge-base", base, head).strip()
        if merge_base != base:
            raise Reject("the proposal isn't based on the latest main; fetch and rebase")
        files = check_paths(MIRROR, base, head, source)
        branch = f"{'jarvis' if source == 'jarvis' else 'captain'}/{meta['slug']}"
        # One empty commit on top carries the pull request's title and text;
        # GitHub's courier workflow opens the pull request from it.
        ident = {
            "GIT_AUTHOR_NAME": "Station courier",
            "GIT_AUTHOR_EMAIL": "courier@station.invalid",
            "GIT_COMMITTER_NAME": "Station courier",
            "GIT_COMMITTER_EMAIL": "courier@station.invalid",
        }
        head = c.git(
            MIRROR,
            "commit-tree",
            f"{head}^{{tree}}",
            "-p",
            head,
            "-m",
            f"Proposal: {meta['title']}\n\n{pr_body(meta, source)}",
            env=ident,
        ).strip()
        c.git(MIRROR, "push", "--quiet", "--force", ssh_url, f"{head}:refs/heads/{branch}", env=push_env)
        receipt.update(
            status="delivered",
            branch=branch,
            head=head,
            files=files,
            url=compare_url(cfg, branch, meta, source),
        )
    except Reject as why:
        receipt.update(status="rejected", reason=str(why))
    except subprocess.CalledProcessError as err:
        tail = (err.stderr or str(err)).strip().splitlines()[-3:]
        receipt.update(status="error", reason=" / ".join(tail))
    except OSError as err:
        # e.g. a note the courier isn't allowed to read: answer instead of going quiet
        receipt.update(status="error", reason=f"{type(err).__name__}: {err}")
    finally:
        if (MIRROR / "HEAD").exists():
            c.git(MIRROR, "update-ref", "-d", f"refs/proposals/{stem}", check=False)
    return receipt


def cmd_courier(args) -> int:
    if c.username() != "courier" and not c.is_root():
        c.die("The courier runs as its own user.")
    if not (c.COURIER / ".ssh" / "id_ed25519").exists():
        print("No deploy key yet.")
        return 0
    cfg = c.repo_config()
    OUTBOX.mkdir(parents=True, exist_ok=True)
    for source in ("captain", "jarvis"):
        folder = INBOX / source
        if not folder.is_dir():
            continue
        for meta_path in sorted(folder.glob("*.json")):
            try:
                receipt = deliver(meta_path, source, cfg)
            except Exception as err:  # every note gets a receipt, whatever happened
                receipt = {
                    "id": meta_path.stem,
                    "source": source,
                    "at": c.now_iso(),
                    "status": "error",
                    "reason": f"{type(err).__name__}: {err}",
                }
            c.write_json(OUTBOX / f"{meta_path.stem}.json", receipt)
            for leftover in (meta_path, meta_path.with_suffix(".bundle")):
                try:
                    leftover.unlink()
                except OSError:
                    pass
            print(f"{receipt['id']}: {receipt['status']} {receipt.get('reason', receipt.get('branch', ''))}")
        # bundles whose note never arrived
        for stray in folder.glob("*.bundle"):
            if time.time() - stray.stat().st_mtime > 86400:
                stray.unlink(missing_ok=True)
    return 0


# --- propose (runs as jarvis, or as root via sudo for the captain) ----------------


def cmd_propose(args) -> int:
    from .apply import approve_fingerprint, keel_fingerprint

    as_captain = c.is_root()
    if not as_captain and c.username() != "jarvis":
        c.die("To propose a change yourself, use: sudo station propose ...")
    source = "captain" if as_captain else "jarvis"
    cfg = c.repo_config()
    repo = Path(args.repo).resolve()
    if not (repo / ".git").exists():
        c.die(f"{repo} is not a git repository.")
    branch = cfg["branch"]
    c.git(repo, "fetch", "--quiet", "--no-tags", c.repo_urls(cfg)["https"], f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
    head = c.git(repo, "rev-parse", "HEAD").strip()
    base = c.git(repo, "rev-parse", f"refs/remotes/origin/{branch}").strip()

    if args.first_watch:
        if not as_captain:
            c.die("Only the captain pushes the first watch.")
        title = "First watch"
    else:
        if c.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", base, head], check=False).returncode != 0:
            c.die("Rebase on the latest main first: git fetch origin && git rebase origin/main")
        files = [p for p in c.git(repo, "diff", "--name-only", "-z", "--no-renames", base, head).split("\0") if p]
        if not files:
            c.die("Nothing to propose: this is the same as main.")
        keel = [p for p in files if not c.is_deck_path(p)]
        if keel and not as_captain:
            c.die("Bosun can't propose keel changes: " + ", ".join(keel))
        title = args.title
        if keel:
            print("This proposal changes the keel:")
            for p in keel:
                print(f"  - {p}")
            answer = input("Type YES to approve these keel changes for this laptop: ").strip()
            if answer != "YES":
                c.die("Not proposed.")
            approve_fingerprint(keel_fingerprint(repo, head))

    if not title:
        c.die("Give the proposal a --title.")
    slug = c.slugify(args.slug or title)
    stem = f"{c.now().strftime('%Y%m%d-%H%M%S')}-{slug}"
    meta = {
        "id": stem,
        "slug": slug,
        "title": title,
        "first_watch": bool(args.first_watch),
        **{f: getattr(args, f) or "" for f in FIELDS},
    }
    try:
        validate_meta(meta, source, stem)
    except Reject as why:
        c.die(f"Proposal not sent: {why}")

    inbox = INBOX / source
    bundle = inbox / f"{stem}.bundle"
    rev_range = [head] if args.first_watch else [head, f"^{base}"]
    tmp_bundle = inbox / f".{stem}.bundle.tmp"
    c.git(repo, "bundle", "create", "--quiet", str(tmp_bundle), "HEAD", *rev_range[1:])
    os.chmod(tmp_bundle, 0o660)
    _hand_to_courier(tmp_bundle)
    os.replace(tmp_bundle, bundle)
    note_path = inbox / f"{stem}.json"
    c.write_json(note_path, meta, mode=0o660)
    _hand_to_courier(note_path)
    if as_captain:
        # Don't rely on the inbox watcher alone: wake the courier now.
        try:
            c.run(["systemctl", "start", "--no-block", "courier.service"], check=False)
        except OSError:
            pass

    receipt_path = OUTBOX / f"{stem}.json"
    print("Handed to the courier, waiting for the receipt...")
    for _ in range(60):
        if receipt_path.exists():
            receipt = c.read_json(receipt_path, {}) or {}
            if receipt.get("status") == "delivered":
                print(f"Delivered to {receipt.get('branch')}.")
                if not meta["first_watch"]:  # the first watch goes straight to main
                    print(
                        "GitHub opens the pull request by itself once checks pass. Bosun's changes that only "
                        "touch docs/ or paint/ then merge themselves; everything else waits for Javi.\n"
                        f"(If no pull request shows up, this link makes one: {receipt.get('url')})"
                    )
                return 0
            print(f"Not delivered ({receipt.get('status')}): {receipt.get('reason')}")
            return 1
        time.sleep(2)
    print("No receipt yet. The courier may be offline; the proposal stays in its inbox.")
    return 1
