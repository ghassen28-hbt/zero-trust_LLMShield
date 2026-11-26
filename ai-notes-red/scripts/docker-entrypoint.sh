#!/bin/sh
set -eu

python -m backend.db.initialize --skip-seed
python -m backend.bootstrap_lab

exec python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
