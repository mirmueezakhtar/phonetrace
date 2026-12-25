"""Android collection over ADB. Works on an unlocked phone whose owner allowed USB debugging."""
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

from .common import ToolError, iso, run

CALL_TYPES = {"1": "incoming", "2": "outgoing", "3": "missed", "4": "voicemail", "5": "rejected", "6": "blocked"}
SMS_TYPES = {"1": "received", "2": "sent", "3": "draft", "4": "outbox", "5": "failed", "6": "queued"}


def find_adb():
    here = Path(__file__).resolve().parent.parent / "platform-tools"
    for name in ("adb.exe", "adb"):
        if (here / name).is_file():
            return str(here / name)
    return shutil.which("adb")


def devices(adb):
    """List of (serial, state). State is 'device' when ready, 'unauthorized' before the owner taps Allow."""
    if not adb:
        return []
    _, out, _ = run([adb, "devices"], timeout=30)
    return [tuple(line.split("\t")[:2]) for line in out.splitlines() if "\t" in line]


def parse_rows(text, cols):
    """Parse `content query` output. The free-text column must be last: it may hold commas and new lines."""
    rows, starts, expected = [], [], 0
    for m in re.finditer(r"^Row: (\d+) ", text, re.M):
        if int(m.group(1)) == expected:     # a message containing 'Row: 9 ' cannot fake a new row
            starts.append((m.start(), m.end()))
            expected += 1
    for i, (_, begin) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        rest, row = text[begin:end].rstrip("\r\n"), {}
        for n, col in enumerate(cols):
            if not rest.startswith(col + "="):
                break
            rest = rest[len(col) + 1:]
            if n + 1 < len(cols):
                value, sep, tail = rest.partition(f", {cols[n + 1]}=")
                rest = f"{cols[n + 1]}={tail}" if sep else ""
            else:
                value = rest
            row[col] = "" if value == "NULL" else value
        if len(row) == len(cols):
            rows.append(row)
    return rows


