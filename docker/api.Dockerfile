FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv

RUN pip install --default-timeout=120 --retries 10 "fastapi>=0.115" "uvicorn[standard]>=0.32" "gunicorn>=23" \
    "psycopg[binary]>=3.2" "psycopg-pool>=3.2" "h3>=4.1"

COPY api/ ./

# Prefork: gunicorn arranca WEB_CONCURRENCY procesos worker. El estado compartido vive en
# PostGIS, nunca en la memoria de un proceso, así que todos ven los mismos datos.
CMD ["sh", "-c", "gunicorn main:app -k uvicorn.workers.UvicornWorker -w ${WEB_CONCURRENCY:-2} -b 0.0.0.0:8000 --access-logfile -"]
