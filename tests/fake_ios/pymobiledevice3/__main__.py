"""A pretend pymobiledevice3 command, so the iPhone path can be tested without a phone."""
import json, os, shutil, sys
from pathlib import Path
a = sys.argv[1:]
if a[:2] == ["usbmux", "list"]:
    print(json.dumps(["UDID1"] if os.environ.get("FAKE_IPHONE") else []))
elif a[:2] == ["backup2", "backup"]:
    shutil.copytree(os.environ["FAKE_IPHONE"], Path(a[3]) / "UDID1")
elif a[:2] == ["afc", "pull"]:
    if a[3] != "/PhotoData/Thumbnails": sys.exit(1)
    for name in ("IMG_1.JPG", "IMG_9.JPG"):
        p = Path(a[4]) / "Thumbnails/V2/DCIM/100APPLE" / name / "5005.JPG"
        p.parent.mkdir(parents=True); p.write_bytes(b"\xff\xd8\xff\xe0thumb" + name.encode())
