"""The deckhand: reading Javi's DMs, running the backup brain, handing work back."""

import time

from station import deckhand as d

JAVI = "111"
BOT = "999"


def sid(seconds_ago: float) -> str:
    """A Discord id for a message sent `seconds_ago`."""
    ms = int((time.time() - seconds_ago) * 1000) - d.DISCORD_EPOCH_MS
    return str(ms << 22)


def msg(i: str, author: str, text: str = "hi", **extra) -> dict:
    return {"id": i, "author": {"id": author}, "content": text, **extra}


def test_new_messages_after_a_known_one():
    a, b_, c_ = sid(30), sid(20), sid(10)
    todo, newest = d.pick_new([msg(c_, JAVI, "third"), msg(b_, BOT, "reply"), msg(a, JAVI, "first")], JAVI, BOT, a, time.time())
    assert [m["content"] for m in todo] == ["third"]
    assert newest == c_


def test_taking_over_answers_what_bosun_missed():
    old = sid(5 * 3600)
    replied = sid(600)
    missed = sid(300)
    msgs = [msg(old, JAVI, "ancient"), msg(replied, BOT, "on it"), msg(missed, JAVI, "you there?")]
    todo, newest = d.pick_new(msgs, JAVI, BOT, None, time.time())
    assert [m["content"] for m in todo] == ["you there?"]
    assert newest == missed


def test_taking_over_ignores_old_messages():
    msgs = [msg(sid(4 * 3600), JAVI, "from this morning")]
    todo, _ = d.pick_new(msgs, JAVI, BOT, None, time.time())
    assert todo == []


def test_strangers_and_empty_messages_are_ignored():
    a = sid(50)
    msgs = [msg(sid(10), "222", "let me in"), msg(sid(5), JAVI, "")]
    todo, _ = d.pick_new(msgs, JAVI, BOT, a, time.time())
    assert todo == []


def test_attachments_are_mentioned():
    text = d.message_text(msg("1", JAVI, "look", attachments=[{"filename": "screen.png"}]))
    assert "look" in text and "screen.png" in text


def test_chunks_fit_discord():
    text = ("word " * 900).strip()
    parts = d.chunks(text)
    assert all(len(p) <= d.CHUNK for p in parts)
    assert " ".join(parts).split() == text.split()
    assert d.chunks("short") == ["short"]


def test_env_points_at_nanogpt_and_drops_claude_login(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "leak")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "leak")
    env = d.claude_env("zai-org/glm-5.3", plain=False, compact_window=100000)
    assert "ANTHROPIC_API_KEY" not in env and "CLAUDE_CODE_OAUTH_TOKEN" not in env
    assert env["ANTHROPIC_BASE_URL"] == "https://nano-gpt.com/api"
    assert env["CLAUDE_CONFIG_DIR"].endswith(".claude-glm")
    assert env["ANTHROPIC_DEFAULT_HAIKU_MODEL"] == "zai-org/glm-5.3"
    assert "MAX_THINKING_TOKENS" not in env
    assert d.claude_env("m", plain=True, compact_window=1)["MAX_THINKING_TOKENS"] == "0"


def test_cmd_resumes_or_starts():
    cmd = d.claude_cmd("hi", "m", "primer", 40, resume="abc")
    assert cmd[cmd.index("--resume") + 1] == "abc" and "--session-id" not in cmd
    cmd = d.claude_cmd("hi", "m", "primer", 40, new_session="xyz")
    assert cmd[cmd.index("--session-id") + 1] == "xyz"
    assert cmd[cmd.index("--max-turns") + 1] == "40"
    assert "bypassPermissions" in cmd


