"""iPhone collection from a normal iTunes-style backup, encrypted or not."""
import importlib.util
import json
import os
import plistlib
import re
import sqlite3
import subprocess
from pathlib import Path

from .common import ToolError, columns, iso, open_db, run

APPLE_EPOCH = 978307200
from ._children import child_cmd


def apple_time(value):
    """Apple counts from 2001, in seconds or (messages on newer iOS) nanoseconds."""
    if not value:
        return ""
    return iso((value / 1e9 if abs(value) > 1e11 else value) + APPLE_EPOCH)


def installed():
    return importlib.util.find_spec("pymobiledevice3") is not None


def devices():
    """UDIDs of iPhones on USB. '--simple' also lists phones that have not tapped Trust yet."""
    code, out, _ = run(child_cmd("pmd") + ["usbmux", "list", "--usb", "--simple"], timeout=60, env={**os.environ, "NO_COLOR": "1"})
    try:
        return json.loads(re.sub(r"\x1b\[[0-9;]*m", "", out[out.index("["):])) if code == 0 else []
    except ValueError:
        return []


def message_text(text, blob):
    """Newer iOS stores the text inside a binary 'attributedBody' value and leaves 'text' empty."""
    if text or not blob or b"NSString" not in blob:
        return text or ""
    body = blob.split(b"NSString", 1)[1][5:]
    if body[:1] == b"\x81":
        size, body = int.from_bytes(body[1:3], "little"), body[3:]
    elif body[:1] == b"\x82":
        size, body = int.from_bytes(body[1:5], "little"), body[5:]
    else:
        size, body = (body[0] if body else 0), body[1:]
    return body[:size].decode("utf-8", "replace")


