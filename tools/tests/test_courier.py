import os

import pytest

from station import courier


def meta(**kw):
    m = {
        "id": "20261204-101500-softer-bar",
        "slug": "softer-bar",
        "title": "Softer bar",
        "what": "Makes the bar a little more transparent.",
        "why": "The evening wallpaper shows through.",
        "risk": "Text could get harder to read.",
        "undo": "Revert this pull request.",
    }
    m.update(kw)
    return m


def test_good_note_passes():
    assert courier.validate_meta(meta(), "jarvis", "20261204-101500-softer-bar")["title"] == "Softer bar"


@pytest.mark.parametrize(
    "change",
    [
        {"id": "../../etc"},
        {"slug": "Bad Slug"},
        {"risk": ""},
        {"title": "x" * 200},
        {"first_watch": True},
        {"why": "line\x1b[31m"},
    ],
)
def test_bad_notes_are_rejected(change):
    with pytest.raises(courier.Reject):
        courier.validate_meta(meta(**change), "jarvis", "20261204-101500-softer-bar")


def test_jarvis_cannot_touch_the_keel(repo):
    base = repo.git("rev-parse", "HEAD")
    head = repo.commit({"keel/boot.nix": "{ evil = true; }\n"})
    with pytest.raises(courier.Reject, match="keel"):
        courier.check_paths(repo, base, head, "jarvis")
    assert courier.check_paths(repo, base, head, "captain") == ["keel/boot.nix"]


def test_jarvis_deck_change_passes(repo):
    base = repo.git("rev-parse", "HEAD")
    head = repo.commit({"deck/bar.nix": "{ }\n", "paint/watches.json": "{\"v\": 2}\n"})
    assert sorted(courier.check_paths(repo, base, head, "jarvis")) == ["deck/bar.nix", "paint/watches.json"]


def test_symlinks_are_rejected(repo):
    base = repo.git("rev-parse", "HEAD")
    os.symlink("../keel/boot.nix", repo / "deck" / "sneaky.nix")
    head = repo.commit({}, "add link")
    with pytest.raises(courier.Reject, match="symlink"):
        courier.check_paths(repo, base, head, "jarvis")


def test_compare_link_is_prefilled():
    url = courier.compare_url({"owner": "jaikuon", "name": "station", "branch": "main"}, "jarvis/softer-bar", meta(), "jarvis")
    assert url.startswith("https://github.com/jaikuon/station/compare/main...jarvis/softer-bar?")
    assert "title=Softer+bar" in url and "Risk" in url


def _courier_home(tmp_path, monkeypatch):
    home = tmp_path / "courier"
    (home / ".ssh").mkdir(parents=True)
    (home / ".ssh" / "id_ed25519").write_text("not a real key\n")
    for name in ("captain", "jarvis"):
        (home / "inbox" / name).mkdir(parents=True)
    monkeypatch.setattr(courier, "INBOX", home / "inbox")
    monkeypatch.setattr(courier, "OUTBOX", home / "outbox")
    monkeypatch.setattr(courier.c, "COURIER", home)
    monkeypatch.setattr(courier.c, "username", lambda: "courier")
    return home


def test_unreadable_note_still_gets_a_receipt(tmp_path, monkeypatch):
    """A note the courier can't open must be answered, not left to time out."""
    home = _courier_home(tmp_path, monkeypatch)
    stem = "20261205-034500-first-watch"
    (home / "inbox" / "captain" / f"{stem}.json").write_text("{}")
    (home / "inbox" / "captain" / f"{stem}.bundle").write_text("")

    real_read_json = courier.c.read_json

    def locked(path, default=None):
        if "inbox" in str(path):
            raise PermissionError(13, "Permission denied", str(path))
        return real_read_json(path, default)

    monkeypatch.setattr(courier.c, "read_json", locked)
    courier.cmd_courier(None)
    receipt = __import__("json").loads((home / "outbox" / f"{stem}.json").read_text())
    assert receipt["status"] == "error" and "Permission" in receipt["reason"]
    assert not list((home / "inbox" / "captain").iterdir())


def test_unexpected_crash_still_gets_a_receipt(tmp_path, monkeypatch):
    home = _courier_home(tmp_path, monkeypatch)
    stem = "20261205-034600-softer-bar"
    (home / "inbox" / "jarvis" / f"{stem}.json").write_text("{}")

    def boom(meta_path, source, cfg):
        raise RuntimeError("something odd")

    monkeypatch.setattr(courier, "deliver", boom)
    courier.cmd_courier(None)
    receipt = __import__("json").loads((home / "outbox" / f"{stem}.json").read_text())
    assert receipt["status"] == "error" and "something odd" in receipt["reason"]
    assert receipt["source"] == "jarvis"
