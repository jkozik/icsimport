# parse_ics.py
# Step 3: Parse an .ics file and display its contents in a readable format.

import os
import glob
from icalendar import Calendar
import datetime

DOWNLOADS_DIR = r'C:\Users\jackk\Downloads'

def find_newest_ics(directory):
    pattern = os.path.join(directory, '*.ics')
    files = glob.glob(pattern)
    if not files:
        return None
    return max(files, key=os.path.getmtime)

def parse_ics(filepath):
    with open(filepath, 'rb') as f:
        cal = Calendar.from_ical(f.read())

    events = []
    for component in cal.walk():
        if component.name == 'VEVENT':
            summary  = str(component.get('SUMMARY', 'No title'))
            location = str(component.get('LOCATION', ''))
            desc     = str(component.get('DESCRIPTION', ''))
            uid      = str(component.get('UID', ''))

            dtstart = component.get('DTSTART')
            dtend   = component.get('DTEND')

            start = dtstart.dt if dtstart else None
            end   = dtend.dt   if dtend   else None

            events.append({
                'summary':     summary,
                'start':       start,
                'end':         end,
                'location':    location,
                'description': desc,
                'uid':         uid,
            })
    return events

def format_dt(dt):
    if dt is None:
        return 'Unknown'
    if isinstance(dt, datetime.datetime):
        return dt.strftime('%Y-%m-%d %H:%M:%S %Z')
    if isinstance(dt, datetime.date):
        return dt.strftime('%Y-%m-%d') + ' (all-day)'
    return str(dt)

def main():
    ics_file = find_newest_ics(DOWNLOADS_DIR)
    if not ics_file:
        print(f"No .ics files found in {DOWNLOADS_DIR}")
        return

    print(f"Parsing: {ics_file}\n")
    events = parse_ics(ics_file)

    if not events:
        print("No events found in file.")
        return

    print(f"Found {len(events)} event(s):\n")
    for i, e in enumerate(events, 1):
        print(f"  Event {i}:")
        print(f"    Summary  : {e['summary']}")
        print(f"    Start    : {format_dt(e['start'])}")
        print(f"    End      : {format_dt(e['end'])}")
        if e['location']:
            print(f"    Location : {e['location']}")
        if e['description']:
            print(f"    Desc     : {e['description'][:80]}...")
        print(f"    UID      : {e['uid']}")
        print()

if __name__ == '__main__':
    main()



    