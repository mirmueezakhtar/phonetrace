"""One self-contained dashboard page: a left category menu, searchable tables and photo
galleries. Phone data is untrusted, so every value is HTML-escaped."""
from collections import Counter
from html import escape as e
from urllib.parse import quote

ROWS, PICTURES, FILES = 2000, 500, 5000

# category key -> (menu label, icon, [table names it shows])
CATEGORIES = [
    ("overview", "Overview", "\U0001F4F1", []),
    ("photos", "Photos & videos", "\U0001F5BC\uFE0F", []),
    ("deleted", "Deleted & recovered", "\U0001F5D1\uFE0F", ["deleted_records", "whatsapp_missing", "trash", "previews"]),
    ("messages", "Messages", "\U0001F4AC", ["messages"]),
    ("whatsapp", "WhatsApp", "\U0001F4F2", []),
    ("calls", "Calls", "\U0001F4DE", ["calls"]),
    ("contacts", "Contacts", "\U0001F464", ["contacts"]),
    ("web", "Web history", "\U0001F310", ["web_history"]),
    ("calendar", "Calendar", "\U0001F4C5", ["calendar"]),
    ("timeline", "Timeline", "\u23F1\uFE0F", ["timeline"]),
    ("apps", "Apps", "\U0001F4E6", ["apps"]),
    ("flagged", "Flagged files", "\U0001F6A9", ["flagged_files"]),
    ("files", "All files", "\U0001F4C1", []),
]

CSS = """
*{box-sizing:border-box}
:root{color-scheme:light dark;--line:#8884;--soft:#8882;--accent:#0b7a75;--bg:Canvas;--fg:CanvasText}
body{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:var(--fg)}
#wrap{display:flex;min-height:100vh}
#side{width:230px;flex:none;border-right:1px solid var(--line);padding:16px 10px;position:sticky;top:0;height:100vh;overflow:auto}
#side h1{font-size:18px;margin:0 6px 2px}
#side .case{font-size:12px;opacity:.6;margin:0 6px 14px;word-break:break-all}
.nav{display:block;width:100%;text-align:left;border:0;background:none;color:inherit;font:inherit;
  padding:8px 10px;border-radius:8px;cursor:pointer;display:flex;justify-content:space-between;gap:8px}
.nav:hover{background:var(--soft)}
.nav.on{background:var(--accent);color:#fff}
.nav .n{opacity:.7;font-size:12px}
.nav.on .n{opacity:.9}
#main{flex:1;min-width:0;padding:22px 26px;max-width:1100px}
h2{margin:0 0 14px;font-size:22px}
h3{margin:26px 0 8px;font-size:16px;border-bottom:2px solid var(--accent);padding-bottom:4px}
#search{width:100%;padding:10px 12px;font:inherit;border:1px solid var(--line);border-radius:8px;margin-bottom:6px}
#hint{font-size:13px;opacity:.6;min-height:18px;margin-bottom:10px}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:8px 18px;margin:10px 0 20px}
.facts div b{display:block;opacity:.6;font-size:12px;font-weight:600}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:10px 0}
.card{background:var(--soft);border-radius:10px;padding:14px}
.card .big{font-size:26px;font-weight:600}.card .lbl{font-size:12px;opacity:.6}
.wrap{overflow:auto;max-height:70vh;border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%}
th{position:sticky;top:0;background:var(--bg);text-align:left;font-size:13px}
td,th{padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere;min-width:80px}
td{white-space:pre-wrap;font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(125px,1fr));gap:8px;margin:10px 0}
.grid a{font-size:11px;overflow-wrap:anywhere;color:inherit;text-decoration:none}
.grid img{width:100%;height:115px;object-fit:cover;display:block;background:var(--soft);border-radius:6px}
.note{background:var(--soft);border-left:4px solid #c77700;padding:10px 14px;border-radius:0 8px 8px 0;margin:10px 0}
section{display:none}section.on{display:block}
a.link{color:var(--accent)}
code{overflow-wrap:anywhere;font-size:12px}
@media(max-width:720px){#wrap{flex-direction:column}#side{width:auto;height:auto;position:static;display:flex;flex-wrap:wrap}.nav{width:auto}}
"""

