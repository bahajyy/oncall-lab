# Build context: repo root (the uv workspace). Same pattern for every Python service.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
ARG PACKAGE=provider
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY . .
RUN uv sync --frozen --no-dev --no-editable --package ${PACKAGE}

FROM python:3.12-slim-bookworm
RUN useradd --uid 10001 --no-create-home app
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER 10001
EXPOSE 8080
CMD ["uvicorn", "provider.app:app", "--host", "0.0.0.0", "--port", "8080"]
