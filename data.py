"""Build the data lookup page (arena ranks, bloodline ranges) from the game configs.

To add a dataset, write a function returning a section (see arena_section) and
list it in build_data().
"""
import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

GAME_TZ = timezone(timedelta(hours=8))  # config times are written in UTC+8
ELEMENTS = {1: "fire", 2: "ice", 3: "electric", 4: "light", 5: "wood"}
TEXT_COLUMNS = {"zh": "l1", "en": "l2"}  # columns of the "language" config


def epoch_ms(value):
    """Config date string (UTC+8) to epoch milliseconds, or None."""
    parts = [int(x) for x in re.findall(r"\d+", str(value or ""))][:6]
    if len(parts) < 3:
        return None
    return int(datetime(*parts, tzinfo=GAME_TZ).timestamp() * 1000)


def numbers(value):
    return [int(x) for x in re.findall(r"\d+", str(value))]


def span(value):
    found = numbers(value)
    return [found[0], found[-1]] if found else None


class Texts:
    def __init__(self, rows):
        self.rows = {int(r["id"]): r for r in rows if r.get("id")}

    def get(self, text_id):
        row = self.rows.get(int(text_id or 0), {})
        fallback = row.get(TEXT_COLUMNS["en"]) or str(text_id)
        return {lang: row.get(column) or fallback for lang, column in TEXT_COLUMNS.items()}


def times(row):
    return {
        "ready": epoch_ms(row.get("readyTime")),
        "start": epoch_ms(row.get("startTime")),
        "end": epoch_ms(row.get("endTime")),
    }


def arena_section(config, texts):
    schedule = {int(r["id"]): times(r) for r in config("arena")}
    # every element open in a season; the season's new (main) one comes first
    elements = {}
    order = lambda r: (str(r.get("isMain")) == "1", int(r["chapter"]))
    for r in sorted(config("arenaChapter"), key=order, reverse=True):
        code = numbers(r.get("attrAdd2"))
        if code and code[0] in ELEMENTS:
            elements.setdefault(int(r["activeId"]), []).append(ELEMENTS[code[0]])
    groups = {}
    for r in config("arenaAiGroup"):
        groups.setdefault(int(r["activeId"]), []).append(r)
    events = [
        {
            "id": season,
            "elements": elements.get(season, []),
            **schedule.get(season, {}),
            "rows": [
                [texts.get(r.get("groupName")), span(r.get("attack")), span(r.get("hp"))]
                for r in sorted(rows, key=lambda r: int(r["groupId"]))
            ],
        }
        for season, rows in sorted(groups.items(), reverse=True)
    ]
    return {"key": "arena", "columns": ["rank", "attack", "hp"], "events": events}


def bloodline_section(config, texts):
    events = []
    for r in sorted(config("bloodline"), key=lambda r: int(r["id"]), reverse=True):
        ranges = config(f"bloodlineRange_{int(r['id'])}", optional=True)
        if not ranges:
            continue
        events.append({
            "id": int(r["id"]),
            "title": texts.get(r.get("title")),
            **times(r),
            "rows": [[texts.get(x.get("groupName")), span(x.get("range"))] for x in ranges],
        })
    return {"key": "bloodline", "columns": ["rank", "attack"], "events": events}


def build_data(assets, site):
    def config(name, optional=False):
        rows = assets.config(name)
        if rows is None and not optional:
            raise LookupError(f"config {name} not found")
        return rows

    texts = Texts(config("language"))
    sections = [build(config, texts) for build in (arena_section, bloodline_section)]
    for section in sections:
        print(f"data: {section['key']}, {len(section['events'])} events", flush=True)
    (site / "data.json").write_text(json.dumps(sections, ensure_ascii=False, separators=(",", ":")), "utf-8")
    shutil.copy(Path(__file__).with_name("data.html"), site / "data.html")
