FROM ubuntu:22.04@sha256:f64b2ffc2f10ab8f8505aa56b2664bd846cbb9df87c7e2532e30f7667021c0e6
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        binutils ca-certificates libpython3.10 python3-tk python3-venv && \
    rm -rf /var/lib/apt/lists/* && \
    python3 -m venv /opt/launcher-venv && \
    /opt/launcher-venv/bin/pip install --no-cache-dir 'pyinstaller==6.22.3'
ENV PATH="/opt/launcher-venv/bin:${PATH}"
WORKDIR /output
