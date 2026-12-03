# The port's build environment (phases 0-1 of the roadmap, docs/ROADMAP.md): Linux ARM64 in Colima, on the M3 MacBook.
# The project is mounted at /work from the external drive; only the tools live here.
FROM debian:trixie-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates curl git make xz-utils \
        clang lld llvm ninja-build pkg-config cmake \
        libsdl3-dev libopus-dev libvpx-dev libzstd-dev libxxhash-dev \
        libvulkan-dev glslc spirv-tools \
    && rm -rf /var/lib/apt/lists/*

# uv (the project's Python: >= 3.14, installed by uv). The virtual environment and the cache go in a Docker volume
# (/opt/uv): the external drive is exFAT and does not support a venv's symlinks.
ENV UV_INSTALL_DIR=/usr/local/bin \
    UV_CACHE_DIR=/opt/uv/cache \
    UV_PYTHON_INSTALL_DIR=/opt/uv/python \
    UV_PROJECT_ENVIRONMENT=/opt/uv/venv \
    UV_LINK_MODE=copy
RUN curl -LsSf https://astral.sh/uv/install.sh | sh && uv --version

WORKDIR /work/port
