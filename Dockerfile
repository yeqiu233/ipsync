# Runtime only. Business source is supplied by a read-only bind mount.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 CONFIG_PATH=/app/config.yaml DATA_DIR=/data
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 syncuser && useradd --uid 10001 --gid 10001 --no-create-home syncuser \
    && mkdir -p /data /app/source && chown 10001:10001 /data
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
USER 10001:10001
CMD ["python", "/app/source/main.py"]
