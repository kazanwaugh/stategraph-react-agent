FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project && useradd --system --user-group --create-home eventops \
    && install -d -o eventops -g eventops /app/var \
    && touch /app/var/.volume && chown eventops:eventops /app/var/.volume
COPY src ./src
COPY tests ./tests
USER eventops
EXPOSE 8503
CMD ["/app/.venv/bin/python", "-m", "uvicorn", "src.app:app", "--host", "0.0.0.0", "--port", "8503"]
