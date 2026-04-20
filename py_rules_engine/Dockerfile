# OWASP Secure Dockerfile
# Stage 1: Build environment
FROM python:3.11-slim-bookworm AS builder

# Set env vars to keep Python from generating .pyc files and buffering stdout
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install --upgrade pip hatchling

WORKDIR /build
COPY pyproject.toml .
# Install dependencies into a local directory for easy copying
RUN pip install --prefix=/install .[dev]

# Stage 2: Production image
FROM python:3.11-slim-bookworm

# Apply security updates and install minimal system deps
RUN apt-get update && apt-get upgrade -y && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# Create a non-root user (OWASP PrivEsc prevention)
RUN groupadd -r rulesuser && useradd -r -g rulesuser rulesuser

# Copy installed dependencies from builder
COPY --from=builder /install /usr/local

WORKDIR /app

# Copy the application code
COPY rules_engine/ ./rules_engine/
COPY api/ ./api/
COPY rules/ ./rules/

# Fix permissions
RUN chown -R rulesuser:rulesuser /app

# Switch to non-root user
USER rulesuser

# Expose MCP SSE port
EXPOSE 8000

# Set production env defaults
ENV RULES_ENGINE__RULES_DIR=/app/rules
ENV RULES_ENGINE__TRANSPORT=sse

# Run the application (MCP Server via SSE or stdio)
CMD ["python", "-m", "rules_engine_mcp.server"]
