"""The brain switch: when Bosun moves between Claude and the backup brain."""

import pytest

from station import brain as b


@pytest.mark.parametrize(
    "line",
    [
        "You've hit your session limit · resets 3pm (America/New_York)",
        "  ⎿  You’ve hit your limit · resets Dec 8, 9am",
        "You've hit your weekly limit",
        "Usage limit reached · set to continue automatically at 3pm",
    ],
)
def test_limit_messages_are_seen(line):
    screen = "some work\n" + line + "\n> "
    assert b.limit_line(screen) == line.strip()


def test_javi_typing_the_words_doesnt_count():
    screen = "← discord · javi: lol you've hit your limit again?\n> "
    assert b.limit_line(screen) is None


def test_ordinary_screen():
    assert b.limit_line("● Sent to Discord\n> ") is None


@pytest.mark.parametrize(
    "mode,active,ready,limit,back,want",
    [
        ("auto", "claude", True, False, False, "claude"),
        ("auto", "claude", True, True, False, "glm"),
        ("auto", "glm", True, False, False, "glm"),
        ("auto", "glm", True, False, True, "claude"),
        ("auto", "claude", False, True, False, "claude"),  # no backup set up: stay
        ("auto", "glm", False, False, False, "claude"),
        ("glm", "claude", True, False, False, "glm"),
        ("glm", "glm", True, False, True, "glm"),
        ("claude", "glm", True, False, False, "claude"),
        ("claude", "claude", True, True, False, "claude"),
    ],
)
def test_decide(mode, active, ready, limit, back, want):
    assert b.decide(mode, active, ready, limit, back) == want


def test_pick_model_takes_the_plain_one():
    ids = ["zai-org/glm-5.3", "zai-org/glm-5.3-flash", "glm-5.3-abliterated", "gpt-5", "zai-org/glm-4.7"]
    choice, options = b.pick_model(ids)
    assert choice == "zai-org/glm-5.3"
    assert "zai-org/glm-5.3-flash" in options


def test_pick_model_asks_when_unsure():
    choice, options = b.pick_model(["z-ai/glm-5.3:thinking-flash", "z-ai/glm-4.7"])
    assert choice is None
    assert options == ["z-ai/glm-5.3:thinking-flash"]


def test_pick_model_offers_any_glm_without_5_3():
    choice, options = b.pick_model(["z-ai/glm-4.7", "deepseek-v4"])
    assert choice is None and options == ["z-ai/glm-4.7"]


def test_clean_key():
    assert b.clean_key("\x1b[200~sk-nano-abc123\n\x1b[201~ ") == "sk-nano-abc123"


def test_parse_result_takes_last_json_line():
    out = 'warning: something\n{"type":"result","result":"OK","is_error":false}\n'
    assert b.parse_result(out)["result"] == "OK"
    assert b.parse_result("not json") == {}


def test_state_files(tmp_path, monkeypatch):
    monkeypatch.setattr(b, "MODE_FILE", tmp_path / "mode")
    monkeypatch.setattr(b, "ACTIVE_FILE", tmp_path / "active")
    monkeypatch.setattr(b, "MODEL_FILE", tmp_path / "model")
    monkeypatch.setattr(b, "KEY_FILE", tmp_path / "key")
    assert (b.mode(), b.active(), b.ready()) == ("auto", "claude", False)
    (tmp_path / "mode").write_text("nonsense\n")
    (tmp_path / "active").write_text("glm\n")
    assert (b.mode(), b.active()) == ("auto", "glm")
    (tmp_path / "key").write_text("k")
    assert not b.ready()  # a key alone isn't enough
    (tmp_path / "model").write_text("zai-org/glm-5.3\n")
    assert b.ready()


def test_quick_relapse_slows_the_probe(tmp_path, monkeypatch):
    for name in ("BRAIN", "ACTIVE_FILE", "STATE_FILE", "MODEL_FILE"):
        monkeypatch.setattr(b, name, tmp_path / name.lower())
    calls = []
    monkeypatch.setattr(b, "systemctl", lambda *a, **k: calls.append(a) or 0)
    monkeypatch.setattr(b.c, "note", lambda *a, **k: None)
    b.switch_to("glm", "out")
    assert b.active() == "glm" and b.state()["probeEvery"] == b.PROBE_EVERY
    b.switch_to("claude", "back")
    b.switch_to("glm", "out again")  # minutes later
    assert b.state()["probeEvery"] == b.SLOW_PROBE
    assert ("stop", "jarvis.service") in calls and ("start", "jarvis.service") in calls


def test_status_works_without_sudo(tmp_path, monkeypatch, capsys):
    """The deckhand's state is Bosun's own file; Javi's plain `station brain` can't read it."""
    for name in ("MODE_FILE", "ACTIVE_FILE", "MODEL_FILE", "KEY_FILE", "STATE_FILE"):
        monkeypatch.setattr(b, name, tmp_path / name.lower())
    monkeypatch.setattr(b.c, "JARVIS_HOME", tmp_path / "jarvis")

    def denied(path, default=None):
        if str(path).endswith("deckhand/state.json"):
            raise PermissionError(13, "Permission denied", str(path))
        return default

    monkeypatch.setattr(b.c, "read_json", denied)
    assert b.cmd_status() == 0
    assert "Brain: Claude" in capsys.readouterr().out
