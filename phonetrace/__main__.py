"""Command line entry point: python -m phonetrace"""
import argparse
import getpass
import re
import sys
import time
import webbrowser
from datetime import datetime

from . import __version__, android, core, iphone
from .common import ToolError, verify

CONSENT = """
PhoneTrace {v}
This tool copies private data from a phone. Continue only if this is your own
phone, or you have the owner's written permission or legal authority."""


def ask(question, default=""):
    return input(f"{question}{f' [{default}]' if default else ''}: ").strip() or default


def wait_for_phone(adb):
    """Wait until one phone is ready. Returns ('android'|'iphone', id)."""
    print("\nConnect the phone with a USB cable and unlock it.")
    last = ""
    while True:
        droids = android.devices(adb)
        ready = [("android", s, s) for s, state in droids if state == "device"]
        ready += [("iphone", udid, udid) for udid in iphone.devices()]
        if len(ready) == 1:
            return ready[0][:2]
        if ready:
            for n, r in enumerate(ready, 1):
                print(f"  {n}. {r[0]} {r[2]}")
            pick = ask("More than one phone is connected. Number", "1")
            if pick.isdigit() and 1 <= int(pick) <= len(ready):
                return ready[int(pick) - 1][:2]
            continue
        hint = "Tap ALLOW on the Android phone." if any(s == "unauthorized" for _, s in droids) else (
            "Waiting. Android: turn on USB debugging. iPhone: tap Trust.")
        if hint != last:
            print("  " + hint)
            last = hint
        time.sleep(3)


def secret(prompt, pattern=None):
    while True:
        value = getpass.getpass(prompt + " (hidden, Enter to skip): ")
        if pattern:
            value = re.sub(r"\s", "", value)
        if not value or not pattern or re.fullmatch(pattern, value):
            return value
        print("  That does not look right. The key has 64 characters, 0-9 and a-f.")


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")     # old Windows consoles cannot print every file name
    ap = argparse.ArgumentParser(prog="phonetrace", description="Copy and report the data on a phone, with consent.")
    ap.add_argument("--output", default="cases", help="folder for case results (default: cases)")
    ap.add_argument("--iphone-backup", metavar="FOLDER", help="read an existing iTunes/Finder backup folder")
    ap.add_argument("--aleapp", metavar="FOLDER", help="path to a cloned ALEAPP folder, to parse Android apps")
    ap.add_argument("--ileapp", metavar="FOLDER", help="path to a cloned iLEAPP folder, to parse iPhone apps")
    ap.add_argument("--hashset", metavar="FILE", help="flag files whose SHA-256 is in this list (one hash per line)")
    ap.add_argument("--verify", metavar="CASE", help="check that a finished case has not changed")
    ap.add_argument("--no-open", action="store_true", help="do not open the report at the end")
    ap.add_argument("--gui", action="store_true", help="open the dashboard window instead of asking here")
    args = ap.parse_args()
    if args.gui:
        from . import gui
        gui.launch()
        return 0
    if args.verify:
        problems = verify(args.verify)
        print("\n".join(problems) or "OK: every file matches its original hash.")
        return 1 if problems else 0

    print(CONSENT.format(v=__version__))
    if ask("Type YES to confirm").upper() != "YES":
        print("Stopped. Nothing was copied.")
        return 1
    started = datetime.now().astimezone()
    info = {"Case number": ask("Case number", started.strftime("CASE-%Y%m%d-%H%M%S")), "Examiner": ask("Your name"),
            "Phone owner": ask("Phone owner"), "Permission confirmed": started.isoformat(timespec="seconds"),
            "Tool": f"PhoneTrace {__version__}"}
    adb = android.find_adb()
    if not adb and not args.iphone_backup:
        print("  adb was not found, so Android phones will not be detected. See README, step 1.")
    if not iphone.installed() and not args.iphone_backup:
        print("  pymobiledevice3 is not installed, so iPhones will not be detected. See README, step 1.")
    kind, device = ("iphone", None) if args.iphone_backup else wait_for_phone(adb)
    key = password = ""
    if kind == "android":
        key = secret("WhatsApp 64-digit backup key", r"[0-9a-fA-F]{64}")
    else:
        password = secret("iPhone backup password, if one is set")

    params = dict(output=args.output, info=info, kind=kind, device=device, adb=adb,
                  wa_key=key, password=password, backup=args.iphone_backup,
                  aleapp=args.aleapp, ileapp=args.ileapp, hashset=args.hashset)
    out = core.run_case(params, on_log=lambda t: print(f"  {t}"))
    if not args.no_open:
        webbrowser.open(out.as_uri())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ToolError as err:
        sys.exit(f"\nSTOPPED: {err}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped by user. The case folder is incomplete.")
