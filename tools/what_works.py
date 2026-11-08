#!/usr/bin/env python3
"""what_works.py - the learning loop.

Reads the per-reel metrics Instagram reports for your own account and writes
data/what-works.md: the ranked tables and the measurable patterns to read
BEFORE writing your next script.

It reports only what the numbers support. It does not guess why a reel worked -
that is a judgement call, and it belongs to whoever reads the output.

Input  (data/reels-insights.json): a list of objects with
    shortcode, ts (YYYY-MM-DD), caption, permalink, views, reach, saved,
    likes, comments, shares, total_interactions,
    ig_reels_avg_watch_time (ms), reels_skip_rate (%)
Refresh it from the Instagram Graph API - see docs/fetching-data.md.

Usage:
    python3 tools/what_works.py [--data data/reels-insights.json]
                                [--out data/what-works.md]
                                [--min-age-days 7] [--today YYYY-MM-DD]
                                [--snapshot] [--lang he] [--no-open]
    python3 tools/what_works.py --demo     # try it on the sample data

Writes two files: data/what-works.html - the dashboard, opened in your browser -
and data/what-works.md, the same numbers as plain text for Claude to read.

--snapshot also saves data/history/<date>.json and adds a "what changed since
the last run" section: how the reels posted since then are doing, and which
way the medians moved. That section is what makes this a loop rather than a
snapshot, so the weekly run always passes it.
"""

import argparse
import datetime as dt
import glob
import io
import json
import os
import re
import statistics
import sys
import tempfile

import page

# A reel younger than this is still being distributed; its totals are not yet
# comparable with a settled one, so it is listed but kept out of the patterns.
MIN_AGE_DAYS = 7
# Reach far below the median means the post never got distribution at all
# (a duplicate, a failed upload). Averaging those in would hide real signal.
DEAD_REACH_FRACTION = 0.25

# Caption cues, per language. These decide which patterns the report can
# test for, so edit them to match how you actually write. A cue list that
# does not fit your captions produces groups that are too small to report,
# which the output says plainly rather than guessing.
CUES = {
    "en": {
        "comment": r"comment|dm me|send me|drop a",
        "question": r"\?",
        "pain": (r"still |tired of|sick of|stop |hate |struggling|"
                 r"can.t get|wish i|annoying|waste"),
    },
    "he": {
        "comment": r"תגיבו|תגבי|תשלחו|כתבו",
        "question": r"\?",
        "pain": (r"נמאס|מתעצבנים|תפסיקו|חסר ל|עדיין|חלאס|מודה באשמה|הלוואי|"
                 r"שוב פעם|לא מצליחים|מתביישים|אל תשתמשו"),
    },
}


def load(path):
    return json.load(io.open(path, encoding="utf-8"))


def enrich(rows, today, cues):
    out = []
    for r in rows:
        v = r.get("views") or 0
        d = dict(r)
        d["age_days"] = (today - dt.date.fromisoformat(r["ts"])).days
        d["watch_s"] = round((r.get("ig_reels_avg_watch_time") or 0) / 1000, 1)
        d["comments_per_1k"] = round(1000 * (r.get("comments") or 0) / v, 1) if v else 0.0
        d["saves_per_1k"] = round(1000 * (r.get("saved") or 0) / v, 1) if v else 0.0
        d["shares_per_1k"] = round(1000 * (r.get("shares") or 0) / v, 1) if v else 0.0
        # Instagram pads some captions with invisible bidi marks and tabs.
        cap = re.sub(r"[\u200e\u200f\u2066-\u2069\t]", "", r.get("caption") or "")
        head = cap.strip().split("\n")[0] or "—"
        d["hook"] = head[:58] + ("…" if len(head) > 58 else "")
        d["has_comment_cue"] = bool(cues["comment"].search(r.get("caption") or ""))
        d["has_question"] = bool(cues["question"].search(head))
        d["has_pain_cue"] = bool(cues["pain"].search(head))
        out.append(d)
    return out