class IPhone:
    def __init__(self, case, udid=None, backup=None, password=None):
        self.case, self.udid, self.backup, self.password = case, udid, backup, password
        self.index = {}      # (domain, path) -> manifest row

    def collect(self):
        if not self.backup:
            self.make_backup()
        self.open_backup()
        self.extract()
        if self.udid:
            self.copy_media()
        self.carve_deleted()
        for step in (self.messages, self.calls, self.contacts, self.calendar, self.safari, self.photos):
            try:
                step()
            except sqlite3.Error as e:
                self.case.warn(f"{step.__name__}: this iOS version uses a different layout ({e})")

    # -- collection -----------------------------------------------------------
    def pmd(self, *args):
        """Run pymobiledevice3 with its progress shown on screen."""
        return subprocess.run(child_cmd("pmd") + [str(a) for a in args] + ["--udid", self.udid]).returncode

    def make_backup(self):
        self.case.log("Tap Trust on the iPhone and enter its passcode if it asks. Keep it unlocked and connected.")
        self.pmd("lockdown", "pair")
        folder = self.case.root / "raw_backup"
        folder.mkdir()
        if self.pmd("backup2", "backup", "--full", folder) != 0:
            raise ToolError("The iPhone backup did not finish. Unlock the iPhone, tap Trust, check free disk space, "
                            "and run again.")
        found = [p.parent for p in folder.glob("*/Manifest.plist")]
        if not found:
            raise ToolError("The backup finished without a Manifest file, so it cannot be read.")
        self.backup = found[0]

    def open_backup(self):
        self.backup = Path(self.backup)
        try:
            plist = plistlib.loads((self.backup / "Manifest.plist").read_bytes())
        except (OSError, plistlib.InvalidFileException) as e:
            raise ToolError(f"Not an iPhone backup folder: {e}")
        lock = plist.get("Lockdown", {})
        self.encrypted = bool(plist.get("IsEncrypted"))
        self.case.device = {"Type": "iPhone / iPad", "Name": lock.get("DeviceName", ""),
                            "Model": lock.get("ProductType", ""), "System": "iOS " + lock.get("ProductVersion", "?"),
                            "Serial": lock.get("SerialNumber", ""), "Encrypted backup": "yes" if self.encrypted else "no"}
        self.crypt = None
        if not self.encrypted:
            self.case.warn("This backup is not encrypted, so iOS left out call history, Safari history and saved "
                           "health data. For full data, turn on 'Encrypt local backup' in iTunes/Finder and run again.")
            self.db = open_db(self.case, self.backup / "Manifest.db")
            return
        try:
            from iphone_backup_decrypt import EncryptedBackup, IncorrectPassphraseError
        except ImportError:
            raise ToolError("Missing package. Run: pip install iphone_backup_decrypt")
        if not self.password:
            raise ToolError("This backup is encrypted. The owner must enter the backup password.")
        self.case.log("Unlocking the encrypted backup (this can take a minute)")
        self.crypt = EncryptedBackup(backup_directory=str(self.backup), passphrase=self.password)
        manifest = self.case.root / "work" / "Manifest.db"
        try:
            self.crypt.save_manifest_file(str(manifest))
        except IncorrectPassphraseError:
            raise ToolError("Wrong backup password. The backup itself is saved; try again without the phone:\n"
                            f'  python -m phonetrace --iphone-backup "{self.backup}"')
        except (ValueError, ConnectionError) as e:
            raise ToolError(f"The backup could not be unlocked: {e}")
        self.db = sqlite3.connect(manifest)
        self.db.row_factory = sqlite3.Row

    def extract(self):
        rows = self.db.execute("SELECT fileID, domain, relativePath, file FROM Files WHERE flags = 1").fetchall()
        self.case.log(f"Backup holds {len(rows)} files")
        failed, temp = [], self.case.root / "work" / "extract.tmp"
        for n, r in enumerate(rows, 1):
            domain, rel, size, mtime = r["domain"], r["relativePath"], None, None
            try:
                meta = plistlib.loads(r["file"])
                info = meta["$objects"][meta["$top"]["root"].data]
                size, mtime = info.get("Size"), info.get("LastModified")
            except (KeyError, IndexError, TypeError, ValueError, AttributeError, plistlib.InvalidFileException):
                pass
            try:
                source = self.backup / r["fileID"][:2] / r["fileID"]
                if self.crypt and size != 0:
                    temp.unlink(missing_ok=True)
                    self.crypt.extract_file(relative_path=rel, domain_like=domain, output_filename=str(temp))
                    source = temp
                with open(source, "rb") as f:
                    self.index[domain, rel] = self.case.save_stream("backup", f"{domain}/{rel}", f, None, mtime,
                                                                    "iOS backup")
            except (OSError, ValueError, TypeError, RuntimeError) as e:
                failed.append({"path": f"{domain}/{rel}", "reason": str(e)[:150]})
            if n % 1000 == 0:
                self.case.log(f"extracted {n} of {len(rows)} files")
        if failed:
            self.case.table("not_extracted", "Files not extracted", ["path", "reason"], failed)
            self.case.warn(f"{len(failed)} files in the backup could not be extracted")
        if self.case.root in self.backup.parents:
            self.case.log("Hashing the original backup")
            for p in sorted(x for x in self.backup.rglob("*") if x.is_file()):
                self.case.adopt(p, p.relative_to(self.backup).as_posix(), None, "raw iOS backup", "raw")

    def copy_media(self):
        """Read the photo folders directly. iOS leaves photos out of a backup when iCloud Photos is on."""
        folders = ["/PhotoData/Thumbnails"]
        if not any("/DCIM/" in rel for _, rel in self.index):
            folders += ["/DCIM", "/PhotoData/Photos.sqlite"]
        for remote in folders:
            local = self.case.root / "files" / "media" / remote.strip("/")
            local.parent.mkdir(parents=True, exist_ok=True)
            if self.pmd("afc", "pull", "--ignore-errors", remote, local.parent) != 0:
                self.case.warn(f"{remote} could not be read directly from the iPhone")
            for p in ([local] if local.is_file() else sorted(local.rglob("*")) if local.is_dir() else []):
                if p.is_file():
                    rel = "Media/" + p.relative_to(self.case.root / "files" / "media").as_posix()
                    self.index["AFC", rel] = self.case.adopt(p, rel, p.stat().st_mtime, "AFC")

    # -- reading the databases --------------------------------------------------
    def carve_deleted(self):
        from . import carve
        for rel, label in (("Library/SMS/sms.db", "iPhone Messages"),
                           ("Library/CallHistoryDB/CallHistory.storedata", "iPhone Calls"),
                           ("Library/Safari/History.db", "Safari"),
                           ("ChatStorage.sqlite", "WhatsApp (iPhone)")):
            db = self.database(rel)
            if db:
                carve.recover(self.case, db.path, label)

    def database(self, *paths):
        for (domain, rel), row in self.index.items():
            if rel in paths:
                return open_db(self.case, self.case.path(row))
        return None

    def messages(self):
        db = self.database("Library/SMS/sms.db")
        if not db:
            return self.case.warn("Messages database not found in this backup")
        cols = columns(db, "message")
        blob = "m.attributedBody" if "attributedBody" in cols else "NULL"
        deleted = columns(db, "chat_recoverable_message_join")
        gone = dict(db.execute("SELECT message_id, delete_date FROM chat_recoverable_message_join")) if deleted else {}
        rows = [dict(time=apple_time(r["date"]), direction="sent" if r["is_from_me"] else "received",
                     number=r["who"] or "", text=message_text(r["text"], r["blob"]), service=r["service"] or "",
                     deleted=("yes, " + apple_time(gone[r["ROWID"]])) if r["ROWID"] in gone else "")
                for r in db.execute(f"SELECT m.ROWID, m.text, {blob} AS blob, m.date, m.is_from_me, m.service, h.id AS who "
                                    "FROM message m LEFT JOIN handle h ON h.ROWID = m.handle_id ORDER BY m.date DESC")]
        self.case.table("messages", "SMS and iMessages", ["time", "direction", "number", "text", "service", "deleted"], rows)

    def calls(self):
        db = self.database("Library/CallHistoryDB/CallHistory.storedata")
        if not db:
            return
        text = lambda v: v.decode("utf-8", "replace") if isinstance(v, bytes) else v or ""
        name = "ZNAME" if "ZNAME" in columns(db, "ZCALLRECORD") else "NULL"
        rows = [dict(time=apple_time(r["ZDATE"]), number=text(r["ZADDRESS"]), name=text(r["name"]),
                     direction="outgoing" if r["ZORIGINATED"] else "incoming" if r["ZANSWERED"] else "missed",
                     seconds=round(r["ZDURATION"] or 0))
                for r in db.execute(f"SELECT ZDATE, ZADDRESS, ZORIGINATED, ZANSWERED, ZDURATION, {name} AS name "
                                    "FROM ZCALLRECORD ORDER BY ZDATE DESC")]
        self.case.table("calls", "Call history", ["time", "direction", "number", "name", "seconds"], rows)

    def contacts(self):
        db = self.database("Library/AddressBook/AddressBook.sqlitedb")
        if db:
            rows = [dict(name=" ".join(x for x in (r["First"], r["Last"]) if x), value=r["value"]) for r in db.execute(
                "SELECT p.First, p.Last, v.value FROM ABPerson p JOIN ABMultiValue v ON v.record_id = p.ROWID "
                "WHERE v.property IN (3, 4) AND v.value IS NOT NULL ORDER BY p.First")]
            self.case.table("contacts", "Contacts", ["name", "value"], rows)

    def calendar(self):
        db = self.database("Library/Calendar/Calendar.sqlitedb")
        if db:
            self.case.table("calendar", "Calendar", ["time", "title"], [
                dict(time=apple_time(r[0]), title=r[1] or "")
                for r in db.execute("SELECT start_date, summary FROM CalendarItem ORDER BY start_date DESC")])

    def safari(self):
        db = self.database("Library/Safari/History.db")
        if db:
            self.case.table("web_history", "Safari history", ["time", "title", "url"], [
                dict(time=apple_time(r[0]), title=r[1] or "", url=r[2]) for r in db.execute(
                    "SELECT v.visit_time, v.title, i.url FROM history_visits v JOIN history_items i "
                    "ON i.id = v.history_item ORDER BY v.visit_time DESC")])

    def photos(self):
        """Recently Deleted photos, plus previews whose original photo is gone."""
        media = {rel: row for (_, rel), row in self.index.items() if rel.startswith("Media/")}
        db = self.database("Media/PhotoData/Photos.sqlite")
        trash, known = [], None
        if db:
            table = "ZASSET" if columns(db, "ZASSET") else "ZGENERICASSET"
            known = set()
            for r in db.execute(f"SELECT ZDIRECTORY, ZFILENAME, ZTRASHEDSTATE, ZTRASHEDDATE FROM {table}"):
                rel = f"{r['ZDIRECTORY']}/{r['ZFILENAME']}"
                known.add(rel)
                if r["ZTRASHEDSTATE"]:
                    row = media.get("Media/" + rel)
                    trash.append(dict(original_name=r["ZFILENAME"], deleted_on=apple_time(r["ZTRASHEDDATE"]),
                                      type=row["category"] if row else "", stored_as=row["stored_as"] if row else
                                      "(listed in database, file not on phone)"))
        previews, best = [], {}
        for rel, row in media.items():
            m = re.match(r"Media/PhotoData/Thumbnails/V2/(.+)/[^/]+$", rel)
            if m and known is not None and m.group(1) not in known and row["category"] == "image":
                if m.group(1) not in best or row["size"] > best[m.group(1)]["size"]:
                    best[m.group(1)] = row
        for name, row in sorted(best.items()):
            previews.append(dict(original_name=name, modified=row["modified"], type="image", stored_as=row["stored_as"]))
        self.case.table("trash", "Recently Deleted photos", ["original_name", "deleted_on", "type", "stored_as"], trash)
        self.case.table("previews", "Previews of photos missing from the gallery",
                        ["original_name", "modified", "type", "stored_as"], previews)
