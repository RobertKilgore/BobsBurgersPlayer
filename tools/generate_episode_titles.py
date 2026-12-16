"""Generate the offline Bob's Burgers season/episode title index from TVmaze."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.request import Request, urlopen


API_URL = "https://api.tvmaze.com/singlesearch/shows?q=Bob%27s%20Burgers&embed=episodes"
OUTPUT_PATH = Path(__file__).resolve().parents[1] / "data" / "episode_titles.json"


def main() -> int:
    request = Request(API_URL, headers={"User-Agent": "BobsBurgersPlayer/1.0"})
    with urlopen(request, timeout=30) as response:
        show = json.load(response)

    records = []
    for episode in show.get("_embedded", {}).get("episodes", []):
        season = episode.get("season")
        number = episode.get("number")
        title = episode.get("name")
        if (
            isinstance(season, int)
            and season > 0
            and isinstance(number, int)
            and number > 0
            and isinstance(title, str)
            and title.strip()
        ):
            records.append({"season": season, "episode": number, "title": title.strip()})

    records.sort(key=lambda record: (record["season"], record["episode"]))
    seen: set[tuple[int, int]] = set()
    for record in records:
        key = (record["season"], record["episode"])
        if key in seen:
            raise ValueError(f"duplicate TVmaze episode number: S{key[0]:02}E{key[1]:02}")
        seen.add(key)

    if not records:
        raise ValueError("TVmaze returned no numbered Bob's Burgers episodes")

    payload = {
        "version": 1,
        "source": API_URL,
        "episodes": records,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {len(records)} numbered episode titles to {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())