def split(rows, min_age_days):
    """Settled reels drive the patterns; the rest are reported separately."""
    med_reach = statistics.median([r.get("reach") or 0 for r in rows]) or 1
    floor = med_reach * DEAD_REACH_FRACTION
    settled, fresh, dead = [], [], []
    for r in rows:
        if r["age_days"] < min_age_days:
            fresh.append(r)          # too young to judge either way
        elif (r.get("reach") or 0) < floor:
            dead.append(r)
        else:
            settled.append(r)
    return settled, fresh, dead, floor


def table(rows, cols, headers):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    return out


def group(rows, pred):
    yes = [r for r in rows if pred(r)]
    no = [r for r in rows if not pred(r)]
    return yes, no


def compare(rows, pred, metric, label_yes, label_no):
    """Median of `metric` with and without a caption trait. Returns None when
    either side is too small to say anything."""
    yes, no = group(rows, pred)
    if len(yes) < 4 or len(no) < 4:
        return None
    my, mn = statistics.median([r[metric] for r in yes]), statistics.median([r[metric] for r in no])
    return {"yes_n": len(yes), "no_n": len(no), "yes": round(my, 1),
            "no": round(mn, 1), "label_yes": label_yes, "label_no": label_no}


# ---------------------------------------------------------------- strings --
# The report is written in the language given by --lang. Add a dict here to
# support another one; every key must be present.
STRINGS = {
    "en": {
        "title": "What works on my Instagram",
        "generated": ('Generated by `tools/what_works.py` from `{data}` on {date}. '
                      "**Do not edit by hand** — re-run it."),
        "counts": ("{settled} settled reels (older than {days} days), "
                   "{fresh} fresh, {dead} that got no distribution."),
        "baseline": ("**Baseline:** {views:,.0f} views · {skip:.1f}% skip · "
                     "{cpk:.1f} comments per 1,000 views."),
        "changed": "What changed",
        "since": "Since the previous run ({date}):",
        "new_one": "**One new reel:**",
        "new_many": "**{n} new reels:**",
        "new_row": "- {hook} — {views:,} views, {skip}% skip, {cpk} comments/1K",
        "grew": "**Grew the most since:**",
        "grew_row": "- {hook} — +{d:,} views",
        "medians": "**Medians:**",
        "median_row": "- {label}: {before:,.1f} → {after:,.1f} ({dir}, {verdict})",
        "m_views": "median views", "m_skip": "median skip %",
        "m_cpk": "median comments/1K",
        "up": "up", "down": "down", "good": "good", "bad": "less good",
        "top10": "Top 10 by views",
        "best_hooks": "Strongest hooks (lowest skip rate)",
        "best_hooks_note": "Skip rate = the share who scrolled past. "
                           "Lower means the opening held them.",
        "worst_hooks": "Weakest hooks — do not reuse this phrasing",
        "best_cta": "Best comment conversion (comments per 1,000 views)",
        "best_cta_note": "This is the business metric: how many viewers "
                         "actually wrote the keyword and got the guide.",
        "patterns": "Patterns the numbers support",
        "pattern_row": "- **{what}** — {yes}: **{yv}** (n={yn}) vs {no}: **{nv}** (n={nn}).",
        "pattern_thin": "- **{label}:** not enough reels on both sides to say anything.",
        "pattern_none": "- Not enough data for any pattern yet.",
        "patterns_caveat": ("Small groups. This is a direction, not proof — "
                            "do not treat it as a rule."),
        "fresh": ("Fresh (under {days} days — still being distributed, "
                  "excluded from the patterns)"),
        "dead": "Got no distribution — worth checking",
        "dead_note": ("Reach below {floor:.0f} (a quarter of the median). "
                      "Usually a duplicate, a failed upload, or a post that was "
                      "deleted and re-posted."),
        "watch": "low reach — watch this",
        "abbrev": ("Data-fidelity note: the caption of {codes} is abbreviated in "
                   "the source file. Their numbers are complete and accurate."),
        "h_hook": "opening", "h_date": "date", "h_views": "views",
        "h_skip": "skip %", "h_watch": "watch s", "h_cpk": "comments/1K",
        "h_saves": "saves/1K", "h_comments": "comments", "h_reach": "reach",
        "p_question": "a question opening", "p_statement": "a statement opening",
        "p_pain": "an opening that names a pain", "p_nopain": "an opening without one",
        "p_cue": "caption with a comment keyword", "p_nocue": "caption without one",
        "w_skip": "skip rate (lower is better)",
        "w_cpk": "comments per 1,000 (higher is better)",
        "timeline": "Every reel, oldest to newest (height = views)",
        "l_settled": "settled", "l_fresh": "fresh", "l_dead": "no distribution",
        "vs_prev": "vs last run",
    },
    "he": {
        "title": "מה עובד לי באינסטגרם",
        "generated": ('נוצר אוטומטית ע"י `tools/what_works.py` מתוך `{data}` '
                      "בתאריך {date}. **לא לערוך ביד** — להריץ מחדש."),
        "counts": ("בשלים: {settled} (מעל {days} ימים) · טריים: {fresh} · "
                   "ללא הפצה: {dead}"),
        "baseline": ("**חציון להשוואה:** {views:,.0f} צפיות · {skip:.1f}% נטישה · "
                     "{cpk:.1f} תגובות ל-1,000 צפיות."),
        "changed": "מה השתנה",
        "since": "מאז ההרצה הקודמת ({date}):",
        "new_one": "**ריל חדש אחד:**",
        "new_many": "**{n} רילים חדשים:**",
        "new_row": "- {hook} — {views:,} צפיות, {skip}% נטישה, {cpk} תגובות/1K",
        "grew": "**הכי צמחו מאז:**",
        "grew_row": "- {hook} — ‎+{d:,} צפיות",
        "medians": "**חציונים:**",
        "median_row": "- {label}: {before:,.1f} ← {after:,.1f} ({dir}, {verdict})",
        "m_views": "חציון צפיות", "m_skip": "חציון נטישה %",
        "m_cpk": "חציון תגובות/1K",
        "up": "עלה", "down": "ירד", "good": "טוב", "bad": "פחות טוב",
        "top10": "10 המובילים בצפיות",
        "best_hooks": "ההוקים הכי חזקים (אחוז הנטישה הנמוך ביותר)",
        "best_hooks_note": "אחוז נטישה = כמה אחוז דילגו. נמוך = הפתיחה החזיקה אותם.",
        "worst_hooks": "ההוקים החלשים ביותר — אל תחזור על הניסוח הזה",
        "best_cta": "המרה הכי טובה לתגובות (תגובות ל-1,000 צפיות)",
        "best_cta_note": ("זה המדד העסקי: כמה מהצופים באמת כתבו את מילת הקוד "
                          "וקיבלו מדריך."),
        "patterns": "דפוסים שהמספרים תומכים בהם",
        "pattern_row": "- **{what}** — {yes}: **{yv}** (n={yn}) מול {no}: **{nv}** (n={nn}).",
        "pattern_thin": "- **{label}:** אין מספיק רילים בשתי הקבוצות כדי להגיד משהו.",
        "pattern_none": "- אין עדיין מספיק דאטה לאף דפוס.",
        "patterns_caveat": "קבוצות קטנות. זה כיוון, לא הוכחה — אל תתייחס לזה כחוק.",
        "fresh": "טריים (פחות מ-{days} ימים — עוד מתפזרים, לא נספרים בדפוסים)",
        "dead": "לא קיבלו הפצה — לבדוק מה קרה",
        "dead_note": ("חשיפה מתחת ל-{floor:.0f} (רבע מהחציון). בדרך כלל כפילות, "
                      "העלאה שנכשלה, או פוסט שנמחק ועלה מחדש."),
        "watch": "חשיפה נמוכה — לעקוב",
        "abbrev": ("הערת נאמנות לנתונים: הכיתוב של {codes} מקוצר בקובץ המקור. "
                   "המספרים שלהם מלאים ומדויקים."),
        "h_hook": "פתיחה", "h_date": "תאריך", "h_views": "צפיות",
        "h_skip": "נטישה %", "h_watch": "צפייה שנ'", "h_cpk": "תגובות/1K",
        "h_saves": "שמירות/1K", "h_comments": "תגובות", "h_reach": "חשיפה",
        "p_question": "פתיחה שהיא שאלה", "p_statement": "פתיחה שהיא הצהרה",
        "p_pain": "פתיחה שמנסחת כאב", "p_nopain": "פתיחה בלי כאב",
        "p_cue": "כיתוב עם מילת תגובה", "p_nocue": "כיתוב בלי מילת תגובה",
        "w_skip": "אחוז נטישה (נמוך = טוב)",
        "w_cpk": "תגובות ל-1,000 (גבוה = טוב)",
        "timeline": "כל הרילים, מהישן לחדש (גובה = צפיות)",
        "l_settled": "בשלים", "l_fresh": "טריים", "l_dead": "ללא הפצה",
        "vs_prev": "מול ההרצה הקודמת",
    },
}

