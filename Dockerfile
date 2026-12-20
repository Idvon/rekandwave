# rekandwave service image.
#
# Base pinned by digest (amd64 python:3.12-slim, pulled 2026-12-20).
# To bump: fetch the fresh digest from
#   curl -s https://hub.docker.com/v2/repositories/library/python/tags/3.12-slim
# and update the line below.
FROM python:3.12-slim@sha256:c0f2c86bffc717a7b42cb53ff6022ff5f51f25f355ef496fca4b06b316e78fcd

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

COPY pyproject.toml README.md ./
COPY src ./src

# Phase 0/1 dependencies only. Phase 2 switches this to `pip install .[acquire]`.
RUN pip install .

# Container-internal port; the host publishes it to 127.0.0.1:4041 (see
# machines/igor/rekandwave.nix) and nginx fronts 10.0.13.4:4041.
EXPOSE 8090

CMD ["uvicorn", "rekandwave.main:app", "--host", "0.0.0.0", "--port", "8090"]
