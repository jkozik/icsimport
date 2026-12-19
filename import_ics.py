# import_ics.py
# v6: Recurring events. RRULE/EXDATE are sent to Google as a recurring series, and
#     VEVENTs with RECURRENCE-ID are applied as exceptions to that series instead
#     of being imported as separate one-off events. Events are created with
#     events.import so the ICS UID is kept and duplicate detection works.
# v5: Map Windows timezone names (Outlook/Exchange invites, e.g. "Central Standard
#     Time") to IANA names (e.g. "America/Chicago"); Google Calendar rejects the former.
# v4: Added ICS sanitizer to handle malformed line folding in DESCRIPTION fields.
#     Some calendar generators (e.g. Zoom/event registration tools) emit lines like
#     "Meeting link: https://..." without the leading whitespace required by RFC 5545
#     to mark them as continuations of the previous property. Strict parsers reject
#     these; this version re-attaches them before parsing.

import os
import re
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

def sanitize_ics(raw: str) -> str:
    """Re-attach orphaned continuation lines that are missing their leading whitespace.

    RFC 5545 requires that wrapped (folded) lines begin with a space or tab.
    Some generators omit this, causing strict parsers to treat the continuation
    as a new (invalid) property name.  This function detects lines that don't
    start a valid property and folds them back onto the previous line.

    Example of broken ICS content this fixes:
        DESCRIPTION:Join us for a book club session on Kubernetes Autoscaling
        Meeting link: https://zoom.us/j/...
        Meeting password: 680761

    The "Meeting link:" and "Meeting password:" lines lack the leading space
    that would mark them as DESCRIPTION continuations.
    """
    lines = raw.splitlines()
    fixed = []
    # A valid RFC 5545 content line starts with a recognized token: letters,
    # digits, or hyphens only (no spaces) followed by : or ;
    valid_property = re.compile(r'^[A-Za-z0-9\-]+[:;]')

    for line in lines:
        if not line:
            # Preserve blank lines (e.g. between components)
            fixed.append(line)
            continue

        if line[0].isspace():
            # Already a proper folded continuation — keep as-is
            fixed.append(line)
        elif valid_property.match(line):
            # Looks like a legitimate property name — new line
            fixed.append(line)
        else:
            # Doesn't start with whitespace and isn't a valid property:
            # treat as an unfolded continuation of the previous line.
            if fixed:
                print(f"  [sanitize] Re-attaching orphaned line: {line[:60]!r}")
                fixed[-1] += ' ' + line
            else:
                # Nothing to attach to — drop it
                print(f"  [sanitize] Dropping unparseable leading line: {line[:60]!r}")

    return '\r\n'.join(fixed)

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

