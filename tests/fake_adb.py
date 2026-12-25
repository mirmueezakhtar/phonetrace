#!/usr/bin/env python3
"""A pretend adb, so the Android path can be tested without a phone. FAKE_PHONE holds sdcard/ and card/."""
import os, shutil, subprocess, sys
root = os.environ["FAKE_PHONE"]
args = sys.argv[1:]
if args == ["devices"]:
    print("List of devices attached\nFAKE1\tdevice\n"); sys.exit()
args = args[2:]                                   # drop -s SERIAL
real = lambda p: p.replace("/storage/1A2B-3C4D", root + "/card").replace("/sdcard", root + "/sdcard")
cmd = args[1] if len(args) > 1 else ""
if args[0] == "get-state":
    print("device")
elif args[0] == "pull":
    src = real(args[1])
    if "locked" in src or not os.path.isfile(src): sys.exit("adb: error: Permission denied")
    shutil.copy(src, args[2])
elif args[0] == "exec-out":
    limit = os.environ.get("FAKE_CUT")            # simulate a stream that breaks half way
    data = subprocess.run(["sh", "-c", real(cmd).replace("tar -cf -", "tar --exclude=locked.bin -cf -")], stdout=subprocess.PIPE).stdout
    sys.stdout.buffer.write(data[:int(limit)] if limit else data)
elif cmd == "getprop":
    print("[ro.product.model]: [Fake <b>One</b>]\n[ro.build.version.release]: [15]\n[ro.crypto.type]: [file]")
elif cmd.startswith("pm list"):
    print("package:com.whatsapp\npackage:com.example.app")
elif cmd == "ls /storage":
    print("1A2B-3C4D\nemulated\nself")
elif cmd.startswith("cd "):
    subprocess.run(["sh", "-c", real(cmd)])
elif "content://sms" in cmd:
    print("Row: 0 date=1766500000000, type=1, address=+923001234567, body=Hi, date=today, ok?\nRow: 7 fake\n<script>alert(1)</script>\nRow: 1 date=1766500001000, type=2, address=1234, body=سلام")
elif "call_log" in cmd:
    print("Error while accessing provider:call_log\njava.lang.SecurityException: Permission Denial", file=sys.stderr)
elif "contacts" in cmd:
    print("Row: 0 data1=+923001234567, display_name=Ali, Khan")
elif "calendar" in cmd:
    print("No result found.")
elif "media/external/file" in cmd:
    print("Row: 0 _id=10\nRow: 1 _id=11")
