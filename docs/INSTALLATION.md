# Installation and first run

## Requirements

Python 3.12, Git (or an authorized repository ZIP download), an Instagram account you control, and a JSON relationship export. Use a separate local installation for each account. The current database is not designed for multiple account owners.

## Install

Clone the repository as shown in the [README](../README.md), or extract the ZIP into a local folder. Open a terminal in that folder.

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install streamlit pandas plotly pytest
```

If activation is blocked, use `.\.venv\Scripts\python.exe` instead of `python` in subsequent commands.

macOS/Linux (not independently tested):

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install streamlit pandas plotly pytest
```

## Import your export

In Instagram Accounts Center, find the option to export/download your information. Select your Instagram account, followers and following information, JSON format, and the full available date range. Interface labels may vary. Download and extract the archive. Place the relationship JSON files in this exact structure:

```text
data/
  exports/
    instagram-export/
      connections/
        followers_and_following/
          followers_1.json
          following.json
```

Include all `followers_*.json` files if the export is split. Do not substitute Threads files or HTML exports.

```bash
python main.py import-export
```

The CLI initializes SQLite automatically. The import is local and does not require Instagram authentication.

## Authenticate and collect observations

```bash
python main.py refresh
```

The CLI prompts for credentials on the first login and stores session settings under `sessions/instagram_session.json`. Treat this file like a password. The refresh requires a successful export import. Default collection limits are 800 followers, 1,000 following accounts, five posts and three posts for engagement collection; these are collection limits, not guarantees of complete coverage. Stop if Instagram challenges or restricts access.

## Start the dashboard

```bash
python -m streamlit run app.py
```

Open http://127.0.0.1:8501. Stop the server with Ctrl+C. Subsequent launches reuse the local database and saved session. Do not expose the dashboard publicly.

## Distribution status

The current requirements file needs the additional packages listed above. Live execution also has a developer-specific account ownership check. Until configurable ownership is implemented and tested on a clean installation, use the dashboard for review and native Instagram controls for changes. No clean-install verification on a second account has been completed.