def test_outcome():
    ok, text, s = d.outcome('{"subtype":"success","is_error":false,"result":"hey","session_id":"s1"}', "", 0)
    assert (ok, text, s) == (True, "hey", "s1")
    ok, text, _ = d.outcome('{"subtype":"error_max_turns","is_error":true}', "", 1)
    assert ok and "ran out of steps" in text
    ok, text, _ = d.outcome('{"is_error":true,"result":"API Error: 400 Input tag \'adaptive\'"}', "", 1)
    assert not ok and d.INCOMPATIBLE.search(text)
    ok, text, _ = d.outcome("", "boom", 2)
    assert not ok and text == "boom"


class FakeRunner(d.Runner):
    def __init__(self, st, results):
        super().__init__(st, lambda: None)
        self.results = list(results)
        self.envs = []

    def _once(self, cmd, env, typing):
        self.envs.append(env)
        return self.results.pop(0)


def test_runner_retries_without_reasoning_settings(monkeypatch):
    monkeypatch.setattr(d.brain, "model", lambda: "m")
    st = {}
    r = FakeRunner(st, [(False, "400 Input tag 'adaptive' found", None, 500), (True, "fine", "s", 1500)])
    assert r.run("hi", "dm", "{model}") == (True, "fine", "s")
    assert "MAX_THINKING_TOKENS" not in r.envs[0] and r.envs[1]["MAX_THINKING_TOKENS"] == "0"
    assert st["plain"] is True
    assert r.used() == 2000 and r.used("job") == 0


def test_runner_doesnt_retry_other_errors(monkeypatch):
    monkeypatch.setattr(d.brain, "model", lambda: "m")
    r = FakeRunner({}, [(False, "401 invalid key", None, 0)])
    assert r.run("hi", "job", "{model}")[0] is False
    assert len(r.envs) == 1


def test_jobs_go_through_the_queue(tmp_path, monkeypatch):
    for name in ("QUEUE", "DONE", "LOG", "BELLS"):
        monkeypatch.setattr(d, name, tmp_path / name.lower())
    monkeypatch.setattr(d, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(d, "CONFIG", tmp_path / "none.json")
    (tmp_path / "queue").mkdir()
    (tmp_path / "queue" / "draft.md").write_text("Write three captions.")
    hand = d.Deckhand.__new__(d.Deckhand)
    hand.st = {}
    hand.runner = FakeRunner(hand.st, [(True, "1. a\n2. b\n3. c", "s", 1000)])
    assert hand.do_job()
    assert (tmp_path / "done" / "draft.md").read_text().startswith("1. a")
    assert (tmp_path / "done" / "draft.task.md").exists()
    assert not (tmp_path / "queue" / "draft.md").exists()
    assert not hand.do_job()


def test_usage_and_weeks():
    import datetime as dt

    data = {"usage": {"input_tokens": 10, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 5, "output_tokens": 20}}
    assert d.usage_tokens(data) == 1035
    sunday_night_ny = dt.datetime(2026, 12, 6, 23, 30, tzinfo=dt.timezone(dt.timedelta(hours=-5)))
    assert d.week_start(sunday_night_ny) == "2026-12-07"  # already Monday in UTC


def test_jobs_wait_when_the_weeks_share_is_spent(tmp_path, monkeypatch):
    for name in ("QUEUE", "DONE", "LOG", "BELLS"):
        monkeypatch.setattr(d, name, tmp_path / name.lower())
    monkeypatch.setattr(d, "CONFIG", tmp_path / "cfg.json")
    (tmp_path / "cfg.json").write_text('{"jobTokens": 1000, "weeklyTokens": 5000}')
    (tmp_path / "queue").mkdir()
    (tmp_path / "queue" / "a.md").write_text("task")
    hand = d.Deckhand.__new__(d.Deckhand)
    hand.st = {"week": {"start": d.week_start(), "all": 1200, "job": 1200}}
    hand.runner = FakeRunner(hand.st, [])
    assert not hand.do_job()
    assert (tmp_path / "queue" / "a.md").exists()
    hand.st["week"]["start"] = "2000-01-03"  # a new week
    hand.runner.results = [(True, "done", "s", 10)]
    assert hand.do_job()
