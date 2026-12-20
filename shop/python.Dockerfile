# One image recipe for every Python service. Build context: repo root (the uv workspace).
#   docker build -f shop/python.Dockerfile --build-arg PACKAGE=orders -t oncall/orders:dev .
# The container runs `python -m <package>`; override the command for other entry points
# (for example `python -m orders.migrate`).
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build
ARG PACKAGE
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY . .
RUN test -n "${PACKAGE}" && uv sync --frozen --no-dev --no-editable --package "${PACKAGE}"

FROM python:3.12-slim-bookworm
ARG PACKAGE
RUN useradd --uid 10001 --no-create-home app
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 SERVICE="${PACKAGE}"
USER 10001
EXPOSE 8080
CMD ["sh", "-c", "exec python -m \"$SERVICE\""]
