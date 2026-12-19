# The LaneSure claims assistant: one container, one instance (the audit chain and the spend ledger assume a single writer).
FROM python:3.12-slim
# Tesseract reads the scanned pages.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY app/requirements.txt app/requirements.txt
RUN pip install --no-cache-dir -r app/requirements.txt
COPY . .
ENV PYTHONPATH=/srv/app PORT=8000 AUDIT_DIR=/srv/audit
# Public index only: protected steps (the investigation file) run at start, from a runtime secret, and never land in a layer.
RUN AUDIT_DIR=/tmp/build-audit python -m lanesure.ingest.run --public && rm -rf /tmp/build-audit
RUN useradd --system --no-create-home app && mkdir -p /srv/audit && chown -R app /srv/audit /srv/.index
USER app
EXPOSE 8000
# Keys, LLM_CHAIN, AUTH_* and SIU_PDF_KEY are set as secrets or environment variables on the host, never in this file.
CMD ["sh", "app/start.sh"]
