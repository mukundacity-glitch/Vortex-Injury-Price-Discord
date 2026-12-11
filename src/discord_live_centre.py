"""Independent Discord gameweek feed; official FPL snapshots, not a play-by-play provider."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
import unicodedata
from urllib.parse import urlencode

import requests
from PIL import ImageDraw
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from . import minimal_theme as theme
from .branded_renderer import receipt_send, verified_handles

BASE = "https://fantasy.premierleague.com/api/"
STATE = Path("data/live_centre/state.json")
RECEIPTS = Path("data/live_centre/receipts.json")
TAGS = "#FPL #FPLVortex #PremierLeague"
METRICS = {"goals_scored": "Goals", "assists": "FPL assists",
           "yellow_cards": "Yellow cards", "red_cards": "Red cards",
           "bonus": "Bonus", "defensive_contribution": "DEFCON actions",
           "clean_sheets": "Clean sheets"}


def utc(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_state(path):
    return json.loads(path.read_text()) if path.exists() else {}


def write_state(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, sort_keys=True))
    tmp.replace(path)


def caption(gw, heading, summary):
    # ASCII output makes the X 280 weighted-character limit conservative.
    text = unicodedata.normalize("NFKD", f"GW{gw} | {heading} | {summary}")
    text = " ".join(text.encode("ascii", "ignore").decode().split())
    room = 280 - len(TAGS) - 2
    if len(text) > room:
        text = text[:room-3].rsplit(" ", 1)[0] + "..."
    return text + "\n\n" + TAGS


def share_url(text):
    return 'https://x.com/intent/tweet?' + urlencode({'text': text})


def http():
    s = requests.Session()
    s.mount("https://", HTTPAdapter(max_retries=Retry(
        total=2, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}))))
    return s


def get(s, path):
    r = s.get(BASE + path, timeout=(5, 25))
    r.raise_for_status()
    return r.json()


def player_label(player):
    return player["web_name"]


def match_snapshot(f, teams, players):
    if not f["started"]:
        return None
    if f["team_h_score"] is None or f["team_a_score"] is None:
        raise ValueError("Started fixture missing score")
    phase = ("FPL FINAL" if f["finished"] else "PROVISIONAL FT"
             if f.get("finished_provisional") else "LIVE")
    score = f'{teams[f["team_h"]]} {f["team_h_score"]}-{f["team_a_score"]} {teams[f["team_a"]]}'
    sections = {}
    for metric in f["stats"]:
        key = metric["identifier"]
        if key not in METRICS:
            continue
        rows = []
        for side in ("h", "a"):
            for entry in metric[side]:
                if entry["value"]:
                    rows.append(f'{player_label(players[entry["element"]])}: {entry["value"]}')
        if rows:
            sections[METRICS[key]] = rows
    return {"score": score, "phase": phase, "sections": sections}


def fixture_points(live, fixture_id, players):
    """Use official per-fixture points, not gameweek totals (double-GW safe)."""
    rows = []
    for entry in live["elements"]:
        for detail in entry.get("explain", []):
            if detail["fixture"] != fixture_id:
                continue
            stats = detail["stats"]
            if not any(s["identifier"] == "minutes" and s["value"] > 0 for s in stats):
                continue
            points = sum(s["points"] for s in stats)
            rows.append((points, player_label(players[entry["id"]])))
    return [f"{name}: {points} pts" for points, name in sorted(rows, key=lambda r: (-r[0], r[1]))]


def availability(bootstrap):
    teams = {t["id"]: t["short_name"] for t in bootstrap["teams"]}
    result = {}
    for p in bootstrap["elements"]:
        result[str(p["id"])] = {
            "name": f'{teams[p["team"]]} | {player_label(p)}',
            "status": p["status"], "news": " ".join((p.get("news") or "").split()),
            "news_added": p.get("news_added"),
        }
    return result


def availability_sections(current, previous, first):
    sections = {k: [] for k in ("Injuries", "Fitness doubts", "Suspensions",
                                "Returns to availability", "Other unavailable")}
    categories = {"i": "Injuries", "d": "Fitness doubts", "s": "Suspensions",
                  "u": "Other unavailable", "n": "Other unavailable"}
    for pid, p in sorted(current.items(), key=lambda item: item[1]["name"]):
        old = previous.get(pid)
        if not first and old == p:
            continue
        key = categories.get(p["status"])
        if p["status"] == "a" and old and old["status"] != "a":
            key = "Returns to availability"
        if key:
            details = p["news"] or ("FPL status: " + p["status"])
            sections[key].append(p["name"] + " | " + details)
    return {k: v for k, v in sections.items() if v}


def wrap(draw, value, font, width):
    lines, line = [], ""
    for word in value.split():
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=font) <= width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = word
            while draw.textlength(line, font=font) > width:
                n = len(line)
                while n > 1 and draw.textlength(line[:n], font=font) > width:
                    n -= 1
                lines.append(line[:n])
                line = line[n:]
    if line:
        lines.append(line)
    return lines


def render(gw, heading, sections, stamp, handles):
    # Render natively at 3840 x 2160 with the existing local branded assets.
    if not (Path(__file__).parent / "minimal_brand.png").is_file():
        raise RuntimeError("Approved local brand asset missing")
    size = (3840, 2160)
    pages = []
    canvas = None
    y = 0
    font = theme.face(74)

    def new_page():
        nonlocal canvas, y
        canvas = theme.background(None, f"{gw}|{heading}", size=size)
        draw = ImageDraw.Draw(canvas)
        title = f"GAMEWEEK {gw} | {heading.upper()}"
        fs = 114
        while draw.textlength(title, font=theme.face(fs)) > 3600:
            fs -= 2
        draw.text((120, 210), title, font=theme.face(fs), fill=theme.INK)
        draw.line((120, 360, 3720, 360), fill=theme.CYAN, width=9)
        draw.text((120, 390), f"FPL API snapshot | {stamp}", font=theme.face(48), fill=theme.MUTED)
        theme.social_footer(canvas, *handles)
        pages.append(canvas)
        y = 510
        return draw

    draw = new_page()
    for label, rows in sections.items():
        if not rows:
            continue
        for index, row in enumerate(rows):
            lines = wrap(draw, row, font, 3400)
            while lines:
                if y + 110 + 135 > 1950:
                    draw = new_page()
                    index = 0
                if index == 0:
                    draw.text((145, y), label.upper(), font=theme.face(82), fill=theme.INK)
                    y += 110
                count = max(1, min(len(lines), (1950-y-45)//95))
                if count <= 0:
                    draw = new_page()
                    index = 0
                    continue
                block = lines[:count]
                height = 95*len(block)+40
                draw.rounded_rectangle((120, y, 3720, y+height), radius=24,
                                       fill=theme.PAPER, outline=theme.GOLD, width=4)
                for n, line in enumerate(block):
                    draw.text((180, y+15+n*95), line, font=font, fill=theme.INK)
                y += height+24
                lines = lines[count:]
                if lines:
                    draw = new_page()
                    index = 0
                else:
                    index += 1
    return pages


def send(gw, heading, sections, summary, identity, now, webhook):
    pages = render(gw, heading, sections, now.strftime("%d %b %Y %H:%M UTC"), verified_handles())
    # X allows four photos per post; use the same maximum for separate batches
    # retain their own receipt, with a caption always ready for copying to X.
    for index in range(0, len(pages), 4):
        text = caption(gw, heading, summary)
        receipt_send(pages[index:index+4], text,
                     f"{identity}:{index//4}", webhook, RECEIPTS,
                     share_url=share_url(text))


def run(now=None):
    now = now or datetime.now(timezone.utc)
    webhook = os.environ.get("DISCORD_LIVE_WEBHOOK_URL") or os.environ.get("DISCORD_WEBHOOK_URL", "")
    if not webhook:
        raise RuntimeError("Discord webhook is required")
    with http() as s:
        bootstrap = get(s, "bootstrap-static/")
        fixtures = get(s, "fixtures/")
        active_gws = {f["event"] for f in fixtures if f.get("event") and f.get("started")
                      and f.get("kickoff_time") and now - utc(f["kickoff_time"]) <= timedelta(hours=30)}
        live_points = {gw: get(s, f"event/{gw}/live/") for gw in sorted(active_gws)}
    teams = {t["id"]: t["short_name"] for t in bootstrap["teams"]}
    players = {p["id"]: p for p in bootstrap["elements"]}
    events = bootstrap["events"]
    state = read_state(STATE)
    previous_matches = state.setdefault("matches", {})
    # Limit historical replay. Monitor active fixtures and recently kicked-off
    # fixtures for final corrections; do not treat missing data as zero.
    for f in fixtures:
        kickoff = f.get("kickoff_time")
        if not kickoff or not f.get("event") or not f.get("started"):
            continue
        key = str(f["id"])
        if f.get("finished") and now - utc(kickoff) > timedelta(hours=30):
            continue
        snapshot = match_snapshot(f, teams, players)
        if f["event"] in live_points:
            snapshot["sections"]["FPL points by fixture"] = fixture_points(live_points[f["event"]], f["id"], players)
        old = previous_matches.get(key)
        if old == snapshot:
            continue
        if old is None and f.get("finished") and not state.get("initialized"):
            # Never flood a newly enabled channel with historical final scores.
            previous_matches[key] = snapshot
            write_state(STATE, state)
            continue
        gw = f["event"]
        heading = "Match final" if f["finished"] else "Match update"
        sections = {"Result": [snapshot["score"] + " | " + snapshot["phase"]],
                    **snapshot["sections"]}
        summary = snapshot["score"] + " | " + snapshot["phase"]
        identity = digest(["match", gw, key, old, snapshot])
        send(gw, heading, sections, summary, identity, now, webhook)
        previous_matches[key] = snapshot
        write_state(STATE, state)
    # Publish a gameweek recap only on a transition observed by the monitor.
    summaries = state.setdefault("summaries", {})
    for e in events:
        gw = e["id"]
        key = str(gw)
        ff = [f for f in fixtures if f.get("event") == gw]
        if not ff or not e.get("finished") or not e.get("data_checked"):
            if e.get("is_current") or any(f.get("started") and not f.get("finished") for f in ff):
                summaries.setdefault(key, False)
            continue
        if summaries.get(key) is not False or not all(f.get("finished") for f in ff):
            continue
        scores = [match_snapshot(f, teams, players)["score"] for f in ff]
        send(gw, "Gameweek results", {"Confirmed results": scores},
             "; ".join(scores), digest(["summary", gw, scores]), now, webhook)
        summaries[key] = True
        write_state(STATE, state)
    # The FPL API reports availability, not complete manager press conferences.
    upcoming = sorted((e for e in events if utc(e["deadline_time"]) > now),
                      key=lambda e: e["deadline_time"])
    if upcoming:
        e = upcoming[0]
        gw = e["id"]
        deadline = utc(e["deadline_time"])
        current = availability(bootstrap)
        prior = state.get("availability", {})
        reported = state.setdefault("availability_reported", {})
        if timedelta(0) < deadline - now <= timedelta(hours=8):
            first = str(gw) not in reported
            sections = availability_sections(current, prior, first)
            if sections:
                summary = "; ".join(f"{k}: {len(v)}" for k, v in sections.items())
                identity = digest(["availability", gw, sections])
                send(gw, "FPL team news", sections, summary, identity, now, webhook)
            reported[str(gw)] = True
        state["availability"] = current
    state["initialized"] = True
    write_state(STATE, state)


if __name__ == "__main__":
    run()
