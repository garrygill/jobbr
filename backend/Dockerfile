# Jobbr API + worker. Includes Chromium for the browser agent.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    JOBBR_HOST=0.0.0.0 JOBBR_DATA_DIR=/data
WORKDIR /app
COPY pyproject.toml ./
COPY jobbr ./jobbr
COPY alembic ./alembic
COPY alembic.ini ./
RUN pip install --no-cache-dir . && playwright install --with-deps chromium && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 10001 jobbr && mkdir -p /data && chown -R jobbr /data /ms-playwright
USER jobbr
VOLUME /data
EXPOSE 8000
CMD ["python", "-m", "jobbr.main"]
