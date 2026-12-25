"""Optional app-artifact parsing with ALEAPP (Android) and iLEAPP (iPhone).

These are large, separate open-source projects that decode hundreds of apps
(Instagram, Signal, Chrome, maps, and so on). PhoneTrace does not bundle them;
it runs the copy you point it to and links its report. Get them here:
  ALEAPP  https://github.com/abrignoni/ALEAPP
  iLEAPP  https://github.com/abrignoni/iLEAPP
Clone either, then pass its folder with --aleapp or --ileapp.
"""
import subprocess
import sys
from pathlib import Path


def _runner(folder, script):
    """Return the command to launch ALEAPP/iLEAPP from a cloned repo folder, or None."""
    if not folder:
        return None
    folder = Path(folder)
    for name in (script, script.replace(".py", "GUI.py")):
        if (folder / name).is_file():
            return [sys.executable, str(folder / name)]
    return None


def run(case, folder, script, label, input_path, input_type):
    """Run ALEAPP or iLEAPP over collected data and link its HTML report into the case."""
    cmd = _runner(folder, script)
    if not cmd:
        if folder:
            case.warn(f"{label} was not found in {folder}; skipped app parsing")
        return
    if not Path(input_path).exists():
        return
    out = case.root / "data" / label.lower()
    out.mkdir(parents=True, exist_ok=True)
    case.log(f"Running {label} over {Path(input_path).name} (this can take a while)")
    try:
        proc = subprocess.run(cmd + ["-t", input_type, "-i", str(input_path), "-o", str(out)],
                              capture_output=True, timeout=7200, text=True, errors="replace")
    except subprocess.TimeoutExpired:
        return case.warn(f"{label} took too long and was stopped")
    reports = sorted(out.rglob("index.html")) + sorted(out.rglob("*.html"))
    if proc.returncode == 0 and reports:
        for p in sorted(x for x in out.rglob("*") if x.is_file()):
            case.adopt(p, f"({label})", None, label, "result")
        rel = reports[0].relative_to(case.root).as_posix()
        case.links.append((f"{label} app report", [("Open the full app-artifact report", rel)]))
        case.log(f"{label}: report ready")
    else:
        case.warn(f"{label} did not produce a report (exit {proc.returncode}); "
                  f"check that its folder and dependencies are set up")
