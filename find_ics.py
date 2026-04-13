# find_ics.py
# Step 2: Find the newest .ics file in the Downloads folder.

import os
import glob

DOWNLOADS_DIR = r'C:\Users\jackk\Downloads'

def find_newest_ics(directory):
    pattern = os.path.join(directory, '*.ics')
    files = glob.glob(pattern)
    if not files:
        return None
    newest = max(files, key=os.path.getmtime)
    return newest

def main():
    ics_file = find_newest_ics(DOWNLOADS_DIR)
    if ics_file:
        mtime = os.path.getmtime(ics_file)
        import datetime
        dt = datetime.datetime.fromtimestamp(mtime)
        print(f"Newest .ics file found:")
        print(f"  Path : {ics_file}")
        print(f"  Modified: {dt.strftime('%Y-%m-%d %H:%M:%S')}")
    else:
        print(f"No .ics files found in {DOWNLOADS_DIR}")

if __name__ == '__main__':
    main()


    