class Android:
    def __init__(self, case, adb, serial, password=None):
        self.case, self.base = case, [adb, "-s", serial]

    def shell(self, command, timeout=600):
        return run(self.base + ["shell", command], timeout=timeout)

    def query(self, uri, cols, label):
        """Read a content provider. None means the phone refused, which is different from 'no records'."""
        _, out, err = self.shell(f"content query --uri {uri} --projection {':'.join(cols)}")
        rows = parse_rows(out, cols)
        if rows or "No result found" in out:
            return rows
        reason = (err or out).strip().splitlines()
        self.case.warn(f"{label} could not be read; the phone refused ({reason[0][:140] if reason else 'no answer'})")
        return None

    def collect(self):
        self.device_info()
        self.records()
        listing = self.listing()
        self.check_space(listing)
        self.copy_files(listing)
        self.find_deleted()

    def device_info(self):
        _, out, _ = self.shell("getprop")
        prop = dict(re.findall(r"^\[(.+?)\]: \[(.*?)\]", out, re.M))
        self.case.device = {
            "Type": "Android", "Maker": prop.get("ro.product.manufacturer", ""),
            "Model": prop.get("ro.product.model", ""), "System": "Android " + prop.get("ro.build.version.release", "?"),
            "Security patch": prop.get("ro.build.version.security_patch", ""),
            "Serial": prop.get("ro.serialno") or self.base[-1], "Encryption": prop.get("ro.crypto.type", ""),
            "Phone time zone": prop.get("persist.sys.timezone", "")}
        _, out, _ = self.shell("pm list packages -3")
        self.case.table("apps", "Installed apps", ["package"],
                        [{"package": x[8:].strip()} for x in sorted(out.splitlines()) if x.startswith("package:")])

    def records(self):
        ms = lambda v: iso(int(v) / 1000) if v.lstrip("-").isdigit() and int(v) > 0 else ""
        rows = self.query("content://sms", ["date", "type", "address", "body"], "SMS")
        if rows is not None:
            self.case.table("messages", "SMS messages", ["time", "direction", "number", "text"], [
                dict(time=ms(r["date"]), direction=SMS_TYPES.get(r["type"], r["type"]), number=r["address"],
                     text=r["body"]) for r in rows])
        rows = self.query("content://call_log/calls", ["date", "type", "duration", "number", "name"], "Call log")
        if rows is not None:
            self.case.table("calls", "Call history", ["time", "direction", "number", "name", "seconds"], [
                dict(time=ms(r["date"]), direction=CALL_TYPES.get(r["type"], r["type"]), number=r["number"],
                     name=r["name"], seconds=r["duration"]) for r in rows])
        rows = self.query("content://com.android.contacts/data/phones", ["data1", "display_name"], "Contacts")
        if rows is not None:
            self.case.table("contacts", "Contacts", ["name", "value"],
                            [dict(name=r["display_name"], value=r["data1"]) for r in rows])
        rows = self.query("content://com.android.calendar/events", ["dtstart", "title"], "Calendar")
        if rows is not None:
            self.case.table("calendar", "Calendar", ["time", "title"],
                            [dict(time=ms(r["dtstart"]), title=r["title"]) for r in rows])

    def listing(self):
        """Every file the phone lets us see: {storage root: {relative path: (size, mtime)}}"""
        roots = ["/sdcard"]
        _, out, _ = self.shell("ls /storage")
        roots += [f"/storage/{x}" for x in out.split() if re.fullmatch(r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}", x)]
        result = {}
        for root in roots:
            _, out, _ = self.shell(f"cd {root}/ && find . -type f -exec stat -c '%s|%Y|%n' {{}} + 2>/dev/null", 3600)
            files = {}
            for line in out.splitlines():
                m = re.fullmatch(r"(\d+)\|(-?\d+)\|\./(.+)", line)
                if m:
                    files[m.group(3)] = (int(m.group(1)), int(m.group(2)))
            result[root] = files
            self.case.log(f"{root}: {len(files)} files, {sum(s for s, _ in files.values()) / 1e9:.2f} GB")
        if not any(result.values()):
            raise ToolError("No files could be listed. Unlock the phone, keep it unlocked, and try again.")
        return result

    def check_space(self, listing):
        need = sum(s for files in listing.values() for s, _ in files.values())
        free = shutil.disk_usage(self.case.root).free
        if need * 1.1 > free:
            raise ToolError(f"Not enough disk space: need about {need / 1e9:.1f} GB, free {free / 1e9:.1f} GB. "
                            "Choose another drive with --output.")

    def copy_files(self, listing):
        for root, files in listing.items():
            area = "phone" if root == "/sdcard" else "sdcard_" + root.rsplit("/", 1)[1]
            got = self.copy_tar(root, area, len(files))
            missing = [f for f in files if f not in got]
            if missing:
                self.copy_single(root, area, files, missing)

    def copy_tar(self, root, area, total):
        """Copy the whole storage as one stream. Much faster than one pull per file."""
        got = set()
        proc = subprocess.Popen(self.base + ["exec-out", f"cd {root}/ && tar -cf - . 2>/dev/null"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            with tarfile.open(fileobj=proc.stdout, mode="r|", errors="replace", encoding="utf-8") as tar:
                for item in tar:
                    if not item.isfile():
                        continue
                    name = item.name.removeprefix("./")
                    self.case.save_stream(area, name, tar.extractfile(item), item.size, item.mtime, "adb tar")
                    got.add(name)
                    if len(got) % 500 == 0:
                        self.case.log(f"copied {len(got)} of {total} files")
        except (tarfile.TarError, EOFError) as e:
            self.case.log(f"Fast copy stopped after {len(got)} files ({e}); copying the rest one by one")
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
            proc.wait()
        return got

    def copy_single(self, root, area, files, missing):
        failed = []
        for n, name in enumerate(missing):
            temp = self.case.root / "work" / "pull.tmp"
            temp.unlink(missing_ok=True)
            code, _, _ = run(self.base + ["pull", f"{root}/{name}", temp], timeout=3600)
            if code == 0 and temp.is_file():
                with open(temp, "rb") as f:
                    self.case.save_stream(area, name, f, None, files[name][1], "adb pull")
                continue
            failed.append(name)
            if run(self.base + ["get-state"], timeout=20)[0] != 0:
                failed += missing[n + 1:]
                self.case.warn("The phone was disconnected during copying. Run the tool again for a full copy.")
                break
        if failed:
            self.case.table("not_copied_" + area, f"Files not copied ({area})", ["path"], [{"path": x} for x in failed])
            self.case.warn(f"{len(failed)} files in {root} could not be copied")

    def find_deleted(self):
        """Trash items, plus small preview pictures whose original photo is no longer in the gallery."""
        rows = self.query("content://media/external/file", ["_id"], "Gallery index")
        ids = {r["_id"] for r in rows} if rows else None
        trash, previews = [], []
        for r in self.case.manifest:
            path = r["source_path"]
            name = path.rsplit("/", 1)[-1]
            m = re.match(r"\.trashed-(\d+)-(.+)", name)
            if m:
                trash.append(dict(original_name=m.group(2), deletes_on=iso(m.group(1)), type=r["category"],
                                  stored_as=r["stored_as"]))
            elif re.search(r"(^|/)\.?(trash|trashbin|recycle|recyclebin|globaltrash)(/|$)", path.rsplit("/", 1)[0], re.I):
                trash.append(dict(original_name=name, deletes_on="", type=r["category"], stored_as=r["stored_as"]))
            m = re.search(r"\.thumbnails/(\d+)\.(jpg|png|webp)$", path)
            if m and ids and m.group(1) not in ids:
                previews.append(dict(gallery_id=m.group(1), modified=r["modified"], type="image", stored_as=r["stored_as"]))
        self.case.table("trash", "Deleted items still in trash", ["original_name", "deletes_on", "type", "stored_as"], trash)
        self.case.table("previews", "Previews of photos missing from the gallery",
                        ["gallery_id", "modified", "type", "stored_as"], previews)