def normalize_tzid(tzid_str):
    """Convert a TZID to an IANA name Google Calendar accepts.

    Outlook/Exchange invites use Windows zone names such as
    "Central Standard Time", which Google rejects. Map those to IANA
    (e.g. "America/Chicago"); fall back to DEFAULT_TIMEZONE if unknown."""
    if not tzid_str:
        return None
    tzid_str = tzid_str.strip().strip('"')
    if tzid_str in pytz.all_timezones_set:
        return tzid_str
    try:
        from icalendar.timezone.windows_to_olson import WINDOWS_TO_OLSON
        if tzid_str in WINDOWS_TO_OLSON:
            return WINDOWS_TO_OLSON[tzid_str]
    except ImportError:
        pass
    print(f"  Warning: unrecognized timezone '{tzid_str}', using {DEFAULT_TIMEZONE}")
    return DEFAULT_TIMEZONE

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
    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        raw = f.read()

    raw = sanitize_ics(raw)
    cal = Calendar.from_ical(raw)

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
            start_tzid = normalize_tzid(start_tzid)
            end_tzid   = normalize_tzid(end_tzid)

            start = resolve_timezone(dtstart.dt, start_tzid) if dtstart else None
            end   = resolve_timezone(dtend.dt,   end_tzid)   if dtend   else None

            # Recurrence: the series master carries RRULE (and optional EXDATEs);
            # modified occurrences are separate VEVENTs with the same UID and a
            # RECURRENCE-ID naming the original occurrence they replace.
            rrule     = component.get('RRULE')
            rrule_str = rrule.to_ical().decode() if rrule else None
            exdates   = []
            ex = component.get('EXDATE')
            if ex is not None:
                for exlist in (ex if isinstance(ex, list) else [ex]):
                    for d in exlist.dts:
                        exdates.append(resolve_timezone(d.dt, start_tzid))
            rid = component.get('RECURRENCE-ID')
            recurrence_id = None
            if rid:
                rid_tzid = normalize_tzid(str(rid.params.get('TZID', '')) or cal_timezone)
                recurrence_id = resolve_timezone(rid.dt, rid_tzid)

            events.append({
                'summary':     summary,
                'start':       start,
                'end':         end,
                'location':    location,
                'description': desc,
                'uid':         uid,
                'timezone':    start_tzid or DEFAULT_TIMEZONE,
                'rrule':       rrule_str,
                'exdates':     exdates,
                'recurrence_id': recurrence_id,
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

def to_tz(dt, tz_name):
    """Show an aware datetime in the event's own timezone (e.g. UTC -> Central)."""
    if isinstance(dt, datetime.datetime) and dt.tzinfo is not None and tz_name:
        try:
            return dt.astimezone(pytz.timezone(tz_name))
        except pytz.exceptions.UnknownTimeZoneError:
            pass
    return dt

def print_series_preview(master, overrides, months=12):
    """Print the actual meeting dates of a recurring series for the next
    `months` months, with moved occurrences applied and marked."""
    from dateutil.rrule import rrulestr
    start = master['start']
    if not isinstance(start, datetime.datetime):
        print(f"      Repeats  : {master['rrule']}")
        return
    tz = pytz.timezone(master['timezone'])
    local_start = start.astimezone(tz)
    # Expand in local wall-clock time so DST changes keep the same hour.
    rule = rrulestr(master['rrule'], dtstart=local_start.replace(tzinfo=None))
    horizon = local_start.replace(tzinfo=None) + datetime.timedelta(days=30 * months)
    excluded = {d.astimezone(tz).replace(tzinfo=None) for d in master['exdates']
                if isinstance(d, datetime.datetime)}
    moved = {o['recurrence_id'].astimezone(tz).replace(tzinfo=None): o for o in overrides
             if isinstance(o['recurrence_id'], datetime.datetime)}

    dates = []
    for occ in rule.between(local_start.replace(tzinfo=None), horizon, inc=True):
        if occ in excluded:
            continue
        if occ in moved:
            new = moved[occ]['start'].astimezone(tz)
            dates.append((new.replace(tzinfo=None), f"(moved from {occ:%b %d})"))
        else:
            dates.append((occ, ''))
    dates.sort()

    open_ended = 'UNTIL=' not in master['rrule'] and 'COUNT=' not in master['rrule']
    print(f"      Repeats  : {master['rrule']}"
          f"{'  (no end date)' if open_ended else ''}")
    print(f"      Meetings in the next {months} months ({len(dates)}):")
    for d, note in dates:
        print(f"        {d:%a %Y-%m-%d %H:%M} {note}".rstrip())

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

    if event.get('rrule'):
        recurrence = ['RRULE:' + event['rrule']]
        for d in event.get('exdates', []):
            if isinstance(d, datetime.datetime):
                recurrence.append('EXDATE:' + d.astimezone(pytz.utc).strftime('%Y%m%dT%H%M%SZ'))
            else:
                recurrence.append('EXDATE;VALUE=DATE:' + d.strftime('%Y%m%d'))
        g_event['recurrence'] = recurrence

    return g_event

def apply_override(service, calendar_id, master_id, override):
    """Move/modify one occurrence of a recurring Google event to match an
    ICS VEVENT that has a RECURRENCE-ID."""
    rid = override['recurrence_id']
    label = format_dt(rid)
    items = service.events().instances(
        calendarId=calendar_id,
        eventId=master_id,
        originalStart=rid.isoformat(),
        showDeleted=True,
    ).execute().get('items', [])
    if not items:
        print(f"  Warning: no occurrence found for {label}; exception not applied")
        return
    body = build_google_event(override)
    patch = {k: body[k] for k in ('summary', 'start', 'end', 'location', 'description') if k in body}
    patch['status'] = 'confirmed'
    service.events().patch(calendarId=calendar_id, eventId=items[0]['id'], body=patch).execute()
    print(f"  Exception: {label} -> {format_dt(override['start'])}")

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
    preview_uids = {e['uid'] for e in events if e['recurrence_id'] is None}
    shown = [e for e in events
             if e['recurrence_id'] is None or e['uid'] not in preview_uids]
    for i, e in enumerate(shown, 1):
        tz = e['timezone']
        print(f"  [{i}] {e['summary']}")
        print(f"      Start    : {format_dt(to_tz(e['start'], tz))}")
        print(f"      End      : {format_dt(to_tz(e['end'], tz))}")
        print(f"      Timezone : {tz}")
        if e['location']:
            print(f"      Location : {e['location']}")
        if e['rrule']:
            overrides = [o for o in events
                         if o['uid'] == e['uid'] and o['recurrence_id'] is not None]
            print_series_preview(e, overrides)
        if e['recurrence_id']:
            print(f"      Changes  : the {format_dt(to_tz(e['recurrence_id'], tz))} "
                  f"occurrence of a recurring series")
        print()

    answer = input("Import to Google Calendar? [y/n]: ").strip().lower()
    if answer != 'y':
        print("Aborted.")
        return

    print("\nAuthenticating...")
    creds   = get_credentials()
    service = build('calendar', 'v3', credentials=creds)

    master_uids = {e['uid'] for e in events if e['recurrence_id'] is None}

    for event in events:
        if event['recurrence_id'] is not None:
            if event['uid'] in master_uids:
                continue  # applied below, together with its series master
            # Exception without its series in this file (e.g. an Outlook update
            # for one occurrence): apply it to the series if already on the calendar.
            print(f"\nSingle-occurrence update: {event['summary']}")
            series = find_duplicate(service, TARGET_CALENDAR, event['uid'])
            if series and series.get('recurrence'):
                apply_override(service, TARGET_CALENDAR, series['id'], event)
            else:
                result = service.events().insert(
                    calendarId=TARGET_CALENDAR,
                    body=build_google_event(event)
                ).execute()
                print(f"  Series not on calendar; imported as a one-off event.")
                print(f"  Link     : {result.get('htmlLink')}")
            continue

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
        if event['uid']:
            # import (not insert) keeps the ICS UID, so the duplicate check
            # above recognizes this event on later runs.
            g_event['iCalUID'] = event['uid']
            result = service.events().import_(
                calendarId=TARGET_CALENDAR,
                body=g_event
            ).execute()
        else:
            result = service.events().insert(
                calendarId=TARGET_CALENDAR,
                body=g_event
            ).execute()
        print(f"  Imported : {result.get('summary')}")
        print(f"  Link     : {result.get('htmlLink')}")

        if event['rrule']:
            for ov in events:
                if ov['uid'] == event['uid'] and ov['recurrence_id'] is not None:
                    apply_override(service, TARGET_CALENDAR, result['id'], ov)

    print("\nDone!")

if __name__ == '__main__':
    main()