"""Cross-data analysis: one merged timeline, and matching files against a known-hash list."""

# Which table becomes which kind of timeline event, and which columns to show.
TIMELINE = {
    "messages": ("Message", ("direction", "number", "text")),
    "calls": ("Call", ("direction", "number", "name", "seconds")),
    "web_history": ("Web visit", ("title", "url")),
    "calendar": ("Calendar", ("title",)),
    "deleted_records": ("Deleted record", ("who", "text", "source")),
    "whatsapp_missing": ("WhatsApp (older backup only)", ("direction", "chat", "text")),
    "trash": ("Trash", ("original_name",)),
}


def build_timeline(case):
    """Merge every dated row from every table into one time-ordered list."""
    events = []
    for name, (label, show) in TIMELINE.items():
        table = case.tables.get(name)
        if not table:
            continue
        _, fields, rows = table
        time_field = next((f for f in fields if f in ("time", "when", "deleted_on", "deletes_on", "modified")), None)
        if not time_field:
            continue
        for r in rows:
            when = r.get(time_field, "")
            if when:
                detail = "  ".join(str(r[c]) for c in show if r.get(c))
                events.append(dict(when=when, event=label, detail=detail[:300]))
    events.sort(key=lambda e: e["when"], reverse=True)
    if events:
        case.table("timeline", "Timeline (everything, newest first)", ["when", "event", "detail"], events)


def load_hashset(path):
    """Read a known-hash file: one sha256 per line, optionally 'hash,label'."""
    known = {}
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.replace("\t", ",").split(",", 1)
        h = parts[0].strip().lower()
        if len(h) == 64:
            known[h] = parts[1].strip() if len(parts) > 1 else "listed"
    return known


def match_hashes(case, path):
    """Flag any collected file whose SHA-256 is in the known-hash list."""
    known = load_hashset(path)
    if not known:
        return case.warn(f"The hash list {path} had no valid SHA-256 lines")
    hits = [dict(label=known[r["sha256"]], stored_as=r["stored_as"], source_path=r["source_path"], size=r["size"])
            for r in case.manifest if r["sha256"] in known]
    case.table("flagged_files", "Files matching the known-hash list", ["label", "source_path", "size", "stored_as"], hits)
    case.log(f"Hash matching: {len(hits)} of the phone's files are on the list of {len(known)} known hashes")
