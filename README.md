# PhoneTrace

PhoneTrace collects the photos, files, messages, calls, contacts and WhatsApp chats from an Android phone or an iPhone over USB, and puts them in one report that opens offline. Every collected file gets a SHA-256 hash, so you can check later that nothing changed.

![Report overview for an invented phone](docs/report-overview.png)

Use it only on your own phone, or with the owner's written permission or legal authority. The tool asks for this before it starts. It does not bypass screen locks, passwords or encryption.

**Status:** the automatic tests use invented phones and backups, not real ones. Try it on a phone whose content you already know before you rely on it.

| Dashboard | Results |
|---|---|
| ![New case screen](docs/new-case.png) | ![Results screen](docs/results.png) |

| Deleted and recovered | Timeline |
|---|---|
| ![Deleted and recovered items](docs/report-deleted.png) | ![Timeline](docs/report-timeline.png) |

All names, numbers and pictures above are invented. The dashboard pictures were taken on Linux; the window follows the look of your own system.

## 1. Install (once)

1. Install Python 3.11 or newer. On Windows, get it from python.org.
2. For Android, install adb:
   - Windows: `winget install Google.PlatformTools`
   - macOS: `brew install android-platform-tools`
   - Ubuntu or Kali: `sudo apt install adb`
3. For iPhone on Windows, install **Apple Devices** or iTunes. On Linux: `sudo apt install usbmuxd`.

## 2. Prepare the phone (once)

**Android**
1. Settings > About phone > tap **Build number** 7 times.
2. Settings > Developer options > turn on **USB debugging**.
3. For chats: WhatsApp > Settings > Chats > Chat backup > End-to-end encrypted backup > use the **64-digit key**. Save the key, then tap **Back up**.

**iPhone**
1. Best result: in iTunes, Apple Devices or Finder, turn on **Encrypt local backup** and remember the password. Without it, iOS leaves out call and Safari history.
2. WhatsApp needs no key on iPhone.

## 3. Open the dashboard (no command line)

The easiest way is a window with buttons:

- Windows: double-click **`START_WINDOWS.bat`**. The first time it installs what it needs (a black window shows briefly), then the **PhoneTrace dashboard** opens. After that, no black window appears.
- Linux or macOS: run `./start_dashboard_linux_mac.sh`.

On Linux the window needs Tkinter: `sudo apt install python3-tk`.

The window has two screens:

**New case**: tick the permission box, fill in the case number and names, connect the unlocked phone, press **Detect phone**, enter the WhatsApp key (Android) or backup password (iPhone) if asked, then press **Start collection**. Progress shows live.

**Results**: when it finishes, the window shows a left-side category menu (Overview, Photos, Deleted & recovered, Messages, Calls, Contacts, Web history, Calendar, Timeline, Apps, Flagged files, All files). WhatsApp chats are in the full report. Click a category to see its data in a table; the search box filters it. Buttons at the top: **Open full report** (the visual report with photo galleries in your browser), **Open folder**, and **New case**.

You can also press **Open an existing case** on the first screen to browse the results of a case you collected earlier.

Prefer a single program file instead? See step 4.

## 4. Build PhoneTrace.exe (optional, Windows)

If you want a single program file instead of running Python:

1. Double-click `BUILD_EXE_WINDOWS.bat`. It needs internet and a few minutes.
2. When it finishes, your program is `dist\PhoneTrace.exe`. Double-click it: the dashboard opens with no black window.

The .exe is large (about 150 MB) because it carries Python and all the libraries inside it. It must be built on a Windows computer; a .exe cannot be built on Linux or Mac.

The .exe contains pymobiledevice3, which is under GPL-3.0. If you give the .exe to other people, the GPL terms apply to that file.

## 5. Command line (optional)

Power users can skip the dashboard: double-click `RUN_IN_TERMINAL_WINDOWS.bat`, or run `./start_linux_mac.sh`. It asks the same questions as text.

| Command option | Use |
|---|---|
| `--output D:\cases` | Save on another drive |
| `--iphone-backup FOLDER` | Read an existing iTunes/Finder backup |
| `--verify cases\CASE-1` | Check that no evidence file changed |
| `--hashset known.txt` | Flag files whose SHA-256 is in a list (one hash per line, optional `hash,label`) |
| `--aleapp C:\ALEAPP` | Parse Android apps with your copy of ALEAPP |
| `--ileapp C:\iLEAPP` | Parse iPhone apps with your copy of iLEAPP |

