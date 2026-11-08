"""page.py - the shared HTML shell both tools write their dashboard with.

One self-contained file per page: no server, no CDN, no dependencies. Every
piece of text that came from Instagram (captions, transcripts, uploader names)
goes through esc(), because it is someone else's text landing in your browser.
"""

import html
import pathlib
import re
import webbrowser

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#14171c;--mute:#667085;--line:#e4e7ec;
--acc:#4f46e5;--good:#12805c;--bad:#c4320a;--fresh:#d9a400;--dead:#98a2b3}
@media (prefers-color-scheme:dark){:root{--bg:#0e1116;--card:#171b22;--ink:#e6e9ef;
--mute:#98a2b3;--line:#2a303a;--acc:#8b87ff;--good:#3ccb8f;--bad:#ff7a59;
--fresh:#f5c542;--dead:#5b6475}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 -apple-system,"Segoe UI",Rubik,Arial,sans-serif}
main{max-width:1100px;margin:0 auto;padding:28px 16px 60px}
h1{font-size:26px;margin:0 0 4px}
h2{font-size:17px;margin:0 0 4px}
.sub,.note{color:var(--mute);font-size:13px;margin:0 0 12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;
padding:18px;margin:16px 0;overflow-x:auto}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:18px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}
.kpi b{display:block;font-size:30px;font-variant-numeric:tabular-nums}
.kpi span{color:var(--mute);font-size:13px}
.good,.kpi .good{color:var(--good)}.bad,.kpi .bad{color:var(--bad)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(480px,1fr));gap:0 16px}
@media (max-width:560px){.grid{grid-template-columns:1fr}}
table{border-collapse:collapse;width:100%;font-size:14px}
th{color:var(--mute);font-weight:500;text-align:start;padding:6px 8px;border-bottom:1px solid var(--line)}
td{padding:7px 8px;border-bottom:1px solid var(--line);vertical-align:middle}
td.n{text-align:end;font-variant-numeric:tabular-nums;white-space:nowrap}
tr:last-child td{border-bottom:0}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
.bar{display:inline-block;height:6px;border-radius:3px;background:var(--acc);
opacity:.55;width:var(--w);min-width:2px;margin-inline-start:6px;vertical-align:middle}
.timeline{display:flex;align-items:flex-end;gap:3px;height:170px;padding-top:8px}
.timeline a{flex:1;min-width:4px;border-radius:3px 3px 0 0;background:var(--acc)}
.timeline a.fresh{background:var(--fresh)}.timeline a.dead{background:var(--dead)}
.legend{display:flex;gap:16px;font-size:13px;color:var(--mute);margin-top:10px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-inline-end:6px}
.pat{display:grid;grid-template-columns:minmax(180px,1fr) 2fr;gap:4px 12px;align-items:center;margin:12px 0}
.pat .track{background:var(--line);border-radius:4px;height:22px;position:relative}
.pat .fill{height:100%;border-radius:4px;background:var(--acc);width:var(--w)}
.pat .fill.alt{background:var(--dead)}
.pat .val{position:absolute;inset-inline-start:8px;top:1px;font-size:13px;font-weight:600}
.pat h3{grid-column:1/-1;font-size:14px;margin:6px 0 0}
p,li,td,h1,.caption{unicode-bidi:plaintext}  /* Hebrew and English mix */
ul{margin:6px 0;padding-inline-start:20px}
.sheet{max-width:100%;max-height:560px;border-radius:8px;border:1px solid var(--line);display:block}
.caption{white-space:pre-wrap;background:var(--bg);border-radius:8px;padding:12px}
.warn{border-inline-start:3px solid var(--fresh);padding-inline-start:10px}
.t{color:var(--mute);font-variant-numeric:tabular-nums;white-space:nowrap}
"""


def esc(s):
    return html.escape("" if s is None else str(s))


def num(v):
    if isinstance(v, bool) or v is None or v == "":
        return esc(v)
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, float):
        return f"{v:,.1f}"
    return esc(v)


def md_inline(line):
    """**bold** only - enough for the report's own generated lines."""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc(line))


def table(rows, cols, headers, bar=None, link="hook"):
    """cols/headers like the markdown table; `bar` = column that gets a mini bar."""
    top = max([r.get(bar) or 0 for r in rows] or [1]) or 1
    out = ["<table><tr>" + "".join(f"<th>{esc(h)}</th>" for h in headers) + "</tr>"]
    for r in rows:
        cells = []
        for c in cols:
            v = r.get(c, "")
            if c == link and r.get("permalink"):
                cells.append(f"<td><a href='{esc(r['permalink'])}' target='_blank' "
                             f"rel='noopener'>{esc(v)}</a></td>")
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                b = (f"<span class='bar' style='--w:{60 * v / top:.0f}px'></span>"
                     if c == bar else "")
                cells.append(f"<td class='n'>{num(v)}{b}</td>")
            else:
                cells.append(f"<td>{esc(v)}</td>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    return "".join(out) + "</table>"


def card(title, inner, note=""):
    n = f"<p class='note'>{esc(note)}</p>" if note else ""
    return f"<section class='card'><h2>{esc(title)}</h2>{n}{inner}</section>"


def write(path, title, body, lang="en", open_it=True):
    d = "rtl" if lang == "he" else "ltr"
    p = pathlib.Path(path)
    p.write_text(
        f"<!doctype html><html lang='{lang}' dir='{d}'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{esc(title)}</title><style>{CSS}</style></head>"
        f"<body><main>{body}</main></body></html>", encoding="utf-8")
    if open_it:
        webbrowser.open(p.resolve().as_uri())  # ponytail: silently no-ops headless
    return p
