"""The Discord check in the welcome: plain answers from Discord's replies."""

from station import welcome as w

GOOD_ME = {"id": "1", "username": "station"}
GOOD_APP = {"id": "2", "flags": 1 << 19}  # Message Content (limited), as small bots get it
GUILDS = [{"id": "3", "name": "Battleship Kumoko"}]


def fake(replies):
    calls = []

    def get(token, path):
        calls.append(path)
        return replies[path]

    get.calls = calls
    return get


def test_everything_fine():
    get = fake({"/users/@me": (200, GOOD_ME, ""), "/applications/@me": (200, GOOD_APP, ""), "/users/@me/guilds": (200, GUILDS, "")})
    fine, wrong = w.discord_problems("t", get)
    assert wrong == []
    assert any('"station"' in line for line in fine)
    assert any("Battleship Kumoko" in line for line in fine)


def test_full_message_content_flag_counts_too():
    app = {"flags": 1 << 18}
    get = fake({"/users/@me": (200, GOOD_ME, ""), "/applications/@me": (200, app, ""), "/users/@me/guilds": (200, GUILDS, "")})
    assert w.discord_problems("t", get)[1] == []


def test_wrong_token_stops_early():
    get = fake({"/users/@me": (401, None, "")})
    fine, wrong = w.discord_problems("t", get)
    assert fine == [] and len(wrong) == 1
    assert "Reset Token" in wrong[0]
    assert get.calls == ["/users/@me"]


def test_intent_off():
    app = {"flags": 1 << 23}  # some other flag only
    get = fake({"/users/@me": (200, GOOD_ME, ""), "/applications/@me": (200, app, ""), "/users/@me/guilds": (200, GUILDS, "")})
    wrong = w.discord_problems("t", get)[1]
    assert len(wrong) == 1 and "Message Content Intent is off" in wrong[0]


def test_not_in_a_server():
    get = fake({"/users/@me": (200, GOOD_ME, ""), "/applications/@me": (200, GOOD_APP, ""), "/users/@me/guilds": (200, [], "")})
    wrong = w.discord_problems("t", get)[1]
    assert len(wrong) == 1 and "isn't in any server" in wrong[0]


def test_no_network():
    get = fake({"/users/@me": (0, None, "Temporary failure in name resolution")})
    fine, wrong = w.discord_problems("t", get)
    assert fine == [] and "Couldn't reach Discord (Temporary failure in name resolution)" in wrong[0]


def test_saved_token(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nDISCORD_BOT_TOKEN=abc.def_ghi\n")
    assert w.saved_discord_token(str(env)) == "abc.def_ghi"
    assert w.saved_discord_token(str(tmp_path / "missing")) == ""


# A made-up token with the right shape (three parts, dots between them),
# built so it doesn't look like a real one to GitHub's secret scanning.
TOKEN = ".".join(["A" * 26, "b-_9C" + "d" * 1, "E" * 38])


def test_clean_token_takes_out_what_pasting_sneaks_in():
    pasted = f"\x1b[200~{TOKEN}\x1b[201~"
    assert w.clean_token(pasted) == TOKEN
    assert w.clean_token(f" {TOKEN}\r\n") == TOKEN
    assert w.clean_token(f"{TOKEN}\u200b") == TOKEN  # zero-width space
    assert w.clean_token(TOKEN) == TOKEN


def test_token_shape():
    assert w.looks_like_token(TOKEN)
    assert not w.looks_like_token("ab" * 32)  # the app's public key, not the bot token
    assert not w.looks_like_token(TOKEN.replace(".", ""))
    assert not w.looks_like_token("a.b.c")


def test_check_cleans_a_saved_token_in_place(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    env.write_text(f"DISCORD_BOT_TOKEN=\x1b[200~{TOKEN}\x1b[201~\n")
    env.chmod(0o600)
    monkeypatch.setattr(w, "DISCORD_ENV", str(env))
    seen = []
    monkeypatch.setattr(w, "discord_problems", lambda t: (seen.append(t) or ["ok"], []))
    assert w.cmd_discord_check(None) == 0
    assert seen == [TOKEN]
    assert env.read_text() == f"DISCORD_BOT_TOKEN={TOKEN}\n"
    assert env.stat().st_mode & 0o777 == 0o600
    assert "invisible characters" in capsys.readouterr().out


def test_check_leaves_a_clean_token_alone(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    env.write_text(f"DISCORD_BOT_TOKEN={TOKEN}\n")
    before = env.stat().st_mtime_ns
    monkeypatch.setattr(w, "DISCORD_ENV", str(env))
    monkeypatch.setattr(w, "discord_problems", lambda t: (["ok"], []))
    assert w.cmd_discord_check(None) == 0
    assert env.stat().st_mtime_ns == before
    assert "invisible" not in capsys.readouterr().out


def test_check_stops_at_a_token_of_the_wrong_shape(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    env.write_text("DISCORD_BOT_TOKEN=" + "ab" * 32 + "\n")
    monkeypatch.setattr(w, "DISCORD_ENV", str(env))
    monkeypatch.setattr(w, "discord_problems", lambda t: (_ for _ in ()).throw(AssertionError("no network call")))
    assert w.cmd_discord_check(None) == 1
    assert "three parts" in capsys.readouterr().out
