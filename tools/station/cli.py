"""`station`: one command for everything on the station."""

from __future__ import annotations

import argparse
import sys

from . import __version__


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="station", description="Look after the station.")
    p.add_argument("--version", action="version", version=f"station {__version__}")
    sub = p.add_subparsers(dest="command", required=True, metavar="command")

    s = sub.add_parser("status", help="what's running, waiting, frozen")
    s.add_argument("--waybar", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--json", action="store_true")

    sub.add_parser("apply", help="(root) apply merged changes from GitHub now")

    s = sub.add_parser("approve", help="(sudo) approve a waiting keel change")
    s.add_argument("--diff", action="store_true", help="show the full changes")

    s = sub.add_parser("propose", help="send a change to GitHub as a pull request branch")
    s.add_argument("--repo", default=".", help="git checkout to propose from (default: here)")
    s.add_argument("--title")
    s.add_argument("--slug")
    s.add_argument("--what", help="what changes, in plain words")
    s.add_argument("--why", help="why it's worth it")
    s.add_argument("--risk", help="what could go wrong")
    s.add_argument("--undo", help="how to undo it")
    s.add_argument("--first-watch", action="store_true", help=argparse.SUPPRESS)

    sub.add_parser("courier", help="(courier) deliver waiting proposals")

    s = sub.add_parser("freeze", help="stop applying changes (exam mode)")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--until", help="last day of the freeze, like 2026-12-18")
    g.add_argument("--days", type=int, help="freeze for this many days")
    s.add_argument("--reason")

    sub.add_parser("thaw", help="apply changes again")

    s = sub.add_parser("windows", help="restart into Windows")
    s.add_argument("--now", action="store_true", help="restart right away")

    sub.add_parser("bootorder", help="(system) keep the station first at startup")

    s = sub.add_parser("logbook", help="(system) record clean and missed shutdowns")
    s.add_argument("event", choices=["boot", "shutdown"])

    s = sub.add_parser("paint", help="the Three Watches")
    psub = s.add_subparsers(dest="paint_command", required=True, metavar="action")
    r = psub.add_parser("render", help="paint the desk for the current watch")
    r.add_argument("--defaults-only", action="store_true")
    r.add_argument("--watch", choices=["day", "evening", "night"], help="preview a watch")
    ck = psub.add_parser("check", help="check a paint file before using it")
    ck.add_argument("path", nargs="?")
    st = psub.add_parser("status", help="the current watch")
    st.add_argument("--waybar", action="store_true", help=argparse.SUPPRESS)

    s = sub.add_parser("bell", help="(system) ring a watch bell for Bosun")
    s.add_argument("name")

    s = sub.add_parser("usage", help="how much of the Claude plan Bosun used")
    s.add_argument("--date")
    s.add_argument("--json", action="store_true")

    s = sub.add_parser("welcome", help="the first-boot setup (safe to run again)")
    s.add_argument("--autostart", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--redo", choices=["location", "tailscale", "github", "claude", "discord", "selftest", "rulebook"])

    sub.add_parser("discord-check", help="(sudo) ask Discord whether the keeper's bot is set up right")

    s = sub.add_parser("brain", help="which brain Bosun runs on (Claude, or the GLM backup)")
    s.add_argument(
        "action",
        nargs="?",
        choices=["status", "setup", "auto", "claude", "glm", "tick", "probe", "wants-claude"],
        help="setup: (sudo) give it your NanoGPT key; auto/claude/glm: (sudo) choose; default: status",
    )

    sub.add_parser("deckhand", help="(system) run the deckhand, the backup brain and helper")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cmd = args.command
    if cmd in ("apply", "approve"):
        from . import apply as m

        return m.cmd_apply(args) if cmd == "apply" else m.cmd_approve(args)
    if cmd in ("propose", "courier"):
        from . import courier as m

        return m.cmd_propose(args) if cmd == "propose" else m.cmd_courier(args)
    if cmd == "paint":
        from . import paint as m

        return {"render": m.cmd_render, "check": m.cmd_check, "status": m.cmd_status}[args.paint_command](args)
    if cmd in ("bell", "usage"):
        from . import jarvis as m

        return m.cmd_bell(args) if cmd == "bell" else m.cmd_usage(args)
    if cmd == "brain":
        from . import brain as m

        return m.cmd_brain(args)
    if cmd == "deckhand":
        from . import deckhand as m

        return m.cmd_deckhand(args)
    if cmd in ("welcome", "discord-check"):
        from . import welcome as m

        return m.cmd_welcome(args) if cmd == "welcome" else m.cmd_discord_check(args)
    from . import system as m

    return {
        "status": m.cmd_status,
        "freeze": m.cmd_freeze,
        "thaw": m.cmd_thaw,
        "windows": m.cmd_windows,
        "bootorder": m.cmd_bootorder,
        "logbook": m.cmd_logbook,
    }[cmd](args)


if __name__ == "__main__":
    sys.exit(main())
