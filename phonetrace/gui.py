"""The PhoneTrace dashboard: a window with buttons, so no command line is needed.

The logic lives in Controller, which has no Tkinter in it and is fully testable. The View
builds the actual window and wires its buttons to the Controller. Tkinter is imported only
when the window opens, so this module loads even where Tkinter is absent.
"""
import queue
import threading
from datetime import datetime
from pathlib import Path

from . import android, core, iphone
from .common import ToolError


class Controller:
    """All dashboard behaviour, independent of the window toolkit."""

    def __init__(self):
        self.adb = android.find_adb()
        self.kind = None          # "android" or "iphone"
        self.device = None
        self.messages = queue.Queue()
        self.busy = False
        self.report = None

    # -- device detection -----------------------------------------------------
    def environment_notes(self):
        notes = []
        if not self.adb:
            notes.append("adb not found — Android phones will not be detected (see README step 1).")
        if not iphone.installed():
            notes.append("pymobiledevice3 not installed — iPhones will not be detected.")
        return notes

    def detect(self):
        """Look for a connected phone. Returns a message for the screen."""
        found = core.detect(self.adb)
        ready = [f for f in found if f[0] in ("android", "iphone")]
        if len(ready) == 1:
            self.kind, self.device, name = ready[0]
            return f"Found: {name}", self.kind
        if len(ready) > 1:
            return "More than one phone connected — unplug the others.", None
        if any(f[0] == "android-locked" for f in found):
            return "Android seen — tap ALLOW on the phone, then Detect again.", None
        self.kind = self.device = None
        return "No phone found. Connect it by USB, unlock it, tap Allow/Trust, then Detect again.", None

    # -- validation -----------------------------------------------------------
    def problem_with(self, form):
        """Return a message if the form is not ready to start, else None."""
        if not form.get("consent"):
            return "Tick the permission box first."
        if not form.get("case_number", "").strip():
            return "Enter a case number."
        if not form.get("backup") and not self.kind:
            return "Detect a connected phone first (or choose an iPhone backup folder)."
        return None

    # -- running --------------------------------------------------------------
    def build_params(self, form):
        info = {"Case number": form["case_number"].strip(),
                "Examiner": form.get("examiner", "").strip(),
                "Phone owner": form.get("owner", "").strip(),
                "Permission confirmed": datetime.now().astimezone().isoformat(timespec="seconds"),
                "Tool": "PhoneTrace dashboard"}
        kind = "iphone" if form.get("backup") else self.kind
        secret = form.get("wa_key", "")          # one box in the window: WhatsApp key or iPhone backup password
        return dict(output=form.get("output") or "cases", info=info, kind=kind,
                    device=self.device, adb=self.adb, wa_key="".join(secret.split()) if kind == "android" else "",
                    password=secret if kind == "iphone" else "", backup=form.get("backup") or None,
                    aleapp=form.get("aleapp") or None, ileapp=form.get("ileapp") or None,
                    hashset=form.get("hashset") or None)

    def start(self, form, on_done):
        """Run the collection on a background thread; progress arrives via self.messages."""
        problem = self.problem_with(form)
        if problem:
            return problem
        params = self.build_params(form)
        self.busy, self.report = True, None

        def worker():
            try:
                self.report = core.run_case(params, on_log=self.messages.put)
                self.messages.put(("__done__", str(self.report)))
            except ToolError as e:
                self.messages.put(("__error__", str(e)))
            except Exception as e:                       # show any unexpected failure, don't vanish
                self.messages.put(("__error__", f"Unexpected error: {e}"))
            finally:
                self.busy = False
                if on_done:
                    on_done()
        threading.Thread(target=worker, daemon=True).start()
        return None


