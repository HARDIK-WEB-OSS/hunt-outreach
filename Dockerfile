# Hosted mode: accounts + per-user data in /data, UI built in the image. Auto-fill apply is local-only and hidden here.
FROM node:22-alpine AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 APP_MODE=hosted DATA_DIR=/data HOST=0.0.0.0 PORT=8000
WORKDIR /app
COPY requirements.txt ./
# Playwright is in requirements for local Auto-fill; its browsers are not installed in the image.
RUN pip install -r requirements.txt
COPY . .
COPY --from=ui /ui/dist ./frontend/dist
RUN useradd --create-home --uid 10001 hunt && mkdir -p /data && chown -R hunt /data /app
USER hunt
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/api/me', timeout=4)" || exit 1
CMD ["python", "server.py"]
