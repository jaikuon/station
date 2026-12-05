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
