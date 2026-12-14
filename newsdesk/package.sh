#!/usr/bin/env bash
# Build the Lambda package for arm64 and Python 3.13, without Docker: build/newsdesk.zip.
# Dependencies come from uv.lock as prebuilt Linux (aarch64) wheels; the newsdesk package itself is pure Python.
set -euo pipefail
cd "$(dirname "$0")"

rm -rf build
mkdir -p build/package

uv export --frozen --no-dev --no-hashes --no-emit-project --format requirements-txt --output-file build/requirements.txt --quiet
uv pip install --quiet --target build/package --requirements build/requirements.txt \
  --python-platform aarch64-manylinux2014 --python-version 3.13 --only-binary :all:

uv build --wheel --out-dir build/wheel --quiet
uv pip install --quiet --target build/package --no-deps \
  --python-platform aarch64-manylinux2014 --python-version 3.13 build/wheel/newsdesk-*.whl

(cd build/package && zip --quiet --recurse-paths -X ../newsdesk.zip . --exclude '*/__pycache__/*' '*.pyc')
echo "Built build/newsdesk.zip ($(du -h build/newsdesk.zip | cut -f1))"
