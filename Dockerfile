FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=8080
ENV AUDIT_DB_PATH=/var/lib/it-support/audit.db
ENV UPLOAD_DIR=/var/lib/it-support/uploads

COPY requirements.txt .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static
COPY templates ./templates
COPY data/sample_kb ./data/sample_kb
COPY ingest_sample_kb.py ./
COPY LICENSE NOTICE ./

RUN groupadd --gid 10001 copilot \
    && useradd --uid 10001 --gid 10001 --no-create-home copilot \
    && mkdir -p /var/lib/it-support \
    && chown copilot:copilot /var/lib/it-support

USER 10001:10001

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
