"""Render the current arena season into a static website in ./site.

Usage:
    python build_site.py            # latest season
    SEASON=70 python build_site.py  # a specific season (activityId)
"""
import html
import os
import shutil
from pathlib import Path

from assets import Assets, load_manifest
from data import build_data
from render import Renderer, Sprites, overview, render

SITE = Path("site")
# first number of arenaChapter.attrAdd2
ELEMENTS = {1: "Fire", 2: "Ice", 3: "Electric", 4: "Light", 5: "Wood"}

PAGE = """<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Arena maps - season {season}</title>
<style>
body{{background:#141024;color:#eee;font:16px system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:12px}}
img{{width:100%;height:auto}}
a{{color:#ffd54a}}
nav a,p a{{display:inline-block;margin:4px 8px 4px 0}}
</style>
<h1>Season {season}</h1>
<nav><a href="data.html">Game data</a> {nav}</nav>
{sections}
"""


def main():
    assets = Assets(load_manifest()["files"])
    rows = assets.arena_chapters()
    season = int(os.environ.get("SEASON") or max(int(r["activeId"]) for r in rows))
    chapters = sorted((r for r in rows if int(r["activeId"]) == season), key=lambda r: int(r["chapter"]))
    if not chapters:
        raise SystemExit(f"season {season} not found")

    shutil.rmtree(SITE, ignore_errors=True)
    SITE.mkdir()
    sprites = Sprites(assets)
    nav, sections = [], []

    for row in chapters:
        chapter = int(row["chapter"])
        element = ELEMENTS.get(int(str(row["attrAdd2"]).split("&")[0]), f"Chapter{chapter}")
        names = assets.map_names(rf"arenaMap_{chapter}_\d+")
        maps = assets.maps(names)
        print(f"{element}: chapter {chapter}, {len(maps)}/{len(names)} maps", flush=True)

        renderer = Renderer(sprites, row["map"])
        folder = SITE / element.lower()
        tiles = {}
        for name, data in maps.items():
            tile = render(renderer, name, data, folder)
            if tile:
                tiles[int(name.split("_")[-1]) // 100] = tile
        if not names or len(tiles) != len(names):
            # fail the build so the previously published site stays online
            raise SystemExit(f"{element}: only {len(tiles)} of {len(names)} maps rendered")

        overview_name = f"overview_{element.lower()}.webp"
        overview(tiles, SITE / overview_name)
        links = " ".join(
            f'<a href="{element.lower()}/{n}01.webp">{n * 10 - 9}-{n * 10}</a>' for n in sorted(tiles)
        )
        title = html.escape(element)
        nav.append(f'<a href="#{title}">{title}</a>')
        sections.append(
            f'<h2 id="{title}">{title}</h2>'
            f'<a href="{overview_name}"><img loading="lazy" src="{overview_name}" alt="{title} overview"></a>'
            f"<p>{links}</p>"
        )

    try:
        build_data(assets, SITE)
    except Exception as error:  # the maps are still published
        print(f"::warning::data page skipped: {error!r}", flush=True)

    page = PAGE.format(season=season, nav=" ".join(nav), sections="\n".join(sections))
    (SITE / "index.html").write_text(page, "utf-8")
    print(f"done: {SITE.resolve()}")


if __name__ == "__main__":
    main()
