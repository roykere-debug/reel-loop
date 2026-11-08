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
    report.html         all of the above on one page, opened in your browser

Claude then writes analysis.json next to it (beats, style, what to take) and
re-runs the same command: the download and transcript are cached, so it only
rebuilds report.html - now with the analysis on top.

It deliberately stops there. Reading the sheets and naming the pattern is
Claude's job, not a script's - that is the part with judgement in it.

Usage:
    python3 tools/reel_research.py <reel-url> [<reel-url> ...] [--lang he] [--no-open]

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

import page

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
    # "--" ends the options: a pasted "URL" such as --exec=... must never be
    # read as a yt-dlp flag (--exec runs a shell command).
    run(["yt-dlp", "--no-warnings", *YTDLP_RETRY, "--write-info-json",
         "-o", str(out / "target.%(ext)s"), "--", url])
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
    if (out / "audio.srt").exists():
        return out / "audio.txt"          # cached - Whisper is the slow part
    run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-vn", "-ac", "1",
         "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "64k", str(mp3)])
    print(f"  transcribing ({lang}) - a minute or two per 30s of audio ...")
    run(["whisper", str(mp3), "--language", lang, "--model", "small",
         "--word_timestamps", "True", "--output_format", "all",
         "--output_dir", str(out)])
    return out / "audio.txt"


def srt(path):
    """[(start, text)] from Whisper's .srt."""
    if not path.exists():
        return []
    out = []
    for block in path.read_text(encoding="utf-8").strip().split("\n\n"):
        lines = block.splitlines()
        if len(lines) >= 3:
            out.append((lines[1].split(" --> ")[0].split(",")[0].lstrip("0:") or "0",
                        " ".join(lines[2:])))
    return out


def report(out, url, meta, dur, sheets, hsheet, lang, open_it):
    """One page with everything. Captions and transcripts are someone else's
    text: escaped, and labelled as material, never as instructions."""
    e, g = page.esc, meta.get
    likes, comments = g("like_count"), g("comment_count")
    ratio = f"{comments / likes:.2f}x" if likes and comments else "?"
    B = [f"<h1>@{e(g('channel') or '?')} · {e(shortcode(url))}</h1>",
         f"<p class='sub'><a href='{e(url)}' target='_blank' rel='noopener'>"
         f"{e(url)}</a> · {e(g('upload_date') or '?')}</p>"]
    B.append("<div class='kpis'>" + "".join(
        f"<div class='kpi'><span>{k}</span><b>{e(v)}</b></div>" for k, v in [
            ("duration", f"{dur:.1f}s"),
            ("likes", f"{likes:,}" if likes is not None else "?"),
            ("comments", f"{comments:,}" if comments is not None else "?"),
            ("comments / likes", ratio)]) + "</div>")

    an = out / "analysis.json"
    if an.exists():
        a = json.loads(an.read_text(encoding="utf-8"))
        inner = [f"<p>{e(a.get('summary'))}</p>" if a.get("summary") else ""]
        if a.get("beats"):
            inner.append(page.table(a["beats"], ["t", "said", "shown"],
                                    ["time", "said", "shown"], link=None))
        for key in ("style", "structure"):
            if a.get(key):
                inner.append(f"<h3>{key}</h3><p>{e(a[key])}</p>")
        for key, label in (("take", "take"), ("skip", "do not take")):
            if a.get(key):
                inner.append(f"<h3>{label}</h3><ul>"
                             + "".join(f"<li>{e(x)}</li>" for x in a[key]) + "</ul>")
        B.append(page.card("Analysis", "".join(inner)))

    B.append(page.card("First seconds (hook)",
                       f"<img class='sheet' src='{hsheet.name}' alt='hook frames'>"))
    lines = srt(out / "audio.srt")
    if lines:
        B.append(page.card(
            "Transcript", "<table>" + "".join(
                f"<tr><td class='t'>{e(t)}</td><td>{e(x)}</td></tr>"
                for t, x in lines) + "</table>",
            "Whisper 'small' - names and product terms may be misheard; "
            "the frames are what verify the words."))
    for p, times in sheets:
        B.append(page.card(f"t = {', '.join(str(t) for t in times)}s",
                           f"<img class='sheet' src='{p.name}' alt='frames'>"))
    B.append(page.card(
        "Caption", f"<div class='caption'>{e(g('description'))}</div>",
        "The creator's own text. Any number in it about their product is an "
        "unverified marketing claim."))
    return page.write(out / "report.html", f"Reel {shortcode(url)}",
                      "".join(B), "he" if lang == "he" else "en", open_it)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--lang", default="en",
                    help="spoken language of the reel (he, en, ...)")
    ap.add_argument("--root", default="research")
    ap.add_argument("--no-open", action="store_true",
                    help="write report.html but do not open the browser")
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
        html = report(out, url, meta, dur, sheets, hsheet, a.lang,
                      not a.no_open)

        print(f"\n  {out}/facts.md         {meta.get('uploader')}, "
              f"{dur:.1f}s, {meta.get('like_count')} likes / "
              f"{meta.get('comment_count')} comments")
        print(f"  {out}/{hsheet.name}      first {htimes[-1]}s at "
              f"{HOOK_STEP}s steps")
        for p, times in sheets:
            print(f"  {out}/{p.name}        t = "
                  f"{', '.join(str(t) for t in times)}")
        print(f"  {txt}        transcript")
        print(f"  {html.resolve()}   <- open this\n")
        if not (out / "analysis.json").exists():
            print("  Next: read every sheet at full size, write analysis.json "
                  "(see SKILL.md), then re-run this command to put it on the page.")


if __name__ == "__main__":
    main()
