# RevenueLens dashboard image. Serves the pre-computed artifacts; it does not
# download the raw dataset or retrain the model.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    REVENUELENS_LIVE_DIR=/tmp/revenuelens_live

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY .streamlit ./.streamlit
COPY src ./src
COPY sql ./sql
COPY app ./app
COPY artifacts ./artifacts
COPY reports/data_quality.json reports/reconciliation_checks.json ./reports/
COPY data/processed/app ./data/processed/app
COPY data/replay ./data/replay

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8501/_stcore/health').status==200 else 1)"

CMD ["streamlit", "run", "app/app.py", "--server.port=8501", "--server.address=0.0.0.0"]
