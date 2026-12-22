FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt pytesseract
COPY backend/re_app backend/re_app
COPY --from=ui /ui/dist frontend/dist
RUN useradd -m app && mkdir data && chown app data
USER app
ENV RE_DATA_DIR=/app/data
# refuse API requests without APP_PASSWORD, since this listens on all interfaces
ENV RE_REQUIRE_PASSWORD=1
EXPOSE 8790
CMD ["uvicorn", "re_app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8790"]
