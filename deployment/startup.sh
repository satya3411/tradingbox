#!/bin/bash
set -e

echo "TradingBox startup"
echo "Current directory: $(pwd)"

for VENV_DIR in /home/site/wwwroot/antenv /tmp/*/antenv; do
  if [ -f "$VENV_DIR/bin/activate" ]; then
    echo "Activating virtual environment: $VENV_DIR"
    . "$VENV_DIR/bin/activate"
    break
  fi
done

APP_MAIN=$(find "$(pwd)" /home/site/wwwroot /tmp -maxdepth 5 -path "*/app/main.py" -print 2>/dev/null | head -n 1)

if [ -z "$APP_MAIN" ]; then
  echo "Could not locate app/main.py"
  echo "If files below show paths like app\\main.py, the zip was created with Windows backslashes."
  echo "Files near current directory:"
  find "$(pwd)" -maxdepth 3 -type f -print 2>/dev/null | sort | head -n 80
  exit 1
fi

APP_DIR=$(dirname "$(dirname "$APP_MAIN")")
echo "Using app directory: $APP_DIR"

cd "$APP_DIR"
export PYTHONPATH="$APP_DIR:$PYTHONPATH"

APP_PORT="${PORT:-${WEBSITES_PORT:-8000}}"
echo "Starting API on port: $APP_PORT"

exec python -m uvicorn app.main:app --host 0.0.0.0 --port "$APP_PORT"
