"""The single collection engine used by both the dashboard (window) and the command line.

Everything that actually copies and analyses a phone lives here. The two front ends only
gather the settings (a dashboard with buttons, or questions in a terminal) and then call
run_case(). Progress is sent to the on_log callback so a window can show it live.
"""
from pathlib import Path

from . import analyze, android, apps, iphone, whatsapp
from .common import Case, ToolError, safe_name


def detect(adb):
    """What is connected right now. Returns a list of (kind, device_id, nice_name)."""
    found = []
    for serial, state in android.devices(adb):
        if state == "device":
            found.append(("android", serial, f"Android ({serial})"))
        elif state == "unauthorized":
            found.append(("android-locked", serial, "Android — tap ALLOW on the phone"))
    for udid in iphone.devices():
        found.append(("iphone", udid, f"iPhone ({udid[:8]}…)"))
    return found


def run_case(params, on_log=None):
    """Collect and analyse one phone. `params` is a plain dict (see the dashboard or CLI).

    Returns the path to the finished report. Raises ToolError for problems the user can fix.
    """
    root = Path(params["output"]) / safe_name(params["info"]["Case number"])
    if root.exists():
        raise ToolError(f"{root} already exists. Use another case number.")
    case = Case(root, params["info"])
    case.on_log = on_log
    try:
        case.log(f"Permission confirmed by examiner: {params['info'].get('Examiner') or '(no name)'}")
        if params["kind"] == "android":
            android.Android(case, params["adb"], params["device"]).collect()
            whatsapp.android(case, params.get("wa_key", ""))
            apps.run(case, params.get("aleapp"), "aleapp.py", "ALEAPP", case.root / "files" / "phone", "fs")
        else:
            phone = iphone.IPhone(case, params.get("device"), params.get("backup"), params.get("password"))
            phone.collect()
            whatsapp.iphone(case, phone.index)
            apps.run(case, params.get("ileapp"), "ileapp.py", "iLEAPP", phone.backup, "itunes")
        if params.get("hashset"):
            analyze.match_hashes(case, params["hashset"])
        analyze.build_timeline(case)
        from datetime import datetime
        case.info["Finished"] = datetime.now().astimezone().isoformat(timespec="seconds")
        from . import report
        out = report.write(case, case.finish())
        case.log(f"Done. Report: {out}")
        return out
    finally:
        case.close()
