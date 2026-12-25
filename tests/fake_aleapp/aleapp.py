#!/usr/bin/env python3
"""A stand-in for ALEAPP/iLEAPP: makes an output folder with an index.html, like the real tool."""
import sys
from pathlib import Path
args = dict(zip(sys.argv[1:], sys.argv[2:]))
out = Path(args["-o"]) / "ALEAPP_Reports_fake"
out.mkdir(parents=True, exist_ok=True)
n = sum(1 for _ in Path(args["-i"]).rglob("*"))
(out / "index.html").write_text(f"<html><body><h1>App report</h1><p>Scanned {n} items from {args['-i']}</p></body></html>")