JS = """
const navs=[...document.querySelectorAll('.nav')],secs=[...document.querySelectorAll('section')];
function show(id){navs.forEach(n=>n.classList.toggle('on',n.dataset.t===id));
 secs.forEach(s=>s.classList.toggle('on',s.id==='sec-'+id));window.scrollTo(0,0);}
navs.forEach(n=>n.onclick=()=>{document.getElementById('search').value='';runSearch('');show(n.dataset.t);});
show('overview');
const hint=document.getElementById('hint');
function runSearch(q){q=q.toLowerCase();
 if(!q){hint.textContent='';navs.forEach(n=>n.style.display='');show(document.querySelector('.nav.on')?.dataset.t||'overview');return;}
 let total=0;secs.forEach(s=>{let hits=0;
  s.querySelectorAll('tbody tr').forEach(r=>{const m=r.textContent.toLowerCase().includes(q);r.hidden=!m;if(m)hits++;});
  s.querySelectorAll('.grid a').forEach(a=>{const m=a.textContent.toLowerCase().includes(q);a.style.display=m?'':'none';if(m)hits++;});
  s.classList.toggle('on',hits>0);total+=hits;});
 navs.forEach(n=>n.style.display='none');
 hint.textContent=total+' matching items across all categories';}
document.getElementById('search').oninput=e=>runSearch(e.target.value);
"""


def u(path):
    return e(quote(path))


def facts(pairs):
    return '<div class="facts">' + "".join(
        f"<div><b>{e(k)}</b>{e(str(v)) or '-'}</div>" for k, v in pairs) + "</div>"


def gallery(rows):
    seen, out = set(), []
    for r in rows:
        key = r.get("sha256") or r.get("stored_as", "")
        if not r.get("stored_as", "").startswith("files/") or key in seen:
            continue
        seen.add(key)
        name = r.get("original_name") or r["stored_as"].rsplit("/", 1)[-1]
        out.append(f'<a href="{u(r["stored_as"])}"><img loading="lazy" alt="" src="{u(r["stored_as"])}">{e(name)}</a>')
        if len(out) >= PICTURES:
            break
    return f'<div class="grid">{"".join(out)}</div>' if out else "<p>None.</p>"


