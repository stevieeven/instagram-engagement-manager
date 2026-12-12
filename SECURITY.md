# Security and privacy

This experimental application handles private social relationship information and authentication sessions. Use only accounts you control and respect platform terms and other people's privacy.

- Never commit credentials, session JSON, exports, SQLite databases, reports or private manifests.
- Keep the Streamlit server bound to localhost; do not expose it to the internet.
- Keep one installation and database per account. Do not reuse another person's session.
- Review `.gitignore` and `git status` before publishing. Ignoring a file does not remove it from Git history.
- If a session is exposed, revoke it through Instagram and review account security.
- Preserve account ownership and whitelist safeguards. Prefer native Instagram controls for relationship changes.
- Stop on restrictions or uncertain outcomes. No request rate or batch size guarantees account safety.

Report security issues privately to the repository maintainer without including secrets or personal data. A dedicated security contact and supported-version policy have not yet been established.
