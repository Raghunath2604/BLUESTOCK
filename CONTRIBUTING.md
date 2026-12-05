# Contributing to Bluestock

Thank you for helping improve Bluestock! All contributions are welcome, from bug fixes and quantitative model tests to responsive UI polish and documentation updates.

## Development Workflow

1. **Fork & Branch** from `main` using descriptive branch names:
   - `feat/<short-topic>` for new capabilities
   - `fix/<short-topic>` for bug fixes
   - `docs/<short-topic>` for documentation updates
2. **Environment Setup**
   ```bash
   python -m venv .venv
   source .venv/bin/activate     # Windows PowerShell: .venv\Scripts\Activate.ps1
   pip install -r requirements.txt pytest ruff
   cd frontend && npm ci && cd ..
   ```
3. **Code Standards & Architecture Rules**
   - Keep `app/` free of raw SQL (`SELECT`/`INSERT`/`UPDATE`/`DELETE`) and CLI imports — route all analytics through `bluestock/` and `app/state.py`.
   - Maintain strict causality in `bluestock/features.py` (no look-ahead) and embargoed splits in `bluestock/train.py`.
   - Never commit `.env`, API keys, SQLite databases, trained `.joblib` binaries, or personal portfolio data.
   - Use Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `ci:`, `chore:`).
4. **Pre-PR Verification Checklist**
   ```bash
   ruff check .
   PYTHONPATH=. pytest -v
   cd frontend && npm run build
   ```
5. Open a Pull Request describing what changed, why it was needed, and the verification output.
