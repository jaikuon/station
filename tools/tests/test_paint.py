import copy
import datetime as dt
import json

import pytest

from station import paint


@pytest.fixture
def defaults():
    return paint.load_defaults()


def test_defaults_pass(defaults):
    clean, problems = paint.validate(defaults)
    assert clean is not None and problems == []


def test_contrast_known_values():
    assert paint.contrast("#000000", "#FFFFFF") == pytest.approx(21.0, rel=1e-3)
    assert paint.contrast("#100F0F", "#100F0F") == pytest.approx(1.0)


@pytest.mark.parametrize(
    "mutate, fragment",
    [
        (lambda d: d["watches"]["day"]["colors"].__setitem__("fg", "#F2F0E5"), "contrast"),
        (lambda d: d["watches"]["night"]["colors"].__setitem__("accent", "blue"), "#RRGGBB"),
        (lambda d: d["watches"]["evening"].__setitem__("greeting", 'hi"; spawn-at-startup "x'), "plain text"),
        (lambda d: d["watches"]["evening"].__setitem__("label", "evening watch"), "capitals"),
        (lambda d: d["watches"]["day"].__setitem__("wallpaper", "../../etc/passwd"), "wallpaper"),
        (lambda d: d["watches"].pop("night"), "exactly"),
        (lambda d: d.__setitem__("night_starts", "25:00"), "HH:MM"),
        (lambda d: d["watches"]["day"]["glow"].__setitem__("alpha", 3), "glow"),
        (lambda d: d["watches"]["day"]["colors"].__setitem__("extra", "#000000"), "exactly"),
    ],
)
def test_bad_paint_is_rejected(defaults, mutate, fragment):
    doc = copy.deepcopy(defaults)
    mutate(doc)
    clean, problems = paint.validate(doc)
    assert clean is None
    assert any(fragment in p for p in problems), problems


def test_kaomoji_greetings_are_fine(defaults):
    doc = copy.deepcopy(defaults)
    doc["watches"]["night"]["greeting"] = "Quiet seas (｀・ω・´)"
    assert paint.validate(doc)[0] is not None


def test_rendered_files_only_contain_checked_values(defaults):
    files = paint.render_files("evening", defaults["watches"]["evening"])
    assert set(files) == {"niri.kdl", "waybar.css", "foot.ini", "fuzzel.ini", "mako.ini", "swaylock.conf"}
    assert '"#DFB431"' in files["niri.kdl"]
    assert "initial-color-theme=dark" in files["foot.ini"]
    assert "[colors-dark]" in files["foot.ini"]
    assert "spawn" not in files["niri.kdl"]


def tz():
    return dt.timezone(dt.timedelta(hours=-5))


@pytest.mark.parametrize(
    "hour, expected",
    [(3, "night"), (6, "night"), (7, "day"), (12, "day"), (16, "day"), (17, "evening"), (18, "evening"), (22, "evening"), (23, "night")],
)
def test_watch_with_fixed_times(defaults, hour, expected):
    when = dt.datetime(2026, 12, 4, hour, 30, tzinfo=tz())
    name, nxt = paint.which_watch(defaults, when, None)
    assert name == expected
    assert nxt > when


def test_watch_follows_the_sun(defaults):
    loc = {"lat": 37.4, "lon": -79.1}
    when = dt.datetime(2026, 12, 4, 16, 45, tzinfo=tz())  # winter sunset is around 17:00
    if paint.sun_times(when.date(), loc["lat"], loc["lon"], when.tzinfo) is None:
        pytest.skip("astral not available")
    name, _ = paint.which_watch(defaults, when, loc)
    assert name == "evening"


def test_check_command(tmp_path, defaults, capsys):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(defaults))

    class A:
        path = str(good)

    assert paint.cmd_check(A()) == 0
