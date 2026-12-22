"""Double-click to open the sample portal, filled with invented companies. No black window appears."""
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))


def tell(text):
    """A message box, because there is no window to print in."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, "vcbench", 0x40)
    except Exception:
        print(text, file=sys.__stderr__ or sys.stderr)


if not os.path.isdir(os.path.join(HERE, "vcbench")):
    tell("Please unzip the folder first: right-click the zip file, choose Extract All, and open this file from the new folder.")
elif sys.version_info < (3, 9):
    tell("vcbench needs Python 3.9 or newer. Get it from python.org, then open this file again.")
else:
    sys.path.insert(0, HERE)
    os.chdir(HERE)
    log = os.path.join(os.environ.get("VCBENCH_DATA", os.path.join(HERE, "data")), "portal.log")
    try:
        if sys.stdout is None or sys.stderr is None:  # without a window there is nowhere to print, so keep a log
            os.makedirs(os.path.dirname(log), exist_ok=True)
            sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
        from vcbench.cli import main
        main(["demo"] + sys.argv[1:])
    except SystemExit as e:
        if e.code not in (None, 0):
            tell(str(e.code))
    except Exception as e:
        traceback.print_exc()
        tell(f"vcbench could not start: {e}\n\nDetails are in {log}")
