#!/usr/bin/env python3
"""reel_research.py - the mechanical half of the Research step.

Give it one or more Instagram reel URLs. For each reel it produces, in its own
folder under research/:

    target.mp4          the video
    meta.json           uploader, duration, likes, comments, caption
    facts.md            those numbers in a readable table
    audio.mp3           mono 16k audio
    audio.srt/.txt      Whisper transcript with timestamps
    sheet0..N.jpg       contact sheets, 6 frames each, one frame every 3s
    hooksheet.jpg       the first 6 seconds at 0.8s intervals

It deliberately stops there. Reading the sheets and naming the pattern is
Claude's job, not a script's - that is the part with judgement in it.

Usage:
    python3 tools/reel_research.py <reel-url> [<reel-url> ...] [--lang he]

Requires: yt-dlp, ffmpeg, whisper (openai-whisper).
    pip install -q yt-dlp openai-whisper
"""

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys

FRAME_EVERY = 3.0        # seconds between contact-sheet frames
PER_SHEET = 6            # frames per contact sheet (3 wide x 2 tall)
HOOK_STEP = 0.8          # seconds between hook frames
HOOK_COUNT = 8

# Instagram rate-limits the shared cloud egress IP hard. A first-try 429 is
# normal and means nothing: these flags retry through it.
YTDLP_RETRY = [
    "--retries", "8", "--extractor-retries", "8",
    "--retry-sleep", "exp=15:120", "--sleep-requests", "4",
]


def run(cmd, **kw):
    try:
        return subprocess.run(cmd, check=True, capture_output=True, text=True,
                              **kw)
    except subprocess.CalledProcessError as e:
        tail = "\n".join((e.stderr or "").strip().splitlines()[-4:])
        sys.exit(f"\n{cmd[0]} failed:\n{tail}\n")


def need(tool, install):
    if shutil.which(tool) is None:
        sys.exit(f"missing {tool!r} - install it with:  {install}")


def shortcode(url):
    m = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else re.sub(r"\W+", "_", url)[-16:]


def download(url, out):
    print(f"  downloading (a first 429 is normal, it retries) ...")
    # One request for both the video and its metadata. Instagram rate-limits
    # per request, so a second call just for the JSON doubles the odds of a
    # 429 that outlasts every retry.
    run(["yt-dlp", "--no-warnings", *YTDLP_RETRY, "--write-info-json",
         "-o", str(out / "target.%(ext)s"), url])
    (out / "target.info.json").replace(out / "meta.json")


def probe(mp4):
    r = run(["ffprobe", "-v", "error", "-show_entries",
             "format=duration", "-show_entries",
             "stream=width,height,r_frame_rate", "-of", "json", str(mp4)])
    d = json.loads(r.stdout)
    v = next(s for s in d["streams"] if "width" in s)
    return float(d["format"]["duration"]), v["width"], v["height"], v["r_frame_rate"]


def write_facts(out, meta, dur, w, h, fps, url):
    g = meta.get
    lines = [
        f"# Source reel facts - {shortcode(url)}", "",
        f"- URL: {url}",
        f"- Uploader: **{g('uploader') or '?'}** (`@{g('channel') or '?'}`)",
        f"- Posted: {g('upload_date') or '?'}",
        f"- Duration: **{dur:.1f}s** - {w}x{h}, {fps} fps",
        f"- Likes: {g('like_count') if g('like_count') is not None else '?'}",
        f"- Comments: {g('comment_count') if g('comment_count') is not None else '?'}",
    ]
    likes, comments = g("like_count"), g("comment_count")
    if likes and comments:
        lines.append(
            f"- **Comments / likes ratio: {comments / likes:.2f}x** "
            "(above ~1.0 means a comment-gate CTA is carrying the engagement)")
    lines += ["", "## Caption", "", "> " +
              (g("description") or "").replace("\n", "\n> "), "",
              "## Claims to verify", "",
              "Every number this reel states about its own product is the "
              "creator's unverified marketing claim. Do not copy any of them "
              "into a remake without a primary source of your own.", ""]
    (out / "facts.md").write_text("\n".join(lines), encoding="utf-8")


