# LinkedIn Engagement Automation

Python + Playwright tool for LinkedIn session automation: authentication, feed scoring, post liking, and comment suggestion drafting. Draft comments are printed/saved only — never submitted to LinkedIn.

Demo video: https://storage.googleapis.com/biz-book-help/assets/videos/linkedin2.mp4

## Current scope

- **Level 1 (L1)**: authentication, feed collection, post scoring, real likes, comment draft generation (rule-based + LLM)
- **Level 2 (L2)**: thoughtful post selection (scoring heuristics), AI-drafted human-like comments, printed only — never posted
- **L3+**: not implemented yet

## Time spent

L1 + L2 — approximately 3 hours total.

## Project structure

```
run.py                          # Main entrypoint — full workflow: auth → feed → likes → comment suggestions
scripts/
  bootstrap_session.py          # Manual session bootstrap / challenge recovery
  run_login_flow.py             # Login flow only
  run_comments_flow.py          # Comment suggestions only
  score_feed.py                 # Feed scoring only
  debug_llm_comments.py         # LLM debug / inspection script
  setup_env.py                  # One-time environment setup (deps + playwright)
src/linkedin_engagement/
  auth/         login.py        # LinkedIn authentication logic
  comments/     generator.py    # Rule-based comment generation
                llm.py          # LLM-based comment generation (system/user prompt split)
  config/       settings.py     # Pydantic settings, reads .env
  feed/         collector.py    # Feed scraping, post extraction
                scoring.py      # Feed scoring and ranking
  infra/        browser.py      # Persistent browser context management
                logging.py      # Centralized logging setup
                color.py        # Terminal color helpers
  actions/      likes.py        # Post liking with scroll-into-view
```

## Setup

### Linux / WSL

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
python -m playwright install --with-deps chromium
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
python -m playwright install chromium
```

> **Playwright note**: `pip install -r requirements.txt` alone is not enough. Playwright requires browser binaries to be installed separately. On Linux/WSL, the command `python -m playwright install --with-deps chromium` installs Chromium and its system-level dependencies. On Windows, `python -m playwright install chromium` is sufficient. The setup script handles this automatically on all platforms.
>
> Optionally, use the setup script instead of running commands manually:
>
> ```bash
> python scripts/setup_env.py
> ```

> **Tested on**: Python 3.12, Windows 11 and Linux/WSL

## Run

### Full workflow

```bash
python run.py
```

Authenticates (reuses saved session or runs login flow), collects and scores the feed, likes top posts, generates comment suggestions, and prints a structured JSON report.

### Comment suggestions only

```bash
python scripts/run_comments_flow.py
```

Generates comment suggestions for the top posts without running the full workflow.

### Manual session bootstrap (challenge recovery)

```bash
python scripts/bootstrap_session.py
```

Opens a persistent browser so you can manually complete LinkedIn login/2FA. Session is saved after login.

### Login flow only

```bash
python scripts/run_login_flow.py
```

### Feed scoring only

```bash
python scripts/score_feed.py
```

### LLM debug script

```bash
python scripts/debug_llm_comments.py
```

## Configuration

Create `.env` based on `.env.example`. Key variables:

| Variable | Description |
|---|---|
| `LINKEDIN_EMAIL` | Account email |
| `LINKEDIN_PASSWORD` | Account password (for automated login) |
| `HEADLESS` | Run browser headless (`true`/`false`) |
| `ALLOW_MANUAL_LOGIN_FALLBACK` | Allow manual login if automated login fails (`true`/`false`) |
| `LIKE_COUNT` | Max posts to like |
| `COMMENT_GENERATION_MODE` | `local` (rule-based) or `llm` (AI-generated) |
| `COMMENT_COUNT` | Number of comment suggestions to generate |
| `LLM_BASE_URL` | OpenAI-compatible API base URL, e.g. `https://api.openai.com/v1` or `http://localhost:8000/v1` |
| `LLM_API_KEY` | API key for the LLM provider, e.g. `sk-...` |
| `LLM_MODEL` | Model identifier, e.g. `gpt-4o-mini` or `llama3.1` |
| `LOG_LEVEL` | Python log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |

## Sample output

See `/samples` for example outputs from a real run:

- `sample_output.txt` — console log output from a full workflow run
- `full_workflow_20260727_074015.json` — JSON report with `meta` (account, session mode, candidate counts) and `candidates` (scored posts with suggestions, confidence, and reasons)

## Design choices

- **Draft comments only**: comments are never submitted to LinkedIn automatically. They are printed or saved as JSON only.
- **Session persistence**: browser sessions are stored on disk and reused across runs to avoid repeated logins.
- **Scroll-before-like**: posts are scrolled into view before liking to ensure reliable interaction.

## Limitations

- No auto-posting of comments (by design)
- Login relies on LinkedIn session cookies; challenges (2FA, captcha) require manual intervention via `bootstrap_session.py`
- Playwright browser binaries must be installed in addition to Python package dependencies
- Chrome browser launch may fail with a corrupted persistent profile; delete `.auth/persistent_profiles/` and re-run `bootstrap_session.py` to recover

## Testing

```bash
python -m pytest tests/ -v
```