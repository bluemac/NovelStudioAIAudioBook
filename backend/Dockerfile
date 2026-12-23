FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg espeak-ng && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
# Optional GPL-licensed Piper is isolated from application dependencies. Models
# are provided separately through the read-only Compose mount.
ARG INSTALL_PIPER=false
COPY backend/piper-cli /tmp/novelstudio-piper
RUN if [ "$INSTALL_PIPER" = "true" ]; then \
      python -m venv /opt/piper && \
      /opt/piper/bin/pip install --no-cache-dir --only-binary=:all: 'piper-tts==1.9.2' && \
      test -x /opt/piper/bin/piper && \
      install -m 755 /tmp/novelstudio-piper /usr/local/bin/novelstudio-piper; \
    elif [ "$INSTALL_PIPER" != "false" ]; then \
      echo 'INSTALL_PIPER must be true or false' >&2; exit 1; \
    fi && rm /tmp/novelstudio-piper
COPY backend /app/backend
ENV NOVELSTUDIO_STORAGE=/data PYTHONUNBUFFERED=1
CMD ["sh", "-c", "alembic -c backend/alembic.ini upgrade head && uvicorn backend.api.main:app --host 0.0.0.0 --port 8000"]