An iPhone needs free disk space of about 3 times the backup size.

## What it collects

| Data | Android | iPhone |
|---|---|---|
| Photos, videos, documents, SD card | Yes | Photos and app files in the backup |
| Hidden photos without an extension | Yes | Yes |
| Trash / Recently Deleted photos | If kept in shared storage | Yes |
| Previews left from missing photos | Yes | Yes |
| SMS | Yes | Yes, with iMessage and recently deleted ones |
| Calls | Yes | Encrypted backup only |
| Contacts, calendar | Yes | Yes |
| WhatsApp chats | With the 64-digit key | Yes |
| WhatsApp messages missing from the newest backup | Yes, if older backups open with the same key | No |
| Safari history | - | Encrypted backup only |

## Advanced analysis (automatic)

Every run also does this, with no extra setup:

- **Deleted records (carving).** Reads the raw bytes of SMS, call and WhatsApp databases and rebuilds rows that were deleted but not yet overwritten. In my tests on made-up databases, about 320 of 400 rows came back when a whole block was deleted together, but almost none when single messages were deleted here and there, because SQLite overwrites the start of each one. Treat a carved row as a lead, not as proof: fields such as the time or the number can be wrong. An empty result does not mean that nothing was deleted.
- **Timeline.** Puts every dated item: messages, calls, web visits, deleted records: into one list, newest first.
- **Search everything.** A search box at the top of the report filters every table at once. Type a number, a name or a word.
- **Hash matching.** With `--hashset`, any collected file on your list is flagged. Useful for finding known files by their fingerprint.

## App parsing with ALEAPP / iLEAPP (optional)

ALEAPP (Android) and iLEAPP (iPhone) are separate open-source tools that decode hundreds of apps (Instagram, Signal, Chrome, maps, and more). PhoneTrace does not include them. To use them:

1. Download ALEAPP from https://github.com/abrignoni/ALEAPP or iLEAPP from https://github.com/abrignoni/iLEAPP (use **Code > Download ZIP**, then unzip).
2. Run PhoneTrace with `--aleapp` or `--ileapp` pointing at that folder.

PhoneTrace runs it over the collected data and links its report inside your report.

## What it cannot do

- Bring back photos permanently deleted from a modern phone's internal storage. Their encryption keys are gone.
- Read private app data on Android without root (for example Instagram or Chrome history).
- Download photos that exist only in iCloud or Google Photos.
- Read MMS or RCS messages on Android.
- Some phone makers block SMS or call access. The report lists what was refused.

For deleted files on an SD card, take the card out and use PhotoRec. To read more app data, open the `files` folder in ALEAPP (Android) or `raw_backup` in iLEAPP (iPhone).

A preview without its original, or a message missing from a newer backup, does not prove that somebody deleted it on purpose. Disappearing messages, for example, look the same.

## Case folder

| Item | Content |
|---|---|
| `report.html` | The report |
| `files/` | Files copied from the phone |
| `raw_backup/` | Original iPhone backup |
| `data/` | CSV tables and WhatsApp chats |
| `manifest.csv`, `manifest.sha256` | Hash list, and the hash of that list |
| `activity_log.txt` | What the tool did, with times |

Case folders hold private data. Keep them on an encrypted drive and never upload them to GitHub.

## Tests

```
pip install -r requirements.txt pytest wa-crypt-tools
python -m pytest tests
```

The tests run on Linux and macOS and use invented phones. The test that opens the real window needs a screen; without one, use `xvfb-run python -m pytest tests`.

## Credits

PhoneTrace runs these projects as separate packages:

- [WhatsApp-Chat-Exporter](https://github.com/KnugiHK/Whatsapp-Chat-Exporter) (MIT)
- [iphone_backup_decrypt](https://github.com/jsharkey13/iphone_backup_decrypt) (MIT)
- [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) (GPL-3.0-or-later), run as a separate program

The deleted-record carver, timeline, search and hash matching are PhoneTrace's own code. ALEAPP and iLEAPP are run only if you add them.

PhoneTrace itself is under the MIT License.