def frames(out, mp4, dur):
    fdir = out / "frames"
    fdir.mkdir(exist_ok=True)
    times = []
    t = 1.2
    while t < dur:
        times.append(round(t, 2))
        t += FRAME_EVERY
    shots = []
    for i, t in enumerate(times):
        p = fdir / f"f{i:02d}_t{t}.jpg"
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", str(mp4),
             "-frames:v", "1", "-vf", "scale=360:-1", str(p)])
        shots.append((t, p))
    sheets = []
    for n, start in enumerate(range(0, len(shots), PER_SHEET)):
        group = shots[start:start + PER_SHEET]
        if len(group) < 2:
            break
        sheets.append((xstack([p for _, p in group], out / f"sheet{n}.jpg"),
                       [t for t, _ in group]))
    return sheets


def hook(out, mp4, dur):
    hdir = out / "hook"
    hdir.mkdir(exist_ok=True)
    times = [round(0.3 + i * HOOK_STEP, 2) for i in range(HOOK_COUNT)]
    times = [t for t in times if t < dur]
    paths = []
    for t in times:
        p = hdir / f"h_{t}.jpg"
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", str(mp4),
             "-frames:v", "1", "-vf", "scale=380:-1", str(p)])
        paths.append(p)
    return xstack(paths, out / "hooksheet.jpg"), times


def xstack(paths, dest):
    """Tile images into one sheet, as close to square as it gets."""
    n = len(paths)
    cols = 4 if n > 6 else 3
    rows = (n + cols - 1) // cols
    if n < cols:          # single short row
        cols, rows = n, 1
    layout, idx = [], 0
    for r in range(rows):
        for c in range(cols):
            if idx >= n:
                break
            x = "0" if c == 0 else "+".join(f"w{k}" for k in range(c))
            y = "0" if r == 0 else f"h{(r - 1) * cols}"
            layout.append(f"{x}_{y}")
            idx += 1
    ins = []
    for p in paths:
        ins += ["-i", str(p)]
    chain = "".join(f"[{i}]" for i in range(n))
    run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex",
         f"{chain}xstack=inputs={n}:layout={'|'.join(layout)}", str(dest)])
    return dest


def transcribe(out, mp4, lang):
    mp3 = out / "audio.mp3"
    run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-vn", "-ac", "1",
         "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "64k", str(mp3)])
    print(f"  transcribing ({lang}) - a minute or two per 30s of audio ...")
    run(["whisper", str(mp3), "--language", lang, "--model", "small",
         "--word_timestamps", "True", "--output_format", "all",
         "--output_dir", str(out)])
    return out / "audio.txt"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--lang", default="en",
                    help="spoken language of the reel (he, en, ...)")
    ap.add_argument("--root", default="research")
    a = ap.parse_args()

    need("yt-dlp", "pip install -q yt-dlp")
    need("ffmpeg", "apt-get install -y ffmpeg")
    need("whisper", "pip install -q openai-whisper")

    for url in a.urls:
        out = pathlib.Path(a.root) / shortcode(url)
        out.mkdir(parents=True, exist_ok=True)
        print(f"\n== {url}  ->  {out}/")

        mp4 = out / "target.mp4"
        meta_path = out / "meta.json"
        if not (mp4.exists() and meta_path.exists()
                and meta_path.stat().st_size > 0):
            download(url, out)
        meta = json.loads((out / "meta.json").read_text())
        dur, w, h, fps = probe(mp4)
        write_facts(out, meta, dur, w, h, fps, url)
        sheets = frames(out, mp4, dur)
        hsheet, htimes = hook(out, mp4, dur)
        txt = transcribe(out, mp4, a.lang)

        print(f"\n  {out}/facts.md         {meta.get('uploader')}, "
              f"{dur:.1f}s, {meta.get('like_count')} likes / "
              f"{meta.get('comment_count')} comments")
        print(f"  {out}/{hsheet.name}      first {htimes[-1]}s at "
              f"{HOOK_STEP}s steps")
        for p, times in sheets:
            print(f"  {out}/{p.name}        t = "
                  f"{', '.join(str(t) for t in times)}")
        print(f"  {txt}        transcript\n")
        print("  Next: read every sheet at full size, then write ANALYSIS.md "
              "(beat table, style, what to take / not take).")


if __name__ == "__main__":
    main()