HIST_DIR = "data/history"


def save_snapshot(rows, today, medians):
    os.makedirs(HIST_DIR, exist_ok=True)
    path = os.path.join(HIST_DIR, f"{today}.json")
    io.open(path, "w", encoding="utf-8").write(json.dumps(
        {"date": str(today), "medians": medians,
         "reels": {r["shortcode"]: {"views": r["views"],
                                    "reach": r.get("reach"),
                                    "comments": r.get("comments"),
                                    "skip": r["reels_skip_rate"]}
                   for r in rows}},
        ensure_ascii=False, indent=1))
    return path


def previous_snapshot(today):
    files = sorted(f for f in glob.glob(os.path.join(HIST_DIR, "*.json"))
                   if os.path.basename(f) != f"{today}.json")
    if not files:
        return None
    return json.load(io.open(files[-1], encoding="utf-8"))


def changes_since(prev, rows, medians, T):
    """What moved since the previous run. Returns lines, or None on first run."""
    if not prev:
        return None
    before = prev["reels"]
    out = [T["since"].format(date=prev["date"]), ""]

    new = [r for r in rows if r["shortcode"] not in before]
    if new:
        out.append(T["new_one"] if len(new) == 1
                   else T["new_many"].format(n=len(new)))
        out.append("")
        for r in sorted(new, key=lambda r: r["ts"]):
            out.append(T["new_row"].format(
                hook=r["hook"], views=r["views"],
                skip=r["reels_skip_rate"], cpk=r["comments_per_1k"]))
        out.append("")

    grew = []
    for r in rows:
        b = before.get(r["shortcode"])
        if b and r["views"] - (b.get("views") or 0) > 0:
            grew.append((r["views"] - b["views"], r))
    grew.sort(key=lambda x: -x[0])
    if grew[:3]:
        out.append(T["grew"])
        out.append("")
        for d, r in grew[:3]:
            out.append(T["grew_row"].format(hook=r["hook"], d=d))
        out.append("")

    pm = prev.get("medians") or {}
    moves = []
    for key, label_key, good_is_up in [
            ("views", "m_views", True),
            ("skip", "m_skip", False),
            ("comments_per_1k", "m_cpk", True)]:
        if key in pm:
            d = medians[key] - pm[key]
            if abs(d) < 0.05:
                continue
            moves.append(T["median_row"].format(
                label=T[label_key], before=pm[key], after=medians[key],
                dir=T["up"] if d > 0 else T["down"],
                verdict=T["good"] if (d > 0) == good_is_up else T["bad"]))
    if moves:
        out.append(T["medians"])
        out.append("")
        out.extend(moves)
        out.append("")
    return out