def launch():
    """Open the PhoneTrace window: a New case screen and a Results browser."""
    import webbrowser
    import tkinter as tk
    from tkinter import ttk, filedialog, scrolledtext, messagebox

    c = Controller()
    root = tk.Tk()
    root.title("PhoneTrace")
    root.geometry("980x720")
    root.minsize(820, 600)
    ACCENT = "#0b7a75"

    form_screen = tk.Frame(root)
    results_screen = tk.Frame(root)

    def show(screen):
        for s in (form_screen, results_screen):
            s.pack_forget()
        screen.pack(fill="both", expand=True)

    # ====================  NEW CASE SCREEN  ====================
    tk.Label(form_screen, text="PhoneTrace", font=("Segoe UI", 20, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
    tk.Label(form_screen, text="Create a case, connect a phone, and collect everything. Use only with the owner's permission.",
             fg="#666").pack(anchor="w", padx=16)

    consent = tk.BooleanVar()
    tk.Checkbutton(form_screen, variable=consent, wraplength=900, justify="left",
                   text="This is my own phone, or I have the owner's written permission or legal authority."
                   ).pack(anchor="w", padx=14, pady=8)

    form = {}
    grid = tk.Frame(form_screen); grid.pack(fill="x", padx=16)
    def field(row, label, default=""):
        tk.Label(grid, text=label, width=16, anchor="w").grid(row=row, column=0, sticky="w", pady=3)
        var = tk.StringVar(value=default)
        tk.Entry(grid, textvariable=var, width=54).grid(row=row, column=1, sticky="w")
        return var
    form["case_number"] = field(0, "Case number", datetime.now().strftime("CASE-%Y%m%d-%H%M"))
    form["examiner"] = field(1, "Your name")
    form["owner"] = field(2, "Phone owner")

    status = tk.StringVar(value="Connect a phone by USB, unlock it, then press Detect phone.")
    secret_label = tk.StringVar(value="WhatsApp key / backup password")
    def do_detect():
        msg, kind = c.detect()
        status.set(msg)
        secret_label.set("WhatsApp 64-digit key (Android)" if kind == "android"
                         else "iPhone backup password (if set)" if kind == "iphone"
                         else "WhatsApp key / backup password")
    row = tk.Frame(form_screen); row.pack(fill="x", padx=16, pady=(10, 2))
    tk.Button(row, text="\U0001F50C  Detect phone", command=do_detect).pack(side="left")
    tk.Label(form_screen, textvariable=status, fg=ACCENT).pack(anchor="w", padx=16)

    srow = tk.Frame(form_screen); srow.pack(fill="x", padx=16, pady=8)
    tk.Label(srow, textvariable=secret_label, width=30, anchor="w").grid(row=0, column=0, sticky="w")
    form["wa_key"] = tk.StringVar()
    tk.Entry(srow, textvariable=form["wa_key"], width=48, show="\u2022").grid(row=0, column=1, sticky="w")

    opt = tk.LabelFrame(form_screen, text="Optional"); opt.pack(fill="x", padx=16, pady=6)
    def picker(r, label, kind):
        tk.Label(opt, text=label, width=24, anchor="w").grid(row=r, column=0, sticky="w", pady=2)
        var = tk.StringVar()
        tk.Entry(opt, textvariable=var, width=40).grid(row=r, column=1, sticky="w")
        def browse():
            path = filedialog.askdirectory() if kind == "dir" else filedialog.askopenfilename()
            if path:
                var.set(path)
        tk.Button(opt, text="Browse\u2026", command=browse).grid(row=r, column=2, padx=4)
        return var
    form["output"] = picker(0, "Save results in", "dir"); form["output"].set("cases")
    form["backup"] = picker(1, "iPhone backup folder", "dir")
    form["hashset"] = picker(2, "Known-hash list (file)", "file")
    form["aleapp"] = picker(3, "ALEAPP folder (Android)", "dir")
    form["ileapp"] = picker(4, "iLEAPP folder (iPhone)", "dir")

    log = scrolledtext.ScrolledText(form_screen, height=9, font=("Consolas", 9))
    log.pack(fill="both", expand=True, padx=16, pady=6)
    bar = ttk.Progressbar(form_screen, mode="indeterminate")

    def read_form():
        d = {k: (v.get() if hasattr(v, "get") else v) for k, v in form.items()}
        d["consent"] = consent.get()
        return d

    btns = tk.Frame(form_screen); btns.pack(fill="x", padx=16, pady=(0, 12))
    start_btn = tk.Button(btns, text="\u25B6  Start collection", bg=ACCENT, fg="white",
                          font=("Segoe UI", 12, "bold"), command=lambda: do_start())
    start_btn.pack(side="left")
    tk.Button(btns, text="\U0001F4C2  Open an existing case\u2026", command=lambda: open_existing()).pack(side="left", padx=8)

    def pump():
        while not c.messages.empty():
            item = c.messages.get()
            if isinstance(item, tuple) and item[0] == "__done__":
                log.insert("end", "\n\u2705 Finished.\n"); bar.stop(); bar.pack_forget()
                start_btn.config(state="normal")
                show_results(item[1])
            elif isinstance(item, tuple) and item[0] == "__error__":
                log.insert("end", f"\n\u26D4 Stopped: {item[1]}\n"); bar.stop(); bar.pack_forget()
                start_btn.config(state="normal")
            else:
                log.insert("end", f"  {item}\n")
            log.see("end")
        root.after(150, pump)

    def do_start():
        log.delete("1.0", "end")
        problem = c.start(read_form(), on_done=None)
        if problem:
            messagebox.showwarning("PhoneTrace", problem); return
        start_btn.config(state="disabled")
        bar.pack(fill="x", padx=16); bar.start(12)
        log.insert("end", "Working\u2026 keep the phone unlocked and connected.\n")

    def open_existing():
        folder = filedialog.askdirectory(title="Choose a case folder")
        if not folder:
            return
        try:
            show_results(str(Path(folder) / "report.html"), case_root=folder)
        except Exception as e:
            messagebox.showerror("PhoneTrace", f"Not a finished case folder:\n{e}")

    for note in c.environment_notes():
        log.insert("end", f"Note: {note}\n")

    # ====================  RESULTS SCREEN  ====================
    top = tk.Frame(results_screen); top.pack(fill="x", padx=12, pady=10)
    case_title = tk.StringVar(value="PhoneTrace")
    tk.Label(top, textvariable=case_title, font=("Segoe UI", 15, "bold")).pack(side="left")
    tk.Button(top, text="\U0001F310  Open full report", command=lambda: ui["report"] and webbrowser.open(Path(ui["report"]).as_uri())).pack(side="right")
    tk.Button(top, text="\U0001F4C1  Open folder", command=lambda: ui["root"] and webbrowser.open(Path(ui["root"]).as_uri())).pack(side="right", padx=6)
    tk.Button(top, text="\u2795  New case", command=lambda: show(form_screen)).pack(side="right", padx=6)

    search = tk.StringVar()
    srch = tk.Frame(results_screen); srch.pack(fill="x", padx=12)
    tk.Label(srch, text="\U0001F50D").pack(side="left")
    tk.Entry(srch, textvariable=search).pack(side="left", fill="x", expand=True, padx=6)

    body = tk.Frame(results_screen); body.pack(fill="both", expand=True, padx=12, pady=8)
    nav = ttk.Treeview(body, show="tree", selectmode="browse")
    nav.pack(side="left", fill="y"); nav.column("#0", width=220)
    right = tk.Frame(body); right.pack(side="left", fill="both", expand=True, padx=(10, 0))
    table = ttk.Treeview(right, show="headings")
    vsb = ttk.Scrollbar(right, orient="vertical", command=table.yview)
    table.configure(yscrollcommand=vsb.set)
    vsb.pack(side="right", fill="y"); table.pack(side="left", fill="both", expand=True)

    ui = {"report": None, "root": None, "pages": {}, "rows": {}}

    def fill_table(columns, rows):
        table.delete(*table.get_children())
        table["columns"] = columns
        for col in columns:
            table.heading(col, text=col.replace("_", " "))
            table.column(col, width=max(90, min(360, 90 + len(col) * 8)), anchor="w")
        q = search.get().lower()
        shown = 0
        for r in rows:
            values = [str(r.get(col, "")) for col in columns]
            if q and q not in " ".join(values).lower():
                continue
            table.insert("", "end", values=values)
            shown += 1
            if shown >= 3000:
                break

    def on_select(_evt=None):
        sel = nav.selection()
        if sel and sel[0] in ui["pages"]:
            ui["current"] = ui["pages"][sel[0]]
            fill_table(*ui["current"])
    nav.bind("<<TreeviewSelect>>", on_select)
    search.trace_add("write", lambda *_: ui.get("current") and fill_table(*ui["current"]))

    def show_results(report_path, case_root=None):
        root_dir = case_root or str(Path(report_path).parent)
        data = load_results(root_dir)
        ui["report"], ui["root"], ui["pages"], ui["current"] = report_path, root_dir, {}, None
        case_title.set("PhoneTrace  \u2014  " + data["summary"]["info"].get("Case number", ""))
        nav.delete(*nav.get_children())

        s = data["summary"]
        over = [{"item": k, "value": str(v)} for k, v in {**s["info"], **{"\u2014 Phone \u2014": ""}, **s["device"]}.items()]
        for w in s.get("warnings", []):
            over.append({"item": "Note", "value": w})
        oid = nav.insert("", "end", text="\U0001F4F1  Overview")
        ui["pages"][oid] = (["item", "value"], over)

        for cat in data["categories"]:
            if cat["label"] == "Overview":
                continue
            label = f"{cat['label']}  ({cat['count']})"
            if len(cat["tables"]) <= 1:
                node = nav.insert("", "end", text=label)
                cols, rows = (cat["tables"][0][1], cat["tables"][0][2]) if cat["tables"] else ([], [])
                ui["pages"][node] = (cols, rows)
            else:
                parent = nav.insert("", "end", text=label, open=False)
                for title, cols, rows in cat["tables"]:
                    child = nav.insert(parent, "end", text=f"{title} ({len(rows)})")
                    ui["pages"][child] = (cols, rows)
        first = nav.get_children()
        if first:
            nav.selection_set(first[0]); on_select()
        show(results_screen)

    pump()
    show(form_screen)
    root.mainloop()


# ---- reading a finished case back into the window -----------------------------

CATEGORY_TABLES = {
    "Overview": [],
    "Photos & videos": [],
    "Deleted & recovered": ["deleted_records", "whatsapp_missing", "trash", "previews"],
    "Messages": ["messages"],
    "Calls": ["calls"],
    "Contacts": ["contacts"],
    "Web history": ["web_history"],
    "Calendar": ["calendar"],
    "Timeline": ["timeline"],
    "Apps": ["apps"],
    "Flagged files": ["flagged_files"],
    "All files": ["__files__"],
}


def load_results(case_root):
    """Read a finished case folder into a structure the window can show. Testable, no Tkinter."""
    import csv
    import json
    root = Path(case_root)
    summary = json.loads((root / "case.json").read_text(encoding="utf-8"))

    def read_csv(name):
        path = (root / "manifest.csv") if name == "__files__" else (root / "data" / f"{name}.csv")
        if not path.exists():
            return [], []
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        if name == "__files__":       # same files as the report: not the raw backup, not PhoneTrace's own results
            rows = [r for r in rows if r.get("category") not in ("raw", "result")]
        fields = list(rows[0].keys()) if rows else []
        return fields, rows

    photos = [r for r in read_csv("__files__")[1]
              if r.get("category") in ("image", "video") and "humbnail" not in r.get("stored_as", "")]
    result = {"summary": summary, "categories": []}
    for label, names in CATEGORY_TABLES.items():
        tables = []
        if label == "Photos & videos":
            tables.append(("Photos and videos", ["source_path", "category", "size", "modified"], photos))
        for name in names:
            fields, rows = read_csv(name)
            if rows or name in ("__files__",):
                title = "All files (with hash)" if name == "__files__" else \
                    summary.get("tables", {}).get(name, {}).get("title", name)
                tables.append((title, fields, rows))
        count = sum(len(t[2]) for t in tables)
        result["categories"].append(dict(label=label, count=count, tables=tables))
    return result
