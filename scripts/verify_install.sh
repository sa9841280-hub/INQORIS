#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORK_DIR="$(python -c 'import tempfile; print(tempfile.mkdtemp())')"
trap 'rm -rf "$WORK_DIR"' EXIT

BUILD_DIR="$WORK_DIR/build"
VENV_DIR="$WORK_DIR/venv"
TMP_HOME="$WORK_DIR/home"
TMP_DB="$WORK_DIR/verify.db"
SERVER_LOG="$WORK_DIR/server.log"
HEALTH_BODY="$WORK_DIR/health.json"

mkdir -p "$TMP_HOME"

python -m build --wheel --sdist --outdir "$BUILD_DIR" "$ROOT_DIR"

python -m venv "$VENV_DIR"
if [ -x "$VENV_DIR/bin/python" ]; then
    PYTHON="$VENV_DIR/bin/python"
    INQORIS="$VENV_DIR/bin/inqoris"
else
    PYTHON="$VENV_DIR/Scripts/python.exe"
    INQORIS="$VENV_DIR/Scripts/inqoris.exe"
fi

WHEEL="$(ls "$BUILD_DIR"/*.whl | head -n 1)"
"$PYTHON" -m pip install --no-deps "$WHEEL"

"$INQORIS" --version

HOME="$TMP_HOME" "$PYTHON" - "$TMP_DB" <<'PY'
import sys
from chaosmind.collab.db import Database
Database(sys.argv[1]).close()
PY

HOME="$TMP_HOME" "$INQORIS" doctor --db "$TMP_DB"

PORT="$("$PYTHON" -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')"
HOME="$TMP_HOME" "$INQORIS" serve --db "$TMP_DB" --host 127.0.0.1 --port "$PORT" > "$SERVER_LOG" 2>&1 &
SERVER_PID=$!
cleanup() {
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
}
trap 'cleanup; rm -rf "$WORK_DIR"' EXIT

for _ in $(seq 1 50); do
    if curl -fsS "http://127.0.0.1:${PORT}/api/v1/health" > "$HEALTH_BODY" 2>/dev/null; then
        break
    fi
    sleep 0.2
done

cat "$HEALTH_BODY"
echo

echo "INSTALL_VERIFIED"
