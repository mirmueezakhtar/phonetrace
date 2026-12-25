# PyInstaller spec — builds a single-file PhoneTrace executable.
# Build:  pyinstaller phonetrace.spec    (makes dist/PhoneTrace.exe on Windows)
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hiddenimports = [], [], []
# These libraries load their parts dynamically, so pull everything in.
for pkg in ("Whatsapp_Chat_Exporter", "wa_crypt_tools", "iphone_backup_decrypt", "pymobiledevice3"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hiddenimports += h
    except Exception:
        pass
hiddenimports += collect_submodules("phonetrace")

a = Analysis(["phonetrace_app.py"], pathex=["."], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="PhoneTrace",
          console=False, upx=False, onefile=True)
