FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

# Install dependencies first so code edits don't invalidate this layer.
COPY pyproject.toml README.md ./
COPY sitio/__init__.py sitio/__init__.py
RUN pip install ".[dev]"

# The repo is bind-mounted at /app in docker-compose, so edits apply without a rebuild.
COPY . .

CMD ["python", "-m", "sitio", "--help"]
