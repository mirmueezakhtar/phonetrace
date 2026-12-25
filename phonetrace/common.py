"""Shared helpers: the case folder, hashing, safe file names and subprocesses."""
import csv
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

CHUNK = 1024 * 1024
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".dng"}
VIDEO_EXT = {".mp4", ".mov", ".3gp", ".mkv", ".webm", ".avi", ".m4v"}
AUDIO_EXT = {".opus", ".mp3", ".m4a", ".aac", ".amr", ".ogg", ".wav", ".flac"}
DOC_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".zip"}
RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}
MANIFEST_FIELDS = ["stored_as", "source_path", "category", "size", "modified", "sha256", "method"]


class ToolError(Exception):
    """A problem the user can fix. The message is shown without a traceback."""


def iso(seconds):
    """Unix time to local ISO time with its UTC offset."""
    try:
        return datetime.fromtimestamp(float(seconds), timezone.utc).astimezone().isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def safe_name(part):
    """Make one path component valid on every OS (phones allow ':' or '?', Windows does not)."""
    part = part.encode("utf-8", "replace").decode("utf-8")
    part = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", part).rstrip(" .") or "_"
    if part.split(".")[0].lower() in RESERVED:
        part = "_" + part
    if len(part.encode("utf-8")) > 180:
        stem, ext = os.path.splitext(part)
        tag = hashlib.sha256(part.encode()).hexdigest()[:10]
        part = stem.encode()[:150].decode("utf-8", "ignore") + "_" + tag + ext[:12]
    return part


def sniff(head):
    """Find the real type from the first bytes. Hidden photos often have no extension."""
    if head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or head[:4] == b"GIF8":
        return "image"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"msf1", b"avif"):
            return "image"
        return "audio" if brand.startswith(b"M4A") else "video"
    return None


def category(name, head=b""):
    ext = os.path.splitext(name)[1].lower()
    found = sniff(head)
    if found:
        return found
    for label, group in (("image", IMAGE_EXT), ("video", VIDEO_EXT), ("audio", AUDIO_EXT), ("document", DOC_EXT)):
        if ext in group:
            return label
    return "other"


def run(cmd, timeout=None, **kw):
    """Run a program and return (exit code, stdout, stderr) as text."""
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, timeout=timeout, **kw)
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


