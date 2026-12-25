"""Run the bundled sub-tools (WhatsApp exporter, pymobiledevice3) in a child process.

In development that child is 'python -m ...'. In a packaged build there is no separate
Python, so the frozen executable re-runs itself with a marker first argument and dispatches
here. Either way the parent builds the command with child_cmd(); the shape is identical, so
the same code path is used and tested in both modes.
"""
import sys

WTS = "__wtsexporter__"      # marker: run the WhatsApp-Chat-Exporter
PMD = "__pymobiledevice3__"  # marker: run pymobiledevice3


def frozen():
    return getattr(sys, "frozen", False)


def child_cmd(which):
    """The command prefix the parent uses to launch a sub-tool."""
    if frozen():
        return [sys.executable, {"wts": WTS, "pmd": PMD}[which]]
    return {"wts": [sys.executable, "-c", _WTS_RUNNER], "pmd": [sys.executable, "-m", "pymobiledevice3"]}[which]


# The exporter reads its key from stdin so it never appears in the process list.
_WTS_RUNNER = ("import sys; k = sys.stdin.readline().strip(); sys.argv = ['wtsexporter'] + sys.argv[1:] + "
               "(['-k', k] if k else []); from Whatsapp_Chat_Exporter.__main__ import main; main()")


def dispatch():
    """Inside a frozen build, handle a self-re-run. Returns True if it handled one."""
    if len(sys.argv) < 2 or sys.argv[1] not in (WTS, PMD):
        return False
    marker, rest = sys.argv[1], sys.argv[2:]
    if marker == WTS:
        key = sys.stdin.readline().strip()
        sys.argv = ["wtsexporter"] + rest + (["-k", key] if key else [])
        from Whatsapp_Chat_Exporter.__main__ import main
        main()
    else:
        sys.argv = ["pymobiledevice3"] + rest
        from pymobiledevice3.__main__ import cli
        cli()
    return True
