from datetime import datetime, timezone
from src import discord_live_centre as live


def test_x_caption():
    value = live.caption(15, "Match update", "ø " * 500)
    assert len(value) <= 280
    assert value.endswith("#FPL #FPLVortex #PremierLeague")
    assert value.count("#") == 3
    assert value.isascii()


def test_match_snapshot():
    fixture = dict(started=True, finished=False, finished_provisional=True,
                   team_h=1, team_a=2, team_h_score=2, team_a_score=1,
                   stats=[dict(identifier="assists", h=[dict(element=9, value=1)], a=[])])
    result = live.match_snapshot(fixture, {1:"ARS",2:"CHE"}, {9:{"web_name":"Player"}})
    assert result["phase"] == "PROVISIONAL FT"
    assert result["score"] == "ARS 2-1 CHE"
    assert result["sections"]["FPL assists"] == ["Player: 1"]


def test_return_and_no_duplicate():
    prior = {"1":{"name":"ARS | Player","status":"i","news":"Injury"}}
    now = {"1":{"name":"ARS | Player","status":"a","news":""}}
    assert "Returns to availability" in live.availability_sections(now, prior, False)
    assert live.availability_sections(now, now, False) == {}


def test_4k_render():
    pages = live.render(15, "Team news", {"Injuries": ["ARS | Player"]},
                        "11 Dec 2026 15:00 UTC", ("@telegram", "@discord"))
    assert len(pages) == 1
    assert pages[0].size == (3840, 2160)


def test_fixture_points_double_gameweek():
    live_data = {"elements": [{"id": 9, "explain": [
        {"fixture": 1, "stats": [{"identifier": "minutes", "points": 2, "value": 90},
                                 {"identifier": "goals_scored", "points": 5, "value": 1}]},
        {"fixture": 2, "stats": [{"identifier": "minutes", "points": 1, "value": 20}]}
    ]}]}
    players = {9: {"web_name": "Player"}}
    assert live.fixture_points(live_data, 1, players) == ["Player: 7 pts"]
    assert live.fixture_points(live_data, 2, players) == ["Player: 1 pts"]


def test_manual_share_uses_png_attachments_and_plain_caption(monkeypatch):
    from datetime import datetime, timezone
    from PIL import Image
    sent = []
    image = Image.new("RGB", (3840, 2160))
    monkeypatch.setattr(live, "render", lambda *args: [image])
    monkeypatch.setattr(live, "verified_handles", lambda: ("@telegram", "@discord"))
    monkeypatch.setattr(live, "receipt_send", lambda *args, **kwargs: sent.append((args, kwargs)))
    live.send(15, "Match update", {"Result": ["ARS 2-1 CHE"]}, "ARS 2-1 CHE", "abc",
              datetime(2026, 12, 11, tzinfo=timezone.utc), "https://discord.com/api/webhooks/test")
    args, kwargs = sent[0]
    assert args[0] == [image]
    assert len(args[1]) <= 280 and args[1].count("#") == 3
    assert "https://" not in args[1]
    assert not kwargs
