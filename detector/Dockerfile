# One image, two services: DETECTOR_MODEL=code (torch CPU) or DETECTOR_MODEL=text (onnxruntime).
# Base images are pinned by multi-arch index digest (linux/amd64 + linux/arm64); Docker Hub images come
# through mirror.gcr.io to avoid anonymous pull limits.
FROM ghcr.io/astral-sh/uv:0.11.33@sha256:77280f2f771df71f90786c314fe1bbc1e023feac652969bbf139c280babf2eb7 AS uv

FROM mirror.gcr.io/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Dependencies first: this layer is rebuilt only when the lockfile changes.
# On Linux the lockfile resolves torch from the PyTorch CPU index (no CUDA packages).
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-editable \
    && find /app/.venv -depth -type d -name tests -path '*/torch/*' -prune -exec rm -rf {} + \
    && rm -rf /app/.venv/lib/python3.12/site-packages/torch/include

FROM mirror.gcr.io/library/python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS runtime
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home /app app \
    && mkdir -p /models \
    && chown app:app /models
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
# HF_HOME is the persistent weights cache (mount a named volume at /models). A new named volume inherits
# the app:app ownership of this directory, so the non-root user can write to it.
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/models \
    HF_HUB_DISABLE_TELEMETRY=1 \
    HF_HUB_DISABLE_XET=1 \
    HF_HUB_DISABLE_PROGRESS_BARS=1 \
    ORT_DISABLE_TELEMETRY=1 \
    TOKENIZERS_PARALLELISM=false
USER app
VOLUME ["/models"]
EXPOSE 8200
HEALTHCHECK --interval=15s --timeout=5s --start-period=600s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8200/health', timeout=4)"]
CMD ["uvicorn", "skillproof_detector.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8200", "--no-access-log", "--workers", "1"]
