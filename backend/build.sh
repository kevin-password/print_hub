#!/usr/bin/env bash
# Build everything: React frontend first, then Django static files and migrations.
# The React build is copied into backend/frontend_dist so it ships with the backend folder
# (Render's Root Directory is "backend"). Set FRONTEND_DIST=/opt/render/project/src/backend/frontend_dist
set -o errexit
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

cd "$ROOT/frontend"
npm install --no-audit --no-fund
npm run build
rm -rf "$ROOT/backend/frontend_dist"
cp -r "$ROOT/frontend/dist" "$ROOT/backend/frontend_dist"
echo "React build copied to $ROOT/backend/frontend_dist:"
ls "$ROOT/backend/frontend_dist" | head

cd "$ROOT/backend"
pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py reset_test_data --from-env    # does nothing unless RESET_TEST_DATA is set on Render
