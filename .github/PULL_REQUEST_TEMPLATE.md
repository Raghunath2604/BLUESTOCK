## Summary
Describe what changed and why.

## Area
- [ ] Quantitative Core (`bluestock/`, `scripts/`)
- [ ] FastAPI & Vercel Serverless (`bluestock/api.py`, `api/index.py`)
- [ ] React + TypeScript Frontend (`frontend/`)
- [ ] 16-Screen Streamlit Terminal (`app/`)
- [ ] Documentation / CI / Tests

## Verification
- [ ] `ruff check .` passes cleanly
- [ ] `PYTHONPATH=. pytest -v` passes all automated tests
- [ ] `cd frontend && npm run build` passes `tsc -b` + `vite build`
- [ ] Verified no secrets (`.env`, API keys) or DB binaries staged
