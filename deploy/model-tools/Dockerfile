FROM python:3.12-slim-bookworm AS builder
WORKDIR /build
COPY wheels/ /build/wheels/
COPY requirements.lock .
RUN pip install --no-index --no-cache-dir --require-hashes --only-binary=:all: --find-links=/build/wheels -r requirements.lock && pip check

FROM python:3.12-slim-bookworm
COPY --from=builder /usr/local/lib/python3.12/site-packages/ /usr/local/lib/python3.12/site-packages/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/tools
COPY bridge.py model_tools.py ./
RUN mkdir -p /run/mm-tools && chown 10001:10001 /run/mm-tools && chmod 0700 /run/mm-tools
USER 10001:10001
HEALTHCHECK --interval=30s --timeout=6s --start-period=35s --retries=3 CMD ["python","-c","import socket; s=socket.socket(socket.AF_UNIX); s.settimeout(4); s.connect('/run/mm-tools/model.sock'); s.sendall(b'{\"ping\":true}\\n'); assert b'true' in s.recv(128)"]
CMD ["python","bridge.py"]
