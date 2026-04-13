# auth_test.py
# Step 1: Verify OAuth credentials and list your calendars.
# On first run, a browser tab will open asking you to authorize the app.
# After that, token.json is saved and future runs skip the browser step.

import os
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

SCOPES = ['https://www.googleapis.com/auth/calendar']
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CREDENTIALS_FILE = os.path.join(BASE_DIR, 'credentials.json')
TOKEN_FILE = os.path.join(BASE_DIR, 'token.json')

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

def main():
    print("Authenticating...")
    creds = get_credentials()
    service = build('calendar', 'v3', credentials=creds)

    print("\nAuth successful! Your calendars:\n")
    calendars = service.calendarList().list().execute()
    for cal in calendars.get('items', []):
        primary = " <-- PRIMARY" if cal.get('primary') else ""
        print(f"  {cal['summary']}{primary}")
        print(f"    ID: {cal['id']}")

if __name__ == '__main__':
    main()