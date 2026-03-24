FROM python:3.12-slim

WORKDIR /app

# Install curl for healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

# Install dependencies first (cache layer)
COPY pyproject.toml .
RUN pip install --no-cache-dir .

# Copy application code
COPY src/ src/
COPY templates/ templates/
COPY static/ static/
COPY .env.example .env.example

# Create data directory for SQLite + keys
RUN mkdir -p data/keys

# Default environment
ENV DATABASE_PATH=data/human_memory.db
ENV JWT_PRIVATE_KEY_PATH=data/keys/private.pem
ENV JWT_PUBLIC_KEY_PATH=data/keys/public.pem
ENV LOG_LEVEL=info
ENV LOG_FORMAT=json

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -sf http://localhost:8000/health || exit 1

CMD ["uvicorn", "human_memory.main:app", "--host", "0.0.0.0", "--port", "8000"]
