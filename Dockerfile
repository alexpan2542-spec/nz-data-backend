# The API as a container image: the same image runs on the Mac (docker compose),
# in CI (to check it builds) and on the server (step 15).
#
# Only what the API needs at run time goes in: app/ and db/ (migrations), plus
# requirements.txt. No tests, no ETL, no data, no .env (see .dockerignore).
# Settings come from environment variables (app/core/config.py).

# The same Python as on the Mac (.venv) and in CI
FROM python:3.15-slim

# No .pyc files; print logs at once (docker logs shows them without delay)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first: this layer is reused until requirements.txt changes, so a
# code change rebuilds in seconds
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY db ./db

# Don't run as root: if someone broke into the API, they get a user that can't
# change the image's files
RUN useradd --system --no-create-home api
USER api

EXPOSE 8000

# Docker (and compose) can see whether the API answers, not only that it started
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
