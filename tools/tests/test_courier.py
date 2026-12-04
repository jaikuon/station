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
