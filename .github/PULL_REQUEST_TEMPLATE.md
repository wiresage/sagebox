## What and why

<!-- One concern per pull request. Closes #N if there is an issue. -->

## How it was checked

<!-- Commands run, lab routers used, screenshots for UI changes. -->

- [ ] `uv run ruff check . && uv run ruff format --check . && uv run mypy`
- [ ] `uv run pytest -m "not integration"`
- [ ] Front end: `npm run lint && npm run typecheck && npm test` (if `frontend/` changed)
- [ ] `uv run python scripts/check_prose.py`

## Safety

- [ ] The agent still has no write tool, and no change reaches a router without the approval step
- [ ] No secret is logged, stored outside the keychain, or sent to a model unredacted
- [ ] RouterOS commands come from templates and validated values, not f-strings around untrusted text
- [ ] No new generated-view component accepts HTML, script, style or a URL
