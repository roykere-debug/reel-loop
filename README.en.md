# reel-loop

> עברית: [README.md](README.md)

Two Claude Code tools that turn your own Instagram numbers into a direction for the next reel, instead of a guess.

**No subscription, no new vendor, no API key of its own.** It runs on the Instagram connection you already have.

---

## Start in one command

```bash
git clone https://github.com/roykere-debug/reel-loop.git && cd reel-loop && ./setup.sh
```

Installs whatever is missing (`ffmpeg`, `yt-dlp`, `whisper`) and opens a demo dashboard on sample data. Everything after that is a page in your browser — no markdown to read.

---

## What it does

### 1. `what_works.py` — what works for *you*

Feed it your reel metrics, get a dashboard (`data/what-works.html`) that opens in your browser:

- top 10 by views
- **strongest hooks** by skip rate — which openings held the viewer through the first three seconds
- weakest hooks, so you stop reusing them
- **comment conversion** per 1,000 views — the business metric, not likes
- the caption patterns the numbers actually support

With `--snapshot` it also diffs against last week and tells you what moved.

### 2. `reel_research.py` — take someone else's reel apart

```bash
python3 tools/reel_research.py "https://www.instagram.com/reel/XXXX/"
```

Downloads it and builds one page, `research/<code>/report.html`: facts (uploader, duration, likes, comments, **comments/likes ratio**), contact sheets every 3 seconds, a dense sheet of the first 6 seconds, and a timestamped transcript.

It stops there on purpose. Reading the sheets and saying *why* a reel worked is judgement, and that stays with Claude or with you.

---

## Install

`./setup.sh` does all of this. By hand:

```bash
git clone https://github.com/roykere-debug/reel-loop.git
cd reel-loop
pip install -q yt-dlp openai-whisper
```

You also need `ffmpeg`:
```bash
brew install ffmpeg                  # macOS
sudo apt-get install -y ffmpeg       # Debian / Ubuntu
```

---

## Use

Try it on the sample data first:

```bash
python3 tools/what_works.py --demo
```

Then with your own — see [docs/fetching-data.md](docs/fetching-data.md):

```bash
python3 tools/what_works.py --snapshot
```

`--lang he` switches the report and the caption cues to Hebrew. Adding another language means adding one dict to `STRINGS` and one to `CUES` in `tools/what_works.py`.

---

## Where the data comes from

`data/reels-insights.json`, a list of objects:

```json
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
```

It comes from the Instagram Graph API, which needs a Business or Creator account. Full steps in [docs/fetching-data.md](docs/fetching-data.md).

---

## What it deliberately does **not** do

| | |
|---|---|
| **No competitor profile crawling** | Instagram requires a login for a profile page. A single reel by link works; a whole profile does not. Be sceptical of any tool that claims otherwise without you logging in |
| **No auto-posting** | The API cannot attach trending audio. Automating the upload saves 30 seconds and costs every reel its music |
| **No script writing** | It gives you the direction. The writing is yours, or Claude's with the report in hand |
| **No claims of significance** | A pattern is printed only with 4+ reels on each side, and the report says the groups are small |

---

## How it handles the data

Three rules that exist to stop you drawing a wrong conclusion:

1. **A reel under 7 days old is excluded from the patterns.** It is still being distributed, so its totals are not comparable. It is listed separately.
2. **A settled reel reaching under a quarter of the median is reported as having got no distribution** and kept out of the averages — usually a duplicate or a failed upload. **A young reel is never labelled that way**, however low its reach; it only gets a watch-this flag.
3. **Every pattern carries its n and a caveat.** There is no "we proved that…" here.

---

## License

MIT. Take it, change it, use it commercially.
