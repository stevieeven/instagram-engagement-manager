# Troubleshooting

| Symptom | Resolution |
|---|---|
| Python or module not found | Activate the virtual environment and install requirements plus the dashboard dependencies listed in Installation. |
| No successful export batch | Place the JSON relationship files in the documented directory and run `python main.py import-export`. |
| No saved Instagram session | Establish a session through the CLI first. |
| Login challenge or account restriction | Stop requests and resolve the issue through Instagram's native interface. Do not repeatedly retry. |
| Snapshot expired or timestamp invalid | Refresh observations, check the system clock and review a new manifest. Execution preflight uses a 24-hour target snapshot limit. |
| Manifest expired | Generate and review a fresh manifest; the current preflight uses a 30-minute limit. |
| Authenticated account owner mismatch | General-user live execution is not yet supported. Do not bypass the ownership safeguard. |
| No engagement observed | Review collection coverage and publication dates; this does not prove inactivity. |
| Action outcome unknown | Inspect the latest history and verify membership in Instagram before taking further action. |
| UI resets | Streamlit reruns on interactions. Check Last execution results and Relationship Action History before repeating anything. |

For local diagnostics, run `python main.py --help` or `python main.py inspect`. Do not post raw diagnostic output containing account identifiers, credentials or session information in public issues.
