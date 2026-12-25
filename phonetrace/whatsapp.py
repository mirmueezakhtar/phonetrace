"""WhatsApp chats. Uses the open-source WhatsApp-Chat-Exporter (MIT) and only a key the owner supplies."""
import os
import re
import shutil
import sqlite3
import subprocess

from .common import columns, iso

from ._children import child_cmd
IOS_DOMAINS = {"WhatsApp": "AppDomainGroup-group.net.whatsapp.WhatsApp.shared",
               "WhatsApp Business": "AppDomainGroup-group.net.whatsapp.WhatsAppSMB.shared"}


def export(case, args, out, key=""):
    out.mkdir(parents=True, exist_ok=True)
    p = subprocess.run(child_cmd("wts") + [*map(str, args), "-o", ".", "--no-banner"], input=key + "\n", text=True,
                       capture_output=True, encoding="utf-8", errors="replace", cwd=out,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    text = (p.stdout + p.stderr).strip()
    if "No module named 'Whatsapp_Chat_Exporter'" in text:
        return "package missing; run: pip install \"whatsapp-chat-exporter[crypt15]\""
    if p.returncode == 0:
        return None
    lines = [x for x in text.splitlines() if x.strip()]
    return (lines[-1] if lines else "unknown error").replace(key, "***")[:200] if key else (lines or ["error"])[-1][:200]


def copy_media(case, folder, parts, out):
    """Give the exporter its own media copy: it writes extra files there, and evidence must stay unchanged."""
    files = [p for part in parts for p in (folder / part).rglob("*") if p.is_file()]
    if sum(p.stat().st_size for p in files) * 1.2 > shutil.disk_usage(case.root).free:
        case.warn("Not enough space to show WhatsApp media inside the chats; the media is still in the files folder")
        return
    for p in files:
        target = out / "WhatsApp" / p.relative_to(folder)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)


def link(case, app, out):
    pages = sorted(out.glob("*.html"))
    case.links.append((f"{app} chats ({len(pages)})", [(p.stem, p.relative_to(case.root).as_posix()) for p in pages]))
    case.log(f"{app}: {len(pages)} chats exported")


def read_messages(path):
    db = sqlite3.connect(path)
    db.text_factory = lambda b: b.decode("utf-8", "replace")
    if not {"key_id", "text_data"} <= columns(db, "message"):
        db.close()
        return {}
    rows = db.execute("SELECT m.key_id, j.raw_string, m.from_me, m.timestamp, m.text_data FROM message m "
                      "LEFT JOIN chat c ON c._id = m.chat_row_id LEFT JOIN jid j ON j._id = c.jid_row_id").fetchall()
    db.close()
    return {(r[1], r[2], r[0]): r for r in rows}


def android(case, key):
    groups = {}
    for r in case.manifest:
        m = re.search(r"(.*?)/Databases/(msgstore(?:-\d{4}-\d\d-\d\d\.\d+)?\.db)\.crypt(\d+)$", r["source_path"])
        if m:
            groups.setdefault(m.group(1), []).append((r["modified"], m.group(3), case.path(r)))
    if not groups:
        return case.log("No WhatsApp backup found on this phone")
    if not key:
        return case.warn("A WhatsApp backup was found but no key was entered, so the chats stay locked")
    gone = []
    for folder, found in groups.items():
        app = folder.rsplit("/", 1)[-1]
        backups = [p for _, kind, p in sorted(found, reverse=True) if kind == "15"]
        if not backups:
            case.warn(f"{app}: turn on End-to-end encrypted backup with a 64-digit key, back up, and run again")
            continue
        newest, slug = None, app.lower().replace(" ", "_")
        for n, path in enumerate(backups):
            db, out = case.root / "work" / f"{slug}_{n}.db", case.root / "data" / slug
            args = ["-a", "-b", path, "-d", db]
            if newest is None:
                copy_media(case, path.parent.parent, ["Media"], out)
                names = path.parent.parent / "Backups" / "wa.db.crypt15"
                error = export(case, args + ["--wab", names, "-w", case.root / "work" / f"{slug}_wa.db"], out, key) \
                    if names.is_file() else "no contact file"
                if error:
                    error = export(case, args, out, key)
            else:
                error = export(case, args + ["--no-html", "-j", "old.json"], case.root / "work" / f"{slug}_old", key)
            if error and not db.is_file():
                case.warn(f"{app}: {path.name} did not open with this key ({error})")
                continue
            if error:
                case.warn(f"{app}: {path.name} was unlocked but chat pages failed ({error})")
            shutil.copy(db, case.root / "data" / f"{slug}_{path.name.removesuffix('.crypt15')}")
            messages = read_messages(db)
            if newest is None:
                newest = messages
                from . import carve
                carve.recover(case, str(db), f"{app} (deleted)")
                link(case, app, out)
                continue
            for k, r in messages.items():
                if k not in newest and r[4]:
                    newest[k] = r       # report each message once
                    gone.append(dict(time=iso((r[3] or 0) / 1000), chat=r[1], direction="sent" if r[2] else "received",
                                     text=r[4], found_in=path.name))
    case.table("whatsapp_missing", "WhatsApp messages found only in an older backup",
               ["time", "chat", "direction", "text", "found_in"], sorted(gone, key=lambda x: x["time"], reverse=True))


def iphone(case, index):
    for app, domain in IOS_DOMAINS.items():
        chat = index.get((domain, "ChatStorage.sqlite"))
        if not chat:
            continue
        slug = app.lower().replace(" ", "_")
        db, folder, out = case.root / "work" / f"{slug}.sqlite", case.path(chat).parent, case.root / "data" / slug
        shutil.copy(case.path(chat), db)
        copy_media(case, folder, ["Message", "Media"], out)
        args = ["-i", "-d", db, "-m", "WhatsApp"]
        people = index.get((domain, "ContactsV2.sqlite"))
        if people:
            contacts = case.root / "work" / f"{slug}_contacts.sqlite"
            shutil.copy(case.path(people), contacts)
            args += ["-w", contacts]
        error = export(case, args + (["--business"] if "Business" in app else []), out)
        if error:
            case.warn(f"{app}: chats could not be exported ({error})")
        else:
            link(case, app, out)
