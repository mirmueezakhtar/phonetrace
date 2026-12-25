import csv, hashlib, sys
from pathlib import Path
import pytest
sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]
import make_data
from phonetrace import __main__ as app, android
from phonetrace.common import ToolError, safe_name, verify

HERE = Path(__file__).parent

@pytest.fixture
def go(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(HERE / "fake_ios"))
    monkeypatch.setattr(android, "find_adb", lambda: None)
    def start(secret, *extra, answers=("YES", "C1", "Mir", "Owner")):
        replies = iter(answers)
        monkeypatch.setattr("builtins.input", lambda _: next(replies))
        monkeypatch.setattr("getpass.getpass", lambda _: secret)
        monkeypatch.setattr(sys, "argv", ["phonetrace", "--no-open", "--output", str(tmp_path / "out"), *extra])
        code = app.main()
        return code, tmp_path / "out" / "C1"
    return start

def rows(case, name):
    with open(case / "data" / f"{name}.csv", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def check_hashes(case):
    assert verify(case) == []
    for r in csv.DictReader(open(case / "manifest.csv", newline="", encoding="utf-8-sig")):
        assert hashlib.sha256((case / r["stored_as"]).read_bytes()).hexdigest() == r["sha256"]
    on_disk = {p.relative_to(case).as_posix() for p in (case / "files").rglob("*") if p.is_file()}
    listed = {r["stored_as"] for r in csv.DictReader(open(case / "manifest.csv", newline="", encoding="utf-8-sig"))}
    assert on_disk <= listed                       # nothing unhashed was added beside the evidence

@pytest.mark.parametrize("cut", ["", "150000"])     # second run: the fast copy breaks half way
def test_android(go, tmp_path, monkeypatch, cut):
    make_data.android(tmp_path / "phone")
    monkeypatch.setenv("FAKE_PHONE", str(tmp_path / "phone")); monkeypatch.setenv("FAKE_CUT", cut)
    monkeypatch.setattr(android, "find_adb", lambda: str(HERE / "fake_adb.py"))
    code, case = go(make_data.KEY)
    assert code == 0
    check_hashes(case)
    sms = rows(case, "messages")
    assert len(sms) == 2 and sms[0]["text"].startswith("Hi, date=today, ok?\nRow: 7 fake") and sms[1]["text"] == "سلام"
    assert rows(case, "contacts")[0] == {"name": "Ali, Khan", "value": "+923001234567"}
    assert [r["original_name"] for r in rows(case, "trash")] == ["beach.jpg"]
    assert [r["gallery_id"] for r in rows(case, "previews")] == ["99"]
    assert [r["path"] for r in rows(case, "not_copied_phone")] == ["Download/locked.bin"]
    assert (case / "files/sdcard_1A2B-3C4D/old.png").stat().st_size == 2000008
    assert (case / "files/phone/DCIM/Camera/IMG_1_.jpg").exists() and (case / "files/phone/Download/_CON.txt").exists()
    assert {r["source_path"]: r["category"] for r in csv.DictReader(open(case / "manifest.csv", encoding="utf-8-sig"))}["Download/hidden_photo"] == "image"
    gone = rows(case, "whatsapp_missing")
    assert [r["text"] for r in gone] == ["I will delete this"]
    chat = "".join(p.read_text(encoding="utf-8") for p in (case / "data/whatsapp").glob("*.html"))
    assert "Hello from Ali" in chat and "Ali Khan" in chat and '<base href="WhatsApp/"' in chat and 'src="Media/WhatsApp Images/IMG1.jpg"' in chat
    assert (case / "data/whatsapp/WhatsApp/Media/WhatsApp Images/IMG1.jpg").is_file()
    report = (case / "report.html").read_text(encoding="utf-8")
    assert "<script>alert" not in report and "Fake <b>" not in report and "Call log could not be read" in report
    assert make_data.KEY not in "".join(p.read_text(errors="ignore") for p in case.glob("*.*"))
    (case / "files/phone/Download/_CON.txt").write_bytes(b"tampered")
    assert verify(case) == ["changed: files/phone/Download/_CON.txt"]

@pytest.mark.parametrize("password", [None, "secret123"])
def test_iphone_live(go, tmp_path, monkeypatch, password):
    make_data.iphone(tmp_path / "b", password)
    monkeypatch.setenv("FAKE_IPHONE", str(tmp_path / "b"))
    code, case = go(password or "")
    assert code == 0
    check_hashes(case)
    sms = rows(case, "messages")
    assert sms[0]["text"] == "Deleted hello" and sms[0]["deleted"].startswith("yes") and sms[1]["deleted"] == ""
    assert rows(case, "contacts")[0]["value"] == "+92300"
    assert [r["original_name"] for r in rows(case, "trash")] == ["IMG_2.JPG"]
    assert [r["original_name"] for r in rows(case, "previews")] == ["DCIM/100APPLE/IMG_9.JPG"]
    assert (case / "data/calls.csv").exists() == bool(password)
    assert not (case / "data/not_extracted.csv").exists()
    chat = "".join(p.read_text(encoding="utf-8") for p in (case / "data/whatsapp").glob("*.html"))
    assert "Hello from iPhone" in chat and 'src="Message/Media/a/pic.jpg"' in chat
    assert (case / "data/whatsapp/WhatsApp/Message/Media/a/pic.jpg").is_file()

def test_existing_backup_and_wrong_password(go, tmp_path):
    make_data.iphone(tmp_path / "b", "right")
    with pytest.raises(ToolError, match="Wrong backup password"):
        go("wrong", "--iphone-backup", str(tmp_path / "b"))

def test_no_consent_copies_nothing(go, tmp_path):
    code, _ = go("", answers=("no",))
    assert code == 1 and not (tmp_path / "out").exists()

def test_unsafe_names():
    assert safe_name("a:b?.jpg") == "a_b_.jpg" and safe_name("NUL.txt") == "_NUL.txt" and len(safe_name("ا" * 300).encode()) <= 200


def test_carver_recovers_deleted(tmp_path):
    import sqlite3
    from phonetrace import carve
    p = tmp_path / "msgstore.db"
    db = sqlite3.connect(p)
    db.execute("PRAGMA secure_delete=OFF")
    db.execute("CREATE TABLE message(_id INTEGER PRIMARY KEY, jid TEXT, from_me, timestamp, text_data TEXT, media)")
    for i in range(3000):
        db.execute("INSERT INTO message VALUES(?,?,?,?,?,?)", (i, f"+92300{i:04d}@s.whatsapp.net", i % 2,
                   1766400000000 + i, f"message {i}: meet me at the usual place after class", None))
    db.commit()
    db.executemany("DELETE FROM message WHERE _id=?", [(i,) for i in range(1000, 1200)])
    db.commit(); db.close()

    class FakeCase:
        def __init__(self): self.deleted = []
        def log(self, _): pass
    case = FakeCase()
    carve.recover(case, str(p), "WhatsApp (deleted)")
    texts = {r["text"] for r in case.deleted}
    expect = {f"message {i}: meet me at the usual place after class" for i in range(1000, 1200)}
    assert len(expect & texts) >= 100          # recovers the majority of deleted rows
    assert all(r["source"] == "WhatsApp (deleted)" for r in case.deleted)
    r = next(r for r in case.deleted if "message 1050" in r["text"])
    assert r["who"].startswith("+92300") and r["when"].startswith("2025-12")


def test_hashset_and_timeline(go, tmp_path, monkeypatch):
    make_data.android(tmp_path / "phone")
    monkeypatch.setenv("FAKE_PHONE", str(tmp_path / "phone")); monkeypatch.setenv("FAKE_CUT", "")
    monkeypatch.setattr(android, "find_adb", lambda: str(HERE / "fake_adb.py"))
    known = hashlib.sha256(make_data.JPG + b"4").hexdigest()           # the 'hidden_photo' file
    hashfile = tmp_path / "known.txt"
    hashfile.write_text(f"# known bad files\n{known},suspicious image\n" + "0" * 64 + ",never matches\n")
    code, case = go(make_data.KEY, "--hashset", str(hashfile))
    assert code == 0
    flagged = rows(case, "flagged_files")
    assert len(flagged) == 1 and flagged[0]["label"] == "suspicious image"
    assert flagged[0]["source_path"] == "Download/hidden_photo"
    timeline = rows(case, "timeline")
    assert len(timeline) >= 3 and timeline == sorted(timeline, key=lambda r: r["when"], reverse=True)
    assert any(r["event"] == "Message" for r in timeline)
    report = (case / "report.html").read_text(encoding="utf-8")
    assert 'id="search"' in report and "Search everything" in report


def test_aleapp_integration(go, tmp_path, monkeypatch):
    make_data.android(tmp_path / "phone")
    monkeypatch.setenv("FAKE_PHONE", str(tmp_path / "phone")); monkeypatch.setenv("FAKE_CUT", "")
    monkeypatch.setattr(android, "find_adb", lambda: str(HERE / "fake_adb.py"))
    code, case = go(make_data.KEY, "--aleapp", str(HERE / "fake_aleapp"))
    assert code == 0
    assert (case / "data/aleapp").rglob("index.html")
    report = (case / "report.html").read_text(encoding="utf-8")
    assert "ALEAPP app report" in report
    assert verify(case) == []        # the app report's files are hashed into the manifest too


def test_dashboard_controller(tmp_path, monkeypatch):
    import time
    from phonetrace import gui, android as amod
    make_data.android(tmp_path / "phone")
    monkeypatch.setenv("FAKE_PHONE", str(tmp_path / "phone")); monkeypatch.setenv("FAKE_CUT", "")
    monkeypatch.setattr(amod, "find_adb", lambda: str(HERE / "fake_adb.py"))
    c = gui.Controller()
    msg, kind = c.detect()
    assert kind == "android" and "Found" in msg

    # not ready until consent + case number
    assert c.problem_with({"consent": False, "case_number": "X"})
    assert c.problem_with({"consent": True, "case_number": " "})
    assert c.problem_with({"consent": True, "case_number": "C9"}) is None

    form = {"consent": True, "case_number": "DASH1", "examiner": "Mir", "owner": "Owner",
            "output": str(tmp_path / "out"), "wa_key": make_data.KEY}
    assert c.start(form, on_done=None) is None
    for _ in range(600):                 # wait up to 60s for the background thread
        if not c.busy and not c.report is None:
            break
        if not c.busy:
            break
        time.sleep(0.1)
    logs = []
    while not c.messages.empty():
        logs.append(c.messages.get())
    assert any(isinstance(m, tuple) and m[0] == "__done__" for m in logs)
    assert any("SMS messages" in m for m in logs if isinstance(m, str))
    report = tmp_path / "out" / "DASH1" / "report.html"
    assert report.is_file() and "PhoneTrace" in report.read_text(encoding="utf-8") and "Overview" in report.read_text(encoding="utf-8")
    assert verify(tmp_path / "out" / "DASH1") == []


def test_dashboard_window_builds(monkeypatch):
    """Build the whole window with a stand-in Tkinter, to catch wiring typos (no real display)."""
    import sys, types
    from unittest.mock import MagicMock

    class Var:
        def __init__(self, value=""): self._v = value
        def get(self): return self._v
        def set(self, v): self._v = v
        def trace_add(self, *a): pass

    tk = types.ModuleType("tkinter")
    for widget in ("Tk", "Label", "Frame", "Button", "Entry", "Checkbutton", "LabelFrame"):
        setattr(tk, widget, MagicMock(return_value=MagicMock()))
    tk.StringVar = Var
    tk.BooleanVar = lambda: Var(False)
    ttk = types.ModuleType("tkinter.ttk")
    for w in ("Progressbar", "Treeview", "Scrollbar", "Frame", "Style", "Notebook"):
        setattr(ttk, w, MagicMock(return_value=MagicMock()))
    fd = types.ModuleType("tkinter.filedialog"); fd.askdirectory = fd.askopenfilename = lambda **k: ""
    st = types.ModuleType("tkinter.scrolledtext"); st.ScrolledText = MagicMock(return_value=MagicMock())
    mb = types.ModuleType("tkinter.messagebox")
    for fn in ("showwarning", "showerror", "showinfo"):
        setattr(mb, fn, lambda *a, **k: None)
    tk.ttk, tk.filedialog, tk.scrolledtext, tk.messagebox = ttk, fd, st, mb
    monkeypatch.setitem(sys.modules, "tkinter", tk)
    monkeypatch.setitem(sys.modules, "tkinter.ttk", ttk)
    monkeypatch.setitem(sys.modules, "tkinter.filedialog", fd)
    monkeypatch.setitem(sys.modules, "tkinter.scrolledtext", st)
    monkeypatch.setitem(sys.modules, "tkinter.messagebox", mb)

    from phonetrace import gui
    gui.launch()        # builds every widget; mainloop() is a mock and returns at once


def test_load_results_from_case(tmp_path, monkeypatch):
    from phonetrace import gui, android as amod
    make_data.android(tmp_path / "phone")
    monkeypatch.setenv("FAKE_PHONE", str(tmp_path / "phone")); monkeypatch.setenv("FAKE_CUT", "")
    monkeypatch.setattr(amod, "find_adb", lambda: str(HERE / "fake_adb.py"))
    c = gui.Controller(); c.detect()
    form = {"consent": True, "case_number": "RES1", "examiner": "Mir", "owner": "O",
            "output": str(tmp_path / "out"), "wa_key": make_data.KEY}
    assert c.start(form, on_done=None) is None
    import time
    for _ in range(600):
        if not c.busy:
            break
        time.sleep(0.1)
    assert c.report is not None
    data = gui.load_results(tmp_path / "out" / "RES1")
    labels = {cat["label"]: cat["count"] for cat in data["categories"]}
    assert labels["Messages"] == 2 and labels["Contacts"] == 1 and labels["All files"] >= 10
    assert data["summary"]["device"]["System"] == "Android 15"
    assert any("Call log could not be read" in w for w in data["summary"]["warnings"])
    photos = next(c for c in data["categories"] if c["label"] == "Photos & videos")
    assert photos["tables"][0][2]        # has photo rows


def test_carver_is_fast_and_invents_nothing(tmp_path):
    """A phone's chat database has hundreds of MB, so the time per MB matters."""
    import sqlite3, time
    from phonetrace import carve
    p = tmp_path / "msgstore.db"
    db = sqlite3.connect(p)
    db.execute("PRAGMA secure_delete=OFF")
    db.execute("CREATE TABLE message(_id INTEGER PRIMARY KEY, chat, from_me, key_id, status, timestamp, text_data)")
    db.executemany("INSERT INTO message VALUES(?,1,0,?,0,?,?)", (
        (i, f"K{i:08}", 1766400000000 + i, f"message number {i} with some words in it") for i in range(30000)))
    db.commit()
    db.execute("DELETE FROM message WHERE _id % 50 = 0")
    db.commit(); db.close()
    class FakeCase:
        deleted = []
        def log(self, _): pass
    case = FakeCase()
    begin = time.time()
    carve.recover(case, str(p), "x")
    assert time.time() - begin < 30
    texts = {r["text"] for r in case.deleted}
    real = {f"message number {i} with some words in it" for i in range(0, 30000, 50)}
    assert texts <= real                       # nothing invented
    assert len(texts) >= 250                   # small row ids lose their header when they are deleted


def test_dashboard_sends_the_secret_to_the_right_place():
    from phonetrace import gui
    c = gui.Controller()
    form = {"consent": True, "case_number": "X", "wa_key": "my pass word"}
    c.kind = "android"
    assert c.build_params(form)["wa_key"] == "mypassword" and c.build_params(form)["password"] == ""
    c.kind = "iphone"
    assert c.build_params(form)["password"] == "my pass word" and c.build_params(form)["wa_key"] == ""
    c.kind = None
    assert c.build_params({**form, "backup": "folder"})["password"] == "my pass word"


def test_dashboard_opens_an_encrypted_iphone_backup(tmp_path, monkeypatch):
    import time
    from phonetrace import gui
    make_data.iphone(tmp_path / "b", "right pass")
    monkeypatch.setenv("PYTHONPATH", str(HERE / "fake_ios"))
    c = gui.Controller()
    assert c.start({"consent": True, "case_number": "I1", "output": str(tmp_path / "out"),
                    "backup": str(tmp_path / "b"), "wa_key": "right pass"}, on_done=None) is None
    for _ in range(600):
        if not c.busy:
            break
        time.sleep(0.1)
    assert c.report is not None, list(c.messages.queue)[-1]
    assert (tmp_path / "out/I1/data/calls.csv").is_file()


def test_the_real_window_opens(monkeypatch):
    """The test with the stand-in Tkinter accepts any option, a real window does not."""
    import os
    tkinter = pytest.importorskip("tkinter")
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        pytest.skip("needs a screen, for example: xvfb-run python -m pytest tests")
    from phonetrace import gui
    monkeypatch.setattr(tkinter.Tk, "mainloop", lambda self, n=0: (self.update(), self.destroy()))
    gui.launch()