class Case:
    """One investigation folder. All evidence goes through save_stream/save_copy, so all of it is hashed."""

    def __init__(self, root, info):
        self.root = Path(root).resolve()
        self.info = info
        self.device = {}
        self.manifest = []
        self.warnings = []
        self.tables = {}
        self.links = []
        self.deleted = []       # carved deleted records from all databases
        self._used = set()
        for sub in ("files", "data", "work"):
            (self.root / sub).mkdir(parents=True)
        self.on_log = None
        self._log = open(self.root / "activity_log.txt", "w", encoding="utf-8")

    def log(self, text):
        if self.on_log:
            self.on_log(text)
        else:
            print(f"  {text}")
        self._log.write(f"{datetime.now().astimezone().isoformat(timespec='seconds')}  {text}\n")
        self._log.flush()

    def warn(self, text):
        self.warnings.append(text)
        self.log("NOTE: " + text)

    def target(self, area, source):
        """Pick a unique safe place under files/ for a phone path. '..' can never escape the case folder."""
        parts = [safe_name(p) for p in source.replace("\\", "_").split("/") if p not in ("", ".", "..")]
        path = self.root.joinpath("files", area, *(parts or ["_"]))
        stem, ext, n = path.stem, path.suffix, 1
        while str(path).lower() in self._used:
            path = path.with_name(f"{stem}~{n}{ext}")
            n += 1
        self._used.add(str(path).lower())
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def record(self, path, source, size, mtime, digest, method, kind):
        row = dict(stored_as=path.relative_to(self.root).as_posix(),
                   source_path=source.encode("utf-8", "replace").decode(), category=kind, size=size,
                   modified=iso(mtime), sha256=digest, method=method)
        self.manifest.append(row)
        if mtime is not None:
            try:
                os.utime(path, (mtime, mtime))
            except (OSError, OverflowError, ValueError):
                pass
        return row

    def save_stream(self, area, source, stream, size, mtime, method):
        """Write a stream to disk and hash it in the same pass."""
        path = self.target(area, source)
        digest, head, done = hashlib.sha256(), b"", 0
        try:
            with open(path, "wb") as out:
                while block := stream.read(CHUNK):
                    head = head or block[:16]
                    digest.update(block)
                    out.write(block)
                    done += len(block)
            if size is not None and done != size:
                raise EOFError(f"got {done} of {size} bytes")
        except BaseException:
            path.unlink(missing_ok=True)
            self._used.discard(str(path).lower())
            raise
        return self.record(path, source, done, mtime, digest.hexdigest(), method, category(source, head))

    def adopt(self, path, source, mtime, method, kind=None):
        """Hash and record a file another program already wrote inside the case folder."""
        with open(path, "rb") as f:
            head = f.read(16)
        return self.record(Path(path), source, os.path.getsize(path), mtime, file_hash(path), method,
                           kind or category(source, head))

    def table(self, name, title, fields, rows):
        """Save rows as CSV and keep them for the report."""
        rows = list(rows)
        with open(self.root / "data" / f"{name}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        self.tables[name] = (title, fields, rows)
        self.log(f"{title}: {len(rows)}")

    def path(self, row):
        return self.root / row["stored_as"]

    def finish(self):
        """Write the manifest and return its hash."""
        if self.deleted:
            self.table("deleted_records", "Deleted records recovered (carved)",
                       ["when", "who", "text", "table", "source"],
                       sorted(self.deleted, key=lambda r: r["when"], reverse=True))
        for p in sorted((self.root / "data").glob("*.csv")):
            if p.name != "manifest.csv":
                self.adopt(p, "(made by PhoneTrace)", None, "parsed", "result")
        out = self.root / "manifest.csv"
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, MANIFEST_FIELDS)
            w.writeheader()
            w.writerows(self.manifest)
        digest = file_hash(out)
        (self.root / "manifest.sha256").write_text(f"{digest}  manifest.csv\n")
        import json
        summary = dict(info=self.info, device=self.device, warnings=self.warnings,
                       links=self.links, manifest_sha256=digest,
                       tables={name: dict(title=t[0], fields=t[1], count=len(t[2]))
                               for name, t in self.tables.items()})
        (self.root / "case.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        shutil.rmtree(self.root / "work", ignore_errors=True)
        return digest

    def close(self):
        self._log.close()


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def verify(root):
    """Re-hash a finished case. Returns a list of problems; empty means nothing changed."""
    root, problems = Path(root), []
    try:
        expected = (root / "manifest.sha256").read_text().split()[0]
        if file_hash(root / "manifest.csv") != expected:
            problems.append("manifest.csv itself was changed")
        with open(root / "manifest.csv", newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    except (OSError, IndexError) as e:
        raise ToolError(f"This is not a complete case folder: {e}")
    for r in rows:
        p = root / r["stored_as"]
        if not p.is_file():
            problems.append(f"missing: {r['stored_as']}")
        elif file_hash(p) != r["sha256"]:
            problems.append(f"changed: {r['stored_as']}")
    return problems


class _Conn(sqlite3.Connection):
    """A connection that remembers which copied file it opened, so the carver can reread it."""
    path = None


def open_db(case, path):
    """Open a working copy of a database, so reading never changes the evidence file."""
    copy = case.root / "work" / f"{len(os.listdir(case.root / 'work'))}_{Path(path).name}"
    shutil.copy(path, copy)
    for ext in ("-wal", "-shm"):
        if os.path.exists(f"{path}{ext}"):
            shutil.copy(f"{path}{ext}", f"{copy}{ext}")
    db = sqlite3.connect(copy, factory=_Conn)
    db.row_factory = sqlite3.Row
    db.text_factory = lambda b: b.decode("utf-8", "replace")
    db.path = str(copy)
    return db


def columns(db, table):
    return {r[1] for r in db.execute(f'PRAGMA table_info("{table}")')}