def dashboard(T, data, today, min_age, rows, settled, fresh, dead, medians,
              prev, diff_lines, patterns, abbrev):
    """The same report as the markdown, laid out for a person."""
    B = [f"<h1>{page.esc(T['title'])}</h1>",
         f"<p class='sub'>{page.esc(data)} · {today} · "
         + page.esc(T["counts"].format(settled=len(settled), days=min_age,
                                       fresh=len(fresh), dead=len(dead)))
         + "</p>"]

    pm = (prev or {}).get("medians") or {}
    kpis = []
    for key, label, good_is_up, fmt in [("views", "m_views", True, "{:,.0f}"),
                                        ("skip", "m_skip", False, "{:.1f}%"),
                                        ("comments_per_1k", "m_cpk", True, "{:.1f}")]:
        delta = ""
        if key in pm and abs(medians[key] - pm[key]) >= 0.05:
            d = medians[key] - pm[key]
            cls = "good" if (d > 0) == good_is_up else "bad"
            delta = (f"<span class='{cls}'>{'▲' if d > 0 else '▼'} "
                     f"{abs(d):,.1f} {page.esc(T['vs_prev'])}</span>")
        kpis.append(f"<div class='kpi'><span>{page.esc(T[label])}</span>"
                    f"<b>{fmt.format(medians[key])}</b>{delta}</div>")
    B.append("<div class='kpis'>" + "".join(kpis) + "</div>")

    if diff_lines and any(diff_lines[1:]):  # skip a run where nothing moved
        items, out = [], []
        for ln in diff_lines + [""]:
            if ln.startswith("- "):
                items.append(f"<li>{page.md_inline(ln[2:])}</li>")
                continue
            if items:
                out.append("<ul>" + "".join(items) + "</ul>")
                items = []
            if ln:
                out.append(f"<p>{page.md_inline(ln)}</p>")
        B.append(page.card(T["changed"], "".join(out)))

    dead_ids, fresh_ids = {id(r) for r in dead}, {id(r) for r in fresh}
    top = max(r["views"] for r in rows) or 1
    bars = []
    for r in sorted(rows, key=lambda r: r["ts"]):
        cls = "dead" if id(r) in dead_ids else "fresh" if id(r) in fresh_ids else ""
        tip = f"{r['ts']} · {r['views']:,} · {r['reels_skip_rate']}% · {r['hook']}"
        bars.append(f"<a class='{cls}' href='{page.esc(r.get('permalink') or '#')}' "
                    f"target='_blank' rel='noopener' title='{page.esc(tip)}' "
                    f"style='height:{max(2, 100 * r['views'] / top):.1f}%'></a>")
    legend = "".join(f"<span><i style='background:var(--{v})'></i>{page.esc(T[k])}</span>"
                     for k, v in [("l_settled", "acc"), ("l_fresh", "fresh"),
                                  ("l_dead", "dead")])
    B.append(page.card(T["timeline"], f"<div class='timeline'>{''.join(bars)}</div>"
                       f"<div class='legend'>{legend}</div>"))

    B.append(page.card(T["top10"], page.table(
        settled[:10], ["hook", "ts", "views", "reels_skip_rate", "watch_s",
                       "comments_per_1k", "saves_per_1k"],
        [T["h_hook"], T["h_date"], T["h_views"], T["h_skip"], T["h_watch"],
         T["h_cpk"], T["h_saves"]], bar="views")))

    B.append("<div class='grid'>")
    B.append(page.card(T["best_hooks"], page.table(
        sorted(settled, key=lambda r: r["reels_skip_rate"])[:8],
        ["hook", "reels_skip_rate", "views"],
        [T["h_hook"], T["h_skip"], T["h_views"]]), T["best_hooks_note"]))
    B.append(page.card(T["worst_hooks"], page.table(
        sorted(settled, key=lambda r: -r["reels_skip_rate"])[:6],
        ["hook", "reels_skip_rate", "views"],
        [T["h_hook"], T["h_skip"], T["h_views"]])))
    B.append("</div>")

    B.append(page.card(T["best_cta"], page.table(
        sorted(settled, key=lambda r: -r["comments_per_1k"])[:8],
        ["hook", "comments_per_1k", "comments", "views", "reels_skip_rate"],
        [T["h_hook"], T["h_cpk"], T["h_comments"], T["h_views"], T["h_skip"]],
        bar="comments_per_1k"), T["best_cta_note"]))

    P = []
    for what, label, c, lower_better in patterns:
        if not c:
            P.append(f"<p class='note'>{page.md_inline(T['pattern_thin'].format(label=label)[2:])}</p>")
            continue
        hi = max(c["yes"], c["no"]) or 1
        P.append(f"<div class='pat'><h3>{page.esc(what)}</h3>")
        for side, alt in [("yes", ""), ("no", " alt")]:
            v = c[side]
            win = (v == min(c["yes"], c["no"])) if lower_better else (v == hi)
            P.append(f"<span>{page.esc(c['label_' + side])} "
                     f"<span class='note'>n={c[side + '_n']}</span></span>"
                     f"<div class='track'><div class='fill{alt}' "
                     f"style='--w:{100 * v / hi:.0f}%'></div>"
                     f"<span class='val'>{v}{' ✓' if win else ''}</span></div>")
        P.append("</div>")
    P.append(f"<p class='note warn'>{page.esc(T['patterns_caveat'])}</p>")
    B.append(page.card(T["patterns"], "".join(P)))

    if fresh:
        B.append(page.card(T["fresh"].format(days=min_age), page.table(
            sorted(fresh, key=lambda r: r["ts"]),
            ["hook", "ts", "views", "reach", "reels_skip_rate", "flag"],
            [T["h_hook"], T["h_date"], T["h_views"], T["h_reach"], T["h_skip"], ""])))
    if dead:
        floor = statistics.median([r.get("reach") or 0 for r in rows]) * DEAD_REACH_FRACTION
        B.append(page.card(T["dead"], page.table(
            sorted(dead, key=lambda r: r["ts"]), ["hook", "ts", "views", "reach"],
            [T["h_hook"], T["h_date"], T["h_views"], T["h_reach"]]),
            T["dead_note"].format(floor=floor)))
    if abbrev:
        B.append(f"<p class='note'>{page.esc(T['abbrev'].format(codes=', '.join(abbrev)))}</p>")
    return "".join(B)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/reels-insights.json")
    ap.add_argument("--out", default="data/what-works.md")
    ap.add_argument("--min-age-days", type=int, default=MIN_AGE_DAYS)
    ap.add_argument("--today", default=None)
    ap.add_argument("--snapshot", action="store_true",
                    help="save data/history/<date>.json and report what changed")
    ap.add_argument("--lang", default="en", choices=sorted(STRINGS),
                    help="language of the report and of the caption cues")
    ap.add_argument("--no-open", action="store_true",
                    help="write the dashboard but do not open the browser")
    ap.add_argument("--demo", action="store_true",
                    help="run on the bundled sample data, output to a temp folder")
    a = ap.parse_args()

    if a.demo:
        a.data = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "..", "data", "reels-insights.sample.json")
        a.out = os.path.join(tempfile.gettempdir(), "reel-loop-demo.md")
        a.snapshot = False
    if not os.path.exists(a.data):
        sys.exit(f"no data at {a.data} yet.\n"
                 "  try it first:   python3 tools/what_works.py --demo\n"
                 "  then fill it:   see docs/fetching-data.md")

    T = STRINGS[a.lang]
    cues = {k: re.compile(v) for k, v in CUES[a.lang].items()}

    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    min_age = a.min_age_days

    rows = enrich(load(a.data), today, cues)
    settled, fresh, dead, floor = split(rows, min_age)
    settled.sort(key=lambda r: -r["views"])

    med_views = statistics.median([r["views"] for r in settled])
    med_skip = statistics.median([r["reels_skip_rate"] for r in settled])
    med_cpk = statistics.median([r["comments_per_1k"] for r in settled])
    medians = {"views": med_views, "skip": med_skip, "comments_per_1k": med_cpk}

    diff_lines, prev = None, None
    if a.snapshot:
        prev = previous_snapshot(today)
        diff_lines = changes_since(prev, rows, medians, T)

    L = []
    A = L.append
    A(f"# {T['title']}")
    A("")
    A(T["generated"].format(data=a.data, date=today))
    A("")
    A(T["counts"].format(settled=len(settled), days=min_age,
                         fresh=len(fresh), dead=len(dead)))
    A("")
    A(T["baseline"].format(views=med_views, skip=med_skip, cpk=med_cpk))
    A("")

    if diff_lines:
        A(f"## {T['changed']}")
        A("")
        L.extend(diff_lines)

    A(f"## {T['top10']}")
    A("")
    L.extend(table(settled[:10],
                   ["hook", "ts", "views", "reels_skip_rate", "watch_s",
                    "comments_per_1k", "saves_per_1k"],
                   [T["h_hook"], T["h_date"], T["h_views"], T["h_skip"],
                    T["h_watch"], T["h_cpk"], T["h_saves"]]))
    A("")

    A(f"## {T['best_hooks']}")
    A("")
    A(T["best_hooks_note"])
    A("")
    L.extend(table(sorted(settled, key=lambda r: r["reels_skip_rate"])[:8],
                   ["hook", "reels_skip_rate", "views", "watch_s"],
                   [T["h_hook"], T["h_skip"], T["h_views"], T["h_watch"]]))
    A("")

    A(f"## {T['worst_hooks']}")
    A("")
    L.extend(table(sorted(settled, key=lambda r: -r["reels_skip_rate"])[:6],
                   ["hook", "reels_skip_rate", "views", "watch_s"],
                   [T["h_hook"], T["h_skip"], T["h_views"], T["h_watch"]]))
    A("")

    A(f"## {T['best_cta']}")
    A("")
    A(T["best_cta_note"])
    A("")
    L.extend(table(sorted(settled, key=lambda r: -r["comments_per_1k"])[:8],
                   ["hook", "comments_per_1k", "comments", "views",
                    "reels_skip_rate"],
                   [T["h_hook"], T["h_cpk"], T["h_comments"], T["h_views"],
                    T["h_skip"]]))
    A("")

    A(f"## {T['patterns']}")
    A("")
    checks = [
        (lambda r: r["has_question"], "reels_skip_rate",
         "p_question", "p_statement", "w_skip"),
        (lambda r: r["has_pain_cue"], "reels_skip_rate",
         "p_pain", "p_nopain", "w_skip"),
        (lambda r: r["has_comment_cue"], "comments_per_1k",
         "p_cue", "p_nocue", "w_cpk"),
    ]
    any_found = False
    patterns = []
    for pred, metric, ly, ln, what in checks:
        c = compare(settled, pred, metric, T[ly], T[ln])
        patterns.append((T[what], T[ly], c, metric == "reels_skip_rate"))
        if not c:
            A(T["pattern_thin"].format(label=T[ly]))
            continue
        any_found = True
        A(T["pattern_row"].format(what=T[what], yes=c["label_yes"],
                                  yv=c["yes"], yn=c["yes_n"],
                                  no=c["label_no"], nv=c["no"], nn=c["no_n"]))
    if not any_found:
        A(T["pattern_none"])
    A("")
    A(T["patterns_caveat"])
    A("")

    if fresh:
        A(f"## {T['fresh'].format(days=min_age)}")
        A("")
        for r in fresh:
            r["flag"] = T["watch"] if (r.get("reach") or 0) < floor else ""
        L.extend(table(sorted(fresh, key=lambda r: r["ts"]),
                       ["hook", "ts", "views", "reach", "reels_skip_rate",
                        "flag"],
                       [T["h_hook"], T["h_date"], T["h_views"], T["h_reach"],
                        T["h_skip"], ""]))
        A("")

    if dead:
        A(f"## {T['dead']}")
        A("")
        A(T["dead_note"].format(floor=floor))
        A("")
        L.extend(table(sorted(dead, key=lambda r: r["ts"]),
                       ["hook", "ts", "views", "reach"],
                       [T["h_hook"], T["h_date"], T["h_views"], T["h_reach"]]))
        A("")

    abbrev = [r["shortcode"] for r in rows if r.get("caption_abbreviated")]
    if abbrev:
        A("---")
        A("")
        A(T["abbrev"].format(codes=", ".join(abbrev)))

    io.open(a.out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    html_out = page.write(
        os.path.splitext(a.out)[0] + ".html", T["title"],
        dashboard(T, a.data, today, min_age, rows, settled, fresh, dead,
                  medians, prev, diff_lines, patterns, abbrev),
        a.lang, open_it=not a.no_open)
    print(f"dashboard: {html_out.resolve()}")
    print(f"wrote {a.out}")
    if a.snapshot:
        print(f"  snapshot: {save_snapshot(rows, today, medians)}"
              + ("" if diff_lines else "  (first run - nothing to compare yet)"))
    print(f"  {len(settled)} settled, {len(fresh)} fresh, {len(dead)} no-distribution")
    print(f"  median: {med_views:,.0f} views, {med_skip:.1f}% skip, "
          f"{med_cpk:.1f} comments/1k")


if __name__ == "__main__":
    main()
