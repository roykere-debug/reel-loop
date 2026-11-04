# Fetching your own reel metrics

`what_works.py` reads `data/reels-insights.json`. This is how to fill it.

You need an Instagram **Business or Creator** account. A personal account cannot return insights.

## The two API calls

**1. List your media.** `GET /me/media` with:

```
fields=id,shortcode,permalink,media_type,media_product_type,timestamp,caption
limit=100
```

Keep only the rows where `media_product_type == "REELS"`.

**2. Per reel, get insights.** `GET /{media-id}/insights` with:

```
metric=views,reach,saved,likes,comments,shares,total_interactions,ig_reels_avg_watch_time,reels_skip_rate
```

`ig_reels_avg_watch_time` comes back in milliseconds — the script converts it.

## Flatten into one file

One object per reel, merging the media fields with the nine metrics:

```json
[
  {
    "shortcode": "ABC123",
    "ts": "2026-10-17",
    "caption": "Still doing this by hand?\nComment \"GUIDE\"",
    "permalink": "https://www.instagram.com/reel/ABC123/",
    "views": 28430, "reach": 19844, "saved": 834,
    "likes": 378, "comments": 3208, "shares": 584,
    "total_interactions": 5014,
    "ig_reels_avg_watch_time": 11783,
    "reels_skip_rate": 57.8
  }
]
```

`ts` is the date part of the media `timestamp`.

If you shorten a very long caption, add `"caption_abbreviated": true` to that row — the report then says so at the bottom, so nobody reads the file as a faithful copy when it is not.

## Doing it from Claude Code

The easiest route is an MCP connector that already holds your Instagram auth, so no key ever lands in a file. Ask Claude:

> Pull my Instagram reels and their insights, flatten them into `data/reels-insights.json` in the shape `docs/fetching-data.md` describes, then run `python3 tools/what_works.py --snapshot`.

Batch the per-reel insight calls rather than firing them one at a time; a 50-reel account is 50 calls.

## Doing it yourself

Any client works — `curl`, a script, a no-code tool. The only thing that matters is that the JSON ends up in the shape above.

**Never commit a token.** `data/reels-insights.json` is in `.gitignore` for the same reason: it is your performance history, and a public repo is a strange place for it.

## Running it weekly

Point a scheduled task at the two calls plus:

```bash
python3 tools/what_works.py --snapshot
```

`--snapshot` writes `data/history/<date>.json` and adds a "what changed" section to the report, so each run compares itself with the last one. That comparison is the point — a single run is a photo, the series is the loop.
