# Instagram Engagement Manager

**Quality of connection over quantity. Audience curation, not audience judgment.**

A local-first Python application for understanding Instagram audience relationships and reviewing followers and following accounts using configurable criteria. Built for creators and individuals who want to cultivate meaningful connections rather than maximize follower counts.

## Features

- Interactive Streamlit dashboard for audience and engagement analysis.
- Import Instagram relationship exports and reconcile them with live observations.
- Review follower candidates using observed likes, comments and connection age.
- Review following accounts using relationship evidence and connection age.
- Protect mutual connections and whitelisted accounts.
- Review selections and export dry-run manifests before authorizing changes.
- Record verified relationship outcomes and reconcile local audience data.

> **MVP / experimental:** Uses the unofficial instagrapi client, not an approved Meta integration. Automated access may violate Instagram's terms and result in account restrictions. Prefer native Instagram controls when making changes. Missing engagement evidence does not establish inactivity. This application is not affiliated with Instagram or Meta.

## Quick start

Python 3.12 is the development baseline. Windows PowerShell is the tested development environment. macOS/Linux setup is provided in the [installation guide](docs/INSTALLATION.md) but has not been independently tested.

```powershell
git clone https://github.com/stevieeven/instagram-engagement-manager.git
cd instagram-engagement-manager
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install streamlit pandas plotly pytest
```

Repository access is required while the repository is private. The additional install command compensates for missing dependencies in the current requirements file.

1. Request your Instagram followers and following export in JSON format through Accounts Center. Extract it into the directory described in the [installation guide](docs/INSTALLATION.md).
2. Run `python main.py import-export` to initialize the database and import the export.
3. Run `python main.py refresh` in the terminal to authenticate and collect observations. This contacts Instagram; it does not perform relationship changes.
4. Run `python -m streamlit run app.py` and open http://127.0.0.1:8501.
5. Explore the audience and review trimming candidates. Use native Instagram controls for relationship changes until per-installation account ownership configuration is implemented.

**Current release blocker:** Live execution is tied to the original developer's account ID. Do not disable the ownership check. General-purpose live execution is not yet ready for distribution.

## Documentation

- [Installation](docs/INSTALLATION.md)
- [User guide](docs/USER_GUIDE.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Security and privacy](SECURITY.md)

## Development

```bash
python -m pytest -q
python main.py --help
```

The application uses Python, SQLite, pandas, Plotly, Streamlit and instagrapi. No separate database server is required.

## License

A distribution license has not yet been selected. Repository access does not itself grant an open-source license.
