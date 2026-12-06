# Security Policy

## Reporting a Vulnerability

If you discover a security issue, unintended data exposure, or authentication/credential leak in Bluestock, please **do not** open a public issue with exploit details.

Instead:
1. Open a private GitHub Security Advisory under the repository's **Security** tab (`Advisories -> Report a vulnerability`), or contact the maintainers directly.
2. Include reproduction steps, affected component (`bluestock/`, `api/`, `frontend/`, or `app/`), and potential impact.

## Credential & Data Hygiene

- **Never commit** `.env`, `.env.local`, `GEMINI_API_KEY`, `.streamlit/secrets.toml`, or SQLite databases containing personal portfolio uploads.
- Server-side secrets for cloud deployments belong strictly in **Vercel Environment Variables** (`Production` / `Preview`) and local gitignored `.env`.
- Non-root execution (`USER bluestock`) is enforced in `Dockerfile`, and SQL migrations use strict identifier allowlists in `bluestock/db.py`.