def table(title, fields, rows, cap=ROWS, csv=None):
    head_html = f"<h3>{e(title)} ({len(rows)})</h3>" if title else ""
    if not rows:
        return (head_html or "") + "<p>None found.</p>"
    head = "".join(f"<th>{e(f.replace('_', ' '))}</th>" for f in fields)
    body = "".join("<tr>" + "".join(f"<td>{e(str(r.get(f, '')))}</td>" for f in fields) + "</tr>" for r in rows[:cap])
    more = f'<p>Showing first {cap} of {len(rows)}. <a class="link" href="data/{u(csv)}.csv">Full list (CSV)</a></p>' if csv and len(rows) > cap else ""
    return (f"{head_html}{more}"
            f'<div class="wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def write(case, digest):
    files = [r for r in case.manifest if r["category"] not in ("raw", "result")]
    count = Counter(r["category"] for r in files)
    photos = sorted((r for r in files if r["category"] == "image" and "humbnail" not in r["stored_as"]),
                    key=lambda r: r["modified"], reverse=True)
    videos = [r for r in files if r["category"] == "video"]

    # how many items each category holds, for the menu badges
    def rows_of(name):
        t = case.tables.get(name)
        return t[2] if t else []
    menu_count = {
        "overview": "", "photos": len(photos) + len(videos),
        "deleted": sum(len(rows_of(n)) for n in ("deleted_records", "whatsapp_missing", "trash", "previews")),
        "messages": len(rows_of("messages")), "whatsapp": sum(len(p) for _, p in case.links),
        "calls": len(rows_of("calls")), "contacts": len(rows_of("contacts")),
        "web": len(rows_of("web_history")), "calendar": len(rows_of("calendar")),
        "timeline": len(rows_of("timeline")), "apps": len(rows_of("apps")),
        "flagged": len(rows_of("flagged_files")), "files": len(files)}

    def section(key, inner):
        return f'<section id="sec-{key}">{inner}</section>'

    # --- build each category's content ---
    body = {}
    limits = ('<div class="note"><b>Limits and notes</b><ul>' +
              "".join(f"<li>{e(w)}</li>" for w in case.warnings) + "</ul></div>") if case.warnings else ""
    body["overview"] = (
        "<h2>Overview</h2>" + facts(case.info.items()) + "<h3>Phone</h3>" + facts(case.device.items()) +
        '<div class="cards">' + "".join(
            f'<div class="card"><div class="big">{v}</div><div class="lbl">{e(l)}</div></div>'
            for l, v in [("Files", len(files)), ("Total size", f"{sum(r['size'] for r in files)/1e9:.2f} GB"),
                         *((k.title(), n) for k, n in sorted(count.items()))]) + "</div>" +
        f'<p style="opacity:.6;font-size:13px">SHA-256 of manifest.csv: <code>{digest}</code></p>' + limits)

    body["photos"] = f"<h2>Photos & videos</h2>{gallery(photos)}" + (
        table("Videos", ["stored_as", "size", "modified"], videos, csv=None) if videos else "")

    deleted = ""
    for name, title, show in (("deleted_records", "Deleted records recovered (carved)", "table"),
                              ("whatsapp_missing", "WhatsApp messages only in an older backup", "table"),
                              ("trash", "Trash / recently deleted", "gallery"),
                              ("previews", "Previews of photos missing from the gallery", "gallery")):
        t = case.tables.get(name)
        if not t:
            continue
        _, fields, rows = t
        deleted += f"<h3>{e(title)} ({len(rows)})</h3>"
        if show == "gallery" and any(r.get("type") == "image" for r in rows):
            deleted += gallery([r for r in rows if r.get("type") == "image"])
        deleted += table("", fields, rows, csv=name)
    body["deleted"] = f"<h2>Deleted & recovered</h2>{deleted or '<p>Nothing recovered.</p>'}"

    def simple(key, heading, name):
        t = case.tables.get(name)
        body[key] = f"<h2>{e(heading)}</h2>" + (table("", t[1], t[2], csv=name) if t else "<p>None collected.</p>")
    simple("messages", "Messages", "messages")
    simple("calls", "Calls", "calls")
    simple("contacts", "Contacts", "contacts")
    simple("web", "Web history", "web_history")
    simple("calendar", "Calendar", "calendar")
    simple("timeline", "Timeline", "timeline")
    simple("apps", "Installed apps", "apps")
    simple("flagged", "Flagged files", "flagged_files")

    wa = "".join(f"<h3>{e(title)}</h3><ul>" +
                 "".join(f'<li><a class="link" href="{u(p)}">{e(n)}</a></li>' for n, p in pages) + "</ul>"
                 for title, pages in case.links)
    body["whatsapp"] = f"<h2>WhatsApp & apps</h2>{wa or '<p>No chats or app reports.</p>'}"

    body["files"] = "<h2>All files</h2>" + table(
        "Every collected file (with hash)", ["source_path", "category", "size", "modified", "sha256"],
        files, cap=FILES, csv="manifest")

    # --- menu + assemble ---
    menu = "".join(
        f'<button class="nav" data-t="{k}"><span>{ic} {e(lbl)}</span>'
        f'<span class="n">{menu_count.get(k, "")}</span></button>'
        for k, lbl, ic, _ in CATEGORIES)
    sections = "".join(section(k, body.get(k, "")) for k, *_ in CATEGORIES)
    html = (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>PhoneTrace — {e(case.info["Case number"])}</title><style>{CSS}</style>'
            f'<div id="wrap"><nav id="side"><h1>PhoneTrace</h1>'
            f'<div class="case">{e(case.info["Case number"])}</div>{menu}</nav>'
            f'<main id="main"><input id="search" placeholder="\U0001F50D  Search everything">'
            f'<div id="hint"></div>{sections}</main></div><script>{JS}</script></html>')
    out = case.root / "report.html"
    out.write_text(html, encoding="utf-8", errors="replace")
    return out
