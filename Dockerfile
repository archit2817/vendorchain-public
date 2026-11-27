FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src
COPY data ./data
COPY alembic ./alembic
COPY alembic.ini ./

RUN pip install --no-cache-dir -e . \
    && mkdir -p /app/data \
    && chmod 700 /app/data

ENV VENDORCHAIN_DATABASE_URL=sqlite:////app/data/vendorchain.db
ENV VENDORCHAIN_SECRET_KEY=change-me-in-production

EXPOSE 8000

CMD ["bash", "-lc", "vendorchain-seed && uvicorn vendorchain.adapters.web.app:app --host 0.0.0.0 --port 8000"]
