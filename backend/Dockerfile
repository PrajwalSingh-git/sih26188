# ============================================
# Stage 1 — Build React/Vite frontend
# ============================================
FROM node:22-alpine AS frontend-build

WORKDIR /frontend

COPY frontend/package*.json ./
RUN npm install

COPY frontend ./
RUN npm run build


# ============================================
# Stage 2 — FastAPI production server
# ============================================
FROM python:3.11-slim

# System dependencies required by OCR/OpenCV
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python dependencies
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Backend
COPY backend/app ./app

# Production frontend
COPY --from=frontend-build /frontend/dist /frontend-dist

ENV FRONTEND_DIR=/frontend-dist
ENV PYTHONUNBUFFERED=1

# Render uses PORT, defaulting to 10000
ENV PORT=10000

EXPOSE 10000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
