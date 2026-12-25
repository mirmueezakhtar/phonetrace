"""Entry point for the packaged app (PyInstaller needs a script file, not 'python -m')."""
import sys
from phonetrace._children import dispatch
from phonetrace.__main__ import main
from phonetrace.common import ToolError
if __name__ == "__main__":
    if dispatch():
        sys.exit(0)
    if len(sys.argv) == 1:                      # double-clicked: open the dashboard
        from phonetrace import gui
        gui.launch()
        sys.exit(0)
    try:
        sys.exit(main())
    except ToolError as err:
        print(f"\nSTOPPED: {err}")
        input("Press Enter to close.")
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped by user.")
