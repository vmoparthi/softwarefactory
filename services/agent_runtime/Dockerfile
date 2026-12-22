# The agents for AgentCore Runtime. Build it from the root of the repo:
#   docker build -f services/agent_runtime/Dockerfile .
FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76 AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages packages
COPY services services
COPY cli cli
COPY deploy/aws/pyproject.toml deploy/aws/
RUN uv sync --frozen --no-dev --no-editable --package sf-agent-runtime

FROM python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76
COPY --from=build /app/.venv /app/.venv
USER 65534:65534
EXPOSE 8080
CMD ["/app/.venv/bin/python", "-m", "sf_agent_runtime.service"]
