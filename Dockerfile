FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN groupadd --system bluestock && useradd --system --gid bluestock --create-home bluestock

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/data /app/models /app/mlruns /app/logs && chown -R bluestock:bluestock /app

USER bluestock
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health', timeout=3)" || exit 1

CMD ["sh", "-c", "if [ ! -f data/bluestock.db ]; then python scripts/make_demo_db.py && python scripts/run_pipeline.py 36; fi && streamlit run app/streamlit_app.py --server.address=0.0.0.0 --server.headless=true --browser.gatherUsageStats=false"]
