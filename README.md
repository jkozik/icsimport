# ICS Importer

A Python script that finds the newest `.ics` calendar file in your Downloads folder and imports it directly into Google Calendar — no browser required.

---

## Background

Whenever a meeting invitation or appointment arrives by email, the standard workflow is tedious: save the `.ics` attachment, open Google Calendar, navigate to Settings, find Import/Export, click Import, find the file, and confirm. It's repetitive and easy to skip.

This script replaces all of that with a double-click. It authenticates via the Google Calendar API using a locally stored token (so no 2FA prompts after the first run), checks for duplicates before importing, and handles timezone detection automatically.

---

## Requirements

- Python 3.11+
- A Google account with Google Calendar
- A Google Cloud project with the Calendar API enabled

---

## Installation

### 1. Google Cloud Setup

1. Go to [console.cloud.google.com](https://console.cloud.google.com) and create or select a project
2. Enable the **Google Calendar API** under APIs & Services → Library
3. Under APIs & Services → Credentials → OAuth, configure the consent screen (External, add your Gmail as a test user)
4. Create an **OAuth Client ID** (Desktop app), download the JSON, and rename it `credentials.json`
5. Place `credentials.json` in the project folder

### 2. Python Setup

```bash
python -m venv venv

# Windows
.\venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

### 3. First Run / Auth

```bash
python import_ics.py
```

On first run a browser tab opens asking you to authorize the app with your Google account. After you approve, a `token.json` is saved locally and future runs are silent — no browser, no 2FA.

> **Keep `credentials.json` and `token.json` private. They are excluded from git via `.gitignore`.**

### 4. Desktop Shortcut (Windows)

Run the following in PowerShell to create Desktop and Start Menu shortcuts:

```powershell
$WshShell = New-Object -ComObject WScript.Shell
$shortcutPath = "$env:USERPROFILE\Desktop\ICS Importer.lnk"
$Shortcut = $WshShell.CreateShortcut($shortcutPath)
$Shortcut.TargetPath = "C:\path\to\icsimport\run.bat"
$Shortcut.WorkingDirectory = "C:\path\to\icsimport"
$Shortcut.IconLocation = "C:\path\to\icsimport\calendar_fixed.ico, 0"
$Shortcut.Save()
Copy-Item $shortcutPath "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\ICS Importer.lnk"
```

To use a custom `.ico` created in Paint or another basic editor, convert it first:

```bash
python -c "from PIL import Image; img=Image.open('calendar.ico'); img.save('calendar_fixed.ico', format='ICO', sizes=[(256,256),(32,32),(16,16)])"
```

---

## Usage

Double-click `run.bat`, or from the terminal:

```bash
python import_ics.py
```

The script will:
1. Find the newest `.ics` file in `C:\Users\<you>\Downloads`
2. Display the event details
3. Prompt `[y/n]` before touching your calendar
4. Check for duplicates and skip if already imported
5. Import and return a direct link to the new calendar event

### Outlook invites and recurring meetings

- **Windows timezone names** — Outlook/Exchange invites label times with Windows zone names (e.g. `Central Standard Time`), which Google Calendar rejects. These are mapped to IANA names (e.g. `America/Chicago`) automatically.
- **Recurring series** — An invite with a repeat rule (`RRULE`, e.g. "3rd Monday of every month") is imported as a single recurring Google event, not one-off copies. Cancelled dates (`EXDATE`) are honored.
- **Moved occurrences** — Occurrences the organizer rescheduled (`RECURRENCE-ID`) are applied as changes to the series. If an invite contains only an update to one occurrence and the series is already on your calendar, that occurrence is updated in place.
- **Preview** — Before you confirm, the script lists the series' actual meeting dates for the next 12 months, with moved dates marked and times shown in the event's own timezone.
- **Duplicate detection** — Events are created with the invite's original UID (via the Calendar API's `import` call), so re-running on the same file skips what's already there.

---

## Configuration

At the top of `import_ics.py`:

| Variable | Default | Description |
|---|---|---|
| `DOWNLOADS_DIR` | `C:\Users\jackk\Downloads` | Where to look for `.ics` files |
| `TARGET_CALENDAR` | `jackkozik@gmail.com` | Which calendar to import into |
| `DEFAULT_TIMEZONE` | `America/Chicago` | Fallback if `.ics` has no timezone |

---

## Files

| File | Purpose |
|---|---|
| `import_ics.py` | Main script |
| `run.bat` | Double-click launcher |
| `run.ps1` | PowerShell launcher |
| `credentials.json` | Google OAuth credentials *(not committed)* |
| `token.json` | Saved auth token *(not committed)* |