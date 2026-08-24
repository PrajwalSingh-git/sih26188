#!/usr/bin/env bash
# Run the backend directly (no Docker). Run this FROM the backend/ directory:
#   cd backend && ./run_local.sh
set -e

if ! command -v tesseract >/dev/null 2>&1; then
  echo "!! tesseract binary not found on PATH."
  echo "   macOS:  brew install tesseract"
  echo "   Ubuntu: sudo apt-get install tesseract-ocr"
  echo "   Windows: https://github.com/UB-Mannheim/tesseract/wiki"
  echo "   OCR will fail without it. Continuing anyway in case you know something I don't..."
fi

if [ ! -d "venv" ]; then
  echo ">> Creating virtual environment..."
  python3 -m venv venv
fi

# shellcheck disable=SC1091
source venv/bin/activate

echo ">> Installing dependencies..."
pip install --quiet --upgrade pip
pip install --quiet -r requirements.txt

export SECRET_KEY="${SECRET_KEY:-local-dev-secret-not-for-production}"
# DATABASE_URL and UPLOAD_DIR are left unset here so config.py's SQLite /
# relative-path defaults apply — see README.md if you want Postgres instead.

echo ">> Starting server at http://localhost:8000"
uvicorn app.main:app --reload --port 8000
