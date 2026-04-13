# import_ics.py
# v3: Added timezone awareness - reads TZID from .ics instead of assuming UTC.

import os
import glob
import datetime
import pytz
from icalendar import Calendar
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

DOWNLOADS_DIR    = r'C:\Users\jackk\Downloads'
SCOPES           = ['https://www.googleapis.com/auth/calendar']
BASE_DIR         = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(BASE_DIR, 'credentials.json')
TOKEN_FILE       = os.path.join(BASE_DIR, 'token.json')
TARGET_CALENDAR  = 'jackkozik@gmail.com'

# Fallback timezone if none is found in the .ics file
DEFAULT_TIMEZONE = 'America/Chicago'

def get_credentials():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds.to_json())
    return creds

def find_newest_ics(directory):
    pattern = os.path.join(directory, '*.ics')
    files = glob.glob(pattern)
    if not files:
        return None
    return max(files, key=os.path.getmtime)

def resolve_timezone(dt, tzid_str=None):
    """Ensure a datetime is timezone-aware.
    Priority: 1) already has tzinfo, 2) TZID from .ics, 3) DEFAULT_TIMEZONE fallback."""
    if isinstance(dt, datetime.datetime):
        if dt.tzinfo is not None:
            return dt  # already aware (e.g. UTC from Z suffix)
        if tzid_str:
            try:
                tz = pytz.timezone(tzid_str)
                return tz.localize(dt)
            except pytz.exceptions.UnknownTimeZoneError:
                print(f"  Warning: unknown timezone '{tzid_str}', using {DEFAULT_TIMEZONE}")
        tz = pytz.timezone(DEFAULT_TIMEZONE)
        return tz.localize(dt)
    return dt  # date-only, no timezone needed

def parse_ics(filepath):
    with open(filepath, 'rb') as f:
        cal = Calendar.from_ical(f.read())

    # Try to read calendar-level timezone
    cal_timezone = None
    for component in cal.walk():
        if component.name == 'VTIMEZONE':
            cal_timezone = str(component.get('TZID', ''))
            break

    events = []
    for component in cal.walk():
        if component.name == 'VEVENT':
            summary  = str(component.get('SUMMARY', 'No title'))
            location = str(component.get('LOCATION', ''))
            desc     = str(component.get('DESCRIPTION', ''))
            uid      = str(component.get('UID', ''))

            dtstart  = component.get('DTSTART')
            dtend    = component.get('DTEND')

            # Extract TZID from the property parameters if present
            start_tzid = None
            end_tzid   = None
            if dtstart:
                start_tzid = str(dtstart.params.get('TZID', '')) or cal_timezone
            if dtend:
                end_tzid = str(dtend.params.get('TZID', '')) or cal_timezone

            start = resolve_timezone(dtstart.dt, start_tzid) if dtstart else None
            end   = resolve_timezone(dtend.dt,   end_tzid)   if dtend   else None

            events.append({
                'summary':     summary,
                'start':       start,
                'end':         end,
                'location':    location,
                'description': desc,
                'uid':         uid,
                'timezone':    start_tzid or DEFAULT_TIMEZONE,
            })
    return events

def format_dt(dt):
    if dt is None:
        return 'Unknown'
    if isinstance(dt, datetime.datetime):
        return dt.strftime('%Y-%m-%d %H:%M %Z')
    if isinstance(dt, datetime.date):
        return dt.strftime('%Y-%m-%d') + ' (all-day)'
    return str(dt)

def find_duplicate(service, calendar_id, uid):
    try:
        result = service.events().list(
            calendarId=calendar_id,
            iCalUID=uid,
            showDeleted=False
        ).execute()
        items = result.get('items', [])
        if items:
            return items[0]
    except Exception as e:
        print(f"  Warning: duplicate check failed: {e}")
    return None

def build_google_event(event):
    start = event['start']
    end   = event['end']
    tz    = event['timezone']

    if end is None or end == start:
        if isinstance(start, datetime.datetime):
            end = start + datetime.timedelta(hours=1)
        else:
            end = start + datetime.timedelta(days=1)

    if isinstance(start, datetime.date) and not isinstance(start, datetime.datetime):
        g_event = {
            'summary': event['summary'],
            'start':   {'date': start.isoformat()},
            'end':     {'date': end.isoformat()},
        }
    else:
        g_event = {
            'summary': event['summary'],
            'start':   {'dateTime': start.isoformat(), 'timeZone': tz},
            'end':     {'dateTime': end.isoformat(),   'timeZone': tz},
        }

    if event['location']:
        g_event['location'] = event['location']
    if event['description']:
        g_event['description'] = event['description']

    return g_event

def main():
    ics_file = find_newest_ics(DOWNLOADS_DIR)
    if not ics_file:
        print(f"No .ics files found in {DOWNLOADS_DIR}")
        return

    print(f"Found: {os.path.basename(ics_file)}\n")
    events = parse_ics(ics_file)

    if not events:
        print("No events found in file.")
        return

    print(f"Event(s) to import into calendar: {TARGET_CALENDAR}\n")
    for i, e in enumerate(events, 1):
        print(f"  [{i}] {e['summary']}")
        print(f"      Start    : {format_dt(e['start'])}")
        print(f"      End      : {format_dt(e['end'])}")
        print(f"      Timezone : {e['timezone']}")
        if e['location']:
            print(f"      Location : {e['location']}")
        print()

    answer = input("Import to Google Calendar? [y/n]: ").strip().lower()
    if answer != 'y':
        print("Aborted.")
        return

    print("\nAuthenticating...")
    creds   = get_credentials()
    service = build('calendar', 'v3', credentials=creds)

    for event in events:
        print(f"\nChecking for duplicates: {event['summary']}")
        duplicate = find_duplicate(service, TARGET_CALENDAR, event['uid'])

        if duplicate:
            existing_start = duplicate.get('start', {}).get('dateTime') or \
                             duplicate.get('start', {}).get('date', 'unknown date')
            print(f"  SKIPPED - already exists on calendar.")
            print(f"  Existing event start : {existing_start}")
            print(f"  Existing event link  : {duplicate.get('htmlLink')}")
            continue

        g_event = build_google_event(event)
        result  = service.events().insert(
            calendarId=TARGET_CALENDAR,
            body=g_event
        ).execute()
        print(f"  Imported : {result.get('summary')}")
        print(f"  Link     : {result.get('htmlLink')}")

    print("\nDone!")

if __name__ == '__main__':
    main()