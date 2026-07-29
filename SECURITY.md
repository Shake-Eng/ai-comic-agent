# Security Notes

- Real credentials belong only in local `.env` or the deployment platform's secret manager.
- Generated media, user stories, project archives and manual-review records are excluded from the public repository.
- Run `python scripts/preflight_check.py` before every release.
- If a credential is committed, revoke and rotate it immediately; deleting the visible line is not sufficient because Git history retains it.
- Public demos should use authentication, rate limits and spending limits.
