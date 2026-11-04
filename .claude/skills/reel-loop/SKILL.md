---
name: reel-loop
description: Measure your own Instagram reels and take apart someone else's. Use when asked what is working on the account, which hook to use next, why a reel flopped, to analyse or recreate a reel from a link, or to refresh the weekly numbers.
---

# reel-loop

Two jobs. Both end with a human deciding something, not with the script deciding it.

## Job 1 — what works on this account

1. Make sure `data/reels-insights.json` is current (`docs/fetching-data.md`). If it is more than ~2 weeks old, refresh it first.
2. `python3 tools/what_works.py --snapshot` (add `--lang he` for Hebrew).
3. Read `data/what-works.md` and answer from it. Quote the measured numbers; never round a 6-point difference up into a law.

What the report is for: the strongest-hooks table says which openings held viewers, the comment-conversion table says which ones produced business, and those are often *not* the same reel. Say so when they differ — a reel with huge reach and no comments is a reach reel, not a winner.

## Job 2 — take a reel apart

1. `python3 tools/reel_research.py "<url>" --lang <spoken language>` — run it in the background, Whisper takes a minute or two per 30s of audio.
2. **Read every contact sheet at full size.** The transcript alone is not enough: small Whisper models mishear names and product terms, and the frames are what verify the words.
3. Write `ANALYSIS.md` next to the output: a beat table (time / what is said / what is shown), the visual style, the structure, and what to take or not take.

Any number the reel states about its own product is an unverified marketing claim. Record it as a claim, and never copy it into a remake without a primary source.

## Things that do not work — do not retry them

- `curl` of a reel page returns Instagram's login wall with no media.
- A headless browser with a spoofed phone user-agent is bot-check circumvention. Don't.
- **Listing a whole profile's reels** (`yt-dlp "instagram.com/<user>/"`) returns 429 through every backoff — that endpoint needs a login. Research runs per reel link, never as a crawl.
- A first `HTTP 429` on a *single* reel is just the shared IP being rate-limited. The script retries through it. Do not conclude the reel is unreachable.
