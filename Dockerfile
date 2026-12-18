# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# uv installs exactly what uv.lock pins
RUN pip install --no-cache-dir uv==0.12.1

# Dependency layer first (better Docker caching)
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev

COPY . .

# Use the pre-built virtualenv directly: `uv run` would re-sync the project
# (and download dev tools) on every container start.
ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 5000

# Apply pending migrations, then serve with gunicorn
CMD ["sh", "-c", "flask --app app:create_app db upgrade && gunicorn --bind 0.0.0.0:5000 --workers 2 'app:create_app()'"]
