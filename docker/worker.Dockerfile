FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

# Instala dependencias primero para que editar código no invalide esta capa.
COPY pyproject.toml README.md ./
COPY sitio/__init__.py sitio/__init__.py
# Tiempo de espera y reintentos más generosos: PyPI puede ser lento desde casa.
# torch se instala desde el índice de CPU de PyTorch: mucho más ligero que el de CUDA.
RUN pip install --default-timeout=120 --retries 10 \
    --extra-index-url https://download.pytorch.org/whl/cpu ".[dev,seg]"

# El repo se monta en /app en docker-compose: los cambios aplican sin reconstruir.
COPY . .

CMD ["python", "-m", "sitio", "--help"]
